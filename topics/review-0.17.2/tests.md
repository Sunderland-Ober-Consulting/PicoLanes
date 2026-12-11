# Tests and release engineering: review of Lanes 0.17.2 (prefix TE)

## Verdict
The tests are serious work: 325, nearly all against real pipes and processes, with kept output, stand-ins for
broken peers, and a bootstrapped runner whose verdict does not trust the Drover that ran it. But they are nearly
all single examples in real time. Nobody checks the dispatcher's invariants over generated schedules, and a
throwaway generator found two permanent deadlocks in released code in seconds. The release gate is a manual
ritual that leaves no evidence. Main moves: property tests for dispatch, and a virtual clock for Warden's server.

## Findings

### TE1 (high) CONFIRMED: system load and timing work can block each other for ever
`dispatch.py`, `_stops` (kind "several"), `_barred`, `_timing_first`.
1. A `timing` unit t1 runs. Unit `a` needs a named resource and `system-load`, and has waited `stop_after` (10 s).
   It now stops both resources.
2. Timing unit t2 is offered: in the same job, or in a job behind a's in the turn. t1 ends.
3. t2 is barred from `system-load` by a's stop. `a` is barred by `_timing_first`, because t2 waits only for load.
Nothing runs; neither is ever granted. The cycle check sees nothing (it counts only holds for a job's run), and the
default wait limit never fires, since `system-load` is in `SPARED` (`run.py:59`). Later timing units of other jobs
queue behind the same stop.
Evidence: `dead.py` (dispatcher, 3600 s, 0 lanes in use, one job and two jobs); `dead_real.py` (real Server and
Drover on a pipe of its own: t1 and `first` ran, then nothing for 21 s past a wait limit shortened to 6 s).
No project is known to ask for `system-load` today; a job with the two declared meets it.
Fix tried: `_stops` makes no "several" stop on the load resource. The load+timing failures of the generator went to
none in the seeds run (200 episodes of that mix), and t2 is granted at once. It was not run against the 48 scenarios.

### TE2 (high; medium if --width stays rare) CONFIRMED in the dispatcher: a block and another job's stop
`dispatch.py`, `_stops`/`_barred`, against the block branch of `_step`. A job at `--width 12` runs units that need
`afd`. Another job offers a 3-lane unit that needs `afd` and `db`, and after 10 s stops both. When afd comes free, the
block's next unit is barred by the stop, and the stopper cannot have lanes because the block has them.
Evidence: `dead2.py`: 12 lanes held, none working, for an hour of simulated time; also block 6 and a 9-lane unit.
With a full-width block the whole machine stands still until the block's job meets its 30-minute wait limit, or for ever
with `"wait": null`. This is not the documented limit (a block that WAITS); here it has been granted.
Fix: a stop counts only while its unit could have its lanes, given blocks that are granted. The generator has further
failures in mixes with a block (seed 431: timing-first against a block's unit that needs load); look at them with it.

### TE3 (high) No generated schedules, no invariants: why TE1 and TE2 were released
`sim/test_scenarios.py` has 48 examples, each written from a review or from a failure already seen. The one
invariant asserted throughout is `max_used` (`run_world`). Features are tested one by one; the faults sit where
two meet, and each version adds one. `topics/priority.md` section 1 argues the liveness of this very rule in prose.
`dispatch.py` is pure and takes `now`, the ideal subject. `fuzz.py` (about 200 lines, standard library) does
1400 to 1600 episodes in 45 to 60 s.
Also known and underrated: the simulator's Drover answers in the same instant (`cdr-summary.md`), and
`world.py` `_Build` is a second, hand-written model of Drover's token rules which nothing holds to `run.py`.

### TE4 (high) The suite goes by real time, and flakes are the price
- Counted by AST: 196 of 218 Warden tests and 60 of 89 Drover tests start a server or a process; 68 tests sleep in
  their own body (there are about 120 `sleep(` in the three files, many of them polls or a unit's own work).
  About 44 compare measured times.
- Evidence from `bootstrap/runs` in the main checkout (30 runs of 2026-12-11): 8 of 30 failed, with 16 different tests,
  each once. The last five runs all failed (06:54 to 07:19); this review was then loading the machine too, and that
  checkout has uncommitted work, so some may be real. But a spread over 16 tests is what timing
  looks like. The rule "another failure of either ServiceLanes test is the signal" watches two tests that are not among
  them. `topics/bootstrap.md` ("six runs of six passed") describes a quiet hour.
- The clock could be controlled now in Warden: `Server.now()` is one method, and `_on` and `_tick` need no
  thread. `virt.py` overrides `now` and `_send` and drives hello/offer/done: one hour of server time, 14400 ticks, in
  2.2 s, deterministic, and it shows TE1 with its `waiting` message. Exceptions: `clock()` (wall time, past and
  store) and the monitors' `time.monotonic()` (lines 850-919), which should go through one clock object.
- Drover has no such seam: some 30 direct clock reads in `run.py`, so silence, wait limits, dips and the even
  share are tested by changing module constants (some 30 lines assign to `drover.run.X`) and waiting.
  Cost of the seam: one `self.clock` in Runner, and one for the queue wait. Keep about 60 tests on real processes.

### TE5 (medium) CONFIRMED: a fault inside Drover is reported as "a unit failed"
`run.py`, `_work`: it catches only KeyboardInterrupt; another exception runs the `finally`, skips `_report` and leaves by
traceback. Exit code 1, which `python/README.md:97` defines as "a unit failed", and no `result.json`.
Reproduced with `crash.py`. A session reads it as its own tests failing. Warden has this story (FAULT, CRASHED, tested);
Drover has none, and no test injects a fault in it, nor a Ctrl+C.
Fix: catch at `run()`, write `result.json` with `stopped`, exit with a code of its own.

### TE6 (medium) The gate leaves no evidence, and a skip passes
- Four suites by hand, warnings counted by eye, then a tag. Nothing ties a tag to a run. 0.15.0 to 0.17.2 are five tags
  in 5 h 12 min, and the last two mend 0.17.0 or older code.
- `suite.py:95` counts a skip as good. If Visual Studio's ninja moves, the five real-ninja tests vanish from a PASS; the
  WSL test is skipped in every run by default, though WSL is a supported host and gave C25.
- The plain 530 s run adds little to `bin\tests.cmd` but independence from Drover.
Fix: `bin\release-check.cmd`: refuses a dirty tree, runs tests, sim, node, Lookout, consistency and lint, names the
allowed skips, and writes a record keyed by the tree hash; a tag is made only for a tree with one.

### TE7 (medium) Numbers edited by hand in about a dozen files
Release commits touch 14 to 36 files. The release number stands in two `VERSION`s, three READMEs, `spec/README.md`
(eight times) and `spec/monitor.md`; the version list in `drover`, `warden.watch`, `drover.monitor`,
`lookout/session.c` and literals in tests. Only `VERSION`/`SPEC` of the two packages are held equal by a test.
`lookout/tests/state.json` is generated by `expected.py` and nothing checks it is current (it is; I regenerated it).
Fix: one `release.json`; a test that reads each place and compares; the tests take versions from `drover.SPEAKS`. The
edit script in each session's scratchpad goes into the repository. Cost: an afternoon.

### TE8 (medium) Mixed releases are the normal state, and no test runs two
Pins move by project, so an older Drover under a newer Warden and the reverse are daily use. Tests imitate them by patching
`_send` or `VERSION` on today's code, which tests a belief about the old one. 0.13.1 (a monitor against an older
Warden) was such a fault. `skew.py` took six tags from git and ran one job both ways: all 12 pairs passed in about
35 s, so the claim holds for a simple job.

### TE9 (medium) `WardenCase.tearDown` checks nothing
It joins with a timeout and ignores the answer, and removes the folder ignoring errors. It could hold every one of 196
tests to: no FAULT in the log, the serving thread gone, no lane, hold or grant left, peak within budget and overdraft, every
job thread ended (`together` joins 120 s and does not look). Cheapest strengthening there is.

### TE10 (low) No static check, though the code is nearly clean
pyflakes, ruff 0.15.17, pylint, vulture and coverage 7.15 are installed. pyflakes: unused `shutil` in `drive.py`,
`jobfile.py`, `run.py`, and `blocks` at `server.py:1667` assigned and never used. pylint's error-class checks find nothing.
Lookout is at /W4 /WX; `/analyze` is not on, and clang-tidy comes with the installed Visual Studio. mypy and pyright are absent.
CI on this machine: a job of Lanes with `bin\tests.cmd`, sim, node, Lookout and ruff, run after each commit on an idle machine.

### TE11 (low) The bootstrap is pinned by a tag, not a commit
`suite.py` `drover()` takes `refs/tags/<name>`; tags have been moved here once (git log, 0.2.0). Files that are in the export
folder and not in git stay there. Put the commit's hash beside the name and compare the file list.
`prune` deletes the runs, which are the only flake record: keep a one-line-per-run history.

## What reached a release and what would have found it
| Fault | Found by | What would have |
|---|---|---|
| C25 WSL temp, C26 read-only files, C27 ninja regenerates its manifest | wsl-project | running a real project's shape; the WSL test in the gate |
| 0.9.1 a waiting unit keeps a copy's place | vitest-project | a model test of Drover's offers with several needs |
| 0.11.1, 0.11.2 even share | a trial of a real tool | a virtual clock over Runner with a pool that dips |
| 0.11.3, 0.11.4 done before offer, load at hello | trials and full runs | generated gaps between two messages in `world.py` |
| 0.13.1 monitor and older Warden | after the release | TE8's matrix |
| 0.17.1 wait limit between timing and load | after the release | wait limit x resource kinds, on a virtual clock |
| 0.17.2 a token too many | about 1 in 100 runs | an interleaving test of Jobserver |
| TE1, TE2 | this review | TE3 |

## The five tests most worth adding
1. **Generated schedules over `dispatch.py`** (`sim/test_random.py`). From a seed: jobs, blocks, holds for the run, units with 0 to 3 needs,
   timing, load, services, builds, void, withdraw, bye, reload. After each pass: no shared beside a place, places within the count, used within
   budget and overdraft, timing within its limit, dispatch settles. Then arrivals stop and every unit must be granted or refused by the
   cycle check within N simulated seconds. 300 fixed seeds in the suite (about 12 s), 20000 before a release. A failure prints its seed.
   Start from `fuzz.py`.
2. **`VirtualWarden`**: Server with a set clock, captured sends and fake connections (`virt.py`). First tests: every
   kind of wait against the default limit; grace; silence with a clock gap; block; reload under a job; and TE1 at the shipped 10 s. Then move the
   Silent, Reload, Timing and wait tests over.
3. **Faults in Drover**: raise in `_dispatch`, `_on_line` and `_on_warden`, with a unit running, alone and under Warden. Assert: not exit code 1,
   `result.json` written with `stopped`, the unit's tree gone, Warden's lanes free. The same for Ctrl+Break.
4. **The release matrix**: `git archive` of the oldest supported, the pinned (0.17.0) and the newest tag, both ways, with a job that has a
   resource, a width and a ninja build; assert exit codes, no FAULT, and the sentence about what the old one cannot do.
5. **`world.py` with a gap between a Drover's messages**, and the same event script played to Runner's jobserver and to `_Build`, comparing tokens.

## Ranked plan
1. Mend TE1 and TE2, each with its scenario shown to fail before; add test 1 in the same change. (a day)
2. `tearDown` checks (TE9), ruff's F rules, the version consistency test. (half a day)
3. TE5 with test 3. (half a day)
4. `release-check` with a record and named skips; a flake history from the runs. (a day)
5. `VirtualWarden`, and move tests to it class by class. (two to three days)
6. The release matrix. (half a day)
7. A clock in Runner, then split timing logic from process handling. (a week, with the refactoring of `run.py`)

## Keep
The stand-ins for broken peers (`Stalled`, `MUTE`, the hung Drover); the tests' own notes against Drover's word; one process for each test;
pipes named by process; notes by process creation time; the rule that a test fails on the old code; `unit.py`'s wait for a condition; one
`dispatch.py` for server and simulator; the C reader held to the Python monitor's state; a hash on each shared service; assertion messages with the
whole log.

## Not looked at
The suites were not run whole. Coverage was not measured. Lookout's tests were read in part, and not built; Node's were read. WSL, the WMI start and the Startup
entry were not tried. No mutation testing. TE2 was not run through a real Drover. Found beside other programs: none were touched.

Probes, all in this folder: fuzz.py, dead.py, dead2.py, dead_real.py, virt.py, crash.py, skew.py, stat.py; `fixed/` has the tried mend.
