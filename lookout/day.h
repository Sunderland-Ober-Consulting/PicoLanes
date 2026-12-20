/* The lanes in use over a longer time than the views of single units show: up to a whole day, as
   Warden adds them up in steps (spec/monitor.md section 8b, `lanes`). The stacked chart draws it
   by project. Nothing here is measured by the monitor. No window. */

#ifndef LOOKOUT_DAY_H
#define LOOKOUT_DAY_H

#include "json.h"

#define DAY_MOST 86400.0        /* the longest time on screen */

typedef struct {
    int project;                /* its place in `project`, or -1 for a service */
    char *name;                 /* the job's name without its project's, or the service's */
    int first, count;           /* the steps it has lanes in, from 0 */
    double *lanes;              /* the mean in each */
} day_series;

typedef struct {
    char **project;             /* every project that was ever in an answer, the first come first: */
    int projects, project_room; /* its place is its colour, and stays */
    /* the answer that is here */
    double from, to, step;      /* `to` is 0 while there is none */
    double since;               /* from when on Warden has any */
    int steps;
    double *budget;             /* the lanes to share at each step's beginning, or -1: no Warden */
    double *held;               /* the mean of the lanes the brake held back in each step, or -1 */
    double *busy;               /* the mean of the machine's busy processors in each step, or -1 */
    day_series *series;
    int count;
    char why[128];              /* why Warden did not answer the last question, if it did not */
    /* the question that was asked last */
    int asked;                  /* its number, which its answer carries */
    bool waiting;
    double asked_from, asked_to, asked_step;
    double asked_at;            /* when */
    double refused;             /* when Warden last refused one; or 0 */
} day;

/* The length of a step for a time on screen: about a thousand of them. */
double day_step(double span);
/* An answer, whole. */
void day_answer(day *d, const json *history);
/* The answer goes; the projects stay, and so does the count of questions. */
void day_clear(day *d);
void day_free(day *d);

#endif
