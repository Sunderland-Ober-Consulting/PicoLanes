# The brake: new grants held back while the machine is busy

**The contract is `spec/monitor.md` section 4 (`brake`) and the settings in `python/README.md`;
the owner's decisions are in `owner-decisions.md`, "Sharing the lanes" (2026-12-20).**

## 1. What it is for

Warden's lanes decide when a unit starts: a lane is a promise, not a measure. Work outside
PicoLanes (an IDE, a browser, other builds, WSL), vitest's forks before the gate, a link with code
generation threads, and a unit that uses more processors than it declared all load the machine
while Warden's count says lanes are free. The owner's rule was that Warden releases a unit
"based on CPU availability at the time"; the owner's reading (2026-12-20) is the count of lanes,
with measured load as a brake.

## 2. What it does

- **Warden reads the machine** at each look of its loop (every 0.25 s), through
  `GetSystemTimes`: the seconds every processor was idle and the seconds they ran. The load is
  the average over the last `after` seconds, in logical processors busy: the whole machine,
  PicoLanes' own units included (owner: "Whole machine").
- **It engages** once that average has been taken over a whole `after` seconds and is `at` or
  more; **it lets go** when the average is below `below`. On this machine 14, 13 and 2 s (owner:
  "14 of 16, 2s"; the 13 is the session's figure, put with it).
- **While it is on, nothing new is granted:** no unit, no tool, no build's token, no lane kept
  for a wide unit, none lent and no overdraft. What runs is never stopped. The waits are still
  noted and a keeping still lapses on time, in `dispatch.py` (`braked`, in `_step`). A job it
  holds back is told it waits for `lanes`, with a `why` that names the brake (since release
  0.29.4; `design-protocol.md`), and `python -m warden.waits` counts no lane free while it is
  on.
- **It is off while a job holds system load,** whose point is a full machine (owner: "Off under
  system load"). What was read under it is forgotten, so its busywork is not counted once it is
  let go: the brake can engage again only after a whole `after` seconds.
- **Every lane free while it is on is held back** (owner: "Every free lane"): the state's
  `brake.held`, which Lookout dots.

## 3. Where it is

| | |
|---|---|
| `python/warden/brake.py` | `Meter`, the machine; `Brake`, the decision on Warden's clock; the setting's default and check |
| `python/warden/dispatch.py` | `braked`, set by the server before each pass; `held` |
| `python/warden/causes.py` | What kept the machine busy while it was on (section 9) |
| `python/warden/server.py` | `_brake` in the tick, before the dispatch; the setting read, reloaded and handed over; `brake` in the state; the log lines |
| `python/warden/watch.py` | `brake` among the members of a `lanes` event |
| `python/drover/link.py` | a line in `status` while it is on |
| `python/tests/test_warden_clock.py` | `Brake`, on a set clock and a meter the test sets |

## 4. The setting

`brake` in `warden.json`: `{"at": ..., "below": ..., "after": ...}`, or `null` for none. A file
without it, or none, has the brake of its budget (owner, 2026-12-26, "Budget+overdraft"; the
review of 0.29.0, DE-1 and WK-3): at the budget and the overdraft, one above the budget at least
and never past the processors Warden may use, let go one below that, over 2 s. 14 and 13 on 16,
7 and 6 on 8, 4 and 3 on 4, none on 1. Under an affinity mask both marks are higher by the processors
outside it, since the load is the whole machine's (the owner, 2026-12-30). It was two short of all the processors and three, which
on 8 engaged on a job's own budget and on 4 could stay on. Only a Warden that reads its settings,
the usual pipe's, whether the file is there or not, has a brake: one started with options, as
the tests and the trials start theirs, has none, so that a full machine cannot hold back a
test's own Warden. It changes at once on `--reload`, and what was read is then forgotten.

## 5. The history, and the machine's load

The brake and the load are kept, so that they can be plotted (owner, 2026-12-20: "On/off and
load"; "A line over the chart"):

- **The brake rides on the budget's levels:** each level is (when, budget, on, held, busy), in
  `Past.levels` and in the file's table `level` (columns `brake`, `kept`, `busy`). A level is
  written when the budget, the brake or the lanes it holds back change, so a monitor's answer
  has the held lanes as they were, and the Wardens' handover, the store's reading and its
  pruning are the budget's own.
- **The load is a level of its own every 10 s** (`past.SAMPLE`): the busy processors over the
  10 s before it, by `brake.Sampler` on the same `Meter`. Only a Warden that reads its settings
  measures it, as only it has a brake. The state's `machine` has the last sample. A Warden that
  runs for longer than the days kept has its old samples go; the levels are found by
  their time (index `level_at`).
- **The answers:** a `units` answer's first part has `brakes` and `busy` beside `levels`; a
  `lanes` answer has `held` and `busy` per step (`spec/monitor.md` 8a and 8b).
- **Lookout draws them** (owner: "A line over the chart"): its past has two series beside the
  budget's levels (`past.h`, `series`), fed by the state, the `lanes` events and the answers.
  The strip dots the free lanes held back now; the lanes view dots the free rows held back, the
  first ones below the budget; the chart and the whole day dot the lanes held back on top of
  what was in use, as a backstop's are hatched, and draw the load as a thin line on the lanes'
  scale, which rises above the budget to have it. Each tip says them. `lookout/tests/tests.c`:
  `test_the_brake_dots_the_free_lanes`, `test_the_brake_in_the_larger_views`.

## 6. The log

`warden: the brake is on: 14.6 of 16 processors busy over 2 s; nothing new starts until fewer
than 13 are`, and `warden: the brake is off: 12.4 of 16 processors busy`. Only the log has the
2 s average that decided each change; the history has the changes and the load each 10 s
(section 5).

## 7. The session's choices, approved by the owner (2026-12-20)

1. The average over the window, not "at or above for every look of 2 s".
2. The brake comes from the settings file only; a Warden started with options has none.
3. The measured load is not in the state, only in the log lines: it would change every batch.
4. A meter that cannot be read lets the brake go.
5. Services are not held back: a service starts at a job's admission, by its own rules.
6. The brake engaged is a fresh look: no lanes kept and no overdraft while it is on, and a
   keeping that lapses meanwhile starts the machine's bar as it would otherwise.
7. The setting's names `at`, `below`, `after`, and the log lines' wording.
8. The history: the brake on the budget's levels and the load as levels of their own; the names
   `machine`, `brakes`, `busy`, `held`, and the columns `brake`, `kept`, `busy`; the load
   measured only by a Warden that reads its settings; a sample covering the 10 s before it.
9. In Lookout: the dots and the load line in the theme's lesser ink (`soft`); the chart's scale
   rising to the load; in the lanes view the first free rows dotted; the tips' wording.

## 8. Measured under real load (2026-12-29)

From this machine's history, 2026-12-22 to 12-29 (`level`, `held`, `slept`), 89 h awake with a
Warden up. The scripts were the session's, not kept.

- **It is on 28% of that time,** 25 h, by day from 15 to 58%. For 18.5 h of it a unit that would
  have fitted waited for lanes alone: 72 lane-hours held back, beside 626 used (11%).
- **At most 36 processor-hours of those 72 stood idle,** by the load of each 10 s: for the rest
  there was no processor. That is 4.5% of the 791 the machine was busy for, and is the most
  that no brake at all could have won.
- **It cycles:** 17,270 times on, half of them for 2.25 s or less, and 77% of the gaps are of
  5 s or less. In 98% of those short gaps something is granted, 9 lanes in the median: the
  lanes are let go in batches. No loss was found that the cycling itself makes; it was not
  compared with other settings.
- **The load is mostly not the units'.** Of the 791 processor-hours, the units' measured CPU
  time is 358; 433 are the rest. With no lane in use the rest is about 1 processor, and with 6
  or more about 6 to 7. Three quarters of the lane-hours held back were held with the rest at 6 or more.
- **What the rest is, is not known.** It is not lost by Drover's meters: in 3,543 kept
  `result.json` the units' time is 99% of the jobs'. The antivirus (48 h) and the kernel's
  System process (41 h) used 90 h since the start of the machine on 2026-12-16, so a fifth of it
  at most. Units with no CPU time measured held 52 lane-hours. What is left is work outside
  Warden, WSL's with it, whose processes had ended and are in no record.

Not tried: how it meets the lanes a service with `busy: start` takes.

## 9. What kept the machine busy

Owner, 2026-12-29: the settings stay as they are, and a right click on any lane the brake held
back shows which processes caused it. The contract is `spec/monitor.md` section 8e; the code is
`python/warden/causes.py`, `win.process_table`, and `causes.c` in `lookout/`.

- **A reading of the system's table of processes,** by one call that opens none of them: each
  one's CPU time, start, parent and name. It took 7 to 11 ms for 360 processes. What a process used
  is the difference of two readings, so while the load is at half the brake's mark or more the table
  is read once a second, on a thread of its own; below that never.
- **A snapshot** is of the last 2 s: as the brake engages, but 5 s after the last at the least, and
  each 10 s while it stays on. Processes of one name and one owner are one entry; it has at most
  24, and says the rest in one figure. **Lookout shows those with half a processor or more, and
  those a Claude session started whatever they used** (the owner, 2026-12-29), the rest as "other
  processes"; Warden leaves out only what used less than 0.05.
- **Whose a process is, its parents say:** a job, by its Drover; a service; a Claude session. One
  whose parent went before it was seen has no owner.
- **A job says its own session** (the owner, 2026-12-29, "Look into it", "Build it"; since release 0.33.0):
  a run put into the background loses its link to the session once the shell between has
  exited, as three of z80js's four jobs had in the first live snapshots. Drover sends the id
  in its `hello`, Warden looks its name up as the job comes, and it holds for all of the job's processes
  where their parents lead to no session. It takes a Drover that says it; what was started
  outside PicoLanes and lost its shell still names none.
- **The Claude session** is in the register that Claude Code keeps, `~/.claude/sessions/<pid>.json`:
  its name, and the process's start, which tells a number given out again. It is Claude's own and
  may change: without it a snapshot names no session. Tried against `CLAUDE_CODE_SESSION_ID` in the
  processes' environments: the parents gave the same for 56 of 57, and none for the last.
- **No command line is read, and no other program's environment:** both may hold a key or a token. So a script shows
  as its `python.exe`.
- **Not seen:** a process that began and ended between two readings. What the machine was busy with
  beyond the processes read is said as `unseen`, 0.5 to 3.7 processors where tried. Since release 0.36.0 a process that only the
  reading in the middle of the 2 s has is seen too, and interrupts are a figure of their own (`short-processes.md`). Work inside WSL
  is one process, `vmmem`, with no owner.
- **Kept** for two hours in memory and in the history's table `cause` for as long as its records.
- **Seen in the first trial:** a session's own script, started outside Warden, with 7.6 to 8.1
  processors for as long as it was watched, about 12 minutes.

The session's choices, which the owner let stand (2026-12-29, "They all stand"): the figures above (half the mark, 1 s, 2 s, 5 s,
10 s, 24 entries, 0.05); the snapshot at the top of the usual menu, and the whole column of the chart
taken for a braked lane; `causes`, the members' names and Lookout's words.

## 10. The snapshots of one evening, added up (2026-12-29)

At the owner's word. All the snapshots there were: 1,437 of 20:10 to 23:57 on
2026-12-29; each counted for as long as the brake stayed on, up to 30 s. **One evening, and only
while the brake was on** (2.5 h of the 3.8), so not a usual day. The scripts were the session's, not kept.
In processors, of the 14.6 busy:

| What | Processors | Share |
|---|---|---|
| Jobs' processes, Drover's with them | 7.2 | 49% |
| Other programs | 3.0 | 20% |
| Unseen: began and ended between two readings | 2.5 | 17% |
| WSL (`vmmem`) | 0.9 | 6% |
| Claude sessions' own commands, outside Warden | 0.5 | 4% |
| Too small to be in a snapshot by name | 0.5 | 3% |

- **The other programs are many small ones.** The largest: SmartGit 0.7 on the average (0.5 or more in
  40% of the snapshots, up to 7.7), the System process 0.5, `claude.exe` 0.4, Warden itself
  (`pythonw.exe`) 0.3, `WmiPrvSE.exe` 0.2, Chrome 0.2, `dwm.exe` 0.2.
- **WSL comes in bursts,** up to 7.8, median 0.7.
- **The sessions' commands were 1 processor to 22:00 and 0.1 after.** The script with 8 processors that
  section 9 names was not the rule.
- **The antivirus is in no snapshot,** and used no CPU time over 20 s watched. Its 48 h (section 8) are of other times.
- **The unseen is hardly interrupts:** 0.26 processor over 20 s. So it is mostly short processes, and whose they
  are is not known. It was much the same whichever job ran.
- **Over the whole 3.8 h,** the brake on or off, the units' measured CPU time was 7.2 processors of 13.9: half,
  where section 8 has 45% for the week.

## 11. The snapshots of the first 28 hours, added up (2026-12-31)

At the owner's word ("Add them up"). 4,834 snapshots, 2026-12-29 20:10 to 12-31 00:33, section 10's evening
among them; 19.2 h awake, the brake on for 7.4 h of it. Each is counted for the time the brake was on until the next, up to
30 s. The scripts were the session's, not kept. In processors, of the 14.5 busy while the brake was on:

| What | Processors | Share | Of it the evening of section 10 | After it |
|---|---|---|---|---|
| Jobs' processes, Drover's with them | 7.9 | 55% | 49% | 57% |
| Other programs | 2.8 | 19% | 21% | 18% |
| Unseen: began and ended between two readings, and interrupts | 2.2 | 15% | 17% | 14% |
| WSL (`vmmem`) | 0.9 | 6% | 6% | 6% |
| Too small to be in a snapshot by name | 0.5 | 3% | 3% | 3% |
| Claude sessions' own commands, outside Warden | 0.2 | 1% | 3% | 0.5% |

- **No one program stands out.** The largest on the average: `claude.exe` and the System process 0.5 each, SmartGit 0.3 (up to
  7.7), `pythonw.exe`, which is Warden, 0.25, `WmiPrvSE.exe` and `dwm.exe` 0.2, Chrome 0.15. WSL was up to 11.9.
- **Over all 19.2 h awake,** the brake on or off, the load was 10.5 processors and the units' measured CPU time 6.1: 58%,
  where section 8 has 45% for the week before. With no lane in use the load was 1.2.
- **Whose the unseen is, is still not known.** It was 1.4 to 3.2 in every hour, whichever job ran. The units' measured CPU
  time, which counts processes that have ended, was 7.9 while the brake was on, as much as was seen of the jobs; but the seen has
  Drover's own time in it and the measured has the units inside WSL, so how much of the unseen is units' is not settled by it.
  It was 3.9 in the 547 snapshots that have `csrss.exe`, which takes part in each process start, and 2.0 in the rest: in keeping
  with short processes, and no proof.

## 12. What jobs use beyond their lanes (2027-01-01)

The owner asked whether jobs start heavy threads and processes that should claim a lane and do not. From the history of the
seven days before, and the 8,357 snapshots since 2026-12-29 20:10, 24.8 h with the brake on. The scripts were the session's, not kept.

- **Some do. It is 54 of the 432 CPU hours measured,** 12%, counted for each run of a unit as what it used above the lanes it
  held, a build's tokens among them.
- **With the brake on it is 1.0 of the 14.3 processors busy,** in bursts: 2 or more for 16% of that time, 4 or more for 4%.
- **A few jobs have most of it:**

| Job | CPU hours above its lanes, in the week | |
|---|---|---|
| z80js, `test` | 16.7 | `node.exe`; most runs are a little over, and there are many |
| The docs site's `one`, `book` and `tbdocs` | 9.2 | One lane claimed, 7 to 9 processors at the most. `one` is gone; `tbdocs` used 5.4 on 2027-01-01 |
| stride, `dev` and `mutate` | 7.1 | Two self-tests, 2 to 3 times their lane, 5.8 at the most |
| z80js, `regen` | 3.4 | `cl.exe`, up to 2.7 times |
| tbLauncher, `tblaunch-automation` | 3.0 | `msedgewebview2.exe`; two units near 5 times |

- **The rest of what was busy:** the jobs' processes in all 7.5, on 9.5 lanes; unseen 2.2, interrupts among them; WSL 1.05; other
  programs about 3.5. So most of the load that is not the lanes' is not this.
- **The unseen is in part the jobs':** Drover measured 8.4 processors for the units where the snapshots saw 7.5, but what runs inside WSL is in the
  first alone. Of the jobs, only stride's `dev` goes with more unseen, 0.3 to 0.4 a lane.
- **Little sign of processes that get away from Drover:** `node.exe` of no owner had 0.08.
- **Not known:** 40 lane-hours of units whose CPU time was not measured, over half of them the docs site's `gates` and `package-tests`.

**To measure it again,** from `history.db` opened read-only (`file:...?mode=ro`), some seconds for a week:

- **By unit:** a row of `held` with `kind` 0 is a unit's run. Its `cpu` against `w` times (`ended` - `began`), and to that the lanes lent to a build: the rows of `kind` 1 with the
  same `job` and `unit`, for the time they overlap the run. A row with `cpu` null was not measured.
- **By snapshot:** `cause.what` is JSON compressed by zlib (`spec/monitor.md` section 8e). For each job in it, the `busy` of its processes against the lanes its rows of `held` had over the same `secs`;
  a snapshot counts until the next, 30 s at the most. A job's `id` there is that of the table `job`.

**Built, in release 0.39.0:** Drover's warning (`spec/running.md` section 4; `drover/cputime.py`, `beyond`). It does not lessen the work; a unit that claims what it uses has no
other started on the same processors.
