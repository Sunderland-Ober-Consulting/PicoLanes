# Status: how things stand

What is in hand, what waits for the owner, what to watch and what is open. A session that works
on Lanes reads this after `WIP.md`, and it is the file a handover edits. It says how things
are now; what was done is in `git log`, and the owner's decisions are in
`topics/owner-decisions.md`.

## Where things stand

- **The spec is at version 0.28; the newest release is `spec-0.28.0`.** `spec/CHANGES.md` says
  which release of Warden each feature needs. `git log spec-0.28.0..` lists what is committed since.
- **Both reviews are done** (`topics/review-0.17.2.md`, `topics/review-0.21.2.md`): each says what is
  mended, in which release, and what was left as it is. The last of WP-1, the two shared services'
  holders, is in 0.24.3 (`broker-hold-3`, `lease-v6-t4-4`).
- **The LLVM cache service is at `lease-v6-t2-1` since 0.25.1:** two threads and two lanes (the owner,
  2026-12-23). Not tried on a real cache server, as `lease-v6-t4-4` was not; a project gets it when it
  moves its pin.
- **`--repeat N` and `--list` on a run are version 0.26, release 0.26.0** (the owner, 2026-12-23),
  asked for by ide-project, whose session agreed to the interface; with them, `--exclude` wins over
  being brought inside a Droverish process. ide-project is to pin 0.26.0, and was told it is out.
- **Two mismatches <session> found in 0.26.0 are mended in release 0.26.1** (the owner,
  2026-12-24): `--list` judges a name in `after` over every process of the namespace, as a run
  does, and an `"after": "all"` unit, or a plain process that says so, runs once under `--repeat`.
- **An `"after": "all"` unit follows every unit of its namespace, release 0.26.3 of the text
  alone** (the owner, 2026-12-25, after <session> chose it): `spec/droverish.md` section 4b said
  "of the process's list", where Drover follows the namespace.
- **`artefacts`, a failed try's files kept in the log folder, is in release 0.27.0, version 0.27
  of the text** (the owner, 2026-12-25, "Build it", "Commit and release"; `topics/artefacts.md`),
  for <session>'s RQ-1, with `DROVER_LOGS` in every process's environment. Not inside WSL. A
  project gets it with its pin.
- **A namespace whose only units say `"after": "all"` broke Drover, mended in release 0.27.1**
  (the owner, 2026-12-25; found by <session>): as such a unit ended, Drover read a count the
  namespace never had, and the run ended BROKEN. In every release from 0.21.12 (`15ddf77`, 2026-12-19),
  every pin below 0.27.1 included; wsl-project lists its lone `summary` without `after` meanwhile.
- **A start of Warden from a run given a pipe for its standard input stood still, mended in release
  0.26.2** (the owner, 2026-12-24): after the run had asked an idle older Warden to stop, the start
  inherited that pipe, on which the stop reader waits, and was given up after 120 s, with no
  Warden left on the machine. Seen on 2026-12-20 and 2026-12-24, both times docs' Drover under node
  as a new release was installed beside an idle Warden. A project gets the mend with its pin; until
  then, an install beside an idle older Warden can do it again.
- **The machine's Warden runs 0.27.1** (since 2026-12-25 16:12, swapped in by `--replace` with three
  jobs in 2.6 s, as soon as it was installed). **0.28.0 is installed beside it and 0.27.0**
  (2026-12-26), the last three kept, 0.26.3 removed by the install; it takes over at the next
  run that finds 0.27.1 idle, or at a `--replace`, the owner's word (`bin\warden.cmd --installed`;
  `topics/installed-warden.md`). It has the brake of the file's defaults, 14, 13 and 2 s, and samples the machine's load. It can be
  replaced under running jobs by `bin\warden.cmd --replace`, each use the owner's word
  (`topics/replace-under-jobs.md`); done three times on 2026-12-20, 1.2 to 1.6 s with one or two jobs,
  once each on 2026-12-21, 2026-12-23 and 2026-12-24 with none, on 2026-12-23 with three jobs, and
  on 2026-12-25 with four, eight and three.
- **The projects' pins** (2026-12-24, read here in each checkout as it stands): wsl-project at
  0.26.2; tblaunch, vitest-project, ide-project and win32-project at 0.26.0, vitest-project at 0.26.2 on its branch
  `worktree-c-perf-review` (`a1602410`), which master gets when its owner fast-forwards; docs at
  0.25.1; page has none. A pin below 0.26.2 meets the start that stands still (above). A pin is read from `.git\modules\modules\Warden\HEAD` in a
  main checkout, with `git -C <folder>\modules\Warden describe --tags` in a worktree and in docs, whose
  `modules\Warden` is a plain clone. Moving one is the owner's word in that project's session. What is
  Drover's reaches a project with its pin: a failed start's steps need 0.24.2.
- **The docs project is being ported to Lanes** (the owner, 2026-12-13): its session is told of
  releases and asked to hold for a restart, as the others are.
- **wsl-project has done both things told to it on 2026-12-20** (its batch AL, checked here): no job it
  runs declares `afd`, only files in its ignored `linux/work`; its Afd units have a backstop of 2 and
  priority `timing`, by its account (`topics/wsl-timing.md`); and `mutdrover.py` and `mutants_std.py`
  give `children=True` to `serve` (`topics/wsl-cpu.md`).

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then ask the owner what comes next.** Each mend has a test that fails on
   the code before, run on a copy (`topics/testing.md`). Work is started only at the owner's word.
3. For work on Lookout, Warden's messages or the history, read `topics/lookout.md` (sections 3, 9
   and 10), `topics/monitor-api.md` (sections 3, 4a and 9), `topics/history-store.md` (section 8)
   and `spec/monitor.md`.

## In hand

- **The brake is in release 0.24.3** (`topics/brake.md`):
  new grants held back while 14 of 16 processors have been busy for 2 s, until fewer than 13;
  off under system load; the free lanes held back dotted on Lookout's strip. The brake and the
  machine's load are kept in the history and drawn in Lookout's larger views (the owner,
  2026-12-20). Only a Warden with a settings file has it. To watch on the machine's Warden under
  real load: how often its log says it engages and lets go. The projects need no new pin for it;
  the services' new versions reach a project with its pin.
- **`{root}` and `{jobdir}` inside a parameter's value are in release 0.25.0, version 0.25 of
  the text** (the owner, 2026-12-21, on wsl-project's wish; `spec/job-file.md` section 2a): in a
  default and in the caller's value, for each process's host; any other placeholder there is a
  mistake, and `{{` `}}` literal braces. A job file that uses it says 0.25, and a project gets it
  with a pin at 0.25.0. A value with braces that a project's job file has now is refused or
  changed by it: not looked for in the projects.
- **The install manager's `python`, kept in the job, is in release 0.24.4** (the owner,
  2026-12-20: "Both: resolve and recapture"; `topics/llvm-cache.md` section 8h): the alias by its full
  path is started as its interpreter, in a process and in a service. Where a unit's or a
  service's own program starts the alias, the launcher and interpreter are outside the job and
  cannot be put back: they are ended with the copy or service when it is ended, and what the
  interpreter starts is put back within 0.2 s. Not kept: their CPU time, and a launcher left by
  a unit that ended by itself. `py` was found not to escape. A project's units get it with a pin
  at 0.24.4; services have it, from the machine's Warden. Tried inside the Claude app's job
  only, not yet on a project's real job.

## To look at once they have been used for some days

- Whether vitest-project's perf figures scatter less with its backstop
  (`python topics/perf-records.py 2026-12-11`; `topics/backstop.md` section 1 has the figures
  before), and whether a job with a backstop waits long for its lanes. Nothing to judge on 2026-12-18:
  two real runs had ended. The history has each unit's wait since 2026-12-20 (`python -m warden.waits`).
- How `timing` serves its one user, wsl-project's mutation tests (`mutdrover.py`). On 2026-12-17 at most
  two units of the four allowed ran at once and none was refused; how long they waited was not kept then.
- That `status` shows no trouble with the history; the size of `history.db` (up to about 360 MB for
  30 days is expected), and of `times` in the state of a large job, not seen yet.

## Open, none of it ordered

- **Lanes to be made public, Drover to run alone on Linux** (the owner, 2026-12-26;
  `topics/owner-decisions.md`, "Making Lanes public"). Found in the survey:
  tbLauncher's 48 job files need Drover (43 start services from `modules/Warden/services/`), so it
  has no path without it; docs keeps its own pools in five tools and about 590 lines of
  Drover-only wrappers, and its CI runs on `ubuntu-latest`. On Linux the alone mode's locks are
  Windows mutexes (`alone.py:34`), and containment, CPU time and `tool: "ninja"` are Windows-only.
  **The history is filtered** (`git filter-repo` 2.47.0): the rules file is `WIP.md` throughout,
  a gitignored `CLAUDE.md` of the line `@WIP.md` forwards to it, no commit message carries a
  Claude line, and the hashes the files cite are the new ones. Every hash up to `2439363`
  changed. **This checkout has the filtered history:** `main` was reset to it and the 101 tags
  replaced (2026-12-26); the old history is in `main-old` and `origin/main`, which are not to be
  pushed. One run of `bin\tests.cmd` on it passed (734 of 741, 7 skipped, no `ResourceWarning`).
  **The existing repository, `origin`, is made public when the time comes;** until then the
  work is preparing for it. Still to do: `main` and the tags pushed to `origin` over the old
  history (not `--all`), by the owner, and the projects repointed, each in its own session at
  the owner's word: their pins name the old commits, under the same tag names. The licence is
  MIT (`LICENSE`), and `tbbroker.exe` has the docs repository's notice in
  `THIRD-PARTY-NOTICES.md`. **Warden's defaults follow the machine, since release 0.28.0** (the
  owner, 2026-12-26): the budget is three quarters of the logical
  processors, the overdraft half the processors above that, capped at the processors, and a
  missing settings file is left unwritten (`topics/operating-warden.md`). This machine's file
  names its budget, and 16 processors give the overdraft of 2 as before. **Drover on Linux**
  (`topics/linux.md`): the small first release's part is release 0.28.0: a run goes alone by
  itself, the user's locks, a session for each process, Drover a subreaper, SIGTERM as Ctrl+C,
  the user's folder. Tried in WSL as root. **The tests run on Linux, in no release**
  (`topics/linux.md` section 3): `bin/tests`, under `bootstrap.txt`'s `linux` line, `spec-0.28.0`,
  kept in `bootstrap/linux/`, with `bin/drover` for projects; in a clone in WSL (`/root/lanes-trial`,
  venv `/root/lanes-venv`) 338 tests, 88 skip, and `--sim`, `--node` and `--plain` pass. The first
  Linux run found two faults of Drover, mended and in no release: a unit's standard error before
  its `done` could go to the next unit, and `drive` never reaped what it ended. **Priority and
  CPU time on Linux, in no release** (`topics/linux.md` section 4): a copy's session metered from
  `/proc` every half second, `cpu` limits enforced on it, below normal as `nice` 10 and a
  Droverish copy at 0 until none of its units left is `timing`. Still to do before the repository
  is public: a read-through.

- **Lookout and the history, not built:** a build's lane-seconds and the lanes in use at a unit's
  start are in the file and given by no request; an expected time from a build's lane-seconds;
  a better figure for a job's end (`topics/history-store.md` section 5).
- **Not tried in Lookout:** two screens of different DPI, a High Contrast theme, the taskbar itself set to
  hide.
- **The rate of short units:** 250 to 390 a second, 8 at once, in jobs of 250 to 4,000 units (trial
  Warden of budget 8, 2026-12-18), about 70 one at a time. What is left is the same for each
  unit, its temporary folder the most of it. A run alone still walks every ready unit in each pass.
  Not measured since: a machine that others keep full, where 13 a second were seen before.
- **Sleep and hibernation** (the owner, 2026-12-13: "A, then B if needed"; `topics/design-server.md`
  section 8.1): A is built. Open is B, Windows' own record of standby, if a Modern Standby that lets work
  trickle on proves to be counted.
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
- **The owner's rule for short units,** as relayed by vitest-project, is settled (2026-12-20): "CPU
  availability" is the count of lanes with the brake; long units get no limited width.
- **`mspdbsrv`:** win32-project's `tools/build.py` drops Drover's variable and has to pass it
  through, in its own session (`topics/mspdbsrv.md`).
- **The other cuts, none chosen:** process starts as grants; desktops.
- **Findings that argue against a decision of the owner's** are in `topics/cdr-summary.md`. None
  is to be acted on without the owner's word.
- **Not chosen:** Warden's final language; how Drover is installed so that
  every session finds it (today: the repository as a submodule at a tag); which ninja each
  project builds with. **Every figure in design-server section 4 is the designer's guess** but
  the budget and the allowance, which are the owner's.
