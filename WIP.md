# Test resources: sharing one machine between test suites

## The problem

Several projects on this machine have test suites and builds, written in Python, Node.js and others.
Each behaves as if it had all the cores to itself. That is true only while it is the only one
running, and with four to six sessions working at once it rarely is. The machine has 8 cores and 16
logical processors and 63 GB of memory; WSL 2 (Ubuntu 24.04, 8 GB, no processor cap) runs on it too.

The owner's words: "my UX as a developer is really suffering from runaway resource use, or - just
as often - from long serial test suites."

This repository holds the answer to that: a machine-wide server that hands out processors and
locks, a shared runner, and the specification projects write against. **This file says how
things are and what is open. How they came to be is in `git log`; the owner's decisions that
stand are in `topics/owner-decisions.md`.** No file read on every resume keeps progress notes
of finished work (the owner, 2026-12-09).

## The projects in scope

| Project | Notes |
|---|---|
| `<project>` | the docs site: batch gates, the add-in and IDE lanes; tools in Node.js. Being ported to Lanes (the owner, 2026-12-13); its Lanes is a plain clone at a tag in `modules/Warden`, since the repository is public. Its screenshot runner, one Node process that runs about 100 IDE jobs, is what `slots` in Node, `leave`, `stop` and `--echo json` were made for; whether it uses them yet is its session's to say |
| `<project>\.claude\wsl-project` | a separate repository: the PE loader for Linux, its batch checks, tests in Python with ctypes, on Windows and in WSL. Under Lanes. Its worktree `.claude\wsl-project-tbLaunch` (branch `tbLaunch`) holds tblaunch, whose job files declare the two shared services |
| `<project>` | a native Windows IDE and compiler in C: MSVC and ninja, tests under a Python runner |
| `<project>` | a misnomer: the project is about DSL; TypeScript and vitest. Under Lanes, vitest under `follows` |
| `<project>` | a Win32 application in C: CMake, ninja and MSVC, tests in Python |
| `<project>` | a small vitest project in maintenance |

`O:` is a `subst` of `D:\OCP`. Each project's own instructions (its `CLAUDE.md`, `WIP.md`,
`RESUME.md`) bind any work done in it, the rules for running its tests included, and say where it
stands. Read them before running anything there. `topics/inventory-synthesis.md` compares them.
**The Grep tool does not look into hidden folders such as `.claude`,** where wsl-project lives.

## The system in one page

- **Lanes** is the system. A lane is one logical processor's worth of work; the budget is 12 of 16.
- **Warden** is the server (`python/warden/`): one per user, on Windows, reached over the named
  pipe `\\.\pipe\warden.<user>`, started in the background by the first run that finds none. It
  decides when each unit may start, grants named resources with that decision, starts shared
  services, and owns the jobs' temporary directories. Its budget covers WSL too.
- **Drover** is the shared runner (`python/drover/`, standard library only, with
  `python/lanebase/`, which Drover and Warden both import): one per job,
  started by the session with `python -m drover run JOBFILE`. It keeps the job's queue, offers
  Warden the units that are ready, and starts each on Warden's `go`. If Warden is lost it ends its
  processes and exits with code 3. `--alone` runs with no Warden and `--width N` takes a block of
  exactly N lanes; **both are for special circumstances only**, never for a routine run. Inside,
  `Runner` (`drover/run.py`) asks `Runner.way` how units may start: `Session`
  (`drover/session.py`, the talk with Warden) or `Alone` (`drover/alone.py`), one interface.
- **Whoever started a run may stop it:** a line `stop` on Drover's standard input starts nothing
  more and lets what runs finish, a second ends the job at once; exit code 5 (`spec/job-file.md`
  section 10, which lists every exit code). **`--echo`** says the processes' output as it comes,
  `--echo json` all of the run as JSON lines (section 11). **`"leave": n`** on a Droverish
  process: when Drover ends it, its standard input is closed first and its tree ended n seconds
  later; what its units held stays held until then (section 6h).
- **A job file** lists processes. A process lists its units on standard output and runs the one
  Drover names on its standard input, in lines prefixed `@drover ` (the interface is named
  Droverish). A plain command is one unit. A job file names its own subsets (`sets`).
- **Sharing:** one order for every free lane, in `python/warden/dispatch.py`, which the simulator
  in `sim/` runs too. **Where the design text and `dispatch.py` differ, the code is what was
  tried.**
- **Resources** are held for a unit, a process or the job. A job holds its checkout, or a named
  resource, exclusively or shared for its whole run (`mode`).
- **A cycle of jobs** that each hold for their whole run what another's units wait for: Drover
  says `stuck`, and Warden refuses the units on offer of the job whose `stuck` came last; that job
  ends with exit code 1, and the others go on.
- **Limits:** CPU time and wall time per unit and per job (CPU on Windows only), and a wait
  limit: a job that waits with nothing of its own running is ended after `limits.wait`
  seconds, 30 minutes if it names none, never if it says `null`; exit code 4. The default leaves
  out a wait for lanes alone and a wait between `timing` work and system load; a limit the job
  file names covers every wait.
- **Silence:** a client whose messages stand unread 60 s is shown as not reading, and after 60 s
  more its connection is closed. Drover pings Warden every 5 s and ends its job, exit code 3,
  after 5 minutes without a word. A Drover that has pinged and then says nothing is ended by
  Warden after `silence` seconds (300 by default). Each step of a Drover's ending has 15 s, under
  its own watchdog.
- **Builds:** a ninja build (`"tool": "ninja"`, ninja 1.13 or later; Visual Studio 18's is
  1.13.2) has Drover as its jobserver, each lane past its first a token. A plain process with
  `"follows": true` is told its width as the lanes change (`spec/job-file.md` section 6c;
  `node/drover.mjs`, `follow()`). Drover keeps a job's builds even between them, and Warden counts
  them together against the job's share (`topics/following-width.md`).
- **A service** is a process a job relies on that outlives the job's own processes and may be
  shared between jobs (`spec/job-file.md` section 6b; `topics/services.md`). Warden starts it in a
  job object of its own and keeps it `hold` seconds after the last job. **Its standard input is a
  pipe that Warden keeps open while it is wanted, and closes to ask it to leave;** it then has
  10 s before its tree is ended. A service may hold lanes (`lanes`, `busy`, a process's `uses`).
- **System load:** a job that asks for the resource `system-load` has every job share the logical
  processors and two, and Warden keeps the idle lanes busy with spinners
  (`topics/system-load.md`).
- **A backstop** (`"backstop": n`) claims n lanes beside a process's own and leaves them idle
  (`topics/backstop.md`). **Priority** `batch` or `timing` for a job, a process or a unit;
  Warden holds `timing` lanes to a quarter of the logical processors (`topics/priority.md`).
- **An `mspdbsrv.exe` of the job's own:** Drover sets `_MSPDBSRV_ENDPOINT_` for every Windows
  process, so MSVC's `cl /FS` shares no server with another job (`topics/mspdbsrv.md`).
- **A monitor** shows Warden's state: `drover status --watch`, and Lookout, the window
  (`lookout/`). It asks once and is sent the changes in batches; a monitor is no job
  (`spec/monitor.md`; `topics/monitor-api.md`). Warden keeps a **history**: two hours in memory
  and, with a settings file, 30 days on disk (`%LOCALAPPDATA%\Lanes\history.db`), and each unit's
  **expected time** from its last ten passing runs that the machine did not sleep through; nothing in dispatch reads either, but a
  job is sent its units' times for the order of its offers (`topics/history-store.md`).
- **Order within a job:** longest chain first, by Warden's times, else `expect`; each offer
  carries its chain and Warden takes a job's longest first (`topics/chain-order.md`).
- **The contract** for projects is `spec/` (`job-file.md`, `droverish.md`, `shared-services.md`,
  `monitor.md` for a monitor, and in `README.md` the table "What works" and the versioning
  rules). Where `spec/` and `topics/` differ, `spec/` is right. The design is in
  `topics/design-server.md`, `design-runner.md` and `design-protocol.md`, approved by the owner;
  each section begins with "As built".

## Where things stand

- **The spec is at version 0.20; the newest release is `spec-0.20.0`.** `spec/README.md` says
  which release of Warden each feature needs. `main` has work committed since, in no release:
  `git log spec-0.20.0..` lists it. The Warden on this machine is 0.20.0.
- **Work in hand: the review of release 0.17.2** (`topics/review-0.17.2.md`; its head says what is
  mended and what is left). Section 5, the factoring, is done: stages 1 to 4 and most of 5
  are in release 0.17.5, 5's last step in 0.18.0, LO-6 and stages 7b to 7d in 0.18.1, and
  stage 6 (the owner, 2026-12-13: "A, Alone first": `drover/alone.py`, `drover/session.py`
  and one interface for both, `Runner.way`) in release 0.18.4. Section 5 of the review has a
  table of the stages. **Next in the review: sections 6 and 7** (none of either begun; the
  review's own order puts the documents and the release check first). Which is the owner's to
  choose. Left for later: DI-11, DI-14, LO-8 (a change in Warden's `watch.py`, for a release
  that restarts Warden anyway).
- **What the docs project asked for is done** (the owner, 2026-12-13, all taken;
  `topics/owner-decisions.md`, "Projects and other sessions"), but one piece. In release
  0.18.4: `node/drover.mjs` runs several units at once (`slots`), with a unit's output in its
  `log` lines, its CPU time as it gives it, progress and a graceful end (`node/README.md`). In
  release 0.19.0, version 0.19 of the text: `leave` (`spec/job-file.md` section 6h), the stop on
  request (section 10), `--echo` and `--echo json` (section 11). **In release 0.20.0**,
  version 0.20 of the text (the owner, 2026-12-13: "Commit with release"; four choices in
  `topics/owner-decisions.md`): `drover stop JOB [--now]` through Warden, which passes the stop
  to that job's Drover; it stops as for a `stop` line and tells Warden, and `status` shows the
  job as stopping. The machine's Warden was restarted at that release (the owner, 2026-12-13:
  "Restart when safe"). In the same release, what a process prints as it leaves at
  the job's end is kept in its log and echoed (<session>'s wish). **Release 0.19.1** (the
  owner, 2026-12-13: "Patch 0.19.1 now") mends <session>'s report: Drover's output to a pipe
  was buffered in blocks, so `--echo` came late and a `stop` written on seeing a line came
  after the job's end; each line now goes out as it is printed. <session> was told of 0.19.1;
  its moving to that tag is its owner's word.
- **The order within a job by chain length** (the owner, 2026-12-13, five choices;
  `topics/chain-order.md`): in release 0.18.1.
- **A port for each copy of a process, for vitest-project** (the owner, 2026-12-13: "Yes, before chain
  order"; `topics/ports.md`): `"port": true`, version 0.18 of the text, in release 0.18.0.
- **A Warden that starts fills its memory from its store** with the two hours before, for every
  monitor, and carries on the store's job numbers (the owner, 2026-12-13; `spec/monitor.md`
  sections 8c and 8d); Lookout's strip asks without `earlier`. In release 0.18.1.
- **What Warden says a job waits for** is a resource only while that is in the way of a unit on
  offer, and lanes otherwise.
- **To look at once they have been used for some days:** whether vitest-project's perf figures scatter
  less with its backstop (`python topics/perf-records.py 2026-12-11`; `topics/backstop.md` section
  1 has the figures before); whether a job with a backstop waits long for its lanes; whether
  anyone uses `timing`; that `status` shows no trouble with the history, the size of
  `history.db` (up to about 360 MB for 30 days is expected), and the size of `times` in the state
  of a large job.
- **The Warden on this machine and the projects' pins:** `bin\drover.cmd status` gives Warden's
  release, process, budget and jobs. A project's pin: `.git\modules\modules\Warden\HEAD` in a main
  checkout, `git -C <worktree>\modules\Warden rev-parse HEAD` in a worktree (`describe --tags`
  names the release). Moving a pin is the owner's word in that project's session.
- **The docs project is being ported to Lanes** (the owner, 2026-12-13): its session
  (`<session>`) is told of releases and asked to hold for a restart, as the others are. Its
  Lanes is a plain clone at a tag in `modules/Warden`, not a submodule.
- **A plain run (`bin\tests.cmd --plain`) passed on 2026-12-13** after the bootstrap moved to
  `spec-0.17.3`; it is due again only when `bootstrap.txt` or the tests' jobs change.

### The session's choices, not yet put to the owner

Each is as built, and proposed until the owner has read it.

- The stalls (section 2): a granted block is not held to "timing goes first"; a shared header
  hold still waits for any unit on offer that asks for a place in the name; `held_up` is kept and
  only the `several` stop looks at what is there; the cycle check counts a `timing` unit's wait
  for the load and a load request that `timing` work keeps out.
- Section 1: a fault in Drover is exit 2 and no code of its own; one `--only` pattern of several
  that fits nothing is a warning only; a process's output may stay open `HELD_OPEN` (1 s) after
  its exit, counted only while the reader waits on the pipe; a unit's `after` waits also for a
  namespace's process that has not started; a copy Drover ended is no RU8 error.
- Section 3: a message that is wrong ends its connection (the job then sees a lost Warden, exit
  3), and a bad `hello` is answered `no`; a root without the mark is still emptied if it holds
  nothing but `J-...` and `.gone-...`; a second instance's log is `<name>.2.log`; the stop command
  is ended with its service; a fault in `state()`'s numbering or expected times leaves that
  figure out.
- Section 4, Lookout: 10 s for an answer, 30 s before a refusal is asked again, a shorter view
  under three quarters of the refused one's span; pings to an open watch only; `!` as the mark,
  and `stuck` counted as trouble; the generated comparison written into `build/` at each run, a
  step of Lookout's job that runs Python. The window was not looked at by eye.
- Section 5, stage 5: `ERR_WAIT` of 1 s, the most a `done` waits for standard error; a child
  that holds standard error after its process exited is ended after `HELD_OPEN`, as one that
  holds standard output; a line of standard error that does not end is taken at the next line
  end or the pipe's end; standard error read through a named pipe of Drover's own. Step 3 (RU5): only `python` is
  looked for on the `PATH` (not `python3` or `pythonw`); every Windows process gets it, not only
  a batch file; the alias is run once in a run to learn its interpreter.
- The tests' jobs (2026-12-13): the plain run is `sensitive` (normal priority), as the bare run
  was; a `--tree` run keeps no times; `--sim` and `--node` take no lock on the checkout.
- Ports: `topics/ports.md` section 2.
- The awake clock (2026-12-13): a gap of 10 s, looked for four times a second (its thread
  time critical is the owner's); the step that finds a gap counts nothing; a step back counts
  nothing; Warden's monitors' pacing, Drover's ending watchdog, the Droverish library's
  `progress` and the store's retry stay on `time.monotonic`; Drover's and Warden's
  `CLOCK_GAP` checks are kept.
- Stage 6 (2026-12-13): the names `Alone`, `Session`, `Runner.way` and the interface's
  (`begin`, `over`, `build_started`, `waits_for`, `next_ping`, `wind_up`, `end`, `refused`,
  `bears_late`); `Alone` made for every run; two changes of order (a run alone sets no
  "taking leave of Warden" step; a refused job under Warden closes its connection before it
  says why).
- The Node module (release 0.18.4): with one unit at a time `unit.log` prints its text;
  `SPEC` is 0.4 even without slots; the CPU figure read each second, rounded to 3 places in
  `progress` and 6 in `done`.
- `leave`: refused on a plain process; not applied after a normal close that runs out
  (`EXIT_WALL`) or to a copy that has exited and whose output is held open; the warning "did not
  leave within N s"; at the job's end every process leaves at once, under one watchdog step.
- The stop: `stop` matched without regard to case or spaces, other lines ignored silently; no
  further try for a unit that fails during a graceful stop; a process not started is listed
  blocked, "the job was stopped"; Drover's standard input read as a copy of its descriptor with
  `os.read`, never closed.
- `drover stop` through Warden: the messages `stop` (`job`, `now`), `passed`, `stopping`
  (`now`) and `hello`'s `stop`; Warden refuses a job whose connection is lost and one whose
  Drover's `hello` did not say `stop`; a stop before the job began ends it, exit code 5; a stop
  at once is said to Warden once; the command's exit codes 0, 1 and 3; a `stop` line's
  message now says "a second stop ends the job at once"; the number 0.20.0, read from the
  owner's "Commit with release"; the monitor's version `"0.20"` in `status --watch`, and
  Lookout left asking for `"0.17"` (it draws nothing of `stopping`).
- What a process prints as it leaves at the job's end (the owner: "Feel free to entertain
  tbdocs' request"): kept in its log and echoed with its process's tag, never with a unit's; a
  line of Droverish then not taken; its output read until it ends, at most `HELD_OPEN` after
  its exit; the sentence in `spec/job-file.md` section 6h and the README's row, "since release
  0.20.0".
- `--echo`: the tags `[p/unit]` and `[process]`; the event `again` and the member `again` in
  `done`; `end` always sent; a bare `--echo` goes after the job file.
- Not read by the owner: the sentences added to `spec/job-file.md` sections 2a, 5, 6, 6f, 7 and 9,
  `spec/droverish.md` sections 2, 3 and 4, and `spec/monitor.md` sections 2 and 8d; and all
  of version 0.19's text: `spec/job-file.md` sections 6h, 10 and 11 and the lines on `leave` in
  sections 2 and 5, `spec/droverish.md` sections 4, 4a and 5 on `leave` and Node's CPU time,
  `spec/README.md`'s rows and versions paragraph, and `node/README.md`'s "Several units at
  once"; and version 0.20's: the bullet "From any terminal" in `spec/job-file.md` section 10,
  `stopping` in `spec/monitor.md` section 4a and its head, `spec/README.md`'s row and its
  paragraph on version 0.20, and the lines in `python/README.md`.

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then carry on with the review** (the owner, 2026-12-11: go on with the fixes), in the order
   of `topics/review-0.17.2.md`; section 5 is done, and which of sections 6 and 7 comes next is
   the owner's to say. Each mend has a test that fails on the code before (run it on a
   copy, as under Tests). Ask before anything the review does not settle. Other work is started
   only at the owner's word. For work on Lookout, Warden's messages or the history, read
   `topics/lookout.md` (sections 3, 9 and 10), `topics/monitor-api.md` (sections 3, 4a and 9),
   `topics/history-store.md` (section 8) and `spec/monitor.md`.

### Open, none of it ordered

- **Lookout and the history, not built:** looking back, the budget's line, the job table and the
  queue show the present; a build's lane-seconds, the lanes in use at a unit's start and a job's
  own row are in the file and given by no request; an expected time from a build's lane-seconds;
  a better figure for a job's end (`topics/history-store.md` section 5). Seen, not looked into:
  units of 10 ms go at 70 a second under Warden on a quiet machine, and at 13 a second on a full
  one.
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
- **Which Warden a machine gets:** a run from an older pin still goes under whatever is there; a
  busy older Warden stays; only the release is compared, so a Warden started from this checkout
  between releases says the older release (`topics/which-warden.md`).
- **A child of a `python` process:** the Python install manager's `python` puts the interpreter
  in a job with `SILENT_BREAKAWAY_OK`, so what it starts leaves every job, Warden's and Drover's
  too. A unit started as `python` is started as its interpreter, and a Windows process's `PATH`
  has the interpreter's folder before the alias; the alias by its full path, `py` and a service
  Warden starts still leave (`topics/llvm-cache.md` section 8h).
- **The even share between builds** (`topics/following-width.md`): between several jobs that
  each have a build, each is lowered by all that the machine is above its budget; nothing checks
  what a process that follows says against the CPU time it uses.
- **Tests that depend on timing:** the ninja build tests (`topics/ninja-build-flake.md`);
  `test_warden.ServiceLanes.test_three_jobs_use_one_service_and_its_lanes_count_once` and
  `test_two_jobs_that_say_different_lanes_for_one_version_keep_the_first_ones` each failed once
  in an overloaded full run. **The owner: good enough for now; another failure of either is the
  signal to look,** so tell the owner of one, with its kept output. If a `ResourceWarning` comes
  back in the `Services` tests, run with `-v` and `-X tracemalloc=12`. A ninja one,
  `test_warden.ServiceLanes.test_beside_the_real_ninja_a_unit_of_a_service_that_says_wait_still_starts`,
  failed once on 2026-12-13 (6.2 s against 5) in a full run that took 208 s; it passed alone
  and in every run since, and the owner was told (`bootstrap\runs\20261213-213520-16988`).
- **The simulator's Drover is quicker than the real one:** it offers in the same instant as it
  says `done` or `hello`; the real one sends two messages, and Warden makes a pass between them
  (`topics/cdr-summary.md`, "Found by repeated runs (2026-12-08)").
- **CPU limits:** not inside WSL; no default limits from Warden; no limit from history.
- **vitest-project's wishes, recorded only:** a CPU limit set by the caller for one run; the lanes in use
  when a unit was released; history keyed by what changes a unit's work. Its wish of an echo
  of a passing process's output is near `--echo` (release 0.19.0), which echoes every line live,
  not a passing unit's after the fact.
- **The owner's rule for short units,** as relayed by vitest-project and not confirmed: units of a few
  seconds may run at unlimited width; longer units need a limited width. To settle: whether "CPU
  availability" means Warden's count of lanes or measured load.
- **`mspdbsrv`:** win32-project's `tools/build.py` drops Drover's variable and has to pass it
  through, in its own session (`topics/mspdbsrv.md`).
- **The other cuts, none chosen:** a Warden that can be restarted under running jobs; process
  starts as grants; desktops.
- **Findings that argue against a decision of the owner's** are in `topics/cdr-summary.md`. None
  is to be acted on without the owner's word.

## The Warden that is running

It runs outside the Claude app, so it stays up when the app closes.

- **It is started at logon** (the owner's choice) by the file `lanes-warden.cmd` in the owner's
  Startup folder (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`), whose one line is
  `@call <checkout>\bin\warden.cmd --background`. It starts what this checkout holds
  at that moment. The file is the owner's setting, outside this repository.
- **With none listening, the first routine run starts one,** from that run's own checkout. **A
  run that finds an older Warden with nothing under it replaces it** with its own checkout's, on
  the usual pipe only (`topics/which-warden.md`).

| | |
|---|---|
| What is going on | `bin\drover.cmd status`, or `status --watch`; `status --json` for a program |
| Settings | `%LOCALAPPDATA%\Lanes\warden.json`: `budget` (12), `grace` (30), `temp` (`C:\lt`), `silence` (300 if not named), `history` (30 days if not named). Read at start and on `bin\warden.cmd --reload` |
| Log | `%LOCALAPPDATA%\Lanes\warden.log`. Look for `CRASHED` (Warden ended) and `FAULT` (one job's connection was ended) |
| Services' output | `%LOCALAPPDATA%\Lanes\services\<name>.log`; a second instance of one name at once writes `<name>.2.log` |
| Temporary folders | `C:\lt\`, emptied when Warden starts, if it has the file `.lanes-warden-root` or nothing but `J-...` and `.gone-...`; nothing else may use it. On `C:` because wsl-project's goldens need `TEMP` there |
| Start, stop | `bin\warden.cmd --background`, `--stop`, `--abort`. **`--stop` lets the jobs under it finish, takes no new job, and exits when the last has gone.** **`--abort` ends Warden and every job under it at once** |

- **A change in `python/warden/` or `python/lanebase/` reaches the running Warden only by a
  release and a stop and a start,** each at the owner's word. A change in `python/drover/` needs
  nothing; one in `lanebase` reaches every Drover started from this checkout at once.
- **How a restart is done,** at the owner's word only: ask the project sessions that use Lanes
  (`ListAgents` has their names) to let their jobs finish, start none and say so; check `status`
  for zero jobs; then `bin\warden.cmd --stop` and `bin\warden.cmd --background` from this
  checkout; check `status` for the release; and tell those sessions it is up. `--stop` refuses a
  new job and ends none, so with zero jobs in `status` the stop need not wait for their answers.
- **The settings are the owner's:** change them only at the owner's word. A session can read
  `%LOCALAPPDATA%\Lanes` and cannot write it directly, because the Claude app is a Windows Store
  app and a write from inside it lands in the app's own copy. To change the settings, start a
  process outside the app through WMI and then reload. In PowerShell (not Git Bash, which eats
  backslashes in pipe names and paths):

  ```
  $cmd = 'cmd.exe /c "(echo {"budget": 12, "grace": 30, "temp": "C:\\lt"})> "%LOCALAPPDATA%\Lanes\warden.json""'
  Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cmd}
  <checkout>\bin\warden.cmd --reload
  ```
- **Tests and trials never touch it.** They run a Warden on a pipe of their own (`--pipe`, or
  `WARDEN_PIPE`), which uses no settings file and keeps no history; `--history FILE` gives a trial one.

### A trial with a Warden of its own

For anything that is to be tried on real programs without the machine's Warden. In PowerShell:

```
<checkout>\bin\warden.cmd --pipe '\\.\pipe\warden.trial-NAME' --background --budget 2 --temp "$env:TEMP\NAME-wt"
$env:WARDEN_PIPE = '\\.\pipe\warden.trial-NAME'
<checkout>\bin\drover.cmd run JOBFILE     # output to a file, as for the tests
<checkout>\bin\warden.cmd --pipe '\\.\pipe\warden.trial-NAME' --stop
```

- It runs outside the app, from this checkout's code. Its log is the temporary root's name with
  `.log` added, and a service's output is in the folder of that name with `.services` added.
- Stop it when the trial is over, and check that no process and no pipe of the trial is left.
- **A trial that puts something on a machine-wide name** (the cache server's pipe) is seen by
  every other session's runs. Check that the machine is quiet just before it starts, not
  minutes before, and wait if it is not; whether to run beside another project's job is the
  owner's to say. End by its pid only what the trial itself started.

## Tests

- **Every run of the tests keeps its full output in a file** (the owner: "Let's ensure we
  won't run builds without keeping the full output. It can waste quite a bit of time."). Send
  both streams to a file in the scratchpad or `%TEMP%`, one file for each run, and read the end
  of the file afterwards; never pipe a run through `tail` or `Select-Object -Last`. A failure
  that comes once in ten runs is otherwise lost.
- **Every run of a test goes through a job file** (the owner, 2026-12-13), and `bin\tests.cmd`
  starts each, under the Drover of the release in `python/tests/bootstrap.txt` and not this
  checkout's (`topics/bootstrap.md`). No `python -m unittest` and no `npm test` by hand.
- **`bin\tests.cmd` runs the Python tests as a job of Lanes**, each test
  a unit.
  It takes one to fifteen minutes, by how full the machine is, keeps its whole output in
  `bootstrap/runs/`, fails a test that gives a `ResourceWarning`, and goes by the tests' own notes
  and not by Drover's word alone. `--only "tests/test_drover.JobFile.*"` runs a part. For daily
  work.
- **Before a release, two runs of `bin\tests.cmd` in a row, both clean** (the owner, 2026-12-11),
  and the plain run when `bootstrap.txt` or the tests' job changed since it was last done.
- **The plain run:** `bin\tests.cmd --plain`, about eleven minutes: every test in one process,
  by unittest's own search, as by hand, run alone (`python/tests/plain.job.json`). One
  test starts WSL and runs only with `DROVER_TEST_WSL=1`; some need a ninja of 1.13 or later and
  find Visual Studio 18's by themselves; three start a Warden outside the app through WMI and end
  it. One class or test is `bin\tests.cmd --only "tests/test_warden.Services.*"`.
- **With `-W always::ResourceWarning` a full run gives no warning; keep it so.** Count the
  warnings in the kept output (`ResourceWarning`) before saying that a run passed, and before
  a commit or a tag that rests on it: never chain the commit to the run.
- **Nothing is run beside a plain full run of the tests.** `bin\tests.cmd` is a job like any other,
  and shares the lanes.
- **No source file is swapped under a running suite:** the tests start processes that import
  the code from disk. To show a test failing on the code before, run it on a copy: `git
  archive HEAD python | tar -x -C <scratch>`, copy the new test file over, and run
  `bin\tests.cmd --tree <scratch> --only "tests/..."` from this checkout.
- `bin\tests.cmd --sim` (`sim/sim.job.json`): `test_random` (random schedules through
  `dispatch.py`; `LANES_RANDOM=N` runs N in each mix) and `test_scenarios` (the reviewers'
  scenarios). A new scenario is shown to fail on the old dispatcher before it is kept.
- `bin\tests.cmd --node` (`node/node.job.json`).
- A job of one process or a few (`--sim`, `--node`, `--plain`) passes when Drover says so and each
  process's own output, kept in its log, says its tests passed and names no `ResourceWarning`.
- `bin\drover.cmd run lookout\lookout.job.json` builds Lookout and runs its tests: the tests, the
  same under the address sanitizer, the pipe's tests, and generated batches compared with the
  Python monitor (a step that runs `python`). It runs under the machine's Warden like any other
  and so may replace an idle older one with this checkout's: use a trial Warden (`WARDEN_PIPE`)
  unless that is wanted. A window that is open does not stop a build, if `bin\lookout.cmd`
  started it. `lookout/tests/record.py` records a Warden of its own anew, for its tests.
- To test a change of the budget under a job inside a test, give the test's Server a settings
  file (`server.settings_path`) and send `{"t": "reload"}`.
- The projects' jobs may fill the lanes while the tests run. The tests' own Wardens do not
  see them, so a test that depends on timing can fail under that load. **A test that fails
  only in a full run is looked into before it is called a timing test:** one such was a
  fault in Drover, found by reading what the job had said.
- The `SystemLoad` tests set the raised count to four, and start real spinners. **While any
  project holds `system-load`, they cannot pass:** every lane is busy by design. Look at `status`
  first, and wait until the load has been let go for some minutes; the owner chose to wait and
  not to ask the project to pause.

## Releases

- **Each version of the text adds fields and takes nothing away.** A new field is a new `minor`,
  a fix or a change of wording a new `patch` (`spec/README.md`, "Versions", has what each version
  added). A job file says the version of the newest field it uses.
- **The owner names each release** ("Commit and tag 0.9.4"). That word covers the commit, the
  tag and telling the project sessions that use Lanes. It does not cover a restart of Warden, and
  it does not approve the session's choices, which are listed and put to the owner.
- **A fix that changes nothing a project can see** may be committed with no release, if the
  owner says so; the projects get it when they next move their pin.
- **How a release is made,** what it touches and in which order: `topics/releasing.md`.

## What a session should know

- **Not built:** any use of a unit's recorded time but showing it and the order of a job's
  offers; CPU time and CPU limits
  inside WSL, Warden's default limits and the limit from history; desktops; process
  starts as grants; a Warden restarted under running jobs; Warden's raised priority; the cycle check for what a
  process holds; pause; `--rerun`; the vitest plug-in; the `node --test` layer; a measure of a unit's CPU time by the Node module (the unit gives it);
  containment inside WSL (a Linux process that left its session survives its
  `wsl.exe`); a service for a WSL process; a ninja jobserver inside WSL (Ubuntu's ninja is
  1.11.1); any use by Drover of what `welcome` says about a shared service that differs; any
  look by Warden for a server it did not start; `{ "shared": name }` in a job file (a job file
  copies a shared service's declaration whole, `spec/shared-services.md`).
- **Reserved names, not to be used:** `judge` and `cases` in the job file; `runs`, `fresh`,
  `group` and `measure` on a unit; the `ready` line. The checker refuses or ignores them.
- **Known limits of what is built:**
  - a block of lanes that waits stops every other job's new starts; its own job is ended at
    its wait limit only if its job file names one (a wait for lanes is left out of the default);
  - a granted block that waits for a job's hold for its run, while that job waits for the
    block's lanes, is ended only by its wait limit (30 minutes by default; every wait of a job
    that has its block counts). **For the future, the owner's word:** the cycle check counting
    a block's lanes, so that such a pair is found at once (`topics/review-0.17.2.md`, DI-8b);
  - a holder that hangs with no wall limit keeps a job that waits for its lanes waiting until
    someone looks at `status`;
  - the time before Warden's `waiting` message, a wait with no unit ready and the wait for
    `welcome` (but one for system load) all count toward the default 30 minutes;
  - a job that declares a service differently waits while jobs use the other one;
  - a service that neither reads its standard input nor has a `stop` command lingers 10 s
    after its hold-on time, and a job that waits for another declaration of it waits that
    much longer;
  - a service run as `python` on this machine has what its interpreter starts outside
    Warden's job; a service's own program has to hold such a child in a job of its own, as the
    cache holder does;
  - a service's own CPU is counted by no lane unless it says `lanes`;
  - system load loads processors only, and every job runs on the raised lanes while one
    job holds it; a job that holds it and hangs keeps them raised until someone looks at
    `status`;
  - a run under Warden and a run alone do not see each other's named resources, and a run alone
    holds a shared request exclusively;
  - a stop of Warden cannot be taken back;
  - two job files in different folders that leave out a service's `cwd` differ in it;
  - a wide unit beside long units still does not start; ide-project's suite cannot be wrapped whole
    (15 threads, no width argument, a budget of 12);
  - a ninja build whose unit is granted the last free lane starts with no token; those
    granted later lie unseen until an edge of the build ends;
  - a process that `follows` is believed: one that uses more lanes than it says is not caught.
    A wrapper that gives it another standard input, or keeps its standard output, loses the
    lines, and it then stays at its least width, with a warning;
  - with vitest under `follows`, the forks that wait for a lane have already started, and their
    start is CPU that no lane counts (not measured).
- **Ninja:** a build that runs two or more edges at once without having printed `ninja:
  Jobserver mode detected` is ended, with exit code 2. ide-project and win32-project build with ninja
  1.12.1, and win32-project's `tools/build.py` drops what Drover sets; until they change, such a
  build is a plain process with a `width`. ide-project fits as one process with slots
  (`topics/fit-ide-project-flag.md`).
- **Not chosen:** Warden's final language and its history store; how Drover is installed so that
  every session finds it (today: the repository as a submodule at a tag); which ninja each
  project builds with. **Every figure in design-server section 4 is the designer's guess** but
  the budget and the allowance, which are the owner's.
- **The shared services** (`spec/shared-services.md`, `topics/shared-services.md`) are defined
  here once, in `services/<name>/`; a job file copies the declaration, and the shared `version`
  makes the copies one service (`services/hashes.json` and `test_shared_services` hold a changed
  definition to a new `version`). Two: `tbbroker`, and `llvm-cache`, a holder for twinBASIC's
  LLVM cache server. **Two cache servers must never be on one pipe,** so the service is a holder
  that uses the server that is there or starts one. The server is the compiler, on its own
  threads, so the service says `"lanes": 4, "busy": "start"` and each build's process says
  `"uses": ["llvm-cache"]` (`topics/llvm-cache.md`). Only tblaunch's job files declare them.
- **Other sessions write to this one,** and it to them, with the SendMessage tool. `ListAgents`
  gives the names in force; they carry the project's name and a number. The sessions of the
  projects that use Lanes are told of releases and asked to hold for a restart; the docs
  session is not, until the owner says it uses Lanes. The number changes when the owner clears a
  session, and a name may also pass to a new session with none of the old one's messages. When
  two sessions carry one project's name, ask the owner which is the one to tell. A sent message
  is in the session's inbox, not read, and is often not answered. Write each message to stand on
  its own. What they report is their account, not a checked fact, and a tag, a setting or a
  restart they ask for still needs the owner's word here. This session answers their questions
  and tells them of releases; it starts and coordinates no port. The Warden on this machine is
  theirs too.
- **Their messages, and the owner's answers, can arrive in the middle of other work.** When what
  an approval covers is not certain, say how it was read and ask about the rest.
- **Traps for a session:**
  - **A session starts no bare process to load the machine** (the owner). Load, when a
    trial needs it, is a job of many units that each spin a processor for about ten
    seconds, run under Warden. Drover's processes run below normal priority, so busy
    processes at normal priority starve every job: a 2 s job took 100 s.
  - **A step the owner has held is not let go by a general word** such as "continue". Ask
    what is meant, and wait for a word that names the step.
  - A check that the machine is quiet goes stale in seconds.
  - A loop that waits for a line in a log matches the same line of an earlier run, if it reads
    more than the lines written since it began.
  - A test that forces a fault has to be shown to fail on the code before: such tests have
    passed there by mistake.
  - Git Bash turns `\\.\pipe\x` into something else, and a Python script in a here-document can
    lose a backslash at a line's end and has every doubled backslash halved, in a quoted
    here-document too. Give pipe names in PowerShell; write a script that edits files with
    the Write tool into the scratchpad, and run it. A file with CRLF line ends
    (`topics/owner-decisions.md`, `run.py`) keeps them only if the script writes them;
    `git ls-files --eol` shows what a file has.
  - PowerShell 5.1 splits a here-string's text at its double quotes when it is passed to a
    native program: give `git commit` its message with `-F FILE`.
  - That file must not begin with a byte-order mark, or git keeps it in the message.
    PowerShell 5.1's `Set-Content -Encoding utf8` writes one, and the Write tool keeps one
    that the file it overwrites had. Write the file new from Git Bash (`printf ... > FILE`), and
    look at the stored message with `git cat-file commit HEAD | od -c`.
  - A job run inside a test's own process has the test's process as its Drover, so Warden never
    sees it exit.
  - `bin\warden.cmd --abort` on the usual pipe ends the owner's jobs.
  - A foreground `python -m warden` started inside a session dies with the app and uses no
    settings file; use `--background`.
  - A Warden that ran inside a test's own process leaves its pipe's name taken in that process;
    a test that needs the old one gone runs it as a process of its own.
  - A session cannot remove a folder at a drive's root, even at the owner's word.
  - A lock a run alone takes is a Windows mutex owned by a thread: a test that holds one for
    "another job" must hold it in another thread.
  - Drover's reading threads close a process's output pipes, and only they: a close from the
    main thread would wait on a read that a process left behind keeps open.
  - `bin\drover.cmd status` piped into `Select-Object -First` exits with 255; the output is
    good. `status --json` comes as lines: join them with `Out-String` before
    `ConvertFrom-Json`, and Warden's state is under `.state`.
  - **`bin\drover.cmd run` from this checkout, on the usual pipe, replaces an idle older
    Warden with this checkout's code,** uncommitted work and all. Build Lookout under a trial
    Warden (`WARDEN_PIPE`) while such work is in hand.
  - A session's environment sets `NoDefaultCurrentDirectoryInExePath`, with which `cmd` does
    not look for a program in the current folder: a job file says `.\\build.cmd`.
  - `sed -i` in Git Bash writes LF line ends into a CRLF file. Edit such a file with the
    Edit tool, which keeps them, or with a script that reads and writes with
    `newline=""`.
  - A test class that inherits from a class of tests runs the parent's tests again: add
    the test to the class whose helpers it needs. A test put in before another must not
    come between that one and the comment above it.
  - A release number in a comment ("since release X") is written before the owner has
    named the release: say so in the report, and correct it if the owner names another.
  - A PowerShell function that returns a list of one hashtable returns the hashtable:
    wrap it in `@( )` where it is used, or `ConvertTo-Json` writes an object.
  - In a job file a brace in `run` is a placeholder: code given with `-c` has to double its
    braces. Put a test's helper in `python/tests/fixtures/`.
  - On Windows a Python child that inherits a pipe its parent is reading stands still at its
    start. Give a child of a process that speaks Droverish no standard input.
  - On Windows closing a descriptor that another thread is reading with `os.read` waits for
    that read: a test that gives Drover a pipe for `stop` closes the write end first (a test
    hung 180 s so, 2026-12-13). And a thread that reads a buffered stream such as `sys.stdin`
    holds its lock, which the interpreter's end may wait for: Drover reads a copy of the
    descriptor with `os.read`.
  - `python -m drover run` reads its own standard input for `stop`: whatever starts it with a
    pipe there should write nothing else it means as a stop.
  - New tests that pass say nothing of the old ones: a line put in above another one switched
    off every named resource, and only the whole suite showed it.
  - A licence key is never looked up, printed, logged or stored (the projects' rule). tblaunch
    reads it by itself.

## How the owner wants this worked

- **Ask, do not assume.** The owner's cardinal rule: "do not assume, ask me instead, and always feel
  free to suggest better/different options as you see fit." Opinions, gripes and pushback are
  wanted.
- **One question at a time** when several are open, each with what is built, what weighs on it,
  its options and a recommendation. The owner answers in a few words, and sometimes against the
  recommendation.
- **Record each decision at once** in `topics/owner-decisions.md`, under its subject, with
  the date, paraphrased where that is clearer and in the owner's words where they carry the
  meaning. A decision that reverses another replaces it. Read the file before changing the
  design.
- **Keep the files read on every resume, and `topics/`, to how things are.** When work is done,
  its account goes into the commit message, not into these files; a file says what is true now
  and what is open. git keeps the history (the owner, 2026-12-12).
- **Say what is yours.** When a wording or a choice was made without the owner seeing it, list it
  as such in the report, and treat it as proposed until the owner has read it. That includes
  where what was built differs from what the owner approved, and a claim of the session's own
  that turned out wrong.
- **Orchestrate.** The session's own model makes the decisions and inferences; reading and trial
  work goes to agents, each on a model fit for its work. Small changes of a few functions the
  session makes itself. Briefs for agents restate each project's own rules, and say that a
  project is read with the reading tools only.
- **Check an agent's or another session's claims before repeating them as fact**, and say which
  were checked.
- **Nothing is run in a project** without the owner's word, and nothing there is edited.
  **Running any project's suite needs the owner's word.** The word names what is run: put the
  command, what it writes and what it risks, and run that and no more.
- **WSL may be started** by work done here.

## Rules for this repository

- Nothing outside this repository, `%TEMP%` and `%LOCALAPPDATA%\Lanes` is written by work done
  here (Warden itself writes its temporary root, `C:\lt`); the projects above are only read,
  unless the owner says otherwise.
- Details go in `topics/`, one subject per file; this file stays an introduction and an index.
- Commits are made at the owner's word, with concise one-line messages. The owner pushes, and the
  session pushes nothing. A tag is made, moved or deleted only at the owner's word.

## Topics

`topics/README.md` is the index. To resume, read `topics/owner-decisions.md`, `spec/README.md` and
the spec files, `python/README.md`, `topics/services.md`, `topics/dispatch-sim.md`, then the three
design files (design-server sections 4, 5, 8 and 12 first).
