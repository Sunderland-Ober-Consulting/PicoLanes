# Review of Warden at 6ba7445 (after release 0.29.0): reviewer WK

Lens: the correctness and robustness of `python/warden/` and the parts of `python/lanebase/` it uses,
weighted to what changed since `spec-0.21.2`. Read only. Probes in
`%TEMP%\...\scratchpad\review\probes\WK\`, each run with
`python -I`, each importing a pure module alone (`warden.dispatch`, `warden.brake`, `lanebase`).

## 1. Verdict

Warden is sound in its everyday paths. The admission, grant and end paths still keep their account,
and so do the width cap that replaced the block, the DS-2/DS-3/WC-5 mends and the brake's arithmetic.
I found no wrong grant and no lane counted twice. The swap (`swap.py`) is careful: no `go` comes
after `moving`, W1 grants nothing from `replace` on, and the `taken`/`gone` handshake leaves the
services with one Warden. When W1 goes back it forgets its jobs and expects them as W2 would.

The biggest risks are in the swap's edges:
- **Service users carried across a swap for jobs that had not begun (WK-1).** They are never let go.
  The service never stops, and a job that declares it otherwise waits for ever.
- **The swap's return window is the lost-connection `grace` (WK-2).** A `grace` of 0, which the
  settings allow, ends every job at every swap.

Smaller:
- The default brake does not fit machines of eight processors or fewer (WK-3).
- The DS-3 mend ignores the width cap (WK-4).
- WP-4 is open again since 0.24.4 (WK-5).
- One window of the handover loses everything if W1 dies in it (WK-6).

## 2. Findings

### WK-1 After a swap, a service keeps as its user a job that had not begun, for ever: major

**Where:** `python/warden/services.py:528` (`s.users = set(g["users"])` in `take`);
`python/warden/server.py:1441-1475` (`_admit` makes the job a user in `want_all` before it waits
for its header holds); `python/warden/swap.py:134-148` (`_roster`: welcomed jobs only), `:336-339`
(`take_over`: nothing trims the users). Compare `swap.py:179,191-193`: `back` trims them,
`v.users |= users.get(key, set()) & listed`.

**Scenario:**
1. Jobs A and B of one project both declare service S (project scope) and `needs: [r]` in their
   headers.
2. A is welcomed and holds `r`. B's `_admit` runs `want_all`: S is ready, so B's id (say J-8)
   joins `S.users`. Then B waits for `r` (`d.admit` returns None), not welcomed.
3. A swap is asked. `why_not` sees nothing in the way: S is `ready`, nobody holds system load.
4. `_give` sends a roster of A alone, and the services with `users: [J-7, J-8]`.
5. W2 takes S with both users. B's Drover says `hello` anew, as designed, and becomes J-9. Its
   end lets go of J-9 only.
6. When A and J-9 are over, `S.users == {"J-8"}`. `services.tick` never reaches `t_idle`, so S is
   never stopped. It runs until Warden restarts, and each further swap hands J-8 on with it.
7. A job that later declares S otherwise (a new `version` after a project's upgrade) waits on
   "it is running as another job declared it, and that one has to go first" for ever: the hold-on
   time is cut short only for a service with no users (`services.py:463`).

`drover status` lists the ghost J-8 as a user.

**Confidence:** confirmed by trace. No test has a service and a job waiting to begin across a swap.
`Swaps.test_what_a_job_holds_for_its_run_it_still_holds` is that case without the service.

**Mend:** in `Swap.expect`, for both paths, keep in each service only the users that are on the
roster: `v.users &= {e["id"] for e in roster}`, and drop the `& listed` patch in `back`.

**Test that fails before:** the test above with a service of `hold: 0` in both jobs. After both
jobs end, the state lists no service. Before the mend it still lists S, with the first id of B.

### WK-2 The swap's return window is `grace`: with a small grace a swap ends every job: major (with `grace` under a few seconds; none at the default 30)

**Where:** `python/warden/swap.py:204` (`self.until, self.came = self.began + s.grace, 0`), `:243-251`
(`look` ends the process of each job not back by then), `:212` (`expect` calls `look` at once).
`server.py:2356-2359` lets the settings name `grace: 0` ("0 or more"), and `--grace 0` is accepted
too.

**Scenario:**
1. `warden.json` has `"grace": 0`. That is a plausible choice: end a Drover at once when its
   connection goes.
2. `--replace` is given. W2's `take_over` calls `server.swap.expect(given["jobs"])` before it
   serves anything.
3. `expect` sets `until = began`. Its own `look()` then finds `s.now() >= self.until` for every
   job and calls `procs.end(handle, ENDED)` on every Drover. No Drover could have come back yet:
   they reconnect only after W1 has gone.
4. Every job ends with exit code 3. The swap was meant to save exactly these jobs.

With a grace of 1 to 3 s it is a race against W1's exit (`store.close` up to 5 s, the flush up to
2 s) and the Drovers' reconnect. The design names the window "the grace (30 s)", but the setting
was made for another purpose.

**Confidence:** confirmed by trace.

**Mend:** a window of its own, for example `max(s.grace, RETURN)` with `RETURN = 30.0` in
`swap.py`.

**Test that fails before:** a `Swaps` test with W2 made at `grace=0`. The job comes back and ends
with 0; before the mend it ends with 3.

### WK-3 The default brake engages on PicoLanes' own declared load on machines of eight processors or fewer: design (pushback, see below)

**Where:** `python/warden/brake.py:18-24` (`default`: at P-2, let go at P-3, over 2 s), against
`python/lanebase/__init__.py:44-54` (budget 3/4 of P, overdraft half the rest). `server.py:2324`
makes it the default of the machine's Warden whether or not a settings file exists.

**Scenario:** with CPU-bound one-lane units and more always waiting, the brake's `at` against what
the budget lets run:

| P | budget (+overdraft) | brake at / let go | effect |
|---|---|---|---|
| 16 | 12 (+2) | 14 / 13 | the owner's tuning |
| 8 | 6 (+1) | 6 / 5 | a full budget alone engages it; it then holds until two units have ended |
| 4 | 3 | 2 / 1 | it engages at two units and lets go only below one |

The brake was meant to hold back outside load and units that use more than they declare. Here it
acts as a lower, oscillating budget.

**Confidence:** confirmed by probe.
- `probes/WK/brake_small.py`, units all of 10 s: P=4 uses 85% of its budget, P=6 93%, P=8 95%;
  P=12 and P=16 use 100%, with the brake never on.
- `probes/WK/brake_small_staggered.py`, units of 5 to 15 s: P=4 uses 76%, P=6 88%, P=8 90%, with
  the brake on every 6 to 13 s.
- Units of more than one thread, or the overdraft in use, make it worse.

**Pushback, marked as such.** The decision "14 of 16, 2s" (owner-decisions.md, 2026-12-20) was for
this machine. Its generalization to "two short, three short" is the session's. It was not looked at
again when "Warden's defaults are worked out from the machine's own core count" (2026-12-26)
changed the budget under it.

**Mend:** the owner's call. One way: `at = min(P, budget + overdraft + 1)`, let go one below,
which gives 14/13 on 16 and 8/7 on 8. Another: no default brake below 12 processors.

**Test:** `brake.default()` against `lanebase.budget()` and `overdraft()` for P = 4 to 64: `at`
above the budget plus the overdraft. It fails before for P ≤ 8.

### WK-4 The DS-3 rule keeps a later job's hold for its run out of a free resource, for a unit that its own job's width holds back: minor

**Where:** `python/warden/dispatch.py:318-337` (`_goes_first` has no `over_width`). `_stops`
(`:741-745`), `_held_for` and `_timing_first` all leave such a unit out ("waits for that job's
units, and stops nobody meanwhile"). The same holds for `placed` in `_admit_out` (`:300-308`)
against a shared request.

**Scenario:**
1. Job J has width 1 and runs a long unit j1. It offers j2, which needs R.
2. R is held by K's unit k1 at that moment, so j2 is noted as held up for R.
3. B asks to hold R for its run.
4. k1 ends, and R is free. j2 cannot start, since J is at its width. B is not admitted all the
   same, for as long as j1 runs.

**Confidence:** confirmed by probe, `probes/WK/goes_first_width.py`. R has no holder at t = 2, 30
and 600 s, `admit_in_the_way("B") == ['R']`, and `over_width(j2)` is True. With `over_width` units
left out, B is admitted.

**Mend:** `and not self.over_width(o)` in `_goes_first`, and in `placed`.

**Test that fails before:** a scenario in `sim/test_scenarios.py` like the probe: B begins while j1
runs.

### WK-5 WP-4 is open again: since 0.24.4 Warden runs the install manager's alias on its loop for a service named by its full path: minor

**Where:** `python/lanebase/command.py:174-177` (added in 42cdfcf, release 0.24.4). An absolute
`cmd[0]` goes through `interpreter()`, which runs
`subprocess.run([alias, "-c", "import sys; print(sys.executable)"], timeout=60)`
(`command.py:84-105`). It is reached from `services._popen` (`services.py:331-341`) through `_start`
and `want_all`, inside `_tick`'s admission.

WP-4 was judged "no fault" because Warden resolved only a bare name. Drover sends a full path
(`drover/jobfile.py:709-711`), and does not resolve the alias.

**Scenario:** where `python` is the install manager's alias, as on this machine (llvm-cache.md
section 8h), the shared services' holders are `python …/hold.py`. The first start of each, in every
Warden process (each start and each swap, since `_resolved` is per process), stops the loop for
the alias's run. No grant, no `go`, no message is handled meanwhile.

**Confidence:** the path is confirmed by trace. How long it takes is suspected: up to the 60 s
timeout, and how long it takes under load is not measured. A trial Warden that starts a service
through the alias would settle it, with the loop's pass time in its log.

**Mend:** Drover resolves the service's program with `command.interpreter` before it sends it, as
it does for its own processes. Or Warden resolves it off the loop, at `hello`, in a thread.

**Test that fails before:** `test_warden.Services` with a stand-in `interpreter` that sleeps 2 s. A
second job's `go` comes after less than 1 s.

### WK-6 After `taken`, W2 takes the end of W1's connection for W1 going back, also when W1 has died; and what W2 does after `gone` has no guard: minor

**Where:** `python/warden/swap.py:324-333` (`_read` returns `{}` for EOF, then
`Refused("it has gone back on it")` and `server.services.let_go()`), `:336-339`; `server.py:483-503`
(until `serve_logged`, nothing logs a crash).

**Scenario:**
- **W1 dies after `taken`.** W1 has `taken` and dies before `gone` is written: a crash, or
  `--abort` at that moment. W2 reads EOF, takes it for a going back, and lets go of the handles it
  copied. W1's are gone with W1, so every service ends. W2 exits, and every job, already told
  `moving`, finds no Warden and is lost after 60 s. The design says "whichever goes, the other has
  them"; this is the one window where neither does. W1 never goes back once it has read `taken`,
  so EOF there is ambiguous only in a race with TAKE (`swap.py:270`).
- **An exception after `gone`.** One in `server.start(listening=True)`, `swap.expect` or the first
  `say` ends W2 with services and jobs already its alone. Nothing is written to Warden's log.

**Confidence:** confirmed by trace. The window is narrow; this has not been seen.

**Mend:**
- On EOF after `taken`, look whether process `given["pid"]` still runs. If it is gone, go on as
  the owner.
- Put `start` and `expect` under the same `Log.crash` as `serve_logged`.

**Test:** in `Swaps`, a W1 whose `said` ends its process in place of sending `gone`. The services
and the job live on under W2; before the mend both end.

## 3. Looked at and found sound

- **The swap, W1's side:**
  - `moving` follows every `go`. From `asked` on, `tick` returns early, so there is no dispatch,
    no service tick and no admission.
  - `holds` keeps new `hello`s for later, and lets `watch` and `ping` through.
  - `closed` treats a job's EOF as moved, not lost. `_give` ends jobs whose process has exited.
  - `back`, after `d.bye`, forgets every job, expects the roster, and re-queues the late messages
    after `expect`. It closes no job's connection.
  - Two `replace`s: the second is refused, whichever Warden it reaches.
- **The swap, W2's side:**
  - It listens beside W1 (`Beside`, not the first instance) before `taken`.
  - It opens the history only after W1's connection ends.
  - `n` carries on. `folders.keep` spares the roster's folders.
  - `_restore` holds the header needs, ports and grants as given. `messages._resumed` checks
    every field it uses. A fault there ends that connection only.
- **`dispatch.take` and `hold`:** a taken grant counts above the budget and the width, and
  `over_width` then blocks further starts. Two holders of one place are reported, not refused (the
  owner's "Both stand"). `void` of a taken grant restores `last_go`.
- **Width replacing the block:** `share` fills each job up to its width and shares the rest. The
  `weight` and `_tokens` caps, `timing_lacks`, and `_stops`, `_held_for` and `_timing_first`
  leaving `over_width` units out are all sound. WK-4 is the exception.
- **Services:**
  - `take` is all or none; `copy_handles` closes what it copied when one copy fails.
  - `let_go` closes W1's handles only. `Taken` stands in for `Popen` in `poll`, `wait`, `kill`,
    `stdin.close` and `give` to a third Warden.
  - `unsettled` keeps a starting or stopping service from going across.
- **The brake:** samples are kept for the span of `after` only. It resets under system load and
  when the setting changes, and grants nothing while on, but still notes waits and lets a keeping
  lapse. `Sampler` handles a clock step back.
- **History:**
  - Busy samples go every `SAMPLE` seconds; in memory they are pruned with `keep`, on disk by
    `at`.
  - The prune runs in 2,000-row slices and comes back at the next batch.
  - `LATER` columns are added inside the transaction.
  - A swapped unit gets two records, the first `lost`, as designed.
- **Defaults:** `budget`, `overdraft` (capped by the processors, also when a budget is given) and
  `TIMING` are sane for P = 1 to 64.
- **Threads:** the keeper looks and closes under one lock and catches `OSError`; nothing else is
  seen to escape it. `remove_tree` never raises. `Connections.close` flushes the outboxes (2 s)
  before it closes, so `gone` is written. The store's writer isolates a fault to one entry or one
  batch.
- **Not looked at:**
  - Drover's side of the swap (`Session.leave`, `arrived`).
  - `monitors.py`, `watch.py` and `answers.py` beyond their diffs.
  - `install.py`, `lanebase/posix.py`.
  - The real alias's start time (WK-5).
