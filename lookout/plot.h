/* What the two larger views share: the stretch of time they show, its axis, the line above, and
   how a job is put into words. The stacked chart is chart.c, the lane strips are lanes.c
   (topics/lookout.md sections 3a, 3b and 3d). No window. */

#ifndef LOOKOUT_PLOT_H
#define LOOKOUT_PLOT_H

#include "day.h"
#include "json.h"
#include "past.h"
#include "picture.h"

#define SPAN_LEAST 60.0         /* seconds on screen: a minute, ten to begin with */
#define SPAN_FIRST 600.0
#define SPAN_UNITS PAST_KEPT    /* the most at which single units are shown: two hours */
#define SPAN_MOST DAY_MOST      /* and by project, in the stacked chart: a day */

#define PLOT_WIDTH 900          /* the size of a larger view at 96 dots an inch, to begin with */
#define PLOT_HEIGHT 460
#define PLOT_LEAST_WIDTH 480
#define PLOT_LEAST_HEIGHT 260

/* The time on screen. At now it moves with the clock; scrolled back it stands still. */
typedef struct {
    double span;
    double to;                  /* its end, when it is not at now */
    bool still;
} stretch;

double stretch_to(const stretch *s, double now);
double stretch_from(const stretch *s, double now);
/* `by` is above 1 for more time on screen, up to `most`. Scrolled back, the moment `about` stays in
   its place. It stops at SPAN_UNITS on the way past it. */
void stretch_scale(stretch *s, double by, double most, double about, double now);
/* This much time on screen at once, about the middle of what was there. */
void stretch_show(stretch *s, double span, double now);
/* By `by` spans, below 0 for further back. At now again, it moves with the clock. `since` is
   from when on there is anything. */
void stretch_move(stretch *s, double by, double since, double now);

typedef struct {
    const json *state;          /* or NULL: no Warden is listening */
    const past *past;
    bool asking;                /* what is to be shown has been asked for and is not here */
    const stretch *time;
    double now;                 /* seconds since 1970 */
    int width, height, dpi;
    const theme *theme;
    measure_text measure;
    void *with;
    const colours *colours;     /* the jobs' */
    const day *day;             /* for a time longer than SPAN_UNITS */
    const char *absent;         /* what is said with no state; NULL: no Warden is listening */
    double unheard;             /* seconds Warden has said nothing, when that is long; else 0 */
    box head;                   /* where the top line goes, the rest below it: in the window, its
                                   titlebar; with no height, a line at the top of the view */
    const theme *caption;       /* or NULL: the titlebar's colours, its ground across the whole
                                   width and the head's height, the head's texts in its inks */
} plot_wants;

/* Whether the time on screen is so long that the chart shows projects and not jobs. */
bool plot_long(const plot_wants *w);

/* Each view gives back where its plot is, for the mouse. */
box chart_layout(picture *p, const plot_wants *w);
box lanes_layout(picture *p, const plot_wants *w);
/* What the mouse says at a point of the plot. Empty for nothing. */
void chart_tip(char *tip, size_t room, const plot_wants *w, box plot, int x, int y);
void lanes_tip(char *tip, size_t room, const plot_wants *w, box plot, int x, int y);
/* Whether the brake held back lanes at a point of the plot: for the chart, in its column. In
   `about` the seconds that column covers. */
bool chart_braked(const plot_wants *w, box plot, int x, double *about);
bool lanes_braked(const plot_wants *w, box plot, int x, int y, double *about);

/* ---- for the two views themselves */

int plot_scaled(const plot_wants *w, int length);
/* The ground and the line above; false when there is no Warden, and nothing else to lay out. */
bool plot_begin(picture *p, const plot_wants *w, box *rest);
/* The time under the plot, and what of the plot is from before Warden's record. */
void plot_axis(picture *p, const plot_wants *w, box plot);
#define PLOT_AXIS 18            /* the height of the axis's texts */
double plot_time(const plot_wants *w, box plot, int x);
void clock_text(char *to, size_t room, double at, bool seconds);
/* The time with the day before it, if that is not the day of `now`. */
void when_text(char *to, size_t room, double at, double now, bool seconds);
unsigned past_colour(const plot_wants *w, int job);     /* a job of the past, or -1 for a service */
/* Whether the time on screen ends before now. */
bool plot_before_now(const plot_wants *w);
/* The budget over the time on screen as it was, a level at a time (`past_level`): under a Warden
   that does not say, the state's of now. */
bool plot_level(const plot_wants *w, double *at, double *lanes);
/* The most it was there, and in `last` the last that is known; -1 for none. */
double plot_budget(const plot_wants *w, double *last);
/* `about 4 min`, `about now`, `overdue` when a unit has run far past its longest run, or `?`. */
void job_ends(char *to, size_t room, const json *state, const json *job, double now);
/* `desk, held by toy:build`; empty when it waits for nothing. */
void job_waits(char *to, size_t room, const json *job);
int plot_least(int a, int b);
int plot_most(int a, int b);

#endif
