/* The tests of `pipe.c`, the connection's thread (the review of 0.17.2, LO-5): a window that is
   only for messages, and the other end of a pipe of the test's own in place of Warden. Exits
   with 1 if anything is not as it should be. */

#include "../json.h"
#include "../pipe.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int checks, faults;

#define CHECK(is) check((is), #is, __LINE__)

static void check(bool is, const char *what, int line)
{
    checks++;
    if (!is) {
        faults++;
        printf("pipes.c:%d: not so: %s\n", line, what);
    }
}

/* What the window was told, in order. */
static struct {
    int opened, lost, messages;
    unsigned connection;
    char *last;
    size_t length;
} told;

static LRESULT CALLBACK on_message(HWND window, UINT message, WPARAM w, LPARAM l)
{
    switch (message) {
    case WM_PIPE_OPENED:
        told.opened++;
        told.connection = (unsigned)w;
        return 0;
    case WM_PIPE_LOST:
        told.lost++;
        return 0;
    case WM_PIPE_MESSAGE:
        told.messages++;
        free(told.last);
        told.last = (char *)l;
        told.length = (size_t)w;
        return 0;
    }
    return DefWindowProcW(window, message, w, l);
}

/* Pump the window's messages until `done` says so or `ms` have passed. */
static bool pump_until(bool (*done)(void), DWORD ms)
{
    DWORD end = GetTickCount() + ms;
    while (!done()) {
        DWORD now = GetTickCount();
        if ((LONG)(end - now) <= 0)
            return false;
        MsgWaitForMultipleObjects(0, NULL, FALSE, end - now, QS_ALLINPUT);
        MSG m;
        while (PeekMessageW(&m, NULL, 0, 0, PM_REMOVE))
            DispatchMessageW(&m);
    }
    return true;
}

static int wanted;
static bool opened_enough(void) { return told.opened >= wanted; }
static bool lost_enough(void) { return told.lost >= wanted; }
static bool messages_enough(void) { return told.messages >= wanted; }

static bool heard(const char *got, DWORD n, const char *text)
{
    return n == strlen(text) && memcmp(got, text, n) == 0;
}

static HANDLE serve(const wchar_t *name)
{
    return CreateNamedPipeW(name, PIPE_ACCESS_DUPLEX, PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT,
                            PIPE_UNLIMITED_INSTANCES, 1 << 16, 1 << 16, 0, NULL);
}

/* Write one message of `n` bytes from Warden's end while the window takes what comes. */
static void say(HANDLE h, size_t n)
{
    char *m = malloc(n);
    for (size_t i = 0; i < n; i++)
        m[i] = (char)('a' + i % 26);
    if (n >= 2) {
        m[0] = '{';
        m[n - 1] = '}';
    }
    DWORD wrote = 0;
    int before = told.messages;
    CHECK(WriteFile(h, m, (DWORD)n, &wrote, NULL) && wrote == n);
    wanted = before + 1;
    CHECK(pump_until(messages_enough, 10000));
    CHECK(told.length == n && told.last && memcmp(told.last, m, n) == 0);
    free(m);
}

/* The usual pipe is the account's, whatever the shell's variables say (the review of 0.17.2, PL-10). */
static void usual(void)
{
    static const wchar_t *const SAY[] = { L"LOGNAME", L"USER", L"LNAME", L"USERNAME" };
    wchar_t account[257], want[300], got[300];
    DWORD n = ARRAYSIZE(account);
    CHECK(GetUserNameW(account, &n));
    _snwprintf_s(want, ARRAYSIZE(want), _TRUNCATE, L"\\\\.\\pipe\\warden.%s", account);
    SetEnvironmentVariableW(L"WARDEN_PIPE", NULL);
    for (int i = 0; i < 4; i++)
        SetEnvironmentVariableW(SAY[i], L"somebody-else");
    pipe_usual_name(got, ARRAYSIZE(got));
    CHECK(wcscmp(got, want) == 0);
    SetEnvironmentVariableW(L"WARDEN_PIPE", L"named");
    pipe_usual_name(got, ARRAYSIZE(got));
    CHECK(wcscmp(got, L"named") == 0);
}

int main(void)
{
    usual();
    wchar_t name[96];
    _snwprintf_s(name, ARRAYSIZE(name), _TRUNCATE, L"\\\\.\\pipe\\lookout-pipe-test-%lu", GetCurrentProcessId());
    WNDCLASSW c = { .lpfnWndProc = on_message, .hInstance = GetModuleHandleW(NULL), .lpszClassName = L"lookout-pipe-test" };
    RegisterClassW(&c);
    HWND window = CreateWindowExW(0, c.lpszClassName, L"", 0, 0, 0, 0, 0, HWND_MESSAGE, NULL, c.hInstance, NULL);
    CHECK(window != NULL);

    /* Nobody listens yet: the thread tries again, and says nothing meanwhile. */
    pipe_link *p = pipe_start(window, name);
    CHECK(p != NULL);
    wanted = 1;
    CHECK(!pump_until(opened_enough, 300));

    HANDLE h = serve(name);
    CHECK(h != INVALID_HANDLE_VALUE);
    CHECK(ConnectNamedPipe(h, NULL) || GetLastError() == ERROR_PIPE_CONNECTED);
    CHECK(pump_until(opened_enough, 10000) && told.connection == 1);

    /* Messages of every size about the reader's steps of 64 KiB, and one of 5 MB, come whole. */
    static const size_t SIZES[] = { 2, 65535, 65536, 65537, 200000, 5u << 20 };
    for (size_t i = 0; i < ARRAYSIZE(SIZES); i++)
        say(h, SIZES[i]);

    /* What the window sends comes to Warden as one message each. */
    pipe_send(p, told.connection, "{\"t\": \"ping\", \"key\": \"one\"}");
    pipe_send(p, told.connection, "{\"t\": \"ping\", \"key\": \"two\"}");
    char got[128];
    DWORD n = 0;
    CHECK(ReadFile(h, got, sizeof got, &n, NULL) && heard(got, n, "{\"t\": \"ping\", \"key\": \"one\"}"));
    CHECK(ReadFile(h, got, sizeof got, &n, NULL) && heard(got, n, "{\"t\": \"ping\", \"key\": \"two\"}"));

    /* Warden goes: the window is told, and the thread connects again when one listens. */
    DisconnectNamedPipe(h);
    CloseHandle(h);
    wanted = 1;
    CHECK(pump_until(lost_enough, 10000));
    h = serve(name);
    CHECK(ConnectNamedPipe(h, NULL) || GetLastError() == ERROR_PIPE_CONNECTED);
    wanted = 2;
    CHECK(pump_until(opened_enough, 10000) && told.connection == 2);
    /* What is sent for the connection that is gone is dropped; for the new one it goes. */
    pipe_send(p, 1, "{\"t\": \"old\"}");
    pipe_send(p, 2, "{\"t\": \"new\"}");
    CHECK(ReadFile(h, got, sizeof got, &n, NULL) && heard(got, n, "{\"t\": \"new\"}"));
    say(h, 10);

    /* The program ends while connected: the thread ends at once, though Warden says nothing. */
    DWORD t0 = GetTickCount();
    pipe_stop(p);
    CHECK(GetTickCount() - t0 < 3000);
    CloseHandle(h);
    free(told.last);
    DestroyWindow(window);
    printf("%d checks, %d not as they should be\n", checks, faults);
    return faults ? 1 : 0;
}
