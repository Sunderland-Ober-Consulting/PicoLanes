# The history store, and expected times

**The store is built, release 0.15.0** (section 8; the owner, 2026-12-10: "Let's begin
step 6, the history store"), and so is Lookout's scrolling back into it (`lookout.md` section
10).
**The expected times are built** (sections 4 and 5; the owner's word of 2026-12-10), release 0.14.0: as built,
they are in `monitor-api.md` section 9 and `spec/monitor.md` section 4d. Written at the
owner's word of 2026-12-09 ("as well as the history store and expect"). It is the design as the owner
decided it that day, by answers to single questions and, for the rest, by letting the
session's proposals stand ("They stand"). What is open is in section 7. The
window is in `lookout.md`; the messages are in `monitor-api.md`.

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
  result, its wall time and, since release 0.11.8, the CPU time of that try
  where Drover measured it. Warden sums the CPU time for the job, keeps each grant on
  record for two hours (release 0.13.0), and keeps a passing unit's wall time by its name
  (`python/warden/times.py`; release 0.14.0).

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
- **The figure:** the middle one of the last ten passing runs' wall times. Shown
  beside it where there is room: the longest of those ten.
- **With no record:** the `expect` its list gives; with neither, unknown, and shown so.
- **What spoils it:**
  - wall time grows with the load on the machine. The row has the lanes in use, so a later
    figure could be taken from runs under like load; not proposed now;
  - one name can do very different work: vitest-project's vitest unit does 8 to 10 times the work
    under one value of a parameter, and asked for history "keyed by what changes a unit's
    work". The job's parameters are in the key; whether that is enough for vitest-project is its to
    say;
  - a build is one unit and takes as long as what changed since the last one.
- **Failed runs** are kept and not counted in the figure: a unit that fails at once would
  halve it.

### 4a. vitest-project's account of its vitest unit (2026-12-09)

Asked at the owner's word; the answer is `<session>`'s account. Checked here, in
`<project>\jobs\test.job.json`: the params `tier` and `files`, their mapping to
`Z80JS_TIER` and `Z80JS_ENTRY_ARGS`, and the unit's `"width": [1, 8]` with `follows`. The
rest is not checked.

- **The parameter that makes 8 to 10 times the work is `tier`,** a job-file param (fast or
  slow). The key as proposed keeps the two apart.
- **The vitest file filter is a param too, `files`,** and free text. Each filter is a key
  of its own, so filtered runs seldom reach ten samples. vitest-project finds that right for
  monitoring: a filtered run is not like a full one.
- **Not in the key, by its account:**
  - the width the unit was granted (1 to 8): it changes the wall time by a large factor and
    the CPU time little;
  - variables of the caller that gate tests inside vitest (`Z80JS_VICE`, `Z80JS_C1541`,
    `Z80JS_V8_TUNE`): recalled by it, not checked, and not expected to be large;
  - the tree: the tests change from commit to commit, which the middle of ten absorbs.
- **What it means here, the session's reading:**
  - a build's wall time says little without its width. A process that follows, and a ninja
    build, have a width that changes while they run. **Decided:** the row keeps the
    lane-seconds they held (unit and tokens) beside the wall time; Warden knows them
    already. The expected time shown stays the wall time;
  - many keys with one or two samples are harmless in size, and go after a year.

## 5. A job's expected end

It needs three things: the units still to run (`monitor-api.md` section 6, the `plan`
message), each one's expected time, and how many lanes the job will have.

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
| The order of a job's offers, longest chains first (`predict`) | the order inside one job | no |
| Grouping small cases into units | what a unit is | no |
| A limit: a unit ended at many times its usual CPU time | a unit can be ended | no |

- A unit's own `expect` keeps doing what it does today: the allowance is charged by it.
- So the monitor can show two figures for one unit that differ, the list's `expect` that
  dispatch uses and the history's that is shown. The spec's wording for `expect` ("used
  until history exists") is ahead of this and stays as it is until a use is decided.

## 7. Open

Nothing is put to the owner. A free-text parameter such as vitest-project's `files` stays in the
key, and its many keys age out (section 4a). To be seen in use: whether wall time under
load makes the expected time misleading (section 4), and whether the simple figure for a
job's end does (section 5).

The history is one user's and stays on the machine: a monitor is local only (decided,
`monitor-api.md` section 7b).

## 8. The store, as built

Warden's half of step 6, release 0.15.0. The code is `python/warden/store.py`; `past.py` hands it each record
as it begins and ends, so there is one place where a record is made, and `dispatch.py` is not
touched. The messages are in `spec/monitor.md` section 8d, version 0.15 of the text. The
tests are `Stored` in `test_warden.py`, and one in `SettingsFile` that ends a real Warden.

- **One thread writes,** a batch each second; the dispatcher's thread puts an entry on a queue
  and goes on. A batch took 2 ms. 1,500 units of 10 ms took 115.3 and
  122.5 s without a history, 115.9 and 123.5 s with one, on a machine that others kept full;
  Warden used 0.7 and 0.8 s of CPU time.
- **Another thread reads,** on a connection of its own: two hours from a file of 300,000 rows
  took 5 ms.
- **What can go wrong, and what then:** a file that is locked or a full disk: said once, in the
  log and in the state, and tried again every 15 s, with nothing lost up to 100,000 entries
  and nothing written twice. A damaged file, or one with another layout: set aside as
  `history.db.old`, and a new one begun. An entry that cannot be written: left out. A fault in
  the writer: told of, and Warden goes on.
- **At its start Warden reads the summaries,** so the expected times outlive it.
- `drover status` says where the history is, and that it cannot be written, if so;
  `drover status --past MINUTES` goes back into it.

**The session's choices.** They stand as they are here (the owner, 2026-12-11: "They stand").

1. **A row is written when its thing begins, and again when it ends.** What ran when a Warden
   was ended at once is then on record, with the end `lost`.
2. **A record of an earlier Warden says which, in `warden`,** since each Warden's jobs begin
   at `J-1`; and only a request that says `earlier` is given such records, so that the Lookout
   of release 0.14.2 never mixes two jobs of one id.
3. **`history` in the settings file** is the days, 30 if it is not there, `null` for none. How
   many wall times a name keeps (20) is a constant and no setting.
4. A store is begun again when its tables' layout changes, and not at every release. A column
   more (`backstop`, release 0.16.0) is put into a file that is there, and the layout's number stays.
5. What cannot be read is set aside under another name, not deleted; only the last such file
   is kept.
6. An answer has 50,000 records at most, and a longer one is refused. (Since the day view, 2026-12-11,
   that is so for `units` only: `lanes` is added up from any number.)
7. **Changed by the owner (2026-12-11).** Names' summaries stayed for good; they now go a year after
   the last run (`store.py`, `NAMED`). After six hours of use there were 21,839 names in some 5 MB, 44%
   of them from this repository's own tests, whose job had the notes' folder as a parameter and
   so made 330 new names at each run. It is in the environment now, and the tests have expected
   times.
8. The job has a row of its own (its name, label, coming and going), which no request gives
   yet.
9. The lanes in use at a grant's start and a build's lane-seconds are kept (sections 3 and 4a)
   and given by no request yet.
