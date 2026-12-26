# Drover review (DV-), at 6ba7445

Read only. One probe, `probes/DV/may_begin.py` (pure, `drover.match`): `may_begin` against a brute
force over 20,000 random patterns and prefixes, no mismatch. Everything else is traced through the
code at 6ba7445; nothing was run against Warden, a project or WSL.

## Verdict

Drover's core is in good shape. The mends of the review of 0.21.2 (DR-1 to DR-7) hold where I
traced them; the move to another Warden (`Session.leave`/`arrived`/`gone`, `held`) is careful: what
ended during the move is popped from `held` before the resume, `gone` tells a left link from the
job's own, and tokens and `sated` are said anew. The new code's weak point is **`--repeat`**, which
reuses per-unit state that was written for one try: **a unit's `deaths` count is never reset, so on
a process that leaves by itself after a `done` (legal, and tested) `--repeat 3` makes a try `error`
in nearly every unit (DV-1, major)**; and a unit made final outside `_finish` keeps its last try's
result, which under `--repeat` can turn a Warden refusal into a PASS (DV-2). The rest are spec
deviations in selection (DV-3), the checkers agreeing less with `run` than they should (DV-4), a
plain process's retry truncating its log (DV-5), a false warning on Linux (DV-6), and units that
end during a swap told to no Warden (DV-7). I found no lost or doubled unit, no copy left running,
and no stall that a limit does not end.

## Findings

### DV-1 — Under `--repeat` (and `retry` of 2 or more), a process that leaves by itself after a `done` gets its unit `error` on the second naming to a leaving copy (major)

- **Where:** `python/drover/run.py:112` (`deaths`, set once), `run.py:946-962` (`_copy_died`:
  `u.deaths += 1`, `alone = len(flying) == 1 and code != 0`, error at `deaths >= 2`),
  `run.py:1673-1691` (`_left_already`, the same rule), `run.py:701` (repeat's `again`). Nothing
  resets `deaths` (grep).
- **Scenario:** spec/droverish.md section 4: a process "may also exit by itself after a `done`,
  with exit code 0", the pattern of a project that wants a fresh process for each unit while
  `fresh` is not built (`test_a_copy_that_exits_by_itself_is_replaced`, fixture
  `bad.py leaves`). Run it with `--repeat 3`, alone. Copy 1 runs `p/a` try 1 and exits after its
  `done`. In the next pass `p/a` is ready again (same chain as `b`, `c`, lowest `seq`), copy 1 is
  still listed and not `gone` (its stdout end not yet read), so `_start_on` names try 2 to it; the
  write lands in the pipe and the copy exits 0 with `p/a` in flight. `_copy_died`: code 0, so not
  `alone`; `deaths` = 1, requeued, not counted. Copy 2 runs try 2, passes, exits; try 3 is named to
  copy 2 as it leaves: `deaths` = 2, `_finish(u, "error", "its process exited (code 0) while it ran,
  for the second time")`. That try counts; the worst try is `error`; the job is FAIL and says
  `repeat: p/a failed 1 of 3`, though the test never failed. Every unit gets the same. The same
  happens with `retry: 2` after two failures, and with `_left_already` for a copy that closed its
  input (`flushes`), and for a WSL unit whose copy exits while its folder is made (`_on_eof`,
  `run.py:1407`). Under Warden the window is the offer-to-`go` round trip against the process's
  exit; alone it is the next pass, well under the interpreter's teardown.
- **Confidence:** confirmed by trace; that the race is lost nearly every time alone is suspected,
  settled by `bad.py leaves` under `--repeat 3` alone.
- **Mend:** the rule is "two copies that died while it ran", which means one try: set
  `u.deaths = 0` in `_finish` whenever `ran` (a try was counted). Test: `bad("leaves")` with
  `repeat=3`, alone and under a test Warden: exit 0, every unit `pass` with `tries` 3 and
  `repeat.pass` 3. It fails on the code before (an `error` try).

### DV-2 — A unit made final without `_finish` keeps its last try's result; under `--repeat` a Warden refusal can give PASS (minor; a false PASS in a narrow case)

- **Where:** `run.py:691` (`u.result` set at every try, `again` or not); the paths that set
  `state = "done"` directly: `session.py:875-887` (Warden's `no` for an offer), `run.py:1019-1020`
  (`_lose`), `run.py:2017-2021` (`_stop_waiting`); and `run.py:2366-2370` (`_report`: `count` by
  `u.result`, `not_run` only where `u.result is None`).
- **Scenario:** under Warden, `--repeat 5`, unit `t/x` passes try 1 and is offered again. Warden
  answers that offer `{"t": "no", "k": k, "why": "cycle", ...}` (a later job holding for its run
  what `t/x` needs closes a cycle), or, after a swap to a Warden read from a lowered settings file,
  "weight 12 is above the budget". `on_message` sets `state = "done"` and `why`, adds no error.
  `u.result` is still "pass", `worst` is not applied, `counts` say 1 of 5: `_report` counts it as a
  pass, it is not in `not_run`, and if the rest passed the job exits 0, PASS. Without `--repeat`
  the same refusal after a failed try counts "fail" (right by luck). In the other paths the exit code
  is right (an error, or 5) but result.json says `"result": "pass", "why": "the job was stopped"` or
  `"its process exited before listed"`, and for a unit still waiting at a stop by a limit
  `"result": "fail", "why": "the job reached its wall limit"` while it is in neither `counts` nor
  `not_run`.
- **Confidence:** confirmed by trace; how often Warden refuses a later offer is not known.
- **Mend:** one `Runner._drop(u, why)` for every such path: `result` None (not run) unless the unit
  had a counted failing try, then the worst (`fail`/`error`); and `_report`'s catch-all for units
  not final does the same. Test: a `drover_virtual`/fake-Warden test with `repeat=3` whose Warden
  answers the second offer `no`: exit 1, the unit's `result` None or its `why` says so.

### DV-3 — `--only` does not bring a followed process "whole" when the selection also names some of its units (minor; code against spec)

- **Where:** `run.py:460-471` (`if not d.selected: d.selected = changed = True; d.brought = True`),
  `run.py:1170-1174` (a unit of a process not `brought` is selected only by the patterns);
  `listing.py:113-126` the same; spec/job-file.md:911-912 ("brings the processes it follows with
  "passed", whole").
- **Scenario:** Droverish `unit` (namespace `u`) and Droverish `integration`, `"after": ["unit"]`.
  `--only "u/fast*" --only "integration/*"`. `unit` is selected by `u/fast*`, so it is never marked
  `brought`; `u/slow*` are "not selected", count as passed, and `integration` runs after a part of
  what it must follow. By the spec `unit` is brought whole. `--list` prints the same as the run, so
  the two agree with each other and not with the text.
- **Confidence:** confirmed by trace; no test covers a followed process that the patterns also pick.
- **Mend:** mark `brought` on every process reached through a must-pass `after`, selected already
  or not (or change the spec's word "whole" if the owner prefers the present behaviour; that is the
  owner's choice). Test: the scenario above, expecting `u/slow` to run and `--list` to mark it
  `(brought)`.

### DV-4 — `--list` and `try` pass what `run` fails (minor)

- **Where:** `listing.py:20-127` never calls `_unmatched`; `run.py:2374-2380` makes a selection that
  fits nothing an error. `drive.py:576-579` warns of a non-zero exit after a clean close;
  `run.py:1422-1429` makes it an error (BROKEN), as droverish.md section 4 says. `drive.py:415-421`
  makes only `exclusive` units run alone; `run.py:127` makes `timing` units exclusive too.
- **Scenario:** `drover run job.json --list --only "t/tpyo*"` prints nothing and exits 0; the same
  run without `--list` is BROKEN, "`t/tpyo*` of the selection fits no unit". `--list` is the natural
  check of a selection before a long run. A process whose leak checker exits 3 at shutdown is
  "Droverish: conforms", exit 0, under `try`, and BROKEN under `run`.
- **Confidence:** confirmed by trace.
- **Mend:** `_list` reports unmatched patterns over what it listed (as `_unmatched` does, with the
  namespaces that did not list as dark) and exits 2 when every `--only` fits nothing; `drive` makes
  a non-zero exit after a clean close an error; `try` treats `"priority": "timing"` as exclusive.
  Tests: `list_job(path, only=["t/none"])` returns 2; `try` on `bad.py` with exit 7 after close
  returns 2.

### DV-5 — A plain process's `retry` truncates its log, losing the failed try's output (minor)

- **Where:** `start.py:541-555` (`_open_log`: a plain process's log is `<name>.log`, opened `"w"` at
  each start, a suffix only under `--repeat`), `run.py:1531-1534`.
- **Scenario:** a plain process `"retry": 1` fails, then passes on its second try. `<name>.log` holds
  only the passing try; result.json's `out` is "" for a pass; the run says "flaky (passed on a
  later try)" and nothing of why the first failed survives, unless `artefacts` happened to catch it.
  That failing output is exactly what a flake hunt needs. (A Droverish copy's log is per copy and
  keeps it.)
- **Confidence:** confirmed by trace.
- **Mend:** give every try after the first its own log (`<name>.<try>.log`) whenever `u.tries > 0`,
  not only under `--repeat`, and say so in running.md section 3. Test: a plain process that fails
  once then passes; both tries' output are in the log folder.

### DV-6 — On Linux the run warns that `limits.cpu` is not enforced, and it is (minor; shared code)

- **Where:** `run.py:2049-2053` ("CPU time is measured on Windows only"), against `cpu.py:31-39`
  (`tree_meter` gives a `ProcMeter` on Linux since 0.29.0) and `run.py:1897-1899` (`_limits` ends the
  job by `_cpu_total`, which reads those meters).
- **Scenario:** a job with `"limits": {"cpu": 600}` run alone on Linux: result.json's `warnings`
  say the limit is not enforced, and the job is then ended at it, exit 2. `session.py:538`'s comment
  is stale the same way.
- **Confidence:** confirmed by trace.
- **Mend:** warn only where no copy got a meter (`sys.platform` neither win32 nor linux), as
  `_cpu_kept` already words it for units. Test: the Linux run's record has no such warning.

### DV-7 — Units that end while Drover looks for the Warden that takes over are told to no Warden (minor; history)

- **Where:** `session.py:446` (`arrived` says the queued `done`s on the old, lost link before it
  takes the new one), `session.py:519-526`, with replace-under-jobs.md section 4 ("a unit that ran
  across a swap has two records ... Expected times go by that, and are right").
- **Scenario:** a job of many short units is under Warden during a swap; the gap is 0.1 to 1.1 s
  (the doc's figures). Each unit that ends in the gap is popped from `held` (right: the resume
  must not claim its lanes) and its `done` is dropped. W1 recorded it `lost` at the move; W2 never
  hears of it. Its history has only the `lost` record, with neither its result nor its whole time,
  so its expected time and the job's record miss it. At 300 units/s, dozens per swap.
- **Confidence:** confirmed on Drover's side by trace; what W1 writes for it is taken from the doc.
- **Mend:** keep those `done`s and send them to the new Warden after the resume `hello` (as units
  `over`, for its record only), or name them in `resume`. A test in `test_drover.Moves`: a unit that
  ends between `moving` and the new `welcome` reaches the new Warden's history with its result.

## Looked at and found sound

- **The moves** (`Session.leave`, `_seek`, `arrived`, `gone`, `back`, `_grants`): offers cleared and
  builds' `sparing` reset; a `go` before `moving` is read first; a left link's EOF ignored; a new
  link lost before `welcome` looks again within the same 60 s; `stopping` and `sated` said anew;
  tokens re-offered with fresh numbers; grants kept by `keep` lambdas stay in `held` until given.
- **DR-1's mend:** `_finish` calls `Builds.over` (withdraw, `done` for every token, close) before
  `remove`; `go` for a closed build is `void`.
- **DR-2, DR-3, DR-4, DR-5, DR-6, DR-7 mends** as traced (`_end_process` leaves before requeue,
  `_clear` waits for the copy, `_no_list`/`narrow`, `Unit.by` and `_lose`, `open`/`before_all`
  counts incl. the 0.27.1 case, `_made_temp`, `_left_already`).
- **`--repeat`** otherwise: tries never overlap (one `Unit`), a stop starts no further try, a
  follower waits for all tries, an `"all"` unit and a brought one run once, `try`/`first_out`/
  `worst`, per-try plain logs, `_requeue` uncounting.
- **Artefacts:** copied before `_clear`, only for counted failing tries, the plain process's copy
  folder read before `_on_eof` removes it, the cap and its warning, `DROVER_LOGS`.
- **Placeholders** in parameter values (`host_values`, `_header`'s check and `_since`), against the
  owner's decision of 2026-12-21.
- **arrive.py:** `Stops` keeps early lines across looks, `ask` waits as for a silent Warden, a
  lost link reads as `{}` and ends in AGAIN or 3; `wait_out` goes by the listening process.
- **Exit codes** against running.md section 2; `--set` with `--only` refused, with `--echo json`.
- **`may_begin`** (probe) and `matches`.
