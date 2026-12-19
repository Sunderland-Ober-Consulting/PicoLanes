# This repository's tests as a job of Lanes

`bin\tests.cmd` runs the Python tests side by side, under Lanes itself. The owner's point
(2026-12-11): the Drover that runs the tests must not be the one they test. Every run of a test
goes through a job file (the owner, 2026-12-13), and `bin\tests.cmd` starts each:

| | The job |
|---|---|
| `bin\tests.cmd` | `python/tests/tests.job.json`: each Python test a unit |
| `--plain` | `python/tests/plain.job.json`: every Python test in one process, as by hand, run alone (`--alone`) |
| `--sim` | `sim/sim.job.json`: `test_random` in four parts and `test_scenarios`, a process each |
| `--node` | `node/node.job.json`: Node's tests |
| `--tree DIR` | The Python tests of another tree, such as a copy of the old code with a new test in it; its times are not kept |

## 1. How it is built

| In `python/tests/` | What it is |
|---|---|
| `bootstrap.txt` | The release whose Drover runs the tests: its tag and its commit, in full |
| `suite.py` | Takes that release out of git, starts the run, and says whether it passed. `bin\tests.cmd` runs it |
| `lanes.py` | Lists the tests and runs each in a Python process of its own. It speaks Droverish by itself and imports no `drover` |
| `tests.job.json` | The job: one process, up to 16 copies, one test at a time in each |
| `plain.job.json` | The plain run: one process, `lanes.py plain` |
| `test_suite.py` | Tests of the verdicts |

- **The release is exported** (`git archive`) into `bootstrap/<tag>/`, which git ignores, and every file
  is held to git's copy before each run; a file there that is not the release's is removed, and the
  run says so. **A tag that has moved from the commit in `bootstrap.txt` is refused,** and nothing is
  run.
- **Each test makes sure that the `drover` and `warden` it loaded are this checkout's.** The variables
  of the Drover above it (`PYTHONPATH`, `WARDEN_PIPE`, `DROVER_*`) are taken out of its environment.
- **The verdict is not that Drover's alone.** Each test's own process leaves a note of how it
  went, and the run passes when Drover says so and every test that `unittest` finds has a note
  that it passed. A release that calls every unit passed, or loses a failing unit, ends in FAIL
  and names the test.
- **A `ResourceWarning` in a test's output fails it,** so there is nothing to count by hand.
- **A job of one process or a few** (`--sim`, `--node`, `--plain`) passes when Drover says so and
  each process's own output, kept in its log, says that its tests passed (`OK`, or Node's
  `fail 0`) and names no `ResourceWarning`.
- **The interpreter itself is started,** not the install manager's `python`, whose children leave
  every job.
- **One line of every run stays,** in `bootstrap/history.jsonl`, also when its output is gone: when it
  ran (`run`), what (`kind`, `words`), on which `commit` and whether anything was `changed` beside it,
  how many tests, and each one that did not pass with the first line of what it said (`failed`).
  `grep TEST bootstrap/history.jsonl` shows whether a test has failed before.
- Everything a run says is kept in `bootstrap/runs/<time>/`, for the last 30 runs. The tests that took
  longest the last time go first.
- It runs under the machine's Warden, as any job. A Warden that is idle and older than the
  release in `bootstrap.txt` is replaced by one from `bootstrap/<tag>/`.

## 2. Speed and races

- **Speed:** the tests add up to some 570 s and use a third of a processor each. A run takes 52 s
  with all 12 lanes and 120 to 250 s beside other projects' jobs.
- **A test must wait for the thing itself,** not for a fixed time. Two races of that kind (a line
  the stand-in cache server writes after it answers; a tool told all its lanes) and a spinner of
  `system-load` that was given one second were mended so.

## 3. The session's choices

They stand as they are here (the owner, 2026-12-11: "They stand").

1. The release in `bootstrap.txt` is one that has been in use for a while.
2. One unit for each test, not for each class.
3. No test has priority `timing` or a backstop: none has needed it. `ATTRIBUTES` in `lanes.py` is
   where a test would be given one.
4. **Changed by the owner (2026-12-11).** The check before a release is two clean runs of
   `bin\tests.cmd` in a row, and the plain run, `bin\tests.cmd --plain`, only when the
   release in `bootstrap.txt` or the job's own files changed.
5. **Stands (the owner, 2026-12-11: "Keep them apart").** The simulator's and Node's tests are not in
   the Python tests' job: each is a job of its own (2026-12-13).

## 4. When to move `bootstrap.txt`

The owner's, 2026-12-11 ("After some days' use"), against moving it with each release: to a release
that projects have used for some days, and when a job file needs what it has; the owner is told.
It is at `spec-0.21.13`, the floor of `skew.txt`, moved there on the day of its release for the
floor's sake (2026-12-19, "Raise the floor"). Moving it is writing the new tag and what
`git rev-parse TAG^{commit}` gives. A faulty bootstrap shows as a run that fails and not as one that passes, by
the notes.
