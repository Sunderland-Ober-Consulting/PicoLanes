#include "picture.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The series are a palette checked for colour-blind readers in this order, on each ground:
   neighbours in the order are told apart. Any two of the eight are not, so a colour never
   stands alone for a job. */
const theme THEME_LIGHT = {
    0xFFFFFF, 0x191919, 0x666666, 0xD8D8D8, 0x9A9A9A,
    { 0x257DE0, 0xF47230, 0x00B894, 0xF2A600, 0xEE7FAC, 0x008A17, 0x6A4CE2, 0xEC4647 }
};
const theme THEME_DARK = {
    0x191919, 0xEFEFEF, 0x9C9C9C, 0x3C3C3C, 0x7C7C7C,
    { 0x338CED, 0xE76624, 0x00A888, 0xD28E05, 0xE24D8B, 0x0AAC23, 0x9887EF, 0xEB6263 }
};

void picture_clear(picture *p)
{
    p->count = 0;
}

void picture_free(picture *p)
{
    free(p->shape);
    memset(p, 0, sizeof *p);
}

static shape *add(picture *p, shape_kind kind, box at, unsigned colour)
{
    if (p->count == p->room) {
        p->room = p->room ? p->room * 2 : 64;
        p->shape = json_room(p->shape, p->room * sizeof *p->shape);
    }
    shape *s = &p->shape[p->count++];
    memset(s, 0, sizeof *s);
    s->kind = kind;
    s->at = at;
    s->colour = colour;
    return s;
}

shape *picture_fill(picture *p, box at, unsigned colour)
{
    return add(p, SHAPE_FILL, at, colour);
}

shape *picture_frame(picture *p, box at, unsigned colour)
{
    return add(p, SHAPE_FRAME, at, colour);
}

shape *picture_cross(picture *p, box at, unsigned colour)
{
    return add(p, SHAPE_CROSS, at, colour);
}

shape *picture_hatch(picture *p, box at, unsigned colour)
{
    return add(p, SHAPE_HATCH, at, colour);
}

shape *picture_dots(picture *p, box at, unsigned colour)
{
    return add(p, SHAPE_DOTS, at, colour);
}

shape *picture_grid(picture *p, box at, unsigned colour)
{
    return add(p, SHAPE_GRID, at, colour);
}

shape *picture_text(picture *p, box at, unsigned colour, font_name font, text_align align, const char *text)
{
    shape *s = add(p, SHAPE_TEXT, at, colour);
    s->font = font;
    s->align = align;
    snprintf(s->text, sizeof s->text, "%s", text);
    return s;
}

const shape *picture_tip_at(const picture *p, int x, int y)
{
    for (size_t i = p->count; i-- > 0;) {
        const shape *s = &p->shape[i];
        if (s->tip[0] && x >= s->at.x && x < s->at.x + s->at.w && y >= s->at.y && y < s->at.y + s->at.h)
            return s;
    }
    return NULL;
}

#define MOST_GIVEN 1000000      /* the largest job number whose colour is kept */

int job_number(const char *id)
{
    const char *dash = id ? strrchr(id, '-') : NULL;
    return dash ? (int)strtol(dash + 1, NULL, 10) : 0;      /* the largest, if it is larger */
}

/* The place in the series that a job was given, or -1. */
static int given(const colours *c, int number)
{
    return c && number > 0 && number < c->room ? c->given[number] : -1;
}

/* How many jobs of the state have each colour. */
static void count_colours(int *have, const colours *c, const json *state)
{
    const json *jobs = json_get(state, "jobs");
    memset(have, 0, SERIES * sizeof *have);
    for (size_t i = 0; i < json_count(jobs); i++) {
        int at = given(c, job_number(json_get_string(jobs->item[i], "id")));
        if (at >= 0)
            have[at]++;
    }
}

/* The colour that the fewest have, from a number's own on. */
static int choose(const int *have, int n)
{
    int own = (n - 1) % SERIES, best = own;
    for (int k = 1; k < SERIES; k++)
        if (have[(own + k) % SERIES] < have[best])
            best = (own + k) % SERIES;
    return best;
}

/* The colour for a job that had ended: the one that the fewest such were given, and of those the
   one that the fewest jobs of the state have. By the state's alone, with seven jobs there, all of
   the past would have the one colour left. */
static int choose_ended(colours *c, const json *state, int n)
{
    int have[SERIES], jobs = (int)json_count(json_get(state, "jobs"));
    count_colours(have, c, state);
    for (int i = 0; i < SERIES; i++)
        have[i] += c->ended[i] * (jobs + 1);        /* so that this goes first */
    int at = choose(have, n);
    c->ended[at]++;
    return at;
}

/* Keep the number's colour. The table goes by the number, up to MOST_GIVEN. */
static void keep(colours *c, int n, int place)
{
    if (n >= c->room) {
        int room = n + 64;
        c->given = json_room(c->given, (size_t)room);
        memset(c->given + c->room, -1, (size_t)(room - c->room));
        c->name = json_room(c->name, (size_t)room * sizeof *c->name);
        for (int i = c->room; i < room; i++)
            c->name[i] = NULL;
        c->room = room;
    }
    c->given[n] = (signed char)place;
}

static bool same_name(const char *a, const char *b)
{
    return a && b && strcmp(a, "?") != 0 && strcmp(a, b) == 0;      /* "?": none is known */
}

/* Keep the name of a number that has a colour. Returns whether it is news. */
static bool keep_name(colours *c, int n, const char *name)
{
    if (given(c, n) < 0 || !name || (c->name[n] && strcmp(c->name[n], name) == 0))
        return false;
    free(c->name[n]);
    c->name[n] = json_copy_text(name);
    return true;
}

#define KEPT (-1)               /* for a Warden's number, where none is known any more */

/* What the job of this number and name had, under an earlier Warden or before the connection was
   lost; or NULL. */
static struct earlier *had(const colours *c, int n, const char *name)
{
    for (int i = c->earliers; i-- > 0;)
        if (c->earlier[i].number == n && same_name(c->earlier[i].name, name))
            return &c->earlier[i];
    return NULL;
}

static void add_earlier(colours *c, int warden, int n, int place, const char *name)
{
    if (c->earliers == c->earlier_room) {
        c->earlier_room = c->earlier_room ? c->earlier_room * 2 : 32;
        c->earlier = json_room(c->earlier, (size_t)c->earlier_room * sizeof *c->earlier);
    }
    c->earlier[c->earliers++] = (struct earlier){ warden, n, place, name ? json_copy_text(name) : NULL, false };
}

/* The colour for a new job that runs: one that the fewest who run have, and of those one that the
   fewest have who ran as the connection was lost and are not back. */
static int choose_new(const colours *c, const int *have, int n)
{
    int both[SERIES];
    for (int i = 0; i < SERIES; i++)
        both[i] = have[i] * (c->earliers + 1);
    for (int i = 0; i < c->earliers; i++)
        if (c->earlier[i].awaited && given(c, c->earlier[i].number) < 0)
            both[c->earlier[i].place]++;
    return choose(both, n);
}

bool colours_settle(colours *c, const json *state)
{
    const json *jobs = json_get(state, "jobs");
    int have[SERIES];
    bool news = false;
    count_colours(have, c, state);
    /* Those that had a colour first, so that no other job takes it. */
    for (size_t i = 0; c->earliers && i < json_count(jobs); i++) {
        int n = job_number(json_get_string(jobs->item[i], "id"));
        const struct earlier *e;
        if (n < 1 || n > MOST_GIVEN || given(c, n) >= 0)
            continue;
        e = had(c, n, json_get_string(jobs->item[i], "name"));
        if (e && !have[e->place]) {
            keep(c, n, e->place);
            have[e->place]++;
        }
    }
    for (size_t i = 0; i < json_count(jobs); i++) {
        int n = job_number(json_get_string(jobs->item[i], "id"));
        if (n < 1)
            continue;
        if (given(c, n) < 0) {
            /* One beyond any that Warden gives is not kept, and has its number's own. */
            int at = n > MOST_GIVEN ? (n - 1) % SERIES : choose_new(c, have, n);
            if (n <= MOST_GIVEN)
                keep(c, n, at);
            have[at]++;
        }
        news |= keep_name(c, n, json_get_string(jobs->item[i], "name"));
    }
    return news;
}

void colours_give(colours *c, const json *state, const char *id, const char *name)
{
    int n = job_number(id);
    if (n >= 1 && n <= MOST_GIVEN && given(c, n) < 0) {
        const struct earlier *e = had(c, n, name);
        keep(c, n, e ? e->place : choose_ended(c, state, n));
    }
    keep_name(c, n, name);
}

int colours_earlier(colours *c, const json *state, int warden, const char *id, const char *name)
{
    int n = job_number(id);
    if (n < 1 || (given(c, n) >= 0 && same_name(c->name[n], name)))
        return -1;
    for (int i = 0; i < c->earliers; i++) {
        const struct earlier *e = &c->earlier[i];
        if (e->number == n && e->warden == warden)
            return e->place;
    }
    struct earlier *e = had(c, n, name);
    if (e && e->warden == KEPT) {
        e->warden = warden;
        return e->place;
    }
    /* With one of that name, it ran on from one earlier Warden to the next. */
    int at = e ? e->place : choose_ended(c, state, n);
    add_earlier(c, warden, n, at, name);
    return at;
}

void colours_lost(colours *c, const json *state)
{
    /* One entry for each number and name, and none with no name, which nothing could find. */
    int left = 0;
    for (int i = 0; i < c->earliers; i++) {
        struct earlier e = c->earlier[i];
        bool again = !same_name(e.name, e.name);
        for (int k = 0; !again && k < left; k++)
            again = c->earlier[k].number == e.number && same_name(c->earlier[k].name, e.name);
        if (again) {
            free(e.name);
            continue;
        }
        e.warden = KEPT;
        c->earlier[left++] = e;
    }
    c->earliers = left;
    for (int n = 0; n < c->room; n++) {
        if (!c->name[n])
            continue;
        struct earlier *e = had(c, n, c->name[n]);
        if (e)
            e->place = c->given[n];
        else if (same_name(c->name[n], c->name[n]))
            add_earlier(c, KEPT, n, c->given[n], c->name[n]);
        free(c->name[n]);
    }
    const json *jobs = json_get(state, "jobs");
    for (int i = 0; state && i < c->earliers; i++)
        c->earlier[i].awaited = false;
    for (size_t i = 0; i < json_count(jobs); i++) {
        struct earlier *e = had(c, job_number(json_get_string(jobs->item[i], "id")), json_get_string(jobs->item[i], "name"));
        if (e)
            e->awaited = true;
    }
    free(c->given);
    free(c->name);
    c->given = NULL;
    c->name = NULL;
    c->room = 0;
}

void colours_clear(colours *c)
{
    for (int i = 0; i < c->room; i++)
        free(c->name[i]);
    for (int i = 0; i < c->earliers; i++)
        free(c->earlier[i].name);
    free(c->given);
    free(c->name);
    free(c->earlier);
    memset(c, 0, sizeof *c);
}

unsigned job_colour(const theme *t, const colours *c, const char *id)
{
    int n = job_number(id), at = given(c, n);
    return n < 1 ? t->plain : t->series[at >= 0 ? at : (n - 1) % SERIES];
}

unsigned ink_on(unsigned colour)
{
    unsigned r = colour >> 16 & 0xFF, g = colour >> 8 & 0xFF, b = colour & 0xFF;
    return r * 299 + g * 587 + b * 114 > 110u * 1000 ? 0x191919 : 0xFFFFFF;
}

void span_text(char *to, size_t room, double seconds)
{
    if (seconds < 0)
        seconds = 0;
    if (seconds < 90)
        snprintf(to, room, "%.0f s", seconds);
    else if (seconds < 5400)
        snprintf(to, room, "%.0f min", seconds / 60);
    else
        snprintf(to, room, "%.1f h", seconds / 3600);
}
