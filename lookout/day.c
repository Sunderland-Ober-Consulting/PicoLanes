#include "day.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

double day_step(double span)
{
    return ceil(span / 1000);
}

void day_clear(day *d)
{
    for (int i = 0; i < d->count; i++) {
        free(d->series[i].name);
        free(d->series[i].lanes);
    }
    free(d->series);
    free(d->budget);
    free(d->held);
    free(d->busy);
    d->series = NULL;
    d->budget = NULL;
    d->held = d->busy = NULL;
    d->count = d->steps = 0;
    d->from = d->to = d->step = d->since = 0;
    d->why[0] = 0;
    d->waiting = false;
    d->asked_from = d->asked_to = d->asked_step = 0;
    d->asked_at = d->refused = 0;
}

void day_free(day *d)
{
    day_clear(d);
    for (int i = 0; i < d->projects; i++)
        free(d->project[i]);
    free(d->project);
    memset(d, 0, sizeof *d);
}

/* The project of a job named `project:job`; a job that names none is its own. */
static int project_of(day *d, const char *name, size_t length)
{
    for (int i = 0; i < d->projects; i++)
        if (strlen(d->project[i]) == length && memcmp(d->project[i], name, length) == 0)
            return i;
    if (d->projects == d->project_room) {
        d->project_room = d->project_room ? d->project_room * 2 : 16;
        d->project = json_room(d->project, (size_t)d->project_room * sizeof *d->project);
    }
    char *own = json_room(NULL, length + 1);
    memcpy(own, name, length);
    own[length] = 0;
    d->project[d->projects] = own;
    return d->projects++;
}

static void take_series(day *d, const json *list, bool service)
{
    for (size_t i = 0; i < json_count(list); i++) {
        const json *one = list->item[i], *lanes = json_get_array(one, "lanes");
        const char *name = json_get_string(one, "name"), *colon = name && !service ? strchr(name, ':') : NULL;
        int first = (int)json_get_number(one, "first", 0), count = (int)json_count(lanes);
        if (first < 0 || first >= d->steps || count < 1)
            continue;
        if (count > d->steps - first)
            count = d->steps - first;
        day_series *s = &d->series[d->count++];
        if (!name)
            name = "?";
        s->project = service ? -1 : project_of(d, name, colon ? (size_t)(colon - name) : strlen(name));
        s->name = json_copy_text(colon ? colon + 1 : name);
        s->first = first;
        s->count = count;
        s->lanes = json_room(NULL, (size_t)count * sizeof *s->lanes);
        for (int n = 0; n < count; n++)
            s->lanes[n] = json_is(lanes->item[n], JSON_NUMBER) ? lanes->item[n]->number : 0;
    }
}

void day_answer(day *d, const json *history)
{
    double from = d->asked_from, to = d->asked_to, step = d->asked_step;
    const json *jobs = json_get_array(history, "jobs"), *services = json_get_array(history, "services");
    const json *budget = json_get_array(history, "budget");
    day_clear(d);
    d->asked_from = from;
    d->asked_to = to;
    d->asked_step = step;
    d->from = json_get_number(history, "from", from);
    d->to = json_get_number(history, "to", to);
    d->step = json_get_number(history, "step", step);
    d->since = json_get_number(history, "since", 0);
    double steps = json_get_number(history, "steps", 0);
    d->steps = steps >= 1 && steps < 100000 && d->step > 0 ? (int)steps : 0;
    if (!d->steps)
        return;
    d->budget = json_room(NULL, (size_t)d->steps * sizeof *d->budget);
    for (int i = 0; i < d->steps; i++)
        d->budget[i] = (size_t)i < json_count(budget) && json_is(budget->item[i], JSON_NUMBER) ? budget->item[i]->number : -1;
    /* The brake and the machine's load, from a Warden that says them (the owner, 2026-12-20). */
    const json *held = json_get_array(history, "held"), *busy = json_get_array(history, "busy");
    d->held = json_room(NULL, (size_t)d->steps * sizeof *d->held);
    d->busy = json_room(NULL, (size_t)d->steps * sizeof *d->busy);
    for (int i = 0; i < d->steps; i++) {
        d->held[i] = (size_t)i < json_count(held) && json_is(held->item[i], JSON_NUMBER) ? held->item[i]->number : -1;
        d->busy[i] = (size_t)i < json_count(busy) && json_is(busy->item[i], JSON_NUMBER) ? busy->item[i]->number : -1;
    }
    size_t room = json_count(jobs) + json_count(services);
    if (room)
        d->series = json_room(NULL, room * sizeof *d->series);
    take_series(d, jobs, false);
    take_series(d, services, true);
}
