# Status: how things stand

What is in hand, what waits for the owner, what to watch and what is open. A session that works
on Lanes reads this after `CLAUDE.md`, and it is the file a handover edits. It says how things
are now; what was done is in `git log`, and the owner's decisions are in
`topics/owner-decisions.md`.

## Where things stand

- **The spec is at version 0.24; the newest release is `spec-0.24.0`.** `spec/CHANGES.md` says
  which release of Warden each feature needs. `git log spec-0.21.15..` lists what is committed since.
- **The review of release 0.17.2 is done** (`topics/review-0.17.2.md`), all of it in releases up to
  0.20.4, but for DI-8b's first half, which goes with the block (DS-7, below).
- **A review after release 0.21.2** (`topics/review-0.21.2.md`, 2026-12-18): five reviewers,
  nothing critical. **Its five major findings are mended,** with LK-5 and WP-1's guard (the owner,
  the same day: "proceed in suggested order"): DR-1 in release 0.21.3; WC-1, DS-2/WC-2 and DS-3 in
  0.21.4; DS-1, LK-5 and WP-1's guard in 0.21.5. The rest of WP-1 is an accepted risk (the owner),
  but for the same guard in the two shared services' `hold.py`, to be done when they next change.
  WP-2 is mended in 0.21.6 (the owner, "Start WP-2"): a port that something listens on over IPv6
  is no longer given. WP-7 and WC-8 are mended in 0.21.7: a fault in the threads of one connection
  ends that connection, where it ended Warden and every job; clients that send without a pause no
  longer keep Warden from its pass; and a fault in what only records ends no job. All of Drover's are
  done, and Lookout's (below).
  WC-3 is mended in 0.21.8 (the owner, "Yes, wait"): a unit with a backstop starts once all its lanes
  are free, and no longer two lanes early. WC-4 is mended in 0.21.9 (the owner,
  "Start WC-4"): a build that is tried again is no longer held to the few lanes its first try
  used as it ended. WP-5 is mended in 0.21.10 (the owner, "Start WP-5"): a fault in writing
  one entry of the history costs that entry alone, where it cost every job's of that second, and
  `status` says how many were left out. WP-6 is mended in 0.21.10 (the owner, "Commit, then
  start WP-6"): a Warden that cannot open its history as it starts goes on from the file's job
  numbers, times and last two hours once it can, where it had none of them while it ran.
  WP-3 is mended in 0.21.11 (the owner, "Start WP-3"): a temporary folder that cannot be made
  or read stops no Warden; it is tried again for each job, which is refused with the reason
  while it cannot be used. WP-4 was checked and is no fault (the owner, "Commit, start WP-4").
  DR-2 is mended in 0.21.11 (the owner, "Commit, start DR-2"): what a copy's units hold, and
  their temporary folders, stay until the copy has left, also when another copy's early exit
  ends their process. DR-7 is mended in 0.21.11 (the owner, "Commit, start DR-7"): a unit named
  to a copy that is leaving by itself is run again, and the copy has 10 s to exit.
  DR-6 is mended in 0.21.12 (the owner, "Start DR-6"): Drover's loop no longer
  stands still while a unit's folder is made inside WSL, nor for `taskkill` at each end.
  DR-5 is mended in 0.21.12 (the owner, "Start DR-5"): a process that follows a
  large one, and a unit with `"after": "all"`, no longer make Drover's work grow with the units
  listed.
  DR-3 is mended in 0.21.12 (the owner, "Let them finish"): a further copy that fails
  at its start fails the job and costs no unit of the copies that had listed.
  DR-4 is mended in 0.21.13 (the owner, "start DR-4"): where processes share a
  namespace, a unit's folder and CPU time go by the process that runs it, and a unit that
  another running process listed too outlives the one that listed it first.
  WC-5 is mended in 0.21.13 (the owner, "start WC-5"): a job whose connection is gone
  holds up nobody by what it only waited for, while its process still runs. It is Warden's, so it
  works on the machine since 0.21.13 runs there.
  WC-6 is mended in 0.21.14 (the owner, "go for WC-6"): a new job no longer takes a
  resource for its whole run that an older job waits for and could have.
  WC-7 is mended in 0.21.14 (the owner, "start WC-7"): units that ask for system load
  one after another have the same spinners, where all were ended and started anew between them
  while every job's grants waited. Both are Warden's, and work on the machine since 0.21.14
  runs there.
  DS-4 is mended in 0.21.15 (the owner, "Start DS-4"): a run that waits for a Warden
  that is stopping keeps its wait limit and can be stopped, and goes on when another run has started
  the next Warden. So is a `stop` line that comes while a job waits to begin (the owner, "Mend the
  stop line"): it ends the job there, where it was read only once the job had begun.
  DS-5 is mended in 0.21.15 (the owner, "Start DS-5"): a run waits for a Warden that is
  slow to say its state, where it went on after 5 s without it. So is `drover status` with such a
  Warden (the owner, "Mend status"): it waits 10 s and then says that Warden is listening and has not
  answered, where it said after 5 s that none is listening. All four are Drover's, and reach a project
  with its pin.
- **Lookout's findings are mended, in release 0.23.0** (the owner, 2026-12-20, "Lookout's findings"):
  LK-1 to LK-4, LK-6 and LK-7 (`topics/review-0.21.2.md`, "What is mended"). The top edge resizes as the bottom
  one does. A larger view left maximised is so again when `bin\lookout.cmd` starts it (the owner, the same day,
  "Fix the maximised view not being restored"). Not tried: two screens of different DPI, a High Contrast theme, the taskbar itself set to hide.
- **DS-7 is built, in release 0.22.0** (the owner, 2026-12-19, "At most N lanes", "Build it", "Release
  0.22.0"): `--width N` under Warden is at most N lanes, in place of a block of exactly N
  (`topics/width-cap.md`). The rule is Warden's, and works on the machine since 0.22.0 runs
  there. DS-8 is closed (the owner, 2026-12-20): `timing` and system load stay as they are.
- **DS-6, the cheap half, is done** (the owner, 2026-12-19, "Go for DS-6. Start with the cheap half"):
  the word that names a release covers installing it, and the project sessions are not told of a
  release that is Warden's alone (`topics/releasing.md`, "How", steps 5 and 6). A restart is still a
  word of its own. **The other half is built, in release 0.22.1** (the same day, "Start
  the design", "Approve, start step 1", "Start step 2", "Start step 3", "Start step 4", "Start with the
  next step"): a Warden that can be replaced under running jobs, `topics/replace-under-jobs.md`. It is for
  planned swaps only ("Planned swaps only", the same day); a command starts one, at first
  ("Command first", the same day). It refuses while a job runs whose Drover cannot move, and names it
  ("Refuse, name it", the same day). `bin\warden.cmd --replace` (`python/warden/swap.py`) has
  the newest installed take over from the machine's Warden, and with `--pipe NAME` this checkout's code
  from a trial one. Each use on the machine's is the owner's word, as a restart. It works there once the
  Warden that runs and every running job's Drover are of 0.22.1 or later, so that release
  comes by a restart or an idle moment. First used on the machine's Warden on 2026-12-20,
  0.22.1 to 0.23.0: 1.2 s, with one job running and one waiting to begin. Tried
  on a trial one with units inside WSL, tbbroker and the LLVM cache's holder (2026-12-20), but not with the
  real cache server, which no pipe of its own can keep apart. **A swap whose new Warden goes within moments of
  asking could lose a job** (exit code 3), from 0.22.1 to 0.23.0; mended in 0.24.0, found by its release
  check. It is Warden's, and works on the machine once 0.24.0 runs there.
- **DS-9 is built, in release 0.22.1** (the owner, 2026-12-19, "Start DS-9", "Approve and commit"): the history on disk says
  how long each unit was on offer and what it was first held up for, and the steps of each job before
  its first unit; `python -m warden.waits` reads it (`topics/history-store.md` section 9). It is
  Warden's, and works on the machine since 0.22.1 runs there.
- **The history leaves a sleep out of held lane time, in release 0.23.0** (the owner, 2026-12-20, "Mend the sleep
  count"): a row's lane-seconds and `python -m warden.waits` counted the time the machine slept
  (J-2891: units of 31 to 58 s with about 49,650 lane-seconds each). `topics/history-store.md` section 9. It is
  Warden's, and works on the machine since 0.23.0 runs there; rows from before stay as
  they are.
- **Priority `timing` inside WSL, and a `backstop` on a unit that a process lists, are built, in
  release 0.23.0** (the owner, 2026-12-20, "Yes, cgroups", "Start step 1", "Start step 2"): `topics/wsl-timing.md`. Each copy of
  a WSL process has a cgroup, which also ends what it left running. Both are Drover's, and reach a project with its pin. wsl-project was asked the same day to drop its `afd` lock in every job
  and to use idle lanes: `backstop` 2 and `timing` with a pin at 0.23.0, `"w": 3` on listed units before. By
  its account (2026-12-20) the owner has confirmed it there; it is not built yet, Linux comes first, and Windows once
  overlapping runs on the real afd.sys have been measured.
- **CPU time and CPU limits inside WSL are built, in release 0.24.0** (the owner, 2026-12-20,
  "Start WSL CPU", "Both, as on Windows", "Start step 2"): `topics/wsl-cpu.md`. For a user who is root they are
  as on Windows, the units of a process with slots too. It is Drover's and its Python module's, and reaches a
  project with its pin. wsl-project's `mutdrover.py` then needs `children=True` in its call of `serve`, or its
  units go on saying next to nothing.
- **DS-11 is built, in release 0.22.1** (the owner, 2026-12-19, "Let's do DS-11", "Raise the floor",
  "Approve and commit"): how the protocol changes is written
  down (`topics/design-protocol.md` section 1), and `spec/README.md` says again which versions this
  Drover speaks, now held by `test_release`. The floor in `python/tests/skew.txt` is at 0.21.13, the oldest
  pin on 2026-12-19 (wsl-project), and so is the tests' own Drover (`python/tests/bootstrap.txt`); the
  five members that only Drovers up to 0.21.0 read are gone from `welcome`. That is Warden's, and works
  on the machine since 0.22.1 runs there: a pin before 0.21.1 then no longer runs a ninja build.
- **DS-10 is built, in release 0.22.1** (the owner, 2026-12-19, "Let's tackle DS-10",
  "Mend all three", "Approve and commit"): the random test checks that nothing that could start waits beside free lanes,
  that units take turns for a resource, that no job's hold for its run overtakes a unit that
  waited first, and the `sated` words (`topics/dispatch-sim.md`, "The random test"). It found
  three ways in which a unit was overtaken for a resource without end, mended in `dispatch.py`:
  by new jobs, by one job's shared units, and by units that need a second resource. The rules are
  Warden's, and work on the machine since 0.22.1 runs there.
- **Warden can be installed by release** (`topics/installed-warden.md`), since 0.20.4, and the machine's
  Warden runs from such a copy; `bin\warden.cmd --installed` says what is there and which one runs. `--install`
  and `--uninstall` ask the running Warden first since 0.20.5. **0.23.0 is installed** (2026-12-20, by the
  word "Release 0.23.0"), beside 0.22.0 and 0.22.1. The machine's Warden
  runs from it since that day, by `--replace` (the owner, "Swap it"). 0.21.15 is not installed: its mends are Drover's.
- **Drover's work for a unit no longer grows with the units listed,** in release 0.21.2 (the
  owner, 2026-12-18: "Mend it", "Three steps", "Build it", "Mend the meter", "Release
  0.21.2"): an index of ready units; figures under "The rate of short units" below. Lookout has
  an icon, version information and the strip's own titlebar.
- **Drover provides for no Warden before release 0.20,** in release 0.21.1 (the owner,
  2026-12-18: "Remove the nine", "Remove the two too", "Release 0.21.1"): what it did
  differently under one is gone, and with it the false warning of a Warden before 0.5.0 that a
  Warden slow to answer for 5 s gave.
- **The tests that relied on fixed times are mended** (B2, the owner, 2026-12-18): the thin ones
  of `topics/fixed-times.md`, by pattern, and every test a full run has failed by timing since.
  The moderate ones are left until one fails.
- **Views of the past are true to their time,** in release 0.21.0 (the owner, 2026-12-18;
  `topics/lookout.md` section 10): `levels` and `jobs` in a `units` answer, version 0.21 of the
  text.
- **SP-11, the documents, is done,** in release 0.20.4: `CLAUDE.md`
  split, `spec/CHANGES.md` the one home of the version history, and `python/tests/test_docs.py`
  holding the documents to the code. A "since" note stands in `spec/` only for what came after
  release 0.18.1, the oldest pin then (vitest-project); `python/README.md` and `node/README.md` still have
  older ones.
- **TE6's lint is done,** in release 0.20.4: ruff formats the Python and
  lints it (`ruff.toml`, `bin\style.cmd`, `python/tests/test_style.py`). The reformatting's commit is in
  `.git-blame-ignore-revs`.
- **The Warden on this machine and the projects' pins:** `bin\drover.cmd status` gives Warden's
  release, process, budget and jobs. A project's pin: `.git\modules\modules\Warden\HEAD` in a main
  checkout, `git -C <worktree>\modules\Warden rev-parse HEAD` in a worktree (`describe --tags`
  names the release). Moving a pin is the owner's word in that project's session.
- **The docs project is being ported to Lanes** (the owner, 2026-12-13): its session
  (`<session>`) is told of releases and asked to hold for a restart, as the others are.

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then ask the owner what comes next:** the review is done. Each mend has a test that fails on
   the code before, run on a copy (`topics/testing.md`). Work is started only at the owner's word.
3. For work on Lookout, Warden's messages or the history, read `topics/lookout.md` (sections 3, 9
   and 10), `topics/monitor-api.md` (sections 3, 4a and 9), `topics/history-store.md` (section 8)
   and `spec/monitor.md`.

## To look at once they have been used for some days

- Whether vitest-project's perf figures scatter less with its backstop
  (`python topics/perf-records.py 2026-12-11`; `topics/backstop.md` section 1 has the figures
  before), and whether a job with a backstop waits long for its lanes. Looked at 2026-12-18: still
  nothing to judge. Of the runs with a backstop since 2026-12-11, eight were a session's trial job
  file (`scratchpad\prio`, 12-11 02:03 to 02:26) and a few lasted seconds; two real runs ended
  (12-11 06:45, 309 s; 12-12 21:36, 212 s), and the one A/B record since is from a run that
  failed after 1 s (J-1191, 12-18). Real runs started 6 to 23 s after their job came, Drover's
  start-up included; the history has the time of offer since 0.22.1 runs here. A table from `perf-records.py`
  over these days is mostly the trial runs.
- How `timing` serves its one user, wsl-project's mutation tests (`mutdrover.py`). Looked at
  2026-12-17: two jobs ran real `timing` units, at most two at once of the four allowed, nothing
  refused; the history kept no time of offer then, so how long they waited cannot be read from it
  (nor does it keep a unit's priority). Looked at 2026-12-18: `mut-k32state` (J-1195) had six units held back with
  lanes free, by its own job file: `plain` holds the machine-wide `afd` (count 1) while it runs,
  and the `baseline afd` units need it, behind one on offer on the one copy of `mutants`. The
  job showed 2.3 s of CPU in about 230 s: what its units start inside WSL is not counted (`topics/wsl-cpu.md`).
- That `status` shows no trouble with the history; the size of `history.db` (up to about 360 MB for
  30 days is expected), and of `times` in the state of a large job. Looked at 2026-12-17: 38 MB
  for about seven days, no trouble in the log; `times` not seen, with no large job running.

## The session's choices, not yet put to the owner

- In Lookout (2026-12-20): under High Contrast the button under the mouse has the theme's highlight, close too,
  where it is red otherwise; a job number above a million has its number's own colour, and none is kept;
  a message with a number too large for a double is refused whole.

## Open, none of it ordered

- **Lookout and the history, not built:** a build's lane-seconds and the lanes in use at a unit's
  start are in the file and given by no request; an expected time from a build's lane-seconds;
  a better figure for a job's end (`topics/history-store.md` section 5).
- **The rate of short units** (2026-12-18): under a trial Warden of budget 8 on a nearly quiet
  machine, units that sleep 10 ms go at 250 to 360 a second, 8 at once, in jobs of 250 to 4,000
  units, and at about 70 one at a time; at 31 ms, the floor, about 190 a second, a copy waiting
  4 to 7 ms between units. Drover's pass no longer looks at units that cannot be given a place
  (RU12), and keeps an index of ready units (the owner, "Three steps"): 4,000 units went at 112
  a second before, and at 300 to 390 with the index, measured on a machine others kept full,
  Drover using about 2 ms of CPU a unit at 1,000 and at 4,000 alike; the pass that makes offers
  stops once no further ready unit could be placed. A run alone still walks every ready unit
  in each pass. What is left is the same for each unit, its temporary folder made, listed and
  removed the most of it; the CPU meter's classes of `ctypes` are made once now (they were made
  at every reading, six for each unit). Warden takes under 1 ms a unit. Not measured
  since: a machine that others keep full under load of its own making, where 13 a second were
  seen before.
- **The chains between two large processes** (found with DR-5, 2026-12-19): `Run._chains` links each
  unit of a process to each of the one it follows, and stands on the loop meanwhile: 0.25 s of CPU
  for 1,000 units after 1,000, 1.3 s for 2,000 after 2,000. One node between the two would do.
- **Two tests that failed once in a full run, not mended** (2026-12-19, output in `bootstrap\kept`):
  `test_warden.Following.test_its_tokens_are_given_back_when_it_ends_for_the_units_after_it`
  (`20261219-030414-37836`), by timing: the follower's 1.5 s passed before it was told its width; and
  `test_warden.Timing.test_timing_work_that_waits_for_a_resource_keeps_no_load_out`
  (`20261219-032318-48964`), whose process ended with code 3, Warden's end of a Drover that lost its
  connection, 30 s after. Not seen again in 8 runs; not shown: that the `bye` was not written within
  the 2 s of `Link.close`. A real Drover exits then, and loses nothing.
- **Two more that failed once in a full run, by time, not mended** (2026-12-19, output in
  `bootstrap\kept\20261219-201122-37332`, with four other jobs on the machine):
  `test_drover.Drive.test_several_units_at_once` (12.8 s where 2.4 s is the limit; no Warden in it) and
  `test_warden.Expected.test_a_monitor_that_applies_the_batches_has_the_times_too` (the expected end moved by
  21 s where 6 s is the limit; its units name no resource). Both passed when run again by themselves.
- **Two runs of `bin\tests.cmd` started at once just after `bootstrap.txt` moved** can meet as each takes
  the new release out of git: both write one `.new` file, and one run ends with a `PermissionError`
  before any test (`drover` in `python/tests/suite.py`; seen 2026-12-19). Run again, it passes.
- **Sleep and hibernation** (the owner, 2026-12-13: "A, then B if needed"): every duration goes
  by `lanebase/awake.py`, which leaves out a gap of more than 10 s in which the process did not
  run (`topics/design-server.md` section 8.1). In release 0.18.2. A passing run that spanned
  a sleep is kept in no expected time (the owner: "Drop them"), in release 0.18.3, and the
  clock's thread runs time critical, in release 0.18.3. Open: B,
  Windows' own record of standby, if a Modern Standby that lets work trickle on proves to be
  counted.
- **The wait clock and a busy holder,** a candidate from vitest-project, held by the owner until use shows
  its weight: the clock stands still while what the job waits for is held by a job whose running
  units use CPU. It needs Warden to know a holder's CPU use, which only Drover measures.
- **System load:** it loads processors only, and the one fault it was tried on did not show under
  it (`topics/system-load.md` sections 5 to 7).
- **A service's lanes:** not tried, more than one service with lanes in one job; not decided,
  whether a service that says `start` may stand above the lanes that system load has raised.
- **Which Warden a machine gets:** a run from an older pin still goes under whatever is there, and
  starts its own checkout's if there is none, until that pin has the installed Warden; a
  busy older Warden stays; only the release is compared, so, while none is installed, a Warden
  started from this checkout between releases says the older release (`topics/which-warden.md`).
- **A child of a `python` process:** the Python install manager's `python` puts the interpreter
  in a job with `SILENT_BREAKAWAY_OK`, so what it starts leaves every job, Warden's and Drover's
  too. A unit started as `python` is started as its interpreter, and a Windows process's `PATH`
  has the interpreter's folder before the alias; the alias by its full path, `py` and a service
  Warden starts still leave (`topics/llvm-cache.md` section 8h).
- **The even share between builds** (`topics/following-width.md`): between several jobs that
  each have a build, each is lowered by all that the machine is above its budget; nothing checks
  what a process that follows says against the CPU time it uses.
- **The simulator's Drover is quicker than the real one:** it offers in the same instant as it
  says `done` or `hello`; the real one sends two messages, and Warden makes a pass between them
  (`topics/cdr-summary.md`, "Found by repeated runs (2026-12-08)").
- **vitest-project's wishes, recorded only:** a CPU limit set by the caller for one run; the lanes in use
  when a unit was released; history keyed by what changes a unit's work. Its wish of an echo
  of a passing process's output is near `--echo` (release 0.19.0), which echoes every line live,
  not a passing unit's after the fact.
- **The owner's rule for short units,** as relayed by vitest-project and not confirmed: units of a few
  seconds may run at unlimited width; longer units need a limited width. To settle: whether "CPU
  availability" means Warden's count of lanes or measured load.
- **`mspdbsrv`:** win32-project's `tools/build.py` drops Drover's variable and has to pass it
  through, in its own session (`topics/mspdbsrv.md`).
- **The other cuts, none chosen:** process starts as grants; desktops.
- **Findings that argue against a decision of the owner's** are in `topics/cdr-summary.md`. None
  is to be acted on without the owner's word.
- **Not chosen:** Warden's final language; how Drover is installed so that
  every session finds it (today: the repository as a submodule at a tag); which ninja each
  project builds with. **Every figure in design-server section 4 is the designer's guess** but
  the budget and the allowance, which are the owner's.
