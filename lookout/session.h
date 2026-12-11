/* The conversation with one Warden: what is asked, and what is done with each message that
   comes (spec/monitor.md sections 3, 5 and 7). It knows no pipe: it is given each message and
   the time, and hands what it wants sent to `send`. `python/drover/monitor.py`, `Monitor`, is
   the same in Python. No window. */

#ifndef LOOKOUT_SESSION_H
#define LOOKOUT_SESSION_H

#include "day.h"
#include "json.h"
#include "past.h"
#include "picture.h"
#include "trace.h"

#define SESSION_EVERY 0.25      /* seconds between batches, as asked of Warden */
#define SESSION_ASK 1.0         /* seconds between requests under a Warden with no open watch */

typedef struct {
    void (*send)(void *to, const char *message);
    void *to;
    json *state;                /* as Warden said it, with every batch applied; or NULL */
    bool live;                  /* the watch is open: the state changes by Warden's batches */
    bool exiting;               /* Warden said that it is about to exit */
    trace used;
    colours colours;            /* of every job that has been in the state */
    past past;                  /* what held lanes, for the views that draw it: up to now */
    past back;                  /* and a stretch of it from further back, once a view is there */
    past coming;                /* the next such stretch, while it is asked for */
    day day;                    /* the lanes in use over hours, once a view shows so long a time */
    /* the rest is the conversation's own */
    double seq;
    const char *asks;           /* the version asked for */
    bool once;                  /* no version is spoken by both: the state is asked for whole */
    bool waiting;               /* a state was asked for and has not come */
    double asked;               /* when */
} session;

void session_begin(session *s, void (*send)(void *to, const char *message), void *to);
void session_opened(session *s, double now);            /* a connection is there */
void session_lost(session *s);                          /* and it is gone */
/* One message of the pipe. True if what is shown may have changed. */
bool session_message(session *s, const char *text, size_t length, double now);
/* A view draws the past from the moment `from` on: it is kept from here on, and asked for as far
   as it is not there. With `session_want_none`, no view does. */
void session_want(session *s, double from);
void session_want_none(session *s);
/* What a view that shows the time between two moments draws from; what is missing is asked for.
   Further back than Warden's memory goes, that is a stretch from its history on disk, and the
   one before it until it has come. */
const past *session_view(session *s, double from, double to, double now);
/* The same for a view of more than two hours: the lanes in use in steps, asked for again as the view
   moves, and at now as time goes. */
const day *session_day(session *s, double from, double to, double now);
/* From when on there is anything to see, or 0 while that is not known. */
double session_since(const session *s, double now);
void session_tick(session *s, double now);              /* every second or so */

#endif
