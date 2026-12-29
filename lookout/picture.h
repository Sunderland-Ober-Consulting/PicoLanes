/* What a view is laid out as: which rectangle goes where, in what colour, with what text. The
   views make one of these from the state, with no window, and `window.c` paints it. */

#ifndef LOOKOUT_PICTURE_H
#define LOOKOUT_PICTURE_H

#include "json.h"

#include <stdbool.h>
#include <stddef.h>

/* A cross is a frame with its two diagonals; a hatch is slanted lines with the ground between;
   dots are a frame with a grid of dots inside, which line up across neighbouring shapes. A grid is
   the dots alone, for a shape of many narrow pieces, whose frames would fill it. */
typedef enum { SHAPE_FILL, SHAPE_FRAME, SHAPE_CROSS, SHAPE_HATCH, SHAPE_DOTS, SHAPE_GRID, SHAPE_TEXT } shape_kind;
typedef enum { FONT_TEXT, FONT_STRONG, FONT_SMALL, FONTS } font_name;
typedef enum { ALIGN_LEFT, ALIGN_RIGHT, ALIGN_CENTRE } text_align;
typedef struct { int x, y, w, h; } box;

typedef struct {
    shape_kind kind;
    box at;
    unsigned colour;            /* 0xRRGGBB */
    font_name font;             /* a text's */
    text_align align;
    char text[96];              /* UTF-8 */
    char tip[320];              /* what the mouse over it says, in lines; empty for nothing */
} shape;

typedef struct {
    shape *shape;               /* painted in this order */
    size_t count, room;
} picture;

#define SERIES 8
typedef struct {
    unsigned surface, ink, soft, line;  /* the ground; text; lesser text; lines and empty lanes */
    unsigned plain;                     /* what is no job's: a service's lanes, the past's bars */
    unsigned series[SERIES];            /* the jobs' colours, in their fixed order */
} theme;

extern const theme THEME_LIGHT, THEME_DARK;

/* How wide a text is in a font. The window's measures with GDI, the tests' counts letters. */
typedef int (*measure_text)(void *with, font_name font, const char *text);

void picture_clear(picture *p);
void picture_free(picture *p);
/* Each gives the shape, for its `tip` to be set, good until the next is added. */
shape *picture_fill(picture *p, box at, unsigned colour);
shape *picture_frame(picture *p, box at, unsigned colour);
shape *picture_cross(picture *p, box at, unsigned colour);
shape *picture_hatch(picture *p, box at, unsigned colour);
shape *picture_dots(picture *p, box at, unsigned colour);
shape *picture_grid(picture *p, box at, unsigned colour);
shape *picture_text(picture *p, box at, unsigned colour, font_name font, text_align align, const char *text);
/* The last shape at the point that has a tip, or NULL. */
const shape *picture_tip_at(const picture *p, int x, int y);

/* The colours that jobs have been given, by their numbers. */
typedef struct {
    signed char *given;         /* a place in the series, or -1 */
    char **name;                /* and the job's name, or NULL */
    int room;
    /* the same for jobs of earlier Wardens, and with KEPT for `warden` what was given before the
       connection was lost; `awaited` if it ran then, and so may come back */
    struct earlier { int warden, number, place; char *name; bool awaited; } *earlier;
    int earliers, earlier_room;
    int ended[SERIES];          /* how many jobs that had ended were given each colour */
} colours;

/* A job's number, from its id `J-11`. */
int job_number(const char *id);
/* Give each job of the state that has no colour yet one that no other job there has: its
   number's own, or the next that is free. With more jobs than colours, one that the fewest
   have. A job that had one before the connection was lost has it again, if no other job there
   has it now. A job keeps its colour for good, also when it has ended. Returns whether it learnt of a
   job, so that `colours_earlier` may answer otherwise than before. */
bool colours_settle(colours *c, const json *state);
/* The same for a job that has ended before the window was open, once it is known. These cycle
   through all the colours, those that no job of the state has first. */
void colours_give(colours *c, const json *state, const char *id, const char *name);
/* The place in the series of a job of an earlier Warden, given in the same way and kept; or -1 if
   this Warden has a job of the same number and name. That is the same job, which ran on across a
   swap, and has the colour `job_colour` says. */
int colours_earlier(colours *c, const json *state, int warden, const char *id, const char *name);
/* The connection is lost, and the next Warden may number its jobs anew: what was given is known by
   number and name together from now on. `state` is the last one, or NULL if it was lost before: a new
   job leaves the colours of those that ran in it to them, while there are others. */
void colours_lost(colours *c, const json *state);
void colours_clear(colours *c);
/* A job's colour in the theme; its number's own if it was given none. In the past colours come
   again, so a job's number is always beside its colour. `c` may be NULL. */
unsigned job_colour(const theme *t, const colours *c, const char *id);
/* The ink, dark or light, that reads better on a colour. */
unsigned ink_on(unsigned colour);
/* A span of time in words: `38 s`, `4 min`, `1.5 h`. */
void span_text(char *to, size_t room, double seconds);

#endif
