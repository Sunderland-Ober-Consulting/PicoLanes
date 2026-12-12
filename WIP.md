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
| `<project>` | the docs site: `build.bat`, `check.bat`, `test.bat`, `examples.bat`, `package-tests.bat`, the add-in and IDE lanes; tools in Node.js. Not ported; it needs `services` |
| `<project>\.claude\wsl-project` | a separate repository: the PE loader for Linux, its batch checks, tests in Python with ctypes, run on Windows and in WSL. **Ported; runs under Warden daily.** Its worktree `.claude\wsl-project-tbLaunch` (branch `tbLaunch`) holds tblaunch and is another project's; **it is being ported to Lanes by the session `<session>`**, and its job files declare the two services |
| `<project>` | a native Windows IDE and compiler in C: MSVC and ninja, tests under a Python runner |
| `<project>` | a misnomer: the project is about DSL; TypeScript and vitest. **Being ported, in phases (its `docs/lanes-arc.md`); its jobs run under Warden**, vitest under `follows` |
| `<project>` | a Win32 application in C: CMake, ninja and MSVC, tests in Python |
| `<project>` | a small vitest project in maintenance |

`O:` is a `subst` of `D:\OCP`. Each project's own instructions (its `CLAUDE.md`, `WIP.md`,
`RESUME.md`) bind any work done in it, the rules for running its tests included. Read them before
running anything there. The inventory is in `topics/project-*.md` and
`topics/inventory-synthesis.md`.

## The system in one page

- **Lanes** is the system. A lane is one logical processor's worth of work; the budget is 12 of 16.
- **Warden** is the server (`python/warden/`): one per user, on Windows, reached over the named
  pipe `\\.\pipe\warden.<user>`, started in the background by the first run that finds none. It
  decides when each unit may start, grants named resources with that decision, starts shared
  services, and owns the jobs' temporary directories. Its budget covers WSL too.
- **Drover** is the shared runner (`python/drover/`, standard library only): one per job,
  started by the session with `python -m drover run JOBFILE`. It keeps the job's queue, offers
  Warden the units that are ready, and starts each on Warden's `go`. If Warden is lost it ends its
  processes and exits with code 3. `--alone` runs with no Warden and `--width N` takes a block of
  exactly N lanes; **both are for special circumstances only**, never for a routine run.
- **A job file** lists processes. A process lists its units on standard output and runs the one
  Drover names on its standard input, in lines prefixed `@drover ` (the interface is named
  Droverish). A plain command is one unit. A job file names its own subsets (`sets`).
- **Sharing:** one order for every free lane, in `python/warden/dispatch.py`, which the simulator
  in `sim/` runs too. **Where the design text and `dispatch.py` differ, the code is what was
  tried.**
- **Resources** are held for a unit, a process or the job. A job holds its checkout, or a named
  resource, exclusively or shared for its whole run (`mode`).
- **A cycle of jobs:** jobs that each hold for their whole run what another's units wait for.
  Drover says `stuck` when for a second nothing of its job has run or could start but by a
  grant, and `unstuck` after; Warden (`dispatch.py`, `cycle`; `server.py`, `_cycle`) finds a
  set of such jobs and refuses the units on offer of the one whose `stuck` came last. Those
  are not run, the job ends with exit code 1, and the others go on. Only a header's `needs`
  count.
- **Limits:** CPU time and wall time per unit and per job (CPU on Windows only), and a wait
  limit: a job that waits with nothing of its own running is ended after `limits.wait`
  seconds, 30 minutes if it names none, never if it says `null`; exit code 4. The default 30
  minutes leave out the time the job waits for lanes alone (as Warden's `waiting` message
  says it) and a wait between `timing` work and system load (`run.py`, `SPARED`); a limit the
  job file names covers every wait.
- **A client that does not read:** each of Warden's connections has a queue and a thread that
  writes it. A client whose message has stood unwritten for 60 s is shown in `status` as not
  reading; after 60 s more its connection is closed and its job is one that lost its
  connection.
- **A silent Warden:** Drover pings every 5 s, says so after 10 s without a word from Warden,
  and ends its job with exit code 3 after 5 minutes of silence. The figures are constants in
  `python/drover/run.py`.
- **A Drover that hangs.** While it ends its job: each step of the ending has 15 s, and a step
  that takes longer has Drover's own watchdog (`run.py`, `Watchdog`) say so on standard error
  and end the process. While it runs: a Drover that has pinged and then sends Warden nothing,
  its connection whole, is shown in `status` after 60 s and ended by Warden (`server.py`,
  `_silence`) after `silence` seconds, 300 unless the settings say otherwise, `null` for never.
- **A ninja build** is a plain process marked `"tool": "ninja"`: Drover is its jobserver, and
  each lane past its first is a token. This needs ninja 1.13; Visual Studio 18's is 1.13.2, at
  `C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe`.
- **A build's first tokens are in the semaphore before ninja starts,** because ninja looks
  there as it starts and then not until an edge ends. Under Warden, Drover offers them with the
  build's unit (`with`), Warden names those it grants in the unit's `go` (`tokens`) and says
  `first_tokens` in `welcome`; Drover refuses a job that has a ninja build under a Warden that
  does not say it (one from before release 0.9.3), with exit code 2. Alone, Drover makes the
  build's process at the end of the pass that started it, after its tokens are put (`run.py`,
  `_bear`). `topics/ninja-build-flake.md`; `design-protocol.md` section 2.
- **A width that follows the lanes** is a plain process with a `width` and `"follows": true`,
  for a tool that is not ninja (`spec/job-file.md` section 6c; `run.py`, `Follower`). It
  starts at its least width. Drover tells it each new width in a line `@drover {"width": n}`
  on its standard input, and it answers `@drover {"held": k, "width": n}`. Its unit holds its
  least lanes; each lane above them is a token, as a ninja build's is, and comes back only at
  the process's own word. One that says it holds more than it was told is ended, exit code 2.
  Under `spare`, a lane it does not hold is asked back only after a quarter of a second
  unheld (`Follower.lasting`, `_settle`). `follow()` in `node/drover.mjs` is the process side
  for Node.js. Warden has no code for it.
- **An even share between a job's builds** (a build is a ninja build or a process that
  follows; `run.py`, `_even`; `spec/job-file.md` section 6c; `topics/following-width.md`).
  Left alone, the build that can take lanes first has every one. So, in Drover: a build
  that uses all it has and goes without for half a second is given what its siblings do not
  use, but for one lane each keeps; then the largest is asked for one lane at a time while it
  has two or more above it. Whole lanes are counted. The job's units still come first. A
  process that for under a quarter of a second holds less than it was told still counts as
  using all it has (`_dips`, `DIP`): a pool of workers says `held` at each worker's end. A
  ninja build that has been quiet for half a second has its semaphore looked into when a
  sibling goes without: the tokens it passed over go to the sibling, but for one (`_look`,
  `_lies`).
- **In Warden, a job's builds are counted together** (`dispatch.py`, `_tokens`, `_cut`,
  `_tell`, `Job.cap`; `topics/following-width.md` section 20; design-server 4.5). What the
  builds may have out between them is the job's share less its units' lanes; builds that
  have more are cut from the largest, each lane once; no token brings the job above that
  count. A level that has risen is said before a pass's grants, so the token it allows is
  granted in that pass.
- **A process that follows is offered a lane whenever it uses all it has,** could be
  given more, has no offer standing and no unit of its job waits (`_own_units_first`).
- **A unit's `done` is said after the pass's offers** (`run.py`, `dones`, `_say_done`), so a
  job whose units follow one another keeps the lane the first gives back when the order
  makes it the job's.
- **A service** is a process a job relies on that outlives the job's own processes and may be
  shared between jobs (`spec/job-file.md` section 6b; `python/warden/services.py`;
  `topics/services.md`). Warden starts it outside every job, suspended until it is in its
  job object (`_start`, `_resume`); the job holds it for its whole run, and Warden keeps it
  for its `hold` seconds after the last job.
  - **Its standard input is a pipe that Warden keeps open while the service is wanted, and
    closes to ask it to leave.** The `stop` command, if there is one, is run as well. Either
    way the service has 10 s before its whole tree is ended (`_let_go`, `_stop`,
    `STOP_WITHIN`). A run alone does the same (`python/drover/services.py`). When Warden
    itself goes, every service's tree is ended at once.
  - A service that dies while jobs hold it is told to them and not started again for them
    (the owner's choice); the next job that asks gets a fresh one.
  - So a program that holds something while its input stays open, and lets go when it ends,
    is a service as it is.
  - A service needs a Warden of release 0.9.4 to get its standard input; under an older one
    it has an empty one.
  - **A service may hold lanes** (version 0.10 of the text; `dispatch.py`, `service`,
    `counting`, `_beside`; `topics/services.md`, its last section). It says `"lanes": n`, a
    process says `"uses": [names]`, and Warden counts the service's lanes, once, while a unit
    of such a process runs. `"busy": "wait"` (the default): the first such unit starts when
    its own lanes and the service's are free. `"busy": "start"`: it starts when its own are,
    and the lanes in use stand above the budget until running units end. Under a Warden
    older than 0.10.0 the lanes are not counted, and Drover says so.
- **System load** (version 0.11 of the text; `spec/job-file.md` section 6d;
  `topics/system-load.md`). A job asks for the resource `system-load`, which is Warden's own
  and declared by no job file, in its header's `needs`, a process's `holds` or a unit's
  `needs`; it is always held shared. While anything holds it:
  - the lanes to share are the logical processors and two (18 here) **for every job**,
    by the usual order (`dispatch.py`, `load`, `loaded`, `budget`), and each job is told
    the count (`server.py`, `_budget`); no overdraft is lent;
  - Warden keeps the lanes nothing uses in busywork: processes of its own that spin,
    below normal priority (`python/warden/load.py`, `spin.py`). A lane in busywork is
    free, and its spinner is told to rest in the pass that grants it (`_spin`);
  - let go, the lanes are the settings' budget again and nothing is ended;
  - a job that holds it for its run raises the lanes when it first has something on
    offer (`_raises`, `Job.spoke`), so that its first unit has its part of them.
  A run alone, and one under a Warden older than 0.11.0, makes no load and says so. A trial
  Warden takes `--load N` for the raised count.
- **A backstop** (release 0.16.0; `spec/job-file.md` section 6e;
  `topics/backstop.md`). A plain process says `"backstop": n`: Drover asks for n lanes beside
  its own (they are in the unit's `w`), and tells the process its own only. Warden grants them
  like any others and passes the number on: they are the last of the grant's `rows`. Lookout
  crosses them out on the strip and hatches them in the larger views.
- **Priority** (release 0.17.0; `spec/job-file.md` section 6f;
  `topics/priority.md`): `batch`, below normal, or `timing`, above normal, for a job, a process
  or a unit. The job object of each copy raises its whole tree while a `timing` unit runs in it
  (`cpu.py`, `Meter.priority`; `run.py`, `_raise`). Warden holds the `timing` lanes of all jobs
  to a quarter of the logical processors (`dispatch.py`, `timing_bars`); a backstop is not
  counted. Such work and system load shut each other out, and it goes first (`_timing_first`).
- **A `done` read after its process was ended** for another unit's limit is ignored
  (`run.py`, `_on_line`).
- **An `mspdbsrv.exe` of the job's own:** Drover sets `_MSPDBSRV_ENDPOINT_` for every Windows
  process to the last part of the job's folder, unless the job file's `env` names the
  variable (`spec/job-file.md` section 7; `run.py`, `_env`). MSVC's `cl /FS` then starts its
  server inside the job and shares it with no other job. Not in WSL, and not for a service.
  `topics/mspdbsrv.md`.
- **A monitor** is a program that shows Warden's state: `drover status --watch`, and Lookout,
  the window (`lookout/`). It sends `watch` with the version of `spec/monitor.md` and an interval; Warden
  answers with the state and then sends what changes, in batches (`python/warden/watch.py`;
  `server.py`, `_watch`, `_levels`, `_batches`; `python/drover/monitor.py`;
  `topics/monitor-api.md` section 3). Warden keeps the state as it last said it and says
  the difference; only a job's arrival and each grant's beginning and end are said as they
  happen. A monitor is no job, and with none watching Warden keeps nothing for it.
- **The history** (release 0.15.0; `python/warden/store.py`; `spec/monitor.md` section 8d).
  Warden keeps what held lanes two hours in memory and, with a settings file, 30 days on
  disk, in SQLite. One thread writes it, a batch each second, and dispatch never waits for
  it; what goes wrong with it is said and costs no job. A row is written when its thing
  begins and again when it ends, so what ran when a Warden was ended is there as `lost`. A
  job's id is one Warden's (each begins at `J-1`): a request that says `earlier` is given the
  other Wardens' records too, each with its Warden's number.
- **Expected times** (release 0.14.0; `python/warden/times.py`; `spec/monitor.md`
  section 4d). Warden keeps each unit's last ten passing wall times, also across restarts, by
  project, job, the run's parameters and the unit's name. The state has the middle one
  for each unit that waits or runs (`times`), or what its list expected, and the job's
  expected end (`expected`): the lane-seconds left over the job's lanes, no sooner than
  the longest unit left. `drover status` prints them. Nothing in dispatch reads them.
- **The contract** for projects is `spec/` (`job-file.md`, `droverish.md`, `shared-services.md`,
  `monitor.md` for a monitor, and in `README.md` the table "What works" and the versioning
  rules). Where `spec/` and
  `topics/` differ, `spec/` is right. The design is draft 7 in `topics/design-server.md`,
  `design-runner.md` and `design-protocol.md`, approved by the owner; each section begins
  with "As built".

## Where things stand

- **The spec is at version 0.17; the newest release is `spec-0.17.4`.**
  `spec/README.md` has what each version of the text added and which release of Warden a feature needs.
- **Work in hand: mending what the review of release 0.17.2 found** (`topics/review-0.17.2.md`,
  nine reviewers, 2026-12-11; its head says what is mended and what is left). The owner's order:
  the false PASS and Warden's faults that end every job (both done, release 0.17.4),
  **then the stalls (section 2; mended but DI-11 and DI-14, in no release; the head of the
  review says how)**, **then section 1's rest (RU6, RU7, RU8, FA-3, SP-5; mended, in no
  release)**, **then section 4, Lookout (mended but LO-6 and LO-8, in no release)**, then
  section 5. The releases before it: the backstop (0.16.0; `topics/backstop.md`), the priorities
  (0.17.0; `topics/priority.md`), two mends of the default wait limit (0.17.1), a header's system
  load and a token too many taken from a ninja build (0.17.2), and lanes back for `timing` units,
  a year for a name's summary and Lookout's day view (0.17.3; `topics/lookout.md` section 11),
  and 0.17.4: the false PASS mended in Drover; a bare program found through the job's `PATH`,
  the install manager's Python alias started as its interpreter (`launch.interpreter`); what a
  process's environment is (`spec/job-file.md` section 7, vitest-project's request), with `Path`
  matching `PATH`; `--known` and Warden's list of resources taken out; Warden's faults that
  end every job (section 3 of the review; the head of `topics/review-0.17.2.md` says how).
- **The stalls' mends are committed (the owner: "Commit, no release") and in no release** (the owner's four answers of
  2026-12-12 are in `topics/owner-decisions.md`). Choices of the session's in them, not yet put: a
  granted block is not held to "timing goes first"; a shared header hold still waits for any
  unit on offer that asks for a place in the name (as `_free_for` did); `held_up` is kept and
  only the `several` stop looks at what is there; the cycle check counts a `timing` unit's wait
  for the load and a load request that `timing` work keeps out. DI-8b's first half, a granted
  block that waits for a job's hold for its run while that job waits for the block's lanes, is
  bounded: a job that has its block has every wait counted (owner: "Go for B").
- **Section 4's mends are committed (the owner: "Commit, no release") and in no release,** all in
  Lookout but a sentence in `spec/monitor.md` section 2: a monitor may `ping` (owner: "Yes, add
  it"). Left: LO-6 with section 5's factoring; LO-8, in Warden's `watch.py`, for a release that
  restarts Warden anyway. Choices of the session's, not yet put: 10 s for an answer, 30 s before a
  refusal is asked again, a shorter view under three quarters of the refused one's span; pings to
  an open watch only; `!` as the mark, and `stuck` counted as trouble; the generated comparison
  written into `build/` at each run, a step of the job that runs Python. Not read by the owner:
  that sentence of `spec/monitor.md`. The window was not looked at by eye.
- **Section 1's rest is committed (the owner: "Commit, no release") and in no release,** all in
  Drover and `node/drover.mjs`. **For the next release's message to the projects:** a Droverish
  process that exits with a code other than 0 with no unit in flight now makes the run BROKEN
  (RU8, the owner's choice). Choices of the session's in it, not yet put: a process's output may
  stay open `HELD_OPEN` (1 s) after its exit, counted only while the reader waits on the pipe;
  a unit's `after` waits also for a namespace's process that has not started; RU12's list made
  only for `"all"`; a copy Drover ended is no RU8 error. Not read by the owner: the sentences
  added to `spec/job-file.md` section 7 and `spec/droverish.md` sections 3 and 4.
- **Release 0.17.4, to know:** the shared services' holders are at new versions, `lease-v6-t4-3` and
  `broker-hold-2`: a project that moves its pin past them changes the version in its job
  files too, or two pins run different holders under one version. Choices of the session's,
  not yet put: a message that is wrong ends its connection (the job then sees a lost Warden,
  exit 3), and a `hello` is answered `no`; a root without the mark is still emptied if it
  holds nothing but `J-...` and `.gone-...`; a second instance's log is `<name>.2.log`; the
  stop command is ended with its service; under SE4, a fault in `state()`'s numbering or expected
  times leaves that figure out (the owner approved guarding the tick only).
- **What Warden says a job waits for** is a resource only while that is in the way of a unit on
  offer (`dispatch.py`, `in_the_way`), and lanes otherwise.
- **No choice of the session's waits for the owner's answer** (all were put and answered on
  2026-12-11). Not read by the owner: the sentences added to `spec/job-file.md` sections 5, 6f and
  7 and to `spec/monitor.md` section 8d that day, and those of the review's mends (section 6 on
  declaring a resource, section 9's patterns). Choices of the session's in the mends, not yet put:
  a fault in Drover is exit 2 and no code of its own; one `--only` pattern of several that fits
  nothing is a warning only.
- **To do once 0.17.3 has been in use for some days:** move `python/tests/bootstrap.txt` to it, and
  tell the owner (`topics/bootstrap.md` section 4).
- **To look at once they have been used for some days:** whether vitest-project's perf figures scatter
  less with its backstop (`python topics/perf-records.py 2026-12-11` reads the records from that day on, and
  `topics/backstop.md` section 1 has what they were before); whether a job with a backstop waits long for its lanes; whether anyone
  uses `timing`.
- **The Warden on this machine:** `bin\drover.cmd status` gives its release, process, budget
  and jobs. **From 0.15.0 on it keeps a history,** and `status` says where; the file is
  `%LOCALAPPDATA%\Lanes\history.db`. It was 0.17.3 on 2026-12-12. It is
  replaced by the first run of a newer pin that finds it idle (below), or by a restart at the
  owner's word.
- **To look at once 0.15.0 has run for a day or more:** that `status` shows no trouble with
  the history; the size of `history.db` (9 MB after its first three hours, and up to 360 MB for 30
  days is expected); and the size
  of `times` in the state of a large job.
- **The projects' pins:** read `.git\modules\modules\Warden\HEAD` in a main checkout, and
  `git -C <worktree>\modules\Warden rev-parse HEAD` in a worktree (`describe --tags` names
  the release). Moving a pin is the owner's word in that project's session. Read on
  2026-12-12: wsl-project's main checkout at 0.17.4, vitest-project at 0.17.3, `wsl-project-tbLaunch` at
  0.17.2.
- **The project sessions were told of every release up to 0.17.4** (2026-12-11). The
  messages from 0.13.0 on ask nothing of them, but for the one of 0.16.0, which asked vitest-project, at
  the owner's word, for a backstop of 3 lanes in its perf job; `perf` and `bench`
  have one now. Telling them of a release is covered by the
  word that names it, unless the owner says otherwise.
- **`main` is ahead of `origin/main`;** `git status` says by how much. The owner pushes.
- **Held, and a general word does not release it:** the docs session (`<session>`) is told
  of no release and asked to hold for no restart until the owner says it uses Lanes.
- **Left be by the owner until use shows its weight:** the wait clock and a busy holder
  (below, under Open).
- **Not answered:** six of the cache holder's eight choices (`topics/shared-services.md`
  section 7; choices 4 and 6 stand). `topics/owner-decisions.md` lists what is not answered.
- **Shared services** (`spec/shared-services.md`, `topics/shared-services.md`): a
  service that several repositories use is defined here once, in `services/<name>/`,
  with every program it needs; a job file's own servers stay declared whole.
  - Built: a job file copies the declaration, and the shared `version` makes the copies
    one service. A definition that changes gets a new `version`; `services/hashes.json`
    and `test_shared_services` hold it to that.
  - Not built: a job file says `{ "shared": name }` and Drover fills in the rest. It would
    be a new version of the text.
  - **llvm-cache**, at `lease-v6-t4-3` (and tbbroker at `broker-hold-2`) since release 0.17.4:
    both holders now wait for a busy pipe. `hold.py` finds the newest install on the Desktop
    (or the one `TB_IDE` names, in Warden's environment), takes the starters' lock, uses
    the server that is there or starts one with four threads in a job object of its own,
    registers itself, and leaves when its standard input ends or the server goes. Its name
    is tblaunch's. **Its lock's pipe is made for any number of instances:** made for one,
    Node's starter is told `EBUSY` and throws instead of waiting. The holder stands in
    for an executable the owner writes elsewhere, which is not there yet.
  - **tbbroker** runs from this repository's copy of the docs repository's executable,
    which the owner keeps current, behind `hold.py`, a holder in Python that is temporary.
    A broker the service starts outlives the service and Warden.
- **Who declares a service:** only tblaunch's two job files, in wsl-project's main checkout
  and in its worktree `wsl-project-tbLaunch`. `jobs\landing.job.json` declares `tbbroker`
  and `llvm-cache` (lanes 4, `busy` `start`, its processes say `uses`);
  `jobs\beta-recheck.job.json` declares `tbbroker` alone. The worktree's copies take the
  shared declarations (`tbbroker`, and `llvm-cache` at `lease-v6-t4`, by `<session>`'s
  account); the main checkout's still run the project's own Node holders until `tbLaunch`
  lands there. A job at `lease-v6-t4` and one at `lease-v6-t4-2` are two services, and
  either waits for the other's jobs to end. No other project declares one. **The Grep tool
  does not look into hidden folders such as `.claude`,** where wsl-project lives.

### The LLVM cache server as a service

`topics/llvm-cache.md` has the server, the lease, and the declaration.

- **What it is.** twinBASIC's `bin\twinBASIC_win64.exe --cache=1`, from an install
  (`twinBASIC_IDE_BETA_<n>` on the Desktop), found by every compiler through one
  machine-wide pipe. Every install from BETA 1005 names the same pipe, v6.
- **Two servers must never be on one pipe:** a second one stays, and the clients are
  answered by the two in turn, each with a cache of its own. A server may be there first,
  started by the docs harness's lease, by tblaunch or by an IDE.
- **So the service is a holder, not the raw server** (the owner's choice). It takes the
  lock the server's other starters take, uses the server that is there or starts one, and
  leaves when its standard input ends.
- **To know:**
  - a server the holder found is its starter's, in its threads and in its end;
  - a server the holder started ends with the service, also if a run outside Warden
    still uses it;
  - ended while a client compiles, that build fails ("LLVM cache process has terminated
    abruptly");
  - **the server is the compiler, on its own threads,** and uses nine tenths of a
    build's CPU time. With one thread the builds of every job queue in it. So the
    service says its lanes: the holder's last argument is the server's threads, and with
    `"4"` there the declaration says `"lanes": 4, "busy": "start"` (the owner's choice
    for this service) and each build's process says `"uses": ["llvm-cache"]`;
  - not tried: a real build through a server the shared holder started;
  - the docs repo's own callers (`tbbuild`, `tbrun`) start an IDE and take a lease of
    their own. Putting them under Warden is the docs repo's port, which this session
    does not start.

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then carry on with the review's mends** (the owner, 2026-12-11: go on with the fixes).
   Sections 1 and 3 are mended, in release 0.17.4 but for section 1's rest (RU6, RU7, RU8,
   FA-3, SP-5), committed in no release. Section 2 of `topics/review-0.17.2.md`, the stalls, is
   mended and committed, in no release, but for what its head lists as not mended (DI-11 and
   DI-14, left for after). Section 4 is mended but LO-6 and LO-8, in no release. Next: section 5,
   in the order there. Each mend has a test that fails on the code before (`spec-0.17.4` and the commits after it;
   run it on a copy, as under Tests). A change in `python/warden/` reaches the machine's Warden
   only by a release and a stop and start, each at the owner's word. Ask before anything else
   that the review does not settle. Other work is started only at the owner's word. For work on Lookout, Warden's messages or the history, read
   `topics/lookout.md` (sections 3, 9 and 10), `topics/monitor-api.md` (sections 3, 4a and 9),
   `topics/history-store.md` (section 8) and `spec/monitor.md`.
3. **A new session has none of the old one's scratchpad.** What each trial showed is in
   `topics/`.

### Open, none of it ordered

- **Lookout and the history, what is left.** The design and what was built of it are in the
  files named above, the decisions in `topics/owner-decisions.md` under "A monitoring
  application". In short: three views in one window, which tracks nothing itself; C on Win32
  and GDI; Warden pushes changes in batches and answers for the past; no controls; history
  for monitoring and diagnostics only. Where the code is:
  - Warden: `watch.py` (the batches), `past.py` (the record in memory), `store.py` (the file),
    `times.py` (the expected times) and, in `server.py`, `_history`, `_find`, `_earlier`,
    `_number`, `_units` and `_expected`. `dispatch.py` knows of none of it. The tests:
    `Units`, `Rows`, `BlockRows`, `Differences`, `Watching`, `Records`, `Past`, `Stored`,
    `Times` and `Expected` in `test_warden.py`.
  - Lookout: `lookout/`, a line for each file in `topics/lookout.md` section 9.
  - Not built: looking back, the budget's line, the job table and the queue show the present;
    a build's lane-seconds, the lanes in use at a unit's start and a job's own row are in the
    file and given by no request; an expected time from a build's lane-seconds; a better
    figure for a job's end (`history-store.md` section 5).
  - Seen, not looked into: units of 10 ms go at 70 a second under Warden on a quiet
    machine (one process), and at 13 a second on one that other jobs filled (four processes)
    (`monitor-api.md` section 8, `history-store.md` section 8).
- **The wait clock and a busy holder,** a candidate from vitest-project, held by the owner: the clock
  stands still while what the job waits for is held by a job whose running units use CPU. It
  needs Warden to know a holder's CPU use, which only Drover measures (`topics/cdr-summary.md`,
  "Found by a port").
- **System load, what is left** (`topics/system-load.md` sections 5 to 7). It loads
  processors only, and the one fault it was tried on did not show under it. Two ways to make
  it bite, neither built: busywork that also starts short processes and touches the disk; a
  raised count above the logical processors and two. Not tried: a ninja build or a process
  that follows while the lanes change; a job of fixed width beside it; how long a spinner
  takes to rest.
- **A service's lanes, what is left** (`topics/services.md`, its last section). Not
  tried: more than one service with lanes in one job. Not decided: whether a service
  that says `start` should be let above the lanes that system load has raised (seen:
  20 in use of 18).
- **Which Warden a machine gets, what is left** (`topics/which-warden.md`). A
  run from an older pin still goes under whatever is there; a
  busy older Warden stays; and only the release is compared, not the checkout, so a
  Warden started from this checkout between releases says the older release.
- **A child of a `python` process:** the Python install manager's `python` puts the
  interpreter in a job with `SILENT_BREAKAWAY_OK`, so what the interpreter starts leaves
  every job, Warden's and Drover's too (`topics/llvm-cache.md` section 8h). A unit started as
  `python` is not so since the false PASS was mended (its child's 2 s of CPU time were counted;
  0.11 s through the alias); what a batch file starts as `python` still is.
- **An even share between a job's builds, what is left** (`topics/following-width.md`
  sections 15 to 19): between several jobs that each have a build, each is still lowered by
  all that the machine is above its budget; a lone process that follows has its token
  offers withdrawn and made again at each worker's end (`_on_held`; no lane moves); a real
  tool on `follow()` was tried only a few times; nothing checks what a process that follows
  says against the CPU time it uses.
- **Tests that depend on timing:**
  - the ninja build tests (`Builds` in `test_warden.py`, `Ninja` in `test_drover.py`;
    `topics/ninja-build-flake.md`): `after == 4` still needs the build to have edges
    left when the units end, and the status test reads the state at a fixed 1.0 s. Not
    tried: a real ninja under a forced late token;
  - `test_warden.ServiceLanes.test_three_jobs_use_one_service_and_its_lanes_count_once`
    and `test_two_jobs_that_say_different_lanes_for_one_version_keep_the_first_ones`
    failed once each in an overloaded full run, not explained. **The owner: good enough
    for now; another failure of either is the signal to look,** so tell the owner of
    one, with its kept output;
  - if a `ResourceWarning` comes back in the `Services` tests, run the suite with `-v` and
    `-X tracemalloc=12`.
- **The simulator's Drover is quicker than the real one** (`topics/cdr-summary.md`, "Found
  by repeated runs (2026-12-08)"). It offers in the same instant as it says `done` or
  `hello` (`sim/world.py`, `unit_done`, `_arrive`); the real one sends two messages, and
  Warden makes a pass between them. No place has been looked for, beyond the two mended,
  where Warden shares lanes between two messages of one Drover.
- **What CPU limits left:** CPU time inside WSL (a cgroup for each process, best with
  containment there); Warden's default limits for a job that names none; the limit from
  history.
- **vitest-project's wishes, recorded only:** a CPU limit set by the caller for one run; an option
  for Drover to echo a passing process's output; the lanes in use when a unit was
  released; history keyed by what changes a unit's work (its vitest unit does 8 to 10
  times the work under one value of a parameter).
- **The owner's rule for short units,** as relayed by vitest-project: units of a few seconds may
  run at unlimited width, each released by Warden; longer units need a limited width. To
  settle: whether "CPU availability" means Warden's count of lanes or measured load, and
  that only its even share keeps one job's long units from filling the lanes.
- **`mspdbsrv`, what is left** (`topics/mspdbsrv.md`): win32-project's `tools/build.py`
  drops Drover's variable as it drops `MAKEFLAGS`, and has to pass it through, in its
  own session. Not tried: the variable under a real ninja build inside a job; two
  toolsets in one job; whether `link` uses a running server.
- **The other cuts, none chosen:** a Warden that can be restarted under running jobs;
  process starts as grants; desktops and ports. (Lookout and the history store are no
  longer among them: they are the work in hand, above.)
- **Findings that argue against a decision of the owner's** are listed apart in
  `topics/cdr-summary.md`. None is to be acted on without the owner's word.

## The Warden that is running

It runs outside the Claude app, so it stays up when the app closes.

- **It is started at logon** (the owner's choice) by the file
  `lanes-warden.cmd` in the owner's Startup folder
  (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`), whose one line is `@call
  <checkout>\bin\warden.cmd --background`. It starts what this checkout
  holds at that moment. The file is the owner's setting, outside this repository.
- **With none listening, the first routine run starts one,** from that run's own checkout.
- **A run that finds an older Warden with nothing under it replaces it** (`run.py`, `run`;
  `link.py`, `replaceable`): one of an older release than the run's Drover, with no job, no
  service running and no stop asked, is asked to stop, and the run starts one from its own
  checkout. Only on the usual pipe: a Warden on a pipe named by `WARDEN_PIPE` is left. So a
  project's run of a newer pin may replace the Warden started from this checkout.

| | |
|---|---|
| What is going on | `bin\drover.cmd status`, or `status --watch`; `status --json` for a program |
| Settings | `%LOCALAPPDATA%\Lanes\warden.json`: `budget` (12), `grace` (30), `temp` (`C:\lt`), `silence` (300 if the file does not name it, and it does not), and `history` (30 days, the same). Read at start and on `bin\warden.cmd --reload` |
| Log | `%LOCALAPPDATA%\Lanes\warden.log`. Look for `CRASHED` (Warden ended) and `FAULT` (one job's connection was ended) |
| Services' output | `%LOCALAPPDATA%\Lanes\services\<name>.log`; from release 0.17.4, a second instance of one name at once writes `<name>.2.log` |
| Temporary folders | `C:\lt\`, emptied when Warden starts; nothing else may use it. From release 0.17.4 only a root with the file `.lanes-warden-root`, or with nothing but `J-...` and `.gone-...` in it, is emptied (and then marked). On `C:` because wsl-project's goldens need `TEMP` there |
| Start, stop | `bin\warden.cmd --background`, `--stop`, `--abort`. **`--stop` lets the jobs under it finish, takes no new job, and exits when the last has gone.** **`--abort` ends Warden and every job under it at once** |

- **A change in `python/warden/` reaches the running Warden only by a stop and a start.** A
  change in `python/drover/` needs nothing.
- **How a restart is done,** at the owner's word only: ask the project sessions that use
  Lanes (`<session>`, `<session>` and `<session>`; `ListAgents` has the names of now) to let their jobs finish, start
  none and say so; check `status` for zero jobs; then `bin\warden.cmd --stop` and
  `bin\warden.cmd --background` from this checkout; check `status` for the release; and tell
  those sessions it is up. `--stop` refuses a new job and ends none, so with zero jobs in
  `status` the stop need not wait for their answers.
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
- Folders of past trials in `%TEMP%` (`lanes-*`, `*-wt*`, `drover*`) are harmless leftovers.

## Tests

- **Every run of the tests keeps its full output in a file** (the owner: "Let's ensure we
  won't run builds without keeping the full output. It can waste quite a bit of time."). Send
  both streams to a file in the scratchpad or `%TEMP%`, one file for each run, and read the end
  of the file afterwards; never pipe a run through `tail` or `Select-Object -Last`. A failure
  that comes once in ten runs is otherwise lost.
- **`bin\tests.cmd` runs the Python tests as a job of Lanes** (`topics/bootstrap.md`), each test
  a unit, under the Drover of the release in `python/tests/bootstrap.txt` and not this checkout's.
  It takes 52 s with every lane and up to four minutes on a full machine, keeps its whole output in
  `bootstrap/runs/`, fails a test that gives a `ResourceWarning`, and goes by the tests' own notes and
  not by Drover's word alone. `--only "tests/test_drover.JobFile.*"` runs a part. For daily work.
- **Before a release, two runs of `bin\tests.cmd` in a row, both clean** (the owner, 2026-12-11).
  The plain run as well when `bootstrap.txt` or the tests' job itself changed since it was last
  done (`suite.py`, `lanes.py`, `tests.job.json`); it was last done for 0.17.3.
- **The plain run:** `cd python`, then `python -m unittest discover tests`: 330
  tests, about 530 s. One starts WSL
  and runs only with `DROVER_TEST_WSL=1`; five need a ninja of 1.13 or later and find Visual
  Studio 18's by themselves; three start a Warden outside the app through WMI and end it.
  `-k test_warden.Services` runs one class; the option goes after `discover tests`.
- **With `-W always::ResourceWarning` a full run gives no warning; keep it so.** Count the
  warnings in the kept output (`ResourceWarning`) before saying that a run passed, and before
  a commit or a tag that rests on it: never chain the commit to the run.
- **Nothing is run beside a plain full run of the tests.** `bin\tests.cmd` is a job like any other,
  and shares the lanes.
- **No source file is swapped under a running suite:** the tests start processes that import
  the code from disk. To show a test failing on the code before, run it on a copy: `git
  archive HEAD python | tar -x -C <scratch>`, copy the new test file over, and run it there.
- `cd sim`, then `python -m unittest test_random`: 540 schedules made at random through
  `dispatch.py`, about 10 s; `LANES_RANDOM=N` runs N in each of its nine mixes.
- `cd sim`, then `python -m unittest test_scenarios`: 66 scenarios over the same `dispatch.py`,
  about 10 s. A new scenario is shown to fail on the old dispatcher before it is kept.
- `cd node`, then `npm test`: 7; one starts `python -m drover run --alone` on a real Node process.
- `bin\drover.cmd run lookout\lookout.job.json` builds Lookout and runs its tests, about 12 s: the
  tests, the same under the address sanitizer, the pipe's tests, and 1,600 generated batches
  compared with the Python monitor (a step that runs `python`).
  The run is under the machine's Warden like any other, and so may replace an idle older one
  with this checkout's: use a trial Warden (`WARDEN_PIPE`) unless that is wanted. A window
  that is open does not stop a build, if `bin\lookout.cmd` started it.
  `lookout/tests/record.py` records a Warden of its own anew, for its tests.
- To test a change of the budget under a job inside a test, give the test's Server a settings
  file (`server.settings_path`) and send `{"t": "reload"}`.
- The projects' jobs may fill the lanes while the tests run. The tests' own Wardens do not
  see them, so a test that depends on timing can fail under that load. **A test that fails
  only in a full run is looked into before it is called a timing test:** one such was a
  fault in Drover, found by reading what the job had said.
- The `SystemLoad` tests set the raised count to four, and start real spinners.
- **While any project holds `system-load`, these tests cannot pass:** every lane is busy by design,
  and 0.17.2's code failed the same tests at the same rate (2026-12-11). Look at `status` first, and
  wait until the load has been let go for some minutes; the owner chose to wait and not to ask the
  project to pause.

## Releases

- **Each version of the text added fields and took nothing away.** A new field is a new `minor`,
  a fix or a change of wording a new `patch` (`spec/README.md`, "Versions", which also has what
  each version added). Drover speaks 0.1 to 0.17; `drover.process` says 0.17 and
  `node/drover.mjs` 0.3 (its `follow()` is of 0.9 and sends no version). A job file says the
  version of the newest field it uses: `services` 0.2, `sets` 0.3, `mode` on a tree request
  0.6, `limits.wait` 0.7, `follows` 0.9, a service's `lanes` and `busy` and a process's
  `uses` 0.10, the resource `system-load` 0.11, a process's `backstop` 0.16, `priority` 0.17. Version 0.12 added `spec/monitor.md` and
  no field; version 0.13 added the `history` request to it, and no field; version 0.14
  added `times` and `expected` to the state, and version 0.15 the history on disk, and
  neither a field of the job file.
- **The owner names each release** ("Commit and tag 0.9.4"). That word covers the commit, the
  tag and telling the project sessions that use Lanes. It does not cover a restart of Warden, and it does not
  approve the session's choices, which are listed and put to the owner.
- **A fix that changes nothing a project can see** may be committed with no release, if the
  owner says so; the projects get it when they next move their pin.
- **A release's edits are made by a script** written into the scratchpad, which names
  each text to change with the count of its places and fails if a count is off. In
  `spec/README.md` the release number stands eight times on six lines that every release
  changes; where it says since when a thing works, it stays.
- **What a release commit touches:** the release number in the root `README.md`,
  `python/README.md`, `node/README.md` where it names one, `python/drover/__init__.py` and
  `python/warden/__init__.py` (`VERSION`, and `SPEC` and `SPEAKS` for a new version of the
  text; then `SPEAKS` in `python/warden/watch.py`, `VERSION` and `KNOWS` in
  `python/drover/monitor.py`, and `KNOWS` in `lookout/session.c` too) and several places in `spec/README.md` (the status, the table's head, the two lines of
  the `status --json` example, the line `status` prints, "This release"); the table "What
  works" there; whatever says "not released" or "not yet in a release" in `spec/`, `python/`,
  `topics/` and this file; the "As built" lines of the design; `topics/owner-decisions.md`;
  and, for a new version of the text only, the tests that name the version (`test_drover.py`:
  the `listed` line, `test_versions`, and the version that is refused as too new, in
  `test_versions` and in `test_mistakes`; `test_warden.py`: what `watch` speaks and what the
  monitor asks for; `lookout/tests/tests.c`: what Lookout asks for). The tag is annotated, `spec-X.Y.Z`. A release
  replaces the previous release's account in these files; it does not add to a history.
- **The order:** the edits, then on that tree two clean runs of `bin\tests.cmd` (and the plain run
  when it is due, above), the simulator's and Node's tests and Lookout's job, with their output
  kept and read, and only then the commit and the tag.
- **There is no release 0.1.3** (a tag of that name was made with the code of 0.1.2).
- A project that pins a tag needs it on origin only if its submodule's URL is the remote one;
  wsl-project and vitest-project use the local path (`modules/Warden` in each).

## What a session should know

- **Not built:** any use of a unit's recorded time but showing it; CPU time and CPU limits
  inside WSL, Warden's default limits and the limit from history; desktops and ports; process
  starts as grants; a Warden restarted under running jobs; Warden's clocks that leave out a gap
  (but the one for a Drover's silence), and its raised priority; the cycle check for what a
  process holds; pause; `--rerun`; the vitest plug-in; the `node --test` layer; `slots` in
  `node/drover.mjs`; containment inside WSL (a Linux process that left its session survives its
  `wsl.exe`); a service for a WSL process; a ninja jobserver inside WSL (Ubuntu's ninja is
  1.11.1); any use by Drover of what `welcome` says about a shared service that differs; any
  look by Warden for a server it did not start.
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
    Warden's job (the launcher's `SILENT_BREAKAWAY_OK`); a service's own program has to
    hold such a child in a job of its own, as the cache holder does;
  - a service's own CPU is counted by no lane unless it says `lanes`;
  - system load loads processors only, and every job runs on the raised lanes while one
    job holds it; a job that holds it and hangs keeps them raised until someone looks at
    `status`;
  - a run under Warden and a run alone do not see each other's named resources, and a run alone
    holds a shared request exclusively;
  - `scratch` folders are not removed by Warden;
  - a stop of Warden cannot be taken back;
  - `sensitive` quiets nothing: it only keeps Warden from lending the overdraft;
  - two job files in different folders that leave out a service's `cwd` differ in it;
  - Warden starts a batch-file service with Windows' own quoting, so an argument with `&` and
    no space is not quoted there;
  - a wide unit beside long units still does not start; ide-project's suite cannot be wrapped whole
    (15 threads, no width argument, a budget of 12);
  - a ninja build whose unit is granted the last free lane starts with no token; those
    granted later lie unseen until an edge of the build ends;
  - a process that `follows` is believed: one that uses more lanes than it says is not caught.
    A wrapper that gives it another standard input, or keeps its standard output, loses the
    lines, and it then stays at its least width, with a warning;
  - with vitest under `follows`, the forks that wait for a lane have already started, and their
    start is CPU that no lane counts (vitest-project's account and the review's; not measured).
- **Ninja:** a build that runs two or more edges at once without having printed `ninja:
  Jobserver mode detected` is ended, with exit code 2. ide-project and win32-project build with ninja
  1.12.1, and win32-project's `tools/build.py` drops what Drover sets; until they change, such a
  build is a plain process with a `width`.
- **The projects, by the review of draft 5:** win32-project's tests, the docs repo's gates and
  page fit the spec; ide-project fits as one process with slots (`topics/fit-ide-project-flag.md`). The
  docs repo's IDE lanes, vitest-project's vitest gate and win32-project's build do not fit yet.
- **Not chosen:** Warden's final language and its history store; how Drover is installed so that
  every session finds it (today: the repository as a submodule at a tag); which ninja each
  project builds with.
- **Every figure in design-server section 4 is the designer's guess** but the budget and the
  allowance, which are the owner's.
- **Other sessions write to this one,** and it to them, with the SendMessage tool. `ListAgents`
  gives the names in force; they carry the project's name and a number. Three are told of
  releases and asked to hold for a restart: `<session>`, `<session>` and `<session>`
  (which ports tblaunch). The docs session `<session>` is not, until the owner says it uses
  Lanes. The number changes when the owner clears a session, and a name may also pass to a
  new session with none of the old one's messages. When two sessions carry one project's
  name, ask the owner which is the one to tell. A sent message is in the session's inbox,
  not read, and is often not answered. Write each message to stand on its own. What they
  report is their account, not a checked fact, and a tag, a setting or a restart they ask
  for still needs the owner's word here. This session answers their questions and tells
  them of releases; it starts and coordinates no port. The Warden on this machine is theirs
  too.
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
  - A loop variable in `jobfile.check` can take the place of one the function still
    needs (`name`, `used`, `seen`): it is one long function.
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
  - New tests that pass say nothing of the old ones: a line put in above another one switched
    off every named resource, and only the whole suite showed it. `bin\tests.cmd` takes a minute.
  - A licence key is never looked up, printed, logged or stored (the projects' rule). tblaunch
    reads it by itself.
- **Out of date in their wording, good for their facts:** `topics/design-review.md`, the two
  `topics/fit-*.md` files other than `fit-ide-project-flag.md`, `topics/plan-wsl-project.md` and
  the early sections of `topics/warden-slice.md`.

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
- **Keep the files read on every resume to how things are.** When work is done, its account
  goes into the commit message, not into these files; a file says what is true now and what
  is open.
- **Say what is yours.** When a wording or a choice was made without the owner seeing it, list it
  as such in the report, and treat it as proposed until the owner has read it. That includes
  where what was built differs from what the owner approved, and a claim of the session's own
  that turned out wrong.
- **Orchestrate.** The session's own model makes the decisions and inferences; reading and trial
  work goes to agents, each on a model fit for its work (inventories, probes and comparisons on
  Opus, web surveys on Sonnet). Small changes of a few functions the session has made itself, and
  the owner has not objected. Briefs for agents restate each project's own rules, and say that a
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

See [topics/README.md](topics/README.md) for the index. To resume, read in this order:
`topics/owner-decisions.md`, `spec/README.md` and the spec files, `python/README.md`,
`topics/services.md`, `topics/dispatch-sim.md`, then the three design files (design-server
sections 4, 5, 8 and 12 first). `topics/cdr-summary.md` has what the reviews and the ports
found; `topics/following-width.md` has the width that follows the lanes and the even share;
`topics/system-load.md` has the load Warden makes for a job that asks for it;
`topics/which-warden.md` has the logon entry and the replacement of an idle older Warden;
`topics/shared-services.md` has the services defined here for every repository;
`topics/backstop.md`, `topics/priority.md` and `topics/bootstrap.md` have the last work;
`topics/llvm-cache.md` has the cache server; `topics/tbbroker.md` the other existing service.
