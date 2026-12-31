# The history store, and expected times

The store (section 8) and the expected times (sections 4 and 5) are built, and so is Lookout's
scrolling back into the store (`lookout.md` section 10). The messages are in
`monitor-api.md` section 9 and `spec/monitor.md` sections 4d and 8d. This file is the design as
the owner decided it on 2026-12-09, by answers to single questions and, for the rest, by
letting the session's proposals stand ("They stand"). What is open is in section 7. The window
is in `lookout.md`; the messages are in `monitor-api.md`.

## 1. What is decided, and what there is

- **Decided:** Warden keeps a history of jobs (2026-11-28). It lives in
  `%LOCALAPPDATA%\Lanes` (2026-12-02).
- **Decided:** the lanes are shared as fair share, small jobs first, and not by predicting
  a job's length from history (2026-11-28).
- **Decided:** a `go` charges the allowance by the unit's expected time, when known
  (2026-11-29).
- **In the design** (`design-server.md` section 7): what is kept for a job, a unit and a
  case; the keys; and the uses, which are the expected end, weights, the order of offers,
  grouping, and a limit from history.
- **Built:** a unit may say `expect` in its list (`spec/droverish.md`: "Expected seconds,
  used until history exists"). Drover passes it in the offer, and Warden charges the
  allowance by it and lets only a unit expected to be short onto a kept lane. Alone it is
  ignored.
- **Built:** each run leaves `result.json`, `lanes.log` and a log for each process in its
  own folder. Nothing gathers them.
- **What Warden is told of a unit:** its name and width in the offer, and in `done` its
  result, its wall time and the CPU time of that try where Drover measured it. Warden sums the
  CPU time for the job, keeps each grant on record for two hours, and keeps a passing unit's
  wall time by its name (`python/warden/times.py`).

## 2. Two things are called history

| | The timeline | The record |
|---|---|---|
| Question | what did the lanes do at 14:02? | how long does this unit take? |
| Asked by | the monitor's views | expected times, and later whatever else uses them |
| Read by | a stretch of time | project, job and unit name |
| Kept for | days | as long as the name is in use |

One store holds both. A row for each grant (a unit, a token, a service's lanes)
with its job, name, rows, start, end, result, wall time, CPU time and the lanes in use on
the machine at its start. The timeline is those rows by time; the record is those rows by
name.

## 3. The store

- **Decided: SQLite** ("We can change it later if we'd want to"), one file, `%LOCALAPPDATA%\Lanes\history.db`. Python has it in its
  standard library; C has it as one source file; so it does not bind Warden's final
  language, which is not chosen. It answers both a stretch of time and a name by an index.
- **Writing never delays a `go`:** the dispatcher puts rows on a queue, and a thread of its
  own writes them, a batch each second or so. A store that cannot be written is said in the
  log and in the state, and Warden goes on without it.
- **Warden keeps the recent past in memory** (two hours), so that a monitor that
  opens is answered without the disk.
- **The figures in this file are decided as starting settings** (the owner, 2026-12-09:
  "They stand"), to be changed once there is real use.
- **How long:** every grant for 30 days, and for each name a summary (count, the last twenty times,
  the last result), which goes a year after the name's last run (the owner, 2026-12-11: "One
  year"; it stayed for good before). The days are a setting, the year a constant.
- **How much: far more than was thought.** The design said some thousands of grants on a busy
  day and a few megabytes a month. Measured on 2026-12-10, in an evening with three projects
  at work: 4,253 records in two hours, and 8,722 in the two that ended near midnight. At 115
  bytes a row and 25,000 to 50,000 records a day, 30 days are **100 to 170 MB;** at the
  second rate around the clock they would be 360 MB. The 30 days stand (the owner, 2026-12-10,
  who was told the first figure). The
  account of test cases (`design-server.md` section 6) is a hundred times that.
- **Decided: the account of test cases is left out of this cut.** The tables are laid out
  so that cases can be added without changing a grant's row.
- **What Drover has to add:** the unit's CPU time in `done` (decided; it measures it on
  Windows already), and the job's parameters and selection in `hello`, which are part of the key.
  Both are built; the parameters are in a unit's key, and the selection is sent and not
  yet used (`monitor-api.md` section 9, choice 2).
- **Tests and trials** run Wardens on pipes of their own, which use no settings file. They
  keep no history unless a test gives its Warden a store's path.
- **A run alone** has no Warden and adds nothing to the history.
- **A store from an older release is begun again,** not carried over, until the first
  release whose history is worth keeping. The store says which release wrote it.

## 4. A unit's expected time

- **The key** is project, job and the unit's full name, as the design has it.
- **The figure:** the middle one of the last ten passing runs' wall times. A run the machine
  slept through is not one of them (the owner, 2026-12-13: "Drop them"; in release 0.18.3). Shown
  beside it where there is room: the longest of those ten.
- **With no record:** the `expect` its list gives; with neither, unknown, and shown so.
- **What spoils it:**
  - wall time grows with the load on the machine. The row has the lanes in use, so a later
    figure could be taken from runs under like load; not proposed now;
  - one name can do very different work: the one unit of a vitest suite of thousands of
    short tests does 8 to 10 times the work under one value of a parameter, and the suite asked
    for history "keyed by what changes a unit's work". The job's parameters are in the key;
    whether that is enough for the suite is its to say;
  - a build is one unit and takes as long as what changed since the last one.
- **Failed runs** are kept and not counted in the figure: a unit that fails at once would
  halve it.

### 4a. The vitest suite's unit

By the suite's account; its job file was checked for the two params and the unit's
`"width": [1, 8]` with `follows`, and the rest is not checked.

- **The parameter that makes 8 to 10 times the work is a job-file param.** The key keeps the
  two apart.
- **The vitest file filter is a param too,** and free text. Each filter is a key of its own, so
  filtered runs seldom reach ten samples. The suite finds that right for monitoring: a filtered
  run is not like a full one. The many keys with one or two samples are harmless in
  size, and go after a year.
- **Not in the key:** the width the unit was granted (it changes the wall time by a large
  factor and the CPU time little); variables of the caller that gate tests inside vitest; the
  tree, whose changes the middle of ten absorbs.
- **Decided:** a build's wall time says little without its width, so the row keeps the
  lane-seconds that a process that follows or a ninja build held (unit and tokens) beside the
  wall time. The expected time shown stays the wall time. A sleep is no part of them (section 9).
## 5. A job's expected end

It needs three things: the units still to run (`monitor-api.md` section 6, the `units`
messages), each one's expected time, and how many lanes the job will have.

- **A simple figure:** the expected lane-seconds left, over the lanes the job has now, not
  less than the longest unit left. **Decided** (2026-12-10): a unit that has run longer
  than its expected time is reckoned by the longest of its ten runs; and a running build's
  time left counts on every lane it holds. A build that waits counts with its unit's lanes
  alone, until the store's row has the lane-seconds its earlier runs held.
- **A better one:** run the dispatcher forward. `sim/` runs `dispatch.py` on a made-up
  machine already; fed the jobs as they stand and the expected times, it says when each job
  ends, with the other jobs counted in. It costs CPU inside Warden, and is to be measured
  before it is believed.
- Either way the figure says what it does not know: "about 4 min; 3 units unknown", or
  nothing at all while a process has not listed.
- **Decided:** the simple figure first.

## 6. What the expected time is used for

**Decided: "For now, let's use history for monitoring and diagnostics only."**

The design gives history five uses. They differ in what they can break.

| Use | Changes | Now |
|---|---|---|
| Shown in the monitor, and in Drover's first line | nothing | yes |
| The charge to the allowance at a `go`, in place of `expect` | who is served first | no |
| The order of a job's offers, longest chains first | the order inside one job | yes, since release 0.18.1 (`chain-order.md`): the times go to Drover in `welcome` |
| Who is let through on a lane kept for a wide unit | whether a kept lane stands idle | yes, where the unit's list says no `expect` (the owner, 2026-12-30: "Use the history"; `dispatch.Offer.short`) |
| Grouping small cases into units | what a unit is | no |
| A limit: a unit ended at many times its usual CPU time | a unit can be ended | no |

- A unit's own `expect` keeps doing what it does today: the allowance is charged by it.
- So the monitor can show two figures for one unit that differ, the list's `expect` that
  dispatch uses and the history's that is shown. The spec's wording for `expect` ("used
  until history exists") is ahead of this and stays as it is until a use is decided.

## 7. Open

Nothing is put to the owner. A free-text parameter such as a file filter stays in the
key, and its many keys age out (section 4a). To be seen in use: whether wall time under
load makes the expected time misleading (section 4), and whether the simple figure for a
job's end does (section 5).

The history is one user's and stays on the machine: a monitor is local only (decided,
`monitor-api.md` section 7b).

## 8. The store

The code is `python/warden/store.py`; `past.py` hands it each record as it begins and ends, so
there is one place where a record is made, and `dispatch.py` is not touched. The messages are
in `spec/monitor.md` section 8d. The tests are `Stored` in `test_warden.py`, and one in
`SettingsFile` that ends a real Warden.

- **One thread writes,** a batch each second; the dispatcher's thread puts an entry on a queue
  and goes on. A batch took 2 ms. 1,500 units of 10 ms took 115.3 and
  122.5 s without a history, 115.9 and 123.5 s with one, on a machine that others kept full;
  Warden used 0.7 and 0.8 s of CPU time.
- **Another thread reads,** on a connection of its own: two hours from a file of 300,000 rows
  took 5 ms.
- **What can go wrong, and what then:** a file that is locked or a full disk: said once, in the
  log and in the state, and tried again every 15 s, with nothing lost up to 100,000 entries
  and nothing written twice. A damaged file, or one with another layout: set aside as
  `history.db.<date and time>.old`, with its `-wal` if there is one, and a new one begun. Every such file is kept, and nothing
  removes them; but of more than two in one Warden's life the last is written over. **A date that
  is wrong** (the owner, 2026-12-31, "Mend both, please."; the review of 0.17.2, PL-11): where the clock is more than
  a week past the last entry, what is old is judged for a week by the time before the jump (`Store._trusted`;
  `jump` in the table `about`), and by the clock again after it, or at once if the clock is set back. An entry that cannot be written, whatever the fault:
  that entry alone is left out, and what is left out is counted in the state (`left_out`). A
  fault is in the log with its traceback, the first of each kind of entry, and then at 10, 100
  and 1,000 times. Warden goes on.
- **At its start Warden reads the summaries,** so the expected times outlive it. If the file cannot
  be opened then, the writer's thread reads them, the job numbers and the last two hours when
  it first can, and the loop takes them as older than what it has (`Server._carry_on`). Jobs that
  came in between keep their numbers, from `J-1`, and were sent no expected times.
- `drover status` says where the history is, that it cannot be written, if so, and how many
  entries were left out;
  `drover status --past MINUTES` goes back into it.

**The session's choices.** They stand as they are here (the owner, 2026-12-11: "They stand").

1. **A row is written when its thing begins, and again when it ends.** What ran when a Warden
   was ended at once is then on record, with the end `lost`.
2. **A record of an earlier Warden says which, in `warden`.** Since release 0.18.1 a Warden
   that starts fills its memory with the two hours before from the file, and every monitor
   is given those records; and it carries on the file's job numbers (the owner, 2026-12-13;
   `spec/monitor.md` sections 8c and 8d).
3. **`history` in the settings file** is the days, 30 if it is not there, `null` for none. How
   many wall times a name keeps (20) is a constant and no setting.
4. A store is begun again when its tables' layout changes, and not at every release. A column
   more (`backstop`) is put into a file that is there, and the layout's number stays.
5. What cannot be read is set aside under another name, not deleted. **Changed by the owner
   (2026-12-31):** every such file is kept, where it was the last alone.
6. An answer has 50,000 records at most, and a longer one is refused. This is so for
   `units` only: `lanes` is added up from any number.
7. **Changed by the owner (2026-12-11).** Names' summaries stayed for good; they now go a year after
   the last run (`store.py`, `NAMED`). After six hours of use there were 21,839 names in some
   5 MB, 44% of them from this repository's own tests, whose job had the notes' folder as a
   parameter. It is in the environment now, and the tests have expected times.
8. The job has a row of its own (its name, label, coming and going), given since version 0.21
   in the first part of a `units` answer (`spec/monitor.md` section 8a; `store.jobs`, and
   `Past.jobs` in memory).
9. The lanes in use at a grant's start and a build's lane-seconds are kept (sections 3 and 4a)
   and given by no request yet.
10. **The brake and the machine's load are on the budget's levels** (the owner, 2026-12-20):
    the table `level` has the columns `brake`, `kept` and `busy` more, put into a file from
    before as `backstop` was, and is read by time (`level_at`). `brake.md` section 5.
11. **What kept the machine busy while the brake was on** (the owner, 2026-12-29) is in a table
    of its own, `cause`: a snapshot as JSON, with its time and its Warden. `brake.md` section 9.
    **The JSON is compressed** (the owner, 2026-12-30): `zlib`, a row by itself, to 26% of its size, so an SQLite
    tool shows bytes, and `json.loads(zlib.decompress(what))` reads them. As text the snapshots grew by some 8 MB
    a day, against 5 for the grants. Rows that a release before wrote as text are read as they are and
    put in anew, compressed, 200 a second after Warden's start (`store._press`): on a copy of the machine's
    file, 4,649 of them came out the same, 9.65 MB as 2.52, in steps of 53 ms at the most. The file does not shrink by
    it; its freed pages, 11.9 MB, are used again.

## 9. How long work waited

Since the mend of DS-9 of the review of 0.21.2 the file says it, and `python -m warden.waits [HOURS]
[--job PROJECT:JOB]`, from `python/`, reads it (`python/warden/waits.py`). It needs no Warden and
only reads. No message gives these figures: a monitor's records are as they were.

| In the file | What it is |
|---|---|
| A job's `started`, `came`, `welcomed`, `offered` | When its Drover's process was made, when it said `hello`, when it had its services and what its header asks to hold, and when its first unit was on offer. Its first unit's `began` is the next step |
| A unit's `waited` | The seconds from its last offer to its `go`, by the clock that leaves out a sleep. A build's further lanes have none: they stand on offer for as long as the build could use one |
| A unit's `behind` | The resource it was first passed over for; nothing if it waited for lanes alone |

**A sleep is left out** of these figures and of every row's lane-seconds (`secs`), as of every duration.
The file has when the machine slept, in the table `slept`: the writer takes the gaps of
`lanebase/awake.py` and puts them there. A row's `began` and `ended` stay the machine's moments,
so `ended - began` counts a sleep and `secs` does not. Rows written by a Warden without this have
the sleep in `secs`, and nothing says when it was, until they go after their 30 days.

What the figures do not say:

- **A unit waits longer than its `waited`.** Drover offers at most twice the job's lanes at once of the
  units that wait for lanes alone; the others wait in Drover, and an offer withdrawn and made again
  begins anew. A job's own queue is so not seen, and a wait behind other jobs is.
- **A unit that was never granted** leaves no row, so a job ended at its wait limit shows only in its
  own steps.
- **A wait first behind a resource and then for lanes** counts whole for the resource.
- **The lanes that stood free while a unit that would fit waited** are reckoned from the rows, and not
  seen by the dispatcher. Some are as they should be: lanes kept for a wide unit, a unit over its
  job's `--width`, one that waits for `timing` lanes. A figure that grows is a reason to look, not a
  fault.

A file from before has the columns added, as `backstop` was, and an earlier release goes on with it.
