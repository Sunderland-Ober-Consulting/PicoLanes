# Test resources: sharing one machine between test suites

## The problem

Several projects on this machine have test suites and builds, written in Python, Node.js and others.
Each behaves as if it had all the cores to itself. That is true only while it is the only one
running, and with four to six sessions working at once it rarely is. The machine has 8 cores and 16
logical processors and 63 GB of memory; WSL 2 (Ubuntu 24.04, 8 GB, no processor cap) runs on it too.

The owner's words (2026-11-27): "my UX as a developer is really suffering from runaway resource
use, or - just as often - from long serial test suites."

This repository holds the answer to that: a machine-wide server that hands out processors and
locks, a shared runner, the specification projects write against, and the record of how it was
decided. **This file says how things are and what is open. How they came to be is in `git log`
and in `topics/owner-decisions.md`, and is not repeated here.**

## The projects in scope

| Project | Notes |
|---|---|
| `<project>` | the docs site: `build.bat`, `check.bat`, `test.bat`, `examples.bat`, `package-tests.bat`, the add-in and IDE lanes; tools in Node.js |
| `<project>\.claude\wsl-project` | a separate repository: the PE loader for Linux, its batch checks, tests in Python with ctypes, run on Windows and in WSL. **Ported; runs under Warden daily** |
| `<project>` | a native Windows IDE and compiler in C: MSVC and ninja, tests under a Python runner |
| `<project>` | a misnomer: the project is about DSL; TypeScript and vitest. **Being ported, in phases (its `docs/lanes-arc.md`); its jobs run under Warden** |
| `<project>` | a Win32 application in C: CMake, ninja and MSVC, tests in Python |
| `<project>` | a small vitest project in maintenance |

`O:` is a `subst` of `D:\OCP`. Each project's own instructions (its `CLAUDE.md`, `WIP.md`,
`RESUME.md`) bind any work done in it, the rules for running its tests included. Read them before
running anything there. The inventory of 2026-11-27 is in `topics/project-*.md` and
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
  there as it starts and then not until an edge ends. Under Warden (since release 0.9.3)
  Drover offers them with the build's unit (`with`), Warden names those it grants in the
  unit's `go` (`tokens`) and says `first_tokens` in `welcome`; a Drover of 0.9.3 refuses a
  job that has a ninja build under a Warden that does not say it, with exit code 2.
  `PROTOCOL` is unchanged, so an older Drover runs under the new Warden as before. Alone
  (since release 0.9.4), Drover makes the build's process at the end of the pass that started it,
  after its tokens are put (`run.py`, `_bear`). `topics/ninja-build-flake.md`;
  `design-protocol.md` section 2.
- **A width that follows the lanes** is a plain process with a `width` and `"follows": true`,
  for a tool that is not ninja (`spec/job-file.md` section 6c; `run.py`, `Follower`). It
  starts at its least width. Drover tells it each new width in a line `@drover {"width": n}`
  on its standard input, and it answers `@drover {"held": k, "width": n}`. Its unit holds its
  least lanes; each lane above them is a token, as a ninja build's is, and comes back only at
  the process's own word. One that says it holds more than it was told is ended, exit code 2.
  `follow()` in `node/drover.mjs` is the process side for Node.js. Warden has no code for it.
- **A service's standard input** (since release 0.9.4) is a pipe that Warden keeps open while
  the service is wanted and closes to ask it to leave; the `stop` command, if there is one,
  is run as well, and either way the service has 10 s before its tree is ended
  (`services.py`, `_let_go`, `_stop`; a run alone does the same). So a program that holds
  something while its input stays open is a service as it is. **The LLVM cache server is
  declared through such a program,** the lease library's holder, which looks under the
  starters' lock before it starts a server: a second server on the taken pipe stays and
  takes every other client (`topics/llvm-cache.md`, sections 8a to 8e).
- **An `mspdbsrv.exe` of the job's own:** Drover sets `_MSPDBSRV_ENDPOINT_` for every Windows
  process to the last part of the job's folder, unless the job file's `env` names the
  variable (`spec/job-file.md` section 7; `run.py`, `_env`). MSVC's `cl /FS` then starts its
  server inside the job and shares it with no other job. Not in WSL, and not for a service.
  Since release 0.9.2. `topics/mspdbsrv.md` has the probe and what was built.
- **The contract** for projects is `spec/` (`job-file.md`, `droverish.md`, and in `README.md` the
  table "What works" and the versioning rules). Where `spec/` and `topics/` differ, `spec/` is
  right. The design is draft 7 in `topics/design-server.md`, `design-runner.md` and
  `design-protocol.md`, approved by the owner; each section begins with "As built".

## Where things stand (2026-12-06)

- **The spec is at version 0.9, released as `spec-0.9.4`.** The newest field in the text
  is the width that follows the lanes (`spec-0.9.0`, `25afbff`). Release 0.9.1 is a fix in
  Drover, found by vitest-project: under Warden a unit that waits for a resource no longer keeps a
  copy's free place from the units listed after it. Release 0.9.2 is the job's own
  `mspdbsrv` endpoint: Drover changed, and a paragraph of `spec/job-file.md` section 7.
  Release 0.9.3 is the build's first tokens under Warden: Drover and Warden changed, and
  nothing in the text. Release 0.9.4 (the owner: "Commit and tag 0.9.4", 2026-12-06) is a
  service's standard input, with two paragraphs in `spec/job-file.md` section 6b and no
  field, and the two fixes made after 0.9.3: a run alone makes a ninja build's process
  after its first tokens are put (`af8622c`), and only Warden's serving thread ends the
  services (`e50db71`).
- **The Warden on this machine is still release 0.9.3**, budget 12, started from this
  checkout at `e83f550`: **it has not been restarted for release 0.9.4**, which changes
  Warden's code, and until it is no service on it gets a standard input. The restart is
  the owner's word. `bin\drover.cmd status` gives its process and its jobs.
- **Both ported projects were pinned at `spec-0.9.3`** (wsl-project and vitest-project; the owner's
  word of 2026-12-04, and read that day in each main checkout: `modules/Warden` at
  `e83f550`; wsl-project's worktrees were not looked at). Moving a pin is the owner's
  word in those sessions. Of the two wsl-project sessions listed that day, the owner named the one to
  tell ("No, only 20"); the numbers change, so ask again when two are listed.
- **Approved by the owner:** every choice in the job's own `mspdbsrv` endpoint ("All
  choices approved"), the twelve inside release 0.9.3 ("Approve all"), and the five in
  the two fixes committed after it, the run-alone fix and the services fix ("Approve all
  five"), all 2026-12-04; and how the `Builds` tests were changed ("Approve, correct
  them"), on a check by reading that bore out what `topics/ninja-build-flake.md` says of
  the code and could check none of its runs, whose output was not kept.
- **Proposed, not yet approved by the owner** (`topics/owner-decisions.md`, the last
  entries): the session's own notes in that write-up, and its four choices in making
  `test_drover.Ninja` sound.
- **Ordered and begun: a first real service, the LLVM cache server.** What reading found
  is `topics/llvm-cache.md`, section 8a. **Step 1 is run** (section 8b, 2026-12-05): a
  trial Warden on a pipe of its own started BETA 1052's server with `--keepalive=1`, a
  client of ours registered, and Warden ended it at its hold-on time. **Step 2 is run**
  (section 8c): one LLVM build with wsl-project's tblaunch 17.0 on BETA 1052 found
  Warden's server, started none and passed. Nothing in Warden or Drover was changed for
  either. Not shown: a second server on the taken pipe, a server that was there first,
  the threads against the lanes, the docs repo's own callers. Each further step needs
  the owner's word. **Step 3 is run** (section 8d, 2026-12-06, at the owner's "Run the
  probe"): a second server started on the taken pipe stays, and the clients are answered
  by the two in turn. So two servers must never be on one pipe, and Warden as built does
  not look for one it did not start. **The owner's answer** (2026-12-06): the service is
  the lease library's holder ("Lease holder"), which looks under the starters' lock;
  and since that holder leaves when its standard input ends, Warden keeps every
  service's standard input open and closes it to ask the service to leave ("Warden
  keeps stdin open", "Every service"). **That is release 0.9.4**
  (`topics/services.md`, "A service's standard input"; `spec/job-file.md` section 6b);
  its nine choices are approved ("I approve all nine choices."). **Step 4 is run**
  (section 8e): wsl-project's `llvm_lease.mjs`, as it is, was the service under a trial
  Warden, with no server there and with one there first; in both the build found one
  server and the holder left within a second of its input being closed. Left: the
  restart of the machine's Warden; the threads against the lanes; the docs repo's own
  callers, which is the docs repo's port and not this session's to start. **A trap seen on the way:** "continue", after the owner had held a step, was
  read as the word for it, and the app's permission check refused the run; ask what is
  meant. And check that the machine is quiet just before any such run: a job of
  wsl-project's filled the lanes half a minute after one check.
- **Nothing is in progress or half built.** The working tree was clean when this was written.
- **`main` may be ahead of `origin/main`,** and whether the tags are pushed cannot be seen from
  a session. The owner pushes.
- **Expected next from outside:** vitest-project has not yet run vitest under `follows`. Its allocator
  (`src/testing/jobs/server.ts`) has to take a number of slots that changes, which is its own
  work; what it finds comes here as findings. `topics/following-width.md` has the design, its
  answer to it, and what was built.

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then ask the owner what comes next.** The owner's order is built to its end. What could
   come next is below.

### Open, none of it ordered

- **A following width, not tried:** inside WSL; beside a ninja build in the same job. Two such
  processes in one job ran once by hand, and the first to speak got the larger share. Nothing
  checks what such a process says against the CPU time it uses.
- **The ninja build tests** (class `Builds`) failed under heavy load by their own
  assumptions about timing and were made sound (`topics/ninja-build-flake.md`, by its own
  session; whether the failure first seen was one of these is inferred). Its finding about
  Drover is answered, under Warden and alone ("The system in one page"). Not tried: a real
  ninja under a forced late token; the forcing was run on the fake build only.
  `test_drover.Ninja` was made sound the same way on 2026-12-05 (`build_beside_units`:
  `delay` waits for three edges at once, each unit for three units at once); its old
  form was not shown to fail under a forced load. In both classes `after == 4` still
  needs the build to have edges left when the units end.
- **The `ResourceWarning` of the `Services` tests is explained and its race fixed, but not
  shown gone.** It came in three full runs of that day, with clean runs between them, and
  one traced run since the fix gave none. If it comes back, run the suite with `-v` and
  `-X tracemalloc=12`: the warning then names its test and where the process was started.
  `topics/cdr-summary.md`, "Found by repeated runs", has the account.
- **The wait clock and a busy holder,** a candidate from vitest-project that was not chosen: the clock
  stands still while what the job waits for is held by a job whose running units use CPU. It
  needs Warden to know a holder's CPU use, which only Drover measures
  (`topics/cdr-summary.md`, "Found by a port").
- **What CPU limits left:** CPU time inside WSL (a cgroup for each process, best with containment
  there); Warden's default limits for a job that names none; the limit from history.
- **Which Warden a machine gets:** the first run that finds none starts one from its own
  checkout, so a project pinned at an older tag brings up an older Warden after a restart of the
  machine. `status` shows the release, and a run under an older Warden warns. Whether more should
  follow (a run replacing an idle older Warden) is not decided.
- **vitest-project's wishes, recorded only:** a CPU limit set by the caller for one run; an option for
  Drover to echo a passing process's output; the lanes in use when a unit was released (Z14).
- **The owner's rule for short units,** as relayed by vitest-project: units of a few seconds may run at
  unlimited width, each released by Warden; longer units need a limited width. To settle: whether
  "CPU availability" means Warden's count of lanes or measured load, and that only its even
  share keeps one job's long units from filling the lanes.
- **The vitest gate** (a file per unit, the reserved `ready` line; `design-runner.md` section
  6.3) is vitest-project's phase 405 and ends in its proposal to this repository.
- **A first real service.** Services were tried on a stand-in only. The LLVM cache server is the
  obvious first; running it means running something from the docs repo, which needs the owner's
  word. Whether a service that dies should be started again is to be looked at then.
- **`mspdbsrv`, what is left** (`topics/mspdbsrv.md`): ide-project needs nothing (`/Z7`).
  win32-project's `tools/build.py` drops Drover's variable as it drops `MAKEFLAGS`, and has
  to pass it through, in its own session. Not tried: the variable under a real ninja build
  inside a job; two toolsets in one job; whether `link` uses a running server. `mspdbsrv` as
  a Warden service was tried and works as built, for a job file that wants it.
- **The other cuts, none chosen:** a Warden that can be restarted under running jobs; process
  starts as grants; Lookout (the stay-on-top window; `python -m drover status --watch` stands in
  for it); the history store; desktops and ports.
- **Findings that argue against a decision of the owner's** are listed apart in
  `topics/cdr-summary.md`. None is to be acted on without the owner's word.

## The Warden that is running

It runs outside the Claude app, so it stays up when the app closes. It is not started at logon:
the first routine run after a restart of the machine starts one, from that run's own checkout.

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
- **How a restart is done,** at the owner's word only: ask both project sessions to hold and
  say so, check `status` for zero jobs, then `bin\warden.cmd --stop` and
  `bin\warden.cmd --background` from this checkout, check `status` for the release, and tell
  both sessions it is up.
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

## Tests

- **Every run of the tests keeps its full output in a file** (the owner: "Let's ensure we
  won't run builds without keeping the full output. It can waste quite a bit of time."). Send
  both streams to a file in the scratchpad or `%TEMP%`, one file for each run, and read the end
  of the file afterwards; never pipe a run through `tail` or `Select-Object -Last`. A failure
  that comes once in ten runs is otherwise lost.
- `cd python`, then `python -m unittest discover tests`: 173 tests, about 260 s. One starts WSL
  and runs only with `DROVER_TEST_WSL=1`; three need a ninja of 1.13 or later and find Visual
  Studio 18's by themselves; two start a Warden outside the app through WMI and end it.
  **With `-W always::ResourceWarning` a full run gives no warning; keep it so.** Count
  the warnings in the kept output (`ResourceWarning`) before saying that a run passed, and
  before a commit or a tag that rests on it: never chain the commit to the run. Release
  0.9.3 was tagged on a run with four, read only afterwards.
- **No source file is swapped under a running suite** (a `git stash` to show a test
  failing on the old code): the tests start processes that import the code from disk.
- `cd sim`, then `python -m unittest test_scenarios`: 31 scenarios over the same `dispatch.py`,
  about 10 s. A new scenario is shown to fail on the old dispatcher before it is kept.
- `cd node`, then `npm test`: 7; one starts `python -m drover run --alone` on a real Node process.
- To test a change of the budget under a job inside a test, give the test's Server a settings
  file (`server.settings_path`) and send `{"t": "reload"}`.
- The projects' jobs may fill the lanes while the tests run. The tests' own Wardens do not
  see them, so a test that depends on timing can fail under that load.

## Releases

- **Each version of the text added fields and took nothing away.** A new field is a new `minor`,
  a fix or a change of wording a new `patch` (`spec/README.md`, "Versions", which also has what
  each version added). Drover speaks 0.1 to 0.9; `drover.process` says 0.9 and
  `node/drover.mjs` 0.3 (its `follow()` is of 0.9 and sends no version). A job file says the
  version of the newest field it uses: `services` 0.2, `sets` 0.3, `mode` on a tree request
  0.6, `limits.wait` 0.7, `follows` 0.9.
- **The owner names each release** ("Commit and tag 0.9.0"). That word covers the commit, the
  tag and telling both project sessions. It does not cover a restart of Warden, and it does not
  approve the session's choices, which are listed and put to the owner.
- **A fix that changes nothing a project can see** may be committed with no release, if the
  owner says so; the projects get it when they next move their pin.
- **What a release commit touches:** the release number in the root `README.md`,
  `python/README.md`, `node/README.md` where it names one, `python/drover/__init__.py` and
  `python/warden/__init__.py` (`VERSION`, and `SPEC` and `SPEAKS` for a new version of the
  text) and several places in `spec/README.md`; the table "What works" there; the "As built"
  lines of the design; `topics/owner-decisions.md`; and the tests that name the version
  (`test_drover.py`: the `listed` line, `test_versions`, and the version that is refused as too
  new, in `test_versions` and in `test_mistakes`). The tag is annotated, `spec-X.Y.Z`.
- **There is no release 0.1.3.**
- A project that pins a tag needs it on origin only if its submodule's URL is the remote one;
  wsl-project and vitest-project use the local path.

## What a session should know

- **Not built:** Lookout; history and anything that needs it (`expect`); CPU time and CPU limits
  inside WSL, Warden's default limits and the limit from history; desktops and ports; process
  starts as grants; a Warden restarted under running jobs; Warden's clocks that leave out a gap
  (but the one for a Drover's silence), and its raised priority; the cycle check for what a
  process holds; pause; `--rerun`; the vitest plug-in; the `node --test` layer; `slots` in
  `node/drover.mjs`; containment inside WSL (a Linux process that left its session survives its
  `wsl.exe`); a service for a WSL process; a ninja jobserver inside WSL (Ubuntu's ninja is
  1.11.1); any use by Drover of what `welcome` says about a shared service that differs.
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
  - a service is put in its job object just after it starts, so a child of its first
    milliseconds could escape;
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
  docs repo's IDE lanes, vitest-project's vitest gate and win32-project's build do not fit yet. The docs
  repo needs `services`.
- **Not chosen:** Warden's final language and its history store; how Drover is installed so that
  every session finds it (today: the repository as a submodule at a tag); which ninja each
  project builds with.
- **Every figure in design-server section 4 is the designer's guess** but the budget and the
  allowance, which are the owner's.
- **Other sessions write to this one,** and it to them, with the SendMessage tool. `ListAgents`
  gives the names in force; they carry the project's name and a number (`<session>`,
  `<session>`), and the number changes when the owner clears a session. When two sessions carry
  one project's name, ask the owner which is the one to tell. Write each message to stand on
  its own. What they report is their account, not a checked fact, and a tag, a setting or a
  restart they ask for still needs the owner's word here. This session answers their questions
  and tells them of releases; it starts and coordinates no port. The Warden on this machine is
  theirs too.
- **Their messages, and the owner's answers, can arrive in the middle of other work.** When what
  an approval covers is not certain, say how it was read and ask about the rest.
- **Traps for a session:**
  - Git Bash turns `\\.\pipe\x` into something else, and a Python script in a here-document can
    lose a backslash at a line's end and has every doubled backslash halved, in a quoted
    here-document too. Give pipe names in PowerShell; write a script that edits files with
    the Write tool into the scratchpad, and run it. A file with CRLF line ends
    (`topics/owner-decisions.md`, `run.py`) keeps them only if the script writes them.
  - A test that forces a fault has to be shown to fail on the code before. One that delayed
    `Jobserver.put` passed on the old code at first, because the first put was of no token.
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
    good.
- **Out of date in their wording, good for their facts:** `topics/design-review.md`, the two
  `topics/fit-*.md` files other than `fit-ide-project-flag.md`, `topics/plan-wsl-project.md`, the
  early sections of `topics/warden-slice.md`, and sections 1 to 10 of
  `topics/following-width.md` (the draft; its section 11 and the spec are what was built).
- **Left behind in `%TEMP%`, harmless:** `%TEMP%\drover\`, `%TEMP%\lanes\`,
  `%TEMP%\drover-ninja-toy\`, `%TEMP%\envprobe\`, `%TEMP%\fwt\`, `%TEMP%\lanes-llvm-trial*`,
  and the sessions' scratchpads.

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
  where what was built differs from what the owner approved.
- **Orchestrate.** The session's own model makes the decisions and inferences; reading and trial
  work goes to agents, each on a model fit for its work (inventories, probes and comparisons on
  Opus, web surveys on Sonnet). Small changes of a few functions the session has made itself, and
  the owner has not objected. Briefs for agents restate each project's own rules, and say that a
  project is read with the reading tools only.
- **Check an agent's or another session's claims before repeating them as fact**, and say which
  were checked.
- **Nothing is run in a project** without the owner's word, and nothing there is edited.
  **Running any project's suite needs the owner's word.**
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
has the width that follows the lanes; `topics/tbbroker.md` and `topics/llvm-cache.md` describe
the two existing services.
