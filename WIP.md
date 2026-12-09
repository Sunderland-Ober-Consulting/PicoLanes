# Test resources: sharing one machine between test suites

## The problem

Several projects on this machine have test suites and builds, written in Python, Node.js and others.
Each behaves as if it had all the cores to itself. That is true only while it is the only one
running, and with four to six sessions working at once it rarely is. The machine has 8 cores and 16
logical processors and 63 GB of memory; WSL 2 (Ubuntu 24.04, 8 GB, no processor cap) runs on it too.

The owner's words: "my UX as a developer is really suffering from runaway resource use, or - just
as often - from long serial test suites."

This repository holds the answer to that: a machine-wide server that hands out processors and
locks, a shared runner, the specification projects write against, and the record of how it was
decided. **This file says how things are and what is open. How they came to be is in `git log`
and in `topics/owner-decisions.md`, and is not repeated here.**

## The projects in scope

| Project | Notes |
|---|---|
| `<project>` | the docs site: `build.bat`, `check.bat`, `test.bat`, `examples.bat`, `package-tests.bat`, the add-in and IDE lanes; tools in Node.js. Not ported; it needs `services` |
| `<project>\.claude\wsl-project` | a separate repository: the PE loader for Linux, its batch checks, tests in Python with ctypes, run on Windows and in WSL. **Ported; runs under Warden daily.** Its worktree `.claude\wsl-project-tbLaunch` (branch `tbLaunch`) holds tblaunch and is another project's; **it is being ported to Lanes by the session `<session>`**, and its job file declares the two services |
| `<project>` | a native Windows IDE and compiler in C: MSVC and ninja, tests under a Python runner |
| `<project>` | a misnomer: the project is about DSL; TypeScript and vitest. **Being ported, in phases (its `docs/lanes-arc.md`); its jobs run under Warden** |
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
  says it); a limit the job file names covers every wait.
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
  `follow()` in `node/drover.mjs` is the process side for Node.js. Warden has no code for it.
- **An even share between a job's builds** (a build is a ninja build or a process that
  follows; `run.py`, `_even`; `spec/job-file.md` section 6c; `topics/following-width.md`
  sections 12 to 14). Left alone, the build that can take lanes first has every one. So,
  in Drover only: a build that uses all it has and goes without for half a second is given
  what its siblings do not use, but for one lane each keeps; then the largest is asked for
  one lane at a time while it has two or more above it. Whole lanes are counted. The job's
  units still come first. Since release 0.9.5. A process that for under a quarter of a
  second holds less than it was told still counts as using all it has (`_dips`, `DIP`;
  since release 0.9.6): a pool of workers says `held` at each worker's end. A ninja
  build that has been quiet for half a second has its semaphore looked into when a
  sibling goes without: the tokens it passed over go to the sibling, but for one
  (`_look`, `_lies`; since release 0.9.7; `topics/following-width.md` section 19).
- **In Warden, a job's builds are counted together** (since release 0.11.1;
  `dispatch.py`, `_tokens`, `_cut`, `_tell`, `Job.cap`; `topics/following-width.md`
  section 20; design-server 4.5). What the builds may have out between them is the
  job's share less its units' lanes; builds that have more are cut from the largest,
  each lane once; no token brings the job above that count. A level that has risen is
  said before a pass's grants, so the token it allows is granted in that pass. Shown
  in the simulator, and on the tests' stand-in under a trial Warden.
- **A process that follows is offered a lane whenever it uses all it has,** could be
  given more, has no offer standing and no unit of its job waits (`_own_units_first`;
  since release 0.9.6).
- **A service** is a process a job relies on that outlives the job's own processes and may be
  shared between jobs (`spec/job-file.md` section 6b; `python/warden/services.py`;
  `topics/services.md`). Warden starts it outside every job, the job holds it for its whole
  run, and Warden keeps it for its `hold` seconds after the last job.
  - **Its standard input is a pipe that Warden keeps open while the service is wanted, and
    closes to ask it to leave.** The `stop` command, if there is one, is run as well. Either
    way the service has 10 s before its whole tree is ended (`_let_go`, `_stop`,
    `STOP_WITHIN`). A run alone does the same (`python/drover/services.py`). When Warden
    itself goes, every service's tree is ended at once.
  - So a program that holds something while its input stays open, and lets go when it ends,
    is a service as it is.
  - A service needs a Warden of release 0.9.4 to get its standard input; under an older one
    it has an empty one.
  - **A service may hold lanes** (since release 0.10.0, version 0.10 of the text;
    `dispatch.py`, `service`, `counting`, `_beside`; `topics/services.md`, its last
    section). It says `"lanes": n`, a process says `"uses": [names]`, and Warden counts
    the service's lanes, once, while a unit of such a process runs. `"busy": "wait"`
    (the default): the first such unit starts when its own lanes and the service's are
    free. `"busy": "start"`: it starts when its own are, and the lanes in use stand
    above the budget until running units end. Under an older Warden the lanes are not
    counted, and Drover says so.
- **System load** (since release 0.11.0, version 0.11 of the text; `spec/job-file.md`
  section 6d; `topics/system-load.md`). A job asks for the resource `system-load`, which
  is Warden's own and declared by no job file, in its header's `needs`, a process's
  `holds` or a unit's `needs`; it is always held shared. While anything holds it:
  - the lanes to share are the logical processors and two (18 here) **for every job**,
    by the usual order (`dispatch.py`, `load`, `loaded`, `budget`), and each job is told
    the count (`server.py`, `_budget`); no overdraft is lent;
  - Warden keeps the lanes nothing uses in busywork: processes of its own that spin,
    below normal priority (`python/warden/load.py`, `spin.py`). A lane in busywork is
    free, and its spinner is told to rest in the pass that grants it (`_spin`);
  - let go, the lanes are the settings' budget again and nothing is ended;
  - a job that holds it for its run raises the lanes when it first has something on
    offer (since release 0.11.4), so that its first unit has its part of them.
  A run alone, and one under an older Warden, makes no load and says so. A trial Warden
  takes `--load N` for the raised count.
- **A `done` read after its process was ended** for another unit's limit is ignored
  (`run.py`, `_on_line`; since release 0.11.0). Before, such a job ended as `BROKEN`,
  exit code 2, on a busy machine now and then.
- **An `mspdbsrv.exe` of the job's own:** Drover sets `_MSPDBSRV_ENDPOINT_` for every Windows
  process to the last part of the job's folder, unless the job file's `env` names the
  variable (`spec/job-file.md` section 7; `run.py`, `_env`). MSVC's `cl /FS` then starts its
  server inside the job and shares it with no other job. Not in WSL, and not for a service.
  `topics/mspdbsrv.md` has the probe and what was built.
- **The contract** for projects is `spec/` (`job-file.md`, `droverish.md`, and in `README.md` the
  table "What works" and the versioning rules). Where `spec/` and `topics/` differ, `spec/` is
  right. The design is draft 7 in `topics/design-server.md`, `design-runner.md` and
  `design-protocol.md`, approved by the owner; each section begins with "As built".

## Where things stand (2026-12-08)

- **The spec is at version 0.11; the newest release is `spec-0.11.6`.** What each release
  brought is in `spec/README.md`, and why in `topics/owner-decisions.md`.
- **Release 0.11.6 changed neither Drover's code nor Warden's** (2026-12-09, "Holder jobs
  the server", "Release 0.11.6"): the LLVM cache server's holder puts a server it starts
  in a job object of its own, so it ends with the holder however that is started;
  version `lease-v6-t4-2`, which parts from tblaunch's `lease-v6-t4` (a job at either
  waits for the other's to end). One test, shown to fail on `lease-v6-t4`; tried through
  the real `python` alias under a trial Warden on the stand-in server. Not tried on the
  real server. tblaunch copies the new declaration at the owner's word there. The
  version's name, and running the server when no job object can be made, are the
  session's choices, proposed.
- **Release 0.11.5 changed Warden only** (2026-12-09, "Mend Warden to start a service
  suspended.", "Release 0.11.5"): Warden starts a service suspended, puts it in its job
  object and only then lets it run (`services.py`, `_start`, `_resume`), as Drover
  starts its units. One test, shown to fail on the code before. **It was made for the
  wrong cause:** under it the cache server still outlived the service (found by
  `<session>` on the machine's Warden of 0.11.5). The Python install manager's
  `python` puts the interpreter in a job of its own with `SILENT_BREAKAWAY_OK`, and what
  the interpreter starts leaves every job; no job of Warden's keeps it
  (`topics/llvm-cache.md` section 8h, a probe under a trial Warden).
- **Release 0.11.5 also carries the shared definition of the LLVM cache server**
  (committed as `b065924` with no release, "Commit, no release") at `lease-v6-t4`:
  `services/llvm-cache/` (`hold.py`, a holder in Python, and `service.json`), with tests
  on a stand-in server (`topics/shared-services.md` section 7). **Tried on BETA 997's
  real server,** on the pipe v5 that no tool here uses, under a trial Warden
  (`topics/llvm-cache.md` section 8g); not with a build, which needs v6. Eight choices in
  it are the session's own and were put to the owner, and not answered.
- **Ordered and not done:** the wait clock and a busy holder, which the owner named as
  next after the cache server's definition ("We'll deal with the wait clock and a busy
  holder next"). **Marked proposed:** nothing.
- **Release 0.11.4 changed Warden only:** a job's hold of `system-load` raises the
  lanes when the job first has something on offer, not at its `hello`
  (`dispatch.py`, `loaded`, `_raises`, `Job.spoke`; `topics/system-load.md` section
  8). Before, the jobs already there took every raised lane and the job that asked
  for the load waited for one of their units to end. **The machine's Warden does not
  have it** until it is replaced or restarted.
- **Release 0.11.3 changed Drover only:** a unit's `done` is said after the pass's
  offers, so that a job whose units follow one another has the lane the first gives
  back when the order makes it the job's (`run.py`, `dones`, `_say_done`;
  `topics/cdr-summary.md`, "Found by repeated runs (2026-12-08)"). Before, the lane
  went to another job and the next unit waited for one of that job's to end. Warden's
  code is the same.
- **Release 0.11.2 changed Drover only:** under `spare`, a lane that a process that
  follows does not hold is asked back only when it has gone unheld for a quarter of a
  second (`run.py`, `Follower.lasting`, `_settle`; `topics/following-width.md` section
  21). Before, a pool of workers was told a lane fewer at every worker's end while
  another job wanted lanes. A project has it when it moves its pin; a run on that pin
  replaces an idle Warden of release 0.11.1, though Warden's code is the same.
- **The Warden on this machine is release 0.11.5, process 33664,** budget 12, started on
  2026-12-09 at 09:00:39, when tblaunch's run on a pin of 0.11.5 (`<session>`'s
  settle-probe job, J-1) found the one of release 0.11.4 (process 35688) idle and
  replaced it, by release 0.10.1's rule (Warden's log).
  A change in `python/warden/` here reaches the machine only by a restart at the
  owner's word, or by a release and a pin. `bin\drover.cmd status` gives its process
  and its jobs.
- **System load was used beside a real job** that evening, by tblaunch, for five
  minutes; its landing job passed. The lanes in use peaked at 20 of the raised 18: the
  cache server's `"busy": "start"` puts its four lanes above the lanes to share, as
  built. Whether that should be so while the lanes are raised is not decided.
- **The pins as read on 2026-12-08** (the file `.git\modules\modules\Warden\HEAD` in each
  main checkout): wsl-project at `spec-0.10.2` (`321430c`), and vitest-project, read again that
  night, at `spec-0.11.1` (`9ea63b4`). The worktree
  `wsl-project-tbLaunch` is at `spec-0.11.0` (`41f384b`); a worktree has no such file,
  so read it with `git -C <worktree>\modules\Warden rev-parse HEAD`. Moving a pin is the
  owner's word in those sessions.
- **Release 0.11.6 is the commit `da6ed46`, tagged `spec-0.11.6`;** release 0.11.5 is
  `0726286`, release 0.11.4 is `2bef471`, release 0.11.3 is
  `0995725`, release 0.11.2 is `afa5784` and release 0.11.1 is `9ea63b4`. `<session>`,
  `<session>` and `<session>` were told of each, of 0.11.5 and 0.11.6 on
  2026-12-09 (`<session>` with what 0.11.6 means for tblaunch's `llvm-cache`
  declaration); none had answered. The two wsl-project sessions were by then new sessions under the old
  names, and so was `<session>`, which is told of none.
- **`main` is ahead of `origin/main` by the commits since `d828250`** (2026-12-09:
  release 0.11.4 and the note after it, the two notes after them, the cache server's
  definition, release 0.11.5 and the note after it, release 0.11.6 and the note after
  it; even at `d828250`, the note after release
  0.11.3, by this checkout's own record of the remote). Whether the tags are pushed
  cannot be seen from a session. The owner pushes.
- **One step is held,** and a general word does not release it: **the docs session
  (`<session>`)** is told of no release and asked to hold for no restart until the owner
  says it uses Lanes ("I'll let you know when it will").
- **The LLVM cache server's shared definition was let go on 2026-12-09** and built on a
  holder in Python, at the owner's word ("Python holder here"). The executable the owner
  writes in another session, which finds the newest install and holds by itself, is not
  there yet; the holder stands in until it is.
- **Shared services** (`spec/shared-services.md`, `topics/shared-services.md`): a
  service that several repositories use is defined here once, in `services/<name>/`,
  with every program it needs; a job file's own servers stay declared whole.
  - Stage 1, built: a job file copies the declaration, and the shared `version` makes
    the copies one service. A definition that changes gets a new `version`;
    `services/hashes.json` and `test_shared_services` hold it to that.
  - Stage 2, not built: a job file says `{ "shared": name }` and Drover fills in the
    rest. It would be a new version of the text.
  - **llvm-cache** is defined, since release 0.11.5: `hold.py` finds the newest install on
    the Desktop (or the one `TB_IDE` names, in Warden's environment), takes the
    starters' lock, uses the server that is there or starts one with four threads,
    registers itself, and leaves when its standard input ends or the server goes. Its
    name is tblaunch's; its version in release 0.11.5 is tblaunch's `lease-v6-t4`, and
    in release 0.11.6 (a server it starts in a job of its own) `lease-v6-t4-2`. **Its lock's pipe
    is made for any number of instances:** made for one, Node's starter is told `EBUSY`
    and throws instead of waiting.
  - **tbbroker** is the other service defined. It runs from this repository's copy of the
    docs repository's executable, which the owner keeps current, behind `hold.py`, a
    holder in Python that is temporary. A broker the service starts outlives the
    service and Warden.
- **Who declares a service** (every job file under the six projects read on 2026-12-08,
  hidden folders too; 848 files): two job files, each in wsl-project's main checkout and
  in its worktree `wsl-project-tbLaunch`. `jobs\landing.job.json` declares `tbbroker` at
  `broker-hold-1` and `llvm-cache` at `lease-v6-t4` (lanes 4, `busy` `start`, and its
  processes say `uses`); `jobs\beta-recheck.job.json` declares `tbbroker` alone. Both run
  the project's own holders (`node tools/broker-hold.mjs`, `tools/llvm-hold.mjs`), not
  the definition here: by name and version their `tbbroker` is the same service as the
  shared one, from a declaration that differs in `run`. **Both files are tblaunch's,
  in either place** (`<session>`'s account; its own job files are under
  `linux\batch` and declare none). **Since 2026-12-08 the worktree's two files take the
  shared `tbbroker` declaration** (`python modules/Warden/services/tbbroker/hold.py`;
  its commit `978dc473`, read here), at the owner's word there, and
  `tools/broker-hold.mjs` is gone. **The main checkout's copies still run the old
  holder** until `tbLaunch` lands there (`<session>`'s account). **By 2026-12-09
  the worktree's job files also take the shared `llvm-cache` declaration** of release
  0.11.5, at `lease-v6-t4` (`<session>`'s account, at the owner's word there; not
  read here). No job file of vitest-project declares
  one; ide-project, win32-project, page and the docs repository have no job file. **The Grep
  tool does not look into hidden folders such as `.claude`,** where wsl-project lives.
- **vitest-project runs vitest under `follows`** (its account, in its
  `docs/lanes-vitest-proposal.md`, not read here).

### The LLVM cache server as a service

Tried to its end under trial Wardens; tblaunch's job file declares it.
`topics/llvm-cache.md`, sections 8a to 8f, has every step, its figures and the declaration.

- **What it is.** twinBASIC's `bin\twinBASIC_win64.exe --cache=1`, from an install
  (`twinBASIC_IDE_BETA_<n>` on the Desktop), found by every compiler through one
  machine-wide pipe. Every install from BETA 1005 to 1052 names the same pipe, v6.
- **Two servers must never be on one pipe:** a second one stays, and the clients are
  answered by the two in turn, each with a cache of its own. A server may be there first,
  started by the docs harness's lease, by tblaunch or by an IDE.
- **So the service is the lease library's holder, not the raw server** (the owner's
  choice): wsl-project's `linux/accept/llvm_lease.mjs`. It takes the lock the server's
  other starters take, uses the server that is there or starts one, and leaves when its
  standard input ends.
- **To know:**
  - a server the holder found is its starter's, in its threads and in its end;
  - a server the holder started ends with the service, also if a run outside Warden
    still uses it; for the shared holder, only since `lease-v6-t4-2`, which puts it in
    a job of the holder's own (before, it lingered 15 s where `python` is the install
    manager's launcher);
  - ended while a client compiles, that build fails ("LLVM cache process has terminated
    abruptly");
  - **the server is the compiler, on its own threads,** and uses nine tenths of a
    build's CPU time. With one thread the builds of every job queue in it. So the
    service says its lanes: the holder's last argument is the server's threads, and with
    `"4"` there the declaration says `"lanes": 4, "busy": "start"` (the owner's choice
    for this service) and each build's process says `"uses": ["llvm-cache"]`;
  - the docs repo's own callers (`tbbuild`, `tbrun`) start an IDE and take a lease of
    their own. Putting them under Warden is the docs repo's port, which this session
    does not start.

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then ask the owner what comes next.** Every order is built to its end and nothing
   waits for the owner's reading. What could come next is below; none of it is started
   without the owner's word.
3. **A new session has none of the old one's scratchpad:** the trial and release scripts
   were there and may be gone. The trials' own files are in `%TEMP%` (listed at this
   file's end), and what each trial showed is in `topics/`.

### Open, none of it ordered

- **System load, what is left** (`topics/system-load.md` sections 5 to 7). It loads
  processors only, and the one fault it was tried on did not show under it: 30 runs of
  30 passed beside 17 lanes of busywork. Two ways to make it bite, neither built:
  busywork that also starts short processes and touches the disk; a raised count above
  the logical processors and two. Not tried: beside a project's real job; a ninja build
  or a process that follows while the lanes change; a job of fixed width beside it; how
  long a spinner takes to rest.
- **A service's lanes, what is left** (`topics/services.md`, its last section). Not
  tried: more than one service with lanes in one job. Not decided: whether a service
  that says `start` should be let above the lanes that system load has raised (seen:
  20 in use of 18).
- **Which Warden a machine gets, what is left** (`topics/which-warden.md`). A logon
  itself is not tried; a run from an older pin still goes under whatever is there; a
  busy older Warden stays; and only the release is compared, not the checkout, so a
  Warden started from this checkout between releases says the older release.
- **A service that dies while jobs hold it** is told to them and not started again for
  them. Whether it should be is not decided.
- **An even share between a job's builds, what is left** (`topics/following-width.md`
  sections 15 to 19):
  - in Warden, the two faults of section 15 are mended (section 20, release 0.11.1) and
    tried on the stand-in beside a second job, three runs on each release: 0.11.1 has
    no time below the share, 0.11.0 had 1.2 to 1.5 s; and on the real tool on
    `follow()`, one run on each: 0.11.1 tells each its share at once, 0.11.0 told each
    its least width for 0.6 s (`%TEMP%\lanes-share-trial`). Between several jobs that each have a build, each is still lowered by all
    that the machine is above its budget;
  - found by that trial, on both releases: beside a job that wants lanes, a pool of
    workers on `follow()` was told one lane fewer at every worker's end. Mended in
    Drover (section 21, release 0.11.2); tried once on the real tool, which was then told
    its width once beside the second job;
  - read and not changed: a lone process that follows has its token offers withdrawn
    and made again at each worker's end (`_on_held`); no lane moves;
  - a real tool on `follow()` came to an even share in each trial, but each was run
    once, beside projects' jobs; on a quiet machine only the run of section 21;
  - nothing checks what a process that follows says against the CPU time it uses.
- **Tests that depend on timing:**
  - the ninja build tests (`Builds` in `test_warden.py`, `Ninja` in `test_drover.py`;
    `topics/ninja-build-flake.md`): `after == 4` still needs the build to have edges
    left when the units end, and the status test reads the state at a fixed 1.0 s. Not
    tried: a real ninja under a forced late token;
  - two that failed once in a full run were looked into and mended on 2026-12-08, the
    tests only. In `test_drover.Follows`, the one that was to speak second counted its
    delay from its own start, and spoke first when the other started late: it now waits
    until the other has been told a width (`FOLLOW_AFTER` in `fixtures/follow.py`). In
    `test_warden.SystemLoad.test_the_jobs_are_told_the_lanes_and_come_down_by_themselves`
    the loaded job was a second late twice (the next entry of this list); the test now
    has 24 units and goes by the last four in order, not by a time;
  - `test_warden.ServiceLanes.test_three_jobs_use_one_service_and_its_lanes_count_once`
    (peak 5, not 4) and
    `test_two_jobs_that_say_different_lanes_for_one_version_keep_the_first_ones` (1 at
    once, not 2) failed once, in a full run that a session's own repeated runs beside it
    had overloaded (a process took 1.4 s to begin), and passed in the next full run
    alone, and in each since. Not explained; a guess for the first is the overdraft
    lane after a wait of 5 s. Their assertions now say the timeline and Warden's
    log. **The owner, 2026-12-09: good enough for now; another failure of either
    is the signal to look,** so tell the owner of one, with its kept output.
    **Nothing is run beside a full run of the tests;**
  - a `ResourceWarning` in the `Services` tests has not come since its race was fixed.
    If it comes back, run the suite with `-v` and `-X tracemalloc=12`
    (`topics/cdr-summary.md`, "Found by repeated runs").
- **The simulator's Drover is quicker than the real one** (found on 2026-12-08 and
  2026-12-09; `topics/cdr-summary.md`, "Found by repeated runs (2026-12-08)"). It offers
  in the same instant as it says `done` or `hello` (`sim/world.py`, `unit_done`,
  `_arrive`); the real one sends two messages, and Warden makes a pass between them.
  Two faults lay in that gap and were mended, in releases 0.11.3 and 0.11.4. No other
  place was looked for where Warden shares lanes between two messages of one Drover.
- **The wait clock and a busy holder,** a candidate from vitest-project: the clock stands still
  while what the job waits for is held by a job whose running units use CPU. It needs
  Warden to know a holder's CPU use, which only Drover measures (`topics/cdr-summary.md`,
  "Found by a port").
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
  process starts as grants; Lookout (the stay-on-top window; `python -m drover status
  --watch` stands in for it); the history store; desktops and ports.
- **Findings that argue against a decision of the owner's** are listed apart in
  `topics/cdr-summary.md`. None is to be acted on without the owner's word.

## The Warden that is running

It runs outside the Claude app, so it stays up when the app closes.

- **It is started at logon** (the owner's choice) by the file
  `lanes-warden.cmd` in the owner's Startup folder
  (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`), whose one line is `@call
  <checkout>\bin\warden.cmd --background`. It starts what this checkout
  holds at that moment. The file is the owner's setting, outside this repository; a
  logon itself has not been tried.
- **With none listening, the first routine run starts one,** from that run's own checkout.
- **A run that finds an older Warden with nothing under it replaces it** (since
  release 0.10.1; `run.py`, `run`; `link.py`, `replaceable`): one of an older
  release than the run's Drover, with no job, no service running and no stop asked, is
  asked to stop, and the run starts one from its own checkout. Only on the usual pipe:
  a Warden on a pipe named by `WARDEN_PIPE` is left. So a
  project's run of a newer pin may replace the Warden started from this checkout, if
  this checkout is behind that pin.

| | |
|---|---|
| What is going on | `bin\drover.cmd status`, or `status --watch`; `status --json` for a program |
| Settings | `%LOCALAPPDATA%\Lanes\warden.json`: `budget` (12), `grace` (30), `temp` (`C:\lt`), and `silence` (300 if the file does not name it, and it does not). Read at start and on `bin\warden.cmd --reload` |
| Log | `%LOCALAPPDATA%\Lanes\warden.log`. Look for `CRASHED` (Warden ended) and `FAULT` (one job's connection was ended) |
| Services' output | `%LOCALAPPDATA%\Lanes\services\<name>.log` |
| Temporary folders | `C:\lt\`, emptied when Warden starts; nothing else may use it. On `C:` because wsl-project's goldens need `TEMP` there |
| Start, stop | `bin\warden.cmd --background`, `--stop`, `--abort`. **`--stop` lets the jobs under it finish, takes no new job, and exits when the last has gone.** **`--abort` ends Warden and every job under it at once** |

- **A change in `python/warden/` reaches the running Warden only by a stop and a start.** A
  change in `python/drover/` needs nothing.
- **How a restart is done,** at the owner's word only: ask the project sessions that use Lanes (`<session>`,
  `<session>` and `<session>`) to let their
  jobs finish, start none and say so; check `status` for zero jobs; then `bin\warden.cmd
  --stop` and `bin\warden.cmd --background` from this checkout; check `status` for the
  release; and tell those sessions it is up. `--stop` refuses a new job and ends none, so
  with zero jobs in `status` the stop need not wait for their answers (done so on
  2026-12-08; none had answered).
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
  `WARDEN_PIPE`), which uses no settings file.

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
- `cd python`, then `python -m unittest discover tests`: 234 tests, about 460 s on a quiet machine and 500 s on a full one. One starts WSL
  and runs only with `DROVER_TEST_WSL=1`; five need a ninja of 1.13 or later and find Visual
  Studio 18's by themselves; three start a Warden outside the app through WMI and end it.
  `-k test_warden.Services` runs one class.
- **With `-W always::ResourceWarning` a full run gives no warning; keep it so.** Count the
  warnings in the kept output (`ResourceWarning`) before saying that a run passed, and before
  a commit or a tag that rests on it: never chain the commit to the run.
- **No source file is swapped under a running suite:** the tests start processes that import
  the code from disk. To show a test failing on the code before, run it on a copy: `git
  archive HEAD python | tar -x -C <scratch>`, copy the new test file over, and run it there.
- `cd sim`, then `python -m unittest test_scenarios`: 42 scenarios over the same `dispatch.py`,
  about 10 s. A new scenario is shown to fail on the old dispatcher before it is kept.
- `cd node`, then `npm test`: 7; one starts `python -m drover run --alone` on a real Node process.
- To test a change of the budget under a job inside a test, give the test's Server a settings
  file (`server.settings_path`) and send `{"t": "reload"}`.
- The projects' jobs may fill the lanes while the tests run. The tests' own Wardens do not
  see them, so a test that depends on timing can fail under that load. **A test that fails
  only in a full run is looked into before it is called a timing test:** one such was a
  fault in Drover, found by reading what the job had said.
- The `SystemLoad` tests set the raised count to four, and start real spinners.

## Releases

- **Each version of the text added fields and took nothing away.** A new field is a new `minor`,
  a fix or a change of wording a new `patch` (`spec/README.md`, "Versions", which also has what
  each version added). Drover speaks 0.1 to 0.11; `drover.process` says 0.11 and
  `node/drover.mjs` 0.3 (its `follow()` is of 0.9 and sends no version). A job file says the
  version of the newest field it uses: `services` 0.2, `sets` 0.3, `mode` on a tree request
  0.6, `limits.wait` 0.7, `follows` 0.9, a service's `lanes` and `busy` and a process's
  `uses` 0.10, the resource `system-load` 0.11.
- **The owner names each release** ("Commit and tag 0.9.4"). That word covers the commit, the
  tag and telling the project sessions that use Lanes. It does not cover a restart of Warden, and it does not
  approve the session's choices, which are listed and put to the owner.
- **A fix that changes nothing a project can see** may be committed with no release, if the
  owner says so; the projects get it when they next move their pin.
- **What a release commit touches:** the release number in the root `README.md`,
  `python/README.md`, `node/README.md` where it names one, `python/drover/__init__.py` and
  `python/warden/__init__.py` (`VERSION`, and `SPEC` and `SPEAKS` for a new version of the
  text) and several places in `spec/README.md` (the status, the table's head, the two lines of
  the `status --json` example, the line `status` prints, "This release"); the table "What
  works" there; whatever says "not released" or "not yet in a release" in `spec/`, `python/`,
  `topics/` and this file; the "As built" lines of the design; `topics/owner-decisions.md`;
  and, for a new version of the text only, the tests that name the version (`test_drover.py`:
  the `listed` line, `test_versions`, and the version that is refused as too new, in
  `test_versions` and in `test_mistakes`). The tag is annotated, `spec-X.Y.Z`.
- **The order:** the edits, then all three suites on that tree with their output kept, then
  the count of warnings read, and only then the commit and the tag.
- **There is no release 0.1.3.**
- A project that pins a tag needs it on origin only if its submodule's URL is the remote one;
  wsl-project and vitest-project use the local path (`modules/Warden` in each).

## What a session should know

- **Not built:** Lookout; history and anything that needs it (`expect`); CPU time and CPU limits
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
  - a holder that hangs with no wall limit keeps a job that waits for its lanes waiting until
    someone looks at `status`;
  - the time before Warden's `waiting` message, a wait with no unit ready and the wait for
    `welcome` all count toward the default 30 minutes;
  - a job that declares a service differently waits while jobs use the other one;
  - a service that neither reads its standard input nor has a `stop` command lingers 10 s
    after its hold-on time, and a job that waits for another declaration of it waits that
    much longer;
  - a service run as `python` on this machine (the install manager's launcher) has
    what its interpreter starts outside Warden's job, under every release: the launcher
    puts the interpreter in a job with `SILENT_BREAKAWAY_OK` (`topics/llvm-cache.md`
    section 8h). A service's own program has to hold such a child in a job of its own,
    as the cache holder does since `lease-v6-t4-2`. Not checked: Drover's units run as
    `python` (their children's children would outlive Drover's job). Release 0.11.5
    closed another gap, a child of a service's first milliseconds;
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
  gives the names in force; they carry the project's name and a number. On 2026-12-08 three are told of releases
  and asked to hold for a restart: `<session>`, `<session>` and `<session>`
  (which ports tblaunch). The docs session `<session>` is not, until the owner says it
  uses Lanes. The number changes when the owner clears a session, and a name may also
  pass to a new session with none of the old one's messages (seen that day for two of
  them). When two sessions carry one project's name, ask the owner which is the one to
  tell. A sent message is in the session's inbox, not read: none of that day's nine was
  answered. Write each message
  to stand on its own. What they report is their account, not a checked fact, and a tag, a
  setting or a restart they ask for still needs the owner's word here. This session answers
  their questions and tells them of releases; it starts and coordinates no port. The Warden on
  this machine is theirs too.
- **Their messages, and the owner's answers, can arrive in the middle of other work.** When what
  an approval covers is not certain, say how it was read and ask about the rest.
- **Traps for a session:**
  - **A session starts no bare process to load the machine** (the owner, 2026-12-08,
    after a session ran 40 busy processes outside Warden). Load, when a trial needs it,
    is a job of many units that each spin a processor for about ten seconds, run under
    Warden. Drover's processes run below normal priority, so busy processes at normal
    priority starve every job: a 2 s job took 100 s.
  - **A step the owner has held is not let go by a general word.** After "Not yet. I'll let you
    know when.", a later "continue" was read as the word for the step, and the app's permission
    check refused the run. Ask what is meant, and wait for a word that names the step.
  - A check that the machine is quiet goes stale in seconds: a project's job filled the lanes
    half a minute after one.
  - A loop that waits for a line in a log matches the same line of an earlier run, if it reads
    more than the lines written since it began.
  - A test that forces a fault has to be shown to fail on the code before. Two passed there at
    first: one delayed a `Jobserver.put` of no token, and one's stand-in read the end of an
    empty standard input, left, and nobody looked.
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
    needs (`name`, `used`, `seen`): it is one long function. A process with `uses` was
    named after its service that way, and only a real run's result record showed it.
  - A PowerShell function that returns a list of one hashtable returns the hashtable:
    wrap it in `@( )` where it is used, or `ConvertTo-Json` writes an object.
  - A licence key is never looked up, printed, logged or stored (the projects' rule). tblaunch
    reads it by itself.
- **Out of date in their wording, good for their facts:** `topics/design-review.md`, the two
  `topics/fit-*.md` files other than `fit-ide-project-flag.md`, `topics/plan-wsl-project.md`, the
  early sections of `topics/warden-slice.md`, sections 1 to 10 of
  `topics/following-width.md` (the draft; its section 11 and the spec are what was built), and
  sections 1 to 9 of `topics/llvm-cache.md` where sections 8a to 8f say otherwise.
- **Left behind in `%TEMP%`, harmless:** `%TEMP%\drover\`, `%TEMP%\lanes\`,
  `%TEMP%\drover-ninja-toy\`, `%TEMP%\envprobe\`, `%TEMP%\fwt\`, `%TEMP%\lanes-llvm-trial*`, `%TEMP%\llvm-wt*`,
  `%TEMP%\lanes-old-warden-trial\`, `%TEMP%\old-wt*`, `%TEMP%\lanes-broker-trial\`, `%TEMP%\lanes-load-trial\`,
  `%TEMP%\broker-wt*`, `%TEMP%\lanes-replace-trial\`,
  `%TEMP%\lanes-follow-trial\`, `%TEMP%\follow-wt*`, `%TEMP%\lanes-even-trial\`,
  `%TEMP%\even-wt*`, `%TEMP%\lanes-share-trial\`, `%TEMP%\share-wt*`,
  `%TEMP%\lanes-llvm997-trial\`, `%TEMP%\llvm997-wt*`, and the sessions' scratchpads.

## How the owner wants this worked

- **Ask, do not assume.** The owner's cardinal rule: "do not assume, ask me instead, and always feel
  free to suggest better/different options as you see fit." Opinions, gripes and pushback are
  wanted.
- **One question at a time** when several are open, each with what is built, what weighs on it,
  its options and a recommendation. The owner answers in a few words, and sometimes against the
  recommendation.
- **Record decisions in the owner's words**, with the date, in `topics/owner-decisions.md`, at
  once, with the options put and how the answer was read; say so plainly when one reverses
  another. Read its first section before changing the design.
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
`topics/owner-decisions.md` (its first section lists what was reversed; its last entries are the
newest), `spec/README.md` and the two spec files, `python/README.md`, `topics/services.md`,
`topics/dispatch-sim.md`, then the three design files (design-server sections 4, 5, 8, 12 and 13
first). `topics/warden-slice.md` has the account of each cut of the prototype;
`topics/cdr-summary.md` has what the reviews and the ports found; `topics/following-width.md`
has the width that follows the lanes, and in its section 20 the even share in Warden; `topics/system-load.md` has the load Warden makes
for a job that asks for it, and its trial; `topics/which-warden.md` has the logon entry and
the replacement of an idle older Warden; `topics/shared-services.md` has the services
defined here for every repository; `topics/llvm-cache.md` has the cache server and its
trials as a service; `topics/tbbroker.md` describes the other existing service.
