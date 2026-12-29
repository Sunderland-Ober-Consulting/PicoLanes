# Status: how things stand

What is in hand, what waits for the owner, what to watch and what is open. A session that works
on PicoLanes reads this after `WIP.md`, and it is the file a handover edits. It says how things
are now; what was done is in `git log`, and the owner's decisions are in
`topics/owner-decisions.md`.

## Where things stand

- **The spec is at version 0.33; the newest release is `spec-0.33.0`.** `spec/CHANGES.md` says
  which release of Warden each feature needs. `git log spec-0.33.0..` lists what is committed since.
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
  - **Release 0.29.3** (the owner: "0.29.3"): item 6, a `linux` step in the release check and the
    Python floor at **3.12**; item 7, the factoring plan's steps 0 to 3: `run` reports what `try`
    refuses of a `units` or `done` line as errors and of the other lines as warnings, `try`
    follows `after` as `run` does, the set-clock harness runs Droverish processes, the ready
    index is `ReadyIndex`, and one reader of Droverish lines and one `after` rule serve both.
  - **Release 0.29.4** (the owner, "Drover minors, DV-5 first", "Release 0.29.4"), after the
    order: DV-5, a retried plain process keeps every try in its log; DV-4, `--list` judges the
    selection as `run` does, and `try` an exit after a clean close and a `timing` unit; DV-3, a
    followed process brought whole; DE-8, `--list`'s hint for a process that follows another;
    DE-1's rest, a job the brake holds back told so, and `warden.waits` counting no lane free
    under the brake.
  - **Release 0.29.5** (the owner, "Start WK-6 and DV-7", "Approve and release"): the swap's edge
    cases. WK-6, W2 goes on with the jobs and services when W1 dies after `taken`, and logs what
    ends it after `gone`; DV-7, Drover holds the `done`s of units that end between Wardens until
    the `welcome`. Its release check passed at the third try (the first two each stopped by one
    test of those named under "In hand" as failing under a full machine).
  - **Release 0.30.0** (the owner, "Review's findings", "Add it, release 0.30"), after the
    order: SW-9 and DE-7, the newcomers' documents, in text; and of DE-7 `{python}`, the Python
    Drover runs under, version 0.30 of the text, so that the README's first run needs no
    `python` on the `PATH`. A mistake inside WSL; `python` no parameter's name from 0.30.
    Tagged on `b0d509e` and installed; the machine's Warden took it up at 22:05 that day,
    when a run found 0.29.5 idle. Its check passed at the fourth try: the first stopped by the real-ninja
    `ServiceLanes` start (1.31 s against 1.0 s), the second by the lines its own runs added to
    `runs.csv` (since left out, the owner: "Ignore runs.csv there"), the third by six WSL tests
    under a WSL load of about 80 (below).
  - **Not in the order, left for the owner:** the rest of the review's findings, its section
    "Findings, by cause" (listed under "In hand" below). DE-6's four choices are decided
    (2026-12-29), the review's head says how.
- **Release 0.31.0** (the owner, "Yes, build it", at PELoader-10's request): `drover run
  --progress SECONDS` and `DROVER_PROGRESS`, a line every SECONDS of how far the run is and the
  unit that has run longest, alone and under Warden; a `progress` object under `--echo json`.
  Version 0.31 of the text, no field of the job file. The shape (the names, the line, the
  object's members) is the session's, and stands ("They all stand", 2026-12-29). Its check passed at the first
  try; tagged on `6081705` (tag object `47317626155b`) and installed. **The projects were
  told** the same evening: stride-10, tbLauncher-10, PELoader-10 (the request's own),
  tbIDEAutomation-10, z80js-11 and of tbdocs's two tbdocs-11, the owner's choice for the
  notice before read as standing; and later of the owner's push of it ("In hand").
- **Release 0.31.1** (the owner, 2026-12-29, "WSL refusal, release"): the factoring plan's
  steps 4 and 5; a warning where `limits.cpu` does not count a process that has no meter; and
  on Linux a job file with a process of `"host": "wsl"` refused by the process's name, where it
  was refused for its folder having no drive letter. The owner has read the words of both
  messages ("Yes, both are fine, tag and install"). Its check passed at the first try; tagged
  on `fe3e73e` (tag object `db9c7812eccf`) and installed. **The projects were told** on
  2026-12-29: stride-10, tbLauncher-10, PELoader-10, tbIDEAutomation-10 and tbdocs-11, and of
  z80js's two open z80js-10 (the owner: "z80js-10"). **Pushed by the owner** the same
  day, read with `git ls-remote`: `main` at `fe3e73e` and `spec-0.31.1`; the notices, sent
  before it was seen, said that the tag was not on GitHub, and the same six were **told of the
  push** after ("Yes, tell them").
- **Release 0.32.0** (the owner, 2026-12-29, "Release 0.32.0"): what kept the machine busy while the
  brake was on, by Warden's snapshots and a right click in Lookout; a unit far past its longest run
  said to be; the mend of a `retry` after a stop; the factoring plan's step 6. Version 0.32 of the
  text, no field of the job file. Its check passed at the second try, the first stopped by
  `ServiceLanes`' test of three jobs on one service on a full machine (mended, test-only); tagged on
  `3e8b2ee` (tag object `67108107c9e8`) and installed. **The projects were told** on 2026-12-29:
  stride-10, tbLauncher-10, PELoader-10, tbIDEAutomation-10, z80js-11 and tbdocs-11 (the owner:
  "z80js-11 and tbdocs-11"). **Pushed by the owner** the same day, `main` at `3e8b2ee` and
  the tag, read with `git ls-remote`, and the same six told of it. **The brake's snapshots are taken since 20:10 that day;**
  an open Lookout has the right click once it is started again.
- **Release 0.33.0** (the owner, 2026-12-29, "Release 0.33.0"): a unit that names no wall limit is ended
  after 2 hours; `drover.process` names the lowest version it needs; a Warden logs why it ends, a logoff too, and the next
  one a silent end; a job says its Claude session. Version 0.33 of the text: `null` for `limits.wall`. **Not tried: a
  real logoff;** the line is tested by Windows' message sent to Warden's window. To look at after the owner's next one.
  Its check passed at the second try, the first stopped by a test's two units that wrote one file at once (mended, test-only) and by
  the refused alias below; tagged on `03a0c8a` (tag object `aebc47f3a720`) and installed. **The projects were told** the same
  night, the limit first: stride-10, tbLauncher-10, PELoader-10, tbIDEAutomation-10, z80js-11 and tbdocs-11. **Pushed by
  the owner** the same night, read with `git ls-remote`, and the same six told of it.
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
- **The machine's Warden runs 0.33.0** (process 50736, since 2026-12-29 23:34, by `--replace` at the
  owner's word, "Swap Warden to 0.33.0 once it's installed"). Installed beside it are 0.31.1 and 0.32.0, the last three kept
  (`bin\warden.cmd --installed`; `topics/installed-warden.md`). It has the brake
  of the file's defaults, 14, 13 and 2 s, and samples the machine's load. It can be replaced
  under running jobs by `bin\warden.cmd --replace`, each use the owner's word
  (`topics/replace-under-jobs.md`); done thirteen times from 2026-12-20 to 12-29, with up to
  twelve jobs, in 1.2 to 3.1 s.

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs. A
   `python/tests/runs.csv` changed and not committed holds the lines of runs since the last
   commit: commit it (below, "In hand").
2. **Then ask the owner what comes next: no work is under way.** No candidate is
   put; what is open is under "In hand" and "Open". Held by the owner: a Linux Drover inside
   WSL as a client of the Windows Warden ("Not now", 2026-12-29). Each mend has a test that fails on
   the code before, run on a copy (`topics/testing.md`). Work is started only at the owner's word.
3. For work on Lookout, Warden's messages or the history, read `topics/lookout.md` (sections 3, 9
   and 10), `topics/monitor-api.md` (sections 3, 4a and 9), `topics/history-store.md` (section 8)
   and `spec/monitor.md`.

## In hand

- **The factoring plan** (`topics/review-0.29.0/factoring.md` section 4; the owner, 2026-12-28,
  "Let's continue with the factoring plan, please."): **steps 0 to 6 and 8 are done, and step 7
  is left** (`topics/review-0.29.0.md`, its head, says what each did).
  - **Step 7,** Warden's messages (SW-7 and SW-10), waits for a change to those messages, as
    the reviewer advised and the session agrees; taking it up needs a restart of Warden.
  - **In release 0.32.0:** step 6 (`02a3dac`: `drover/report.py` and
    `drover/tries.py`, behaviour unchanged), and a mend of what it turned up (`10b4f3b`): a unit
    with `retry` left that fails after a stop was asked for is final, and its failure said,
    where `--echo json` said `again` and no line named it.
  - **How step 6 was held to the old code,** for a next move of the kind: 352 jobs on the set
    clock (`tests/drover_virtual.py`), 52 written and 300 random, run on a copy of the code
    before and on the new, their exit codes, lines with times, `result.json`, events and
    `lanes.log` compared byte for byte, in 7 s. The script was the session's, not kept.
- Beside it runs an experiment by itself, the next item.
- **Gathering experience of `--changed`, about a month from 2026-12-27** (the owner: "Let's
  turn it off for daily use. ~50% savings are good, but not good enough to warrant trusting it
  *yet*."; `topics/testing.md`, `topics/owner-decisions.md`). Daily runs are whole runs. One in
  which tests fail runs each again alone, and those that fail again by `--changed` against the
  map of the last whole run that passed, which is of `fe3e73e` now (`bootstrap/impact.json`);
  every run of the Python tests adds its line to `python/tests/runs.csv`, **which the session
  commits** with its next commit and before it ends a turn (`WIP.md`). **The line of
  2026-12-29 00:16:05 is not to be counted:** its `--changed` run was stopped by the session,
  so that it says it found neither failure. A whole run that keeps the
  map says its verdict again as its last line, for the release check (`4a03bc0`). Due about 2027-01-27: read `runs.csv` and put to the owner whether `--changed` chose
  and found each failure that was no fluke. What is known so far: over 24 commits it would run
  48% of the lane-seconds on average (0.1 to 15% for test-only, text and branch-local commits, 60%
  for a release, 56 to 87% for code every real run passes through); two recordings at one commit
  choose alike; a change only a Warden process ran is met by picking the 37 tests that start
  Warden or Drover in another process; what a fixture's or a unit's own process runs is found only
  by its file's name in the tests. The figures came from a replay script in the session's
  scratchpad, not kept; `python python\tests\impact.py select BASE HEAD` gives one commit's
  choice against the map (an older commit's lines are translated to the map's).
- The review of 0.29.0's order is done (release 0.29.3), the minors after it (release 0.29.4)
  and WK-6 and DV-7 (release 0.29.5). **Pushed by the owner,** as read
  on GitHub with `git ls-remote` on 2026-12-29: `main` at `b99acbb`, and every tag up to
  `spec-0.33.0`; `git log origin/main..` lists what is not pushed. Commits, tags and releases are the session's; a push, a
  restart and a swap the owner's (`WIP.md`). The machine's Warden is on 0.33.0, so a swap is
  made by code that has WK-6's mend (above, "Where things stand"). **Up to release 0.32.0 a logoff ends Warden and leaves no line in its log:** the
  owner's of 2026-12-28 00:33 ended process 49848 after its last line at 00:31:59, no crash
  and no reboot (Windows' events, Explorer started 11:02); the next run started 15548 at 11:03. Open for the owner, each to be put as its own question, with what is built, what
  weighs, the options and a recommendation:
  - **the projects' Linux runs inside WSL go alone, outside Warden:** on 2026-12-28 from about
    20:14 z80js's `drover run jobs/test.job.json --only vitest --width 8` and pe-ci's
    `drover run batch/linux.job.json --width 4`, each a Linux Drover alone in WSL, held WSL's
    load near 80 of 16 processors, unseen by the machine's Warden, whose brake then held its
    own jobs back; this repository's WSL tests stalled under it. The session's suggestion,
    that a Linux Drover inside WSL could run as a client of the Windows Warden, is held: a
    draft of its design was offered on 2026-12-29 ("Not now"). Telling those sessions of their load
    was offered, and the owner chose tests robust to load instead;
  - **the review's findings still open** (`topics/review-0.29.0.md`, "Findings, by cause", where
    each row says whether the session checked it), chosen next on 2026-12-28 ("Review's
    findings"). **SW-9 and DE-7 are mended** (release 0.30.0, above). DE-6's four
    choices are decided (the review's head). To be weighed as use shows them, DE-4, DE-5, DE-9, DE-10,
    DE-11, LX-5, LX-8 to LX-14, SW-7, SW-10 (both step 7 of the factoring plan), WK-4 and WK-5;
  - whether the open session "PR titles and descriptions" belongs to a project that uses
    PicoLanes.
  - **The WSL clone** (`/root/lanes-trial`) is at `fe3e73e`, 0.31.1, as the release check left
    it. The step resets the clone to the commit it checks; reset it by hand before a
    Linux run of one's own.
  - **The tests that failed under a full machine are mended, test-only** (the owner,
    2026-12-28, "Yes, look into them", "Yes, all nine"; `topics/fixed-times.md`, "Mended:
    nine that a full machine failed"): read from the kept runs, no fault of Warden or Drover
    found; `Expected`, `ServiceLanes` (the fake ninja's twin too), `Services`, `Replaces`,
    `Builds`, `ChainOrder`, `Timing` and `Watch` go by events or recorded values in place of
    fixed times, each failing under a forcing on the code before and passing after, and a
    whole run passed. **`Following`** (`one_that_uses_one_lane_gives_the_rest`) is not mended,
    its cause not settled: it now asserts first that `a` was told seven, so that the next
    failure keeps its lanes trace. To watch: whether it fails again, and what its trace shows.
    Of 105 whole runs on clean trees before, 13 had a failure.
- **To watch: a start of the `python` alias that Windows refused** (`WinError 5`), once, in the first release check
  of 0.33.0 on a full machine (2026-12-29): `test_drover.Run.test_what_the_alias_starts_inside_a_unit_is_put_back_in_its_job`,
  whose unit starts the install manager's alias itself. The first in `runs.csv`; it passed when run again, and why it was refused is not known.
- **The tests are to pass under load** (the owner, 2026-12-28, `topics/owner-decisions.md`).
  **The WSL tests are traced, not yet mended** ("Trace WSL first"): in the third check of
  0.30.0 the five of `test_drover.Groups` and `Run.test_processes_inside_wsl` stalled twice,
  their processes inside WSL listing nothing within 120 s, while two projects' runs alone inside
  WSL (z80js's vitest, pe-ci's `batch/linux.job.json`) held its load near 80; a WSL start then
  took 0.2 s once the load fell, so the cause is not settled. Each now leaves
  `notes/<test>.trace.txt` (`topics/testing.md`). To watch: the next such stall, and what its
  trace shows. **`Priority` and the `ServiceLanes` start tests are mended** ("Yes, both";
  `topics/fixed-times.md`): the timing units end only once `u` has begun, and the unit's start
  is judged by the order of Drover's own `lanes.log`, each failing under a forcing before and
  passing after.
- **The projects were told of 0.30.0** on 2026-12-28: the six of the eight that have a session
  open (stride-10, tbLauncher-10, PELoader-10, tbdocs-11, tbIDEAutomation-10 and z80js-11, the
  higher number), with the tag object and commit, what `{python}` is and its limits, that
  nothing of theirs needs to change, that `spec-0.30.0` is not on GitHub until the owner's push
  and `spec-0.29.5` is, and that Warden 0.30.0 is installed and nothing waits on it.
  tbSkiaSVGInterop and vc had no session and were not told. Their reading is not known. **Told
  of the owner's push of `spec-0.30.0`** the same day ("Yes, tell them"), each message with
  the whole notice, since stride-10, tbLauncher-10 and tbIDEAutomation-10 had passed to new
  sessions: stride-10, tbLauncher-10, PELoader-10, tbIDEAutomation-10, z80js-11, and of
  tbdocs's two open (tbdocs-11 and tbdocs-12) tbdocs-11, at the owner's word ("tbdocs-11").
  **Of 0.31.0** they were told as "Where things stand" says, as not on GitHub until the
  owner's push. **Told of that push** on 2026-12-28 ("Yes, tell them"), each message with the
  whole notice of 0.31.0, read on GitHub with `git ls-remote` first: stride-10,
  tbLauncher-10, PELoader-10 and tbIDEAutomation-10, and of the two open of each, z80js-10
  and tbdocs-11 (the owner: "z80js-10 and tbdocs-11"; z80js-11 had the notices before). tbSkiaSVGInterop and vc have been told of
  none of 0.30.0 to 0.32.0: neither had a session open. A project session's name passes to
  a new session as it is cleared, so a notice is written to stand on its own.
- **Of earlier releases:** the projects were told of 0.29.5 on 2026-12-27, of the eight that
  pin PicoLanes, of z80js's two the higher number ("Eight, z80js-11"), and the owner told
  them of its push ("I'll handle it"). One open session, "PR titles and descriptions", is of
  no project found, and was not told. Moving a pin is each project's, at the owner's word
  there.
- **Where the projects' pins stand,** read here on 2026-12-27 in the six project folders first
  found beside this checkout: each pins `spec-0.29.2` in its PicoLanes submodule (tbIDEAutomation
  and VideoCreator, found later by their `.gitmodules`, not read for it), and none of their job
  files names a shared service's version older than `broker-hold-4` and `lease-v6-t2-2`. **Every
  project's PicoLanes submodule now has GitHub's URL** (read in `.gitmodules` on 2026-12-27, eight
  folders), so a project gets a tag only once the owner has pushed it; every tag up to
  `spec-0.33.0` is pushed. The pins were not read again since 2026-12-27.

- **The brake is in release 0.24.3** (`topics/brake.md`):
  new grants held back while 14 of 16 processors have been busy for 2 s, until fewer than 13;
  off under system load; the free lanes held back dotted on Lookout's strip. The brake and the
  machine's load are kept in the history and drawn in Lookout's larger views (the owner,
  2026-12-20). Only a Warden that reads its settings has it, the file there or not. To watch on the machine's Warden under
  real load: **measured on 2026-12-29** (`topics/brake.md` section 8): on 28% of the time, 72
  lane-hours held back in a week, at most half of them with a processor idle; over half of the
  machine's load is not the units'. The owner left it as it is, and asked for snapshots of what loads the
  machine: **in release 0.32.0** (`topics/brake.md` section 9, with the session's
  choices the owner has not read; `spec/monitor.md` section 8e): Warden's `causes.py`, and a right click
  on a braked lane in Lookout.
  **Three of z80js's four jobs named no session**
  in the first live snapshots: the shell that started them had exited, which cuts them from their session. **Mended
  at the owner's word ("Build it"), since release 0.33.0:** Drover says its session in its `hello`
  (`topics/brake.md` section 9); a project has it with its pin, and it needs a Warden of that release too. Seen while it was
  tried: a script of session stride-10, started outside Warden, with about 8 processors. The projects need no new pin for it;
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
  first's and the unfiltered one before it. Its tags are pushed by the owner, `spec-0.29.4`
  among them (2026-12-27). `git ls-remote` reads them from here with no sign-in when git may not
  ask for one (`GIT_TERMINAL_PROMPT=0`, in Git Bash; 2026-12-27, `spec-0.29.4` there as here).
  The owner's pushes may rewrite what was not yet pushed: on
  2026-12-26 two commits of `STATUS.md` became one, so the hash that one's message cites for
  `origin/main` is in no history now.
  **The existing repository, `origin`, is public since 2026-12-26,** renamed
  `Sunderland-Ober-Consulting/PicoLanes`. Every project's PicoLanes submodule points at it
  (read 2026-12-27; "In hand", "Where the projects' pins stand"). The licence is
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
- **A hung unit with no wall limit** (tbdocs-13's report, 2026-12-29, checked in the history and the
  log): J-10475 to J-10477, one unit each, held 3 of 12 lanes for 40 minutes while other jobs waited,
  until stopped by hand; the unit's runs on record take up to 41 s. **`status` and Lookout now say
  that a unit is far past its longest run** (`topics/monitor-api.md` section 9, item 11), since release
  0.32.0. **A default wall limit of 2 hours
  is there since release 0.33.0** (`spec/job-file.md` section 5).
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
