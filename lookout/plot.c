#include "plot.h"

#include "state.h"

#include <math.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

int plot_least(int a, int b)
{
    return a < b ? a : b;
}

int plot_most(int a, int b)
{
    return a > b ? a : b;
}

int plot_scaled(const plot_wants *w, int length)
{
    return (length * w->dpi + 48) / 96;
}

/* ------------------------------------------------------------------ time */

double stretch_to(const stretch *s, double now)
{
    return s->still ? s->to : now;
}

double stretch_from(const stretch *s, double now)
{
    return stretch_to(s, now) - s->span;
}

void stretch_scale(stretch *s, double by, double most, double about, double now)
{
    double span = s->span * by;
    if ((s->span < SPAN_UNITS && span > SPAN_UNITS) || (s->span > SPAN_UNITS && span < SPAN_UNITS))
        span = SPAN_UNITS;
    if (span < SPAN_LEAST)
        span = SPAN_LEAST;
    if (span > most)
        span = most;
    if (s->still) {
        /* `about` is at the same part of the width as before. */
        double part = (s->to - about) / s->span;
        s->to = about + part * span;
        if (s->to >= now)
            s->still = false;
    }
    s->span = span;
}

void stretch_show(stretch *s, double span, double now)
{
    if (s->still) {
        s->to += (span - s->span) / 2;
        if (s->to >= now)
            s->still = false;
    }
    s->span = span;
}

void stretch_move(stretch *s, double by, double since, double now)
{
    double to = stretch_to(s, now) + by * s->span, first = since;
    if (to < first + s->span)
        to = first + s->span;   /* no further back than there is anything */
    s->still = to < now;
    s->to = to;
}

bool plot_long(const plot_wants *w)
{
    return w->day && w->time->span > SPAN_UNITS;
}

double plot_time(const plot_wants *w, box plot, int x)
{
    return stretch_from(w->time, w->now) + (plot.w > 0 ? (double)(x - plot.x) / plot.w : 0) * w->time->span;
}

void clock_text(char *to, size_t room, double at, bool seconds)
{
    time_t whole = (time_t)at;
    struct tm t;
    if (localtime_s(&t, &whole) != 0 || !strftime(to, room, seconds ? "%H:%M:%S" : "%H:%M", &t))
        snprintf(to, room, "?");
}

void when_text(char *to, size_t room, double at, double now, bool seconds)
{
    time_t day = (time_t)at, today = (time_t)now;
    struct tm t, n;
    char date[32] = "";
    if (localtime_s(&t, &day) == 0 && localtime_s(&n, &today) == 0 && (t.tm_yday != n.tm_yday || t.tm_year != n.tm_year))
        strftime(date, sizeof date, "%a %d %b ", &t);
    clock_text(to, room, at, seconds);
    if (date[0]) {
        char clock[16];
        snprintf(clock, sizeof clock, "%s", to);
        snprintf(to, room, "%s%s", date, clock);
    }
}

unsigned past_colour(const plot_wants *w, int job)
{
    if (job < 0)
        return w->theme->plain;
    const past_job *j = &w->past->job[job];
    return j->place >= 0 ? w->theme->series[j->place] : job_colour(w->theme, w->colours, j->id);
}

bool plot_before_now(const plot_wants *w)
{
    return stretch_to(w->time, w->now) < w->now;
}

bool plot_level(const plot_wants *w, double *at, double *lanes)
{
    return past_level(w->past, json_get_number(w->state, "budget", 0), at, stretch_to(w->time, w->now), lanes);
}

double plot_budget(const plot_wants *w, double *last)
{
    double most = -1, lanes;
    *last = -1;
    for (double at = stretch_from(w->time, w->now); plot_level(w, &at, &lanes);) {
        if (lanes > most)
            most = lanes;
        if (lanes >= 0)
            *last = lanes;
    }
    return most;
}

/* The last moment up to `to` that is a whole number of `step`s after midnight here. */
static double whole_before(double to, double step)
{
    time_t at = (time_t)to;
    struct tm t;
    if (localtime_s(&t, &at) != 0)
        return floor(to / step) * step;
    double midnight = floor(to) - (t.tm_hour * 3600.0 + t.tm_min * 60.0 + t.tm_sec);
    return midnight + floor((to - midnight) / step) * step;
}

void plot_axis(picture *p, const plot_wants *w, box plot)
{
    static const int EVERY[] = { 10, 30, 60, 120, 300, 600, 1200, 1800, 3600, 7200, 10800, 21600 };
    /* Over hours the time of day says more than how long ago it was, at now too. */
    bool clock = w->time->still || plot_long(w);
    double since = plot_long(w) ? w->day->since : w->past->since;
    const char *why = plot_long(w) ? w->day->why : w->past->why;
    const theme *t = w->theme;
    double from = stretch_from(w->time, w->now), to = stretch_to(w->time, w->now), span = w->time->span;
    int line = plot_most(1, plot_scaled(w, 1)), high = plot_scaled(w, PLOT_AXIS), least = plot_scaled(w, 70);
    size_t pick = 0;
    while (pick + 1 < sizeof EVERY / sizeof *EVERY && plot.w * EVERY[pick] / span < least)
        pick++;
    if (since > from) {
        double part = (since - from) / span;
        box none = { plot.x, plot.y, (int)(plot.w * (part < 1 ? part : 1)), plot.h };
        picture_frame(p, none, t->line);
        if (none.w > plot_scaled(w, 110))
            picture_text(p, none, t->soft, FONT_SMALL, ALIGN_CENTRE, "before Warden's record");
    }
    const char *note = w->asking ? "asking Warden for this time" : why;
    if (note[0])
        picture_text(p, (box){ plot.x, plot.y, plot.w, plot_least(plot.h, plot_scaled(w, 40)) }, t->ink, FONT_TEXT,
                     ALIGN_CENTRE, note);
    picture_fill(p, (box){ plot.x, plot.y + plot.h, plot.w, line }, t->line);
    /* At now the marks stand still and say how long ago; scrolled back they say the time. */
    double step = EVERY[pick], first = clock ? whole_before(to, step) : to;
    for (double at = first; at >= from; at -= step) {
        int x = plot.x + (int)((at - from) / span * plot.w), wide = plot_scaled(w, 64);
        char text[32];
        if (clock)
            clock_text(text, sizeof text, at, step < 60);
        else if (at == to)
            snprintf(text, sizeof text, "now");
        else if (step < 60)
            snprintf(text, sizeof text, "-%.0f s", to - at);
        else
            snprintf(text, sizeof text, "-%.0f min", (to - at) / 60);
        picture_fill(p, (box){ plot_least(x, plot.x + plot.w - line), plot.y + plot.h, line, plot_scaled(w, 4) }, t->soft);
        box b = { x - wide / 2, plot.y + plot.h + plot_scaled(w, 3), wide, high - plot_scaled(w, 3) };
        text_align align = ALIGN_CENTRE;
        if (b.x + b.w > plot.x + plot.w) {
            b.x = plot.x + plot.w - b.w;
            align = ALIGN_RIGHT;
        }
        if (b.x >= plot.x)
            picture_text(p, b, t->soft, FONT_SMALL, align, text);
    }
}

/* ------------------------------------------------------------------ words */

void job_ends(char *to, size_t room, const json *state, const json *job, double now)
{
    const json *at = json_get(json_get(job, "expected"), "at");
    char left[32];
    if (!json_is(at, JSON_NUMBER)) {
        snprintf(to, room, "?");
    } else if (at->number - now < 1) {
        snprintf(to, room, state_any_overdue(state, job, now) ? "overdue" : "about now");
    } else {
        span_text(left, sizeof left, at->number - now);
        snprintf(to, room, "about %s", left);
    }
}

void job_waits(char *to, size_t room, const json *job)
{
    const json *wait = json_get(job, "wait");
    const char *what = json_get_string(wait, "for"), *holder = json_get_string(wait, "holder");
    if (what)
        snprintf(to, room, "%s%s%s", what, holder ? ", held by " : "", holder ? holder : "");
    else
        snprintf(to, room, "%s", "");
}

/* ------------------------------------------------------------------ the line above */

bool plot_begin(picture *p, const plot_wants *w, box *rest)
{
    const theme *t = w->theme;
    int pad = plot_scaled(w, 8), high = plot_scaled(w, 20), apart = plot_scaled(w, 14);
    bool titled = w->head.h > 0;
    picture_clear(p);
    picture_fill(p, (box){ 0, 0, w->width, w->height }, t->surface);
    if (titled && w->caption)
        picture_fill(p, (box){ 0, 0, w->width, w->head.y + w->head.h }, w->caption->surface);
    const theme *c = titled && w->caption ? w->caption : t;     /* the line's inks */
    box at = titled ? w->head : (box){ pad, pad, w->width - 2 * pad, high };
    int top = at.y + at.h + plot_scaled(w, 6);
    *rest = (box){ pad, top, w->width - 2 * pad, w->height - pad - top };
    if (w->width - 2 * pad < 1)
        return false;
    if (!w->state) {
        top = titled ? at.y + at.h : pad;
        box b = { pad, top, w->width - 2 * pad, plot_most(high, w->height - pad - top) };
        picture_text(p, b, t->soft, FONT_TEXT, ALIGN_CENTRE, w->absent ? w->absent : "No Warden is listening");
        return false;
    }
    if (at.w < 1)
        return true;
    const json *jobs = json_get(w->state, "jobs");
    int waits = 0, count = (int)json_count(jobs);
    for (int i = 0; i < count; i++)
        waits += state_waiting(jobs->item[i]);
    char lanes[48], text[160];
    snprintf(lanes, sizeof lanes, "%.0f of %.0f lanes", json_get_number(w->state, "used", 0), json_get_number(w->state, "budget", 0));
    int wide = w->measure(w->with, FONT_STRONG, lanes);
    picture_text(p, (box){ at.x, at.y, wide, at.h }, c->ink, FONT_STRONG, ALIGN_LEFT, lanes);
    const char *store = state_store_trouble(w->state);
    char quiet[64];
    snprintf(quiet, sizeof quiet, "    ! no word from Warden for %.0f s", w->unheard);
    const char *note = w->unheard > 0 ? quiet : json_get_true(w->state, "draining") ? "    Warden is stopping"
        : store ? "    ! history not written"
        : json_get_true(json_get(w->state, "load"), "held") ? "    system load" : "";
    snprintf(text, sizeof text, "%d job%s    %d waiting%s", count, count == 1 ? "" : "s", waits, note);
    int x = at.x + wide + apart, more = w->measure(w->with, FONT_TEXT, text);
    if (x < at.x + at.w)
        picture_text(p, (box){ x, at.y, plot_least(more, at.x + at.w - x), at.h }, c->ink, FONT_TEXT, ALIGN_LEFT, text);
    x += more + apart;
    if (w->time->still) {
        char from[48], to[48];
        bool seconds = w->time->span < 600;
        when_text(from, sizeof from, stretch_from(w->time, w->now), w->now, seconds);
        when_text(to, sizeof to, w->time->to, stretch_from(w->time, w->now), seconds);      /* its day, if it is another */
        snprintf(text, sizeof text, "%s to %s, not now (Home)", from, to);
    } else {
        const char *release = json_get_string(w->state, "release");
        snprintf(text, sizeof text, "most %.0f    Warden %s", json_get_number(w->state, "peak", 0), release ? release : "?");
    }
    if (x < at.x + at.w)
        picture_text(p, (box){ x, at.y, at.x + at.w - x, at.h }, w->time->still ? c->ink : c->soft,
                     w->time->still ? FONT_STRONG : FONT_TEXT, ALIGN_RIGHT, text);
    return true;
}
