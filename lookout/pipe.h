/* The connection to Warden's named pipe, kept by a thread of its own, so that neither a wait
   for a message nor a Warden that does not read ever holds the window up. The thread connects,
   connects again when the pipe has ended, and posts what comes to the window. */

#ifndef LOOKOUT_PIPE_H
#define LOOKOUT_PIPE_H

#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define WM_PIPE_OPENED (WM_APP + 1)     /* wParam: the connection's number, for `pipe_send` */
#define WM_PIPE_MESSAGE (WM_APP + 2)    /* wParam: its length; lParam: its text, to be freed */
#define WM_PIPE_LOST (WM_APP + 3)

typedef struct pipe_link pipe_link;

/* The usual pipe's name, into `to` with room for `room` characters. */
void pipe_usual_name(wchar_t *to, DWORD room);

/* `name` is the pipe's, or NULL for the usual one: `WARDEN_PIPE`, or the user's. NULL if no
   thread could be started. */
pipe_link *pipe_start(HWND window, const wchar_t *name);
/* Queue a message for the connection of that number. Dropped if that one is gone. */
void pipe_send(pipe_link *p, unsigned connection, const char *message);
void pipe_stop(pipe_link *p);

#endif
