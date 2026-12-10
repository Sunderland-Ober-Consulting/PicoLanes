#include "session.h"

#include "state.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

/* The versions of spec/monitor.md this monitor can do with, the newest first. */
static const char *const KNOWS[] = { "0.14", "0.13", "0.12" };
static const char UNITS[] = "units";   /* and, with a number, of a question about what held them */
static const char PAST[] = "used";      /* the key of the lanes in use over the last ten minutes */

void session_begin(session *s, void (*send)(void *to, const char *message), void *to)
{
    memset(s, 0, sizeof *s);
    s->send = send;
    s->to = to;
    s->asks = KNOWS[0];
    trace_clear(&s->used);
}

static void ask(session *s, double now)
{
    char m[96];
    if (s->once)
        snprintf(m, sizeof m, "{\"t\": \"watch\", \"once\": true}");
    else
        snprintf(m, sizeof m, "{\"t\": \"watch\", \"v\": \"%s\", \"every\": %.2f}", s->asks, SESSION_EVERY);
    s->send(s->to, m);
    s->waiting = true;
    s->asked = now;
}

void session_opened(session *s, double now)
{
    session_lost(s);
    s->exiting = false;
    s->asks = KNOWS[0];         /* another Warden may speak more */
    s->once = false;
    ask(s, now);
}

void session_lost(session *s)
{
    json_free(s->state);
    s->state = NULL;
    s->live = s->waiting = false;
    trace_clear(&s->used);
    colours_clear(&s->colours);         /* another Warden numbers its jobs anew */
    past_clear(&s->past);
}

void session_tick(session *s, double now)
{
    /* With an open watch Warden says what changes, and nothing is asked. `state` is there
       once a first answer has come, so a connection that is gone is asked nothing. */
    if (s->state && !s->live && !s->waiting && now - s->asked >= SESSION_ASK)
        ask(s, now);
    past_drop_old(&s->past, now);
}

/* Whether the state's Warden speaks version 0.`minor` of the text. */
static bool speaks(const json *state, int minor)
{
    const char *spec = json_get_string(state, "spec");
    int major = 0, theirs = 0;
    return spec && sscanf_s(spec, "%d.%d", &major, &theirs) == 2 && (major > 0 || theirs >= minor);
}

static void take_state(session *s, json *state, double now)
{
    json_free(s->state);
    s->state = state;
    colours_settle(&s->colours, state);
    s->waiting = false;
    s->live = json_is(json_get(state, "seq"), JSON_NUMBER);
    s->seq = json_get_number(state, "seq", 0);
    if (!json_is(json_get(state, "at"), JSON_NUMBER))
        json_put(state, "at", json_new_number(now));
    double at = json_get_number(state, "at", now), used = json_get_number(state, "used", 0);
    if (s->past.on)
        past_begin(&s->past, state);
    if (!s->live || !speaks(state, 13)) {
        trace_say(&s->used, at, used);
        return;
    }
    trace_begin(&s->used, at, used);
    char m[128];
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"%s\", \"what\": \"lanes\", \"from\": %.0f, \"step\": %.0f}",
             PAST, trace_from(at), TRACE_STEP);
    s->send(s->to, m);
}

void session_want(session *s, double from)
{
    past *p = &s->past;
    if (!p->on) {
        p->on = true;
        if (s->state)
            past_begin(p, s->state);
    }
    /* Nothing is asked of a Warden that has no more, or keeps none. */
    if (!s->state || !s->live || !speaks(s->state, 13) || p->waiting || from >= p->whole
        || (p->since > 0 && p->whole <= p->since))
        return;
    char m[160];
    p->waiting = true;
    p->asked_from = floor(from);
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"%s%d\", \"what\": \"units\", \"from\": %.0f, \"to\": %.3f}",
             UNITS, ++p->asked, p->asked_from, p->whole);
    s->send(s->to, m);
}

void session_want_none(session *s)
{
    past_clear(&s->past);
    s->past.on = false;
}

/* Whether the message answers the last question about what held lanes. */
static bool is_past(const session *s, const json *m)
{
    char key[32];
    snprintf(key, sizeof key, "%s%d", UNITS, s->past.asked);
    return s->past.waiting && json_is_text(json_get(m, "key"), key);
}

static void take_no(session *s, const json *no, double now)
{
    if (is_past(s, no)) {
        s->past.waiting = false;
        s->past.since = s->past.whole;
    }
    if (!s->waiting || json_get(no, "key"))
        return;                 /* not the watch, but the past was refused: there is none to show */
    const json *theirs = json_get(no, "speaks");
    const char *next = NULL;
    bool older = false;
    for (size_t i = 0; i < sizeof KNOWS / sizeof *KNOWS && !next; i++) {
        for (size_t n = 0; older && n < json_count(theirs); n++)
            if (json_is_text(theirs->item[n], KNOWS[i]))
                next = KNOWS[i];
        if (strcmp(KNOWS[i], s->asks) == 0)
            older = true;       /* only those after the one that was refused */
    }
    if (next)
        s->asks = next;
    else
        s->once = true;
    ask(s, now);
}

static bool take_events(session *s, json *batch, double now)
{
    if (!s->live)
        return false;           /* a state was asked for anew, and this is from before it */
    double seq = json_get_number(batch, "seq", -1);
    if (seq != s->seq + 1) {
        /* A batch is missing: what is held is not Warden's state. */
        s->live = false;
        ask(s, now);
        return false;
    }
    s->seq = seq;
    const json *events = json_get_array(batch, "events");
    for (size_t i = 0; i < json_count(events); i++) {
        json *event = events->item[i];
        const json *used = json_get(event, "used");
        if (json_is_text(json_get(event, "e"), "lanes") && json_is(used, JSON_NUMBER))
            trace_say(&s->used, json_get_number(event, "at", now), used->number);
        if (json_is_text(json_get(event, "e"), "warden") && json_get_true(event, "exiting"))
            s->exiting = true;
        past_event(&s->past, s->state, event);
        state_apply(s->state, event);
    }
    colours_settle(&s->colours, s->state);
    past_settle(&s->past, s->state, json_get_number(batch, "at", now));
    return true;
}

bool session_message(session *s, const char *text, size_t length, double now)
{
    json *m = json_parse(text, length);
    const char *kind = json_get_string(m, "t");
    bool changed = false;
    if (!kind) {
        /* no message of Warden's: passed over */
    } else if (strcmp(kind, "state") == 0) {
        take_state(s, m, now);
        return true;
    } else if (strcmp(kind, "events") == 0) {
        changed = take_events(s, m, now);
    } else if (strcmp(kind, "no") == 0) {
        take_no(s, m, now);
    } else if (strcmp(kind, "history") == 0 && json_is_text(json_get(m, "key"), PAST)) {
        trace_past(&s->used, m);
        changed = true;
    } else if (strcmp(kind, "history") == 0 && is_past(s, m)) {
        past_answer(&s->past, m);
        for (int i = 0; i < s->past.jobs; i++)
            colours_give(&s->colours, s->state, s->past.job[i].id);
        changed = true;
    }
    json_free(m);
    return changed;
}
