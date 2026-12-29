/* What kept the machine busy at a moment when the brake held lanes back: Warden's snapshots
   (spec/monitor.md section 8e), asked for when the owner points at such a lane, and put into
   words. No window. */

#ifndef LOOKOUT_CAUSES_H
#define LOOKOUT_CAUSES_H

#include "json.h"

#define CAUSES_ABOUT 15.0       /* seconds from the moment asked about to a snapshot, at most */
#define CAUSES_LEAST 0.5        /* processors: what used less is among the others, unless it is a Claude
                                   session's (the owner, 2026-12-29) */
#define CAUSES_LINES 28

typedef struct {
    int asked;                  /* the number of the last question, which its answer carries */
    bool waiting;               /* and it has not come */
    double at, about;           /* the moment it was about, and how far from it a snapshot may be */
    json *answer;               /* or NULL: none came, or Warden refused */
} causes;

/* A line: what, and how many processors, which is empty for a line of words. */
typedef struct {
    char what[200], much[16];
} causes_line;

void causes_clear(causes *c);   /* the count of questions stays */
/* The answer in lines, the most first, below a line that says when. Gives how many. */
int causes_say(const causes *c, double now, causes_line line[CAUSES_LINES]);

#endif
