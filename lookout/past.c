#include "past.h"

#include "state.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#define BLOCK (-2)              /* the `k` of a job's block */

static double least(double a, double b)
{
    return a < b ? a : b;
}

static double most(double a, double b)
{
    return a > b ? a : b;
}

/* ------------------------------------------------------------------ finding a grant */

static size_t place_for(const past *p, int job, long long k)
{
    unsigned long long h = ((unsigned long long)job * 0x9E3779B97F4A7C15ULL) ^ ((unsigned long long)k * 0xC2B2AE3D27D4EB4FULL);
    size_t i = (size_t)(h ^ h >> 29) & (p->places - 1);
    while (p->place[i] >= 0 && (p->item[p->place[i]].job != job || p->item[p->place[i]].k != k))
        i = (i + 1) & (p->places - 1);
    return i;
}

/* A grant of a job, or its block; or NULL. */
static held *find(const past *p, int job, long long k)
{
    if (job < 0 || !p->places)
        return NULL;
    int at = p->place[place_for(p, job, k)];
    return at >= 0 ? &p->item[at] : NULL;
}

static void index_all(past *p, size_t places)
{
    p->places = places;
    p->place = json_room(p->place, places * sizeof *p->place);
    for (size_t i = 0; i < places; i++)
        p->place[i] = -1;
    for (size_t i = 0; i < p->count; i++)
        if (p->item[i].job >= 0)
            p->place[place_for(p, p->item[i].job, p->item[i].k)] = (int)i;
}

static held *add(past *p, held h, const char *label, const char *key)
{
    if (p->count == p->room) {
        p->room = p->room ? p->room * 2 : 256;
        p->item = json_room(p->item, p->room * sizeof *p->item);
    }
    h.label = json_copy_text(label ? label : "?");
    h.key = key ? json_copy_text(key) : NULL;
    p->item[p->count++] = h;
    if (p->count * 2 > p->places)
        index_all(p, p->places ? p->places * 2 : 1024);
    else if (h.job >= 0)
        p->place[place_for(p, h.job, h.k)] = (int)(p->count - 1);
    return &p->item[p->count - 1];
}

static int job_of(past *p, int warden, const char *id, const char *name)
{
    if (!id)
        return -1;
    for (int i = p->jobs; i-- > 0;)
        if (p->job[i].warden == warden && strcmp(p->job[i].id, id) == 0)
            return i;
    if (p->jobs == p->job_room) {
        p->job_room = p->job_room ? p->job_room * 2 : 16;
        p->job = json_room(p->job, (size_t)p->job_room * sizeof *p->job);
    }
    p->job[p->jobs] = (past_job){ json_copy_text(id), json_copy_text(name ? name : "?"), warden, -1 };
    return p->jobs++;
}

/* ------------------------------------------------------------------ the budget as it was */

/* The budget is `lanes` from `when` on, until the next level that is known. */
static void put_level(past *p, double when, double lanes)
{
    int at = p->levels;
    while (at > 0 && p->level[at - 1].when > when)
        at--;
    if (at > 0 && p->level[at - 1].when == when) {
        p->level[at - 1].lanes = lanes;
        return;
    }
    if (at > 0 && p->level[at - 1].lanes == lanes && at == p->levels)
        return;                 /* the same as before: no change */
    if (p->levels == p->level_room) {
        p->level_room = p->level_room ? p->level_room * 2 : 16;
        p->level = json_room(p->level, (size_t)p->level_room * sizeof *p->level);
    }
    memmove(&p->level[at + 1], &p->level[at], (size_t)(p->levels - at) * sizeof *p->level);
    p->level[at] = (budget_level){ when, lanes };
    p->levels++;
}

static void series_put(series *s, double when, double value);
static double held_back(const json *brake);
static void machine_of(past *p, const json *machine);

/* The state's budget, from the moment `at` on. */
static void level_of_state(past *p, const json *state, double at)
{
    const json *budget = json_get(state, "budget");
    if (json_is(budget, JSON_NUMBER))
        put_level(p, at, budget->number);
    series_put(&p->held_back, at, held_back(json_get(state, "brake")));
    machine_of(p, json_get(state, "machine"));
}

/* An answer's levels for the stretch from `from` to `to` replace what is known of it. The first is
   the one in force at `from`, and may have begun before it; with none, nothing is known there. */
static void take_levels(past *p, const json *list, double from, double to)
{
    int kept = 0;
    for (int i = 0; i < p->levels; i++)
        if (p->level[i].when < from || p->level[i].when >= to)
            p->level[kept++] = p->level[i];
    p->levels = kept;
    bool first = true;
    for (size_t i = 0; i < json_count(list); i++) {
        const json *one = list->item[i];
        if (json_count(one) != 2 || !json_is(one->item[0], JSON_NUMBER))
            continue;
        double when = one->item[0]->number, lanes = json_is(one->item[1], JSON_NUMBER) ? one->item[1]->number : -1;
        if (first && when > from)
            put_level(p, from, -1);
        first = false;
        put_level(p, when > from ? when : from, lanes);
    }
    if (first)
        put_level(p, from, -1);
    p->levelled = true;
}

/* ------------------------------------------------------------------ the brake and the load */

/* `value` from `when` on, until the next that is known. */
static void series_put(series *s, double when, double value)
{
    int at = s->levels;
    while (at > 0 && s->level[at - 1].when > when)
        at--;
    if (at > 0 && s->level[at - 1].when == when) {
        s->level[at - 1].lanes = value;
        return;
    }
    if (at > 0 && s->level[at - 1].lanes == value && at == s->levels)
        return;
    if (s->levels == s->room) {
        s->room = s->room ? s->room * 2 : 16;
        s->level = json_room(s->level, (size_t)s->room * sizeof *s->level);
    }
    memmove(&s->level[at + 1], &s->level[at], (size_t)(s->levels - at) * sizeof *s->level);
    s->level[at] = (budget_level){ when, value };
    s->levels++;
}

/* What is known from `from` to `to` goes, for an answer to say it again. */
static void series_cut(series *s, double from, double to)
{
    int kept = 0;
    for (int i = 0; i < s->levels; i++)
        if (s->level[i].when < from || s->level[i].when >= to)
            s->level[kept++] = s->level[i];
    s->levels = kept;
}

/* Of what is before `before`, only the value in force then is kept. */
static void series_trim(series *s, double before)
{
    int first = 0;
    while (first + 1 < s->levels && s->level[first + 1].when <= before)
        first++;
    if (first) {
        memmove(s->level, s->level + first, (size_t)(s->levels - first) * sizeof *s->level);
        s->levels -= first;
    }
}

/* A sample of the machine's busy processors, over the PAST_SAMPLE seconds before `when`; back to
   the last one's end if that is nearer, or up to PAST_JOIN further: Warden looks every quarter of
   a second, and averages from the one before. An answer about the past puts one before those
   that are here: the next then begins where this one ends, by the same rule. */
static void put_sample(series *s, double when, double busy)
{
    double from = when - PAST_SAMPLE;
    int at = s->levels;
    while (at > 0 && s->level[at - 1].when >= when)
        at--;
    if (at > 0 && s->level[at - 1].lanes < 0 && s->level[at - 1].when >= from - PAST_JOIN)
        from = s->level[at - 1].when;
    bool joined = at < s->levels && s->level[at].lanes >= 0 && s->level[at].when <= when + PAST_JOIN;
    if (joined)
        s->level[at].when = when;
    series_put(s, from, busy);
    if (!joined)
        series_put(s, when, -1);
}

/* The lanes the brake holds back, as Warden's `brake` says: none while it is off, and nothing
   known from a Warden that has none. */
static double held_back(const json *brake)
{
    if (!json_is(brake, JSON_OBJECT))
        return -1;
    return json_get_true(brake, "on") ? json_get_number(brake, "held", 0) : 0;
}

static void machine_of(past *p, const json *machine)
{
    const json *busy = json_get(machine, "busy"), *at = json_get(machine, "at");
    if (json_is(busy, JSON_NUMBER) && json_is(at, JSON_NUMBER))
        put_sample(&p->busy, at->number, busy->number);
}

/* An answer's brake and load for the stretch from `from` to `to` replace what is known of it. */
static void take_brakes(past *p, const json *brakes, const json *busy, double from, double to)
{
    if (json_is(brakes, JSON_ARRAY)) {
        series_cut(&p->held_back, from, to);
        bool first = true;
        for (size_t i = 0; i < json_count(brakes); i++) {
            const json *one = brakes->item[i];
            if (json_count(one) != 3 || !json_is(one->item[0], JSON_NUMBER))
                continue;
            double when = one->item[0]->number;
            double v = json_is(one->item[1], JSON_TRUE) ? (json_is(one->item[2], JSON_NUMBER) ? one->item[2]->number : 0)
                     : json_is(one->item[1], JSON_FALSE) ? 0 : -1;
            if (first && when > from)
                series_put(&p->held_back, from, -1);
            first = false;
            series_put(&p->held_back, when > from ? when : from, v);
        }
        if (first)
            series_put(&p->held_back, from, -1);
    }
    if (json_is(busy, JSON_ARRAY)) {
        series_cut(&p->busy, from - PAST_SAMPLE, to);
        for (size_t i = 0; i < json_count(busy); i++) {
            const json *one = busy->item[i];
            if (json_count(one) == 2 && json_is(one->item[0], JSON_NUMBER) && json_is(one->item[1], JSON_NUMBER))
                put_sample(&p->busy, one->item[0]->number, one->item[1]->number);
        }
    }
}

double past_series_mean(const series *s, double from, double to)
{
    double sum = 0, known = 0;
    int next = s->levels;
    while (next > 0 && s->level[next - 1].when > from)
        next--;
    for (double at = from; at < to;) {
        double value = next > 0 ? s->level[next - 1].lanes : -1;
        double end = next < s->levels && s->level[next].when < to ? s->level[next].when : to;
        if (value >= 0) {
            sum += (end - at) * value;
            known += end - at;
        }
        at = end;
        next++;
    }
    return known > 0 ? sum / known : -1;
}

/* The jobs' own rows. */
static void take_rows(past *p, const json *list)
{
    for (size_t i = 0; i < json_count(list); i++) {
        const json *r = list->item[i];
        const char *name = json_get_string(r, "name"), *label = json_get_string(r, "label");
        int n = job_of(p, (int)json_get_number(r, "warden", 0), json_get_string(r, "job"), name);
        if (n < 0)
            continue;
        past_job *job = &p->job[n];
        if (name && strcmp(job->name, "?") == 0) {
            free(job->name);
            job->name = json_copy_text(name);
        }
        free(job->label);
        job->label = label ? json_copy_text(label) : NULL;
        job->came = json_get_number(r, "came", 0);
        job->went = json_get_number(r, "went", INFINITY);
        job->row = true;
    }
}

bool past_level(const past *p, double today, double *at, double to, double *lanes)
{
    if (*at >= to)
        return false;
    if (!p->levelled) {
        *lanes = today;
        *at = to;
        return true;
    }
    int next = p->levels;
    while (next > 0 && p->level[next - 1].when > *at)
        next--;
    *lanes = next > 0 ? p->level[next - 1].lanes : -1;
    while (next < p->levels && p->level[next].when < to && p->level[next].lanes == *lanes)
        next++;                 /* the same again */
    *at = next < p->levels && p->level[next].when < to ? p->level[next].when : to;
    return true;
}

/* ------------------------------------------------------------------ reading */

static unsigned long long rows_of(const json *list, int *count)
{
    unsigned long long rows = 0;
    for (size_t i = 0; i < json_count(list); i++) {
        double n = json_is(list->item[i], JSON_NUMBER) ? list->item[i]->number : 0;
        if (n >= 1 && n <= 64)
            rows |= 1ULL << ((int)n - 1);
    }
    if (count)
        *count = (int)json_count(list);
    return rows;
}

/* A grant's backstop: how many of its lanes, and which (`state_backstop`). */
static void read_backstop(held *h, const json *entry)
{
    double n = json_get_number(entry, "backstop", 0);
    h->backstop = n > 0 ? (int)least(n, h->lanes) : 0;
    h->idle = state_backstop(entry);
}

static const json *state_job(const json *state, const char *id)
{
    const json *jobs = json_get(state, "jobs");
    for (size_t i = 0; id && i < json_count(jobs); i++)
        if (json_is_text(json_get(jobs->item[i], "id"), id))
            return jobs->item[i];
    return NULL;
}

static bool runs(const held *h)
{
    return h->to == INFINITY;
}

/* A job of fixed width says so in its `block` from its arrival, and all it runs is within its
   block. */
static void begins(past *p, int job, const json *entry, const json *grant, const char *build, double at)
{
    long long k = (long long)json_get_number(grant, "k", -1);
    if (job < 0 || k < 0 || find(p, job, k))
        return;                 /* known already, from an answer */
    const char *unit = json_get_string(grant, "unit");
    held h = { .kind = unit ? HELD_UNIT : HELD_TOKEN, .job = job, .k = k, .from = at, .to = INFINITY };
    h.rows = rows_of(json_get(grant, "rows"), &h.lanes);
    h.lanes = (int)json_get_number(grant, "w", h.lanes);
    read_backstop(&h, grant);
    h.inside = json_is(json_get(entry, "block"), JSON_NUMBER);
    add(p, h, unit ? unit : build, NULL);
}

static bool bad(const json *entry)
{
    const char *result = json_get_string(entry, "result");
    return result && strcmp(result, "pass") != 0 && strcmp(result, "skip") != 0;
}

/* ------------------------------------------------------------------ what comes */

void past_clear(past *p)
{
    for (size_t i = 0; i < p->count; i++) {
        free(p->item[i].label);
        free(p->item[i].key);
    }
    for (int i = 0; i < p->jobs; i++) {
        free(p->job[i].id);
        free(p->job[i].name);
        free(p->job[i].label);
    }
    p->count = 0;
    p->jobs = 0;
    p->levels = 0;
    p->levelled = false;
    p->held_back.levels = p->busy.levels = 0;
    p->whole = p->until = p->since = p->seen = p->hole = p->hole_to = p->filling = 0;
    p->asked_at = p->refused = p->refused_span = 0;
    p->why[0] = 0;
    p->waiting = false;
    for (size_t i = 0; i < p->places; i++)
        p->place[i] = -1;
}

void past_free(past *p)
{
    past_clear(p);
    free(p->item);
    free(p->job);
    free(p->place);
    free(p->level);
    free(p->held_back.level);
    free(p->busy.level);
    memset(p, 0, sizeof *p);
}

/* Take what runs from a state. */
static void take_running(past *p, const json *state, double at)
{
    const json *jobs = json_get(state, "jobs");
    for (size_t i = 0; i < json_count(jobs); i++) {
        const json *job = jobs->item[i], *grants = json_get(job, "grants");
        int n = job_of(p, 0, json_get_string(job, "id"), json_get_string(job, "name"));
        for (size_t g = 0; g < json_count(grants); g++)
            begins(p, n, job, grants->item[g], json_get_string(grants->item[g], "token"),
                   at - json_get_number(grants->item[g], "for", 0));
    }
    past_settle(p, state, at);
}

void past_begin(past *p, const json *state, double heard)
{
    past_clear(p);
    double at = json_get_number(state, "at", 0);
    /* The grants' clocks are as of the state's `at`; what is heard is whole up to the last batch. */
    take_running(p, state, at);
    p->whole = p->seen = heard > at ? heard : at;
    level_of_state(p, state, p->whole);
}

/* Whether a job's grant, or its block, is in the state. */
static bool still_runs(const json *job, const held *h)
{
    if (h->kind == HELD_BLOCK)
        return json_count(json_get(job, "block_rows")) > 0;
    const json *grants = json_get(job, "grants");
    for (size_t i = 0; i < json_count(grants); i++)
        if ((long long)json_get_number(grants->item[i], "k", -1) == h->k)
            return true;
    return false;
}

void past_again(past *p, const json *state)
{
    double at = json_get_number(state, "at", 0);
    if (!p->hole)
        p->hole = p->seen;
    p->hole_to = at;
    const json *services = json_get(state, "services");
    for (size_t i = 0; i < p->count; i++) {
        held *h = &p->item[i];
        if (!runs(h))
            continue;
        if (h->kind == HELD_SERVICE) {
            /* A service's lanes that ended in the hole are guessed too, so that the answer
               about the hole sets their end (the review of 0.17.2, LO-9). */
            bool counts = false;
            for (size_t n = 0; n < json_count(services) && !counts; n++)
                counts = json_is_text(json_get(services->item[n], "key"), h->key)
                      && rows_of(json_get(services->item[n], "rows"), NULL) == h->rows;
            if (!counts) {
                h->to = at;
                h->guessed = true;
            }
            continue;
        }
        if (h->job < 0 || still_runs(state_job(state, p->job[h->job].id), h))
            continue;
        h->to = at;
        h->guessed = true;
    }
    take_running(p, state, at);
    level_of_state(p, state, at);
}

void past_event(past *p, const json *state, const json *event)
{
    const char *said = json_get_string(event, "e"), *id = json_get_string(event, "job");
    const json *budget = json_get(event, "budget"), *when = json_get(event, "at");
    if (p->on && said && strcmp(said, "lanes") == 0 && json_is(budget, JSON_NUMBER) && json_is(when, JSON_NUMBER))
        put_level(p, when->number, budget->number);     /* the budget from now on */
    if (p->on && said && strcmp(said, "lanes") == 0 && json_is(when, JSON_NUMBER)) {
        if (json_get(event, "brake"))
            series_put(&p->held_back, when->number, held_back(json_get(event, "brake")));
        machine_of(p, json_get(event, "machine"));
    }
    if (!p->on || !said || !id)
        return;
    const json *job = state_job(state, id);
    if (!job)
        return;                 /* a job that is new has no grants in this event */
    double at = json_get_number(event, "at", 0);
    int n = job_of(p, 0, id, json_get_string(job, "name"));
    bool token = strcmp(said, "token") == 0, on = token && json_get_true(event, "on");
    if (strcmp(said, "go") == 0 || on) {
        begins(p, n, job, event, json_get_string(event, "build"), at);
    } else if (token || strcmp(said, "done") == 0 || strcmp(said, "void") == 0) {
        held *h = find(p, n, (long long)json_get_number(event, "k", -1));
        if (h && runs(h)) {
            h->to = at;
            h->failed = bad(event);
        }
    } else if (strcmp(said, "job") == 0 && json_get(event, "gone")) {
        for (size_t i = 0; i < p->count; i++)
            if (p->item[i].job == n && runs(&p->item[i]))
                p->item[i].to = at;
    }
}

/* The service's record that runs, or NULL. */
static held *service_runs(past *p, const char *key)
{
    for (size_t i = p->count; i-- > 0;)
        if (p->item[i].kind == HELD_SERVICE && runs(&p->item[i]) && strcmp(p->item[i].key, key) == 0)
            return &p->item[i];
    return NULL;
}

void past_settle(past *p, const json *state, double at)
{
    if (!p->on)
        return;
    p->seen = at;
    const json *jobs = json_get(state, "jobs"), *services = json_get(state, "services");
    for (size_t i = 0; i < json_count(jobs); i++) {
        const json *job = jobs->item[i];
        held h = { .kind = HELD_BLOCK, .k = BLOCK, .from = at, .to = INFINITY };
        h.rows = rows_of(json_get(job, "block_rows"), &h.lanes);
        if (!h.rows)
            continue;
        h.job = job_of(p, 0, json_get_string(job, "id"), json_get_string(job, "name"));
        if (h.job < 0 || find(p, h.job, BLOCK))
            continue;
        /* It is said at the end of the batch in which it began, and its first units before it. */
        for (size_t n = 0; n < p->count; n++)
            if (p->item[n].job == h.job)
                h.from = least(h.from, p->item[n].from);
        add(p, h, "block", NULL);
    }
    /* A service whose lanes count no more, or that has gone. */
    for (size_t i = 0; i < p->count; i++) {
        held *h = &p->item[i];
        if (h->kind != HELD_SERVICE || !runs(h))
            continue;
        bool counts = false;
        for (size_t n = 0; n < json_count(services) && !counts; n++)
            counts = json_is_text(json_get(services->item[n], "key"), h->key)
                  && rows_of(json_get(services->item[n], "rows"), NULL) == h->rows;
        if (!counts)
            h->to = at;
    }
    for (size_t i = 0; i < json_count(services); i++) {
        const char *key = json_get_string(services->item[i], "key");
        held h = { .kind = HELD_SERVICE, .job = -1, .from = at, .to = INFINITY };
        h.rows = rows_of(json_get(services->item[i], "rows"), &h.lanes);
        if (key && h.rows && !service_runs(p, key))
            add(p, h, json_get_string(services->item[i], "name"), key);
    }
}

/* A service's lanes that are here already: from a state, which does not say since when, or from
   an answer to another question. */
static held *same_stretch(past *p, const held *h, const char *key)
{
    for (size_t i = 0; i < p->count; i++) {
        held *o = &p->item[i];
        if (o->kind == HELD_SERVICE && strcmp(o->key, key) == 0
            && h->from < o->to && o->from < h->to + 0.001)
            return o;
    }
    return NULL;
}

void past_filled(past *p)
{
    if (p->filling)             /* a second hole may have come up meanwhile, right after this one */
        p->hole = p->hole_to > p->filling ? p->filling : 0;
}

void past_answer(past *p, const json *history)
{
    const json *units = json_get_array(history, "units"), *levels = json_get(history, "levels");
    /* The first part says what the records are in; a later part, and an older Warden, do not. */
    if (json_is(levels, JSON_ARRAY)) {
        double from = json_get_number(history, "from", p->asked_from);
        const json *end = json_count(levels) ? levels->item[json_count(levels) - 1] : NULL;
        double last = json_count(end) == 2 && json_is(end->item[0], JSON_NUMBER) ? end->item[0]->number : from;
        take_levels(p, levels, from, json_get_number(history, "to", last + 0.001));
        take_brakes(p, json_get(history, "brakes"), json_get(history, "busy"), from,
                    json_get_number(history, "to", last + 0.001));
    }
    take_rows(p, json_get_array(history, "jobs"));
    for (size_t i = 0; i < json_count(units); i++) {
        const json *r = units->item[i];
        const char *unit = json_get_string(r, "unit"), *token = json_get_string(r, "token");
        const char *service = json_get_string(r, "service");
        held h = { .from = json_get_number(r, "from", 0), .to = json_get_number(r, "to", INFINITY) };
        h.kind = unit ? HELD_UNIT : token ? HELD_TOKEN : service ? HELD_SERVICE : HELD_BLOCK;
        h.job = service ? -1 : job_of(p, (int)json_get_number(r, "warden", 0), json_get_string(r, "job"), json_get_string(r, "name"));
        h.rows = rows_of(json_get(r, "rows"), &h.lanes);
        h.lanes = (int)json_get_number(r, "w", h.lanes);
        read_backstop(&h, r);
        h.k = h.kind == HELD_BLOCK ? BLOCK : (long long)json_get_number(r, "k", 0);
        h.inside = json_get_true(r, "inside");
        h.failed = bad(r);
        h.lost = json_is_text(json_get(r, "end"), "lost");
        const char *label = unit ? unit : token ? token : service ? service : "block";
        const char *key = json_get_string(r, "key");
        if (service ? !key : h.job < 0)
            continue;
        held *o = service ? same_stretch(p, &h, key) : find(p, h.job, h.k);
        if (o) {
            /* The beginning is the record's; an end that is known here may be later news. */
            o->from = h.from;
            if ((runs(o) || o->guessed) && !runs(&h)) {
                o->to = h.to;
                o->failed = h.failed;
                o->guessed = false;
            }
        } else {
            add(p, h, label, service ? key : NULL);
        }
    }
    p->since = json_get_number(history, "since", p->since);
    if (!json_get_true(history, "more")) {
        p->waiting = false;
        past_filled(p);
        if (!p->filling)
            p->whole = p->asked_from;
        p->filling = 0;
    }
}

void past_move(past *to, past *from)
{
    past_free(to);
    *to = *from;
    memset(from, 0, sizeof *from);
    from->asked = to->asked;        /* the questions are counted on */
}

void past_drop_old(past *p, double now)
{
    double before = now - PAST_KEPT - 60;
    size_t kept = 0;
    for (size_t i = 0; i < p->count; i++) {
        if (p->item[i].to < before) {
            free(p->item[i].label);
            free(p->item[i].key);
        } else {
            p->item[kept++] = p->item[i];
        }
    }
    if (kept != p->count) {
        p->count = kept;
        index_all(p, p->places);
    }
    series_trim(&p->held_back, before);
    series_trim(&p->busy, before);
}

double past_held(const past *p, int job, double from, double to)
{
    double sum = 0;
    for (size_t i = 0; i < p->count; i++) {
        const held *h = &p->item[i];
        double part = least(h->to, to) - most(h->from, from);
        if (h->job == job && !h->inside && part > 0)
            sum += part * h->lanes;
    }
    return sum;
}
