/* What kept the machine busy while the brake was on (causes.h). */

#include "causes.h"

#include "plot.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

void causes_clear(causes *c)
{
    json_free(c->answer);
    c->answer = NULL;
    c->waiting = false;
}

/* The snapshot nearest to the moment, or NULL. */
static const json *nearest(const causes *c)
{
    const json *all = json_get(c->answer, "causes"), *best = NULL;
    double off = c->about;
    for (size_t i = 0; i < json_count(all); i++) {
        double d = fabs(json_get_number(all->item[i], "at", 0) - c->at);
        if (d <= off) {
            off = d;
            best = all->item[i];
        }
    }
    return best;
}

static void much(causes_line *l, double busy)
{
    snprintf(l->much, sizeof l->much, "%.1f", busy);
}

int causes_say(const causes *c, double now, causes_line line[CAUSES_LINES])
{
    const json *one = nearest(c), *all = json_get(one, "processes");
    char when[48];
    int n = 0;
    memset(line, 0, CAUSES_LINES * sizeof *line);
    if (!one) {
        when_text(when, sizeof when, c->at, now, true);
        snprintf(line[n++].what, sizeof line->what, "%s %s",
                 c->answer ? "Warden has no snapshot of what kept the machine busy about"
                           : "Warden did not say what kept the machine busy at", when);
        return n;
    }
    double others = json_get_number(one, "others", 0), unseen = json_get_number(one, "unseen", 0);
    double interrupts = json_get_number(one, "interrupts", -1); /* -1 from an older Warden, whose `unseen` has them */
    when_text(when, sizeof when, json_get_number(one, "at", 0), now, true);
    snprintf(line[n++].what, sizeof line->what, "%.1f of %.0f processors busy at %s", json_get_number(one, "busy", 0),
             json_get_number(one, "processors", 0), when);
    for (size_t i = 0; i < json_count(all); i++) {
        const json *p = all->item[i];
        const char *name = json_get_string(p, "name"), *job = json_get_string(p, "job"), *job_name = json_get_string(p, "job_name");
        const char *service = json_get_string(p, "service"), *session = json_get_string(p, "session");
        double count = json_get_number(p, "n", 1), busy = json_get_number(p, "busy", 0);
        char times[24] = "";
        if ((busy < CAUSES_LEAST && !session) || n >= CAUSES_LINES - 3) {
            others += busy;
            continue;
        }
        if (count > 1)
            snprintf(times, sizeof times, " x%.0f", count);
        snprintf(line[n].what, sizeof line->what, "%s%s%s%s%s%s%s%s%s%s", name ? name : "?", times, job ? "  " : "",
                 job ? job : "", job && job_name ? " " : "", job && job_name ? job_name : "",
                 service ? "  service " : "", service ? service : "", session ? "  Claude session " : "", session ? session : "");
        much(&line[n++], busy);
    }
    if (others >= 0.05) {
        snprintf(line[n].what, sizeof line->what, "other processes");
        much(&line[n++], others);
    }
    if (interrupts >= 0.05) {
        snprintf(line[n].what, sizeof line->what, "interrupts");
        much(&line[n++], interrupts);
    }
    if (unseen >= 0.05) {
        snprintf(line[n].what, sizeof line->what, interrupts < 0 ? "processes that had ended, and interrupts" : "processes too short to be seen");
        much(&line[n++], unseen);
    }
    return n;
}
