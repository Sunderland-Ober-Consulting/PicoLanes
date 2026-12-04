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
decided. History is in `git log` and in `topics/owner-decisions.md`; this file says where things
stand and what comes next.

## The projects in scope

| Project | Notes |
|---|---|
| `<project>` | the docs site: `build.bat`, `check.bat`, `test.bat`, `examples.bat`, `package-tests.bat`, the add-in and IDE lanes; tools in Node.js |
| `<project>\.claude\wsl-project` | a separate repository: the PE loader for Linux, its batch checks, tests in Python with ctypes, run on Windows and in WSL. **Ported; runs under Warden daily** |
| `<project>` | a native Windows IDE and compiler in C: MSVC and ninja, tests under a Python runner |
| `<project>` | a misnomer: the project is about DSL; TypeScript and vitest. **Being ported, in phases (its `docs/lanes-arc.md`)** |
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
- **Resources** are held for a unit, a process or the job. Since release 0.6.0 a job holds its
  checkout, or a named resource, exclusively or shared for its whole run (`mode`).
- **A cycle of jobs** (since release 0.8.0): jobs that each hold for their whole run what
  another's units wait for. Drover says `stuck` when for a second nothing of its job has run
  or could start but by a grant, and `unstuck` after; Warden (`dispatch.py`, `cycle`;
  `server.py`, `_cycle`) finds a set of such jobs and refuses the units on offer of the one
  whose `stuck` came last. Those are not run, the job ends with exit code 1, and the others
  go on. Only a header's `needs` count: what a process holds is not built.
- **Limits:** CPU time and wall time per unit and per job (CPU on Windows only), and since release
  0.7.0 a wait limit: a job that waits with nothing of its own running is ended after
  `limits.wait` seconds, 30 minutes if it names none, never if it says `null`; exit code 4.
  Since release 0.7.3 those 30 minutes leave out the time the job waits for lanes alone (as
  Warden's `waiting` message says it); a limit the job file names covers every wait.
- **A client that does not read** (since release 0.7.2): each of Warden's connections has a
  queue and a thread that writes it. A client whose message has stood unwritten for 60 s is
  shown in `status` as not reading; after 60 s more its connection is closed and its job is one
  that lost its connection. The file work, the log among it, stays on Warden's loop.
- **A silent Warden** (since release 0.7.1): Drover pings every 5 s from its main loop, says so
  after 10 s without a word from Warden, and ends its job with exit code 3 after 5 minutes of
  silence. Its sends never block, and its wait clock stands still meanwhile. The figures are
  constants in `python/drover/run.py`.
- **A Drover that hangs** (since release 0.7.4). While it ends its job: each step of the ending
  has 15 s, and a step that takes longer has Drover's own watchdog (`run.py`, `Watchdog`) say
  so on standard error and end the process. While it runs: a Drover that has pinged and then
  sends Warden nothing, its connection whole, is shown in `status` after 60 s and ended by
  Warden (`server.py`, `_silence`) after `silence` seconds, 300 unless the settings say
  otherwise, `null` for never. A Drover that never pinged (before 0.7.1) is not judged.
- **A ninja build** is a plain process marked `"tool": "ninja"`: Drover is its jobserver. This
  needs ninja 1.13; Visual Studio 18's is 1.13.2, at
  `C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe`.
- **A width that follows the lanes** (since release 0.9.0) is a plain process with a `width`
  and `"follows": true`: Drover tells it its width in `@drover {"width": n}` lines and it
  answers `@drover {"held": k, "width": n}`. Its unit holds its least lanes; each lane above
  them is a token, as a ninja build's is, and comes back only at the process's own word.
- **The contract** for projects is `spec/` (`job-file.md`, `droverish.md`, and in `README.md` the
  table "What works" and the versioning rules). Where `spec/` and `topics/` differ, `spec/` is
  right. The design is draft 7 in `topics/design-server.md`, `design-runner.md` and
  `design-protocol.md`, approved by the owner on 2026-12-04; each section begins with "As built".

## Where things stand (2026-12-04, night)

- **The spec is at version 0.9, released as `spec-0.9.0`.** Version 0.9 adds `follows`: a
  plain process with a `width` whose width follows the lanes while it runs, for a tool that
  is not ninja (`spec/job-file.md` section 6c; `topics/following-width.md`, section 11 for
  what was built). It starts at its least width, is told wider and narrower ones in `width`
  lines on its standard input and says what it holds in `held` lines; one that holds more
  than it was told is ended, exit code 2. It is in the checker, in Drover (`run.py`,
  `Follower`) and in `node/drover.mjs` (`follow()`). The owner chose its shape, channel and
  breach rule, approved the draft and then the session's choices in building it ("It
  stands", the first width being always `least` among them); vitest-project said it fits (the
  draft's section 9). Before it, 0.8.0 (the cycle check) and four patches after 0.7.0.
- **`main` and `origin/main`:** the owner had pushed up to `dc86110` when release 0.9.0 was
  committed. Whether the tags are pushed cannot be seen from a session. The owner pushes.
- **The Warden on this machine is release 0.8.0, one release behind**, process 38052, started
  from this checkout on 2026-12-04 at 17:16 at the owner's word ("Yes, restart"), budget 12.
  **Release 0.9.0 changed nothing in Warden but its release number, so it serves a
  following width as it is;** a run from this checkout says that its Warden is older. A
  restart is the owner's word and was not given. It has the watchdog and the cycle check;
  `silence` is 300 s, the settings file not naming it.
- **Nothing is in progress, nothing is half built, and nothing is marked proposed.**
- The owner approved the session's choices in releases 0.5.1, 0.6.0, 0.7.0, 0.7.1, 0.7.2 and
  0.7.3 and in the watchdog of 0.7.4 and the cycle check ("They stand", eight times).
- **The projects' pins**, by their own messages, not checked: wsl-project's main checkout at
  `spec-0.7.3` since 2026-12-04 (its commit `55cfeaaf`; its worktree `wsl-project-pf3` too),
  with 0.7.4 noted and not pinned; vitest-project at `spec-0.8.0` (its message of that night; checked
  by `git describe` in its submodule),
  with `"limits": {"wait": null}` in every job file, so 0.7.3 changes nothing for it. Moving a
  pin is the owner's word in those sessions. Both were told of every release up to
  `spec-0.8.0` (`<session>` and `<session>`; `<session>` was not written to); who
  was told of `spec-0.9.0` is in the last entries of `topics/owner-decisions.md`.

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then ask the owner what comes next.** The owner's order is built to its end. Nothing of
   it is open. What could come next is under "Open, not in the owner's order".
3. **Done on 2026-12-04, in this order:** the rounding flake in the CPU-time test; the pings
   (0.7.1); the small stale texts; Warden's sends (0.7.2) and the restart; the default wait
   limit (0.7.3); the watchdog (0.7.4) and the restart; the cycle check (0.8.0) and the
   restart; two tests that failed under load; the unclosed pipes; a width that follows the
   lanes (0.9.0), with no restart. Each has its entry in `topics/owner-decisions.md`.

### Open, not in the owner's order

- **The unclosed pipes were closed on the night of 2026-12-04, and committed with no
  release** (the owner:
  "Unclosed pipes"; the last entries of `topics/owner-decisions.md`). The session's own
  choices in it, which the owner approved ("They stand"): the thread that reads a copy's
  output closes its pipe, Drover closes a copy's standard input when the copy is gone and at
  the job's end, and five places in the tests close the files they read. A full run with
  `-W always::ResourceWarning` now gives no warning.
- **Two failures in the tests, seen once each on 2026-12-04 under load and not explained;
  neither message was kept, and neither came back:** one of the ninja build tests in
  `test_warden.py` (class `Builds`), and
  `test_an_idle_service_is_ended_early_for_a_job_that_declares_it_differently` (a job ended
  with code 2). The two other tests that failed under load were fixed and committed
  (`dc86110`).
- **What release 0.7.3 left** (the owner was told with the question): a holder that hangs with
  no wall limit keeps a job that waits for its lanes waiting until someone looks at `status`;
  and a block of lanes that waits is no longer ended at 30 minutes unless its job file names a
  limit. The time before Warden's `waiting` message, a wait with no unit ready, the wait for
  `welcome` and any wait under a Warden before 0.7.0 still count toward the 30 minutes.
- **A candidate from vitest-project, put as an option on 2026-12-04 and not chosen:** the wait clock
  stands still while what the job waits for is held by a job whose running units use CPU. It
  needs Warden to know a holder's CPU use, which only Drover measures. It stays open for a
  resource held by a busy job (`topics/cdr-summary.md`, "Found by a port").
- **What CPU limits left:** CPU time inside WSL (a cgroup for each process, best with containment
  there); Warden's default limits for a job that names none; the limit from history.
- **A width that follows the lanes during a run, for a process that is not ninja** (vitest-project's
  vitest is "stuck at one lane all run"). Built and released as 0.9.0 on the night of
  2026-12-04 (above). Not tried: inside WSL, two such processes in one job, one beside a ninja build.
  vitest-project's side, its allocator, is its own to change.
- **Which Warden a machine gets:** the first run that finds none starts one from its own
  checkout, so a project pinned at an older tag brings up an older Warden after a restart of the
  machine. `status` shows the release, and a run under an older Warden warns. Whether more should
  follow (a run replacing an idle older Warden) is not decided.
- **vitest-project's wishes:** a CPU limit set by the caller for one run; an option for Drover to echo a
  passing process's output; the lanes in use when a unit was released (Z14). Recorded only.
- **The owner's rule for short units,** as relayed by vitest-project: units of a few seconds may run at
  unlimited width, each released by Warden; longer units need a limited width. To settle: whether
  "CPU availability" means Warden's count of lanes or measured load, and that only its even
  share keeps one job's long units from filling the lanes.
- **A first real service.** Services were tried on a stand-in only. The LLVM cache server is the
  obvious first; running it means running something from the docs repo, which needs the owner's
  word. Whether a service that dies should be started again is to be looked at then.
- **`mspdbsrv`** as a service with `_MSPDBSRV_ENDPOINT_`: fits on paper, untried. Probe it before
  ide-project or win32-project is ported, since Drover's job object ends a shared `mspdbsrv.exe`.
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
| Settings | `%LOCALAPPDATA%\Lanes\warden.json`: `budget` (12), `grace` (30), `temp` (`C:\lt`); from release 0.7.4 also `silence` (300 if the file does not name it, and it does not). Read at start and on `bin\warden.cmd --reload` |
| Log | `%LOCALAPPDATA%\Lanes\warden.log`. Look for `CRASHED` (Warden ended) and `FAULT` (one job's connection was ended) |
| Services' output | `%LOCALAPPDATA%\Lanes\services\<name>.log` |
| Temporary folders | `C:\lt\`, emptied when Warden starts; nothing else may use it. On `C:` because wsl-project's goldens need `TEMP` there |
| Start, stop | `bin\warden.cmd --background`, `--stop`, `--abort`. **`--stop` lets the jobs under it finish, takes no new job, and exits when the last has gone.** **`--abort` ends Warden and every job under it at once** |

- **A change in `python/warden/` reaches the running Warden only by a stop and a start.** A
  change in `python/drover/` needs nothing.
- **How a restart is done,** at the owner's word only: ask both project sessions to stop and say
  so (the owner resumes them), check `status` for zero jobs, then `bin\warden.cmd --stop` and
  `bin\warden.cmd --background` from this checkout, and check `status` for the release.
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

- **Every run of the tests keeps its full output in a file** (owner, 2026-12-04: "Let's ensure
  we won't run builds without keeping the full output. It can waste quite a bit of time."). Send
  both streams to a file in the scratchpad or `%TEMP%`, one file for each run, and read the end
  of the file afterwards; never pipe a run through `tail` or `Select-Object -Last`. A failure
  that comes once in ten runs is otherwise lost, as two were on 2026-12-04.
- `cd python`, then `python -m unittest discover tests`: 164 tests, about 250 s. One starts WSL
  and runs only with `DROVER_TEST_WSL=1`; three need a ninja of 1.13 or later and find Visual
  Studio 18's by themselves; two start a Warden outside the app through WMI and end it.
- `cd sim`, then `python -m unittest test_scenarios`: 30 scenarios over the same `dispatch.py`,
  about 10 s. A new scenario is shown to fail on the old dispatcher before it is kept.
- `cd node`, then `npm test`: 7, three of them for `follow()`; one starts `python -m drover run --alone`.
- To test a change of the budget under a job inside a test, give the test's Server a settings
  file (`server.settings_path`) and send `{"t": "reload"}`.

## Releases

- **Each version of the text added fields and took nothing away.** A new field is a new `minor`,
  a fix or a change of wording a new `patch` (`spec/README.md`, "Versions", which also has what
  each version added). Drover speaks 0.1 to 0.9; `drover.process` says 0.9 and `node/drover.mjs`
  0.3 (its `follow()` is of 0.9 and sends no version). A job file says the version of the newest field it uses: `services` 0.2, `sets` 0.3,
  `mode` on a tree request 0.6, `limits.wait` 0.7, `follows` 0.9; 0.8 added none.
- **The owner names each release** ("Commit and tag 0.7.0"). That word covers the commit, the
  tag and telling both project sessions. It does not cover a restart of Warden, and it does not
  approve the session's choices, which are listed and put to the owner afterwards.
- **What a release commit touches:** the release number in the root `README.md`,
  `python/README.md`, `python/drover/__init__.py` and `python/warden/__init__.py` (`VERSION`, and
  `SPEC` and `SPEAKS` for a new version of the text) and several places in `spec/README.md`; the
  table "What works" there; the "As built" lines of the design; `topics/owner-decisions.md`; and
  the tests that name the version (`test_drover.py`: the `listed` line, `test_versions`, and the
  version that is refused as too new). The tag is annotated, `spec-X.Y.Z`.
- **There is no release 0.1.3.**
- A project that pins a tag needs it on origin only if its submodule's URL is the remote one;
  wsl-project and vitest-project use the local path.

## What a session should know

- **Not built:** Lookout; history and anything that needs it (`expect`); CPU time and CPU limits
  inside WSL, Warden's default limits and the limit from history; desktops and ports; process
  starts as grants; a Warden restarted under running jobs; Warden's clocks that leave out a gap
  (but the one for a Drover's silence), and its raised priority; the cycle check for what a process holds; pause; `--rerun`; the vitest plug-in; the `node --test` layer; containment
  inside WSL (a Linux process that left its session survives its `wsl.exe`); a service for a WSL
  process; a following width inside WSL (not tried), and any check of what such a process says
  against its CPU use; a ninja jobserver
  inside WSL (Ubuntu's ninja is 1.11.1); any use by Drover of what `welcome` says about a shared
  service that differs.
- **Reserved names, not to be used:** `judge` and `cases` in the job file; `runs`, `fresh`,
  `group` and `measure` on a unit; the `ready` line. The checker refuses or ignores them.
- **Known limits of what is built:**
  - a block of lanes that waits stops every other job's new starts; its own job is ended at
    its wait limit only if its job file names one (a wait for lanes is left out of the default);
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
    (15 threads, no width argument, a budget of 12).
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
- **Other sessions write to this one,** and it to them, with the SendMessage tool:
  `<session>` and `<session>` by name (`ListAgents` gives the names in force; on
  2026-12-04 it also listed `<session>`, which this session has not written to: ask the
  owner which is the one to tell). The owner
  clears a session when it has used enough context, so write each message to stand on its own.
  What they report is their account, not a checked fact, and a tag, a setting or a restart they
  ask for still needs the owner's word here. This session answers their questions and tells them
  of releases; it starts and coordinates no port. The Warden on this machine is theirs too.
- **Their messages, and the owner's answers, can arrive in the middle of other work.** When what
  an approval covers is not certain, say how it was read and ask about the rest.
- **Traps for a session:**
  - Git Bash turns `\\.\pipe\x` into something else, and a Python script in a here-document can
    lose a backslash at a line's end. Give pipe names in PowerShell; write a script that edits
    files into `%TEMP%` or the scratchpad, without line continuations, and run it.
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
- **Out of date in their wording, good for their facts:** `topics/design-review.md`, the two
  `topics/fit-*.md` files other than `fit-ide-project-flag.md`, `topics/plan-wsl-project.md`, and the
  early sections of `topics/warden-slice.md`.
- **Left behind in `%TEMP%`, harmless:** `%TEMP%\drover\`, `%TEMP%\lanes\`,
  `%TEMP%\drover-ninja-toy\`, `%TEMP%\envprobe\`, and the sessions' scratchpads.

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
  as such in the report, and treat it as proposed until the owner has read it.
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
`topics/cdr-summary.md` has what the reviews and the ports found; `topics/tbbroker.md` and
`topics/llvm-cache.md` describe the two existing services.
