# Testing

How this repository's tests are run, what the runs mean, and the traps of writing a test. The
release check, which runs them all, is in [releasing.md](releasing.md); how the suite is a job of
PicoLanes is in [bootstrap.md](bootstrap.md).

## Running them

- **Every run of the tests keeps its full output in a file** (the owner: "Let's ensure we
  won't run builds without keeping the full output. It can waste quite a bit of time."). Send
  both streams to a file in the scratchpad or `%TEMP%`, one file for each run, and read the end
  of the file afterwards; never pipe a run through `tail` or `Select-Object -Last`. A failure
  that comes once in ten runs is otherwise lost.
- **Every run of a test goes through a job file** (the owner, 2026-12-13), and `bin\tests.cmd`
  starts each, under the Drover of the release in `python/tests/bootstrap.txt` and not this
  checkout's (`topics/bootstrap.md`); on Linux `bin/tests`, under that file's `linux` line, kept
  in `bootstrap/linux/`. No `python -m unittest` and no `npm test` by hand.
- **Before a whole run, the quick ones, and wait for them:** `bin\style.cmd`, then `bin\tests.cmd --only
  "tests/test_style.*" --only "tests/test_docs.*" --only "tests/test_release.*"`, some seconds. Whole runs of 15 to 28
  minutes were lost to a line too long and to a sentence a test holds (2026-12-29). No file of the tree is
  changed while a whole run or the release check goes on.
- **`bin\tests.cmd` runs the Python tests as a job of PicoLanes**, each test
  a unit.
  It takes one to fifteen minutes, by how full the machine is, keeps its whole output in
  `bootstrap/runs/`, fails a test that gives a `ResourceWarning`, and goes by the tests' own notes
  and not by Drover's word alone. `--only "tests/test_drover.JobFile.*"` runs a part. For daily
  work.
- **`bin\tests.cmd --changed` is not for daily use yet** (the owner, 2026-12-27: "not good
  enough to warrant trusting it *yet*"): a run that checks a change is a whole run, and
  `--changed` is run only to see whether it reproduces a failure the whole run found
  (`owner-decisions.md`, "This repository's tests under PicoLanes"). `--changed` runs, from
  `python/tests/impact.py`, the tests that ran what has changed since the map's commit.
- **A whole run in which tests fail runs each again alone** (`suite.again`), and where one fails
  again, taken for no fluke of the load, the tests `--changed` chooses against the map of the
  last whole run that passed, to see whether they find it; where `--changed` would run the whole
  suite, it is not run a third time. The run's verdict, its exit code and its last line, stay
  the whole run's. The tests a stopped run did not get to are counted, by Drover's `result.json`, and
  not run again; one the second run did not get to either makes `again_failed` say `not-run`, if none failed again.
- **Every run of the Python tests here adds its line to `python/tests/runs.csv`** (`suite.log`):
  when, the commit and whether the tree had changes, whole or a part, how many passed, failed and
  skipped, which failed, which failed again, and what `--changed` chose and found. **The session
  commits it** with its next commit, and before it ends its turn or hands over; its change does not
  count as one for keeping the map. Runs of another tree and the other jobs write none. A run in
  WSL's clone writes there, where the next reset loses it.
  Every whole run on a tree with no change outside its commit keeps that map,
  `bootstrap/impact.json`: the functions and lines each test ran, noted by `sys.monitoring` at
  no cost that could be measured. A changed line picks the tests that ran its statement, lines
  put in those that ran the lines either side, a statement outside functions those that ran a
  function using a name it binds; a line no test ran is named, and its function, if no test ran that,
  picks by the statements outside functions that use it; a test the map does not know is run; `RULES` in `impact.py`
  says what a file outside the map picks (`lanes.py`, `suite.py`, `impact.py` and the jobs: the
  whole suite), else a file is found by its name in the tests' code, else the whole suite runs.
  It cannot see code a test runs in another process but by that name. `python
  python\tests\impact.py select` says what it would run, and why, without running it. Over 25
  commits it ran 48% of the lane-seconds on average (`STATUS.md`).
- **Before a release, two runs of `bin\tests.cmd` in a row, both clean** (the owner, 2026-12-11),
  and the plain run when `bootstrap.txt`'s `windows` line or the tests' job changed since it was
  last done:
  `bin\release-check.cmd` runs them, with the WSL test, the Linux run in WSL's clone, sim, node, skew and Lookout, on the committed
  tree, and a tag is made only by `bin\release-tag.cmd` for a tree it passed
  (`topics/releasing.md`).
- **The plain run:** `bin\tests.cmd --plain`, eleven minutes or more: every test in one process,
  by unittest's own search, as by hand (`python/tests/plain.job.json`). It is under Warden, with a lane of
  its own and a backstop of four idle ones, since the machine is never quiet (the owner, 2026-12-20). One
  test and the class `test_drover.Groups` start WSL and run only with `DROVER_TEST_WSL=1`; some need a ninja of 1.13 or later and
  find Visual Studio 18's by themselves; three start a Warden outside the app through WMI and end
  it, and two start a pair of processes so (`ServiceTaken`), which end by themselves. One class or test is `bin\tests.cmd --only "tests/test_warden.Services.*"`.
- **A test that starts WSL leaves a trace** (`test_drover.WslTrace`; the owner, 2026-12-28, "Trace
  WSL first"): from 20 s on, every 10 s, how long a WSL process takes to answer, WSL's load and
  its processes' states, and what Drover has said, in `notes/<test>.trace.txt` of the run's
  folder, written as it goes, so that it is kept also when the wall limit ends the test and its
  output is lost. `lanes.py` names the file in `LANES_TEST_TRACE`; by hand it goes to stderr.
- **With `-W always::ResourceWarning` a full run gives no warning; keep it so.** Count the
  warnings in the kept output (`ResourceWarning`) before saying that a run passed, and before
  a commit or a tag that rests on it: never chain the commit to the run.
- **`bin\tests.cmd` is a job like any other,** and shares the lanes; so is the plain run, with its backstop.
- **No source file is swapped under a running suite:** the tests start processes that import
  the code from disk. To show a test failing on the code before, run it on a copy: `git
  archive HEAD python | tar -x -C <scratch>`, copy the new test file over, and run
  `bin\tests.cmd --tree <scratch> --only "tests/..."` from this checkout.
- `bin\tests.cmd --sim` (`sim/sim.job.json`): `test_random` (random schedules through
  `dispatch.py`, in four parts; `LANES_RANDOM=N` runs N in each mix; what it checks is in
  `topics/dispatch-sim.md`) and `test_scenarios` (the reviewers'
  scenarios). A new scenario is shown to fail on the old dispatcher before it is kept.
- `bin\tests.cmd --node` (`node/node.job.json`).
- `bin\tests.cmd --skew` (`python/tests/skew.job.json`, about a minute): this tree against every
  release from the floor in `python/tests/skew.txt`, both ways, each pair under a Warden of its
  own (TE8). The releases' code is taken from git into `bootstrap/skew/`.
- A job of one process or a few (`--sim`, `--node`, `--plain`, `--skew`) passes when Drover says so and each
  process's own output, kept in its log, says its tests passed and names no `ResourceWarning`.
- `bin\drover.cmd run lookout\lookout.job.json` builds Lookout and runs its tests: the tests, the
  same under the address sanitizer, the pipe's tests, and generated batches compared with the
  Python monitor (a step that runs `python`). It runs under the machine's Warden like any other
  and so may replace an idle older one with this checkout's: use a trial Warden (`WARDEN_PIPE`)
  unless that is wanted. A window that is open does not stop a build, if `bin\lookout.cmd`
  started it. `lookout/tests/record.py` records a Warden of its own anew, for its tests.

- **A part of the tests on Linux before a commit:** in the clone in WSL, `git fetch origin`, `git reset --hard` to this checkout's
  commit, `git apply` of a file `git diff` wrote here, then `WARDEN_PYTHON=/root/lanes-venv/bin/python3 bin/tests --only "..."`,
  all from a script file: `wsl.exe -- sh -c` has a `$name` expanded before the inner shell sees it.
  A file that is new in that diff (`git add -N` puts it there) stays in the clone after the reset, and the next `git apply` refuses it:
  `git clean -fdq python` first. Started from Git Bash, `wsl.exe` needs `MSYS_NO_PATHCONV=1`, or its paths are changed.
- **Tests started with `&` by a script have Ctrl+C ignored,** and Drover leaves an ignored signal so: a test that sends SIGINT sets it to its default in the child
  (`preexec_fn`), as `test_posix.Program.test_a_second_ctrl_c_cuts_the_ending_short_and_leaves_nothing` does (it failed so on 2026-12-31).
- **Lookout's new test on the code before:** `git archive HEAD` whole into a folder of the scratchpad, the new `tests.c` over it, and its job file run under a trial
  Warden (`WARDEN_PIPE`). `tests.c`'s test of the reader's limits fails there too, and not in the checkout; why was not looked into.
- **To show that new tests catch faults, put one fault each into copies** of the tree (`git ls-files -co --exclude-standard`) and run on each, by `--tree`, only the tests that are to catch it, all side by side: ten take a
  minute or so. **Read why each failed:** on 2027-01-01 two were caught by a warning in the output and not by the check they were meant for, and one not at all, since the test had the wrong pipe's name.
- **Several parts at once, each on a copy of its own:** the tests' job holds its tree, so two runs of one tree follow each other. Copies of the
  working tree in the scratchpad (`git ls-files`, and the new files) with `--tree` run side by side, and the checkout can be edited meanwhile. A run
  with `--tree` adds no line to `runs.csv`.
- **A test whose made-up process says it used seconds of CPU time in no time gets Drover's warning** of a unit far beyond its lanes, since release 0.39.0: one that compares all the
  warnings of a run leaves it out (`test_drover.Run.but_beyond`). On the set clock it comes from 5 s of CPU time and 1.5 times the lanes.
- **`--only` knows `*` and `?` alone** (`drover/match.py`): `[!R]*` fits nothing, is only warned of, and the run passes without those tests. Read
  the warnings and how many tests have run; `--exclude` leaves some out.
- **The tests need `markdown-it-py` and `ruff`,** pinned in `python/tests/requirements.txt`, and nothing
  else from outside the standard library. Without them the tests that use them fail and say how to
  install them.

## How they are written

- **The Python keeps one style** (`ruff.toml`; `test_style.py` holds it): ruff formats it at 100 columns
  and looks for mistakes. `bin\style.cmd` puts right what it can; run it before the tests. A `noqa`
  says the rule's name. Not under it: `services/`, whose files are held to their service's version by a
  hash, the JavaScript in `node/` and the C of Lookout.
- **The documents are held to the code** by `test_docs.py`, through `mdread.py`: links, field tables,
  versions, whole example job files, the shared services' declarations, this release's row in
  `spec/CHANGES.md`. A test that reads a document goes through `mdread.py` and parses no Markdown.
- **Every Warden test is checked as it ends** (`WardenCase.tearDown`, TE9): nothing left held,
  no lane in use, no peak over the budget and the overdraft, no FAULT or CRASHED. A test that
  provokes a fault says `self.faults = True`.
- **Warden's decisions over time are tested on a set clock** (TE4): `test_warden_clock.py`
  drives Warden's own server with messages through `tests/virtual.py`, with no pipe, no
  process and no sleep. Every clock Warden decides by is its `Clock` (`warden/clock.py`), and
  a job's process is opened and ended through `warden/procs.py`. A rule of Warden's over time
  is tested there; a test in `test_warden.py` keeps what only real processes and pipes show.
- **Drover's decisions over time are tested on a set clock too** (TE4's second stage):
  `test_drover_clock.py` runs Drover's own runner through `tests/drover_virtual.py`, against a
  scripted Warden and plain processes that run by a plan; time passes only when the loop
  would wait with nothing to read. Every clock the runner decides by, and its wait on its
  queue, is `Runner.time` (`drover/clock.py`). A rule of Drover's over time (the pings and
  silence, the wait limit, `stuck`, a stop) is tested there, and what it decides by CPU time
  (`CpuTime`, `CpuTimeInsideWsl`: `drover/cputime.py`), which a `Plan` or a `Script` says it
  uses; the measuring of it, ninja and real pipes are tested on the real thing.
- **A stand-in tool ends when it has been told what the test is about,** and not after a time thought long
  enough: `until` in `test_drover.Follows` and `test_warden.Following` (FOLLOW_SEEN of `fixtures/follow.py`).
- **A test puts back what it sets in a module,** also when it fails (`addCleanup`, `mock.patch`): short
  tests share a process (`topics/bootstrap.md` section 1).
- **A test's Warden has its pipe from `new_pipe`** (`test_warden.py`): once the test has ended, a job
  of it that runs on in a thread of the test's process is refused a Warden on that pipe, and says so,
  where it started one that nobody stopped (the owner, 2026-12-20; `test_stragglers.py`). A test
  Warden's log is in `%TEMP%\lanes\`, under its pipe's name.
- To test a change of the budget under a job inside a test, give the test's Server a settings
  file (`server.settings_path`) and send `{"t": "reload"}`.

## Tests that depend on timing

- **Whether a test has failed before** is in `bootstrap/history.jsonl`, a line for every run
  (`topics/bootstrap.md`). The whole output of a run goes after 30 more: copy a failure that is not
  explained to `bootstrap/kept/` at once.
- The projects' jobs may fill the lanes while the tests run. The tests' own Wardens do not
  see them, so a test that depends on timing can fail under that load. **A test that fails
  only in a full run is looked into before it is called a timing test:** one such was a
  fault in Drover, found by reading what the job had said.
- The `SystemLoad` tests set the raised count to four, and start real spinners. **While any
  project holds `system-load`, they cannot pass:** every lane is busy by design. Look at `status`
  first, and wait until the load has been let go for some minutes; the owner chose to wait and
  not to ask the project to pause.
- **Tests that depend on timing are made to stand heavy load** (the owner, 2026-12-17): the load
  that made them fail came from work outside PicoLanes. Six that had failed so are made sound as the
  ninja build tests were, by when a process was made and by units that wait for each other, not
  by fixed times (`topics/ninja-build-flake.md`): in `test_warden.ServiceLanes`, the tests of a
  unit that waits for a service's lanes, of three jobs that use one service, of two jobs that say
  different lanes, and of a unit of a service beside a build; in `test_warden.Builds`, a build
  that gives another job its share (`bootstrap\kept\20261214-185603-35896`,
  `20261217-222723-30920`); in `test_warden.Following`, the test of a process ended for holding
  more than its width, whose next job's four units now wait for each other
  (`bootstrap\kept\20261217-233700-25052`). One more, beside the real ninja, was a fault and not
  timing: a build said sated with none in use ran one edge at a time (`topics/build-wants.md`
  section 4; its output: `bootstrap\kept\20261217-223150-38340`). **A test that fails by timing is
  still the signal to look:** tell the owner, with its kept output. If a `ResourceWarning`
  comes back in the `Services` tests, run with `-v` and `-X tracemalloc=12`.

## Traps of tests

- **A test that is Linux's alone goes into `test_posix.py`:** on Windows a skip in any other module fails the release check, and
  only there, after a whole run (15 minutes, 2026-12-31).
- **A stand-in passes where the real tool fails:** `fakeninja.py`, slower between its edges than ninja, hid that a build on
  Linux gave no lane back (`topics/linux.md` section 5). What another program does with a pipe or a lock is tried on that program.
- **A new setting of Warden's is said by every reload of a file that does not name it:** a test that writes a settings file of its own names
  each setting it does not mean to change (`json.dump` in `test_warden.py`: `Reload`, `DefaultWall`). One missed stopped the release check of 0.38.0.
- **A comment counts as a source file:** a docstring edited while a part of the tests ran made the style test of that run fail (2027-01-01).
- **A test can fail on the code before for want of a name** (an attribute the mend adds) and show nothing: read why it failed there.
- A test that forces a fault has to be shown to fail on the code before: such tests have
  passed there by mistake.
- New tests that pass say nothing of the old ones: a line put in above another one switched
  off every named resource, and only the whole suite showed it.
- A test class that inherits from a class of tests runs the parent's tests again: add
  the test to the class whose helpers it needs. A test put in before another must not
  come between that one and the comment above it.
- A job run inside a test's own process has the test's process as its Drover, so Warden never
  sees it exit.
- A Warden that ran inside a test's own process leaves its pipe's name taken in that process;
  a test that needs the old one gone runs it as a process of its own.
- A lock a run alone takes is a Windows mutex owned by a thread: a test that holds one for
  "another job" must hold it in another thread.
- Drover's reading threads close a process's output pipes, and only they: a close from the
  main thread would wait on a read that a process left behind keeps open.
- In a job file a brace in `run` is a placeholder: code given with `-c` has to double its
  braces. Put a test's helper in `python/tests/fixtures/`.
- On Windows a Python child that inherits a pipe its parent is reading stands still at its
  start. Give a child of a process that speaks Droverish no standard input.
- On Windows closing a descriptor that another thread is reading with `os.read` waits for
  that read: a test that gives Drover a pipe for `stop` closes the write end first (a test
  hung 180 s so, 2026-12-13). And a thread that reads a buffered stream such as `sys.stdin`
  holds its lock, which the interpreter's end may wait for: Drover reads a copy of the
  descriptor with `os.read`.
- `python -m drover run` reads its own standard input for `stop`: whatever starts it with a
  pipe there should write nothing else it means as a stop, and give that pipe to nothing else: a Python
  or a `git` started on it stands still until that Drover ends (`spec/job-file.md` section 10).
- A session's environment sets `NoDefaultCurrentDirectoryInExePath`, with which `cmd` does
  not look for a program in the current folder: a job file says `.\\build.cmd`.
