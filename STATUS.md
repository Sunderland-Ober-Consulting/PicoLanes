# Status: how things stand

What is in hand, what waits for the owner, what to watch and what is open. A session that works
on PicoLanes reads this after `WIP.md`, and it is the file a handover edits. It says how things
are now; what was done is in `git log`, what each release brought in `spec/CHANGES.md`, and the
owner's decisions in `topics/owner-decisions.md`.

## Where things stand

- **The spec is at version 0.44; the newest release is `spec-0.44.0`.** `spec/CHANGES.md` says
  which release of Warden each feature needs. `git log spec-0.42.0..` lists what is committed since.
- **Pushed by the owner,** as read with `git ls-remote` on 2027-01-01: every tag up to `spec-0.43.0`, and `main` at `3cf2bbc`.
  `git log origin/main..` lists what is not pushed.
- **The machine's Warden runs 0.43.0** (process 50520, since 2027-01-01 20:27, by the owner's run of `bootstrap\switch-warden.ps1`), **and its broker is the Python one** (process 56248), which Warden starts as it starts itself. It serves the jobs evenly and with no `boost`, and gives ports to a process that asks.
  **0.44.0 is installed since 2027-01-01 and waits for the owner's run of `bootstrap\switch-warden.ps1`,** which stops Warden once its jobs are over, asks the broker to stop, and starts both anew; 0.42.0 is there too, the last three kept (`bin\warden.cmd --installed`; `topics/installed-warden.md`). The history as it was before 0.34.2 is `history-before-0.34.2.db` beside `history.db` (187 MB, checked): to be
  deleted at the owner's word, once 0.34.2 or later has run for some days. Warden has the defaults for what its settings do not name: the
  brake (14, 13 and 2 s) and `wall`, 2 hours. A swap under running jobs is `bin\warden.cmd --replace`, each use the
  owner's word (`topics/replace-under-jobs.md`): done nineteen times to 2027-01-01, with up to twelve
  jobs, in 1.2 to 3.1 s but for the one to 0.38.0, 4.1 s, whose first start gives the history a column, and the one to 0.34.1, 4.6 s; why was not looked into, and the next was quick again.
- **Where the projects' pins stand,** read in their last commits on 2027-01-01 after 0.42.0 was pushed, none moved past 0.37.0 yet: `spec-0.37.0` in stride, tbIDEAutomation (`ext/PicoLanes`), twinBASIC-documentation and z80js; `spec-0.34.3` in
  PELoader, whose checkout has 0.35.0, and in tbLauncher; `spec-0.29.2` in VideoCreator and tbSkiaSVGInterop. Each has GitHub's URL for its submodule, so it gets a tag only once the owner has
  pushed it. Moving a pin is each project's, at the owner's word there.
- **What the projects were told.** Each release that is not Warden's alone is told to stride-42 (and not stride-10), PELoader-10, tbLauncher-10, tbIDEAutomation-10, z80js-11,
  z80js-10 and two projects no file here names. Each such notice up to 0.41.0 is sent, and the tags it names are on
  GitHub since: nothing is left to send, and **the owner tells the sessions of a push** ("I'll let other sessions know myself"). Who was told what on 2027-01-01: of 0.39.0 all with a session open but stride-42 and one of the unnamed; of 0.40.0 PELoader-10, tbLauncher-10,
  tbIDEAutomation-10, z80js-11, z80js-10 and the unnamed one that asked for it; **of 0.41.0 tbLauncher-10 and one of the unnamed only** (the owner: "The only sessions that need to know"). 0.38.0 and 0.42.0 are Warden's alone: of the first they were told the rule for names ("In hand"), of the second nothing.
  tbdocs-12 was told of none ("Not this time"), and tbdocs-11 that 0.37.0 is the newest. Whether the docs site is told of a release is not decided: ask each time.
  Whether they are told of a push too is asked each time: yes for 0.34.2, 0.34.3, 0.35.0 and 0.36.0, no for 0.34.1, 0.37.0, 0.40.0 and since. tbSkiaSVGInterop and VideoCreator had no session open since 0.29.5.
  Whether a notice was read is not known, and a session's name passes to a new one as it is cleared, so a notice is written
  to stand on its own.
- **The reviews of 0.17.2, 0.21.2 and 0.29.0 are worked through,** every finding mended, dropped or decided (`topics/review-0.17.2.md`,
  `topics/review-0.21.2.md`, `topics/review-0.29.0.md`): each one's head says what is mended, in which release.
- **The session's choices up to 0.33.0's build stand** (the owner, 2026-12-29, "They all stand"). Those made in
  building what was decided after that are under "In hand".

## What to do first

1. **Look before acting.** `git log --oneline -5` and `git status`; `bin\drover.cmd status` says
   whether Warden is up, which release it is, with what budget and which jobs. A
   `python/tests/runs.csv` changed and not committed holds the lines of runs since the last
   commit: commit it (below, "In hand").
2. **Ask the owner what comes next: nothing is half done.** The next large work is **the broker in Python,** decided on 2027-01-01. The broker itself, Warden's messages and Drover's `desktop` are in release 0.43.0. Since then the service is removed and any broker used, in release 0.44.0 ("In hand"). Whatever comes next waits for
   the owner's word; read `topics/broker.md` whole before it. Small questions that wait for an answer: whether the order `"least"` is taken out of the code,
   and whether the fault "is passed twice" is looked into (both "In hand"). Due, or waited for:
   - **after some days of 0.42.0** (the machine's Warden since 2027-01-01 17:04), what a short job waits for its first lane now that it has no `boost`: `python -m warden.waits 72 --job PROJECT:JOB` in `python/`, against the days before. In the simulator short jobs ended 4 s later at most; on real work nothing was measured;
   - **once projects pin 0.39.0, which units its warning names,** and whether those that `topics/brake.md` section 12 lists claim more or use less. How to measure it again is there;
   - **a word from PELoader-10,** if it comes, on a unit that hung ("In hand"). It need not answer.

   What else could come is under "In hand" and "Open"; none is chosen. Named by the owner as later work: alone by force on Linux CI and in WSL ("Open").
   Offered by the session and not taken up: a survey of the history for work that the projects' suites waste, as units that hold lanes and use little CPU time. Held by the owner: a Linux Drover inside
   WSL as a client of the Windows Warden ("Not now", 2026-12-29). Each mend has a test that fails on
   the code before, run on a copy (`topics/testing.md`). Work is started only at the owner's word.
3. For work on Lookout, Warden's messages or the history, read `topics/lookout.md` (sections 3, 9
   and 10), `topics/monitor-api.md` (sections 3, 4a and 9), `topics/history-store.md` (section 8)
   and `spec/monitor.md`; for the brake and what loads the machine, `topics/brake.md` (sections 8, 9 and 12).

## In hand

- **In release 0.41.0** (the owner, 2027-01-01, "Build it first" and "Make the release"), Drover's, Warden's and both modules': **a process asks for `n` ports in
  Droverish while it runs,** 32 at most at a time (`spec/droverish.md` section 4d, `topics/ports.md` section 1a; the session's choices in it are in section 2 there). It needs both, and the machine's
  Warden has it. Not tried with a real IDE or compiler. It was tagged by hand with no complete check
  ("Tag it as it is"; the tag's message says what was run); the check of 0.42.0, whose tree has it, was complete and passed.
- **In release 0.44.0** (the owner, 2027-01-01, "then make the release"; `topics/broker.md` section 6): the shared service `tbbroker` is gone, and a job file that declares it is refused; Warden takes leases from any
  broker that serves the pipe; `lookout/trial.py` has its desktop through Drover. An older broker of ours that is idle gives way as the machine's Warden starts. The broker's ports are 7100 to 7599 in it, and 48000 to 48199 in the one that runs until it is started anew.
  **No session is told of 0.44.0 yet:** it stops a job file that declares the service `tbbroker` at the new pin, so they are to be, at the owner's word and once the tag is pushed.
- **To look at after some days of 0.43.0 and the Python broker** (both since 2027-01-01 20:27): how the projects' clients do on it, which none had been tried on; `FAULT` in
  `%LOCALAPPDATA%\tbbroker\tbbroker.log`, which a session reads from outside the app, since inside it sees the app's own old copy. A job of two processes with `"desktop": true` ran on it that evening, each on its own desktop.
  **stride's `tools/run_launch.py` takes no broker that is not named `tbbroker.exe`:** until it does, its launches make desktops of their own, which leak in DWM. stride had no session open to be told.
  **Told of 0.43.0 and the new broker on 2027-01-01,** at the owner's word: tbLauncher-10, tbIDEAutomation-10, PELoader-10, z80js-10 and z80js-11. Not stride, which had no session, nor tbdocs-12, whose own
  client speaks to the broker, nor a parked one.
- **tbbroker becomes a Python program of this repository** (the owner, 2027-01-01; `topics/broker.md`): a process of its own, with its own
  protocol, and Warden offers the same brokerage in its messages. **In release 0.43.0** (the owner, 2027-01-01, "Let's make the release"): **slice 1,** `spec/broker.md` and `python/tests/test_broker.py`, which `tbbroker.exe` passes, **and slice 2,** the pool, `python/broker/pool.py`, **slice 3,** Windows' calls, `python/broker/machine.py`, **slice 4,** the server, **slice 5,** its command, `bin\broker.cmd`, which a Warden's install takes along, **slice 6,** Warden's messages, `python/warden/brokerage.py`, **and of slice 7** Drover's `desktop`, `python/drover/desktops.py`; nothing that runs has changed. **Not yet read by the owner:** `spec/broker.md`, and `topics/broker.md`'s text. The four choices of its
  section 3 that were put to the owner stand ("I confirm your 4 choices"); the order of the slices and the names of the messages were shown and not remarked on.
  All that the broker offers goes through Warden, slots and ports too.
  `for` and the form of several ports stand ("They stand"). **Not read by the owner:** the session's choices in slices 2 to 7, listed in that file's section 5.
  How a compiler is told its ports is the owner's.
  The broker goes on giving desktops, slots and ports by its own protocol, until everything uses Drover (the owner).
  **Not decided:** where the twinBASIC sources go, which tblaunch compiles in.
- **In release 0.40.0** (the owner, 2027-01-01, "Build it" and "Make the release"), Drover's alone: **a plain process's unit has its peak memory in `result.json`** (`spec/running.md` section 4),
  `peak_process` and `peak_tree`, in bytes. A project no file here names asked for it. Of the session's own choice: the names, bytes,
  the largest of a unit's tries, each put to the owner before "Build it". Not yet read by the owner: the text of section 4 on committed memory, and the lines in `spec/limits.md` and `spec/README.md`.
  The test made less strict for it stands (`topics/owner-decisions.md`). Tried on small processes only, no build of several GB.
- **The jobs are served evenly again** (the owner, 2027-01-01, "we have to undo that change"; `topics/long-jobs.md` section 6): the order of 0.38.0, the least left first, gave a long job nothing while short ones kept
  coming. The machine has the even order since 2027-01-01 16:28, by `order` in `warden.json` and a reload. **In release 0.42.0 the default is even again;** releases 0.38.0 to 0.41.0 take the other
  for a settings file that does not say. Not decided: whether `"least"` is taken out of the code. What holds long jobs back otherwise is in that file's sections 1 to 3.
- **In release 0.42.0,** Warden's alone (the owner, 2027-01-01, "Make the release"): **the setting `boost`, 0 by default** (`topics/long-jobs.md` section 6), in place of the 30 lane-seconds for which a new job was served first. **Shown to the owner and not remarked on:** that of jobs with as few lanes the longest wait goes first, which 0 alone
  did not do without, and that the lanes over the budget still go by the 30.
  A check of `sim/test_random.py` was narrowed with it: a build's lane "granted and cut in one pass" is a fault only of a job that wants no more; of one held to an even share it is the share that another's `go` made smaller, which the code before did too (5 of 5,000 schedules).
  With the fault of 2026-12-17 put back the narrowed check finds it 87 times in 1,500.
- **Found with it, and not looked into:** in the random schedules with sated builds, 1 in 2,000 says that a unit "is passed twice" for a resource by one job (seeds 1396, 3823 and 5026 of the mix `("sated",)`), on the code before `boost` too. The suite runs 60 of each mix, and meets none.
- **The same name is the same work** (`spec/job-file.md` section 1a): nine sessions were told on 2027-01-01, tbdocs-11 among them, whose jobs `one` were the worst and are gone since 2026-12-29.
- **In release 0.39.0** (the owner, 2027-01-01, "Build the warning" and "Make the release"), Drover's alone: **Drover warns of a unit that uses far more processors than its lanes**
  (`spec/running.md` section 4). What was found before it, and in which jobs, is in `topics/brake.md` section 12.
  The session's choices in it stand (the owner, 2027-01-01, "They stand"; `topics/owner-decisions.md`). The sessions told of the release had their own project's figures with it.
- **Two notes to projects, at the owner's word on 2027-01-01, the first answered:** to tbIDEAutomation-10, that some four of the six minutes of each conformance run are, by its code and its logs, a 10 s timer
  that each of its 24 test files leaves running (`stopIde`), and not to split the run before that is mended. It says the same day that it is mended (its commit `e713b0f`): each of the two units takes 102 s where it took about 360, by its account. To PELoader-10, that `win-live/inherit_pipe` had hung for over an hour in J-14614: the job
  was stopped at 13:35, and why it hung is not known here. It hung under 0.37.0, an hour before the swap to 0.38.0.
- **In release 0.35.0:** what was left of the reviews of 0.29.0 and 0.17.2, each mended, dropped or decided (their heads), and with it **a run alone by
  Warden's rules** (`topics/alone-dispatch.md`), which every run on Linux is. **Tried** on 2027-01-01 on PELoader's whole Linux job in a clone in WSL, its
  builds by gcc and clang among it: all 1,392 units passed (`topics/linux.md` section 5), which is the real use the owner wanted ("It counts").
  The sessions were asked to report a job that it harms. **The older way is removed in release 0.37.0,** and with it the variable `DROVER_ALONE_RULES`.
- **The session's choices in 0.35.0 and 0.34.3 are answered, one by one** (the owner, 2026-12-31; `topics/owner-decisions.md`): what they changed is next.
- **In release 0.36.0** (the owner, 2026-12-31, "Build them", "Build the two cheap improvements" and "Make the release"; `spec/CHANGES.md`): the error for a key given twice, Warden's log line
  for a job whose process Windows did not name, the second Ctrl+C on Linux, the warning of a unit too wide for a run alone, and the snapshots that have what
  ended between two readings, with interrupts by themselves. The session's choice in it, that the warning is given for the
  first such unit of each process, stands (the owner, 2027-01-01).
- **In release 0.34.3:** a ninja build on Linux (`topics/linux.md` section 5),
  and the rows "later" of the review of 0.33.0: WK-6, WK-7 and DV-8 in the package, LK-4's test and LK-6 in Lookout.
  A real ninja, 1.13.2, is in the clone's venv since that day, and the tests that want one pass with it
  and are found by themselves; real builds by gcc and clang passed there on 2027-01-01.
- **In release 0.37.0** (the owner, 2027-01-01, "Make the release"), Drover's alone: a unit that cannot fit beside its job's builds starved them (found 2027-01-01, `topics/linux.md` section 5; the owner,
  "Mend it"). It is not put on offer until it fits (`topics/design-server.md` section 4.5). The tests of builds, the clock's and the simulator pass, on Linux those of builds, and the round that
  showed it takes 42 s where it took 66. The session's two choices in it stand (the owner, 2027-01-01, "Both stand"; `topics/owner-decisions.md`).
- **In release 0.34.2:** a Drover's standard input ends in that Drover, in the spec (job-file.md section 10)
  and in Drover (`process.take_stdin`). How a pipe can be waited for on Windows, and why Drover
  goes on as it does, is in `topics/owner-decisions.md` ("A Drover's standard input ends in that Drover").
- **In 0.34.2 too, and Warden's: the brake's snapshots are compressed on disk** (the owner, 2026-12-30, "Build it";
  `topics/history-store.md` section 8, item 11). The machine has it since 2026-12-31 00:27. No release before
  can read them, which is no matter since Wardens only move forward, so `--uninstall` is no clean way back once it has
  run: `history.db` was copied aside before it was installed ("Where things stand").
- **In 0.34.2, in both: a job's CPU time counts the units that run** (the owner, 2026-12-30, "Let's do the status
  fix"; `topics/design-protocol.md`, "Questions and liveness"), each 5 s with Drover's ping. It needs a Drover and a Warden of that release.
- **Jobs are run sparingly for now** (the owner, 2026-12-30: "run job parts selectively, only to test/try what we directly work on. For
  now."): no whole run of the tests without the owner's word while this stands. A release's check has whole runs, so it is asked for too
  (0.34.3's was: "Run the check"; those since 0.35.0: "Make the release").
  **When a check fails for a small thing, ask before the whole is run again** (the owner, 2027-01-01: "Do not re-run all tests, only the failed ones please"). It runs its quick steps first since that day (`topics/releasing.md`).
- **The shared services keep no checkout, once each project's job files say so** (stride's request; the owner, 2026-12-30, "Do it now"):
  the declarations in `spec/shared-services.md` have `"cwd": "/"` and the path through `{root}`, at the same `version`. Until every
  project has copied them anew, the checkout of one that has not is kept when its job starts the service. Told on 2026-12-30:
  stride-10, tbLauncher-10 (59 committed files name a holder) and tbIDEAutomation-10 (11). PELoader and z80js have no job file that
  declares one, and were not written to.
- **To look at after some days of 0.33.1** (the machine's Warden since 2026-12-30 02:24): whether lanes kept for a wide unit stand idle less, now that a one-lane
  unit whose list expects nothing is let through by the history (the owner, 2026-12-30, "Use the history"; `dispatch.Offer.short`).
- **The review of what changed, after 0.33.0** (2026-12-30, `topics/review-0.33.0.md`): 23 findings, none critical.
  Mended: LK-1 to LK-3, and WK-1 to WK-3, in release 0.33.1. WK-4 and WK-5 in 0.34.0. DV-1, DV-5 and DV-6 in
  0.34.1 (Drover's; the owner, 2026-12-30, "Fix those"). DV-2 to DV-4 and DV-7, the tests' own tools, after it ("Mend the test
  tools"). WK-8, WK-9 and LK-5 after that, at the
  owner's word, in 0.34.2. Its rows "later" in 0.34.3. None is left.
- **Warden looks for the install manager's launchers in every Drover's place** (the owner, 2026-12-30, "Build it"; `topics/llvm-cache.md`
  section 8h), since release 0.34.1. An idle Drover used 0.15 of a processor and uses none now. It needs
  both: a Warden of 0.34.1 or later, which the machine's is, and each project's pin moved to it. Measured on 2026-12-30 over 15 s:
  z80js's six Drovers of 0.33.0 used 0.21 to 0.23 of a processor each, PELoader's of 0.34.1 0.008.
  To look at then: how often a real job has a launcher of its own, which is what the saving hangs on.
- **The session's choices up to 0.34.2 that were listed here as not read stand** (the owner, 2026-12-31, one by one).
- **To look at once a project pins 0.33.0:** that its jobs put in the background name their Claude session in Lookout.
  Three of z80js's four named none on 2026-12-29, the shell that started them having exited; since 0.33.0 Drover
  says its session (`topics/brake.md` section 9).
- **The load that is not the units'** was over half of the machine's in the week to 2026-12-29 (`topics/brake.md` section 8), and 42% in
  the 28 hours after (section 11). What is known of it since, in `topics/short-processes.md`:
  - **the processes too short to be seen** are mostly the jobs' own by short samples of 2026-12-31, and a part of what was unseen is interrupts. The snapshots
    of 0.36.0 show more of both. To look at after some days: how much is `unseen` still, which was 2.2 processors before (in the first two hours, 2027-01-01: 1.5, and interrupts 0.26; the evening before, 2.4). Only if it is much are readings each 250 ms worth it;
  - **the antivirus** used 1.6 processors while the brake was on, then 1.2 once the owner had excluded `D:\wc` and `C:\lt` (2026-12-31 16:31); most of the cost was not in scans.
    Git's own program is excluded too since 23:15 that day, Git for Windows' and SmartGit's: compared on 2027-01-01, no gain is shown, 0.97 after 1.13, within what it varies by itself
    (`topics/short-processes.md` section 4). The exclusions are the owner's alone to set
    or take away; the owner had been turning the whole protection off every few hours, so a stretch without `MsMpEng.exe` in any snapshot is one with it off.
- **Gathering experience of `--changed`, about a month from 2026-12-27** (the owner: "Let's
  turn it off for daily use. ~50% savings are good, but not good enough to warrant trusting it
  *yet*."; `topics/testing.md`, `topics/owner-decisions.md`). Daily runs are whole runs. One in
  which tests fail runs each again alone, and those that fail again by `--changed` against the
  map of the last whole run that passed on a clean tree (`bootstrap/impact.json`, of the last such run);
  every run of the Python tests adds its line to `python/tests/runs.csv`, **which the session
  commits** with its next commit and before it ends a turn (`WIP.md`). **The line of
  2026-12-29 00:16:05 is not to be counted:** its `--changed` run was stopped by the session,
  so that it says it found neither failure. **`dirty` may say `yes` wrongly up to 2026-12-30** (DV-4): a second whole run
  on a commit counted `runs.csv` itself, and kept no map. Due about 2027-01-27: read `runs.csv` and put to the owner whether `--changed` chose
  and found each failure that was no fluke. What is known so far: over 24 commits it would run
  48% of the lane-seconds on average (0.1 to 15% for test-only, text and branch-local commits, 60%
  for a release, 56 to 87% for code every real run passes through); two recordings at one commit
  choose alike; a change only a Warden process ran is met by picking the 37 tests that start
  Warden or Drover in another process; what a fixture's or a unit's own process runs is found only
  by its file's name in the tests. The figures came from a replay script, not kept;
  `python python\tests\impact.py select BASE HEAD` gives one commit's
  choice against the map (an older commit's lines are translated to the map's).
- **The tests are to pass under load** (the owner, 2026-12-28, `topics/owner-decisions.md`). A test that a full
  machine fails is mended, test-only, and shown by a forcing to fail before and pass after (`topics/fixed-times.md`). On
  2026-12-29 four were: `ServiceLanes`' three jobs on one service, its tests beside a build, the kept snapshots, and
  two units of a WSL copy that wrote one file. **Not mended, and to watch:**
  - **The WSL tests** (`test_drover.Groups`, `Run.test_processes_inside_wsl`) stalled twice while other runs held WSL's
    load near 80. Each leaves `notes/<test>.trace.txt` now (`topics/testing.md`): see what the next stall's shows.
  - **A start of the `python` alias that Windows refused** (`WinError 5`), once, on 2026-12-29:
    `Run.test_what_the_alias_starts_inside_a_unit_is_put_back_in_its_job`. Why is not known.
- **The projects' Linux runs inside WSL go alone, outside Warden** (seen 2026-12-28: z80js's vitest and pe-ci's
  `batch/linux.job.json`), and the machine's Warden sees them only as load. A Linux Drover there as a client of the Windows
  Warden is held by the owner. Telling those sessions of their load was offered, and the owner chose tests that are robust to load instead.
- **The WSL clone** (`/root/lanes-trial`) is at the commit the last release check checked, `b3a1b58`, as read on 2027-01-01. The check resets
  it; reset it by hand before a Linux run of one's own.
- **The LLVM cache service at two threads and two lanes** (`lease-v6-t2-2`) was seen on 2026-12-31 held by two projects'
  jobs at once, its two lanes counted. How well it served them was not looked at.
- **Not tried on real work:** the install manager's `python` alias kept in a project's real job (since 0.24.4, `topics/llvm-cache.md` section 8h).

- **Two more projects run jobs under this machine's Warden, and stay unnamed here** (`WIP.md`, "What is never
  done"; the owner, "Keep it unnamed", of each). Both are told of releases. `drover status` shows them when they run.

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

- **Alone by force on Linux CI and inside WSL alone, with a short note, and Warden on a Mac** (the owner, 2027-01-01, "It's later work";
  `topics/owner-decisions.md`, "Making PicoLanes public"). Not built. The session's proposals, not answered: CI is told by `GITHUB_ACTIONS` or `CI`, WSL by the kernel's release, which has
  "microsoft" in it. A Mac needs another transport than named pipes, another way to hold a process's tree, and CPU time, which is not measured there now.
- **Several runs on Linux share no budget** (the review of 0.29.0, DE-5): each goes to its own width. A pool of slot locks in
  the user's lock folder would share it, with no fairness between jobs and no history. Runs alone have Warden's rules since 0.35.0, each for itself.
- **PicoLanes made public, Drover to run alone on Linux** (the owner, 2026-12-26;
  `topics/owner-decisions.md`, "Making PicoLanes public"). Found in the survey: a launcher project's 48 job
  files need Drover (43 start services from `modules/Warden/services/`), so it has no path
  without it. The alone mode's locks, containment
  and CPU time, Windows-only then, are built for Linux since (`topics/linux.md`), and `tool: "ninja"`
  since release 0.34.3. **The history is filtered twice** (`git filter-repo` 2.47.0, 2026-12-26).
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
  MIT (`LICENSE`), and `python/broker/` has the docs repository's notice in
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
- **The rate of short units: measured again on 2027-01-01** (the owner, "Let's tackle the rate of short units next"), on 0.37.0, a trial Warden of budget 8 and a machine a quarter to half busy.
  4,000 units of 10 ms, 8 at once, go at 510 to 520 a second; units that do nothing at some 1,000, and one at a time at some 800, so that a round trip is about 1 ms. Of processor time Drover takes 0.6 ms a unit
  and Warden 0.4; the temporary folder is 0.3 ms of Drover's, and not the most.
  **What it costs the projects,** by the week's history to that day, 446,000 units: those under 0.25 s are a quarter of them and have 0.4% of the lane time. A lane is held 3 to 4 ms past such a
  unit's end (median), also with 12 to 16 processors busy, 0.2 lane-hours in the week; the gap to a process's next unit is 1 ms (median). At 5 ms for each, short units are 0.3% at most of a
  kind of job's time. **The session's recommendation, to build nothing, was followed:** the owner went on to what holds long jobs back. What would make them quicker is to let Drover start a job's next unit without asking Warden.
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
