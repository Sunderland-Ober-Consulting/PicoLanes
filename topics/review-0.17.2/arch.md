# AR: the design as a whole, Lanes 0.17.2

## Verdict

The core is right: one server that says go, one runner per job, a contract between, a pure dispatcher run
by a simulator too. It has cut wsl-project's batch from about 58 to 10-12 min (warden-slice.md) and this
repository's tests from 530 to 52 s. It does not yet solve the owner's stated problem: the heaviest
consumers (ide-project, the docs build, win32-project) are outside it, and nothing measures whether the machine
stays usable. Effort since 0.8 went to refinements; the newest (timing, system load) were put into the
resource model as fake places and interact wrongly with stops.

## Does it solve the problem?

- Suites fast: yes where ported. wsl-project is ported, vitest-project and tblaunch in part.
- Usable machine: unproven. 12 lanes is all 8 cores; below-normal priority protects foreground CPU only.
  No topic holds a measure of responsiveness. Memory and disk are unbudgeted (known, underrated).
- Real use. 1,849 job files parsed (copies in worktrees and scratch included) under vitest-project, vitest-project-8051,
  wsl-project and its worktrees, ide-project, win32-project, page. Files naming each field:
  width 650, copies 574, sensitive 447, follows 117, holds 36, backstop 26, services 25, tool 21, uses 6,
  system-load 6, priority 0, a unit/defaults `expect` 0 (Droverish lists were only grepped, none found).
  Files with two builds (ninja or follows) in one job: 0.

## Interaction matrix (what dispatch.py, server.py and run.py do)

ok = defined and sound; K = known gap; numbers = findings below.

| | timing | system load | backstop | sensitive | block | svc start | svc wait | wide/keep | tokens/follows | cycle |
|---|---|---|---|---|---|---|---|---|---|---|
| several/place stops | AR-1 | AR-2 | ok | ok | ignores turn, approved | ok | ok | ok | - | AR-2 hides one |
| timing | 4 lanes, shared | excluded, AR-2 | idle lanes not counted | implied | counted machine-wide | overshoots beside it AR-6 | ok | passed over, ok | refused | ok |
| system load | | shared | raised lanes fill round it AR-6 | no protection AR-6 | refused above usual budget | 20 of 18 K | ok | overdraft 0 ok | untried K | life holds only |
| backstop | | | | no link | ok | overshoots AR-6 | ok | takes the overdraft itself K | refused | - |
| overdraft | none | none | taken | none lent, but taken AR-6 | ok | none above | not used | used | - | - |
| budget lowered | - | - | waits | - | AR-3 freeze | - | can wait for ever | guarded | levels cut | - |
| block waiting | frozen | frozen | frozen | frozen | oldest first | frozen | frozen | frozen | levels to what is missing | lanes not seen |

The cycle check sees resources held for a run, not lanes held by a block, nor a stop that one waiter puts on
another. Those end at the wait limit, if the wait is not one the default limit spares.

## Findings

### AR-1 high, CONFIRMED (probe.py P1, probe2.py P1d)
dispatch.py:167-173, 429-433, 474-477. Every `timing` unit is silently given a second need, a place in
`system-load`. So one that names any resource is "a unit needing several resources": after 10 s it stops
*each*, system-load included. Sequence: H holds `afd` with no expected time; A's timing unit needs `afd`;
B has run timing work before and offers another. B's unit, which needs nothing, is never granted: 11
lanes free, no timing lane used, for as long as H runs (600 s in the probe). The same batch unit starts at
once. A's own later timing units are barred too. B is told it waits for "system-load", though nobody holds it,
and SPARED (run.py:59) leaves that out of the default wait limit. The comment at 170 ("so that no unit waits
for a place") is false. Nobody uses timing today, so nothing has bitten. Not if the holder's `expect` says
over 60 s remain, since the stop is then lifted; no project says `expect`.
Fix: make the exclusion a predicate in `ready`/`loaded`, not a resource place; drop the count change.

### AR-2 medium, CONFIRMED (P3, P3b)
dispatch.py:426 and 470-472. `_timing_first` exempts a timing unit that waits for another resource; the
general "a waiting place stops new shared grants" rule does not. While one job holds load, such a timing unit
bars every later *unit's* request for load, against job-file.md 6f and priority.md choice 8. A header's
request goes through (server.py:1190), so the two paths disagree although the comment there says they
are one rule. With J holding load and needing R, H holding R and needing load, T timing and needing R:
all stand with 18 lanes free and `cycle()` finds nothing. The existing scenario (test_scenarios:597) tests only load
that nobody holds. Same fix as AR-1.

### AR-3 medium, CONFIRMED (P2; `_reload` traced)
server.py:653-656, dispatch.py:370, 616, 625. A block's width is checked only at `hello`. If the budget is
lowered below a block that still waits (12 to 8, block 10), no job on the machine is granted a lane again:
an hour with 0 of 8 in use in the probe. All waits read as "lanes", which the default limit spares, so
nothing ends it. Wide units are guarded against exactly this (599-602). Rare, total. Fix: a block that cannot
fit the budget does not count in `_block_waits`.

### AR-4 medium, CONFIRMED by trace: display code can end every job
server.py:613-638 and 1515-1600. `_tick` runs dispatch and then lane numbering, the past record, batches
and expected times, all outside any guard. An exception there is CRASHED: Warden, services and every
job end. In `_end_grant` it costs the reporting job its connection. The owner's decision that an unpinnable fault
ends Warden (2026-12-04) came before this code, which by his rule decides nothing. Fix: one
boundary round the monitor part: log FAULT, switch monitoring off until restart. Half a day.

### AR-5 medium (design): adoption is behind mechanism
The largest uncontrolled loads are still not seen by Warden, so "12 in use" is not true of the machine.
Between 0.11.7 and 0.17.2 python/, lookout/ and spec/ gained 8,700 lines; no further project came in. Known individually;
I report the order of work. There is a cheap middle step, tested here: an affinity mask on a job object. A
Node process in a 12-processor mask reports availableParallelism() 12 with no change to it, and the mask can be
changed while it runs. Drover already puts itself in a job (run.py:2912). So "wrapped, confined to N
processors" would take in the docs build at once. It does not change os.cpu_count in Python, `os.cpus()`
in Node, or GetSystemInfo: such tools start as many processes, but use N processors.

### AR-6 medium (design): three half-answers to "measure this undisturbed"
`sensitive` stops lending but the unit itself may start on lent lanes (14 of 12, P6); `backstop` is refilled
when load raises the budget and overrun by a `start` service; `timing` excludes load but not the service
(16 of 12 beside a timing unit with a backstop, P4). Each exception is documented alone; a user must combine
three fields and still does not get what they say. Better: one request, `quiet` (idle lanes n, priority),
with one meaning: no load, no lent lanes, no service overshoot while it runs, and it starts only within the
budget. Keep the old fields as spellings of it. Cost: a version of the text, some 60 lines in the dispatcher.
Service overshoot then waits, which changes an owner's decision for that case.

### AR-7 medium (simplify): the even share between one job's builds has no user
run.py `_even`, `_dips`, `_yields`, `_look`, `_lies`, `_hungry`, `_idle_lanes`, `_lanes_of`, `_home` (about 150
lines), the timers they need, plus dispatch.py `_cut`, `cap` and the two-phase `_tokens`. Releases
0.9.5-0.9.7, 0.11.1 and part of 0.11.2 went on it. It began as a trial of stand-ins (c39b34c), and no job file here
has two builds. The same decision is made in both programs, by different rules: Warden cuts from the
largest, Drover hands over one lane each half second. State per build: owed, even, want, level, sparing, lying, lies,
probed, dip, slack, hungry, pending. Against the owner's decisions of 2026-12-06 and 12-08. Remove it, or at
least freeze it; if a user comes, let Warden alone decide (a token offer per build already names its build), with Drover
reporting only "uses all it has / does not".

### AR-8 medium (factoring): a second dispatcher in Drover for runs alone
run.py `_dispatch`, `_lanes`, `_would_start`, `_share`, `_timing_bars`, `_can_take`, `_take`, `_bear`,
drover/services.py. Each feature (timing, backstop, service lanes, first tokens, even share) was built twice,
for a mode "no routine run shall use", with its own semantics (a count becomes 1, shared becomes exclusive, load is nothing).
Cut: for --alone, run `dispatch.Warden` in process behind the same Link interface. The separation
"neither package imports the other" is already nominal: Drover needs `warden` beside it to start one.
Cost 2-4 days; the gain is one semantics and one path through Drover.

### AR-9 medium: which Warden, from where
(a) server.py:354-360: a background Warden runs from, and has as its current folder, whichever checkout first found
none: a project's submodule or worktree, or bootstrap/<tag>. Windows then refuses to remove that worktree,
and moving its pin changes the files under the live server; spin.py is started from there by path, later.
Fix: copy the package to %LOCALAPPDATA%\Lanes\warden\<release> (tbbroker's holder does just that) and run
there. PLAUSIBLE: traced, not tried. The session cannot write there directly; the WMI-started side can.
(b) Compatibility is a flag a feature (`first_tokens`, `service_lanes`, `system_load`, `units`, `timing`, a
release test for shared needs, nothing for backstop) and a policy each: refuse, warn, or silence. Job files
already state the version of the newest field they use. One rule would do: Warden's `spec` older
than the job file's `version` means wait until it can be replaced, or refuse. The owner has said Drover
need not work under an older Warden (2026-12-04), so most of the flags can go.

### AR-10 low-medium: memory is cheap to guard and is not
One counted resource per tool cannot see the IDEs, WSL and browsers. Do not budget it; add a floor: no new
grant while available memory or commit is below a setting, shown as what a job waits for. One call, one day.
Disk filled once already (inventory, section 8): the same floor on the temp root's drive.

### AR-11 low: the design text
design-server.md is right on dispatch where I sampled it (4.2-4.5, 5, 5a, 8.2 match the code). It is wrong on
newer parts: the table and sections 3 and 10 say Lookout is "not built" and "no window", line 35 "No
history"; section 7's own note says otherwise; timing, backstop and the history are absent from 4. "Approved draft 7" so
describes neither the design nor the plan. Someone changing dispatch must read some 90,000 words (CLAUDE.md,
spec, design, decisions). Fix: fold what is true into one short as-is document per program, and delete the
unbuilt design into git, not mark it.

### AR-12 low: the dispatcher's use of expected time is dead in practice
`expect` drives the allowance charge, short units on kept lanes, and lifting a stop. No project says it. So
a kept lane is never lent: in P7 one wide unit beside long ones left 146 of 1,440 lane-seconds idle while
23 units waited. Warden has the figures in times.py and may only show them (owner, 2026-12-09, "for now").
Argue the decision again for these three uses, or delete them.

## Responsibilities

Right: Warden owns admission and what is shared; Drover owns processes and results. Blurred: fairness
within a job (AR-7); alone (AR-8); "what a job waits for", which Warden names in a string and Drover
matches against SPARED to run the wait clock, so a wrong name disables a limit (AR-1). Send a
field `counts: true/false` instead, decided by Warden. Warden also does more than one job: scheduler,
service manager, file remover, monitor, history. The store is properly off the loop; the rest shares its fate.

## Alternatives weighed

- CPU rate control on job objects, tried (cap.py, 3 spinners, 3 s): uncapped 7.5 CPU s, cap of one lane 3.6 s,
  of two 6.2 s (a machine in use, so rough). It works nested in the app's job. But the worst stall of a spinner went from 69 ms to 374 and
  716 ms, so it is for batch tools and not for tests with deadlines. Not a replacement for grants: it cannot
  stop a tool starting 16 processes.
- Affinity: better for confinement (AR-5). Two processors withheld from every Drover's job would
  protect the desktop from everything Lanes cannot count (pools, links, vitest's forks). Cost: up to that much
  throughput only when over 14 threads are busy; must be lifted under system load; not for WSL.
- Weights: need a common parent job; jobs in and out of the app cannot share one hierarchy. Rejected.
- One token primitive: the grant already is one. A backstop, a service's lanes and a block could be grants
  with no process, which would remove special cases from used/share/row numbering. Worth doing only if that file is
  opened for AR-6 anyway.
- OS-level only, no Warden: cannot shorten suites or share named resources. Rejected.

## Trust

One user, one machine: any session can drain Warden, start a command outside the app, or claim `timing`.
Accepted by the owner, and reasonable. The log should name the pid that asked for a stop.

## What I would do, in order

1. AR-1, AR-2, AR-3 with a scenario for each (a day). AR-4 (half a day).
2. Measure the goal: a normal-priority thread that records how late it wakes, by the minute, in the history
   (a day). Without it no later choice can be judged.
3. Affinity confinement and reserve (2 days), then wrap ide-project, the docs build and win32-project's build as one unit each: the
   owner's port sessions, hours each. Largest gain for the machine.
4. Install Warden by release, one version rule (AR-9; 2 days). Memory and disk floor (a day).
5. Freeze features. Remove the even share (a day). Run alone through dispatch.py (2-4 days).
6. `quiet` (2-3 days). Rewrite the design texts as they are (a day).

## Keep

dispatch.py pure and shared with the simulator; offer/go/done/void with numbers and one end for each grant;
a level as a state and not an order; freeing nothing until Drover's process is seen gone; the job object
round Drover; ready work queued in Drover; no resume after a crash; Warden as the parent of services and
the lease-holder pattern; the checker's strictness; the tests run by an earlier release.

## Not looked at

Lookout's C, node/, WSL paths, the store's schema, Droverish itself in depth, the tests' quality. No Warden
was run; the dispatcher findings are from driving dispatch.py as server.py does. design-protocol.md and
design-runner.md were read in part. Probes: probe.py, probe2.py, svc.py, cap.py, aff.py, aff2.py, use.py here.
