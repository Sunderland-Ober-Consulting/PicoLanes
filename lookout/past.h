/* What held lanes, and when: the record that the two larger views draw (spec/monitor.md
   section 8a). What was before the watch began is from Warden's `history` answers; what came
   after is from its events. Nothing here is measured by the monitor. No window. */

#ifndef LOOKOUT_PAST_H
#define LOOKOUT_PAST_H

#include "json.h"

#define PAST_KEPT 7200.0        /* seconds: what Warden keeps, and so the furthest back there is */
#define PAST_SAMPLE 10.0        /* seconds over which Warden averages the machine's load */
#define PAST_JOIN 1.0           /* and how much longer one may be, if the one before ended then */

typedef enum { HELD_UNIT, HELD_TOKEN, HELD_BLOCK, HELD_SERVICE } held_kind;

typedef struct {
    held_kind kind;
    int job;                    /* its place in `job`, or -1 for a service's */
    long long k;
    char *label;                /* the unit's name, the build's, or the service's */
    char *key;                  /* a service's, which no other has; else NULL */
    unsigned long long rows;    /* the lanes it is drawn on: bit 0 is lane 1 */
    int lanes;
    unsigned long long idle;    /* of `rows`, its backstop's: lanes it claims and leaves idle */
    int backstop;               /* and how many of `lanes` those are */
    bool inside;                /* it ran in its job's block, whose lanes are counted already */
    bool failed;                /* it ended, and with a result that is not `pass` or `skip` */
    bool lost;                  /* it ran when its Warden was ended */
    bool guessed;               /* it ended while nothing was heard: `to` is only the latest it can be */
    double from, to;            /* `to` is INFINITY while it runs */
} held;

typedef struct {
    char *id, *name;
    int warden;                 /* an earlier Warden's number, or 0 for the one that answers: each
                                   numbers its jobs from J-1 */
    int place;                  /* an earlier one's colour, a place in the series; else -1, also for
                                   one that ran on under the Warden that answers */
    /* its own row, as an answer gave it (spec/monitor.md section 8a), if it did */
    bool row;
    char *label;                /* or NULL */
    double came, went;          /* `went` is INFINITY while it is there */
} past_job;

/* The budget from a moment on: `lanes` below 0 where no Warden ran. */
typedef struct {
    double when, lanes;
} budget_level;

/* A value from a moment on, until the next that is known; below 0 where none is: the lanes the
   brake held back, and the machine's busy processors (the owner, 2026-12-20). */
typedef struct {
    budget_level *level;
    int levels, room;
} series;

typedef struct {
    bool on;                    /* a view wants it; off, nothing is kept */
    held *item;
    size_t count, room;
    past_job *job;              /* every job that has a record, also those that have gone */
    int jobs, job_room;
    double whole;               /* from when on every record is here */
    double until;               /* and up to when, for a stretch that does not reach to now */
    double since;               /* from when on Warden has any, as it said; or 0 */
    char why[128];              /* why Warden did not answer, if it did not */
    int asked;                  /* the number of the last question, which its answer carries */
    bool waiting;               /* and its answer has not come whole */
    double asked_from;
    double seen;                /* the last moment of which everything was heard */
    double hole, hole_to;       /* a stretch of which nothing was, still to be asked for; or 0 */
    double filling;             /* up to when the question that has no answer yet asks for it; or 0 */
    double asked_at;            /* when the last question was asked, or its last part came */
    double refused;             /* when Warden last refused a question for it; or 0 */
    double refused_span;        /* and how long a view that one was asked for */
    int *place;                 /* where a job's grant stands in `item`, by a hash */
    size_t places;
    budget_level *level;        /* the budget as it was, by time: from answers, and from events */
    int levels, level_room;
    bool levelled;              /* an answer said the levels; an older Warden says none */
    series held_back;           /* the lanes the brake held back: 0 while it was off */
    series busy;                /* the machine's busy processors */
} past;

void past_clear(past *p);       /* nothing is known; `on` stays, and so does the count of questions */
void past_free(past *p);
/* A whole state, with the batches up to `heard` applied to it: what runs is taken from it, and
   everything before `heard` is still to be asked. The state's own `at` is when its watch began, which
   may be long before: a view that draws the past may be opened at any time. */
void past_begin(past *p, const json *state, double heard);
/* A whole state from the Warden that all of this is from, with batches lost before it: what is
   here stays, and the time since the last batch is to be asked for. */
void past_again(past *p, const json *state);
/* One event, before it is applied to the state. */
void past_event(past *p, const json *state, const json *event);
/* After a batch: blocks and services' lanes, which no event of their own says. Their times are
   the batch's, and so up to its interval late; an answer has them right. */
void past_settle(past *p, const json *state, double at);
/* The question about a hole was answered, or refused: it is not asked for again. */
void past_filled(past *p);
/* One part of a `history` answer with `what` `units`. */
void past_answer(past *p, const json *history);
/* Give all that one has to the other, which loses what it had. */
void past_move(past *to, past *from);
void past_drop_old(past *p, double now);

/* The lane-seconds that a job (-1: the services) held between two moments. */
double past_held(const past *p, int job, double from, double to);
/* The budget between `*at` and `to`, a level at a time: the lanes from `*at` on, below 0 where no
   Warden ran or nothing is known, and up to when they stay so, which is where the next begins.
   Without levels from an answer, `today` all through. False when `*at` has reached `to`. */
bool past_level(const past *p, double today, double *at, double to, double *lanes);
/* The mean of a series between `from` and `to`, over the part of it where a value is known; below 0
   where none is. */
double past_series_mean(const series *s, double from, double to);

#endif
