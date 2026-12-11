# This repository's tests as a job of Lanes

`bin\tests.cmd` runs the Python tests side by side, under Lanes itself. Begun at the owner's word
(2026-12-11). The owner's point: the Drover that runs the tests must not be the one they test.

## 1. How it is built

| In `python/tests/` | What it is |
|---|---|
| `bootstrap.txt` | The release whose Drover runs the tests |
| `suite.py` | Takes that release out of git, starts the run, and says whether it passed. `bin\tests.cmd` runs it |
| `lanes.py` | Lists the tests and runs each in a Python process of its own. It speaks Droverish by itself and imports no `drover` |
| `tests.job.json` | The job: one process, up to 16 copies, one test at a time in each |
| `test_suite.py` | Tests of the verdict |

- **The release is exported** (`git archive`) into `bootstrap/<tag>/`, which git ignores, and every file
  is held to git's copy before each run.
- **Each test makes sure that the `drover` and `warden` it loaded are this checkout's.** The variables
  of the Drover above it (`PYTHONPATH`, `WARDEN_PIPE`, `DROVER_*`) are taken out of its environment.
- **The verdict is not that Drover's alone.** Each test's own process leaves a note of how it
  went, and the run passes when Drover says so and every test that `unittest` finds has a note
  that it passed.
- **A `ResourceWarning` in a test's output fails it,** so there is nothing to count by hand.
- **The interpreter itself is started,** not the install manager's `python`, whose children leave
  every job.
- Everything a run says is kept in `bootstrap/runs/<time>/`, for the last 30 runs. The tests that took
  longest the last time go first.
- It runs under the machine's Warden, as any job. A Warden that is idle and older than the
  release in `bootstrap.txt` is replaced by one from `bootstrap/<tag>/`.

## 2. What was seen

- **The guards were tried on a clone** with three tests, one of which fails. A release doctored to
  call every unit passed, and one doctored to lose the failing unit, each said PASS; the run
  ended in FAIL both times and named the test. An export changed by hand was put right.
- **A fault in Drover, at once:** a `sensitive` process was started with no priority named, and so
  had that of a Drover that itself ran below normal. Mended (`run.py`, `_spawn`).
- **Seven full runs on a machine filled by other projects** (2 to 4 lanes for this job for much of
  the time, system load raised in the middle of some): 146 to 246 s, against 530 s one by one. Two
  of them had one failure each, and both were races in the test: it looked for a line that the
  stand-in cache server writes just after it answers, and it took 0.3 s to be enough for a tool
  to be told all its lanes. Both, and five tests that took the same for granted, now wait
  for the thing itself.
- **After that, six runs of six passed** beside other projects' jobs, in 119 to 143 s, and one with
  all 12 lanes in 52 s. The tests add up to some 570 s and use a third of a processor each.
- The plain run after those had one failure, on an overfull machine: a spinner of `system-load`
  was given one second to use 0.2 s of a processor, below normal priority. That test now waits
  until it has.

## 3. The session's choices

They stand as they are here (the owner, 2026-12-11: "They stand").

1. The release is `spec-0.17.0`, made the same day: it was to be one that had been in use for
   a while, but it is the first with all that the job file may want. It had passed the plain run.
2. One unit for each test, not for each class.
3. No test has priority `timing` or a backstop: with the races mended none has needed it.
   `ATTRIBUTES` in `lanes.py` is where a test would be given one.
4. **Changed by the owner (2026-12-11).** The plain run, `python -m unittest discover tests`, was the
   check before a release. It is two clean runs of `bin\tests.cmd` in a row now, and the plain run
   only when the release in `bootstrap.txt` or the job's own files changed. The plain runs for
   0.17.1 and 0.17.2 found nothing; the job's, on a machine that others use too, found three tests
   that failed now and then, and two faults in Drover behind them.
5. **Stands (the owner, 2026-12-11: "Keep them apart").** The simulator's and Node's tests are not in
   the job: they take 10 s and 2 s.

## 4. When to move `bootstrap.txt`

The owner's, 2026-12-11 ("After some days' use"), against moving it with each release. Next: to
`spec-0.17.3`, once the projects have run on it for some days; the owner is told.

To a release that projects have used for some days, and when a job file needs what it has. A
faulty bootstrap shows as a run that fails and not as one that passes, by the notes.
