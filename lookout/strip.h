/* The compact strip (topics/lookout.md section 3c): the lanes now, a cell each; a short history
   of the count; a line of counts by job. No window. */

#ifndef LOOKOUT_STRIP_H
#define LOOKOUT_STRIP_H

#include "json.h"
#include "picture.h"
#include "trace.h"

/* The strip's size at 96 dots an inch, and the least it is drawn at. */
#define STRIP_WIDTH 360
#define STRIP_HEIGHT 112

typedef struct {
    const json *state;          /* or NULL: no Warden is listening */
    const trace *used;
    double now;                 /* seconds since 1970 */
    int width, height, dpi;
    const theme *theme;
    measure_text measure;
    void *with;
    const colours *colours;     /* the jobs' */
    const char *absent;         /* what is said with no state; NULL: no Warden is listening */
    double unheard;             /* seconds Warden has said nothing, when that is long; else 0 */
    box head;                   /* where the top line goes, the rest below it: in the window, its
                                   titlebar; with no height, a line at the top of the strip */
    const theme *caption;       /* or NULL: the titlebar's colours, its ground across the whole
                                   width and the head's height, the head's texts in its inks */
} strip_wants;

void strip_layout(picture *p, const strip_wants *w);

#endif
