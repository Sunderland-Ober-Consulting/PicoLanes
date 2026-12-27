# Status: how things stand

What is in hand, what waits for the owner, what to watch and what is open. A session that works
on PicoLanes reads this after `WIP.md`, and it is the file a handover edits. It says how things
are now; what was done is in `git log`, and the owner's decisions are in
`topics/owner-decisions.md`.

## Where things stand

- **The spec is at version 0.29; the newest release is `spec-0.29.2`.** `spec/CHANGES.md` says
  which release of Warden each feature needs. `git log spec-0.29.2..` lists what is committed since.
- **The reviews of 0.17.2 and 0.21.2 are done** (`topics/review-0.17.2.md`, `topics/review-0.21.2.md`):
  each says what is mended, in which release, and what was left as it is. The last of WP-1, the
  two shared services' holders, is in 0.24.3 (`broker-hold-3`, `lease-v6-t4-4`).
- **The review of 0.29.0 is filed** (`topics/review-0.29.0.md`, the owner, 2026-12-26, "Five
  lenses"), its head saying what is mended where, and its proposed order of seven items worked
  through at the owner's word, one by one:
  - **Release 0.29.1:** WK-1 and WK-2, the swap; DV-1 and DV-2, `--repeat` and `retry`.
  - **Release 0.29.2:** item 3, the default brake follows the budget and the processors counted
    are those the process may use; item 4, the Linux majors (orphans collected, sessions ended
    whole, locks in `/tmp/drover-<uid>`, every thread lowered); item 5, the stale `cpu` warning
    and spec lines for Linux.
  - **Committed since 0.29.2, in no release:** item 6 (`e4a53d4`), a `linux` step in the release
    check and the Python floor at **3.12**, which the next release's row in `spec/CHANGES.md` must
    say, since it changes what PicoLanes needs; item 7's step 0 (`dd29790`), `run` reporting what
    `try` refuses of a `units` or `done` line; item 7's step 1 (`2238b23`), the set-clock harness
    runs Droverish processes (`Script`, `DroverishCopy`); item 7's step 2 (`29826c8`),
    `ReadyIndex`.
  - **In hand:** item 7's step 3, then release 0.29.3 ("In hand", below).
  - **Not in the order, left for the owner:** the rest of the review's findings, its section
    "Findings, by cause"; and of DE-6, four choices named at the review's head.
- **The LLVM cache service is at `lease-v6-t2-1` since 0.25.1:** two threads and two lanes (the owner,
  2026-12-23). Not tried on a real cache server, as `lease-v6-t4-4` was not; a project gets it when it
  moves its pin. **`broker-hold-4` and `lease-v6-t2-2` are in release 0.29.0:** they change only
  the files' text, for publishing (the owner, 2026-12-26); jobs at two versions of a service take
  turns, so the projects move to 0.29.0 together.
- **`--repeat N` and `--list` on a run are version 0.26, release 0.26.0** (the owner, 2026-12-23);
  with them, `--exclude` wins over being brought inside a Droverish process.
- **Two mismatches found in 0.26.0 are mended in release 0.26.1** (the owner,
  2026-12-24): `--list` judges a name in `after` over every process of the namespace, as a run
  does, and an `"after": "all"` unit, or a plain process that says so, runs once under `--repeat`.
- **An `"after": "all"` unit follows every unit of its namespace, release 0.26.3 of the text
  alone** (the owner, 2026-12-25): `spec/droverish.md` section 4b said
  "of the process's list", where Drover follows the namespace.
- **`artefacts`, a failed try's files kept in the log folder, is in release 0.27.0, version 0.27
  of the text** (the owner, 2026-12-25, "Build it", "Commit and release"; `topics/artefacts.md`),
  with `DROVER_LOGS` in every process's environment. Not inside WSL. A
  project gets it with its pin.
- **A namespace whose only units say `"after": "all"` broke Drover, mended in release 0.27.1**
  (the owner, 2026-12-25): as such a unit ended, Drover read a count the
  namespace never had, and the run ended BROKEN. In every release from 0.21.12 (`271dd9f`, 2026-12-19),
  every pin below 0.27.1 included.
- **A start of Warden from a run given a pipe for its standard input stood still, mended in release
  0.26.2** (the owner, 2026-12-24): after the run had asked an idle older Warden to stop, the start
  inherited that pipe, on which the stop reader waits, and was given up after 120 s, with no
  Warden left on the machine. Seen on 2026-12-20 and 2026-12-24, both times a project's Drover
  under node as a new release was installed beside an idle Warden. A project gets the mend with its
  pin; until then, an install beside an idle older Warden can do it again.
- **The machine's Warden runs 0.29.2** (since 2026-12-27 15:19: 0.29.1, idle, was stopped by a
  run's `--stop`, and the run started the installed 0.29.2, as with any idle older Warden; its
  log names no run). 0.29.1 was swapped in on 2026-12-26 by `--replace` with five jobs
  and both shared services in 2.3 s, every job back 0.1 s after ("Update Warden first").
  Installed beside it are 0.29.1 and 0.29.0, the last three kept, 0.28.0 removed by the install of 0.29.2 (`bin\warden.cmd --installed`; `topics/installed-warden.md`). It has the brake of the file's defaults, 14, 13 and 2 s, and samples the machine's load. It can be
  replaced under running jobs by `bin\warden.cmd --replace`, each use the owner's word
  (`topics/replace-under-jobs.md`); done three times on 2026-12-20, 1.2 to 1.6 s with one or two jobs,
  once each on 2026-12-21, 2026-12-23 and 2026-12-24 with none, on 2026-12-23 with three jobs, and
  on 2026-12-25 with four, eight and three, and on 2026-12-26 with four and five.

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs.
2. **Then ask the owner what comes next.** Each mend has a test that fails on
   the code before, run on a copy (`topics/testing.md`). Work is started only at the owner's word.
3. For work on Lookout, Warden's messages or the history, read `topics/lookout.md` (sections 3, 9
   and 10), `topics/monitor-api.md` (sections 3, 4a and 9), `topics/history-store.md` (section 8)
   and `spec/monitor.md`.

## In hand

- **Item 7 of the review of 0.29.0, the first steps of the factoring plan** (the owner,
  2026-12-27, "Start item 7"; the plan is section 4 of `topics/review-0.29.0/factoring.md`). Each
  step is a commit of its own at the owner's word, its choices put to the owner first:
  - **Step 2, `ReadyIndex`: committed** (the owner: "Approve and commit", with the choices
    below). The ready index (twelve counters and maps)
    moved out of `Runner` into `python/drover/ready.py`, behaviour unchanged, by an agent whose
    work the session read; `Runner` keeps `_ready_again` (it calls `index.refresh()`) and
    read-only properties of the old names. Its check, written first:
    `test_drover_clock.ReadyIndex`, 150 random scenarios on the set clock, the index against the
    plain rule after every pass; it passed on the code before and failed with 0.27.1's mend
    (13e4460) reverted (`KeyError: 's0'`). Run: the whole Windows suite (the agent's, read here)
    and the whole Linux suite in the clone pass. **Approved with it:** the agent's names
    `reorder`, `taken`, `final_since`; `Counter`s for the counts; `Proc.open` left in `Runner`;
    `made(u)` with no `listed`; and the session's choice to skip the plan's "dozen jobs compared
    by eye", the random test standing for it.
  - **Step 3, built, waiting for the owner's approval:** `droverish.read` makes a record of each
    line (`Listing`, `Listed`, `Done`, `Log`, `Progress`, `Ready`, `Unknown`, each with its
    problems) for `drive` and `run`; `judge_after` is the rule for a name in `after` for `run` and
    `try`, and `not_listed` the check of names not listed for `try` and `run --list`. With the
    owner's two choices: `run` warns, once for each process and kind, of what `try` refuses of a
    `log`, `progress`, unknown or after-`listed` line ("Warn"), and `try` leaves a unit that
    follows one that did not pass not run ("Try as run"). Built by an agent whose work the session
    read. Seven new tests fail on the code before (on a copy); the whole Windows suite and
    the whole Linux suite in the clone pass, no `ResourceWarning`; every fixture through `try`
    and `run --alone`, before and after, differs only by the two choices, run's `result` wording
    and timing.
  - **Then:** release 0.29.3 of items 6 and 7 (the owner: "0.29.3"), its row saying the floor of 3.12.
    The twins in `test_drover_clock.Droverish` and `test_drover.Run` are kept for that release;
    after it, ask the owner whether the real-process ones go.
  - **The WSL clone** (`/root/lanes-trial`) is reset to `main` by each step's Linux run, then has
    that step's files copied in, not committed: reset it before the next run (the release
    check's `linux` step does so itself).
  - **Two unexplained failures are kept** in `bootstrap/kept/`: `20261227-144923-8484` (a
    `Following` test stood 81 s in 0.29.2's first check) and `20261227-152847-40440` (two Warden
    tests over their time bounds under load). Both passed alone and in the next runs.
- **The projects were told of 0.29.1 and 0.29.2** (the owner's words "Release 0.29.1", "Release
  0.29.2"), the newest session of each, with the tag's commit and tag object; moving a pin is
  each project's, at the owner's word there. The machine's Warden runs 0.29.1 (below).
- **The projects are being repointed to `spec-0.29.0`** (the owner, 2026-12-26, "Repoint them"),
  each by its newest session under its own rules, with the service versions in its job files
  moved too (`broker-hold-4`, `lease-v6-t2-2`): a job file copies a service's declaration, its
  `version` with it. Read here in each project's files on 2026-12-26: the vitest project, the docs
  repository and the launcher project are at `spec-0.29.0`, and the launcher project's job files
  name the new versions (the other two declare no service); an IDE automation library is at
  `spec-0.29.0`, its one job file moved and not committed, at the owner's word there. The
  project of Python units under WSL is at `spec-0.27.1`: it moves through its own pin script at
  the owner's word there, once its mutant run is over. The native C IDE and the Win32 C project
  had no session open and are not told. Until every project has moved, jobs at the two versions
  of a service take turns. The remotes of the vitest project's submodule and of the docs clone
  are the local path of this checkout, not GitHub.

- **The brake is in release 0.24.3** (`topics/brake.md`):
  new grants held back while 14 of 16 processors have been busy for 2 s, until fewer than 13;
  off under system load; the free lanes held back dotted on Lookout's strip. The brake and the
  machine's load are kept in the history and drawn in Lookout's larger views (the owner,
  2026-12-20). Only a Warden that reads its settings has it, the file there or not. To watch on the machine's Warden under
  real load: how often its log says it engages and lets go. The projects need no new pin for it;
  the services' new versions reach a project with its pin.
- **`{root}` and `{jobdir}` inside a parameter's value are in release 0.25.0, version 0.25 of
  the text** (the owner, 2026-12-21; `spec/job-file.md` section 2a): in a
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

- Whether a load-sensitive project's perf figures scatter less with its backstop
  (`python topics/perf-records.py 2026-12-11 --folder RECORDS`, with the project's records;
  `topics/backstop.md` section 1 has the figures before), and whether a job with a backstop waits long for its lanes. Nothing to judge on 2026-12-18:
  two real runs had ended. The history has each unit's wait since 2026-12-20 (`python -m warden.waits`).
- How `timing` serves its one user, a project's mutation tests. On 2026-12-17 at most two units of
  the four allowed ran at once and none was refused; how long they waited was not kept then.
- That `status` shows no trouble with the history; the size of `history.db` (up to about 360 MB for
  30 days is expected), and of `times` in the state of a large job, not seen yet.

## Open, none of it ordered

- **PicoLanes made public, Drover to run alone on Linux** (the owner, 2026-12-26;
  `topics/owner-decisions.md`, "Making PicoLanes public"). Found in the survey: a launcher project's 48 job
  files need Drover (43 start services from `modules/Warden/services/`), so it has no path
  without it. The alone mode's locks, containment
  and CPU time, Windows-only then, are built for Linux since (`topics/linux.md`); `tool: "ninja"`
  is still Windows-only. **The history is filtered twice** (`git filter-repo` 2.47.0, 2026-12-26).
  The first: the rules file is `WIP.md` throughout, a gitignored `CLAUDE.md` of the line `@WIP.md`
  forwards to it, and no commit message carries a Claude line. The second: 25 notes about other
  projects are in no commit, and names, paths and session names are replaced in every past version
  of every file and in every message by the list in `topics/owner-decisions.md`. Every hash
  changed with each, and the hashes the files cite are the new ones. **This checkout has the
  history of both:** `main` was reset to it and the tags replaced; the histories before them are
  in `main-old1` and `main-old2`, which are not to be pushed. `origin` has the history of the second
  filter since the owner's push of 2026-12-26, and `main` as the owner's last push left it
  (`git log origin/main -1` here: this checkout's record, which a push from it moves); it had the
  first's and the unfiltered one before it. Its tags, `spec-0.29.1` among them (with `main`, 2026-12-26), were pushed by
  the owner, by the owner's account; read from here they are not, since `git fetch` and
  `git ls-remote` ask for a sign-in. The owner's pushes may rewrite what was not yet pushed: on
  2026-12-26 two commits of `STATUS.md` became one, so the hash that one's message cites for
  `origin/main` is in no history now.
  **The existing repository, `origin`, is public since 2026-12-26,** renamed
  `Sunderland-Ober-Consulting/PicoLanes`. Still to do: the projects repointed to it, each
  project's session by the owner (under "In hand"). The licence is
  MIT (`LICENSE`), and `tbbroker.exe` has the docs repository's notice in
  `THIRD-PARTY-NOTICES.md`. **Warden's defaults follow the machine, since release 0.28.0** (the
  owner, 2026-12-26): the budget is three quarters of the logical
  processors, the overdraft half the processors above that, capped at the processors, and a
  missing settings file is left unwritten (`topics/operating-warden.md`). This machine's file
  names its budget, and 16 processors give the overdraft of 2 as before. **Drover on Linux**
  (`topics/linux.md`): the small first release's part is release 0.28.0: a run goes alone by
  itself, the user's locks, a session for each process, Drover a subreaper, SIGTERM as Ctrl+C,
  the user's folder. Tried in WSL as root. **The tests run on Linux, since 0.29.0**
  (`topics/linux.md` section 3): `bin/tests`, under `bootstrap.txt`'s `linux` line, `spec-0.28.0`,
  kept in `bootstrap/linux/`, with `bin/drover` for projects; in a clone in WSL (`/root/lanes-trial`,
  venv `/root/lanes-venv`) 348 tests, 81 skip, and `--sim`, `--node` and `--plain` pass. The first
  Linux run found two faults of Drover, mended in 0.29.0: a unit's standard error before its
  `done` could go to the next unit, and `drive` never reaped what it ended. **Priority and CPU
  time on Linux, in 0.29.0** (`topics/linux.md` section 4): a copy's session metered from
  `/proc` every half second, `cpu` limits enforced on it, below normal as `nice` 10 and a
  Droverish copy at 0 until none of its units left is `timing`.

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
- **The wait clock and a busy holder,** a candidate held by the owner until use shows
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
- **Wishes, recorded only:** a CPU limit set by the caller for one run; the lanes in use
  when a unit was released; history keyed by what changes a unit's work. A wish of an echo
  of a passing process's output is near `--echo` (release 0.19.0), which echoes every line live,
  not a passing unit's after the fact.
- **The other cuts, none chosen:** process starts as grants; desktops.
- **Findings that argue against a decision of the owner's** are in `topics/cdr-summary.md`. None
  is to be acted on without the owner's word.
- **Not chosen:** Warden's final language; how Drover is installed so that
  every session finds it (today: the repository as a submodule at a tag); which ninja each
  project builds with. **Every figure in design-server section 4 is the designer's guess** but
  the budget and the allowance, which are the owner's.
