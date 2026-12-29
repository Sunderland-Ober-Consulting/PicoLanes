/* The stacked chart and the table of jobs (topics/lookout.md section 3b): who has how much. */

#include "plot.h"
#include "state.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The lanes of every job over the columns of the plot, the services' last. */
typedef struct {
    double *mean;               /* `cols` for each band */
    double *idle;               /* the same, of the lanes that are claimed and left idle: not in `mean` */
    int *job;                   /* each band's place in the past's jobs, or -1 */
    int bands, cols;
    double top;                 /* the most lanes in any column */
} stack;

/* An earlier Warden's jobs come first, and each one's by number. */
static bool comes_after(const past_job *a, const past_job *b)
{
    if (a->warden != b->warden)
        return !a->warden || (b->warden && a->warden > b->warden);
    return job_number(a->id) > job_number(b->id);
}

static void add_up(stack *s, const past *p, double from, double to, int cols)
{
    int *band = json_room(NULL, ((size_t)p->jobs + 1) * sizeof *band);
    double a_column = (to - from) / cols;
    memset(s, 0, sizeof *s);
    s->cols = cols;
    s->job = json_room(NULL, ((size_t)p->jobs + 1) * sizeof *s->job);
    for (int i = 0; i <= p->jobs; i++)
        band[i] = -1;
    /* The jobs in the order they came to be known, which a late answer mixes: by number. */
    for (size_t i = 0; i < p->count; i++)
        if (p->item[i].from < to && p->item[i].to > from)
            band[p->item[i].job < 0 ? p->jobs : p->item[i].job] = 0;
    for (int i = 0; i < p->jobs; i++) {
        if (band[i] < 0)
            continue;
        int at = s->bands++;
        for (; at > 0 && comes_after(&p->job[s->job[at - 1]], &p->job[i]); at--)
            s->job[at] = s->job[at - 1];
        s->job[at] = i;
    }
    if (band[p->jobs] == 0)
        s->job[s->bands++] = -1;
    for (int b = 0; b < s->bands; b++)
        band[s->job[b] < 0 ? p->jobs : s->job[b]] = b;
    size_t cells = (size_t)plot_most(1, s->bands) * (size_t)cols;
    s->mean = json_room(NULL, cells * sizeof *s->mean);
    s->idle = json_room(NULL, cells * sizeof *s->idle);
    for (size_t i = 0; i < cells; i++)
        s->mean[i] = s->idle[i] = 0;
    for (size_t i = 0; i < p->count; i++) {
        const held *h = &p->item[i];
        /* Within a block the lanes are the block's, and a backstop only says which are idle. */
        int lanes = (h->inside ? 0 : h->lanes) - h->backstop;
        if ((!lanes && !h->backstop) || h->from >= to || h->to <= from)
            continue;
        size_t first = (size_t)band[h->job < 0 ? p->jobs : h->job] * (size_t)cols;
        double *mean = s->mean + first, *idle = s->idle + first;
        double lo = h->from > from ? (h->from - from) / a_column : 0;
        double hi = h->to < to ? (h->to - from) / a_column : cols;
        for (int c = (int)lo; c < cols && c < hi; c++) {
            double part = (hi < c + 1 ? hi : c + 1) - (lo > c ? lo : c);
            mean[c] += part * lanes;
            idle[c] += part * h->backstop;
        }
    }
    for (int c = 0; c < cols; c++) {
        double sum = 0;
        for (int b = 0; b < s->bands; b++)
            sum += s->mean[(size_t)b * (size_t)cols + (size_t)c] + s->idle[(size_t)b * (size_t)cols + (size_t)c];
        if (sum > s->top)
            s->top = sum;
    }
    free(band);
}

/* One job's lanes, on top of what is there: `below` has its height in each column and `sum` its
   lanes. Gives the widest rectangle that is at least `small` high. */
static box lay_band(picture *p, box plot, const double *mean, int *below, double *sum, double a_lane, int line, int small,
                    unsigned colour, shape_kind kind)
{
    box widest = { 0, 0, 0, 0 };
    /* Columns of one height are one rectangle. The sums are rounded, not the bands, so that
       the bands meet. */
    for (int c = 0; c < plot.w;) {
        int lo = below[c], hi = (int)((sum[c] + mean[c]) * a_lane + 0.5), first = c;
        while (c < plot.w && below[c] == lo && (int)((sum[c] + mean[c]) * a_lane + 0.5) == hi) {
            sum[c] += mean[c];
            below[c++] = hi;
        }
        if (hi <= lo)
            continue;
        /* A thin line of the ground between one job and the next; none under a job's own
           idle lanes. */
        int apart = kind == SHAPE_FILL && lo > 0 && hi - lo > 3 * line ? line : 0;
        box r = { plot.x + first, plot.y + plot.h - hi, c - first, hi - lo - apart };
        if (kind == SHAPE_HATCH)
            picture_hatch(p, r, colour);
        else if (kind == SHAPE_GRID)
            picture_grid(p, r, colour);
        else
            picture_fill(p, r, colour);
        if (r.h >= small && r.w > widest.w)
            widest = r;
    }
    return widest;
}

/* The machine's busy processors over the columns, below 0 where none is known: a line one `line`
   high, which steps where it changes (the owner, 2026-12-20: "A line over the chart"). */
static void lay_load(picture *p, box plot, const double *busy, double a_lane, int line, unsigned colour)
{
    int before = -1;            /* the last column's height, or -1 */
    for (int c = 0; c < plot.w;) {
        if (busy[c] < 0) {
            before = -1;
            c++;
            continue;
        }
        int high = plot_least((int)(busy[c] * a_lane + 0.5), plot.h), first = c;
        while (c < plot.w && busy[c] >= 0 && plot_least((int)(busy[c] * a_lane + 0.5), plot.h) == high)
            c++;
        if (before >= 0 && before != high) {
            int lo = before < high ? before : high, hi = before < high ? high : before;
            picture_fill(p, (box){ plot.x + first, plot.y + plot.h - hi, line, hi - lo + line }, colour);
        }
        picture_fill(p, (box){ plot.x + first, plot.y + plot.h - high, c - first, line }, colour);
        before = high;
    }
}

/* A series' mean over each column, below 0 where nothing is known; lanes held back below 0 are none. */
static double *series_columns(const series *s, double from, double to, int cols, bool none)
{
    double *out = json_room(NULL, (size_t)plot_most(1, cols) * sizeof *out), a_column = (to - from) / cols;
    for (int c = 0; c < cols; c++) {
        out[c] = past_series_mean(s, from + c * a_column, from + (c + 1) * a_column);
        if (none && out[c] < 0)
            out[c] = 0;
    }
    return out;
}

static void lay_stack(picture *p, const plot_wants *w, box plot)
{
    const theme *t = w->theme;
    stack s;
    double from = stretch_from(w->time, w->now), budget, most = plot_budget(w, &budget);
    add_up(&s, w->past, from, stretch_to(w->time, w->now), plot.w);
    double *back = series_columns(&w->past->held_back, from, stretch_to(w->time, w->now), plot.w, true);
    double *busy = series_columns(&w->past->busy, from, stretch_to(w->time, w->now), plot.w, false);
    /* The lanes held back stand on what is in use, and the load may be above both. */
    for (int c = 0; c < plot.w; c++) {
        double all = back[c];
        for (int b = 0; b < s.bands; b++)
            all += s.mean[(size_t)b * (size_t)s.cols + (size_t)c] + s.idle[(size_t)b * (size_t)s.cols + (size_t)c];
        if (all > s.top)
            s.top = all;
        if (busy[c] > s.top)
            s.top = busy[c];
    }
    double top = most > 1 ? most : 1;
    if (s.top > top + 0.01)
        top = ceil(s.top - 0.01);
    /* Over the budget there is a little room, so that its line does not lie on the edge. */
    double a_lane = plot.h / (top * 1.06);
    int line = plot_most(1, plot_scaled(w, 1)), gutter = plot_scaled(w, 26), small = plot_scaled(w, 14);
    int *below = json_room(NULL, (size_t)plot.w * sizeof *below);
    double *sum = json_room(NULL, (size_t)plot.w * sizeof *sum);
    for (int c = 0; c < plot.w; c++) {
        below[c] = 0;
        sum[c] = 0;
    }
    for (int b = 0; b < s.bands; b++) {
        const char *id = s.job[b] < 0 ? NULL : w->past->job[s.job[b]].id;
        unsigned colour = past_colour(w, s.job[b]);
        size_t first = (size_t)b * (size_t)s.cols;
        box widest = lay_band(p, plot, s.mean + first, below, sum, a_lane, line, small, colour, SHAPE_FILL);
        lay_band(p, plot, s.idle + first, below, sum, a_lane, line, small, colour, SHAPE_HATCH);
        char label[16];
        snprintf(label, sizeof label, "%d", id ? job_number(id) : 0);
        if (id && widest.w >= w->measure(w->with, FONT_SMALL, label) + 2 * line)
            picture_text(p, widest, ink_on(colour), FONT_SMALL, ALIGN_CENTRE, label);
    }
    /* What the brake held back: the free lanes, dotted on top of what was in use. */
    lay_band(p, plot, back, below, sum, a_lane, line, small, t->soft, SHAPE_GRID);
    free(sum);
    free(below);
    free(s.mean);
    free(s.idle);
    free(s.job);
    free(back);
    /* The budget as it was: a line that steps where it changed, and breaks where no Warden ran. */
    double lanes;
    for (double lo = from, at = from; plot_level(w, &at, &lanes); lo = at) {
        int left = (int)((lo - from) / w->time->span * plot.w), right = (int)((at - from) / w->time->span * plot.w + 0.5);
        if (lanes >= 0)
            picture_fill(p, (box){ plot.x + left, plot.y + plot.h - (int)(lanes * a_lane + 0.5),
                                   plot_most(1, plot_least(right, plot.w) - left), line }, t->ink);
    }
    lay_load(p, plot, busy, a_lane, line, t->soft);
    free(busy);
    /* The scale: nothing, the last budget there, and the most if that is more. */
    double marks[3] = { 0, budget, top };
    for (int i = 0; i < 3; i++) {
        if ((i == 1 && budget < 0) || (i == 2 && (top - (budget > 0 ? budget : 0)) * a_lane < small))
            continue;
        char text[16];
        int y = plot.y + plot.h - (int)(marks[i] * a_lane + 0.5);
        snprintf(text, sizeof text, "%.0f", marks[i]);
        picture_text(p, (box){ plot.x - gutter, y - small / 2, gutter - plot_scaled(w, 6), small }, t->soft,
                     FONT_SMALL, ALIGN_RIGHT, text);
    }
}

/* ------------------------------------------------------------------ more than two hours: by project */

/* What of a day's answer is on screen, for each project and, last, for the services. */
typedef struct {
    double seconds;             /* lane-seconds */
    int jobs;
} part_of_day;

/* The time of a step of the answer that lies between two moments; its beginning is `*lo`. */
static double step_within(const day *d, int step, double from, double to, double *lo)
{
    double hi = d->from + (step + 1) * d->step;
    *lo = d->from + step * d->step;
    if (hi > d->to)
        hi = d->to;
    if (hi > to)
        hi = to;
    if (*lo < from)
        *lo = from;
    return hi - *lo;
}

/* Give each project its lane-seconds and its jobs. `there` is the lane-seconds there were to share,
   over the time of which Warden says it. */
static part_of_day *add_projects(const day *d, double from, double to, double *there)
{
    part_of_day *part = json_room(NULL, ((size_t)d->projects + 1) * sizeof *part);
    double lo;
    *there = 0;
    for (int i = 0; i <= d->projects; i++)
        part[i] = (part_of_day){ 0, 0 };
    for (int i = 0; i < d->steps; i++) {
        double time = step_within(d, i, from, to, &lo);
        if (time > 0 && d->budget[i] > 0)
            *there += time * d->budget[i];
    }
    for (int i = 0; i < d->count; i++) {
        const day_series *one = &d->series[i];
        part_of_day *of = &part[one->project < 0 ? d->projects : one->project];
        double before = of->seconds;
        for (int n = 0; n < one->count; n++) {
            double time = step_within(d, one->first + n, from, to, &lo);
            if (time > 0)
                of->seconds += time * one->lanes[n];
        }
        of->jobs += of->seconds > before;
    }
    return part;
}

static unsigned project_colour(const plot_wants *w, int project)
{
    return project < 0 ? w->theme->plain : w->theme->series[project % SERIES];
}

static void lay_day(picture *p, const plot_wants *w, box plot, const part_of_day *part)
{
    const theme *t = w->theme;
    const day *d = w->day;
    double from = stretch_from(w->time, w->now), to = stretch_to(w->time, w->now), a_column = (to - from) / plot.w;
    size_t bands = (size_t)d->projects + 1, cells = bands * (size_t)plot.w;
    double *mean = json_room(NULL, cells * sizeof *mean), *sum = json_room(NULL, (size_t)plot.w * sizeof *sum);
    int *below = json_room(NULL, (size_t)plot.w * sizeof *below);
    for (size_t i = 0; i < cells; i++)
        mean[i] = 0;
    for (int i = 0; i < d->count; i++) {
        const day_series *one = &d->series[i];
        double *row = mean + (size_t)(one->project < 0 ? d->projects : one->project) * (size_t)plot.w;
        for (int n = 0; n < one->count; n++) {
            double lo, time = step_within(d, one->first + n, from, to, &lo);
            if (time <= 0 || one->lanes[n] <= 0)
                continue;
            double left = (lo - from) / a_column, right = (lo + time - from) / a_column;
            for (int c = (int)left; c < plot.w && c < right; c++)
                row[c] += ((right < c + 1 ? right : c + 1) - (left > c ? left : c)) * one->lanes[n];
        }
    }
    /* What the brake held back, and the machine's load, over the columns: each step's mean,
       spread as the lanes are. */
    double *back = json_room(NULL, (size_t)plot.w * sizeof *back), *busy = json_room(NULL, (size_t)plot.w * sizeof *busy);
    double *known = json_room(NULL, (size_t)plot.w * sizeof *known);
    for (int pass = 0; pass < 2; pass++) {
        double *out = pass ? busy : back, *in = d->held && d->busy ? (pass ? d->busy : d->held) : NULL;
        for (int c = 0; c < plot.w; c++)
            out[c] = known[c] = 0;
        for (int i = 0; in && i < d->steps; i++) {
            double lo, time = step_within(d, i, from, to, &lo);
            if (time <= 0 || in[i] < 0)
                continue;
            double left = (lo - from) / a_column, right = (lo + time - from) / a_column;
            for (int c = (int)left; c < plot.w && c < right; c++) {
                double share = (right < c + 1 ? right : c + 1) - (left > c ? left : c);
                out[c] += share * in[i];
                known[c] += share;
            }
        }
        for (int c = 0; c < plot.w; c++)
            out[c] = known[c] > 0 ? out[c] / known[c] : pass ? -1 : 0;
    }
    free(known);
    double top = 1, most = 0, budget = -1;     /* the last budget on screen */
    for (int c = 0; c < plot.w; c++) {
        double all = 0;
        for (size_t b = 0; b < bands; b++)
            all += mean[b * (size_t)plot.w + (size_t)c];
        if (all + back[c] > most)
            most = all + back[c];
        if (busy[c] > most)
            most = busy[c];
        sum[c] = 0;
        below[c] = 0;
    }
    for (int i = 0; i < d->steps; i++) {
        double lo;
        if (step_within(d, i, from, to, &lo) > 0 && d->budget[i] > most)
            most = d->budget[i];
        if (step_within(d, i, from, to, &lo) > 0 && d->budget[i] >= 0)
            budget = d->budget[i];
    }
    if (most > top + 0.01)
        top = ceil(most - 0.01);
    double a_lane = plot.h / (top * 1.06);
    int line = plot_most(1, plot_scaled(w, 1)), gutter = plot_scaled(w, 26), small = plot_scaled(w, 14);
    for (size_t b = 0; b < bands; b++) {
        int project = b < (size_t)d->projects ? (int)b : -1;
        if (part[b].seconds <= 0)
            continue;
        unsigned colour = project_colour(w, project);
        /* No line of the ground between two: the height changes at nearly every column, and they
           would be specks. */
        box widest = lay_band(p, plot, mean + b * (size_t)plot.w, below, sum, a_lane, 0, small, colour, SHAPE_FILL);
        const char *name = project < 0 ? "services" : d->project[project];
        if (widest.w >= w->measure(w->with, FONT_SMALL, name) + 2 * line)
            picture_text(p, widest, ink_on(colour), FONT_SMALL, ALIGN_CENTRE, name);
    }
    lay_band(p, plot, back, below, sum, a_lane, 0, small, t->soft, SHAPE_GRID);
    free(below);
    free(sum);
    free(mean);
    free(back);
    /* The lanes there were to share, as they were: a line that breaks where no Warden ran. */
    for (int i = 0; i < d->steps;) {
        double lo, time = step_within(d, i, from, to, &lo), lanes = d->budget[i], end = lo + time;
        int n = i + 1;
        if (time <= 0 || lanes < 0) {
            i = n;
            continue;
        }
        for (double next; n < d->steps && d->budget[n] == lanes && (time = step_within(d, n, from, to, &next)) > 0; n++)
            end = next + time;
        int left = (int)((lo - from) / a_column), right = (int)((end - from) / a_column + 0.5);
        picture_fill(p, (box){ plot.x + left, plot.y + plot.h - (int)(lanes * a_lane + 0.5),
                               plot_most(1, plot_least(right, plot.w) - left), line }, t->ink);
        i = n;
    }
    lay_load(p, plot, busy, a_lane, line, t->soft);
    free(busy);
    double marks[3] = { 0, budget, top };
    for (int i = 0; i < 3; i++) {
        if ((i == 1 && budget < 0) || (i == 2 && (top - (budget > 0 ? budget : 0)) * a_lane < small))
            continue;
        char text[16];
        int y = plot.y + plot.h - (int)(marks[i] * a_lane + 0.5);
        snprintf(text, sizeof text, "%.0f", marks[i]);
        picture_text(p, (box){ plot.x - gutter, y - small / 2, gutter - plot_scaled(w, 6), small }, t->soft,
                     FONT_SMALL, ALIGN_RIGHT, text);
    }
}

enum { PROJECT, HOURS, SHARE, SHARE_BAR, JOBS, DAY_COLUMNS };

static void lay_projects(picture *p, const plot_wants *w, box at, int high, const part_of_day *part, double there)
{
    static const struct { const char *head; int wide; text_align align; } COLUMN[DAY_COLUMNS] = {
        [PROJECT] = { "project", 170, ALIGN_LEFT }, [HOURS] = { "lane-hours", 74, ALIGN_RIGHT },
        [SHARE] = { "of the lanes there were", 130, ALIGN_RIGHT }, [SHARE_BAR] = { "", 120, ALIGN_LEFT },
        [JOBS] = { "jobs", 50, ALIGN_RIGHT }
    };
    const theme *t = w->theme;
    const day *d = w->day;
    int apart = plot_scaled(w, 12), mark = plot_scaled(w, 8), x = at.x, lines = at.h / high - 1, shown = 0, rows = 0;
    box col[DAY_COLUMNS];
    for (int i = 0; i < DAY_COLUMNS; i++) {
        int wide = plot_least(plot_scaled(w, COLUMN[i].wide), plot_most(0, at.x + at.w - x));
        col[i] = (box){ x, at.y, wide, high };
        x += wide + apart;
        if (wide > 0)
            picture_text(p, col[i], t->soft, FONT_SMALL, COLUMN[i].align, COLUMN[i].head);
    }
    /* The one with the most first; and at the end all of them, which says how full the time was. */
    int *order = json_room(NULL, ((size_t)d->projects + 1) * sizeof *order);
    part_of_day all = { 0, 0 };
    for (int i = 0; i <= d->projects; i++) {
        if (part[i].seconds <= 0)
            continue;
        int n = rows++;
        for (; n > 0 && part[order[n - 1]].seconds < part[i].seconds; n--)
            order[n] = order[n - 1];
        order[n] = i;
        all.seconds += part[i].seconds;
        all.jobs += i < d->projects ? part[i].jobs : 0;
    }
    for (int i = 0; i <= rows && shown < lines; i++, shown++) {
        bool last = i == rows;
        if (!last && rows + 1 > lines && shown == lines - 2)
            i = rows - 1;       /* no room for each: the next line says how many are left out */
        const part_of_day *one = last ? &all : &part[order[i]];
        int y = at.y + high * (shown + 1), which = last ? -1 : order[i];
        char text[96];
        if (!last && rows + 1 > lines && shown == lines - 2) {
            snprintf(text, sizeof text, "%d more", rows - shown);
            picture_text(p, (box){ col[PROJECT].x, y, at.w, high }, t->soft, FONT_TEXT, ALIGN_LEFT, text);
            continue;
        }
        if (!last)
            picture_fill(p, (box){ col[PROJECT].x, y + (high - mark) / 2, mark, mark },
                         project_colour(w, which < d->projects ? which : -1));
        box b = { col[PROJECT].x + mark + plot_scaled(w, 6), y, plot_most(0, col[PROJECT].w - mark - plot_scaled(w, 6)), high };
        font_name font = last ? FONT_STRONG : FONT_TEXT;
        picture_text(p, b, t->ink, font, ALIGN_LEFT, last ? "all" : which < d->projects ? d->project[which] : "services");
#define CELL(i) (box){ col[i].x, y, col[i].w, high }
        snprintf(text, sizeof text, "%.1f", one->seconds / 3600);
        picture_text(p, CELL(HOURS), t->ink, font, ALIGN_RIGHT, text);
        if (there > 0) {
            double share = one->seconds / there;
            snprintf(text, sizeof text, "%.0f %%", share * 100);
            picture_text(p, CELL(SHARE), t->ink, font, ALIGN_RIGHT, text);
            b = (box){ col[SHARE_BAR].x, y + (high - mark) / 2, col[SHARE_BAR].w, mark };
            if (b.w > 0) {
                picture_frame(p, b, t->soft);
                b.w = (int)(b.w * (share < 1 ? share : 1));
                if (b.w > 0)
                    picture_fill(p, b, t->soft);
            }
        }
        if (last || which < d->projects) {
            snprintf(text, sizeof text, "%d", one->jobs);
            picture_text(p, CELL(JOBS), t->ink, font, ALIGN_RIGHT, text);
        }
#undef CELL
    }
    free(order);
}

/* Whether `name` is one of the names in a list with ", " between them. */
static bool listed(const char *names, const char *name)
{
    size_t length = strlen(name);
    for (const char *at = names; (at = strstr(at, name)) != NULL; at++)
        if ((at == names || at[-1] == ' ') && (at[length] == ',' || !at[length]))
            return true;
    return false;
}

/* The mean of a project's lanes at a moment, and the names of the jobs that had them. */
static void day_tip(char *tip, size_t room, const plot_wants *w, double at)
{
    const day *d = w->day;
    char when[48], names[128];
    when_text(when, sizeof when, at, w->now, false);
    int step = d->steps && at >= d->from && at < d->to ? (int)((at - d->from) / d->step) : -1;
    double total = 0;
    for (int i = 0; step >= 0 && i < d->count; i++)
        if (step >= d->series[i].first && step < d->series[i].first + d->series[i].count)
            total += d->series[i].lanes[step - d->series[i].first];
    int n = snprintf(tip, room, step >= 0 && d->budget[step] < 0 ? "%s    no Warden ran" : "%s    %.1f lanes in use", when, total);
    for (int project = 0; step >= 0 && project <= d->projects && n > 0 && (size_t)n < room; project++) {
        double lanes = 0;
        int more = 0, length = 0;
        names[0] = 0;
        for (int i = 0; i < d->count; i++) {
            const day_series *one = &d->series[i];
            if ((one->project < 0 ? d->projects : one->project) != project || step < one->first
                || step >= one->first + one->count || one->lanes[step - one->first] <= 0)
                continue;
            lanes += one->lanes[step - one->first];
            if (listed(names, one->name))
                continue;       /* it ran again */
            if (length + strlen(one->name) + 3 < sizeof names && more == 0)
                length += snprintf(names + length, sizeof names - (size_t)length, "%s%s", length ? ", " : "", one->name);
            else
                more++;
        }
        if (lanes <= 0)
            continue;
        n += snprintf(tip + n, room - (size_t)n, "\n%.1f    %s:  %s%s", lanes,
                      project < d->projects ? d->project[project] : "services", names, more ? ", ..." : "");
    }
    if (step >= 0 && d->held && d->held[step] > 0 && n > 0 && (size_t)n < room)
        n += snprintf(tip + n, room - (size_t)n, "\n%.1f    held back by the brake", d->held[step]);
    if (step >= 0 && d->busy && d->busy[step] >= 0 && n > 0 && (size_t)n < room)
        snprintf(tip + n, room - (size_t)n, "\nthe machine: %.1f processors busy", d->busy[step]);
}

/* ------------------------------------------------------------------ the table */

enum { JOB, LANES, BAR, UNITS, TIME, ENDS, WAITS, COLUMNS };

static void lay_row(picture *p, const plot_wants *w, const box *at, int y, int high, const json *job)
{
    const theme *t = w->theme;
    const char *id = json_get_string(job, "id"), *name = json_get_string(job, "name");
    double done = json_get_number(job, "done", 0);
    const json *total = json_get(job, "total");
    int mark = plot_scaled(w, 8);
    char text[256], waits[128];
#define CELL(i) (box){ at[i].x, y, at[i].w, high }
    picture_fill(p, (box){ at[JOB].x, y + (high - mark) / 2, mark, mark }, job_colour(t, w->colours, id));
    char trouble[256];
    bool wrong = state_trouble(w->state, job, w->now, trouble, sizeof trouble);
    snprintf(text, sizeof text, "%s%s  %s", wrong ? "! " : "", id ? id : "?", name ? name : "?");
    box b = CELL(JOB);
    b.x += mark + plot_scaled(w, 6);
    b.w -= mark + plot_scaled(w, 6);
    picture_text(p, b, t->ink, FONT_TEXT, ALIGN_LEFT, text);
    snprintf(text, sizeof text, "%.0f", json_get_number(job, "lanes", 0));
    picture_text(p, CELL(LANES), t->ink, FONT_TEXT, ALIGN_RIGHT, text);
    if (json_is(total, JSON_NUMBER) && total->number > 0) {
        double part = done / total->number;
        b = (box){ at[BAR].x, y + (high - mark) / 2, at[BAR].w, mark };
        picture_frame(p, b, t->soft);
        b.w = (int)(b.w * (part < 1 ? part : 1));
        if (b.w > 0)
            picture_fill(p, b, t->soft);
    }
    snprintf(text, sizeof text, "%.0f / %d", done, state_waiting(job));
    picture_text(p, CELL(UNITS), t->ink, FONT_TEXT, ALIGN_RIGHT, text);
    span_text(text, sizeof text, state_clock(w->state, job, "for", w->now, 0));
    picture_text(p, CELL(TIME), t->ink, FONT_TEXT, ALIGN_RIGHT, text);
    job_ends(text, sizeof text, w->state, job, w->now);
    picture_text(p, CELL(ENDS), t->ink, FONT_TEXT, ALIGN_RIGHT, text);
    job_waits(waits, sizeof waits, job);
    if (at[WAITS].w > 0)
        picture_text(p, CELL(WAITS), t->ink, FONT_TEXT, ALIGN_LEFT, waits);
#undef CELL
    /* What may be cut short in the row, whole. */
    const json *label = json_get(job, "label");
    shape *s = picture_text(p, (box){ at[JOB].x, y, w->width - 2 * at[JOB].x, high }, t->ink, FONT_TEXT, ALIGN_LEFT, "");
    snprintf(s->tip, sizeof s->tip, "%s  %s%s%s%s%s%s%s", id ? id : "?", name ? name : "?",
             label && json_is(label, JSON_STRING) && label->string[0] ? "\n" : "",
             label && json_is(label, JSON_STRING) ? label->string : "", waits[0] ? "\nwaits for " : "", waits,
             wrong ? "\n" : "", wrong ? trouble : "");
}

static void lay_table(picture *p, const plot_wants *w, box at, int high)
{
    static const struct { const char *head; int wide; text_align align; } COLUMN[COLUMNS] = {
        [JOB] = { "job", 0, ALIGN_LEFT }, [LANES] = { "lanes", 40, ALIGN_RIGHT }, [BAR] = { "", 70, ALIGN_LEFT },
        [UNITS] = { "done / waiting", 84, ALIGN_RIGHT }, [TIME] = { "here for", 52, ALIGN_RIGHT },
        [ENDS] = { "ends in", 80, ALIGN_RIGHT }, [WAITS] = { "waits for", 0, ALIGN_LEFT }
    };
    const theme *t = w->theme;
    const json *jobs = json_get(w->state, "jobs");
    int apart = plot_scaled(w, 12), left = at.w - apart * (COLUMNS - 1), x = at.x, count = (int)json_count(jobs);
    box col[COLUMNS];
    for (int i = 0; i < COLUMNS; i++)
        left -= plot_scaled(w, COLUMN[i].wide);
    left = plot_most(left, 0);
    for (int i = 0; i < COLUMNS; i++) {
        int wide = i == JOB ? plot_least(left, plot_most(left * 6 / 10, plot_scaled(w, 120)))
            : i == WAITS ? at.x + at.w - x : plot_scaled(w, COLUMN[i].wide);
        col[i] = (box){ x, at.y, plot_most(wide, 0), high };
        x += wide + apart;
        if (col[i].w > 0)
            picture_text(p, col[i], t->soft, FONT_SMALL, COLUMN[i].align, COLUMN[i].head);
    }
    int lines = at.h / high - 1;
    for (int i = 0; i < count; i++) {
        int y = at.y + high * (i + 1);
        if (i == lines - 1 && count > lines) {
            char text[32];
            snprintf(text, sizeof text, "%d more jobs", count - i);
            picture_text(p, (box){ at.x, y, at.w, high }, t->soft, FONT_TEXT, ALIGN_LEFT, text);
            break;
        }
        if (i >= lines)
            break;
        lay_row(p, w, col, y, high, jobs->item[i]);
    }
    if (!count && lines > 0)
        picture_text(p, (box){ at.x, at.y + high, at.w, high }, t->soft, FONT_TEXT, ALIGN_LEFT, "no jobs");
}

/* ------------------------------------------------------------------ the table of a time before now */

/* What a job of the past, or last the services, had of the time on screen. */
typedef struct {
    double seconds;             /* lane-seconds */
    int most;                   /* lanes at once */
    int ended, failed;          /* units that ended in the time, and of them those that failed */
    double first, last;         /* when its records begin and end, for a job with no row of its own */
    bool there;                 /* it held lanes in the time */
} part_of_time;

/* A lane's beginning or end, for counting the most at once. */
typedef struct {
    double at;
    int lanes;                  /* below 0 at an end */
    int band;
} change;

static int by_time(const void *a, const void *b)
{
    const change *x = a, *y = b;
    if (x->at != y->at)
        return x->at < y->at ? -1 : 1;
    return x->lanes - y->lanes;         /* an end before a beginning at the same moment */
}

/* Give each job its part of the time from `from` to `to`, and the services theirs; the last, one
   more, is all of them. `there` is the lane-seconds there were to share, as the budget was. */
static part_of_time *add_jobs(const plot_wants *w, double from, double to, double *there)
{
    const past *p = w->past;
    size_t bands = (size_t)p->jobs + 2, changes = 0;
    part_of_time *part = json_room(NULL, bands * sizeof *part);
    change *change_at = json_room(NULL, (2 * p->count + 1) * sizeof *change_at);
    int *at_once = json_room(NULL, bands * sizeof *at_once);
    for (size_t i = 0; i < bands; i++) {
        part[i] = (part_of_time){ 0, 0, 0, 0, INFINITY, -INFINITY, false };
        at_once[i] = 0;
    }
    *there = 0;
    double lanes;
    for (double lo = from, at = from; past_level(p, json_get_number(w->state, "budget", 0), &at, to, &lanes); lo = at)
        if (lanes > 0)
            *there += (at - lo) * lanes;
    for (size_t i = 0; i < p->count; i++) {
        const held *h = &p->item[i];
        int band = h->job < 0 ? p->jobs : h->job;
        part_of_time *of = &part[band];
        if (h->from < of->first)
            of->first = h->from;
        if (h->to > of->last)
            of->last = h->to;
        if (h->from >= to || h->to <= from)
            continue;
        of->there = true;
        if (h->kind == HELD_UNIT && h->to < to) {
            of->ended++;
            of->failed += h->failed;
        }
        if (h->inside || h->lanes <= 0)
            continue;
        double lo = h->from > from ? h->from : from, hi = h->to < to ? h->to : to;
        of->seconds += (hi - lo) * h->lanes;
        change_at[changes++] = (change){ lo, h->lanes, band };
        change_at[changes++] = (change){ hi, -h->lanes, band };
    }
    qsort(change_at, changes, sizeof *change_at, by_time);
    part_of_time *all = &part[bands - 1];
    for (size_t i = 0; i < changes; i++) {
        int band = change_at[i].band;
        at_once[band] += change_at[i].lanes;
        at_once[bands - 1] += change_at[i].lanes;
        part[band].most = plot_most(part[band].most, at_once[band]);
        all->most = plot_most(all->most, at_once[bands - 1]);
    }
    for (size_t i = 0; i + 1 < bands; i++) {
        all->seconds += part[i].seconds;
        all->ended += part[i].ended;
        all->failed += part[i].failed;
    }
    free(at_once);
    free(change_at);
    return part;
}

enum { WHO, HELD, PART, PART_BAR, MOST, ENDED, CAME, WENT, LABEL, PAST_COLUMNS };

static void lay_past_jobs(picture *p, const plot_wants *w, box at, int high, const part_of_time *part, double there)
{
    static const struct { const char *head; int wide; text_align align; } COLUMN[PAST_COLUMNS] = {
        [WHO] = { "job", 170, ALIGN_LEFT }, [HELD] = { "lane-time", 64, ALIGN_RIGHT },
        [PART] = { "of the lanes", 76, ALIGN_RIGHT }, [PART_BAR] = { "", 60, ALIGN_LEFT },
        [MOST] = { "most", 40, ALIGN_RIGHT }, [ENDED] = { "ended / failed", 84, ALIGN_RIGHT },
        [CAME] = { "came", 64, ALIGN_RIGHT }, [WENT] = { "went", 64, ALIGN_RIGHT }, [LABEL] = { "label", 0, ALIGN_LEFT }
    };
    const theme *t = w->theme;
    const past *had = w->past;
    double end = stretch_to(w->time, w->now);
    int apart = plot_scaled(w, 12), mark = plot_scaled(w, 8), x = at.x, lines = at.h / high - 1, shown = 0, rows = 0;
    box col[PAST_COLUMNS];
    for (int i = 0; i < PAST_COLUMNS; i++) {
        int wide = plot_least(i == LABEL ? at.x + at.w - x : plot_scaled(w, COLUMN[i].wide), plot_most(0, at.x + at.w - x));
        col[i] = (box){ x, at.y, wide, high };
        x += wide + apart;
        if (wide > 0)
            picture_text(p, col[i], t->soft, FONT_SMALL, COLUMN[i].align, COLUMN[i].head);
    }
    /* The one with the most first, the services among them; and at the end all of them. */
    int *order = json_room(NULL, ((size_t)had->jobs + 1) * sizeof *order);
    for (int i = 0; i <= had->jobs; i++) {
        if (!part[i].there)
            continue;
        int n = rows++;
        for (; n > 0 && part[order[n - 1]].seconds < part[i].seconds; n--)
            order[n] = order[n - 1];
        order[n] = i;
    }
    for (int i = 0; i <= rows && shown < lines; i++, shown++) {
        bool last = i == rows;
        int y = at.y + high * (shown + 1), which = last ? -1 : order[i];
        char text[160], came[48] = "", went[48] = "";
        if (!last && rows + 1 > lines && shown == lines - 2) {
            snprintf(text, sizeof text, "%d more", rows - shown);
            picture_text(p, (box){ col[WHO].x, y, at.w, high }, t->soft, FONT_TEXT, ALIGN_LEFT, text);
            i = rows - 1;       /* no room for each: the line says how many are left out */
            continue;
        }
        const part_of_time *one = last ? &part[had->jobs + 1] : &part[which];
        const past_job *job = !last && which < had->jobs ? &had->job[which] : NULL;
        font_name font = last ? FONT_STRONG : FONT_TEXT;
        if (job)
            snprintf(text, sizeof text, "%s  %s", job->id, job->name);
        else
            snprintf(text, sizeof text, "%s", last ? "all" : "services");
        if (!last)
            picture_fill(p, (box){ col[WHO].x, y + (high - mark) / 2, mark, mark }, past_colour(w, job ? which : -1));
        box b = { col[WHO].x + mark + plot_scaled(w, 6), y, plot_most(0, col[WHO].w - mark - plot_scaled(w, 6)), high };
        picture_text(p, b, t->ink, font, ALIGN_LEFT, text);
#define CELL(i) (box){ col[i].x, y, col[i].w, high }
        span_text(text, sizeof text, one->seconds);
        picture_text(p, CELL(HELD), t->ink, font, ALIGN_RIGHT, text);
        if (there > 0) {
            double share = one->seconds / there;
            snprintf(text, sizeof text, "%.0f %%", share * 100);
            picture_text(p, CELL(PART), t->ink, font, ALIGN_RIGHT, text);
            b = (box){ col[PART_BAR].x, y + (high - mark) / 2, col[PART_BAR].w, mark };
            if (b.w > 0) {
                picture_frame(p, b, t->soft);
                b.w = (int)(b.w * (share < 1 ? share : 1));
                if (b.w > 0)
                    picture_fill(p, b, t->soft);
            }
        }
        snprintf(text, sizeof text, "%d", one->most);
        picture_text(p, CELL(MOST), t->ink, font, ALIGN_RIGHT, text);
        snprintf(text, sizeof text, "%d / %d", one->ended, one->failed);
        picture_text(p, CELL(ENDED), t->ink, font, ALIGN_RIGHT, text);
        if (job) {
            /* Its own row says when it came and went; else its records do, as far as they go. */
            double from = job->row ? job->came : one->first, to = job->row ? job->went : one->last;
            unsigned ink = job->row ? t->ink : t->soft;
            when_text(came, sizeof came, from, end, true);
            if (to == INFINITY)
                snprintf(went, sizeof went, "%s", job->row ? "still here" : "");
            else
                when_text(went, sizeof went, to, end, true);
            picture_text(p, CELL(CAME), ink, font, ALIGN_RIGHT, came);
            picture_text(p, CELL(WENT), ink, font, ALIGN_RIGHT, went);
            if (job->label && col[LABEL].w > 0)
                picture_text(p, CELL(LABEL), t->ink, font, ALIGN_LEFT, job->label);
            /* What may be cut short in the row, whole. */
            shape *s = picture_text(p, (box){ col[WHO].x, y, plot_most(0, at.x + at.w - col[WHO].x), high }, t->ink, font,
                                    ALIGN_LEFT, "");
            snprintf(s->tip, sizeof s->tip, "%s  %s%s%s\ncame %s%s%s%s", job->id, job->name,
                     job->label && job->label[0] ? "\n" : "", job->label ? job->label : "", came,
                     to == INFINITY ? "" : ", went ", to == INFINITY ? "" : went, job->row ? "" : " (as far as its records go)");
        }
#undef CELL
    }
    free(order);
}

box chart_layout(picture *p, const plot_wants *w)
{
    box rest, none = { 0, 0, 0, 0 };
    if (!plot_begin(p, w, &rest))
        return none;
    int high = plot_scaled(w, 19), gutter = plot_scaled(w, 26), axis = plot_scaled(w, PLOT_AXIS + 6);
    /* The table has a line for each job, up to half of the height, and at least three lines. */
    double there = 0;
    double from = stretch_from(w->time, w->now), to = stretch_to(w->time, w->now);
    part_of_day *part = plot_long(w) ? add_projects(w->day, from, to, &there) : NULL;
    /* A time before now has the jobs that were in it, added up, in place of those of now. */
    part_of_time *then = !part && plot_before_now(w) ? add_jobs(w, from, to, &there) : NULL;
    int lines = plot_most(3, (int)json_count(json_get(w->state, "jobs")) + 1);
    if (part) {
        lines = 2;
        for (int i = 0; i <= w->day->projects; i++)
            lines += part[i].seconds > 0;
    } else if (then) {
        lines = 2;
        for (int i = 0; i <= w->past->jobs; i++)
            lines += then[i].there;
    }
    int table = plot_least(lines, plot_most(2, rest.h / 2 / high)) * high;
    box plot = { rest.x + gutter, rest.y, rest.w - gutter, rest.h - table - axis };
    if (plot.w < 10 || plot.h < 10) {
        free(part);
        free(then);
        return none;
    }
    if (part) {
        lay_day(p, w, plot, part);
        plot_axis(p, w, plot);
        lay_projects(p, w, (box){ rest.x, rest.y + rest.h - table, rest.w, table }, high, part, there);
        free(part);
        return plot;
    }
    lay_stack(p, w, plot);
    plot_axis(p, w, plot);
    if (then)
        lay_past_jobs(p, w, (box){ rest.x, rest.y + rest.h - table, rest.w, table }, high, then, there);
    else
        lay_table(p, w, (box){ rest.x, rest.y + rest.h - table, rest.w, table }, high);
    free(then);
    return plot;
}

bool chart_braked(const plot_wants *w, box plot, int x, double *about)
{
    double at = plot_time(w, plot, x);
    *about = w->time->span / plot_most(1, plot.w);
    if (!plot_long(w))
        return past_series_mean(&w->past->held_back, at, at + *about) > 0;
    const day *d = w->day;
    int step = d->steps && at >= d->from && at < d->to ? (int)((at - d->from) / d->step) : -1;
    *about = d->step;
    return step >= 0 && d->held && d->held[step] > 0;
}

void chart_tip(char *tip, size_t room, const plot_wants *w, box plot, int x, int y)
{
    (void)y;
    const past *p = w->past;
    double at = plot_time(w, plot, x);
    if (plot_long(w)) {
        day_tip(tip, room, w, at);
        return;
    }
    int total = 0, n;
    char when[48];
    when_text(when, sizeof when, at, w->now, true);
    int *lanes = json_room(NULL, ((size_t)p->jobs + 1) * sizeof *lanes);
    int *idle = json_room(NULL, ((size_t)p->jobs + 1) * sizeof *idle);
    for (int i = 0; i <= p->jobs; i++)
        lanes[i] = idle[i] = 0;
    for (size_t i = 0; i < p->count; i++) {
        const held *h = &p->item[i];
        if (h->from <= at && at < h->to)
            idle[h->job < 0 ? p->jobs : h->job] += h->backstop;
        if (!h->inside && h->from <= at && at < h->to) {
            lanes[h->job < 0 ? p->jobs : h->job] += h->lanes;
            total += h->lanes;
        }
    }
    n = snprintf(tip, room, "%s    %d lane%s in use", when, total, total == 1 ? "" : "s");
    for (int i = 0; i <= p->jobs && n > 0 && (size_t)n < room; i++) {
        char kept[32] = "";
        if (!lanes[i])
            continue;
        if (idle[i])
            snprintf(kept, sizeof kept, ", %d kept idle", idle[i]);
        n += snprintf(tip + n, room - (size_t)n, "\n%d    %s  %s%s", lanes[i], i < p->jobs ? p->job[i].id : "services",
                      i < p->jobs ? p->job[i].name : "", kept);
    }
    /* The brake and the load at that moment, as the column under the mouse has them. */
    double a_column = w->time->span / (plot.w > 0 ? plot.w : 1);
    double back = past_series_mean(&p->held_back, at, at + a_column), busy = past_series_mean(&p->busy, at, at + a_column);
    if (back > 0 && n > 0 && (size_t)n < room)
        n += snprintf(tip + n, room - (size_t)n, "\n%.0f    held back by the brake", back);
    if (busy >= 0 && n > 0 && (size_t)n < room)
        snprintf(tip + n, room - (size_t)n, "\nthe machine: %.1f processors busy", busy);
    free(idle);
    free(lanes);
}
