/* The lane strips and the queue (topics/lookout.md section 3a): what ran where, and what is
   next. */

#include "plot.h"
#include "state.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define ROWS 64

static int highest(unsigned long long rows)
{
    int n = 0;
    for (; rows; rows >>= 1)
        n++;
    return n;
}

/* How many lanes have a row: the most that the budget was on screen, and those above it that
   something on screen is on. */
static int count_rows(const plot_wants *w)
{
    double from = stretch_from(w->time, w->now), to = stretch_to(w->time, w->now), last;
    int rows = (int)plot_budget(w, &last);
    for (size_t i = 0; i < w->past->count; i++) {
        const held *h = &w->past->item[i];
        if (h->from < to && h->to > from)
            rows = plot_most(rows, highest(h->rows));
    }
    return plot_least(plot_most(rows, 1), ROWS);
}

static int row_top(box plot, int rows, int row)
{
    return plot.y + plot.h * row / rows;
}

/* What fits of a unit's name with its job's number, the longest first. */
static void lay_label(picture *p, const plot_wants *w, box b, unsigned ink, const held *h)
{
    char text[160];
    const char *id = h->job < 0 ? NULL : w->past->job[h->job].id, *last = strrchr(h->label, '/');
    const char *bad = h->failed ? "fail: " : h->lost ? "lost: " : "";
    int side = plot_scaled(w, 3);
    b.x += side;
    b.w -= 2 * side;
    if (b.w < plot_scaled(w, 5) || b.h < plot_scaled(w, 10))
        return;
    if (!id) {
        picture_text(p, b, ink, FONT_SMALL, ALIGN_LEFT, h->label);
        return;
    }
    snprintf(text, sizeof text, "%s%s %s", bad, id, h->label);
    if (w->measure(w->with, FONT_SMALL, text) > b.w)
        snprintf(text, sizeof text, "%s%s", bad, last && last[1] ? last + 1 : h->label);
    if (w->measure(w->with, FONT_SMALL, text) > b.w && b.w < plot_scaled(w, 48))
        snprintf(text, sizeof text, "%d", job_number(id));
    if (w->measure(w->with, FONT_SMALL, text) <= b.w || b.w >= plot_scaled(w, 48))
        picture_text(p, b, ink, FONT_SMALL, ALIGN_LEFT, text);
}

static void lay_blocks(picture *p, const plot_wants *w, box plot, int rows)
{
    double from = stretch_from(w->time, w->now), to = stretch_to(w->time, w->now);
    size_t cells = (size_t)rows * (size_t)plot.w;
    char *taken = json_room(NULL, cells);       /* pixels that a sliver of a block has already */
    memset(taken, 0, cells);
    for (int pass = 0; pass < 2; pass++) {
        for (size_t i = 0; i < w->past->count; i++) {
            const held *h = &w->past->item[i];
            /* The blocks of jobs first, and what ran within them over them. */
            if ((h->kind == HELD_BLOCK) != (pass == 0) || h->from >= to || h->to <= from)
                continue;
            int x0 = h->from > from ? (int)((h->from - from) / (to - from) * plot.w) : 0;
            int x1 = h->to < to ? (int)((h->to - from) / (to - from) * plot.w) : plot.w;
            int wide = x1 - x0 > 2 ? x1 - x0 - 1 : 1;   /* a pixel of the ground before the next */
            x0 = plot_least(x0, plot.w - 1);
            unsigned colour = past_colour(w, h->job);
            for (int row = 0; row < rows; row++) {
                if (!(h->rows >> row & 1))
                    continue;
                int y = row_top(plot, rows, row);
                box b = { plot.x + x0, y, wide, plot_most(1, row_top(plot, rows, row + 1) - y - plot_most(1, plot_scaled(w, 2))) };
                if (h->kind == HELD_BLOCK) {
                    picture_frame(p, b, colour);
                    continue;
                }
                if (h->idle >> row & 1) {
                    /* A block's frame, or what else is below, does not show through it. */
                    picture_fill(p, b, w->theme->surface);
                    picture_hatch(p, b, colour);
                    if (wide > 4)
                        picture_frame(p, b, colour);
                    continue;
                }
                if (wide == 1) {
                    char *cell = &taken[(size_t)row * (size_t)plot.w + (size_t)x0];
                    if (*cell)
                        continue;
                    *cell = 1;
                }
                picture_fill(p, b, colour);
                lay_label(p, w, b, ink_on(colour), h);
            }
        }
    }
    free(taken);
}

/* The rows the brake held back between `a` and `b`: the first free ones below the budget, as many
   as it held on the average there (the owner, 2026-12-20: "Every free lane"). */
static unsigned long long held_rows(const plot_wants *w, double a, double b, int rows, int budget)
{
    double mean = past_series_mean(&w->past->held_back, a, b);
    int n = mean > 0 ? (int)(mean + 0.5) : 0;
    if (!n)
        return 0;
    unsigned long long used = 0, out = 0;
    for (size_t i = 0; i < w->past->count; i++) {
        const held *h = &w->past->item[i];
        if (h->from < b && h->to > a)
            used |= h->rows;
    }
    for (int row = 0; row < rows && row < budget && n > 0; row++)
        if (!(used >> row & 1)) {
            out |= 1ULL << row;
            n--;
        }
    return out;
}

/* What the brake held back: free lanes, dotted, a row's like columns as one. */
static void lay_held(picture *p, const plot_wants *w, box plot, int rows, int budget)
{
    double from = stretch_from(w->time, w->now), a_column = w->time->span / plot.w;
    if (!w->past->held_back.levels)
        return;
    unsigned long long *mask = json_room(NULL, (size_t)plot.w * sizeof *mask);
    for (int c = 0; c < plot.w; c++)
        mask[c] = held_rows(w, from + c * a_column, from + (c + 1) * a_column, rows, budget);
    for (int row = 0; row < rows; row++) {
        int y = row_top(plot, rows, row), high = plot_most(1, row_top(plot, rows, row + 1) - y - plot_most(1, plot_scaled(w, 2)));
        for (int c = 0; c < plot.w;) {
            if (!(mask[c] >> row & 1)) {
                c++;
                continue;
            }
            int first = c;
            while (c < plot.w && mask[c] >> row & 1)
                c++;
            picture_dots(p, (box){ plot.x + first, y, c - first, high }, w->theme->soft);
        }
    }
    free(mask);
}

/* ------------------------------------------------------------------ the queue */

typedef struct {
    picture *p;
    const plot_wants *w;
    box at;                     /* the next line */
    int left;                   /* lines */
    unsigned ink, soft;         /* fainter while the time on screen is before now */
} lines;

/* Halfway from a colour to the ground. */
static unsigned faded(unsigned colour, unsigned ground)
{
    unsigned out = 0;
    for (int shift = 0; shift < 24; shift += 8)
        out |= (((colour >> shift & 0xFF) + (ground >> shift & 0xFF)) / 2) << shift;
    return out;
}

static shape *say(lines *l, int in, unsigned colour, font_name font, const char *text)
{
    box b = { l->at.x + in, l->at.y, plot_most(0, l->at.w - in), l->at.h };
    l->at.y += l->at.h;
    l->left--;
    return picture_text(l->p, b, colour, font, ALIGN_LEFT, text);
}

/* The name of the unit that waits at place `i`: those on offer, then those held back. */
static const char *waits_at(const json *units, size_t i)
{
    const json *offered = json_get(units, "offered"), *back = json_get(units, "held");
    const json *v = i < json_count(offered) ? offered->item[i]
        : i - json_count(offered) < json_count(back) ? back->item[i - json_count(offered)] : NULL;
    return json_is(v, JSON_STRING) ? v->string : NULL;
}

static void say_unit(lines *l, int in, const json *units, size_t i)
{
    const plot_wants *w = l->w;
    const char *name = waits_at(units, i);
    double expected = state_expected(units, name);
    char usual[32] = "", text[64] = "";
    if (expected >= 0) {
        span_text(usual, sizeof usual, expected);
        snprintf(text, sizeof text, "~%s", usual);
    }
    int wide = text[0] ? w->measure(w->with, FONT_SMALL, text) : 0;
    box right = { l->at.x + l->at.w - wide, l->at.y, wide, l->at.h };
    shape *s = say(l, in, i < json_count(json_get(units, "offered")) ? l->ink : l->soft, FONT_SMALL, name ? name : "?");
    s->at.w = plot_most(0, s->at.w - (wide ? wide + plot_scaled(w, 6) : 0));
    snprintf(s->tip, sizeof s->tip, "%s\n%s%s%s", name ? name : "?",
             i < json_count(json_get(units, "offered")) ? "could start now" : "waits behind something",
             usual[0] ? "\nexpected to take about " : "", usual);
    if (wide)
        picture_text(l->p, right, l->soft, FONT_SMALL, ALIGN_RIGHT, text);
}

static void lay_queue(picture *p, const plot_wants *w, box at)
{
    enum { MOST = 32 };
    const theme *t = w->theme;
    const json *jobs = json_get(w->state, "jobs"), *services = json_get(w->state, "services");
    int count = (int)json_count(jobs), high = plot_scaled(w, 17), mark = plot_scaled(w, 8), in = mark + plot_scaled(w, 6);
    /* The queue is the one of now. Under a time before now it says so, and is fainter. */
    bool before = plot_before_now(w);
    lines l = { p, w, { at.x, at.y, at.w, high }, at.h / high, before ? t->soft : t->ink, before ? t->plain : t->soft };
    if (before)
        say(&l, 0, t->soft, FONT_STRONG, "Waiting now");
    int serve = (int)json_count(services), shown = plot_least(count, MOST), names[MOST] = { 0 };
    char text[256], ends[48];
    /* Two lines for each job and one for each service; what is left goes round the jobs, a
       name at a time. */
    while (shown > 0 && shown * 2 + (count > shown) > l.left)
        shown--;
    int spare = l.left - shown * 2 - (count > shown) - serve;
    for (bool gave = true; gave && spare > 0;) {
        gave = false;
        for (int i = 0; i < shown && spare > 0; i++) {
            const json *units = json_get(jobs->item[i], "units");
            if (waits_at(units, (size_t)names[i])) {
                names[i]++;
                spare--;
                gave = true;
            }
        }
    }
    if (!count)
        say(&l, 0, l.soft, FONT_TEXT, "no jobs");
    for (int i = 0; i < shown; i++) {
        const json *job = jobs->item[i], *units = json_get(job, "units");
        const char *id = json_get_string(job, "id"), *name = json_get_string(job, "name");
        unsigned colour = job_colour(t, w->colours, id);
        picture_fill(p, (box){ l.at.x, l.at.y + (high - mark) / 2, mark, mark }, before ? faded(colour, t->surface) : colour);
        snprintf(text, sizeof text, "%s  %s", id ? id : "?", name ? name : "?");
        shape *s = say(&l, in, l.ink, FONT_TEXT, text);
        char waits[128];
        job_waits(waits, sizeof waits, job);
        char trouble[256];
        bool wrong = state_trouble(w->state, job, w->now, trouble, sizeof trouble);
        snprintf(s->tip, sizeof s->tip, "%.60s%s%.90s%s%.150s", text, waits[0] ? "\nwaits for " : "", waits, wrong ? "\n" : "", trouble);
        job_ends(ends, sizeof ends, w->state, job, w->now);
        bool known = strcmp(ends, "?") != 0;
        snprintf(text, sizeof text, "%d waiting, %.0f done%s%s", state_waiting(job), json_get_number(job, "done", 0),
                 !known ? "" : strcmp(ends, "overdue") == 0 ? ", " : strcmp(ends, "about now") == 0 ? ", ends " : ", ends in ", known ? ends : "");
        say(&l, in, l.soft, FONT_SMALL, text);
        for (int n = 0; n < names[i]; n++)
            say_unit(&l, in, units, (size_t)n);
    }
    if (count > shown && l.left > 0) {
        snprintf(text, sizeof text, "%d more jobs", count - shown);
        say(&l, 0, l.soft, FONT_TEXT, text);
    }
    for (int i = 0; i < serve && l.left > 0; i++) {
        const json *s = services->item[i];
        const char *name = json_get_string(s, "name"), *state = json_get_string(s, "state");
        snprintf(text, sizeof text, "service %s: %s", name ? name : "?", state ? state : "?");
        say(&l, 0, l.soft, FONT_SMALL, text);
    }
}

box lanes_layout(picture *p, const plot_wants *w)
{
    box rest, none = { 0, 0, 0, 0 };
    if (!plot_begin(p, w, &rest))
        return none;
    const theme *t = w->theme;
    int gutter = plot_scaled(w, 22), axis = plot_scaled(w, PLOT_AXIS), apart = plot_scaled(w, 14);
    int queue = plot_least(plot_scaled(w, 260), rest.w * 2 / 5);
    box plot = { rest.x + gutter, rest.y, rest.w - gutter - queue - apart, rest.h - axis };
    if (plot.w < 10 || plot.h < 10)
        return none;
    double was;
    int rows = count_rows(w), budget = (int)plot_budget(w, &was);
    int line = plot_most(1, plot_scaled(w, 1)), small = plot_scaled(w, 13), last = plot.y - small;
    for (int row = 0; row < rows; row++) {
        int y = row_top(plot, rows, row), high = row_top(plot, rows, row + 1) - y;
        char text[8];
        snprintf(text, sizeof text, "%d", row + 1);
        if (y + high / 2 - small / 2 >= last + small) {     /* as many numbers as have room */
            last = y + high / 2 - small / 2;
            picture_text(p, (box){ rest.x, last, gutter - plot_scaled(w, 6), small }, row < budget ? t->soft : t->ink,
                         FONT_SMALL, ALIGN_RIGHT, text);
        }
        picture_fill(p, (box){ plot.x, y + high - line, plot.w, line }, t->line);
    }
    /* The budget as it was, under the last row it had where lanes were in use above it. */
    double from = stretch_from(w->time, w->now), span = w->time->span, lanes;
    for (double lo = from, at = from; plot_level(w, &at, &lanes); lo = at) {
        int x0 = (int)((lo - from) / span * plot.w), x1 = (int)((at - from) / span * plot.w + 0.5);
        if (lanes >= 1 && lanes < rows)
            picture_fill(p, (box){ plot.x + x0, row_top(plot, rows, (int)lanes) - line, plot_most(1, plot_least(x1, plot.w) - x0), line },
                         t->ink);
    }
    lay_held(p, w, plot, rows, budget);
    lay_blocks(p, w, plot, rows);
    plot_axis(p, w, plot);
    lay_queue(p, w, (box){ plot.x + plot.w + apart, rest.y, queue, rest.h });
    return plot;
}

/* What held the lane under the mouse, whose row it gives; or NULL. */
static const held *held_at(const plot_wants *w, box plot, int x, int y, int *of)
{
    int rows = count_rows(w), row = 0;
    double at = plot_time(w, plot, x), near_by = w->time->span / plot_most(1, plot.w) * 2, best = near_by;
    const held *found = NULL;
    while (row + 1 < rows && y >= row_top(plot, rows, row + 1))
        row++;
    *of = row;
    /* The one under the mouse, or a sliver within two pixels; a block only if nothing ran in it. */
    for (size_t i = 0; i < w->past->count; i++) {
        const held *h = &w->past->item[i];
        if (!(h->rows >> row & 1))
            continue;
        double off = at < h->from ? h->from - at : at >= h->to ? at - h->to : 0;
        if (off < best || (off == 0 && found && found->kind == HELD_BLOCK)) {
            if (h->kind == HELD_BLOCK && found && best == 0)
                continue;
            found = h;
            best = off;
        }
    }
    return found;
}

bool lanes_braked(const plot_wants *w, box plot, int x, int y, double *about)
{
    int row;
    double at = plot_time(w, plot, x), was;
    *about = w->time->span / plot_most(1, plot.w);
    return !held_at(w, plot, x, y, &row)
        && (held_rows(w, at, at + *about, count_rows(w), (int)plot_budget(w, &was)) >> row & 1);
}

void lanes_tip(char *tip, size_t room, const plot_wants *w, box plot, int x, int y)
{
    int row;
    double about;
    const held *found = held_at(w, plot, x, y, &row);
    tip[0] = 0;
    if (!found) {
        if (lanes_braked(w, plot, x, y, &about))
            snprintf(tip, room, "Lane %d\nfree, and held back by the brake:\nthe machine was busy (right-click for what)", row + 1);
        return;
    }
    char from[48], to[16], took[32], usual[48] = "";
    const past_job *job = found->job < 0 ? NULL : &w->past->job[found->job];
    bool runs = found->to == INFINITY;
    when_text(from, sizeof from, found->from, w->now, true);
    clock_text(to, sizeof to, runs ? w->now : found->to, true);
    span_text(took, sizeof took, (runs ? w->now : found->to) - found->from);
    if (runs && job && !job->warden && found->kind == HELD_UNIT) {
        const json *jobs = json_get(w->state, "jobs");
        for (size_t i = 0; i < json_count(jobs); i++) {
            double expected = state_expected(json_get(jobs->item[i], "units"), found->label);
            if (json_is_text(json_get(jobs->item[i], "id"), job->id) && expected >= 0) {
                char span[32];
                span_text(span, sizeof span, expected);
                snprintf(usual, sizeof usual, " of about %s", span);
            }
        }
    }
    snprintf(tip, room, "Lane %d\n%s%s%s\n%s%s%s\n%s%s%s%s, from %s%s%s", row + 1, job ? job->id : "service", job ? "  " : "",
             job ? job->name : "", found->kind == HELD_TOKEN ? "a lane more for " : found->idle >> row & 1 ? "kept idle beside " : "",
             found->kind == HELD_BLOCK ? "its block, idle here" : found->label, found->failed ? "\nfailed" : found->lost ? "\ncut off when its Warden ended" : "",
             runs ? "running for " : "", took, usual, found->lanes > 1 ? " on more than one lane" : "", from,
             runs ? "" : " to ", runs ? "" : to);
}
