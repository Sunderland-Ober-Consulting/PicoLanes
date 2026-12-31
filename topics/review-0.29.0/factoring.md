# Factoring and engineering practice of the Python (prefix SW), at 6ba7445 (after 0.29.0)

Reviewer SW. Read only; no test, no Warden, no project, no WSL. Probes, all reading files only
(by `ast`, `git show`, and `bootstrap/history.jsonl`), are in
`%TEMP%\...\scratchpad\review\probes\SW\`:
`matrix.py` (lines, methods, fields, fields used by <=3 methods), `grew.py` (methods new or grown
between two versions), `uses.py` (each method's fields and calls; output `runner-uses.txt`,
`server-uses.txt`), `outline.py`, `reach.py` (what `Session` and `Alone` reach of the runner),
`port.py`, `stray.py` (fields set outside `__init__`), `excepts.py`, `dead.py`, `tests.py`,
`churn.py` (functions changed per commit), `history.py` and `hist2.py` (full test runs and their
failures), `old/` (the files at 2718cea, spec-0.18.1 and spec-0.21.2, from `git show`).

## 1. Verdict

The cuts of the 0.17.2 plan held where they were made: `builds.py`, `start.py`, `waits.py`,
`lanebase`, and Warden's `folders`/`connections`/`monitors`/`answers`/`rows` have stayed narrow, and
Warden's new features since 0.21.2 (brake, swap, waits) went into modules of their own. Drover's did
not. `Runner` is back to 2,201 lines and 95 methods (1,272 and 57 after stage 6), because each new
feature has gone into the loop's class: the ready index, CPU time in WSL and on Linux, the end of a
copy, `--repeat`. The two bugs that **projects** found since 0.21.2 (0.26.1 and 0.27.1) both came
from this pattern: a rule written twice, and twelve counters kept by hand with no check.
The biggest risks: (1) Droverish is still read by two state machines that disagree (SW-1, a false
PASS); (2) Drover's fast test harness cannot run a Droverish process, so 61 of the 64 new Drover tests
start real processes, and that is where the flakes are (SW-3); (3) the Linux and Python 3.8
promises of a public release are held by no gate (SW-6). Nothing needs a rewrite. Six of the
eight steps in section 4 are each a few days' work.

## 2. Measurements

Correction to the brief: `class Runner` runs from line 292 to **2492**. Lines 2495 to 2855 are module
functions: `run`, `_run`, and `_look_and_run`, which is 208 lines with 19 parameters. `class Server`
runs from 529 to **2307**, and `read_settings` and `main` (416 lines) follow.

| | 0.17.2 (FA) | after stage 6 (2718cea) | spec-0.21.2 | now |
|---|---|---|---|---|
| `Runner` lines / methods / fields / fields used by <=3 methods | 2,315 / 95 / 61 / 40 | 1,272 / 57 / 31 / 18 | 1,836 / 76 / 47 / 29 | **2,201 / 95 / 50 / 30** |
| `Server` | 1,434 / 58 / 45 / - | 1,259 / 51 / 35 / 18 (0.18.1) | 1,606 / 52 / 36 / 17 | **1,779 / 64 / 41 / 20** |
| `Session` | - | 572 / 25 / 18 / 13 | 670 / 27 / 17 / 12 | **913 / 37 / 35 / 25** |
| `Builds`, `Alone`, `dispatch.Warden` | | | | 312 / 23 / 6; 322 / 22 / 10; 1,145 / 72 / 14 |

**What regrew in `Runner`, and why** (`grew.py`; `churn.py` over 26 commits that touch run.py since 0.21.2):
- From stage 6 to 0.21.2, +564 lines: copies that leave (`_let_leave`, `_leave`, `_end_process`), a
  stop on request (`_on_stop`, `_stop_waiting`), `--echo` (`_echo`), the ready index (`_made`,
  `_state_changed`, `_ready_again`, `_ready_split`, `_ready_class`), `_report` +43, `__init__` +32.
- Since 0.21.2, +365: CPU time in WSL and on Linux (`_cpu_due`, `_cpu_lost`, `_read_cpu`,
  `_cpu_settled`, `_cpu_from`, `_wsl_meters`; `_cpu_kept` changed in 4 commits), the end of a copy as
  DR-2 to DR-7 mended it (`_left_already`, `_lose`, `_no_list`, `_made_temp`, `_clear`, `_remove`),
  artefacts (`_keep`), `--repeat` (`_repeats`, `_finish` 71 to 101 lines), priority on Linux
  (`_lower`, `_groupless`).
- `Runner.run` changed in 9 of the 26 commits, `_look_and_run` in 7, `Unit.__init__` and `Proc.__init__` in 6:
  each feature adds a check or warning to `run`, a parameter to the `run` → `_run` →
  `_look_and_run` → `Runner` chain, and fields to `Unit` (57 names now).
- Why: stages 3 to 6 took out the policies that existed then. Nothing since has had a home except the
  loop's class, so new policies went in as methods and fields of `Runner`.

**Where the cut lines are now** (fields private to the cut / what it reads / the bug behind it):

| Cut | Size | Private state | Needs | Bug it would have prevented |
|---|---|---|---|---|
| **Ready index** (`_made`, `_state_changed`, `_ready_again`, `_ready_split`, `_ready_class`, `_candidates`) | 6 methods, ~120 lines | 12 fields: `ready`, `ready_keys`, `recheck`, `ready_classes`, `waiting_on`, `after_all`, `with_after`, `was_listing`, `before_all`, `open_units`, `waiting_units`, `made_final` (all but one used by <=3 methods) | `spaces`, `_unit_after`; read by `Session` (`ready_classes`, `made_final`, `_ready_split`) and `Alone` (`_candidates`) | **0.27.1** (SW-2) |
| **CPU time** (`_cpu_used`, `_cpu_kept`, `_cpu_total`, `_wsl_meters`, `_cpu_due`, `_read_cpu`, `_cpu_lost`, `_uncounted`, `_cpu_settled`, `_cpu_from`) | 10, ~115, plus parts of `_finish`, `_limits`, `_next_deadline` | `cpu_all` | `procs`, `job.limits`, `time`, `warnings` | the stale Linux warning (SW-5); three CPU features in eight days each touched four Runner methods |
| **Tries** (retry, repeat, flaky, worst) | ~60 lines of `_finish`, `_repeats`, part of `_report` | none; `Unit` fields | `stops` | half of 0.26.1 (an `"after": "all"` unit under `--repeat`); weakly: a table test would have been cheap |
| **Report** (`_report`: record, summary, exit code) | 1, 138 | none; reads 14 fields, writes none | the finished run | none; testability only |
| **Reading Droverish** (`_on_line`, 163) | | | | 0.26.1's `after` rule and SW-1 |
| The copy's life (`_copy_died`, `_end_process`, `_no_list`, `_lose`, `_leave`, `_let_leave`, `_on_eof`, `_close_finished`, `_left_already`) | 9+, ~300 | | 16+ calls among them and to `_finish`/`_requeue` | **Do not cut.** This is where DR-2 to DR-7 were. The remedy is tests (SW-3), not a class |

`Session` grew by the move between Wardens (DS-6): `moving`, `left_at`, `returning`, `told`,
`hello`, `t_hello`, `t_welcome`, `n_done`, `cpu`, `again`, `looked`, `pipe`, `pid`,
`may_look_again`, `look_again`, `held`, with `arrived`, `leave`, `_went`, `back`, `gone`, `_seek`,
`give_back` and `_grants` (~150 lines). That is a clean cut, but no bug lies behind it. Make it only
once the harness of SW-3 can drive a Warden that goes.

`Server` grew by 173 lines. `_welcome` was taken out of `_admit`, and `_spec`/`_too_much`/`_token`
out of `_offer`, which is good. The brake, the swap and the waits are modules of their own. Left in
it: `_hello` (125 lines, which reads the hello by hand: SW-7), `_tick`, `_on` (a flat dispatch, fine),
and `decl`/`_count`/`_sweep` (SW-10).

## 3. Findings

### SW-1, major. Droverish is still read by two state machines, and `run` takes what `try` refuses
- **Where:** `drover/drive.py:327-345` against `drover/run.py:1139-1142`; `done` at drive.py:137-170 against
  run.py:1246-1252; the `after` rule at `drive.py:360-366`, `listing.py:96-104` and `run.py:629-634`.
- **Scenario:** a third-language author, now plausible since the repository is public, writes
  `@drover {"units": {"a": {}, "b": {}}}`, then `@drover {"listed": true, "v": "0.29"}`. `try`
  says "`units` must be a list" (drive.py:328). In `run`, `for entry in msg["units"] if
  isinstance(msg["units"], list) else []` lists nothing and records no error. In a job with any
  other unit that passes, the process contributes no units and the job says **PASS** (exit 0). "No
  unit was run" (run.py:2389) applies only when nothing at all ran. In the same way `run` drops,
  without a word, `"slots": 0`, a `done` whose `cases` is not a list, an `out` that is not a string
  and a `cpu` that is not seconds; `try` refuses each of these. `droverish.parse` checks only
  that the line is a JSON object (droverish.py:38-50). FA-1 gave unit attributes one reader
  (`UnitSpec.read`); the messages that carry them still have two. The 0.26.1 fault was the same
  pattern: `--list` (through `drive`) judged `after` within one process, while a run judged it over
  the namespace. The mend wrote the rule a third time in `listing.py`. `listing.py` also calls
  `runner._select_processes()` and `runner._picked()`, two private methods.
- **Confidence:** confirmed by tracing the code; no probe (it would start a process). To settle it:
  the test below.
- **Mend:** `droverish.read(msg)` returns `Units(entries, slots)`, `Listed(v)`, `Done(...)`,
  `Log`, `Progress`, or a problem. Both `drive` and `Runner._on_line` use it; a problem is an
  entry in `errors` (exit 2). The rule for a name in `after` becomes one function over a namespace's
  listed names, called by drive, listing and run. Because it changes what a faulty process gets,
  it is a stage-0 commit of its own: read the projects' processes first.
- **Test failing on the code before:** a job with a passing plain process and a Droverish fixture
  that lists a dict. Before: exit 0; after: exit 2 with the `try` text.

### SW-2, major. The ready index is twelve counters and maps kept by hand in `Runner`, with no check
- **Where:** `drover/run.py:327-344` (fields), `2255-2347` (methods); read by `session.py`
  (`r.ready_classes`, `r.made_final`, `r._ready_split`) and `alone.py` (`r._candidates`).
- **Scenario:** 0.27.1 (13e4460). The namespace of a process whose only unit says `"after": "all"`
  gets no `before_all` entry from `_made`, so `self.before_all[space]` in `_state_changed` raised
  `KeyError` as the unit ended, and the run was BROKEN. The fault shipped in 0.21.12 and lived through
  ten releases. A project session found it, not the suite. Its test is a real-process test in
  `test_drover.Run`. Each counter is an optimisation of the plain rule `_unit_after(u)` over every
  waiting unit (RU12, DR-5), and is kept up to date in three methods, with `dict.get` in some places
  and `[...]` in others. The 0.17.2 review found the same shape in the lane ledger, and `used`
  became derived; here, nothing compares the index with what it stands for.
- **Confidence:** confirmed (the commit and the code).
- **Mend:** `drover/ready.py`, `ReadyIndex(spaces, unit_after)` with `made(u, listed)`,
  `changed(u, old, new)`, `refresh()`, `split()`, `classes`, `final_since()`, using `Counter`s. Then a
  differential random test in the manner of `sim/test_random.py`: random namespaces, `after` graphs
  (names, `"all"`, none) and state changes, comparing the index after each `refresh` with the naive
  rule over every unit. It runs in milliseconds with no process.
- **Check, behaviour unchanged:** the counting tests (`test_a_pass_alone_stops_looking_at_units...`,
  the `looks` helper in `test_drover.Run`, the counted pass in `test_warden.Lanes`), and the new test
  run against the code before. It passes there, and fails with 13e4460 reverted.

### SW-3, major. Drover's set-clock harness cannot run a Droverish process, so its policies are tested on real processes and real time
- **Where:** `tests/drover_virtual.py:10-13` ("What it is not for: ... processes that speak
  Droverish") and `:212-213` (`raise AssertionError("a set clock runs plain processes only")`);
  `tests/test_drover.py:841`, `class Run`.
- **Scenario:** since spec-0.21.2, 61 new tests went into `test_drover.py` and 3 into
  `test_drover_clock.py`. On Warden's side 94 and 35: there, the set clock took a quarter. `test_drover.Run`
  is one class of 2,660 lines and 107 tests, all of which start processes, and 58 `time.sleep` calls
  came into the two big test files. From `bootstrap/history.jsonl` (`hist2.py`): of 207 full runs
  since 2026-12-18, 35 did not pass, and 24 of those had one or two failures. Leave out style, docs
  and release, which are work in progress: about 19 runs (9%) failed on one or two tests of real
  processes, `test_drover.Run` and `test_warden` among them. Seven commits since 0.21.2 mend a test
  that the release check failed on (e0f4a82, b428828, 9e02e85, e45bc54, 0d82bd8, 8bb1a61, f5c5806).
  The policies that grew (SW-2, the end of a copy, `--repeat`, `"after": "all"`) are exactly
  those the harness cannot reach.
- **Confidence:** the counts are confirmed (probes). That most of the 19 runs are timing failures
  and not code in progress is **suspected**. Settle it by reading each one's `failed` line and its
  kept output.
- **Mend:** a scripted Droverish `Copy` in `drover_virtual.py`, about 50 lines. On `begin` it posts
  `@drover {"units": ...}` and `listed`. `write({"run": name})` schedules `done` with the result
  that `Plan` gives that unit, after its planned seconds; `shut` and leaving work as they do now.
  Then move to it the tests of the copy's life, namespaces, `"after": "all"` and `--repeat`, and keep
  a few on real processes for the pipes.
- **Check:** port three existing `Run` tests, keep both versions for one release, and compare.

### SW-6, major (practice). The public promises of Linux and of Python 3.8 are held by no gate, and there is no CI
- **Where:** `python/tests/release.py:360-368` (the steps: Windows suites, sim, node, skew, Lookout);
  `:74-75` (`test_posix` may skip wholesale); `README.md:35-40`.
- **Scenario:** `README.md` says Drover runs on Linux, and on Python 3.8 or later. The release check runs
  no Linux suite. On Windows `test_posix` skips itself and is allowed to (`ALLOWED_MODULES`), so a
  change that breaks `lanebase/posix.py` or Drover's Linux branches (25 platform tests in drover,
  SW-5) passes the gate. The Linux run is done by hand in a WSL clone (topics/linux.md:105-107:
  250 pass, 88 skip). No interpreter older than 3.13 is installed on the machine (`py -0`).
  `ruff`'s `target-version = "py38"` does not flag a call to a newer standard library; I found none
  by grep today. There is no CI, so an outside contributor sees no gate at all.
- **Confidence:** confirmed (read).
- **Mend:** a `linux` step in `release-check`, running `bin/tests` in the WSL clone (the owner's word:
  it starts WSL). Or a Linux CI job (`bin/tests`, `--sim`, ruff) on 3.8 and the newest Python, which
  needs no Warden. That one is outward-facing and the owner's to decide. It does not argue against
  "Allow that module": that decision allowed the skips on Windows and did not choose against running
  the module elsewhere.

### SW-4, design. `Alone` and `Session` reach 12 and 14 private methods of `Runner`, as they did at stage 6
- **Where:** `reach.py`. `session.py` uses 34 names of the runner, 12 of them private (`_fits`,
  `_no_place`, `_maybe_more_copies`, `_start_plain`, `_start_on`, `_ready_split`, `_scope`,
  `_deal_ports`, `_ports_wanted`, `_on_stop`, `_trace`, `_wait_over`). `alone.py` uses 26 names, 14
  private. At 2718cea the counts were 29/12 and 22/13. `builds.py`'s port, by contrast, is 9 public names.
- **Scenario:** the "one interface" of stage 6 is narrow from `Runner` to the way and wide back. A
  change to placement, such as RU12's `places`/`full`/`spent` or DR-3's `_maybe_more_copies`, has to be
  made in `Alone.dispatch` (alone.py:280-353) and `Session.offer` alike. Neither can be tested
  against a fake runner. Not a bug found; it is a cost.
- **Mend:** name the placement port, a rename-only step: `fits`, `no_place`, `more_copies`,
  `start_plain`, `start_on`, `lanes`, `places`, `candidates` as Runner's public methods, documented
  as what a way may call.

### SW-5, minor. A platform capability is stated in several places, and 0.29.0 changed only some of them
- **Where:** `drover/run.py:2049-2053`; `run.py:772`; `spec/README.md:65` against `:81`; `topics/linux.md:121`.
- **Scenario:** on Linux, a job with `"limits": {"cpu": N}` gets the warning "`limits.cpu` is not
  enforced: CPU time is measured on Windows only" in `result.json`. In 0.29.0 the limit is
  enforced (`cpu.tree_meter` → `ProcMeter`, `_cpu_total`, `_limits` at run.py:1897-1899).
  `test_the_job_s_cpu_limit_ends_the_job` runs on Linux (`METERED`) and is ended by that limit,
  but does not look at the warnings. The "What works" row of `spec/README.md:65` also says Windows
  and WSL only, while row 81 says Linux since 0.29.0. 0.29.0 updated `run.py:772`, `linux.md` and row 81.
  Drover has 25 `sys.platform`/`os.name` tests, each with its own `from lanebase.posix import ...`.
- **Confidence:** confirmed (read).
- **Mend:** move the warning, and correct row 65, in a stage-0 commit. Then one table of what this
  runner does on each platform (`drover/supported.py`), from which `Runner.run` takes its refusals
  and warnings, with `test_docs` holding the "What works" rows to it. Test before and after:
  `rec["warnings"] == []` in that Linux test.

### SW-7, minor (design; FA-10 again, with something new). Warden's messages are checked but not parsed
- **Where:** `warden/messages.py:216-284` against `warden/server.py:1286-1296`, `1639-1641`; 64 raw
  `msg`/`u`/`g`/`back` reads in server.py.
- **Scenario:** `messages.problem` refuses a `resources[i]` without a string `name` and a `count`
  below 1. `_hello` then checks both again and, where they are wrong, quietly takes another value
  (`continue`, `else 1`), on a path that can no longer be reached. A field added to `hello` needs
  edits in `session.py` (the sender), `messages.py` and `server.py`, with nothing tying them. SW-1 is
  this pattern on Drover's side, with a false PASS. FA-10's `TypedDict`/pyright was neither done nor
  declined (no decision in `owner-decisions.md`).
- **Mend:** `messages.read(msg)` returns frozen records for `hello`, `offer` and `done`, which
  `_hello`, `_spec` and `_end_grant` read. No type checker is needed for that.

### SW-8, minor. Objects are still finished from outside, now in new places
- **Where:** `u.counted` (run.py:2258) and `u.rclass` (run.py:2339), which `Unit.__init__` lacks;
  `p.log_try` (run.py:1532), read by `getattr` in `start.py:544`; `brought`, read by `getattr` at
  run.py:1172, 2058 and listing.py:114; `job.told` in server.py:1969 (FA-11's, not mended). Also
  `listing.py:48,123` calls `runner._select_processes()` and `runner._picked()`.
- **Scenario:** rename `brought` where it is set (run.py:471) and every `getattr(..., False)`
  still runs, with no unit brought. `log_try` is the same between two modules. New since FA-11:
  `counted`, `rclass` and `log_try`.
- **Mend:** declare each in its `__init__`; make `select()` public. `stray.py` lists them.

### SW-9, minor. What a newcomer reads is in places wrong, or silent on what matters
- `python/README.md:28` and `node/README.md:11,76` say `vendor/lanes`, while `README.md:48` and `spec/`
  say `modules/PicoLanes` (renamed on 2026-12-26), and `test_docs` holds only the latter.
- "Working on PicoLanes itself" sends the reader to `WIP.md`, which holds the owner's rules for
  their own sessions. It does not say that `bin\tests.cmd` needs `ruff` and `markdown-it-py`, git
  tags (`bootstrap.txt`), a ninja and WSL for some tests, nor that on Windows it starts a Warden on
  the user's usual pipe from `bootstrap/spec-0.21.13` (`topics/bootstrap.md:56`), which then stays
  running.
- `warden/server.py:2518`: the environment variable `CLAUDECODE` decides whether Warden reads its
  settings file. No document names it (grep over `spec/`, `topics/`, READMEs).
- **Mend:** a short "contributing" section in README.md; fix the two paths; name the variable in
  `topics/operating-warden.md`.

### SW-10, design. Warden still reaches into the dispatcher, and FA-6's second half was not done
- **Where:** `server.py:1410-1417` (`_count` writes `self.d.res[q].count`), `1801` (`_sweep`), `1962`
  and `2090` (`self.d._stops`). `d.res` is used 11 times, `dj.grants` 12 and `dj.offers` 8, as in 0.17.2.
- **Scenario:** the rule "the smallest count that a connected job declared" lives in `Server`, so the
  simulator never tries jobs that declare a resource with different counts. 7a moved admission and
  not this. No bug is known behind it.
- **Mend:** `dispatch.declare(job, q, count)` and `forget(job)`, with one scenario.

## 4. The plan

*(Steps 0 to 6 and 8 are done; 7 was dropped as work of its own on 2026-12-31, and is there for the next change to Warden's
messages: the head of [../review-0.29.0.md](../review-0.29.0.md) says how. The text below is the reviewer's.)*

Each step is its own commit, and keeps behaviour except where it says so. As in 0.17.2, before
steps 2, 4 and 6, record `result.json` and `lanes.log` of a dozen jobs run `--alone --width 4` from
the fixtures, on a copy of the code before (`--tree`), and compare by eye.

0. **The faults (one release):** SW-1's divergence (`run` reports what `try` reports, exit 2;
   read the projects' processes first), and SW-5's warning and spec row. Each comes with a test that
   fails on the code before.
1. **The harness (test-only):** a scripted Droverish copy in `drover_virtual.py` (SW-3). Check:
   three ported tests agree with their real-process twins for one release.
2. **`ReadyIndex`** out of `Runner`, with the differential random test written first (SW-2).
   Check: the counting tests; the new test passes on the old code and fails with 13e4460 reverted.
3. **One Droverish reader** (`droverish.read`) and one `after` judgement, for drive, listing and
   run (SW-1). Check: the messages of every fixture through `try` and `run`, before and after, as
   stage 2 did with `check`; `test_drover.Drive`, `Process`, `Run`.
4. **CPU time** out (`drover/cputime.py`: `CpuTime(job, procs, clock, warn)` with `used`,
   `enforced` and `note`, which splits `_cpu_kept`, a predicate that warns; `total`, `due`,
   `over(now)`). Then the capability table (SW-5). Check: the `METERED` tests on Windows, the Linux
   run, `Groups` with WSL.
5. **Name the way's port into Runner** (SW-4), renames only; also make `select()` public and declare
   the stray fields (SW-8). Check: the suite, and a grep for `r._`.
6. **Report and tries** as functions (`drover/report.py`: `record`, `summary`, `exit_code`;
   `drover/tries.py`: again or final, the worst try). Check: the `result.json` contract test, and the
   dozen jobs.
7. **Warden:** message records for `hello`/`offer`/`done` (SW-7); `decl`/`_count`/`_sweep` into
   `dispatch.py` with a scenario (SW-10). Check: `test_warden.Door`, `Resources`, `--sim`. Taking it
   into use needs a restart.
8. **The gate and the documents:** a Linux step or job (SW-6; the owner's word), and SW-9.

**Order and worth:** 0, 1, 2 and 3 pay for themselves, since the bugs since 0.21.2 sit there; 1 also
speeds the suite. 4 is worth it before the next CPU or platform feature. 5 and 6 are cheap and can wait
for the next change nearby. 7 waits for a change to Warden's messages.

## 5. Not worth doing

- **Cutting the copy's life out of `Runner`:** the judgement of 0.17.2 holds. It is where DR-2 to
  DR-7 were, and the remedy there is the harness (step 1).
- **Splitting `test_warden.py` (9,952 lines) or `test_drover.py` by size:** every test is already a unit
  of its own under `lanes.py`. Move only the shared helpers (`alive`, which test_drover imports from
  test_warden, `watched`, `cpu_seconds`) into a support module.
- **A type checker over everything (FA-10's pyright):** records at the two message borders give most
  of the gain with no tool. Use pyright on new modules only, if the owner wants a tool for development.
- **A `pyproject` or pip package:** a project pins the spec, Drover, the services' holders and Lookout by
  one tag, and Warden must run from an installed release folder. A second channel would need its own
  place in `release.PLACES`. Think again if an outside user asks to pip-install `drover.process`.
- **Splitting `Server` further, or `dispatch._step` (165 lines):** Server's new features already went
  into modules of their own, and `_step` is the order, as 0.17.2 said.
- **A class for `Session`'s move between Wardens,** until the harness can drive a Warden that goes.
- **asyncio, a schema library, classes for a unit's life, sharing code with the services' holders:**
  as 0.17.2 judged. I found nothing that argues against that.

## 6. Looked at and found sound

- **Boundaries:** `warden` imports nothing of `drover` and the reverse (grep); `lanebase` imports
  neither; `sim/` imports `warden.dispatch` and `drover.builds` only. Drover starts Warden as a process.
- **Error handling** (`excepts.py`): 202 handlers in the three packages, 25 of them broad, and none broad and
  swallowed. The handlers that only `pass` take `OSError` on closes and reads, `queue.Empty`,
  `TimeoutExpired`. `Log.say` never raises; `serve_logged`, `_shown` and Drover's catch in `run`
  are consistent.
- **Dead code** (`dead.py`): no function, class or constant of the packages goes unnamed elsewhere,
  except `store.py`'s `_on_*`, which are reached by `getattr`.
- **The cuts of 0.17.2:** `Builds` has a 9-name public port; `Brake` is pure with an injected
  `Meter`; `folders`, `connections`, `monitors`, `answers` and `rows` have stayed narrow.
- **Releases:** the number has one home (`lanebase.VERSION`/`SPEC`), and `release.PLACES` is held by
  `test_release`; bump, check and tag are tools; a skip outside the allowed set fails the gate.
- **Tests:** no `Runner.__new__` is left; `WardenCase.tearDown` checks the invariants of every test;
  Warden's clock harness is used (35 of 129 new Warden tests); the flake history is kept and readable.
- **Constants** have units and reasons. **Docstrings** match what the code does, except where SW-5 and
  SW-9 say otherwise.

Not looked at: the correctness of dispatch, `lookout/`, `node/`, the services' holders, and the SQL of
the store. No suite was run. Coverage was not measured. No probe ran the package code: every
finding is from reading, and the counts are from `ast` and git.
