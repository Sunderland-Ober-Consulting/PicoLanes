# Status: how things stand

What is in hand, what waits for the owner, what to watch and what is open. A session that works
on Lanes reads this after `CLAUDE.md`, and it is the file a handover edits. It says how things
are now; what was done is in `git log`, and the owner's decisions are in
`topics/owner-decisions.md`.

## Where things stand

- **The spec is at version 0.24; the newest release is `spec-0.24.2`.** `spec/CHANGES.md` says
  which release of Warden each feature needs. `git log spec-0.24.2..` lists what is committed since.
- **Both reviews are done** (`topics/review-0.17.2.md`, `topics/review-0.21.2.md`): each says what is
  mended, in which release, and what was left as it is. One thing waits: the two shared services'
  `hold.py` get WP-1's guard (`lanebase.connect`) when they next change.
- **The machine's Warden runs 0.24.1,** installed beside 0.24.0 and 0.24.2; 0.24.1 and 0.24.2 change
  nothing in the Warden that runs, so it need not be replaced
  (`bin\warden.cmd --installed`; `topics/installed-warden.md`). It can be replaced under running jobs by
  `bin\warden.cmd --replace`, each use the owner's word (`topics/replace-under-jobs.md`); done twice, on
  2026-12-20, 1.2 and 1.4 s with one or two jobs.
- **The projects' pins** (2026-12-20): docs, wsl-project and tblaunch at 0.23.0, vitest-project at 0.22.1; the
  others have none. A pin is read from `.git\modules\modules\Warden\HEAD` in a main checkout, with
  `git -C <worktree>\modules\Warden describe --tags` in a worktree. Moving one is the owner's word in that
  project's session. What is Drover's reaches a project with its pin: CPU time and limits inside WSL need 0.24.0.
- **The docs project is being ported to Lanes** (the owner, 2026-12-13): its session is told of
  releases and asked to hold for a restart, as the others are.
- **wsl-project has two things to do in its own session,** both told to it on 2026-12-20: drop its `afd`
  lock in every job and use idle lanes (the owner has confirmed it there, by its account; Linux comes first,
  Windows once overlapping runs on the real afd.sys are measured; `topics/wsl-timing.md`), and, at a pin of 0.24.0, give
  `children=True` in `mutdrover.py`'s call of `serve` (`topics/wsl-cpu.md`).

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then ask the owner what comes next.** Each mend has a test that fails on
   the code before, run on a copy (`topics/testing.md`). Work is started only at the owner's word.
3. For work on Lookout, Warden's messages or the history, read `topics/lookout.md` (sections 3, 9
   and 10), `topics/monitor-api.md` (sections 3, 4a and 9), `topics/history-store.md` (section 8)
   and `spec/monitor.md`.

## To look at once they have been used for some days

- Whether vitest-project's perf figures scatter less with its backstop
  (`python topics/perf-records.py 2026-12-11`; `topics/backstop.md` section 1 has the figures
  before), and whether a job with a backstop waits long for its lanes. Nothing to judge on 2026-12-18:
  two real runs had ended. The history has each unit's wait since 2026-12-20 (`python -m warden.waits`).
- How `timing` serves its one user, wsl-project's mutation tests (`mutdrover.py`). On 2026-12-17 at most
  two units of the four allowed ran at once and none was refused; how long they waited was not kept then.
- That `status` shows no trouble with the history; the size of `history.db` (up to about 360 MB for
  30 days is expected), and of `times` in the state of a large job, not seen yet.

## The session's choices, not yet put to the owner

- In Lookout (2026-12-20): under High Contrast the button under the mouse has the theme's highlight, close too,
  where it is red otherwise; a job number above a million has its number's own colour, and none is kept;
  a message with a number too large for a double is refused whole.

- In the tests (2026-12-20): short tests share a process, and what ends that sharing
  (`topics/bootstrap.md` section 1); a test's Warden does not end the test's own process
  (`NotThisProcess` in `test_warden.py`).

## Open, none of it ordered

- **Lookout and the history, not built:** a build's lane-seconds and the lanes in use at a unit's
  start are in the file and given by no request; an expected time from a build's lane-seconds;
  a better figure for a job's end (`topics/history-store.md` section 5).
- **Not tried in Lookout:** two screens of different DPI, a High Contrast theme, the taskbar itself set to
  hide.
- **The rate of short units:** 250 to 390 a second, 8 at once, in jobs of 250 to 4,000 units (trial
  Warden of budget 8, 2026-12-18), about 70 one at a time. What is left is the same for each
  unit, its temporary folder the most of it. A run alone still walks every ready unit in each pass.
  Not measured since: a machine that others keep full, where 13 a second were seen before.
- **A start of Warden that took 120 s** (2026-12-20, 21:52): docs' Drover 0.24.1 had the idle 0.24.0
  stop, and its start timed out; the machine had no Warden until a run at 22:07 started one in a
  second. Not seen again in trials on a pipe of their own, idle or under system load. A start now logs
  each step (`operating-warden.md`), from release 0.24.2, once a project's pin has it.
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
