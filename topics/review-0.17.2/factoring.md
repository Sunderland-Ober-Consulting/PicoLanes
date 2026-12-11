# Factoring and engineering practice of the Python (prefix FA), release 0.17.2

Scripts and raw output, all in this folder: `matrix.py` (methods against attributes), `runner.txt`,
`server.txt`, `cluster.py`, `clusters.txt` (greedy clusters and the cuts tried), `hist2.py`,
`hist2.txt` (functions changed by each commit), `inv.py`, `inv.log`, `inv2.log` (the ledger probe),
`p/` (small job files run with `--alone`).

## Verdict

The parts that decide and do nothing else (`dispatch.py`, `times.py`, `past.py`, `watch.py`,
`Follower.heard`) are good, and they show how the rest should look. `Runner` and `Server` are
two event loops that each carry five or six policies which need none of the loop's state but a
handful of reads; the cuts exist and most are narrow. Four faults, all reproduced, come straight
from one rule standing in several places or from settled job files being raw dicts. Fix those
first; then cut in the order below. Nothing needs a rewrite.

## 1. Measurements

Correction to the brief: `jobfile.check` is 504 lines (245 to 748), not 258.

### Runner: 95 methods, 61 attributes, 2315 lines

What binds it (methods outside `__init__` that use the attribute):

| State | Methods | Reading |
|---|---|---|
| `link` | 26 | Tested in 33 conditions in 18 methods: "alone" and "under Warden" are two strategies woven into one class |
| `procs`, `units`, `spaces` | 17, 10, 6 | The true core: the graph of processes, copies and units |
| `used` | 16 | A ledger: 13 statements in 11 methods change it. It is derivable (below) |
| `job` (the raw dict) | 13 | Read only; a typed job removes most of it |
| `builds` | 12 | Belongs to the builds cluster |
| `width`, `say`, `offers` | 11, 11, 9 | |

40 of the 61 attributes are used by three methods or fewer: they are the private state of
policies that have no class to live in.

The cuts tried (state private to the cut / shared and written / calls out):

| Cut | Size | Private | Shared, written | Calls out | Verdict |
|---|---|---|---|---|---|
| Wait clock and Warden's silence | 9 methods, 118 lines | pings, silent, wait_said, wait_spared, wait_tick | heard, lost, pinged, tick, waited, waits, wait_since | `_trace` | Leaves cleanly. What is "written" is its own state, touched by `_greet`, `run` and the job's end only |
| Builds (tokens, even share, followers' lines) | 23, 409 | capped, short, t_owed | errors, next_k, offers, t_even, used | `_finish`, `_log`, `_trace` | Leaves with a narrow interface once `used` is derived and offers have an owner |
| Launch (env, command, WSL, spawn, pump, log) | 11, 151 | none | q, wsl_used | none | Leaves at once; reads job, jobdir, logdir, wsl_root |
| Order (select, refs, after, candidates) | 8, 125 | by_name | none | none | Pure over the graph. Can be functions; gains only testability |
| Report | 2, 77 | none | none | `_all_units` | A function of the finished run |
| Resources of a run alone | 5, 86 | locks | holders, job_locks, taken | `_scope`, `_wait_over` | Leaves with `_dispatch`, `_bear`, `_timing_bars` as "alone" |
| Talk with Warden | 8, 346 | dones, tells, service_lanes, stuck_* and 2 more | 14 | 14 | NOT a narrow cut as it stands. Only after builds, wait clock and alone have left |
| Life of a unit (finish, requeue, died, lines, eof, start) | 9, 359 | unborn | 7 | 16 | Do not cut. This is what Runner is |

`Jobserver` and `Follower` are the clearest sign. 23 of Jobserver's 37 attributes and 11 of
Follower's 25 are never used by the class itself, only by Runner; Runner asks `isinstance` of
them 25 times; Follower carries `lines = 0  # not used` so that it can stand in for the other.

**The ledger is derivable.** `used == sum(w of units in flight) + sum(out of live builds)`.
I checked this at each turn of the loop in 48 tests run on a copy (test_drover Follows, Ninja,
Backstop; test_warden Builds, Following, Temp): 1645 looks, 1521 of them with builds, no
mismatch. (Two tests of Following failed in that run on widths reached in time; the same two
failed without the probe, on a machine other reviews were loading. I did not look further.)

### Server: 58 methods, 45 attributes, 1434 lines

Bound by `d` (the dispatcher, 23 methods), `jobs` (17), `say` (15). `Server` goes into the
dispatcher's insides: `d.res` 13 times, `dj.grants` 10, `dj.offers` 9, `d._stops` 3,
`d._timing_first` 1, and it empties `dj.offers` itself.

| Cut | Size | Private | Needs | Verdict |
|---|---|---|---|---|
| Folders of jobs that are over | 4, 46 | _aside_n, _rm | root, say, leaving, left, now | Leaves at once |
| Connections (accept, read, send, drop, not reading) | 6, 65 | _conns, _out, _out_lock, _listener | a queue to post to, a name for a connection | Leaves once Monitors and Answers ask it `waiting(conn)` in place of taking its lock |
| Monitors | 8, 93 | events, base, t_said, said, watchers, gone | `snapshot()`, `send`, `waiting` | Leaves; the interface is 5 calls |
| Answers about the past | 4, 106 | asked, finding, _sums | past, store, `send`, `post` | Leaves |
| Lane numbers and the record | 2, 68 | rows | a list of wants | Split: numbering is pure; the record is a side effect that `state()`, a query, has today through `_number` |
| Picture | 8, 147 | - | reads 18 attributes, writes none | Leaves as functions over the server; no gain but size, so last |
| Admission (`_free_for`, `_count`, `_sweep`, holds of `_admit`) | 4 to 5, ~70 | decl | d.res, jobs | Belongs in `dispatch.py`, see FA-6 |
| `_hello`, `_admit`, `_lost`, `_end`, `_forget`, `_tick` | 6, ~300 | - | all | Do not cut. This is what Server is |

### History (88 commits touched these packages in 13 days)

- `run.py` in 53, `server.py` in 32, both in 23, `link.py` with `server.py` in 19, `jobfile.py`
  with `run.py` in 13, both `__init__.py` in 42.
- Functions changed most: `Server.state` 21, `Runner.__init__` 20, `Runner.run` 18,
  `link.status_text` 18, `Server._tick` 17, `jobfile.check` 16, `Runner._greet` 15,
  `Server._admit` 13.
- `state` and `status_text` changed together in 16 commits: a raw dict is the interface.
- By cluster of Runner: talk with Warden 22 commits (12 touched no other cluster), life of a unit 18
  (3), launch 12 (4), builds 11 (5; 6 of the 11 read as fixes), wait and silence 5 (3 read as
  fixes). Builds and the wait rules are where mistakes were made; they are also the two best cuts.
- A new feature costs: 0.17.0 touched 35 functions, 12 of them in Runner, across seven modules.

## 2. Findings

**FA-1, high, CONFIRMED (run). The rules for a unit's attributes stand in three places, and the
place that counts has none.** `drive.py:91-106, 301-315` (the `try` command) checks types,
duplicates, `retry`, `after`. `jobfile.py:631-633` checks only the names in `defaults`.
`run.py:1190-1205` checks only that an entry has a name. So:
- `"defaults": {"wall": "1"}`: `check` says good; the 3 s unit runs and the job says PASS. The
  limit is dropped without a word (`Unit.number`, run.py:159). `cpu`, `w` the same.
- `"retry": "1"`, in `defaults` or from a process: at the first failure Drover dies with a
  TypeError, since `u.tries <= times` is read before `isinstance(times, int)` (run.py:1050).
- A process that lists `ok` twice, then `b` with `"after": "ok"` and `"needs": [{"nme": "db"}]`:
  PASS with two units. The second `ok` is lost, the order and the resource are ignored.
Fix: one `UnitSpec.read(entry, defaults)` that returns the unit and its problems, used by all three;
in a run a problem is an entry in `errors` (exit code 2).

**FA-2, medium, CONFIRMED (run). A `wrapper`'s placeholders are checked and not replaced.** The
checker expands them to look for mistakes and to find the program (`jobfile.py:611-625`), then
passes on the raw list (`jobfile.py:664`); `run.py:834` starts it. `"wrapper": [python,
"{root}/tools/wrap.py"]` is "good", and fails at run time on a file named `{root}\tools\wrap.py`.
`{{` stays doubled too. (Section 2a of the text names `run`, `cwd`, `env` only; checker and
runner disagree either way.) Cause: the checked job is a dict with `run`, `raw_run`, `raw_env`,
`values` and `wrapper` side by side, and the runner has to know which is which. Fix: expand it
now; later `Process.command(n)`.

**FA-3, medium, CONFIRMED (run). A listed unit that reaches its limit can leave its children
running.** `_end` (run.py:88) ends the job object first and says why. It is used for plain
processes; `_copy_died` (run.py:1131) uses `drive._kill`, `taskkill /T`, which cannot reach a child whose
parent has gone. And as `gone` is then set, the end of the job passes the copy by (run.py:2766).
Probe: a unit started a process that started a spinner and left; the unit hit its wall limit; the
next unit, three seconds later, read the spinner's beat as 0.9 s old. It runs on lanes no one
counts until Drover exits. The text says every process's tree ends with the process
(job-file.md section 7). The same in run.py:1294, 1357 and 2410. Fix: `_end(copy)` in all four;
then move `_kill` out of `drive.py`, so there is one way to end a copy. (A copy that ends by
itself is another matter: an `mspdbsrv` is meant to stay.)

**FA-4, medium, CONFIRMED (run). A fault in Drover looks like a failed test.** Warden has a policy
for its own faults (`serve_logged`, `_fault`). Drover has none: the exception of FA-1 ends it with Python's exit
code 1, which means "a unit failed", with no `result.json`. Its threads have no hook either. Fix: `run()`
catches, keeps the traceback in the logs, writes the record with `stopped`, and returns 2.

**FA-5, high, design. Runner keeps five policies and a hand-kept ledger.** The evidence is in section 1.
What it costs: every rule about builds or waits is tested by starting processes and waiting for
real time (31 reads of `perf_counter` in run.py; two tests build a Runner with `Runner.__new__`
and set its fields by hand, test_drover.py:1008), and six of the eleven commits to the builds
cluster were fixes. The cuts are in section 3.

**FA-6, medium, design. The rule for holding a resource for a whole run stands apart from the
dispatcher.** `Server._free_for` (server.py:1183-1203) is a second version of `_there`, `_barred`
and `_stops`, and calls two of their private methods. Release 0.17.2 mended a difference between the
two ("the rule a unit that asks for load is held to"). It is also the part of the decisions that
the simulator cannot try: `sim/world.py:_arrive` puts a `Hold` into `places` by hand and says
that a scenario must have the resource free. Fix: move `want_for_run`, `admit`, `let_go`, the
smallest declared count and the sweep into `dispatch.py`.

**FA-7, medium, design. The simulator has its own copy of Drover's build policy.**
`sim/world.py:44-165` (`_Build`) rewrites "as many again on offer, and one", "take back the offers
if a token lies" and `set_level`. The even share, hunger, dips and `_own_units_first` are not
there. So the scenarios try Warden's order with a Drover that does not exist, and the true
policy is tried only against wall time. Cutting the builds out with a clock passed in lets
`world.py` use the real one, as it already does for `dispatch.py`.

**FA-8, medium, design. "Neither package imports the other" costs more than it gives.** It is the session's
rule (a comment in `warden/__init__.py`, and `cdr-summary.md`); I found no decision of the owner's
for it. The two are always installed and released together (42 commits changed both
`__init__.py`), and `start_warden` refuses if `warden` is not beside `drover`. The copies:
`remove_tree`; `pipe_there`; `pipe_name`; `PROTOCOL`; `SPEC`, `VERSION`; the job object with its
two structures (`run.contain`, `cpu.Meter`, `warden/services.py`, and `llvm-cache/hold.py`);
resume; `ask`, `ask_state`, `Link.ask`; `system-load`; a quarter of the processors (`TIMING`,
`Settings.timing`); the bare words "lanes" and "timing lanes". They have drifted:
- Warden's services do not go through `launch.py`, so a batch file there is quoted otherwise: a
  limit the text has to tell projects of;
- `cpu.Meter.add` reports a failed `AssignProcessToJobObject`; `warden/services.py:212` ignores it.
  `_gone` would then end an empty job, stand for 5 s on the serving thread, kill the service's one process
  and leave its children (PLAUSIBLE, traced; the call rarely fails).
The good part of the rule is that Warden must not reach into Drover's logic, or the other way.
Keep that; add a third small package both may import.

**FA-9, medium. `jobfile.check` is one scope of 504 lines, and says each version rule by hand.**
Nine rules of the kind "X came with version Y" are written in two styles (four lists of pairs,
five calls of `_before`), each with its own text. One is missing, CONFIRMED: a file that says
`0.2` and needs `system-load` (0.11) is "good". `SINCE_02` and `SINCE_03` (`__init__.py:23-25`),
which look like the table for this, are used by nothing. 16 commits changed the function; CLAUDE.md has a trap entry for its
loop variables. Fix: a table of fields and versions; `_header`, `_services`, `_processes`,
`_order`, `_sets` as functions that return typed parts.

**FA-10, medium, design. Nothing is typed and nothing checks statically.** Three dict shapes carry
the system: the checked job, the messages, Warden's state. A message is made and read by string
key in `run.py`, `server.py`, `link.py`, `monitor.py`, `watch.py` and in C. `welcome` has grown five
flags of its own sort (`first_tokens`, `service_lanes`, `system_load`, `units`, `timing`) beside
comparisons of release numbers. There is no type checker, and pyflakes is not run: it finds three unused
imports and a dead variable at once. FA-2 is the kind of fault that types prevent. Fix: frozen
dataclasses inside, `TypedDict` for messages and the state, and pyright with pyflakes in
`bin\tests.cmd`. The runtime stays on the standard library; a tool for development needs the
owner's word.

**FA-11, low.** `run.py:721`: `setdefault(name, Lock(...))` makes a Windows mutex handle at each
take in a run alone, and `Lock` has no close: one handle leaked for each unit.
`run.py:2894`: `return code if ran or code else 0` is `return code`; a run that ran nothing is
PASS, and the line looks as if it meant to say otherwise. `server.py:1667` `blocks` is dead;
`server.py:1464` has a run of blanks inside a line; `shutil` is imported unused in three
modules. `Runner` and `Server` are finished from outside after they are made (`runner.link`,
`temp_name`, `fixed`, `logdir`; `server.say`, `log_path`, `settings_path`, `temp_setting`,
`services.folder`); `job.told` and `proc.brought` are read by `getattr` since `__init__` does not
have them.

### Looked at and found sound
- Broad excepts: 11, each with a reason and a report (`store.py`, `_fault`, `serve`). The swallowed
  `OSError`s are on closings. What is swallowed and should not be is data (FA-1, `_requests`).
- Logging by a `say` passed in is right for this size. The constants have names, units and reasons.
- Comments say why. Their fault is the other way: many retell a find with its date, which the
  owner's own rule gives to `git log`.

## 3. The plan

Each stage is one or two commits, keeps behaviour but where said, and can be released as a patch.
Before stages 3 to 6, record the `lanes.log` and `result.json` of a dozen jobs `--alone` at width 4
and keep them as a comparison by eye, not as a golden test.

**Stage 0. The faults (0.17.3).** FA-1 to FA-4 with the smallest change: check `defaults` and entries
with `drive`'s rules; expand the wrapper; `_end` in four places; a catch in `run()`. Also the
missing `system-load` version rule. These change what a faulty file gets, so they come apart from the
refactoring. *Risk:* a project's job file with a wrong type that passed so far is now refused;
check the projects' files first (reading only).

**Stage 1. A shared base, `python/lanebase/` (name to be chosen).** About 250 lines, imports neither package.
- `win.py`: `JobObject(kill_on_close)` with `add`, `seconds`, `priority`, `end`, `close`; `Process(pid)`
  with `exited`, `end`, `close`; `resume`, `pipe_there`. The ctypes structures once.
- `files.py`: `remove_tree`. `command.py`: today's `launch.py`.
- `proto.py`: `PROTOCOL`, `RELEASE`, `SPEC`, `pipe_name()`, `ask()`, `LOAD`, the reasons a job waits.
Old names stay as re-exports (`drover.VERSION`, `drover.clean`). *Buys:* four copies of the job
object become two (the holder keeps its own), one release number, and Warden's batch services quoted as
Drover's, which is then a separate commit because it changes behaviour. *Risk:* a project that
copies `drover/` alone; ask, since `process.py` is imported by test programs. *Tests:* `Clean`,
`Services`, `Hung`.

**Stage 2. One reader of units, one typed job.**
- `drover/droverish.py`: `parse(line)` gives a message, text or a fault; `UnitSpec` (name, w, wall, cpu,
  expect, retry, after, needs, exclusive, skip, priority, sensitive) with `read(entry, defaults)`.
  Used by `jobfile`, `drive`, `run`. `process.py` stays apart and light.
- `drover/jobfile.py`: frozen `Job`, `Process`, `ServiceDecl`. `Process.command(n)` and
  `Process.environment(n)` take the place of `run`/`raw_run`/`env`/`raw_env`/`values`/`wrapper`.
  `check` becomes six functions and a table `SINCE = {"services": 2, "limits.wait": 7, ...}`.
*Buys:* FA-1, FA-2, FA-9 cannot come back. *Risk:* the wording of problems; compare the problems
of every fixture before and after. *Size:* the largest diff, but pure code with fast tests.

**Stage 3. The ledger and the clocks.**
- `Runner.used` becomes a property over the units in flight and the builds; 13 changes go. For one
  release keep the old count beside it and assert in the tests.
- `drover/waits.py`: `WaitClock(limit, named)` with fields `since, tick, spared, said` and
  `look(now, idle, waits) -> Say | End | None`, `hold(secs)`; `Silence(now)` with `heard, pinged,
  tick, silent`, `heard_at(now)`, `look(now) -> [Ping, Say, End]`; `Stuck` with `look(now, idle)`.
  They take `now`, send nothing and print nothing.
*Buys:* the 30-minute, 5-minute and 10 s rules tested in milliseconds by plain calls. *Risk:* low.

**Stage 4. The builds, `drover/builds.py`.** About 450 lines out of Runner.
- `Build` (base): `key, base, out, tokens, offered, level, sparing, owed, even, hungry, closed`;
  `room(), take(n), put(n), reclaim(n), close()`, and as methods what is now `isinstance`:
  `idle_lanes(now)`, `is_hungry(now)`, `dips(now)`, `settle(now)`.
- `NinjaBuild(Build)` owns the status lines (`on_line`, `passed_over`, `look`, `lies`) and has a
  `Semaphore` (today's threads and handles, and nothing else); `Follower(Build)` keeps `heard`.
- `Builds`: `live, capped, short, t_even, t_owed`; `share(now, free, short)`, `own_units_first(now,
  short)`, `free_up(n)`, `on_level(m)`, `over(build)`, `next_look(now)`. Its one port is
  `offer(build, n)`, `withdraw(build)`, `back(build, n)`.
- `sim/world.py` then drives `Builds` with a ninja made of numbers; `_Build` there shrinks to ninja.
*Buys:* FA-7; 25 `isinstance` gone; the cluster with most fixes tried in the simulator. *Risk:* the
highest of the plan. Do it in three commits: move unchanged; `isinstance` to methods; the
simulator. Show the 0.17.2 fault failing on the code before it. `topics/following-width.md` names
many of these functions: change it with them.

**Stage 5. Starting a process, `drover/start.py`.** `Launcher(job, jobdir, logdir, post)` with
`start(proc, n, env_more) -> Copy`, `wsl_run(args, wait)`, `wsl_used`; `Copy` gets `end()`, `shut()`,
`raise_to(priority)`, `write(msg)`. *Buys:* one way to end a copy (FA-3), and the platform code out of the loop. *Risk:* low.

**Stage 6. Two ways to be allowed to start.** With 3 to 5 done, `if self.link` is left in a few methods.
- `drover/alone.py`: `Alone` with `holders, locks, job_locks, taken`, the local services; today's `_dispatch`, `_take*`, `_give`,
  `_would_start`, `_timing_bars`, `_bear`.
- `drover/session.py`: `Session` with `offers, next_k, dones, job_held, tells, waits`; `greet`, `say_units`,
  `offer`, `on_message`, `over`.
- Both: `begin() -> refusal`, `dispatch(candidates)`, `over(unit, how)`, `waits_for()`, `end()`.
Runner keeps the graph, the life of a unit, the loop and the end: about 1000 lines. *Risk:* medium;
the order "offers, then `done`" must hold. Stop before this stage if 3 to 5 have made the class easy enough to live with.

**Stage 7. Warden.** Independent of 3 to 6; needs 1.
- 7a: admission into `dispatch.py`: `declare(job, name, count)`, `want(job, [(name, mode)], now)`,
  `admit(now) -> jobs`, `blocked_by(job)`, `bye`. New scenarios: a header's need against a stream of units;
  load against timing. *This one first: it is the one with a fault behind it.*
- 7b: `folders.py` (`Folders(root, say)`: `aside`, `later(path, handle)`, `look(now)`), `connections.py`
  (`Connections(listener, post)`: `send, waiting, clear, drop, stuck, flush`).
- 7c: `monitors.py` (`Monitors(snapshot, connections)`) and `answers.py` (`Answers(past, store, connections, post)`).
- 7d: `rows.py`: `assign(rows, wants) -> rows`, pure; the record begun from `_tick`, so that `state()`
  only reads.
Server keeps the jobs, `_on`, `_tick`: about 900 lines. *Risk:* low, but for the order in `_tick`, which is load-bearing and
should be written down as a list at its head. A restart is needed to take effect.

**Any time after 1:** pyflakes, then pyright in basic mode on new modules only.

**Order and worth.** 0, 1, 2, 7a, 3, 4 pay for themselves. 5, 7b to 7d are cheap and can wait for the next change
near them. 6 is optional. No work is in hand now, so the time for 1 to 4 is before the next feature.

## 4. Not worth doing
- **Splitting `dispatch.py` or its `_step`.** The order is the design; 132 lines read in order are its
  best form.
- **Cutting "life of a unit" or "hello to end" into classes.** 16 calls out, 7 shared fields: it would only move the
  coupling into parameters.
- **asyncio** in place of threads and a queue. One loop, one queue, dumb threads: right, and
  Windows pipes would fight it.
- **Merging `drover/services.Local` with `warden/services.Services`.** One waits, the other is looked at
  each tick. Share start, `pipe_there` and the ready test only.
- **Sharing code with `services/*/hold.py`.** They are stand-ins, run by bare path and held by
  hashes; every change would be a new `version`.
- **Serving `--alone` by `warden.dispatch` in process.** Tempting, as there are two dispatchers, but
  it would bring the allowance and overdraft to a mode that is for special cases. Think again if a third
  scheduling feature has to be written twice.
- **A schema library, the `logging` module, shorter files for their own sake, renaming `js`, `o`, `dj`.**
- **Splitting `server.main` or the module `run()`:** long, flat, harmless.

## 5. Keep
`dispatch.py` with no clock and no I/O, run by the simulator; one thread that owns the state in each program;
the pure modules of Warden that "decide nothing"; every problem of a job file reported at once; the fault and crash policy of Warden; suspended start
into a job object; the watchdog; constants with units and reasons; a test that shows the fault on the code before.

## 6. Not looked at
Correctness of the dispatch order, the races in `Jobserver`, the store's SQL, security of the pipe, `node/`, `lookout/`,
and the tests' quality beyond how they reach the code. WSL paths were read, not run. No suite was run whole.
