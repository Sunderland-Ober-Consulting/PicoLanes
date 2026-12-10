/* The lanes in use over the last ten minutes, in steps of five seconds. What was before the
   watch began is Warden's `history` answer (spec/monitor.md section 8b); what came after is
   from the `lanes` events. Nothing here is measured by the monitor. No window. */

#ifndef LOOKOUT_TRACE_H
#define LOOKOUT_TRACE_H

#include "json.h"

#define TRACE_STEPS 120
#define TRACE_STEP 5.0          /* seconds */

typedef struct {
    bool on;                    /* something was said since `trace_clear` */
    double last, used;          /* the count as last said, and since when it is reckoned */
    double split;               /* when the state came that the past was asked for with */
    double after;               /* lane-seconds of the split's own step, from the split on */
    long long step[TRACE_STEPS];        /* which step each place has, counted from 1970 */
    double sum[TRACE_STEPS];            /* and its lane-seconds */
} trace;

void trace_clear(trace *t);
/* The lanes in use are `used` from the moment `at` on. */
void trace_say(trace *t, double at, double used);
/* The same, from a whole state, with which the past is asked for. */
void trace_begin(trace *t, double at, double used);
/* From when the past is to be asked for, when it is asked for at `at`. */
double trace_from(double at);
/* Warden's answer: it has every step before the split, and the split's own up to the split. */
void trace_past(trace *t, const json *history);
/* The mean of the lanes in use in step `i`, 0 the oldest and TRACE_STEPS - 1 the one `now` is in. */
double trace_mean(const trace *t, int i, double now);

#endif
