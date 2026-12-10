#include "pipe.h"

#include "json.h"

#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define AGAIN 2000              /* ms between two tries to connect */
#define WRITE_WITHIN 5000       /* ms Warden has to take a message, before it is given up */
#define SENDING 8                   /* messages that may wait to be written; a monitor sends few */

struct pipe_link {
    HWND window;
    wchar_t name[256];
    HANDLE thread, stop, wake;
    CRITICAL_SECTION lock;      /* over the three below */
    unsigned connection;        /* the number of the one that is open; 0 for none */
    unsigned opened;            /* how many there have been */
    char *out[SENDING];
    int waiting;
};

/* The name Warden's pipe has, as Python's `getpass.getuser` finds the user. */
static void usual_name(wchar_t *to, DWORD room)
{
    static const wchar_t *const USER[] = { L"LOGNAME", L"USER", L"LNAME", L"USERNAME" };
    wchar_t user[128] = L"";
    DWORD n = GetEnvironmentVariableW(L"WARDEN_PIPE", to, room);
    if (n > 0 && n < room)
        return;
    for (int i = 0; i < 4 && !user[0]; i++) {
        n = GetEnvironmentVariableW(USER[i], user, ARRAYSIZE(user));
        if (n == 0 || n >= ARRAYSIZE(user))
            user[0] = 0;
    }
    _snwprintf_s(to, room, _TRUNCATE, L"\\\\.\\pipe\\warden.%s", user);
}

static HANDLE connect_pipe(const wchar_t *name)
{
    /* Identification only: whoever listens may learn who asks and may not act as them. */
    HANDLE h = CreateFileW(name, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING,
                           FILE_FLAG_OVERLAPPED | SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, NULL);
    DWORD mode = PIPE_READMODE_MESSAGE;
    if (h == INVALID_HANDLE_VALUE)
        return NULL;
    if (!SetNamedPipeHandleState(h, &mode, NULL, NULL)) {
        CloseHandle(h);
        return NULL;
    }
    return h;
}

static void drop_out(pipe_link *p)
{
    for (int i = 0; i < p->waiting; i++)
        free(p->out[i]);
    p->waiting = 0;
}

static char *next_out(pipe_link *p)
{
    char *m = NULL;
    EnterCriticalSection(&p->lock);
    if (p->waiting) {
        m = p->out[0];
        p->waiting--;
        memmove(p->out, p->out + 1, (size_t)p->waiting * sizeof *p->out);
    }
    LeaveCriticalSection(&p->lock);
    return m;
}

static bool write_message(pipe_link *p, HANDLE h, HANDLE event, const char *m)
{
    OVERLAPPED o = { .hEvent = event };
    DWORD n;
    if (!WriteFile(h, m, (DWORD)strlen(m), NULL, &o)) {
        if (GetLastError() != ERROR_IO_PENDING)
            return false;
        HANDLE either[] = { event, p->stop };
        if (WaitForMultipleObjects(2, either, FALSE, WRITE_WITHIN) != WAIT_OBJECT_0)
            CancelIoEx(h, &o);
    }
    return GetOverlappedResult(h, &o, &n, TRUE);        /* `o` is the system's until then */
}

/* Read and write on one connection until it ends or the program does. */
static void converse(pipe_link *p, HANDLE h, HANDLE reads, HANDLE writes)
{
    DWORD room = 1 << 16, have = 0;
    char *text = json_room(NULL, room);
    for (;;) {
        OVERLAPPED o = { .hEvent = reads };
        DWORD n = 0, error = ERROR_SUCCESS;
        bool good = true;
        if (!ReadFile(h, text + have, room - have, NULL, &o))
            error = GetLastError();
        if (error == ERROR_IO_PENDING) {
            HANDLE any[] = { p->stop, reads, p->wake };
            for (;;) {
                DWORD w = WaitForMultipleObjects(3, any, FALSE, INFINITE);
                if (w == WAIT_OBJECT_0 + 1)
                    break;
                char *m = NULL;
                while (good && w == WAIT_OBJECT_0 + 2 && (m = next_out(p)) != NULL) {
                    good = write_message(p, h, writes, m);
                    free(m);
                }
                if (w != WAIT_OBJECT_0 + 2 || !good) {
                    good = false;
                    CancelIoEx(h, &o);
                    break;
                }
            }
        } else if (error != ERROR_SUCCESS && error != ERROR_MORE_DATA) {
            break;                      /* the read never began */
        }
        error = GetOverlappedResult(h, &o, &n, TRUE) ? ERROR_SUCCESS : GetLastError();
        if (!good || (error != ERROR_SUCCESS && error != ERROR_MORE_DATA))
            break;
        have += n;
        if (error == ERROR_MORE_DATA) {
            /* The message is longer than the room: the next read has its rest. */
            if (room > 1u << 28)
                break;
            room *= 2;
            text = json_room(text, room);
            continue;
        }
        if (have) {
            char *m = json_room(NULL, have);
            memcpy(m, text, have);
            if (!PostMessageW(p->window, WM_PIPE_MESSAGE, have, (LPARAM)m)) {
                free(m);                /* the window is far behind, or gone */
                break;
            }
        }
        have = 0;
    }
    free(text);
}

static DWORD WINAPI keep(void *with)
{
    pipe_link *p = with;
    HANDLE reads = CreateEventW(NULL, TRUE, FALSE, NULL), writes = CreateEventW(NULL, TRUE, FALSE, NULL);
    while (reads && writes && WaitForSingleObject(p->stop, 0) == WAIT_TIMEOUT) {
        HANDLE h = connect_pipe(p->name);
        if (h) {
            EnterCriticalSection(&p->lock);
            drop_out(p);
            if (++p->opened == 0)
                p->opened = 1;
            p->connection = p->opened;
            LeaveCriticalSection(&p->lock);
            if (PostMessageW(p->window, WM_PIPE_OPENED, p->connection, 0))
                converse(p, h, reads, writes);
            EnterCriticalSection(&p->lock);
            p->connection = 0;
            drop_out(p);
            LeaveCriticalSection(&p->lock);
            CloseHandle(h);
            PostMessageW(p->window, WM_PIPE_LOST, 0, 0);
        }
        WaitForSingleObject(p->stop, AGAIN);
    }
    if (reads)
        CloseHandle(reads);
    if (writes)
        CloseHandle(writes);
    return 0;
}

pipe_link *pipe_start(HWND window, const wchar_t *name)
{
    pipe_link *p = json_room(NULL, sizeof *p);
    memset(p, 0, sizeof *p);
    p->window = window;
    if (name)
        _snwprintf_s(p->name, ARRAYSIZE(p->name), _TRUNCATE, L"%s", name);
    else
        usual_name(p->name, ARRAYSIZE(p->name));
    InitializeCriticalSection(&p->lock);
    p->stop = CreateEventW(NULL, TRUE, FALSE, NULL);
    p->wake = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (p->stop && p->wake)
        p->thread = CreateThread(NULL, 0, keep, p, 0, NULL);
    if (!p->thread) {
        pipe_stop(p);
        return NULL;
    }
    return p;
}

void pipe_send(pipe_link *p, unsigned connection, const char *message)
{
    if (!p)
        return;
    EnterCriticalSection(&p->lock);
    if (connection && connection == p->connection && p->waiting < SENDING)
        p->out[p->waiting++] = json_copy_text(message);
    LeaveCriticalSection(&p->lock);
    SetEvent(p->wake);
}

void pipe_stop(pipe_link *p)
{
    if (!p)
        return;
    if (p->thread) {
        SetEvent(p->stop);
        WaitForSingleObject(p->thread, INFINITE);
        CloseHandle(p->thread);
    }
    if (p->stop)
        CloseHandle(p->stop);
    if (p->wake)
        CloseHandle(p->wake);
    drop_out(p);
    DeleteCriticalSection(&p->lock);
    free(p);
}
