# Drover review (DR-), at ae3e500

Read only. Probed nothing by script: every finding below is traced through the code (and git history where it says so).

## Verdict

The runner's core holds up. The new ready-unit index (steps 1 to 3) is consistent: every change of a
unit's state goes through the `Unit.state` setter, the index, `ready_classes` and the per-namespace
counts are kept in that one place, and I found no path that makes a unit ready or unready without the
index being told. The early stop in `Session.offer` relies on `ready_classes` matching `ready`
exactly, and it does. The largest risk I found is older and outside the new code. **Since
release 0.18.4, when a build ends under Warden, Drover does not give back the tokens it was granted
after its `go`, and does not withdraw its standing token offers (DR-1).** A commit that removed the
hand-kept lane ledger also deleted the call that did this, and the simulator lost it in the same
commit, so neither the tests nor `sim/` can see it. The new copy-exit code (9debf76) frees what units
held before the copy is asked to leave, and removes their temporary folders while they are in use
(DR-2). It also ends a healthy process for the death of a later copy, which is the owner's decision
(DR-3, pushback). The rest are a cross-host namespace bug, RU12 cost that is still left, and stalls of the loop.

## Findings

### DR-1 — A build's tokens are not given back, nor its offers withdrawn, when it ends under Warden (major)

- **Where:** `python/drover/run.py:603-604` (`_finish`), `python/drover/builds.py:1107-1115` (`Builds.over`, now
  never called), `python/drover/session.py:599-607` (`go` for a token), `sim/world.py:206-210`.
- **Cause (git):** fd42dab ("_ledger ... taken out", first released in spec-0.18.4) replaced
  `self._ledger -= self.builds.over(u.js); self.builds.remove(u.js)` with the `remove` alone. That
  deleted the call to `Builds.over`, which did three things: `withdraw(js)`, `token_done(k)` for every
  token in `js.tokens`, and `js.close()`. The same commit removed `run.builds.over(self.js)` from
  `sim/world.py:_exit`. `grep` finds no caller of `Builds.over` today.
- **Scenario:** a job runs a ninja build (`"tool": "ninja"`), or a plain process that `follows`, and then
  a test process that comes `after` it. Warden ends only the tokens offered `with` the unit when the
  unit's grant ends (`warden/dispatch.py:314 _with`, `of == k`). A token offered later goes out through
  `Session.offer_tokens`, which has no `with`. That covers every token of a `Follower`, and every
  ninja token granted after one of the first ones went back: `Builds.back` pops the oldest first, which
  happens whenever Warden lowers the level, asks to spare, or the job's own units are `owed`. When the
  build's process exits, `_on_eof` calls `_finish`, which calls `builds.remove(js)`. Then:
  1. Warden still holds a token grant for each token in `js.tokens`. They count as lanes this job uses
     until its `bye`. Drover's own `used` no longer counts them, because the build has left `builds`.
     For the whole test phase, Warden's budget is short by those lanes, for every job.
  2. Offers that still stand stay at Warden. `js.closed` is never set, so a later `go` for one passes the
     `if js.closed: void` check in `session.py:602`. `js.granted(k)` then puts a token into the semaphore
     of a ninja that has exited, and adds it to `js.tokens` for good. A build's chain is long, so these
     offers can win the lanes ahead of the job's own test units. Warden's own `spare` path drops standing
     offers only when lanes are wanted.
  3. Ended builds are no longer in `self.builds`, so `js.close()` never runs on them: neither at
     `_finish` nor at the job's end (`run.py:1852`). Each one keeps a `WinSemaphore` thread and two
     handles. A plain build that is retried (`retry`) leaks its first `Jobserver` this way and makes a
     new one.
- **Confidence:** confirmed by trace and by the diff of fd42dab. No test covers it:
  `WardenCase.tearDown` runs after `bye`, which frees everything.
- **Mend:** in `_finish`, `if u.js is not None and not u.js.closed: self.builds.over(u.js); self.builds.remove(u.js)`.
  `Builds.over` withdraws the offers, sends `done` for each token and closes the semaphore. Put
  `over` back in `sim/world.py:_exit` as well. A test that fails on the code before, in
  `drover_virtual`: a build is granted a token offered after its `go` (no `with`), then exits while
  another unit of the job waits. Expect `{"t":"done","k":k}` for that token and a `withdraw` of
  every standing offer before the next unit's offer. A second test: a `go` for an old offer after the
  build ended is answered `void`.

### DR-2 — The copy-exit path frees units' lanes and resources, and removes their folders, before the copy has left (minor; new in 9debf76)

- **Where:** `run.py:788-798` (`_end_process`), and the older `run.py:1536-1543` (`_limits`).
- **Scenario A (new):** process `t` has `copies: 2` and `leave: 30`. A unit holding resource `db` (one
  place) runs in copy 1. Copy 2, started on demand, dies before `listed`. `_end_process` calls
  `_requeue(u, c)` before `_leave(c)`. At that moment `c.leaving` is still None, so `_over` takes the
  "free at once" branch. Warden is told `void` and gives the lane and `db` to another unit or job
  while copy 1 runs on for up to 30 s, still in the unit's work and holding `db`. `_copy_died` and
  `_limits` do it the other way round: `_leave` first, then requeue, so what was held is `kept` until
  the copy is over (job-file.md 6h). The same `_requeue` runs `remove_tree(u.temp)` while copy 1 still
  works in that folder. On Windows the open files stay, and the process can make new ones.
- **Scenario B (older, the same cause):** a Droverish unit reaches its `wall`. `_limits` calls
  `_finish(u, "error")`, which removes `u.temp`, before `_copy_died(copy, culprit=u)` ends or releases
  the tree. A unit over its limit is by definition still running, so its folder is removed under it.
  With `leave`, the copy is meant to keep running to clean up, and its unit's folder is already gone.
- **Also:** each copy that `_end_process` ends, and the copy ended at `LIST_WALL` (`run.py:1509-1513`),
  comes back through `_on_eof` → `_copy_died` with `listed` False. That adds a second, and for
  `LIST_WALL` a third, "process X exited (code …) before `listed`" to `errors`. The first of them
  reads "(code None)" for a copy Drover itself ended. The process is then listed in `not_started`
  (`run.py:1988`) although it ran units.
- **Confidence:** confirmed by trace.
- **Mend:** in `_end_process`, call `_leave(c)` (or `c.end()`) first, then requeue, as `_copy_died` does.
  In `_limits`, end or release the copy before `_finish` removes the folder, or keep the folder to the
  copy's `_on_eof`. In `_copy_died`, add the "before `listed`" error once per process, and only for a
  copy Drover did not end itself. Tests: a fake Warden sees no `void` for the unit in copy 1 until that
  copy is over; `u.temp` still exists when the leaving copy's tree is ended.

### DR-3 — A later copy that dies before `listed` ends a healthy process (design; pushback on a decision)

- **Decision:** owner-decisions.md, 2026-12-18: "A copy that exits before `listed` ends its process, as
  `spec/droverish.md` section 5 says … Chosen over letting the other copies finish."
- **Where:** `run.py:776-801`, together with `_maybe_more_copies` (`run.py:1463-1476`) and the restart at
  `run.py:1504-1505`.
- **Scenario:** a process has `copies: 8`. Drover starts copies 2 to 8 on demand, mid-job, often
  under load, and starts a fresh one whenever all copies are over. Copy 1 has run 900 of 1,000 units.
  Copy 6 fails at start-up: a transient error, a WSL hiccup, too little memory, or a port it lost.
  Drover then ends copies 1 to 5 and 7. The units in flight there, perhaps minutes into their work,
  are put back and then set "not run" straight away. The other 100 units are not run. The run is
  BROKEN. The section 5 rule ("Drover does not try a second copy") reads as written for the start of
  a process. A second copy that fails is closer to a copy that died, which section 5 already handles
  with retries. A Droverish process with `copies` greater than 1 now fails whole whenever any of its
  later starts fails.
- **Suggestion (pushback, not a mend):** keep the rule for the process's first copy, or for any copy
  while no copy has listed. A later copy that exits before `listed` is then an error for the job
  (BROKEN), but the copies that did list finish their units, and none is killed. That is the old
  behaviour, plus a correct `not_started` (DR-2). Whichever is kept, at least let the units already in
  flight finish: they are the costliest to throw away.

### DR-4 — In a namespace shared across hosts, a unit's temporary folder is made for its owner's host, not its copy's (minor)

- **Where:** `run.py:1296-1318` (`_start_on`: `p = u.owner`, `if p.spec.host == "wsl"`), `run.py:1232-1243`
  (`_fits`: any copy of the namespace that listed the unit). Also `run.py:799-801`.
- **Scenario:** processes `win` (Windows) and `lin` (`"host": "wsl"`) share `"namespace": "t"`, as
  job-file.md section 3 allows; the checker sets no rule on hosts. Both list `t/a`. `win` listed first,
  so `u.owner` is `win`. If `_fits` picks `lin`'s copy, the WSL process is told
  `"temp": "C:/Users/.../J-…/u-xyz"`, a Windows path that does not exist inside WSL. The other way round
  (`lin` owns, `win`'s copy runs it), a Windows process is told a `/tmp/drover/…` path, and a
  `wsl.exe mkdir` is spent on it. `_cpu_kept` and `timing` also go by the owner. **In 9debf76 too:**
  if `win` gets `_end_process`, every unit it happened to list first is set "not run", although `lin`
  lists them and is healthy. Which units are lost depends on who listed first.
- **Confidence:** confirmed by trace. Whether any job file mixes hosts in one namespace I did not check
  (the projects are out of bounds).
- **Mend:** decide by `copy.proc`, not `u.owner`, for the host, temp and CPU. In `_end_process`, leave a
  unit waiting while a live process of its namespace that listed it remains. Alternatively, have the
  checker refuse a namespace shared across hosts.

### DR-5 — RU12's cost is still there for process-level `after` and for `"after": "all"` units (minor, performance)

- **Where:** `run.py:504-539` (`_after_state` → `_refs`, `run.py:478-502`), called on every pass from
  `_start_processes` (`run.py:1186`) and from `_ready_split` (`run.py:1368`) for each pending process.
  Also `run.py:554-563` (`_unit_after` for `"all"`), which `_state_changed` (`run.py:1924`) brings back
  on every unit's end.
- **Scenario 1:** a job of 4,000 Droverish units in process `tests`, with a plain `report`
  `"after": ["tests"]`. Until `tests` ends, each pass builds `[u for u in self.units.values() if
  u.owner in procs]` for `report` twice (4,000 steps each, before `all(u.final …)` stops at the first
  unit that is not final). Every turn of the loop is a pass, many a second at 300 units/s. The index's
  gain is lost for the jobs most likely to use it. STATUS.md's figures were measured on jobs of units
  only.
- **Scenario 2:** droverish.md 4b's "last unit" (`"after": "all"`) in a namespace of N units. Each of
  the N ends rechecks it, and each recheck builds `mine` over every unit of the job. That is O(N²), about
  16 M tuples for N = 4,000, the same order as the whole of Drover's measured CPU of about 2 ms a unit.
- **Confidence:** the code path is confirmed. The size is estimated, not measured. To settle it, run the
  4,000-unit trial of STATUS.md with a plain process `after` it, and once with a last unit.
- **Mend:** keep a per-process count of units that are not final (`open_units` is kept per namespace
  already), and recompute `_after_state` only when that count, or a named process's state, changes.
  For `"all"`, keep a count of the namespace's units that are neither final nor `"all"`, and look only
  when it reaches 0. The test of 6a6e98f that counts the units a pass looks at can take a plain
  follower.

### DR-6 — The main loop stops for a process start on each WSL unit, and for `taskkill` at each end (minor)

- **Where:** `run.py:1311-1318` (`self.launcher.wsl_run(["mkdir", "-p", temp], 30)`, which waits), and
  `start.py:83-90` with `drive.py:64-76` (`Copy.end` → `meter.end()`, then `_kill` → `poll()` → a
  synchronous `taskkill /T /F`).
- **Scenario:** wsl-project's Droverish processes run in WSL. Every `go` for one of their units starts
  `wsl.exe` and waits for it before the unit is named: typically 0.1 to 0.5 s, up to 30 s on a loaded
  machine. Meanwhile the loop reads no `done`, sends no ping and enforces no limit. It also caps such
  units at a few starts a second. Separately, `TerminateJobObject` does not wait, so `poll()` right
  after it is usually still None, and `end()` then starts `taskkill` anyway. Its own docstring says
  that takes about 0.25 s on a busy machine. `_end_process` (DR-2) and the job's end pay that once
  per copy, one after another.
- **Confidence:** confirmed by trace. The durations are general knowledge, not measured here.
- **Mend:** have the WSL copy make the unit's folder itself (the Droverish `run` line already carries
  `temp`), or make folders ahead in batches with one `wsl.exe`, or run the `mkdir` off the loop and
  name the unit when it is done. In `Copy.end`, wait on the process handle for up to about 100 ms after
  `meter.end()` succeeds, and fall back to `taskkill` only if it is still running.

### DR-7 — A unit named to a copy that is leaving can be charged an `error` it never ran (minor)

- **Where:** `run.py:1338-1341` with `run.py:749-773`.
- **Scenario:** a copy has closed its standard input to leave by itself (droverish.md 4) and takes more
  than 2 s to exit, for example to flush coverage. `copy.write(run)` fails, and `copy.wait(2)` holds
  the loop for 2 s and then returns None. `_copy_died` computes
  `alone = len(flying) == 1 and code != 0`, which is true for `None`. The unit gets `error`, "its
  process exited (code None) while it ran", and the try counts. Section 5 says a unit named to a copy
  as it left never ran, and is run again without counting.
- **Confidence:** confirmed by trace. How often a copy takes over 2 s to exit is not known.
- **Mend:** when `write` fails, requeue the unit without counting (`_requeue`), mark the copy `gone`,
  and let its exit arrive through `_on_eof`. Do not wait on the loop.

## Looked at and found sound

- **The ready-unit index** (408ecf5, 85496c8, add68ef, 5b05947). Every state change goes through the
  setter (`grep` of `.state =`). `ready`, `ready_keys`, `ready_classes`, `open_units` and
  `waiting_units` change together. A retry or requeue (fly → wait) is rechecked. A unit made final
  rechecks those that name it and the `"all"` units. A namespace's `listing` only goes from true to
  false, and its transition rechecks `with_after`. A unit listed later rechecks `waiting_on`. The
  re-sort after `_chains` keeps the same set. `rclass` uses only what does not change once a unit is
  in the index. The `todo` / `spent` stop in `Session.offer` stays consistent, because `kind` is a
  coarsening of `rclass`. `_no_place` errs towards looking further.
- **Offers under Warden:** a `go` that crosses a `withdraw` or a push-out is answered `void`
  (`u.state != "wait"`, or the offer already popped). Units made final while on offer are withdrawn in
  the next pass and dropped in `say_units` through `made_final`.
- **Droverish parsing:** partial last lines, a protocol line that is not JSON or not an object, `done`
  for a unit not running there, `done` read after Drover ended the copy, a `units` line after
  `listed` (ignored), a unit listed twice, attributes that are wrong. The RU9 hold of `done` until
  standard error is drained, and its release through the queue, including a held `eof`.
- **A copy's end** (`_ended`, `_held_open`, `_overdue`, `_on_eof`): it is over only once it has exited
  and both outputs have ended, or `HELD_OPEN` has passed. A Droverish copy that closes its output and
  lives on is ended after `EXIT_WALL`.
- **Limits:** a unit's `wall` and `cpu` (and the CPU check after the fact in `_finish`), and the job's
  `wall` (busy time only), `cpu` and `wait`. The deadlines in `_next_deadline` now come from
  `flight`.
- **Exit codes against running.md section 2:** lost 3, waited 4, stopped 5, otherwise errors or a
  stop give 2, and fail, error, not run or not started give 1. A fault in Drover gives 2 with
  `drover-fault.txt`.
- **Containment:** the run's kill-on-close job, a job of each copy's own made before it resumes,
  `NEW_PROCESS_GROUP` (so Ctrl+C reaches Drover alone), and the ending in `_work`'s `finally` under the
  watchdog. A lost Warden ends the job with 3, and Drover removes the folder itself.
- **The environment:** case is ignored in `env` on Windows, `python_first`, `TEMP`/`TMP`/`TMPDIR`, the
  `mspdbsrv` endpoint, and WSL's environment passed through `env` with no `{port}` (the checker
  refuses `port` for WSL).
- **`--only`/`--exclude`:** a process brought by `after`, `--exclude` beating that, and patterns that
  fit nothing.
