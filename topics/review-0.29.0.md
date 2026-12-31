# Critical review of the design and the Python at 6ba7445 (after release 0.29.0)

**2026-12-26.** Five reviewers read the repository independently, each through one lens: the
design where it changed since 0.21.2 (DE), Warden (WK), Drover (DV), Linux and the platform layer
(LX), and factoring and engineering practice (SW). All five ran on Opus; the session chose that,
where the review of 0.21.2 mixed Fable and Opus at the owner's word for that review. Lookout was
left out (the owner, "Five lenses"). Nothing was edited or run against Warden, a project or WSL;
the only probes were pure scripts on `warden.dispatch`, `warden.brake`, `drover`'s parsers and
`lanebase`'s parsers, and scripts that read files. The brief, the reports and the probes are in
[review-0.29.0/](review-0.29.0/); copies of old source and a diff the probes made are not kept.
Line numbers are those of `6ba7445`.

The grouping, the severities as merged and the order below are the session's proposal. The owner
asked for WK-1 and WK-2 first (2026-12-26, "Start WK-1, WK-2").

**What is mended**, in release 0.29.1 (`spec-0.29.1`). WK-1: W2 keeps as a service's users only the jobs on its
list (`Swap.expect` in `warden/swap.py`); its test,
`test_warden.Swaps.test_a_job_that_waited_to_begin_does_not_keep_a_service_after_a_swap`, fails on
the code before (the service's users never empty). WK-2: the jobs have the grace to come back, and
30 s at least (`swap.COME`, `Swap.window`); its test,
`test_warden.SwapsWithNoGrace.test_a_job_comes_back_though_the_grace_is_none`, fails on the code
before (the job's process ended at W2's first look). Both committed (owner: "Approve and
commit"). DV-1 (the owner: "Start DV-1, DV-2"): the count of copies that died with a unit in
flight starts again with each try (`_finish` in `drover/run.py`); its test,
`test_drover.Run.test_a_copy_that_exits_by_itself_costs_no_try_under_repeat` (gone after 0.29.5;
its twin of that name in `test_drover_clock.Droverish` stays), fails on the code before (each
of the three units `error`, "for the second time"). DV-2: a unit made final with no
try of its own goes through `Runner._drop` (Warden's `no`, `_lose`, `_stop_waiting`), and under
`--repeat` it, and a unit not final at the end, has its worst failing try's result, else none;
the run says `repeat: NAME ran T of N`. Its test,
`test_drover_clock.Repeat.test_a_unit_refused_after_a_try_that_passed_is_not_a_pass`, fails on the
code before (PASS, "3 tries each, no failures", after one try).

In release 0.29.2 (the owner: "Start item 3"). DE-1/WK-3: a settings file
with no `brake` has one at the budget and the overdraft, one above the budget at least, let go
one below (`brake.default`; "Budget+overdraft"); the documents say that a Warden that reads its
settings has it, the file there or not. DE-3/LX-6: the processors counted are those the process
may use, under an affinity mask or, on Linux, a cgroup's CPU quota (`lanebase.PROCESSORS`,
`win.affinity_count`, `posix.affinity_count` and `quota_count`; "Usable everywhere"); the meter
and its scale stay the machine's. Their tests, in `test_warden.Defaults` and
`SettingsFile.test_a_wrong_value_is_refused_and_an_unknown_name_is_noted`, fail on the code
before. Not done of DE-1: that a wait for the brake is a wait for lanes, which the wait limit
leaves out.

Item 4, in release 0.29.2 (the owner: "Start item 4"), in `lanebase/posix.py`. LX-1: Drover
collects what came back to it and has exited at each reading of `/proc` (`reap`), a Popen's
own and a leader seen once left alone. LX-2: a session is ended whole, its leader's group and
then every process `/proc` shows in it (`end_group`). LX-3: a session that a reading finds empty
is forgotten (`prune`). DE-2/LX-7 ("/tmp/drover-<uid> only"): the locks are in
`/tmp/drover-<uid>`, checked at the run's start. LX-4 ("Every thread"): every thread of a
process is lowered (`lower_threads`). Their seven tests in `test_posix` fail on the code before,
on a copy in the WSL clone (six for the finding, one for the reading's new shape), and the
whole Linux suite passes there.

Item 5, in release 0.29.2 (the owner: "Start item 5"). DV-6/SW-5/LX-10: a job's `limits.cpu`
is said not to be enforced only where no meter can be had (`Runner.run`); the assertion in
`test_drover.Run.test_the_job_s_cpu_limit_ends_the_job` fails on the code before, in the WSL
clone. DE-6, in part: the lines of `spec/` that said Windows where Linux does the same, the
rows of "What works" for CPU time, `priority`, `artefacts`, `--repeat` and `--list`, a run
alone's locks, its temporary folder and logs, the CPU time measured, and `result.json`'s
`cpu`. "Runs unchanged" names its exceptions since 2026-12-29 (the owner, "Yes, change the text"):
the rows of `spec/CHANGES.md` marked "Older files". The line on the projects of this machine
moving together is a rule since (the same day, "Yes, with notice"): an old version goes with a
release's notice. `process.py` is to
name the lowest version it needs ("Name the lowest", built the same day), and `host` gets words and no new
name ("Text only").

Item 6, in release 0.29.3 (the owner: "Start item 6"). SW-6: the release check has a `linux`
step ("A step in release-check"): WSL's clone reset to the commit checked runs `bin/tests`
(`release.run_linux`); its test in `test_release.Judge` fails on the code before, and the step
was tried on `3f90b24`, 356 tests, none failed. The Python floor is 3.12 ("3.12, as tested"),
what the Linux step runs: the README, `python/README.md`, two docstrings, and `ruff`'s target,
under which four `zip` calls say `strict=False` and the formatter joins some `with` lines. No
CI.

Item 7, its steps 0 to 3, in release 0.29.3 (the owner: "Start item 7"). Its step 0, SW-1's fault: what `try`
refuses of a `units` line and a `done` line, `run` reports too, as errors (exit 2), from one
checker each in `droverish.py` (`listing_problems`, `done_problems`) that both use; its test,
`test_drover.Run.test_what_try_refuses_of_a_process_run_reports_too`, fails on the code before
(PASS). Read first in the projects: one hand-written emitter, stride's, which sends none of it;
the others use PicoLanes' helpers. Committed (`dd29790`). Its step 1, SW-3, test code only:
the set-clock harness runs a process that speaks Droverish, a `DroverishCopy` that follows a
`Script` (`tests/drover_virtual.py`). Three tests of `test_drover.Run` have twins of their names
in `test_drover_clock.Droverish`, both kept for a release to compare; run against the code of
`spec-0.29.0`, the twin of the `--repeat` test fails as DV-1 did, in 0.9 s on the set clock.
Committed (`2238b23`). Its step 2, SW-2, committed: the ready index is
`ReadyIndex` in `drover/ready.py`, behaviour unchanged; its check, written first,
`test_drover_clock.ReadyIndex`, compares it with the plain rule after every pass of 150 random
scenarios, passed on the code before, and fails with 13e4460 reverted. Its step 3, SW-1's
rest: one reader of Droverish lines, `droverish.read`, for `try` and `run`, and one rule for a
name in `after`, `judge_after`, with `not_listed` for `try` and `run --list`; `run` warns of
what `try` refuses of a `log`, `progress`, unknown or after-`listed` line ("Warn"), and `try`
leaves a unit that follows one that did not pass not run ("Try as run"). Seven tests, in
`test_drover.Reader`, `Drive` and `test_drover_clock.Lines`, fail on the code before.

After the order, in release 0.29.4 (the owner: "Drover minors, DV-5 first", "Release 0.29.4"),
each with a test that fails on the code before. DV-5 ("Append, marked"): a retried plain
process's later tries are appended to its log, each under `@ try K of N (the try before:
RESULT)` (`_open_log`). DV-4 ("All three, as run"): `--list` judges the selection by `run`'s
rule, one function for both (`judge_selection`), and `try` makes a non-zero exit after a clean
close an error and runs a `timing` unit alone. DV-3 ("Code to spec"): a followed Droverish
process is brought whole though the patterns pick some of its units. DE-8 ("Say it, and hint"):
`--list` says of a process that follows another and does not list that it runs nothing that one
follows, and `droverish.md` section 4 says such a list cannot be had from it. DE-1's rest ("Say
it"): a job the brake holds back with lanes free waits for `lanes` with a `why` naming the
brake, which Drover says, and `warden.waits` counts no lane free under the brake.

Item 7's steps 4 and 5, in release 0.31.1 (the owner, 2026-12-28, "Let's
continue with the factoring plan, please."). Step 4 ("All the bookkeeping"): CPU time out of
`Runner` into `CpuTime` in `drover/cputime.py`, behaviour unchanged, more than the plan's
sketch, which left out where a unit's count starts and ends and the readings inside WSL; its
tests, `test_drover_clock.CpuTime` and `CpuTimeInsideWsl`, were written first and pass on the
code before. Found by it and mended apart: `limits.cpu` left out a process with no meter
without a word. SW-5's table ("Small table"), `drover/supported.py`: what a user is told of,
and not every platform test; `test_docs.Platforms` holds "What works" to it, and fails on the
`spec/README.md` before. Step 5 ("Yes, step 5"), SW-4 and Drover's part of SW-8, with
`Job.told` of Warden's: what other modules call of `Runner` is public, listed in its
docstring, and each attribute is declared; `test_drover_clock.Port` holds both.

Item 7's step 6, in release 0.32.0 (the owner, 2026-12-29, "Yes, both"):
whether a unit runs again and what its tries come to are functions in `drover/tries.py`, and
what a run says at its end in `drover/report.py`, behaviour unchanged; `test_drover_clock.Ending`,
written first, passes on the code before, but for its two tests of the functions themselves. The
exit code of a job ended from outside, worked out in three places, is `report.ended_code`.

The swap's edge cases, in release 0.29.5 (the owner: "Start WK-6 and DV-7"), traced by the
session in the code first, both confirmed and each wider than found. WK-6 ("Yes, handle on
W1"): W2 holds a handle on W1's process from `given`, and once it has taken the services, a link
to W1 that ends with no `gone`, or a `taken` that cannot be sent, is weighed by it for up to 2 s
(`swap._died`): W1 gone, W2 goes on with the jobs and services; what ends W2 after `gone` is
logged as a crash (`succeed`). DV-7 ("Hold till welcome"): Drover says no `done` from `moving`
until the `welcome` (`Session.say_done`), the units among the resume's grants, so W2 records
them; also after a link that met W1 once more, which the review had not seen. Their tests in
`test_warden.Swaps` and `test_drover.Moves` fail on the code before.

SW-9 and DE-7, in release 0.30.0 (the owner: "Review's findings", "Add it, release 0.30"). The
READMEs of `python/` and `node/` reach `modules/PicoLanes` (`test_docs.Submodule`); README.md says
what this repository's tests need and that on Windows they leave a Warden on the usual pipe;
`topics/operating-warden.md` names `CLAUDECODE`. DE-7: `{python}`, Drover's own `sys.executable`,
version 0.30 of the text, which the README's first run uses; its tests in `test_drover.JobFile`
and `test_docs.Examples` fail on the code before.

**The rest, closed on 2026-12-31** (the owner: "Let's close out the findings from the 0.29 review", then "Yes, start
mending" on the split the session proposed), committed after release 0.34.3. Each was checked in the code first. Mended,
each with a test that fails on the code before. WK-4: a unit that its own job's width holds back keeps no job's hold out
of a free resource (`_goes_first` and `placed` in `dispatch.py`). WK-5: a thread asks the install manager's alias for its
interpreter, and the job waits meanwhile (`Services._found`). LX-8: a signal during the ending is passed over, one before the job
begins gives exit code 2, a closed terminal costs no `result.json`, and the watchdog ends the sessions; found by it, a run under
`nohup` was ended by the hangup. LX-9: what cannot be ended is waited for 5 s and named. LX-11: a limit's check
takes the last reading. LX-13: `ready` by `pipe` is refused on Linux, a bare name is not looked for in the process's folder there,
and a user with no name goes by the number. LX-14: `poll` for `select`. LX-12 was mended by LX-1's mend where Drover is
the program, and stands where it is a module. Said in the documents: LX-5 (`spec/limits.md`; WSL's kernel has no
autogroups, so nothing was tried), DE-4 (README.md: a Warden stays, how it is stopped and installed, and CI). Dropped: DE-5, a
feature, now under "Open" in `STATUS.md`; DE-9, the refusal says why, and less isolation than a benchmark asks for is worse; DE-10
and DE-11, which argue against decisions that stand; SW-7 and SW-10, with no fault behind them, left to the next
change of Warden's messages. None is open.

## Verdict

Warden's everyday paths and the mends of the two earlier reviews hold: no reviewer found a wrong
grant, a lane lost or counted twice, or a mend undone. The faults are where the code has gone
since 0.21.2:

- **Replacing Warden under jobs** (WK-1, WK-2, WK-6, DV-7): a service can be held for ever after a
  swap, and a small `grace` ends every job at one. The machine's Warden is swapped under jobs
  often.
- **`--repeat` and `retry`** (DV-1, DV-2, DV-5): state written for one try is kept across tries;
  units can end `error` with no test failed, or PASS after one of N tries.
- **Other people's machines** (DE-1/WK-3, DE-3/LX-6, DE-9, DE-4): defaults made for 16 processors
  and a budget of 12 were not re-derived when the budget began to follow the machine in 0.28.0.
- **Linux** (LX-1 to LX-7, DE-2, DE-5): where a Linux mechanism does less than the Windows one it
  stands in for: orphans not reaped, a copy ended by one process group of its session, `nice` on
  one thread, autogroups, and a lock folder chosen by an environment variable.
- **The factoring** (SW): Warden's new features went into modules of their own; Drover's went into
  `Runner`, which grew from 1,272 lines and 57 methods after stage 6 to 2,201 and 95. The two bugs
  projects found since 0.21.2 (0.26.1, 0.27.1) come from rules kept twice or by hand there.
- **The public promises** (SW-6): "runs on Linux" and "Python 3.8 and later" are held by no gate
  and no CI.

## Findings, by cause

Severity as the reviewer gave it; "checked" means the session traced it in the code itself.

### 1. Replacing Warden under jobs

| Id | Sev. | Finding | Checked |
|---|---|---|---|
| WK-1 | major | A job not yet welcomed is a service's user (`services.py:201`) but not on the swap's roster (`swap.py:134`); W2 takes the users as given (`services.py:528`), only W1's going back trims them (`swap.py:191`). The job comes back under a new id; the old one holds the service for ever, through every later swap | yes |
| WK-2 | major with a small `grace` | W2's window for jobs to come back is `grace` (`swap.py:204`); with `grace: 0` its first look ends every Drover | the window, yes; that 0 is accepted, no |
| WK-6 | minor | W1 dying between `taken` and `gone` is taken for W1 going back: services let go, every job lost; a fault in W2 after `gone` is not logged | yes, wider than found |
| DV-7 | minor | A unit that ends while Drover looks for the new Warden has its `done` sent on the old link; no Warden records it | yes, wider than found |

### 2. `--repeat` and `retry`

| Id | Sev. | Finding | Checked |
|---|---|---|---|
| DV-1 | major | `Unit.deaths` is never reset between tries (`run.py:112`, `950`, `1683`): two tries that each meet a copy leaving by itself, which `droverish.md` section 4 allows, make the unit `error`. `retry` of 2 or more alike | yes; how often the race is lost, no |
| DV-2 | minor, a false PASS | A unit made final outside `_finish` (Warden's `no`, `_lose`, `_stop_waiting`) keeps its last try's result: under `--repeat`, PASS after 1 of N tries | no |
| DV-5 | minor | A plain process's `retry` reopens its log with `"w"`: the failed try's output is lost | no |

### 3. Defaults made for this machine

| Id | Sev. | Finding | Checked |
|---|---|---|---|
| DE-1, WK-3 | major | Found by both. The default brake is at P−2 busy, let go below P−3 (`brake.py:18`), while the budget is ¾P since 0.28.0 (`lanebase/__init__.py:43`). On 8 processors a job at its own budget engages it; on 4, one processor of desktop load keeps it on (probe: 3 units done in 300 s against 177). The job is told it waits for lanes, which the wait limit leaves out. "14 of 16" was the owner's; the rule for other machines was the session's. Four documents still say only a Warden with a settings file has a brake | the arithmetic, yes; the documents and the wait, no |
| DE-3, LX-6 | major | The budget, the alone width and `timing` come from `os.cpu_count()`, which ignores affinity and container quotas: `docker --cpus=2` on a 32-thread host runs 24 wide | yes (no use of affinity anywhere) |
| DE-9 | minor | Lane counts in job files are absolute: this repository's `plain.job.json` (backstop 4) would be refused under Warden at 6 processors or fewer | no |
| DE-4 | design, argues against two decisions | A stranger's Warden runs from the first run's submodule, stays up, holds that folder; on CI it may outlive the job ("a routine run starts a Warden", "a project's run installs nothing") | no |

### 4. Linux

| Id | Sev. | Finding | Checked |
|---|---|---|---|
| LX-1 | major | Drover is a subreaper but reaps only at its end (`posix.py:197`, the one `waitpid`): an orphan a test killed stays a zombie, alive to `kill -0`, for the whole run. The mend must not reap Drover's own `Popen` children | yes |
| LX-2 | major, argues against a decision | A copy is metered by session but ended by its leader's process group (`posix.py:134`): a second group in the session (`timeout`, `set -m`) outlives a limit | yes |
| DE-2, LX-7 | major, argues against "Per user" | Found by both. The lock folder is `$XDG_RUNTIME_DIR/drover`, else `/tmp/drover-<uid>` (`posix.py:39`): a login run and a cron, systemd or `env -i` run of one user both hold a `machine` resource | yes |
| LX-3 | major | Pids left in `_groups` are SIGKILLed at exit, whoever has the number by then | no |
| LX-4 | major, argues against "Lower it after start" | `setpriority` lowers one thread; threads made before it stay at 0 | no |
| LX-5 | design, suspected | With autogroup on (Ubuntu, Debian, Fedora), a session per copy is an autogroup per copy, and `nice` does nothing against the desktop | no |
| DE-5 | design | Nothing holds several runs on Linux to one budget, the owner's first complaint; a per-user pool of slot locks would | no |
| LX-8 to LX-14 | minor | A second signal cuts the wind-up short with no `result.json`; `end_children` can wait for ever; each limit check a full `/proc` pass, up to 50 a second (argues against part of "Every half second"); orphans that end within one interval not counted (probe); three seams that fail late off Windows; `select` past descriptor 1024 | no |

### 5. One rule in several places

| Id | Sev. | Finding | Checked |
|---|---|---|---|
| SW-1 | major | Droverish is read twice: `try` refuses a `units` that is not a list (`drive.py:327`), `run` takes it as empty (`run.py:1142`), and drops a bad `slots`, `cases`, `out` or `cpu`. The rule for a name in `after` is written three times (`drive.py:365`, `listing.py:101`, `run.py:634`); 0.26.1 was that rule disagreeing | the `units` difference, yes; that the job then passes, no |
| SW-2 | major | The ready index is twelve counters and maps kept by hand in `Runner`, checked by nothing; the 0.27.1 fault lived ten releases and a project found it | no |
| DV-6, SW-5, LX-10 | minor | Found by three. On Linux the run warns that `limits.cpu` is not enforced (`run.py:2049`), which 0.29.0 does; `spec/running.md` and `spec/README.md` say the same | yes |
| DE-6 | minor | About a dozen lines of `spec/` stale for Linux; "runs unchanged" against the brace refusal since 0.25 | no |
| DV-3, DV-4, DE-8 | minor | `--only` does not bring a followed process whole when it names some of its units; `--list` exits 0 where `run` is BROKEN; `try` is laxer than `run` in two ways; `--list` starts a process whatever its `after` | no |
| SW-7, SW-10 | minor, design | Warden checks a message, then `_hello` reads the raw dict again; `Server` reaches into the dispatcher, and FA-6's second half was not done | no |
| WK-4 | minor | The DS-3 rule does not leave out a unit its own job's width holds back (probe) | no |
| WK-5 | minor | WP-4 open again since 0.24.4: a service named by the alias's full path makes Warden run the alias on its loop, up to 60 s, once per Warden process | no |

### 6. Tests, gates, the code's shape, newcomers

| Id | Sev. | Finding | Checked |
|---|---|---|---|
| SW-3 | major | Drover's set-clock harness cannot run a Droverish process: since 0.21.2, 61 new tests went to real processes and 3 to the clock; about 19 of 207 full runs failed on one or two real-process tests; seven commits mend a flaky test | no |
| SW-6 | major | The release check runs no Linux suite; no Python 3.8 to test against; no CI | no |
| SW-4, SW-8 | design, minor | `Alone` and `Session` call 12 and 14 private methods of `Runner`; fields set from outside their class | no |
| SW-9, DE-7 | minor | `python/README.md` and `node/README.md` say `vendor/lanes`; nothing tells an outsider that `bin\tests.cmd` leaves a Warden on the usual pipe; `CLAUDECODE` changes whether Warden reads its settings, undocumented; the README's first run uses `python`, which stock Ubuntu lacks | no; mended in release 0.30.0, DE-7 with `{python}` |
| DE-10 | design, argues against AR-5's decision | Nothing measures whether the machine stays usable, and the owner is no longer its only user: a normal-priority wake-latency sample beside `busy` | no |
| DE-11 | design | What could go: eleven reserved or unbuilt names in a public spec; two Linux containment paths; the even share between builds, unused | no |

SW's plan (its section 4) is eight steps, each its own commit and behaviour-preserving but
step 0: the faults; a scripted Droverish copy for the set-clock harness; `ReadyIndex` with a
random test first; one Droverish reader and one `after` rule; CPU time as a module and one table
of what works where; the port `Session` and `Alone` use, named; report and retry as functions;
Warden's message records. Its "not worth doing" (section 5) adds to 0.17.2's: cutting the
copy's life out of `Runner`, splitting the test files by size, a type checker over everything,
a pyproject or pip package, splitting `Server` further.

## Where the reviewers agree, and differ

Three faults were found by two or three reviewers each, independently: the brake (DE-1, WK-3),
the lock folder (DE-2, LX-7), the processor count (DE-3, LX-6), the stale `cpu` warning (DV-6,
SW-5, LX-10). WK says the brake's general rule is the session's and not a decision; DE calls it
a decision not re-derived. No finding contradicts another.

## The agents' word, not checked by the session

Every row marked "no" above, and: that `grace: 0` is accepted; the probes' figures; the count of
flaky runs (SW-3), which reading each run's kept output would settle; LX-4's race in real
runtimes; LX-5 on a given kernel.

## A proposed order

1. **WK-1, WK-2**, then WK-6: the swap is used on this machine under jobs. A Warden release, and
   a restart at the owner's word.
2. **DV-1, DV-2**, with DV-5: wrong results under `--repeat` and `retry`.
3. **DE-1/WK-3 and DE-3/LX-6:** the brake scaled to the budget, the processors that may be used.
   Nothing changes on this machine.
4. **The Linux majors:** LX-1, LX-2, LX-3; DE-2/LX-7 and LX-4 at the owner's word, since they
   argue against decisions.
5. **DV-6/SW-5/LX-10 and DE-6:** the stale warning and the spec, small.
6. **SW-6:** a Linux run and a Python 3.8 run in the release check (starts WSL).
7. **SW's plan, steps 1 to 3,** SW-1's fault first.

The rest as use shows its weight.

## Not looked at

Lookout; the Node helper; the shared services' holders; `monitors`, `answers` and `install.py`
in depth; Drover's side of the swap beyond DV-7.
