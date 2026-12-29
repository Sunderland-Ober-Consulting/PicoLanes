#include "strip.h"

#include "state.h"

#include <stdio.h>
#include <string.h>

#define LANES 64                /* the most that are drawn; a budget is far below it */

typedef struct {
    const json *job;            /* the job, or NULL for a service's lane or a free one */
    const json *grant;          /* what runs on it, or NULL: a lane of a block that is idle */
    const json *service;
    bool idle;                  /* it is of the grant's backstop: claimed and left idle */
} cell;

/* A length given at 96 dots an inch, on this screen. */
static int scaled(const strip_wants *w, int length)
{
    return (length * w->dpi + 48) / 96;
}

static const char *text_of(const json *entry, const char *name)
{
    const char *s = json_get_string(entry, name);
    return s ? s : "?";
}

/* Put `what` on each lane that the list `rows` names. Returns the highest of them, or 0. */
static int settle(cell *cells, const json *rows, cell what)
{
    int highest = 0;
    for (size_t i = 0; i < json_count(rows); i++) {
        double n = json_is(rows->item[i], JSON_NUMBER) ? rows->item[i]->number : 0;
        if (n < 1 || n > LANES)
            continue;
        cells[(int)n] = what;
        if ((int)n > highest)
            highest = (int)n;
    }
    return highest;
}

static int most(int a, int b)
{
    return a > b ? a : b;
}

/* Who is on which lane, from 1. Returns the highest lane that is held. */
static int fill_cells(cell *cells, const json *state)
{
    int highest = 0;
    const json *services = json_get(state, "services"), *jobs = json_get(state, "jobs");
    for (size_t i = 0; i < json_count(services); i++) {
        const json *s = services->item[i];
        highest = most(highest, settle(cells, json_get(s, "rows"), (cell){ NULL, NULL, s, false }));
    }
    for (size_t i = 0; i < json_count(jobs); i++) {
        const json *job = jobs->item[i], *grants = json_get(job, "grants");
        /* A block's lanes first, and what runs within the block over them. */
        highest = most(highest, settle(cells, json_get(job, "block_rows"), (cell){ job, NULL, NULL, false }));
        for (size_t n = 0; n < json_count(grants); n++) {
            const json *g = grants->item[n];
            const json *rows = json_get(g, "rows");
            highest = most(highest, settle(cells, rows, (cell){ job, g, NULL, false }));
            unsigned long long idle = state_backstop(g);
            for (int lane = 1; lane <= LANES; lane++)
                if (idle >> (lane - 1) & 1)
                    cells[lane].idle = true;
        }
    }
    return highest;
}

static void cell_tip(char *tip, size_t room, const strip_wants *w, int lane, const cell *c, bool held)
{
    char ran[32], usual[32];
    if (c->service) {
        snprintf(tip, room, "Lane %d\nservice %s", lane, text_of(c->service, "name"));
        return;
    }
    if (!c->job && held) {
        snprintf(tip, room, "Lane %d is free, and held back:\nthe machine is busy (right-click for what)", lane);
        return;
    }
    if (!c->job) {
        snprintf(tip, room, "Lane %d is free", lane);
        return;
    }
    const char *id = text_of(c->job, "id"), *name = text_of(c->job, "name");
    if (!c->grant) {
        snprintf(tip, room, "Lane %d\n%s  %s\nits block, idle", lane, id, name);
        return;
    }
    const char *unit = json_get_string(c->grant, "unit");
    span_text(ran, sizeof ran, state_clock(w->state, c->grant, "for", w->now, 0));
    if (!unit) {
        snprintf(tip, room, "Lane %d\n%s  %s\na lane more for %s, %s", lane, id, name,
                 text_of(c->grant, "token"), ran);
        return;
    }
    if (c->idle) {
        snprintf(tip, room, "Lane %d\n%s  %s\nkept idle beside %s, %s", lane, id, name, unit, ran);
        return;
    }
    double expected = state_expected(json_get(c->job, "units"), unit);
    if (expected >= 0) {
        span_text(usual, sizeof usual, expected);
        snprintf(tip, room, "Lane %d\n%s  %s\n%s, %s of about %s", lane, id, name, unit, ran, usual);
    } else {
        snprintf(tip, room, "Lane %d\n%s  %s\n%s, %s", lane, id, name, unit, ran);
    }
}

static void lay_cells(picture *p, const strip_wants *w, box at, int budget)
{
    const theme *t = w->theme;
    cell cells[LANES + 1];
    memset(cells, 0, sizeof cells);
    int count = most(budget, fill_cells(cells, w->state));
    if (count > LANES)
        count = LANES;
    if (count < 1)
        return;
    /* The lanes above the budget stand a little apart. */
    int apart = count > budget && budget > 0 ? scaled(w, 5) : 0, gap = most(1, scaled(w, 2));
    /* The free lanes the brake holds back are dotted, the first of them (the owner,
       2026-12-20: "Every free lane"). An older Warden says no `brake`. */
    const json *brake = json_get(w->state, "brake");
    int held = json_get_true(brake, "on") ? (int)json_get_number(brake, "held", 0) : 0;
    for (int lane = 1; lane <= count; lane++) {
        int from = (at.w - apart + gap) * (lane - 1) / count, to = (at.w - apart + gap) * lane / count;
        box b = { at.x + from + (lane > budget ? apart : 0), at.y, most(1, to - from - gap), at.h };
        const cell *c = &cells[lane];
        const char *id = c->job ? text_of(c->job, "id") : NULL;
        unsigned colour = id ? job_colour(t, w->colours, id) : c->service ? t->plain : t->line;
        bool runs = (c->grant && !c->idle) || c->service;
        bool dotted = !c->job && !c->service && lane <= budget && held > 0;
        if (dotted)
            held--;
        shape *s = runs ? picture_fill(p, b, colour)
                 : c->idle ? picture_cross(p, b, colour)
                 : dotted ? picture_dots(p, b, colour)
                 : picture_frame(p, b, colour);
        cell_tip(s->tip, sizeof s->tip, w, lane, c, dotted);
        if (c->idle)
            continue;           /* a number would not be read across the diagonals */
        char label[16] = "";
        if (id) {
            /* The last two digits of the number, so that it reads in a narrow window (the
               owner, 2026-12-18): 56 for J-856, 05 for J-805. */
            int n = job_number(id);
            snprintf(label, sizeof label, n >= 100 ? "%02d" : "%d", n >= 100 ? n % 100 : n);
        } else if (c->service)
            snprintf(label, sizeof label, "s");
        if (label[0] && w->measure(w->with, FONT_SMALL, label) <= b.w)
            picture_text(p, b, runs ? ink_on(colour) : t->soft, FONT_SMALL, ALIGN_CENTRE, label);
    }
}

static void lay_past(picture *p, const strip_wants *w, box at, int budget)
{
    const theme *t = w->theme;
    double mean[TRACE_STEPS], top = budget > 0 ? budget : 1;
    for (int i = 0; i < TRACE_STEPS; i++) {
        mean[i] = trace_mean(w->used, i, w->now);
        if (mean[i] > top)
            top = mean[i];
    }
    for (int i = 0; i < TRACE_STEPS; i++) {
        int from = at.w * i / TRACE_STEPS, to = at.w * (i + 1) / TRACE_STEPS;
        int high = (int)(at.h * mean[i] / top + 0.5);
        if (mean[i] > 0.02 && high < 1)
            high = 1;           /* something ran, if little */
        if (high > 0 && to > from)
            picture_fill(p, (box){ at.x + from, at.y + at.h - high, to - from, high }, t->plain);
    }
    int line = most(1, scaled(w, 1));
    picture_fill(p, (box){ at.x, at.y + at.h, at.w, line }, t->line);
    if (budget > 0)
        picture_fill(p, (box){ at.x, at.y + at.h - (int)(at.h * budget / top + 0.5), at.w, line }, t->soft);
    /* One tip over the whole of it, carried by a text that is empty and so is not drawn. */
    shape *s = picture_text(p, at, t->soft, FONT_SMALL, ALIGN_LEFT, "");
    snprintf(s->tip, sizeof s->tip, "Lanes in use, the last %d minutes\nthe line is the budget, %d",
             (int)(TRACE_STEPS * TRACE_STEP / 60), budget);
}

static void job_tip(char *tip, size_t room, const strip_wants *w, const json *job)
{
    char ran[32], end[64] = "";
    const json *total = json_get(job, "total"), *at = json_get(json_get(job, "expected"), "at");
    const json *wait = json_get(job, "wait");
    span_text(ran, sizeof ran, state_clock(w->state, job, "for", w->now, 0));
    if (json_is(at, JSON_NUMBER)) {
        char left[32];
        span_text(left, sizeof left, at->number - w->now);
        if (at->number - w->now < 1)
            snprintf(end, sizeof end, "\nexpected to end about now");
        else
            snprintf(end, sizeof end, "\nexpected to end in about %s", left);
    }
    char idle[32] = "";
    if (state_idle(job) > 0)
        snprintf(idle, sizeof idle, ", %d kept idle", state_idle(job));
    int n = snprintf(tip, room, "%s  %s\n%.0f lane(s)%s, here for %s\n%.0f done", text_of(job, "id"),
                     text_of(job, "name"), json_get_number(job, "lanes", 0), idle, ran,
                     json_get_number(job, "done", 0));
    if (n > 0 && (size_t)n < room && json_is(total, JSON_NUMBER))
        n += snprintf(tip + n, room - (size_t)n, " of %.0f", total->number);
    if (n > 0 && (size_t)n < room)
        n += snprintf(tip + n, room - (size_t)n, ", %d waiting%s", state_waiting(job), end);
    if (n > 0 && (size_t)n < room && json_get_string(wait, "for")) {
        const char *holder = json_get_string(wait, "holder");
        n += snprintf(tip + n, room - (size_t)n, "\nwaits for %s%s%s", json_get_string(wait, "for"),
                      holder ? ", held by " : "", holder ? holder : "");
    }
    char trouble[256];
    if (n > 0 && (size_t)n < room && state_trouble(w->state, job, w->now, trouble, sizeof trouble))
        snprintf(tip + n, room - (size_t)n, "\n%s", trouble);
}

static void lay_jobs(picture *p, const strip_wants *w, box at)
{
    const theme *t = w->theme;
    const json *jobs = json_get(w->state, "jobs");
    size_t count = json_count(jobs);
    int x = at.x, right = at.x + at.w, mark = scaled(w, 8), gap = scaled(w, 4), apart = scaled(w, 12);
    if (!count) {
        picture_text(p, at, t->soft, FONT_TEXT, ALIGN_LEFT, "no jobs");
        return;
    }
    for (size_t i = 0; i < count; i++) {
        const json *job = jobs->item[i];
        char label[64], more[32];
        int waits = state_waiting(job);
        char trouble[8];
        bool wrong = state_trouble(w->state, job, w->now, trouble, sizeof trouble);
        int n = snprintf(label, sizeof label, "%s%s %.0f", wrong ? "! " : "", text_of(job, "id"),
                         json_get_number(job, "lanes", 0));
        if (waits > 0 && n > 0 && (size_t)n < sizeof label)
            snprintf(label + n, sizeof label - (size_t)n, " (+%d)", waits);
        int wide = mark + gap + w->measure(w->with, FONT_TEXT, label);
        /* The last that fits leaves room to say how many more there are. */
        snprintf(more, sizeof more, "%d more", (int)(count - i));
        int spare = i + 1 < count ? apart + w->measure(w->with, FONT_TEXT, more) : 0;
        if (i > 0 && x + wide + spare > right) {
            picture_text(p, (box){ x, at.y, most(0, right - x), at.h }, t->soft, FONT_TEXT, ALIGN_LEFT, more);
            return;
        }
        picture_fill(p, (box){ x, at.y + (at.h - mark) / 2, mark, mark }, job_colour(t, w->colours, json_get_string(job, "id")));
        int from = x + mark + gap;
        picture_text(p, (box){ from, at.y, most(0, right - from < wide - mark - gap ? right - from : wide - mark - gap), at.h },
                     t->ink, FONT_TEXT, ALIGN_LEFT, label);
        /* One tip over the mark and the text. */
        shape *s = picture_text(p, (box){ x, at.y, wide, at.h }, t->ink, FONT_TEXT, ALIGN_LEFT, "");
        job_tip(s->tip, sizeof s->tip, w, job);
        x += wide + apart;
    }
}

static void lay_head(picture *p, const strip_wants *w, box at, int budget)
{
    const theme *t = w->caption && w->head.h > 0 ? w->caption : w->theme;
    const json *jobs = json_get(w->state, "jobs");
    char text[64];
    int waits = 0;
    for (size_t i = 0; i < json_count(jobs); i++)
        waits += state_waiting(jobs->item[i]);
    snprintf(text, sizeof text, "%.0f/%d", json_get_number(w->state, "used", 0), budget);
    int wide = w->measure(w->with, FONT_STRONG, text);
    shape *s = picture_text(p, (box){ at.x, at.y, wide, at.h }, t->ink, FONT_STRONG, ALIGN_LEFT, text);
    snprintf(s->tip, sizeof s->tip, "Lanes in use, of the budget\nthe most so far: %.0f\nWarden %s",
             json_get_number(w->state, "peak", 0), text_of(w->state, "release"));
    int from = at.x + wide + scaled(w, 10);
    snprintf(text, sizeof text, "%d waiting", waits);
    int right = w->measure(w->with, FONT_TEXT, text);
    picture_text(p, (box){ at.x + at.w - right, at.y, right, at.h }, t->ink, FONT_TEXT, ALIGN_RIGHT, text);
    bool stops = json_get_true(w->state, "draining");
    const char *store = state_store_trouble(w->state);
    char quiet[64];
    snprintf(quiet, sizeof quiet, "! no word from Warden for %.0f s", w->unheard);
    const char *note = w->unheard > 0 ? quiet : stops ? "Warden is stopping" : store ? "! history not written"
        : json_get_true(json_get(w->state, "load"), "held") ? "system load" : NULL;
    int room = at.x + at.w - right - scaled(w, 10) - from;
    if (note && room > 0) {
        s = picture_text(p, (box){ from, at.y, room, at.h }, note[0] == '!' ? t->ink : t->soft, FONT_TEXT,
                         ALIGN_LEFT, note);
        if (w->unheard > 0)
            snprintf(s->tip, sizeof s->tip, "Warden has not answered for %.0f s: it may hang", w->unheard);
        else if (store && !stops)
            snprintf(s->tip, sizeof s->tip, "Warden cannot write its history: %s", store);
    }
}

void strip_layout(picture *p, const strip_wants *w)
{
    const theme *t = w->theme;
    int pad = scaled(w, 8), gap = scaled(w, 6), text = scaled(w, 18);
    picture_clear(p);
    picture_fill(p, (box){ 0, 0, w->width, w->height }, t->surface);
    if (w->caption && w->head.h > 0)
        picture_fill(p, (box){ 0, 0, w->width, w->head.y + w->head.h }, w->caption->surface);
    box head = w->head.h > 0 ? w->head : (box){ pad, pad, w->width - 2 * pad, text };
    if (w->width - 2 * pad < 1)
        return;
    if (!w->state) {
        int top = w->head.h > 0 ? head.y + head.h : pad;
        box at = { pad, top, w->width - 2 * pad, most(text, w->height - pad - top) };
        picture_text(p, at, t->soft, FONT_TEXT, ALIGN_CENTRE, w->absent ? w->absent : "No Warden is listening");
        return;
    }
    int budget = (int)json_get_number(w->state, "budget", 0);
    if (head.w > 0)
        lay_head(p, w, head, budget);
    box at = { pad, head.y + head.h + gap, w->width - 2 * pad, scaled(w, 20) };
    lay_cells(p, w, at, budget);
    /* The past has the height that the other three leave. */
    int last = w->height - pad - text;
    at.y += at.h + gap;
    at.h = last - gap / 2 - at.y;
    if (at.h >= scaled(w, 8))
        lay_past(p, w, at, budget);
    lay_jobs(p, w, (box){ pad, last, w->width - 2 * pad, text });
}
