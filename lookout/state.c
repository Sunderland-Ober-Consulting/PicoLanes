#include "state.h"

#include "picture.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *const UP[] = { "for", "silent", "not_reading" };     /* the clocks that run up */
static const char DOWN[] = "ends_in";                                   /* and the one that runs down */

/* An entry said `late` seconds after the state's own time, with its clocks as of then: set them
   back to the state's time, so that every clock of a state runs from one moment. */
static void rebase(json *entry, double late)
{
    for (size_t i = 0; i < sizeof UP / sizeof *UP; i++) {
        json *v = json_get(entry, UP[i]);
        if (json_is(v, JSON_NUMBER))
            v->number -= late;
    }
    json *v = json_get(entry, DOWN);
    if (json_is(v, JSON_NUMBER))
        v->number += late;
}

static bool one_of(const char *name, const char *const *names)
{
    for (; *names; names++)
        if (strcmp(name, *names) == 0)
            return true;
    return false;
}

/* Every member of `from`, but the event's own, replaces `to`'s member of that name. */
static void move_members(json *to, json *from)
{
    static const char *const OWN[] = { "e", "at", "job", "gone", NULL };
    size_t i = 0;
    while (i < from->count) {
        if (one_of(from->item[i]->key, OWN)) {
            i++;
            continue;
        }
        char *key = json_copy_text(from->item[i]->key);
        json_put(to, key, json_remove(from, i));
        free(key);
    }
}

/* The entry of `list` whose member `name` is `is`, and where it stands; or NULL. */
static json *entry_of(const json *list, const char *name, const char *is, size_t *at)
{
    for (size_t i = 0; is && i < json_count(list); i++) {
        if (json_is_text(json_get(list->item[i], name), is)) {
            if (at)
                *at = i;
            return list->item[i];
        }
    }
    return NULL;
}

/* The list of that name in the object, made if it is not there. */
static json *list_in(json *object, const char *name)
{
    json *v = json_get_array(object, name);
    if (!v) {
        v = json_new(JSON_ARRAY);
        json_put(object, name, v);
    }
    return v;
}

static int by_text(const void *a, const void *b)
{
    return strcmp((*(json *const *)a)->string, (*(json *const *)b)->string);
}

/* A job's `running` follows from its `grants`: the names of those that have a unit, sorted. */
static void say_running(json *job)
{
    const json *grants = json_get_array(job, "grants");
    json *running = json_new(JSON_ARRAY);
    for (size_t i = 0; i < json_count(grants); i++) {
        const char *unit = json_get_string(grants->item[i], "unit");
        if (unit)
            json_insert(running, running->count, json_new_string(unit));
    }
    if (running->count > 1)
        qsort(running->item, running->count, sizeof *running->item, by_text);
    json_put(job, "running", running);
}

/* A grant began or ended: the one of the event's `k` goes, and `named` adds one at the end,
   with the event's member `from` as its member `named`. */
static void change_grants(json *job, json *event, double late, const char *named, const char *from)
{
    json *grants = list_in(job, "grants");
    double k = json_get_number(event, "k", -1);
    for (size_t i = grants->count; i-- > 0;)
        if (json_get_number(grants->item[i], "k", -2) == k)
            json_free(json_remove(grants, i));
    if (named) {
        json *g = json_new(JSON_OBJECT);
        json *rows = json_take(event, "rows"), *name = json_take(event, from);
        json_put(g, "k", json_new_number(k));
        if (!json_is(rows, JSON_ARRAY)) {
            json_free(rows);
            rows = json_new(JSON_ARRAY);
        }
        json_put(g, "rows", rows);
        json_put(g, "for", json_new_number(-late));
        json_put(g, named, name ? name : json_new(JSON_NULL));
        static const char *const MARKS[] = { "backstop", "priority" };
        for (size_t i = 0; i < sizeof MARKS / sizeof *MARKS; i++) {
            json *mark = json_take(event, MARKS[i]);
            if (mark)
                json_put(g, MARKS[i], mark);
        }
        json_insert(grants, grants->count, g);
    }
    say_running(job);
}

/* A `queue` event's moves in the names that are held back: those in `out` leave; each run of
   `in` comes before the name it says, or at the end. */
static void change_held(json *units, json *out, json *in)
{
    json *held = list_in(units, "held");
    if (json_count(out)) {
        size_t kept = 0;
        for (size_t i = 0; i < held->count; i++) {
            bool leaves = false;
            for (size_t n = 0; n < out->count && !leaves; n++)
                leaves = json_is_text(held->item[i], out->item[n]->string);
            if (leaves)
                json_free(held->item[i]);
            else
                held->item[kept++] = held->item[i];
        }
        held->count = kept;
    }
    for (size_t i = 0; i < json_count(in); i++) {
        const char *before = json_get_string(in->item[i], "before");
        json *names = json_get_array(in->item[i], "units");
        size_t at = 0;
        while (at < held->count && !(before && json_is_text(held->item[at], before)))
            at++;
        while (json_count(names))
            json_insert(held, at++, json_remove(names, 0));
    }
}

/* The expected times that are new or have changed; `null` takes one away. */
static void change_times(json *units, json *changed)
{
    if (!json_is(changed, JSON_OBJECT) || !changed->count)
        return;
    json *times = json_get(units, "times");
    if (!json_is(times, JSON_OBJECT)) {
        times = json_new(JSON_OBJECT);
        json_put(units, "times", times);
    }
    while (changed->count) {
        char *name = json_copy_text(changed->item[0]->key);
        json *v = json_remove(changed, 0);
        if (v->type == JSON_NULL) {
            json_free(json_take(times, name));
            json_free(v);
        } else {
            json_put(times, name, v);
        }
        free(name);
    }
}

static void apply_queue(json *job, json *event)
{
    json *units = json_take(event, "units");
    move_members(job, event);
    if (!units)
        return;
    json *had = json_get(job, "units");
    if (!json_is(units, JSON_OBJECT) || !json_is(had, JSON_OBJECT)) {
        json_put(job, "units", units);
        return;
    }
    json *out = json_take(units, "out"), *in = json_take(units, "in"), *times = json_take(units, "times");
    move_members(had, units);
    change_held(had, out, in);
    change_times(had, times);
    json_free(out);
    json_free(in);
    json_free(times);
    json_free(units);
}

static void apply_service(json *state, json *event, double late)
{
    json *services = list_in(state, "services");
    size_t at = 0;
    json *service = entry_of(services, "key", json_get_string(event, "key"), &at);
    if (json_get_true(event, "gone")) {
        if (service)
            json_free(json_remove(services, at));
        return;
    }
    if (!service) {
        if (!json_get(event, "name"))
            return;
        service = json_new(JSON_OBJECT);
        json_insert(services, services->count, service);
    }
    rebase(event, late);
    move_members(service, event);
}

static void apply_job(json *state, json *event, double late)
{
    json *jobs = list_in(state, "jobs");
    size_t at = 0;
    json *job = entry_of(jobs, "id", json_get_string(event, "job"), &at);
    if (json_get(event, "gone")) {
        if (job)
            json_free(json_remove(jobs, at));
        return;
    }
    if (!job) {
        if (!json_get(event, "id"))
            return;
        /* A whole new entry: its grants' clocks are as of the event too. */
        json *grants = json_get_array(event, "grants");
        for (size_t i = 0; i < json_count(grants); i++)
            rebase(grants->item[i], late);
        job = json_new(JSON_OBJECT);
        json_insert(jobs, jobs->count, job);
    }
    rebase(event, late);
    move_members(job, event);
}

void state_apply(json *state, json *event)
{
    const char *said = json_get_string(event, "e");
    if (!json_is(state, JSON_OBJECT) || !said)
        return;
    double from = json_get_number(state, "at", 0);
    double late = json_get_number(event, "at", from) - from;
    /* Nothing below takes `e` out of the event, so `said` stays good. */
    if (strcmp(said, "lanes") == 0 || strcmp(said, "warden") == 0) {
        move_members(state, event);
        return;
    }
    if (strcmp(said, "service") == 0) {
        apply_service(state, event, late);
        return;
    }
    if (strcmp(said, "job") == 0) {
        apply_job(state, event, late);
        return;
    }
    json *job = entry_of(json_get(state, "jobs"), "id", json_get_string(event, "job"), NULL);
    if (!job)
        return;
    if (strcmp(said, "wait") == 0)
        move_members(job, event);
    else if (strcmp(said, "queue") == 0)
        apply_queue(job, event);
    else if (strcmp(said, "go") == 0)
        change_grants(job, event, late, "unit", "unit");
    else if (strcmp(said, "token") == 0 && json_get_true(event, "on"))
        change_grants(job, event, late, "token", "build");
    else if (strcmp(said, "token") == 0 || strcmp(said, "done") == 0 || strcmp(said, "void") == 0)
        change_grants(job, event, late, NULL, NULL);
}

double state_clock(const json *state, const json *entry, const char *name, double now, double otherwise)
{
    const json *v = json_get(entry, name);
    if (!json_is(v, JSON_NUMBER))
        return otherwise;
    double on = now - json_get_number(state, "at", now);
    if (on < 0)
        on = 0;
    if (strcmp(name, DOWN) != 0)
        return v->number + on;
    return v->number > on ? v->number - on : 0;
}

static void say(char *to, size_t room, size_t *n, const char *text)
{
    if (*n < room) {
        int w = snprintf(to + *n, room - *n, "%s%s", *n ? "\n" : "", text);
        if (w > 0)
            *n += (size_t)w;
    }
}

bool state_overdue(const json *state, const json *job, const json *grant, double now, double *ran, double *longest)
{
    const char *unit = json_get_string(grant, "unit");
    const json *times = json_get(json_get(json_get(job, "units"), "times"), unit ? unit : "");
    if (!unit || json_count(times) < 2 || !json_is(times->item[1], JSON_NUMBER))
        return false;               /* it never passed on record: nothing is known */
    double most = times->item[1]->number, so_far = state_clock(state, grant, "for", now, 0);
    if (ran)
        *ran = so_far;
    if (longest)
        *longest = most;
    return so_far >= 3 * most && so_far >= most + 60;
}

bool state_any_overdue(const json *state, const json *job, double now)
{
    const json *grants = json_get(job, "grants");
    for (size_t i = 0; i < json_count(grants); i++)
        if (state_overdue(state, job, grants->item[i], now, NULL, NULL))
            return true;
    return false;
}

bool state_trouble(const json *state, const json *job, double now, char *to, size_t room)
{
    size_t n = 0;
    char text[96];
    if (room)
        to[0] = 0;
    if (json_get(job, "connected") && json_is(json_get(job, "connected"), JSON_FALSE))
        say(to, room, &n, "its connection has gone, and its process still runs");
    double quiet = state_clock(state, job, "not_reading", now, -1);
    if (quiet >= 0) {
        snprintf(text, sizeof text, "has read nothing Warden sent for %.0f s", quiet);
        say(to, room, &n, text);
    }
    quiet = state_clock(state, job, "silent", now, -1);
    if (quiet >= 0) {
        snprintf(text, sizeof text, "its Drover has said nothing for %.0f s", quiet);
        say(to, room, &n, text);
    }
    if (json_get_true(job, "stuck"))
        say(to, room, &n, "its Drover says nothing of it can go on but by a grant");
    const json *grants = json_get(job, "grants");
    int late = 0;
    for (size_t i = 0; i < json_count(grants); i++) {
        double ran, longest;
        char so_far[32], most[32], line[192];
        if (!state_overdue(state, job, grants->item[i], now, &ran, &longest) || ++late > 1)
            continue;               /* the first is named, and the others are counted */
        span_text(so_far, sizeof so_far, ran);
        span_text(most, sizeof most, longest);
        snprintf(line, sizeof line, "%.80s may hang: %s, and its longest run took %s",
                 json_get_string(grants->item[i], "unit"), so_far, most);
        say(to, room, &n, line);
    }
    if (late > 1) {
        snprintf(text, sizeof text, "and so may %d more", late - 1);
        say(to, room, &n, text);
    }
    double ends = state_clock(state, job, "ends_in", now, -1);
    if (ends >= 0) {
        snprintf(text, sizeof text, "Warden ends its process in %.0f s", ends);
        say(to, room, &n, text);
    }
    return n > 0;
}

const char *state_store_trouble(const json *state)
{
    return json_get_string(json_get(state, "store"), "why");
}

int state_idle(const json *job)
{
    const json *grants = json_get(job, "grants");
    int idle = 0;
    for (size_t i = 0; i < json_count(grants); i++)
        idle += (int)json_get_number(grants->item[i], "backstop", 0);
    return idle;
}

unsigned long long state_backstop(const json *entry)
{
    const json *rows = json_get(entry, "rows");
    double n = json_get_number(entry, "backstop", 0);
    size_t count = json_count(rows), idle = n > 0 ? (n < (double)count ? (size_t)n : count) : 0;
    unsigned long long lanes = 0;
    for (size_t i = count - idle; i < count; i++) {
        double at = json_is(rows->item[i], JSON_NUMBER) ? rows->item[i]->number : 0;
        if (at >= 1 && at <= 64)
            lanes |= 1ULL << ((int)at - 1);
    }
    return lanes;
}

double state_expected(const json *units, const char *unit)
{
    const json *times = json_get(json_get(units, "times"), unit ? unit : "");
    return json_count(times) && json_is(times->item[0], JSON_NUMBER) ? times->item[0]->number : -1;
}

int state_waiting(const json *job)
{
    const json *units = json_get(job, "units");
    if (!json_is(units, JSON_OBJECT))
        return (int)json_get_number(job, "offered", 0);
    return (int)(json_count(json_get(units, "offered")) + json_count(json_get(units, "held")));
}
