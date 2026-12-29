#include "session.h"

#include "state.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

/* The versions of spec/monitor.md this monitor can do with, the newest first. */
static const char *const KNOWS[] = { "0.21", "0.17", "0.16", "0.15", "0.14", "0.13", "0.12" };
static const char FAR[] = "far";       /* the same for a stretch from the history on disk */
static const char DAY[] = "day";       /* and for the lanes in use over hours */
static const char UNITS[] = "units";   /* and, with a number, of a question about what held them */
static const char WHY[] = "why";       /* and, with a number, of what kept the machine busy */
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
    s->unread = false;
}

void session_opened(session *s, double now)
{
    session_lost(s);
    s->open = true;
    s->heard = s->pinged = now;
    s->exiting = false;
    s->asks = KNOWS[0];         /* another Warden may speak more */
    s->once = false;
    ask(s, now);
}

void session_lost(session *s)
{
    colours_lost(&s->colours, s->state);        /* another Warden may number its jobs anew */
    json_free(s->state);
    s->state = NULL;
    s->live = s->waiting = s->open = s->unread = false;
    trace_clear(&s->used);
    past_clear(&s->past);
    past_clear(&s->back);
    past_clear(&s->coming);
    day_clear(&s->day);
    causes_clear(&s->causes);
}

/* A question whose answer has not come in SESSION_ANSWER is let go, so that it is asked again: an
   answer that was lost, or could not be read, would otherwise be waited for as long as the
   connection lasts (the review of 0.17.2, LO-2). A late answer has the old question's key. */
static void give_up(past *p, double now)
{
    if (p->waiting && !p->asked_at)
        p->asked_at = now;
    if (p->waiting && now - p->asked_at >= SESSION_ANSWER) {
        p->waiting = false;
        p->filling = 0;
    }
    if (p->refused && now - p->refused >= SESSION_RETRY)
        p->refused = 0;
}

void session_tick(session *s, double now)
{
    /* With an open watch Warden says what changes, and nothing is asked. `state` is there
       once a first answer has come, so a connection that is gone is asked nothing. */
    if (s->state && !s->live && !s->waiting && now - s->asked >= SESSION_ASK)
        ask(s, now);
    else if (s->open && s->waiting && now - s->asked >= SESSION_ANSWER)
        ask(s, now);
    give_up(&s->past, now);
    give_up(&s->coming, now);
    if (s->day.waiting && now - s->day.asked_at >= SESSION_ANSWER)
        s->day.waiting = false;
    if (s->day.refused && now - s->day.refused >= SESSION_RETRY) {
        s->day.refused = 0;
        s->day.asked_step = 0;          /* so that the same view is asked for again */
    }
    /* Batches come only on a change: a ping tells a quiet Warden from one that hangs with its
       pipe open (the review of 0.17.2, LO-4; the owner, 2026-12-12). */
    if (s->live && now - s->pinged >= SESSION_PING) {
        s->send(s->to, "{\"t\": \"ping\", \"key\": \"alive\"}");
        s->pinged = now;
    }
    past_drop_old(&s->past, now);
}

double session_unheard(const session *s, double now)
{
    return s->open && now - s->heard >= SESSION_QUIET ? now - s->heard : 0;
}

const char *session_absent(const session *s)
{
    if (!s->open || s->state)
        return NULL;
    return s->unread ? "Warden's answer could not be read" : "Waiting for Warden's answer";
}

/* Whether the state's Warden speaks version 0.`minor` of the text. */
static bool speaks(const json *state, int minor)
{
    const char *spec = json_get_string(state, "spec");
    int major = 0, theirs = 0;
    return spec && sscanf_s(spec, "%d.%d", &major, &theirs) == 2 && (major > 0 || theirs >= minor);
}

/* The colours of earlier Wardens' jobs. They are looked up anew when a job is learnt of, since
   one that ran on across a swap may join the new Warden after its past was read. */
static void place_earlier(session *s)
{
    past *all[] = { &s->past, &s->back, &s->coming };
    for (int a = 0; a < 3; a++)
        for (int i = 0; i < all[a]->jobs; i++) {
            past_job *j = &all[a]->job[i];
            if (j->warden)
                j->place = colours_earlier(&s->colours, s->state, j->warden, j->id, j->name);
        }
}

static void take_state(session *s, json *state, double now)
{
    json_free(s->state);
    s->state = state;
    if (colours_settle(&s->colours, state))
        place_earlier(s);
    s->waiting = false;
    s->live = json_is(json_get(state, "seq"), JSON_NUMBER);
    s->pinged = now;            /* a watch is pinged from its state on */
    s->seq = json_get_number(state, "seq", 0);
    if (!json_is(json_get(state, "at"), JSON_NUMBER))
        json_put(state, "at", json_new_number(now));
    double at = json_get_number(state, "at", now), used = json_get_number(state, "used", 0);
    s->at = at;
    if (s->past.on && s->past.whole > 0)
        past_again(&s->past, state);    /* the same Warden: with another, all was let go */
    else if (s->past.on)
        past_begin(&s->past, state, at);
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

/* Whether this Warden keeps a history on disk (section 8d). */
static bool has_store(const session *s)
{
    return json_is(json_get(s->state, "store"), JSON_OBJECT);
}

void session_want(session *s, double from)
{
    past *p = &s->past;
    if (!p->on) {
        p->on = true;
        if (s->state)
            past_begin(p, s->state, s->at);
    }
    /* Nothing is asked of a Warden that has no more, or keeps none. */
    if (!s->state || !s->live || !speaks(s->state, 13) || p->waiting || p->refused
        || (!p->hole && (from >= p->whole || (p->since > 0 && p->whole <= p->since))))
        return;
    char m[160];
    p->waiting = true;
    p->asked_at = 0;                /* the tick that first sees it waiting sets it */
    p->filling = p->hole ? p->hole_to : 0;
    p->asked_from = floor(p->hole ? p->hole : from);
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"%s%d\", \"what\": \"units\", \"from\": %.0f, \"to\": %.3f%s}",
             UNITS, ++p->asked, p->asked_from, p->hole ? p->hole_to : p->whole, has_store(s) ? ", \"earlier\": true" : "");
    s->send(s->to, m);
}

void session_want_none(session *s)
{
    past_clear(&s->past);
    past_clear(&s->back);
    past_clear(&s->coming);
    day_clear(&s->day);
    s->past.on = false;
}

double session_since(const session *s, double now)
{
    double memory = now - PAST_KEPT, since = s->past.since > 0 ? s->past.since : s->day.since;
    return since > 0 && (has_store(s) || since > memory) ? since : memory;
}

const past *session_view(session *s, double from, double to, double now)
{
    double span = to - from, memory = now - PAST_KEPT;
    /* A view of the last two hours slides along their edge: a little before it is near too. */
    if (!has_store(s) || from >= memory - 30) {
        double more = from - span / 4;      /* so that a step back finds it there */
        session_want(s, more > memory ? more : memory);
        return &s->past;
    }
    past *c = &s->coming;
    /* A refused stretch is held as one with nothing in it and why, and is asked for again in a
       shorter view, or after a while (the review of 0.17.2, LO-3). */
    const past *b = &s->back;
    bool again = b->refused && (span < b->refused_span * 0.75 || now - b->refused >= SESSION_RETRY);
    if (s->live && !c->waiting && (from < b->whole || to > b->until || again)) {
        char m[160];
        c->waiting = true;
        c->asked_at = now;
        c->refused_span = span;         /* the view's: what a refusal of it is held to */
        c->asked_from = floor(from - span / 4);
        c->until = to + span / 4 < now ? to + span / 4 : now;
        snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"%s%d\", \"what\": \"units\", \"from\": %.0f,"
                 " \"to\": %.3f, \"earlier\": true}", FAR, ++c->asked, c->asked_from, c->until);
        s->send(s->to, m);
    }
    return &s->back;
}

const day *session_day(session *s, double from, double to, double now)
{
    day *d = &s->day;
    double span = to - from, step = day_step(span), late = step > 30 ? step : 30;
    if (to > now)
        to = now;
    if (!s->state || !s->live || !speaks(s->state, 13) || d->waiting
        || (d->asked_step == step && from >= d->asked_from && to <= d->asked_to + late))
        return d;
    char m[192];
    d->waiting = true;
    d->asked_at = now;
    /* Steps that begin at the same moments whatever the view's: the picture moves and its
       figures do not change. */
    d->asked_from = floor((from - span / 4) / step) * step;
    d->asked_to = to + span / 4 < now ? to + span / 4 : now;
    d->asked_step = step;
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"%s%d\", \"what\": \"lanes\", \"from\": %.0f,"
             " \"to\": %.3f, \"step\": %.0f%s}", DAY, ++d->asked, d->asked_from, d->asked_to, step,
             has_store(s) ? ", \"earlier\": true" : "");
    s->send(s->to, m);
    return d;
}

bool session_ask_causes(session *s, double at, double about, double now)
{
    causes *c = &s->causes;
    causes_clear(c);
    c->at = at;
    c->about = about > CAUSES_ABOUT ? about : CAUSES_ABOUT;
    if (!s->state || !s->live)
        return false;
    char m[192];
    c->waiting = true;
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"%s%d\", \"what\": \"causes\", \"from\": %.3f, \"to\": %.3f%s}",
             WHY, ++c->asked, at - c->about, at + c->about < now ? at + c->about : now, has_store(s) ? ", \"earlier\": true" : "");
    s->send(s->to, m);
    return true;
}

static bool answers_why(const causes *c, const json *m)
{
    char key[32];
    snprintf(key, sizeof key, "%s%d", WHY, c->asked);
    return c->waiting && json_is_text(json_get(m, "key"), key);
}

static bool answers_day(const day *d, const json *m)
{
    char key[32];
    snprintf(key, sizeof key, "%s%d", DAY, d->asked);
    return d->waiting && json_is_text(json_get(m, "key"), key);
}

/* Whether the message answers the last question that was asked for `p`. */
static bool answers(const past *p, const char *name, const json *m)
{
    char key[32];
    snprintf(key, sizeof key, "%s%d", name, p->asked);
    return p->waiting && json_is_text(json_get(m, "key"), key);
}

static void take_past(session *s, past *p, const json *m)
{
    past_answer(p, m);
    for (int i = 0; i < p->jobs; i++)
        if (!p->job[i].warden)
            colours_give(&s->colours, s->state, p->job[i].id, p->job[i].name);
    place_earlier(s);
    if (p == &s->coming && !p->waiting)
        past_move(&s->back, p);
}

/* Returns whether there is anything new to show. */
static bool take_no(session *s, const json *no, double now)
{
    bool past = answers(&s->coming, FAR, no) || answers(&s->past, UNITS, no);
    if (answers(&s->coming, FAR, no)) {
        /* There is nothing to show of that stretch but why; and it is not asked for again. */
        const char *why = json_get_string(no, "why");
        snprintf(s->coming.why, sizeof s->coming.why, "%s", why ? why : "Warden did not answer");
        s->coming.waiting = false;
        s->coming.whole = s->coming.asked_from;
        s->coming.refused = now;
        past_move(&s->back, &s->coming);
    }
    if (answers_why(&s->causes, no))
        causes_clear(&s->causes);       /* a Warden from before it keeps none */
    if (answers_day(&s->day, no)) {
        const char *why = json_get_string(no, "why");
        snprintf(s->day.why, sizeof s->day.why, "%s", why ? why : "Warden did not answer");
        s->day.waiting = false;
        s->day.refused = now;
        past = true;
    }
    if (answers(&s->past, UNITS, no)) {
        /* Not taken as "there is nothing before": a refusal says only that it was not answered
           now, and the stretch is asked for again after a while (the review of 0.17.2, LO-3). */
        s->past.waiting = false;
        past_filled(&s->past);
        if (!s->past.filling)
            s->past.refused = now;
        s->past.filling = 0;
    }
    if (!s->waiting || json_get(no, "key"))
        return past;                 /* not the watch, but the past was refused: there is none to show */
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
    if (s->once)
        return past;        /* refused as asked once too: asked again after SESSION_ANSWER, not at
                               once in a loop at the pipe's speed (the review of 0.17.2, LO-9) */
    if (next)
        s->asks = next;
    else
        s->once = true;
    ask(s, now);
    return past;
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
    if (colours_settle(&s->colours, s->state))
        place_earlier(s);
    s->at = json_get_number(batch, "at", now);
    past_settle(&s->past, s->state, s->at);
    return true;
}

bool session_message(session *s, const char *text, size_t length, double now)
{
    json *m = json_parse(text, length);
    s->heard = now;             /* whatever it is: Warden is there */
    const char *kind = json_get_string(m, "t");
    bool changed = false;
    if (!m) {
        s->unread = true;       /* said while no state is there (LO-2); asked again by the tick */
    } else if (!kind) {
        /* no message of Warden's: passed over */
    } else if (strcmp(kind, "state") == 0) {
        take_state(s, m, now);
        return true;
    } else if (strcmp(kind, "events") == 0) {
        changed = take_events(s, m, now);
    } else if (strcmp(kind, "no") == 0) {
        changed = take_no(s, m, now);
    } else if (strcmp(kind, "history") == 0 && json_is_text(json_get(m, "key"), PAST)) {
        trace_past(&s->used, m);
        changed = true;
    } else if (strcmp(kind, "history") == 0 && answers_why(&s->causes, m)) {
        causes_clear(&s->causes);
        s->causes.answer = m;           /* kept: it is not freed here */
        return false;
    } else if (strcmp(kind, "history") == 0 && answers_day(&s->day, m)) {
        day_answer(&s->day, m);
        changed = true;
    } else if (strcmp(kind, "history") == 0 && answers(&s->past, UNITS, m)) {
        s->past.asked_at = now;
        take_past(s, &s->past, m);
        changed = true;
    } else if (strcmp(kind, "history") == 0 && answers(&s->coming, FAR, m)) {
        s->coming.asked_at = now;
        take_past(s, &s->coming, m);
        changed = true;
    }
    json_free(m);
    return changed;
}
