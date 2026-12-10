#include "trace.h"

#include <math.h>
#include <string.h>

static long long step_of(double at)
{
    return (long long)floor(at / TRACE_STEP);
}

static int place_of(long long step)
{
    long long i = step % TRACE_STEPS;
    return (int)(i < 0 ? i + TRACE_STEPS : i);
}

static double *sum_of(trace *t, long long step)
{
    int i = place_of(step);
    if (t->step[i] != step) {
        t->step[i] = step;
        t->sum[i] = 0;
    }
    return &t->sum[i];
}

/* How much of the stretch from `from` to `to` lies in the step. */
static double within(long long step, double from, double to)
{
    double lo = (double)step * TRACE_STEP, hi = lo + TRACE_STEP;
    if (lo < from)
        lo = from;
    if (hi > to)
        hi = to;
    return hi > lo ? hi - lo : 0;
}

void trace_clear(trace *t)
{
    memset(t, 0, sizeof *t);
    for (int i = 0; i < TRACE_STEPS; i++)
        t->step[i] = -1;
}

void trace_say(trace *t, double at, double used)
{
    if (!t->on) {
        t->on = true;
        t->last = at;
    }
    if (at > t->last) {
        long long to = step_of(at), from = step_of(t->last);
        if (from < to - TRACE_STEPS + 1)
            from = to - TRACE_STEPS + 1;
        for (long long s = from; s <= to; s++) {
            double more = t->used * within(s, t->last, at);
            *sum_of(t, s) += more;
            if (s == step_of(t->split))
                t->after += more;
        }
        t->last = at;
    }
    t->used = used;
}

void trace_begin(trace *t, double at, double used)
{
    trace_say(t, at, used);
    t->split = at;
    t->after = 0;
}

double trace_from(double at)
{
    return (double)(step_of(at) - TRACE_STEPS + 1) * TRACE_STEP;
}

/* What the jobs, or the services, of a `lanes` answer held in its step `i`, added up. */
static double held(const json *list, long long i)
{
    double sum = 0;
    for (size_t n = 0; n < json_count(list); n++) {
        const json *lanes = json_get_array(list->item[n], "lanes");
        long long at = i - (long long)json_get_number(list->item[n], "first", 0);
        if (at >= 0 && at < (long long)json_count(lanes) && json_is(lanes->item[at], JSON_NUMBER))
            sum += lanes->item[at]->number;
    }
    return sum;
}

void trace_past(trace *t, const json *history)
{
    double from = json_get_number(history, "from", 0), step = json_get_number(history, "step", 0);
    if (!t->on || step <= 0)
        return;
    long long split = step_of(t->split);
    for (long long s = split - TRACE_STEPS + 1; s <= split; s++) {
        double begin = (double)s * TRACE_STEP;
        double length = s == split ? t->split - begin : TRACE_STEP;
        /* Warden's step may be longer than was asked for: the one that has the middle. */
        double middle = begin + length / 2;
        double mean = 0;
        if (middle >= from) {
            long long i = (long long)floor((middle - from) / step);
            mean = held(json_get(history, "jobs"), i) + held(json_get(history, "services"), i);
        }
        *sum_of(t, s) = mean * length + (s == split ? t->after : 0);
    }
}

double trace_mean(const trace *t, int i, double now)
{
    long long step = step_of(now) - TRACE_STEPS + 1 + i;
    int at = place_of(step);
    double sum = t->step[at] == step ? t->sum[at] : 0;
    double begin = (double)step * TRACE_STEP;
    if (t->on)
        sum += t->used * within(step, t->last, now);
    double length = now - begin < TRACE_STEP ? now - begin : TRACE_STEP;
    return length > 0.001 ? sum / length : t->on ? t->used : 0;
}
