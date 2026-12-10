# What Warden says to a monitor

**Built: step 1, the work that waits (section 6e), in release 0.11.8; step 2, the lanes by
number (section 5), in release 0.11.9; step 3, the open watch (section 3), in release
0.12.0; and step 4, the past from memory (section 4a) in release 0.13.0 and the expected
times (section 9) in release 0.14.0.** The past from a store on disk is
built in release 0.15.0 (`history-store.md` section 8). The
contract for a monitor is `spec/monitor.md`; where it and this file differ, it is right.
This file has the design as the owner decided it on 2026-12-09, by answers to single
questions and, for the rest, by letting the session's proposals stand ("They stand"), and
what was built of it. What is open is in section 8. The window is in `lookout.md`; what
Warden keeps is in `history-store.md`.

## 1. What there is

- A connection that sends `{"t":"watch","once":true}` is answered by one `state` message and
  nothing more. `drover status` and `status --json` ask so.
- A connection that sends `{"t":"watch","v":"0.12","every":0.25}` is answered by the state
  and then by batches of events. `drover status --watch` asks so, and is the first monitor.
- The state has the budget, the lanes in use, each job with its lanes, its grants with
  their lane numbers, its units by name, what it holds and waits for, and each service.
- Each of Warden's connections has a queue and a thread that writes it; a client that does
  not read for 60 s is shown, and closed after 60 s more.

## 2. The owner's requirements

- The monitor obtains data from Warden when it needs it.
- Ongoing changes are pushed, in batches.
- The monitor tracks nothing itself.

## 3. A watch that stays open

**Built; specified in `spec/monitor.md`,** which has the request, the state member by
member, each event and what a monitor does with it. What follows is what the design asked
for, how it was built, and where the two differ.

### 3a. What the design asked for

- Warden answers `watch` with the state, numbered, and then sends batches of what changed.
- **Batching:** at most one batch in `every` seconds (a quarter of a second, longer if the
  monitor asks, no shorter than a tenth), and nothing while nothing changed. A batch may
  squeeze what cancels out.
- **Each event has its own time,** so a batch that comes late draws right.
- **`seq`** counts for one connection. A monitor that sees a gap asks for the state again.
- **A monitor that falls behind** gets one fresh state in place of its unwritten batches.
- **A monitor is no job.** It holds nothing, does not keep an older Warden from being
  replaced, and does not keep a draining Warden alive.
- **Cost to dispatch:** a monitor adds no wait to a `go`.

### 3b. As built

The code is `python/warden/watch.py` (the difference of two states, the squeeze, no
decisions) and, in `server.py`, `_watch`, `_fresh`, `_emit`, `_levels`, `_batches`,
`_patience` and `_farewell`. The monitor is `python/drover/monitor.py` (`apply`, `Monitor`),
and `watch` in `drover/__main__.py` prints it. The tests are `Differences` and `Watching`
in `test_warden.py`.

- **Warden keeps the state as it last said it** (`said`), while anyone watches. A batch is
  the difference between that and the state now, worked out when a monitor is due and not
  more often than every tenth of a second (`_levels`; `watch.diff`). So an event cannot be
  forgotten at one of the many places where the state changes: whatever the state has, the
  difference finds.
- **Only what a difference would lose is said as it happens** (`_emit`): a job's arrival,
  since a job may come and go between two looks; and each grant's beginning and end (`go`,
  `token`, `done`, `void`), since a unit may begin and end inside one batch. A `go` is said
  at the end of the pass that granted it, when `_number` has given it its lanes.
- **The test of it:** a monitor that applies every event has, after each batch, exactly the
  state Warden holds as said, clocks apart
  (`test_a_monitor_that_applies_the_batches_has_warden_s_state`).
- **The names of a job's units are sent once.** A `queue` event says the names that leave
  the held-back list and the runs of names that come into it, each with the name it stands
  before (`watch.moves`). The names on offer are said whole when they change; they are few.
- **Clocks** (`for`, `ends_in`, `silent`, `not_reading`) are said when they appear or go,
  and the monitor counts in between.
- **One list of events serves every monitor;** each has its place in it, its own `every`
  and its own `seq`. With no monitor nothing is kept and nothing is worked out.
- **The loop wakes for a batch:** with events waiting for a monitor, the loop's wait for a
  message is no longer than the time until that monitor is due (`_patience`).
- **A monitor that falls behind:** with more than four messages unwritten for it, they are
  dropped and one state is queued in their place (`Outbox.clear`, `_fresh`).
- **A Warden that stops** sends each monitor what it has not been sent and a `warden` event
  with `exiting`, and stops (`_farewell`). A monitor is in no list that a stop waits for.
- **`status --watch`:** the text is printed again at each batch, and each second for its
  clocks. `--watch SECONDS` is the `every` it asks for. Under a Warden that answers once it
  asks again every second (or every `SECONDS`) and says so in a line.

### 3c. Where what was built differs from the design

The session's choices, which the owner let stand ("They stand", 2026-12-09).

- **There are no `units` and `drop` events.** The `queue` event says what they would: the
  counts, and the names that come and go. What a process listed of a unit (`w`, `expect`,
  `needs`, `after`) is not said to a monitor, as it is not in the state.
- **`wait` carries `stuck` as a member,** not `stuck` and `unstuck` as events.
- **The `lanes` event** has the state's own members (`used`, `budget`, `peak`, `load`).
- **A `job` event for a job that has gone** says how (`over`, `exited`, `refused`), the
  grants that ended as done, and how long it was there.
- **The state gained `at`,** and its grants are listed in the order of their `go`; before,
  they were in the order of their offers.
- **Times are the machine's clock** (seconds since 1970), not Warden's own count from its
  start: a monitor and the history need a time that outlives a Warden.
- **Not promised by the spec:** `v`, `temp`, `leaving`, `left` and a job's `temp`
  (`spec/monitor.md` section 4c). Everything else in the state is.

## 4. Asking for the past

```json
{"t":"history","key":"h1","from":1765302600,"to":1765303200,"what":"units"}
{"t":"history","key":"h2","from":1765299600,"to":1765303200,"what":"lanes","step":10}
```

- `units`: every unit, token and service lane that ran in the stretch, each with its job,
  name, rows, start, end and result. For the lane strips.
- `lanes`: the lanes in use by job, in steps of `step` seconds. For the stacked view and the
  compact strip, which do not need each unit.
- The answer carries the `key`, and comes in parts when it is long, so that it does not
  hold up the events behind it.
- Warden answers from memory for the recent past and from the store for the rest
  (`history-store.md` section 3). A stretch older than the store keeps is answered empty,
  with the time from which there is something.
- A monitor that opens sends `watch`, then `history` for the time on screen, and has the
  whole picture; a view that is scrolled back asks for the stretch it now shows.

### 4a. As built: the record in memory

**Built, release 0.13.0; specified in `spec/monitor.md` section 8,** version 0.13 of
the text. This is the first half of step 4 (the owner, 2026-12-09: "Yes, two releases", the
timeline first). The code is `python/warden/past.py` (the record, the steps; no decisions)
and, in `server.py`, `_history`, `_parts`, `_lanes` and `_record`. The tests are `Records`
and `Past` in `test_warden.py`, and the end of `BlockRows`.

- **The record begins and ends where the lanes are numbered** (`_number`): what has numbers
  and no record gets one, and what has a record and no numbers has ended. So a grant, a
  block and a service's lanes are recorded at one place. A grant's `done` or `void` ends
  its record first, with what it said (`_end_grant`), and a job's going ends what it had
  (`_end`).
- **It is kept always,** with a monitor or without. A `go` event and the record have one
  time (`_emit` takes `at`).
- **`units` goes in parts of 500 records** (200 until the history on disk made long answers
  usual), the next when its connection has nothing
  unwritten (`_parts`; the loop looks every 20 ms while an answer is unfinished). A
  connection may have 16 answers unfinished.
- **`lanes` is worked out on a thread of its own** (`_lanes`), from the records as they
  were at the request. Measured on 50,000 records over two hours: 35 to 350 ms for the
  steps, which is why; the dispatcher's own part, picking the records, was 5 to 11 ms, and
  about a millisecond for ten minutes.
- **An answer is not dropped with a monitor's batches** (`Kept`, `Outbox.clear`).
- **The budget's changes are on record** (`Past.levels`), for the line a chart draws.
- **`drover status --past [MINUTES]`** prints the records of the last ten minutes, or so
  many; with `--json`, Warden's answer in one object (`monitor.py`, `history`, `past_text`).

The session's choices, which the owner let stand ("They stand", 2026-12-09):

1. `--past [MINUTES]` as the way `drover status` asks, and what it prints.
2. The two hours are a constant (`past.KEEP`) and an argument of `Server`, not a member of
   the settings file.
3. A test's and a trial's Warden keep the record as the machine's does.
4. **A cap of 50,000 ended records,** which the design does not have: a job of very short
   units (70 a second were seen) would otherwise keep half a million. Above it the oldest
   go early, and `since` says so.
5. **A step's figure is the mean of the lanes over the step,** not the most: means of
   several jobs add up to the lanes in use, and a stacked chart needs that.
6. A job's steps are said from its first to its last (`first`), not for the whole stretch:
   forty jobs over 2000 steps were 470 kB otherwise.
7. A block has a record of its own, and a grant within it says `inside`. The design named
   units, tokens and service lanes only.
8. The records of an answer are in the order of their ends, not of their beginnings.
9. No job has a record of its own (arrival, end, what it waited for): the request has
   what held lanes, as the design says. The job table over time would need it.
10. `watch` takes `"0.13"` as well as `"0.12"`. **`status --watch` asks for 0.13,** and
    under a Warden that refuses it and speaks 0.12 it asks for that (`monitor.py`, `KNOWS`;
    release 0.13.1, at the owner's word).

## 5. Rows

Warden counts lanes; it does not number them. The lane strips need a row for each block,
and the same row in every monitor and after a restart of the monitor.

- **Decided: Warden numbers the lanes.** Its rule: each grant gets the lowest
  free numbers at its `go`, and they are kept in the history. A unit of width 3 has three
  rows; a token has one; a service's lanes have theirs while they count.
- A row is for drawing only. It binds no process to a processor and takes no part in
  dispatch.
- Rows above the budget exist while lanes are in use above it.
- **As built (step 2, release 0.11.9;** `server.py`, `_number`; the tests are `Rows`
  and `BlockRows` in `test_warden.py`, and one each in `Following` and `ServiceLanes`):
  - the numbers are given after each pass of the dispatcher, and looked over again when
    the state is asked for: what has ended gives its numbers back, and each new grant
    gets the lowest that are free, the oldest grant first;
  - **a job of fixed width has its block's numbers** while it has the block, and its
    units are numbered within them. A lane of the block that no unit uses is the block's
    and nobody else's;
  - in the state, a job has `grants`, one entry for each thing of it that runs (`k`,
    `unit` or `token`, `rows`, and `for`, the seconds since its `go`), and `block_rows`;
    a service has `rows`, empty while its lanes do not count;
  - `drover status` says the lanes of each running unit, of a build's tokens, of a block
    and of a service;
  - `dispatch.py` and the simulator know nothing of it.

## 6. The work that waits

**Before step 1, Warden did not know a job's whole queue,** and under a Drover from before
it still does not:

- Drover offers only the units that could start now, and of those without a named resource
  no more than twice the job's width (`run.py`, where offers are made). The `offered` count
  in the state is that, not the work left.
- Units behind an `after`, and units of a process that has not yet started and listed, are
  known to Drover alone, or to nobody yet.
- A job's `total` is always `null`.

**Decided:** picturing the queue is simple in Drover, and the working out is Warden's, "to
the extent it makes sense".

### 6a. How Drover and Warden converse today

Read from `python/drover/run.py`:

- Drover's main loop takes one event at a time from one queue: a line of a process, a
  message of Warden's, a token back from ninja, the clock. A thread reads Warden's pipe and
  puts each message there.
- So Drover is not the master of the conversation. Warden speaks when it has cause, and
  Drover acts on it in `_on_warden`: `go` and `no` for an offer; `level`, a build's tokens
  raised or cut; `block`; `waiting`; `budget`, the lanes changed; `service`, a service died.
- Drover sends when something happens on its side: `offer`, `withdraw`, `done`, `void`,
  `stuck`, `unstuck`, `ping`, `bye`. After `hello` it waits for `welcome`; from then on only
  `ping` has an answer it waits for, and any message counts as that answer.
- So a new notice from Warden is one more case in `_on_warden`. What it must not do is make
  Drover wait: every wait of Drover's has a clock.

### 6b. Decided: Drover says what it was told, once

Drover does no reckoning for the picture. It passes on what its processes list, as they
list it, and says the one thing Warden cannot see.

```json
{"t":"hello", "...":"...", "processes":[{"name":"build","plain":true},{"name":"petest","after":["build"]}]}
{"t":"units","process":"petest","units":[
  {"unit":"petest/ca-afd-gcc","w":1,"expect":40,"needs":[["afd","x"]],"after":["ca-base"]}]}
{"t":"drop","units":["petest/ca-old"],"why":"its process failed"}
```

- **`processes` in `hello`:** the processes the run selected, in the job file's words. A
  plain process is one unit, known at once.
- **`units`,** once for a process, when it has listed: the units the run selected, with the
  attributes as listed. Drover has them in hand at that moment and sends them on.
- **`drop`:** units that will never be offered: skipped, or behind something that failed.
  Without it Warden would show them waiting until the job ends.
- **Nothing else is new.** `offer`, `go`, `done` and `void` are sent already, and carry the
  unit's name or the grant's number.

### 6c. What Warden works out

- A unit **waits** when it is listed and neither done nor dropped. A unit offered again
  after its `done` (a retry) waits again.
- Of those, a unit **on offer** is ready, and Warden knows what it waits for: a lane, or a
  resource and its holder. The dispatcher's own order says which is likely next.
- The rest are **held back**: by a unit or a process named in `after` that is not done, or
  by a copy of their process that is busy. Warden shows the first and need not know the
  second.
- A process in `hello` with no `units` yet is **not listed**: its work is unknown, and the
  job's total and expected end say so.
- A job's **total** is the units listed, and is final when every process has listed.
- None of it enters dispatch.

### 6d. What this leaves

- A Drover that does not send these (an older pin) leaves its job with a count of offers
  and no names, as today, and a monitor shows such a job so.
- Size: wsl-project's batch has dozens of units, and vitest-project lists thousands of cases as few
  units. A list of some thousands of names would be some hundreds of kilobytes, once. To be
  measured before it is believed.
- **Decided: Drover always sends them,** whether or not a monitor watches, so the history
  has every job's units.
- The order in which held-back units will start is Drover's choice among those ready, and
  Warden would be guessing it. **Decided:** they are shown in listed order and not ranked.

### 6e. As built (step 1, release 0.11.8)

Built as 6b and 6c say, with these particulars (`run.py`, `_say_units`; `server.py`,
`_units`, `_dropped`, `Job.picture`; the tests are `Units` in `test_warden.py`):

- **An older Warden ignores a message it does not know;** it does not fault (read in
  `server.py`, `_on`). Drover still sends `units` and `drop` only after a `welcome` that
  says `"units": true`.
- **`units` names the units still to run.** One that is over when its process lists (not
  selected, or skipped by its list) is not named and not dropped.
- **A long list comes in parts** of at most 500 units, all but the last with `more`.
- **`drop` also names processes** that will never list, so that the job's total can close.
- **In the state,** each job has `units` (`listed`, `final`, `done`, `dropped`, `offered`,
  `held`, `unlisted`) and `cpu`. For a job that names its units, `done` counts units and
  not tries, and `total` is the count listed once every process has listed. A unit offered
  again after its `done` (a retry) is not over.
- **`drover status`** prints a line of the counts, the processes not listed, and the first
  four names that wait.
- **Size, worked out and not measured on a real job:** with names of some forty
  characters, 50 units are 5 kB, 1000 are 100 kB in two messages, 5000 are 510 kB in ten.
- **Not done:** Warden does not say what holds a held-back unit (its `after` is kept and
  not shown). The names in the state are all sent on every `watch` that asks once; an
  open watch has them once.

## 7. Where this is specified

- The messages between Drover and Warden are not part of `spec/`: both come from one
  checkout. `units` and `drop` are the same.
- **Decided: the monitor's messages are specified in `spec/`,** "so that another monitor
  can be written against them." **Written: `spec/monitor.md`,** version 0.12 of the text.
  From its first release every change to it is under the versioning rules.
- A monitor of an older build can meet a newer Warden. So `watch` carries the version of
  the text, and Warden answers one it does not speak with a refusal that says what it does
  speak.
- The state's members are part of the contract with it, but for those the file names as
  not promised.
- `drover status --json` is specified (`spec/README.md`); the state in it is the same
  state.

## 7a. The terminal as a second monitor

- **Decided, and built: `drover status --watch` is on the open watch.** It is a monitor in
  Python on the same messages as Lookout, so the interface has two clients from the start,
  and Warden's pushes are tested in `python/tests` with no window.
- Under a Warden that has no open watch it asks for the state each second.
- `drover status` and `status --json`, the single answers, did not change.

## 7b. Where a monitor runs

- **Decided: local only.** A monitor is a process of the same user on the same Windows
  machine, on Warden's named pipe. The pipe's access rights say who may look; there is no
  login, no network listener, and no monitor inside WSL.
- The history, with its project paths and unit names, stays on the machine.

## 8. Open

1. The size of a big job's list on a real job: 1611 units were seen in `wsl-project:all`
   (2026-12-09); by the measurement below that is a first state of some 70 kB. Not measured
   on that job.
2. **Measured, the cost of a monitor to dispatch** (2026-12-09, a Warden of the trial's own
   with a budget of 8; one process of 1000 units of 10 ms, eight at once; monitors at a
   tenth of a second, in the trial's own process, which makes them dearer than real ones):

   | Monitors | The job took | Warden's longest pass |
   |---|---|---|
   | 0 | 14.4 s, 15.4 s | 2.6 ms, 0.8 ms |
   | 1 | 15.4 s, 15.6 s | 1.4 ms, 3.6 ms |
   | 10 | 16.7 s, 16.1 s | 3.2 ms, 3.6 ms |

   Ten monitors cost a tenth at most, inside what two runs differ by. Each monitor was sent
   about 135 batches, 2130 events and 405 kB over the job; the largest batch, which had
   half of the names, was 24 kB; a state in mid-job was 44 kB.
3. **Seen in that trial, and not the monitor's doing:** 1000 units of 10 ms took 14 s, which
   is 70 units a second. A unit's end, the next offer and its `go` are three messages and a
   pass. Whether that weighs on a real job is not known.
4. Not tried: a real ninja build's tokens in the events (a process that follows is, in the
   state); a monitor written in C on the pipe; several monitors of different `every` in one
   test.

## 9. As built: the expected times

**Built at the owner's word of 2026-12-10, release 0.14.0; specified in
`spec/monitor.md` section 4d,** version 0.14 of the text. This is the second half of step 4:
a unit's expected time and a job's expected end (`history-store.md` sections 4 and 5), from
what ran since Warden started. The code is `python/warden/times.py` (the times by name, the
figures; no decisions) and, in `server.py`, `_expected`, with one line in `_end_grant`. The
tests are `Times` and `Expected` in `test_warden.py`. `dispatch.py` is not touched.

- **Drover says the run's parameters and selection** in the `job` of its `hello` (`params`,
  `only`, `exclude`; `run.py`, where `hello` is made). An older Warden passes them over, and
  under an older Drover every run of a job has one key.
- **A passing unit's wall time is kept at its `done`,** as Drover said it, under project,
  job, parameters and the unit's name: the last ten, for 50,000 names at most.
- **In the state,** a job's `units` has `times`, for each unit that waits or runs the
  expected seconds and the longest of the runs they are from; and the job has `expected`:
  `at`, `left` and `unknown`.
- **In the events,** `times` goes in the `queue` event, the names that changed and `null`
  for those that went (`watch.py`, `_queue`); `expected` goes in the `job` event, whole.
- **`drover status`** prints the expected time beside the first names that wait, and a line
  for the job's end (`link.py`, `status_text`, `_about`).

The session's choices. **Choices 1 to 7, 10 and 12 are approved by the owner** (2026-12-10);
**8, 9, 11 and 13 are changed at the owner's word** (the same day), in release 0.14.1:

1. **The names of the new members:** `times` (a list of two for each name) and `expected`
   (`at`, `left`, `unknown`). `ends_in` was taken: it is the time until Warden ends a job's
   process.
2. **A unit's key has the parameters and not the selection.** `history-store.md` section 3
   says both are "part of the key"; the design (`design-server.md` section 7) has the
   selection in a job's key only, and no job's own time is kept here. Drover sends the
   selection all the same, for the store's sake.
3. **Of an even count, the middle is the mean of the two middle ones.**
4. **The times are kept since Warden's start,** not for the record's two hours
   (`lookout.md` section 7: "from what ran since Warden started"), and for 50,000 names at
   most; above them the name that ran longest ago goes. Both figures are constants.
5. **`times` has the units that wait or run,** not every listed unit: a unit's own figure
   changes at its end, so saying that would cost what taking it away does.
6. **The end is said as a moment** (`at`), to a whole second, and anew only when it has
   moved by a second. A count of seconds would have changed in every batch.
7. **`at` is `null`** while a process has not listed, while the job has no lane, and when
   no unit's time is known. `left` counts the units that wait and not what runs, so that it
   changes only when something happens.
8. **A unit that runs longer than expected is reckoned by the longest of its runs**
   (`times.py`, `end`). Past that too, or with no run on record, it has nothing left, and
   the job's end then moves on with the clock, an event a second. In release 0.14.0 it has
   nothing left as soon as it is past its expected time.
9. **A running build's time left counts on every lane it holds** (`server.py`,
   `_expected`), its tokens among them. In release 0.14.0 it counts on its unit's lanes
   alone, and an end with work behind a build is said too early. A build that waits still
   counts with its unit's lanes alone.
10. The wall time is Drover's own (`wall` in `done`), not the time the grant was held.
11. `status` says "expected to end in about ...", in whole seconds, "expected to end about
    now" below one second, and "about ... of work waits, on one lane" for a job with no
    lane. In release 0.14.0 the end has tenths, and one that is past is "0.0 s".
12. **The version of the text is 0.14,** by the rule (two new members). `watch` takes
    `"0.14"` and `status --watch` asks for it, since the release. A monitor that asks for
    0.12 or 0.13 gets the new members too, and ignores what it does not know.
13. `monitor.apply` works on a copy, so an event stays as it was sent. In release 0.14.0
    that held for a `queue` event and not for a new job's.

Two faults mended with it, at the owner's word ("Yes, both", 2026-12-10):

- **Warden's times are cut down to the millisecond, not rounded** (`server.py`, `clock`).
  Rounded, a time was ahead of the clock for half of the grants, by up to 0.49 ms, and the
  quickest look of a monitor in Warden's own process came 0.46 ms after a grant (a trial
  of 720 grants). A look inside that gap finds a grant of an age below zero, which
  `Watching.test_the_monitor_keeps_the_state_by_the_batches` met once. The trial did not
  reproduce it, so that this was the cause is likely and not shown.
- **The Python monitor sets back the grants of a whole new job entry** as it does the
  job's own clocks (`monitor.py`, `apply`). Before, a grant that came with its job's
  arrival showed older by the age of the monitor's state.

Not built, and not asked for:

- **The expected end in Drover's first line** (`history-store.md` section 6): Warden says
  nothing of it to a Drover.
- **A request for the times by name.**
- **A unit's lane-seconds beside its wall time** (decided for the store's row): a
  monitor can add up a build's token records; the record has no member for it.
- **What a held-back unit waits behind:** Warden keeps its `after` and does not show it.

For whoever goes on: events carry the machine's time, and Warden's own decisions go by its
count from its start (`now`). The test helpers are `Watching.open` and `read`, `plain`,
`watched` and `lanes_of` at module level, and `Units.watch` and `Expected.seen`.
