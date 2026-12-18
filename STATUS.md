# Status: how things stand

What is in hand, what waits for the owner, what to watch and what is open. A session that works
on Lanes reads this after `CLAUDE.md`, and it is the file a handover edits. It says how things
are now; what was done is in `git log`, and the owner's decisions are in
`topics/owner-decisions.md`.

## Where things stand

- **The spec is at version 0.21; the newest release is `spec-0.21.0`.** `spec/CHANGES.md` says
  which release of Warden each feature needs. `git log spec-0.21.0..` lists what is committed since.
- **The review of release 0.17.2 is done** (`topics/review-0.17.2.md`), all of it in releases up to
  0.20.4. Only DI-8b's first half is left, bounded by the wait limit (the owner's "Note A").
- **Warden can be installed by release** (`topics/installed-warden.md`), since 0.20.4, and the machine's
  Warden runs from such a copy; `bin\warden.cmd --installed` says what is there and which one runs. `--install`
  and `--uninstall` ask the running Warden first since 0.20.5. **0.21.0 is installed** and the machine's
  Warden runs it (the owner, 2026-12-18, "Install, restart when safe").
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
  before), and whether a job with a backstop waits long for its lanes. Looked at 2026-12-17: no
  record since 2026-12-11, so nothing to judge yet.
- How `timing` serves its one user, wsl-project's mutation tests (`mutdrover.py`). Looked at
  2026-12-17: two jobs ran real `timing` units, at most two at once of the four allowed, nothing
  refused; the history keeps no unit's priority or time of offer, so how long they waited cannot
  be read from it.
- That `status` shows no trouble with the history; the size of `history.db` (up to about 360 MB for
  30 days is expected), and of `times` in the state of a large job. Looked at 2026-12-17: 38 MB
  for about seven days, no trouble in the log; `times` not seen, with no large job running.

## The session's choices, not yet put to the owner

None.

## Open, none of it ordered

- **A look over the whole suite for tests that rely on fixed times** (the owner, 2026-12-18:
  "B2 later as its own piece of work"): tests that still use `STAMP` and need units to overlap,
  or wait a fixed time, mended as the seven were (`topics/ninja-build-flake.md`). Started
  2026-12-18: the agent's list is `topics/fixed-times.md`; the owner chose the thin ones, by
  pattern. All five patterns are committed: units that must run at once, a state read after a
  fixed time, a constant a process must beat, a bound on the wall time, and units that must
  outlive another. The moderate ones are left until one fails. A full
  run under heavy load from outside Lanes failed six tests, all of one stall of about 10 s;
  the four not in a pattern are mended and committed (`topics/fixed-times.md`).
- **Drover's allowances for a Warden before 0.20 are removed** (owner, 2026-12-18: "Remove the
  nine"), committed and not released: with them goes the false warning of a Warden before
  0.5.0 that a stall of 5 s made. So are the two of the kind found after the list ("Remove the
  two too"): `drover status --past` on a Warden before the record, and the monitor's fallback
  for a Warden before the open watch.

- **Lookout and the history, not built:** a build's lane-seconds and the lanes in use at a unit's
  start are in the file and given by no request; an expected time from a build's lane-seconds;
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
- **The other cuts, none chosen:** a Warden that can be restarted under running jobs; process
  starts as grants; desktops.
- **Findings that argue against a decision of the owner's** are in `topics/cdr-summary.md`. None
  is to be acted on without the owner's word.
- **Not chosen:** Warden's final language; how Drover is installed so that
  every session finds it (today: the repository as a submodule at a tag); which ninja each
  project builds with. **Every figure in design-server section 4 is the designer's guess** but
  the budget and the allowance, which are the owner's.
