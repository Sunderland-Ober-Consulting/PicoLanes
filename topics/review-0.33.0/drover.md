# Drover review (DV-), the changes from `spec-0.29.0` to e09f020

Read only: no test, Drover, Warden or WSL was run. Three pure probes are in `probes/DV/`, run with
`python -I`. Paths are under `<checkout>`, lines those of e09f020.

## Verdict

The split of `run.py` is sound. I compared every removed line of `spec-0.29.0:python/drover/run.py`
with where it went (`ready.py`, `report.py`, `tries.py`, `cputime.py`, the readers in `droverish.py`)
and found no behaviour lost in the moves. The default wall limit is right through a retry, `--repeat`
and a swap. I found no hang, no orphan, no lost unit and no case where `run` gives exit code 0 wrongly.

What I found is at the edges, all minor: two mends of the last review stop short (its DV-2 for a unit
in flight at a stop, its DV-7 for a job that ends during a swap), and `suite.py` and `impact.py` have
faults in the machinery of `--changed`. The biggest risk is there: `--changed` can choose no test for
a changed line and still end in a PASS. A whole run is not affected, and the owner has `--changed` not
for daily use yet; these should be mended before that changes.

## Findings

### DV-1: Under `--repeat`, a unit in flight at a stop is recorded `pass` after fewer than N tries (minor)

- **Where:** `python/drover/tries.py:26` (`again`) and `:38` (`settle`), called at
  `python/drover/run.py:755`, `_finish`.
- **Scenario:** `--repeat 5`; a unit's first try passed and its second is running when `stop` comes.
  The try passes. `again` is False because of the stop, so `settle` gives the unit its worst try's
  result, `pass`, after 2 of 5 tries. A unit that waited between tries at the same stop goes through
  `drop` and `cut_short` and gets none. `spec/running.md` section 1 says that a unit that ends before
  its N tries by a stop has its worst failing try's result, "and else none: it is not run".
  `result.json` counts the unit in `counts.pass`, and the summary leaves it out of "not run".
  The exit code stays 5, and `repeat: NAME ran 2 of 5` is said.
- **Confidence:** confirmed by `probes/DV/repeat_stopped.py` (in flight: `pass`; waiting: None).
  The mend of the last review's DV-2 covered only units made final with no try of their own.
- **Mend:** in `_finish`, when a repeated unit is final with `u.tries < u.repeat`, call `cut_short`
  and set `why` to `NOT_STARTED`. A test in `test_drover_clock.Repeat`: a stop during try 2 of 5
  that passes; assert `result` None and one unit not run.

### DV-2: `--changed` picks no test where a comment or blank line gives way to code (minor)

- **Where:** `python/tests/impact.py:531` and `:547`, `_code`: old lines that are `_blank` are skipped, and new
  lines in a function that was there before count only `if b == 0`.
- **Scenario:** in a function, `# nothing more` is replaced by `y = 0`, or a comment is reworded and a
  statement put under it. Git gives one hunk, `-3 +3` or `-3 +3,2`, with b = 1. The old line is a
  comment and is skipped; the new line is skipped because b is not 0. Nothing is picked, and no `why`
  says so. If that is the only change, `--changed` runs only `ALWAYS`, the tests that start the
  package in another process and tests the map does not know, and can say PASS over a broken function.
  The same holds where the hunk's old lines are of another function or outside any.
- **How often:** 1 of the 500 hunks in `drover`, `warden` and `lanebase` since 0.29.0 had this shape
  (974b403, `jobfile.py`, `@@ -907 +945,3 @@`); its neighbours pick tests there all the same.
- **Confidence:** confirmed by `probes/DV/impact_picks_nothing.py`: `(set(), [])` for both forms, where
  the same statement put in with b = 0 picks the test.
- **Mend:** for a kept function, use `nearest` whenever none of the hunk's old non-blank lines is in
  that function, not only when b is 0. Two tests in `test_impact.Choosing`, one for each form.

### DV-3: `--changed` says nothing of a changed line that the map has no test for (minor)

- **Where:** `python/tests/impact.py`, `_code` (`if got:` drops the empty case);
  `python/tests/lanes.py`, `work`, which imports `test_drover` and `test_warden` before the recorder's
  first `begin`.
- **Scenario:** code that runs as a module is imported is recorded for no test, since the imports come
  before recording. `lanebase._usable_here` (`python/lanebase/__init__.py:47`) is called only at
  import (line 66) and by no test. Change its body so that it returns a wrong count: the line picks
  nothing. For `lanebase` the tests that start a process are still picked, but not those in the test's
  own process that use `PROCESSORS`, the budget or `TIMING`. The `why` names no line, so a reader
  cannot tell "no test covers this" from "nothing changed".
- **Confidence:** confirmed by reading; not run.
- **Mend:** where a changed code line of a function has no test, pick what uses the names of the
  module-level statements that call it, or else every test that ran anything of the file; at the
  least say "line N: no test ran it". Test: a module constant set by a function, whose body changes.

### DV-4: `is_clean` calls the tree changed when `runs.csv` is its one change (minor)

- **Where:** `python/tests/suite.py:365`, `is_clean`, with `git` (which returns `stdout.strip()`).
- **Scenario:** a run adds its line to `runs.csv`, not committed yet. `git status --porcelain` says
  ` M python/tests/runs.csv`; `strip()` takes the leading space, `line[3:]` is then
  `ython/tests/runs.csv`, and the tree counts as changed. So the second whole run on a commit keeps no
  map, also when the first one failed by a fluke, and `--changed` then goes by an older map or none.
  The column `dirty` of `runs.csv` says `yes` for it. `topics/testing.md` says that this change "does
  not count as one for keeping the map". `runs.csv` fits: at 6081705, fe3e73e, 3e8b2ee and 03a0c8a the
  first whole run says `no` and the next `yes`.
- **Confidence:** confirmed by `probes/DV/is_clean_strips.py`. The test,
  `test_suite.RunsCsv.test_its_own_change_leaves_the_tree_clean`, passes because it puts a stand-in in
  place of `git` itself, without its `strip()`. `release.dirty` splits at the space and is right.
- **Mend:** take the path as `release.dirty` does, `line.split(None, 1)[-1]`. The test should stand in
  for `subprocess.run`, not for `suite.git`.

### DV-5: A job whose last units end during a swap of Warden never says their `done` (minor; history)

- **Where:** `python/drover/session.py`, `say_done` (returns while `moving` or `returning`) and
  `wind_up` (`:204`), which calls it as the job ends.
- **Scenario:** Warden is swapped under a job whose last unit is running. The unit ends after `moving`
  and before the `welcome`. Nothing is active any more, `_work` ends, `wind_up` calls `say_done`, which
  returns at once, and `end` says `bye` or closes a link already closed. The `done`s stay in
  `self.dones`. The new Warden either finds the process gone ("has exited and did not come back") or
  gets the `hello` and a `bye`; it records no result, wall or CPU time for these units, and a pass
  does not count toward the expected time. The job's own result and exit code are right.
- **What changed:** the mend of the last review's DV-7 holds the `done`s until `welcome`, which is
  right while the job goes on. Between `hello` and `welcome` the code before did send them on the new
  link, so for a job that ends in that window this is a step back; while `moving` they were lost
  before too.
- **Confidence:** confirmed by reading both versions; how long the window is on this machine is not
  known to me.
- **Mend:** in `wind_up`, with `dones` held, wait a few seconds at most for the new link and its
  `welcome`, then say them; at the least, send them after the `hello` when `returning`. A test in
  `test_drover.Moves`: `leave`, `arrived`, a `done` held, `wind_up`; assert that the link got it.

### DV-6: A unit cut short after a failed try is in no count, and its failure is not said (minor)

- **Where:** `python/drover/report.py:37`, `Outcome` (`counts` asks for `state == "done"`, `not_run` for
  `result is None`); `python/drover/run.py`, `_report`, which leaves such a unit in `wait` or `fly`.
- **Scenario:** a unit with `retry: 1` fails its first try and waits for lanes, or runs its second try,
  when the job reaches its wall limit, is interrupted or loses Warden. In `result.json` its `result`
  is `fail`, but `counts.fail` is 0. The summary reads `2 units: 1 pass, 0 fail, 0 error, 0 skip, 0 not
  run`, and without `--verbose` no line names the failure, since `_finish` says a try that is run again
  only there. Under `--repeat`, `cut_short` gives such a unit its failing result with the same effect,
  and leaves `flaky` false where tries both passed and failed, against `spec/running.md` section 4.
  The exit code is 2 to 5 in each case, never 0.
- **Confidence:** confirmed by reading. The counting is as it was in 0.29.0; the new docstrings say
  that every unit is final by then, which is not so.
- **Mend:** make each unit final in `_report` (`drop` with the reason) before the `Outcome` is made,
  say those that failed, and set `flaky` in `cut_short` as `settle` does. A test in
  `test_drover_clock.Ending`: the counts and the units not run add up to the selected units.

### DV-7: A test that `--changed` chose and that never ran is not missed (minor)

- **Where:** `python/tests/suite.py:557`, `verdict`: `lost = [] if part else ...`, and `chosen` makes a
  run a part.
- **Scenario:** `--changed` chooses 40 tests, and the Drover or `lanes.py` that runs them loses one
  without a word. For a whole run the notes catch this, which is their purpose (`lanes.py`: "a Drover
  that loses a unit ... makes no run pass"). Here the exact set is known too, but is not compared: the
  run ends "PASS, for the part that was run", and only the figure, 39, tells.
- **Confidence:** the missing check is confirmed by reading; I know of no fault that loses a unit so.
- **Mend:** with `chosen` and no `--only`, `--exclude` or `--set`, `lost = set(chosen) - set(got)`. A
  test in `test_suite` with a chosen test that left no note.

### DV-8: The next look at a CPU limit inside WSL goes by the processors Drover may use (minor)

- **Where:** `python/drover/cputime.py:252`, `_soonest` (`lanebase.PROCESSORS`) as `_ask_at` uses it;
  `run.py` had `os.cpu_count()`.
- **Scenario:** Drover runs under an affinity mask of 2 of 16 processors, and a process inside WSL,
  which the mask does not bind, has a unit with `cpu: 100` that runs away on 16. The next reading is
  asked for after 50 s, by when it may have used 800 s. A process on the same system inherits the mask
  or quota, so there the change is right. The unit is still `error` at the end.
- **Confidence:** suspected. What would settle it: a run inside WSL from a Drover with a mask.
- **Mend:** `lanebase.MACHINE` for a copy with `host: "wsl"`. A test in
  `test_drover_clock.CpuTimeInsideWsl` with `PROCESSORS` set below `MACHINE`.

## Looked at and found sound

- **`ready.py`:** the counts, `recheck`, the class counts and `reorder` against the code before; the
  `Counter`s stand for `.get(..., 0)` everywhere.
- **`report.py`:** the exit codes and their order (Warden lost, wait limit, stop); "no unit was run"
  still makes the exit code 2, as the errors are one list.
- **`tries.py`:** a unit ended at a limit is not tried again, but is under `--repeat`; `deaths` starts
  again with each try.
- **The default wall limit:** not alone; not where `limits` names `wall`, `null` included; no retry;
  both the limit's check and the loop's next wake-up go by `wall_of`; kept over a swap, and a unit's
  time runs on through it.
- **`cputime.py`:** begin, name, settle, lost and close against the code before; on Linux the meter
  comes from `tree_meter`, and the warning that a limit is not enforced comes only where no meter can
  be had; a late ninja build's unit begins anew with its process.
- **`supported.py`:** each use gives what the platform test before it gave, on Windows, Linux and WSL.
- **`session.py`:** the grants said in `resume`, the counts of `done` and CPU time, a link that meets
  the leaving Warden again, tokens and `sated` offered anew, a stop during the swap.
- **`droverish.py`:** `read` keeps the order of kinds the code before had; `judge_after` and
  `not_listed` against sections 2 to 4 of `spec/droverish.md`; `try` ends with units that wait on each
  other and with units that will never run.
- **`jobfile.py`, `listing.py`, `start.py`, `process.py`:** `{python}` and its versions, `null` for
  `limits.wall`, `--list`'s judgement of the selection, the appended log, the lowest version named.
- **`suite.py`:** a whole run with a lost, strange or failed test cannot pass; `again` changes neither
  the run's verdict nor its last line; an empty set of notes is no pass.
- **`release.py`:** the Linux step fails on its exit code, on a last line that is not PASS and on a
  `ResourceWarning` in its output; `dirty` leaves out `runs.csv` alone.
