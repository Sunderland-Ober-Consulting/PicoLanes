/* Warden's state, as a monitor holds it, and what each event changes in it (spec/monitor.md
   sections 4 to 6). `python/drover/monitor.py`, `apply`, is the same in Python, and the tests
   hold the two to one result. No window. */

#ifndef LOOKOUT_STATE_H
#define LOOKOUT_STATE_H

#include "json.h"

/* Change the state by one event of a batch. An event of an unknown kind, or about a job the
   state does not have, changes nothing. Values move from the event into the state, so the
   event is good for nothing afterwards but `json_free`. */
void state_apply(json *state, json *event);

/* A clock of an entry (`for`, `silent`, `not_reading` run up, `ends_in` runs down) as it is
   at `now`, seconds since 1970; or `otherwise` if the entry has none. */
double state_clock(const json *state, const json *entry, const char *name, double now, double otherwise);

/* What is wrong with a job, as Warden says it (spec/monitor.md section 4a): its connection
   gone, not reading, silent, stuck, or to be ended. In words, one a line, into `to`; false, and
   `to` empty, if nothing is (the review of 0.17.2, LO-4). */
bool state_trouble(const json *state, const json *job, double now, char *to, size_t room);
/* What keeps Warden from writing its history, or NULL. */
const char *state_store_trouble(const json *state);

/* How many units of a job wait, on offer or held back. For a job that names none, those on
   offer, which is all that is known of it. */
int state_waiting(const json *job);
/* Of the lanes a job holds, those that its units claim and leave idle: their backstops. */
int state_idle(const json *job);
/* Which lanes of a grant or a record are its backstop: the last `backstop` of its `rows`
   (spec/monitor.md sections 4a and 8), lane n as the bit n - 1; a lane above 64 is left out.
   The one place that knows it (the review of 0.17.2, LO-6). */
unsigned long long state_backstop(const json *entry);
/* Whether a grant of a job is a unit that has run far past its longest run on record, and so may
   hang (the owner, 2026-12-29): three times that, and a minute past it at least. `drover status` goes
   by the same rule (`overdue` in python/drover/link.py). `ran` and `longest`, in seconds, may be NULL. */
bool state_overdue(const json *state, const json *job, const json *grant, double now, double *ran, double *longest);
/* Whether any unit of the job is. */
bool state_any_overdue(const json *state, const json *job, double now);
/* What a job's list expects a unit to take, in seconds (spec/monitor.md section 4d), from the
   job's `units`; -1 if that is not known. */
double state_expected(const json *units, const char *unit);

#endif
