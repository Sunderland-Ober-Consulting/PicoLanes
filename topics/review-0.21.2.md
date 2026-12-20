# Critical review of Lookout, Warden and Drover at ae3e500 (after release 0.21.2)

**2026-12-18.** Five reviewers read the repository independently, each with one focus: the design
(DS, Fable), Warden's core (WC, Fable), Warden's other modules and lanebase (WP, Opus), Drover
(DR, Opus) and Lookout (LK, Opus). Nothing was edited or run
against Warden; their only probes were pure scripts on `warden.dispatch` and `lanebase`.
The reports, the brief they shared and the probes are in [review-0.21.2/](review-0.21.2/); the
probes' paths in the reports are those of the session's scratchpad. Line numbers are those of
`ae3e500`.

The severities below and the merge are the session's own proposal. The owner filed the review
and asked for DR-1 to be mended first (2026-12-18, "File the review, then mend DR-1").

**What is mended.** DR-1, in release 0.21.3: `_finish` in `drover/run.py` and `_exit` in
`sim/world.py` call `Builds.over` again. Its test,
`test_warden.Following.test_its_tokens_are_given_back_when_it_ends_for_the_units_after_it`,
fails on the code before: the four units after the build ran one at a time. WC-1, in release
0.21.4: `_forget` in `warden/server.py` frees a job's holds for its run, which `_end` did
alone; its test, `test_warden.Ports.test_a_job_refused_for_its_ports_leaves_free_what_its_header_held`,
fails on the code before ("one is held by t:many"). The reviewer's second half, picking the
ports before the holds, is not done: it would hold a waiting job's ports while it waits.
DS-2/WC-2, in 0.21.4 (the owner: "Both rules"): no lanes are kept for a wide unit while
the resource it waits for is expected to be held for more than `keep_for`, and lanes beyond
those kept are granted (`_held_for`, `_left` and `_step` in `warden/dispatch.py`). Four
scenarios, `test_DS2_...` in `sim/test_scenarios.py`, fail on the code before.
DS-3, in 0.21.4 (the owner: "One unit per job"): a unit held up for a resource since
before a later job asked to hold it for its run goes first, one of each job (`_goes_first` in
`warden/dispatch.py`). Three scenarios, `test_DS3_...`, fail on the code before. The reverse the
reviewer suspected, a shared hold kept out by a chain of units, is not looked at.
DS-1, in release 0.21.5: a run whose `hello` is refused, or lost before any answer, asks whether
its Warden is stopping or gone, and then looks for one anew, five times at most (`Session._went`,
and `_run` in `drover/run.py`). It ended with exit code 2, or with 3 where Warden had nothing
under it and had gone. `test_warden.StopsAsARunComes`: two of its three tests fail on the code
before, the third holds that a refusal by a Warden that stays is still one.
LK-5, in 0.21.5: `lookout/start.py` gives the build the `--pipe` it was given, as
`WARDEN_PIPE`; `test_lookout_start.py` fails on the code before.
WP-1, in part, in 0.21.5: Drover and `lanebase.ask` open Warden's pipe through
`lanebase.connect`, which lets the listener learn who asks and not act as them
(`test_warden.Impersonation`, which fails on the code before). Left as it is, the owner: "Accept
the risk": who may open Warden's pipe (its default descriptor, and remote clients, SE13 of the
review of 0.17.2), and that a client does not check whose process listens. The rest of WP-1,
after 0.24.2: the two shared services' `hold.py` open their brokers' pipes so too, with the
same two flags (`broker-hold-3`, `lease-v6-t4-4`; `test_shared_services.Impersonation`, which
fails on the code before).
WP-2, in 0.21.6: `ports.free` binds `[::]` too, for both families at once
(`test_warden.PortFree`, which fails on the code before). The reviewer's mend, `::1` and `::` with
`IPV6_V6ONLY` set, was tried and does not see a listener for both families, Node's default; and
it would have found no port free on a machine without IPv6.
WP-7, in 0.21.7: an exception in the threads of one connection ends that
connection alone, and one that cannot be taken does not stop the listening
(`test_warden.ConnectionFaults`, which fails on the code before). The pipe library raises
`AssertionError` too, where the reviewer named `TypeError`, `RuntimeError` and `MemoryError`; and an
`OSError` as a client was taken ended the listening without a word, which the reviewer did not
name. Left: no limit on a message's length, which would be one more limit of the contract's; and
the loop still closes a connection under its threads, so a handle's number given out again in
those few instructions could be written to.
WC-8, in 0.21.7, both halves. The loop makes its pass after 50 ms of
messages (`DRAIN`), and a connection has at most 8 messages waiting for the loop (`AHEAD`), the rest
in its own pipe; the reviewer's mend was the first alone, which leaves everyone else's messages behind
a flood. Measured on a trial Warden: the reviewer's `ping` does not starve it, from one client or four,
since the threads that read are slower than the loop; two clients that ask for the state do, when a
state takes 10 ms: no pass in 6 s before, one at least every 0.07 s after. The machine's Warden took
6 to 14 ms to answer one that day. And a fault in what only records or shows a job's coming, its
units' ends or its own end ends nothing, nor one in an answer about the past (`_note`, `_shown`):
the reviewer named those that ended Warden; at a `hello` or a `done` one ended the job. Left as it is:
`folders.later`, which is no record. Tests: `test_warden.Crash`, `test_warden.ConnectionFaults` and
`test_warden_clock.Faults`; five of them fail on the code before.
WC-3, its first half, in 0.21.8 (the owner: "Yes, wait"): a unit with a backstop
is lent no lane above the budget (`Warden._lent`; [backstop.md](backstop.md) section 2, with what
Warden's history showed). It was no breach: section 6e of the job file's text said that such a unit
may start two lanes early, which the reviewer did not say. The second half is left as it is: a
one-lane `sensitive` unit may start on a lent lane, and `spec/README.md` says so now. Scenarios
`test_WC3_...` in `sim/test_scenarios.py` and two mixes in `sim/test_random.py`.
WC-4, in 0.21.9: when a unit is put on offer, Warden forgets what was said of a build of that
name, and to it (`Warden.begins`; [build-wants.md](build-wants.md) section 4). The review proposed to
forget at a token offered `with` its unit, as only a ninja build's are; a process that `follows` had
the fault too. The case it left to settle was run: under a Warden of budget 8, the second try of a
stand-in for ninja had four lanes of the eight, and has all eight. Tests:
`test_warden_clock.TriedAgain` and one in `test_warden.Builds`; all five fail on the code before.
WP-5, in 0.21.10: a fault in writing one entry of the history, of whatever
kind, leaves out that entry alone; only the file's own trouble, or a fault that ended the
transaction, is the batch's (`Store._batch` in `warden/store.py`). What is left out is counted in
the state (`left_out`, in `store`) and said by `drover status`, and a fault is in the log with its
traceback, once for each kind of entry, and then counted (`Store._fault`). Left: an entry that
fails part of the way keeps what it had written, as before; what goes because more than
100,000 entries wait is not counted; and Lookout does not show the count. Tests: three new ones
in `test_warden.Stored`, which fail on the code before.
WP-6, in 0.21.10: a history that cannot be opened as Warden starts is read by
the store's thread when it first can be, and the loop goes on from its job numbers, times and last
two hours, as older than its own (`Server._carry_on`). The review's other mend, some more tries at the
start, would keep every client waiting and miss a longer trouble. Left: jobs that came in between
keep their numbers from J-1, and were sent no expected times. Tests: one in `test_warden.Stored` with
a file that is locked, which fails on the code before, and `test_warden_clock.CarriesOn`.
WP-3, in 0.21.11: a temporary root that cannot be made or read is said in the
log with its own words, and Warden runs and tries it again for each job (`Folders.make`). The review
said that a job whose folder cannot be made is handled already; its connection was cut, and its run
said only "Warden was lost before the job began". It is refused with the reason now, exit code 2.
Two tests beside `test_a_fresh_warden_empties_its_root_but_for_what_is_in_use` in `test_warden.py`
fail on the code before. Left: without a settings file the log stands beside the root, so that
a trial's Warden whose `--temp` is on a drive that is not there still cannot start.
WP-4 is no fault, and nothing is changed for it. Drover makes a service's program a full path before
Warden is asked for it (`jobfile._services`, in every release since 0.2.0), and Warden asks the
install manager's alias for its interpreter only for a bare name: so no job's service makes it do
so on its loop. For the same reason the documents the reviewer took for stale are right: the alias
itself is started, as the services' logs show, and what its interpreter starts leaves every job (a
probe and a test under a Warden of its own, 2026-12-19). The two shared services hold their own
children.
DR-2, in 0.21.11, as found: when one copy exits before `listed`, the
others are asked to leave, or are ended, before their units are put back (`Run._end_process`), so
that what those held stays held until a copy that leaves is over; and the temporary folder of a unit
cut short goes once its copy is over (`Run._clear`), where it went while the unit ran. A process
that fails to list is one error, and not two. Tests: two new ones in `test_drover.Run` and a line
more in `test_leave_a_unit_at_its_limit_is_told_and_the_program_cleans_up`; all three fail on the
code before. Left: such a process stands in `not_started` though units of it ran.
DR-7, in 0.21.11, as found: a unit named to a copy that has closed its
standard input is put back at once, its try not counted, and is `error` only the second time
(`Run._left_already`). The copy is let exit, and is ended 10 s (`EXIT_WALL`) after the close, or
after its last unit's end; before, the loop stood still for 2 s, the copy was then ended in the middle
of its work, and the unit was `error`. One that then exits with another code than 0 is an error of
the process, as droverish.md section 4 says, and no longer of the unit. Three new tests in
`test_drover.Run` fail on the code before.
DR-6, in 0.21.12, as found, both halves, and measured
(2026-12-19): a short `wsl.exe` took 116 to 143 ms with 5 lanes in use, and `Copy.end` 159 to 234 ms,
though the process had exited 1.2 to 1.5 ms after its job object was ended. A unit's folder inside
WSL is made in a thread now, and the unit is named once it is there (`Run._made_temp`); `taskkill` is
started only for a process whose job object is not there or could not be ended, and the loop waits for
neither, since on a full machine a process took over 0.25 s to go. It is no loss: what
an interpreter of the install manager's alias starts leaves the job, and `taskkill`, its parent gone,
did not reach it before either (3 of 3), where `taskkill` with no job object ended first does. Two older
tests held the end by `_kill`, and hold it by `Copy.end` now; one of them had shown nothing since the
job object came first. Of four new tests in `test_drover.Run` two fail on the code before; the others hold the new path: the
folder's time is not the unit's, and a copy that exits before its unit is named. Left: the removal
of a folder inside WSL is still started on the loop, and not waited for.
DR-5, in 0.21.12, as found, and the second scenario heavier than the first. CPU time of
Drover's loop for 4,000 empty units in four copies, under a Warden of its own with a budget of 4
(2026-12-19), before and after: units alone 2.8 and 2.5 s; with a plain process `after` them 5.0 to
7.3 s and 2.7 s; with a last unit 16.2 s and 2.4 s (18.6 and 3.7 s of wall). Each process counts its
units that are not final, and each namespace those its `"all"` units wait for; which of a process's
units did not pass is looked for once it is done. Two tests in `test_drover.Run` count the looks and
fail on the code before. The chains between two
large processes, left then, go through one joint since release 0.24.1 (`Runner._chains`).
DR-3, in 0.21.12: the owner took the reviewer's side ("Let them finish"). As it was, of 12
units in three copies, 4 passed and 8 were not run when the third copy failed at its start. A further
copy that fails is an error of the job and costs no unit (`Run._no_list`); one that prints no list in
120 s is taken the same. With it: a further copy that cannot be started at all was tried again in
every pass, and so was, without a word, one for units that remained. Four tests in `test_drover.Run`,
of which three fail on the code before; DR-2's test ends its process by a version not spoken, the one
way left in which a process ends with units in flight in a healthy copy.
DR-4, in 0.21.13, as found. A unit's folder and its CPU time go by the process that
runs it (`Unit.by`); the units of a process that is over early wait while another running process
of the namespace has listed them, or has yet to list (`Run._lose`). Three tests in
`test_drover.Run`, with a stand-in for WSL, of which two fail on the code before. Not checked:
whether any project's job file shares a namespace between processes.
WC-5, in 0.21.13, as found, in all three parts. A job whose connection is gone is taken
out of every wait at once (`dispatch.Warden.lost`), by the rules' own pause, which nothing had used;
what it was granted it keeps until its process has exited. Three tests in
`test_warden_clock.Grace`, each failing on the code before, and two mixes of `sim/test_random.py`
with lost jobs: with the old rule 12 of 780 schedules had units that waited for ever, and with the new none.
WC-6, in 0.21.14, as found, and forced in a test: after a `bye`, a `done` or a lost job whose
process has exited. A job's first try at what it holds for its run is left to Warden's pass, the
review's second way. Its first, a request in the way of every younger one for the same name, would
keep a resource idle for a job that waits for another one too. Of three tests in
`test_warden_clock.Admitted` two fail on the code before; the third holds that difference.
WC-7, in 0.21.14, as found: in the pass between one unit's `done` and the next one's offer
nothing holds the load. The spinners rest there, and are ended when nothing has held it for 10 s
(`Server._spin`). What it cost, measured outside Warden on a machine with lanes free: 35 ms to start
17 and 65 ms to end them, against under 1 ms for 17 words; on a full machine it was not measured.
Left on the loop: the first start of a load, and the end 10 s after the last. Two tests in
`test_warden_clock.Busywork`, both of which fail on the code before.
DS-4, in 0.21.15, as found: the wait for a Warden that is stopping counts toward the job's
wait limit, ends at a `stop` line, and is said again after a minute with the jobs it waits for
(`drover/arrive.py`). With it, a fault the review did not name: the wait ended only when a look,
every 0.5 s, found nobody on the pipe, so a run that missed the moment between the old Warden and
the next one, started by another run, waited for that one to go. It goes by the process at the
pipe's other end now. And a job file with mistakes is refused before the wait. Four tests in
`test_warden.StopsAsARunComes`, all of which fail on the code before, and one in
`test_drover_clock.WaitLimit`. And a `stop` line that
came while a job waited to begin, for Warden's `welcome` or, alone, for what its header needs, was read
only once it had begun: it ends the wait now (`Runner.stopped_before`), with a test for each wait in
`test_warden.StopThroughWarden` and `test_drover.Run` that fails on the code before.
DS-5, in 0.21.15, as found: a run that had no answer to its first question within 5 s went
on as if Warden had said nothing of itself. It waits now as for a silent Warden in the job: a line
after 10 s, exit code 3 after 5 minutes, and a `stop` line ends it (`Arrival.ask`). The question is
not asked again, as the review proposed: the answer comes on the same connection, however late. The
answer to `drain` is waited for in the same way. Three tests in `test_warden.Silence`; the one of a
late answer fails on the code before, and the two of the wait's end pass there too, since the old
run ended so a step later, waiting for `welcome`. With it, `drover status`, its `--past` and its
`--watch` said of a Warden that had not answered that none is listening; they tell the two apart now.
Five tests in `test_warden.Silence`, all of which fail on the code before.
Lookout's findings, after release 0.22.1 (the owner, 2026-12-20, "Lookout's findings"; LK-3: "let's make the
window top react the same as the window bottom"). LK-1, as found: two dots stay free on an edge with a bar
that hides itself (`leave_hidden_bars` in `lookout/window.c`); tried with a bar of the session's own at the
right edge, not with the taskbar. LK-2, by the reviewer's second way: while a kept place is taken, a change
of DPI does not scale it, and the DPI is kept beside it. Tried by a place kept at another DPI, which is
scaled once and then stays; **not tried on two screens of different DPI,** so whether the window did grow is
not known. LK-3 went against a choice of 2026-12-18, which the reviewer did not say, and the owner has replaced
it: measured by `WM_NCHITTEST` at 144 dpi, the top edge took 5 dots where the bottom took 11, and both take 11 now.
LK-4: UI Automation did find the three buttons, but with no place; no provider of Lookout's own was needed, an
answer to `WM_GETTITLEBARINFOEX` was, and each button can be pressed through it. Under High Contrast the
titlebar has the system's colours, which was not tried. LK-6: the titlebar's geometry is in `titlebar.c` and
tested at two DPIs, and the reader at each of the limits named, with every message cut short at every byte
under the address sanitizer. The reader refuses a number too large for a double; a finite one too large for an
`int` is still cast. The mutation fuzz of the review of 0.17.2 is not adopted. LK-7, by the reviewer's
second way: a colour is not kept for a job number above a million. The tests of LK-7 and of infinite numbers fail on
the code before. Of the nits, `measure` has room for the longest label; the other two are left.

## Verdict

Nothing is critical. The ready-unit index of 0.21.2 holds. The budget and overdraft arithmetic
survived 3,400 more random schedules. Lookout's parser and pipe code take hostile input safely.
What the reviewers found lies outside the fuzzer's reach: one regression in Drover since 0.18.4;
holds that are never freed on one path; and two dispatch rules that leave lanes idle or let a
newer job overtake an older one. Both of those dispatch rules work against the owner's goal.

## Checked by the session

| Id | Severity | Finding | How checked |
|---|---|---|---|
| DR-1 | major | Since 0.18.4 (fd42dab), a build's tokens are not given back and its standing offers are not withdrawn when its unit ends. The deletion of `_ledger -= self.builds.over(u.js)` took away the only call to `Builds.over`. `run.py:603` now only calls `builds.remove`. The lanes stay granted until the job ends, and a later `go` for a standing offer takes yet another lane. The simulator lost the same call. | Read the diff; `Builds.over` has no caller; the only other `js.close` calls are at the job's end and in `_not_started` |
| DS-2 = WC-2 | major | A wide unit gets lanes kept while it waits for a resource that a long unit holds. Once those lanes are free, `_step` returns False and nothing is granted to anyone (`dispatch.py:1043-1044`). This repeats as 30 s of keeping and 30 s of bar for as long as the holder runs. Found by two reviewers independently. Pushback on "A: keep for both" (DI-4). | Read the code; ran DS's probe: 143 units against 220, 1,540 free lane-seconds in 400 s |
| DS-3 | major | A later job's exclusive header hold (`needs` in its header) overtakes an older unit that waits for the same resource, every time. `_admit_out` looks at neither turns nor `held_up`, and admission runs before dispatch in each tick (`server.py:1547-1555`). This goes against `spec/job-file.md` section 6. | Read the code; ran the probe: A2 to A5 were admitted while B's unit waited from t = 1 |
| WC-1 | major | A job refused for its `ports` after its header holds were granted keeps those holds until Warden restarts: `_forget` frees no `Hold`, only `_end` does (`server.py:1110-1126`, `1394-1423`). If `system-load` is among them, the spinners never stop. | Read the code |
| DS-1 | major | A run that sends `watch once` before another run's `drain`, and `hello` after it, is refused with exit 2 instead of waiting (`run.py:2249-2257`, `server.py:936-947`). | Read the code: the run breaks out with its link and later says `hello` on it |
| LK-5 | minor; a trap for this repo's rules | `bin\lookout.cmd --pipe TRIAL` builds Lookout with this checkout's Drover on the **usual** pipe: `start.py` never sets `WARDEN_PIPE`. CLAUDE.md forbids exactly that. | Read `start.py` and `lookout.cmd` |
| WP-1 | minor, security | Drover and `lanebase.ask` open the pipe through `multiprocessing.Client`, which sets no SQOS flags, so Warden can be impersonated. Lookout sets them (`pipe.c:45`). Another account can claim the pipe name first. | Read the code |

## The agents' word, not checked by the session

- **Warden's core:** WC-3, a `sensitive` unit started on the overdraft (checked since, and mended for a backstop). WC-4, `sated` and the other words stored by build name, which are never cleared (checked since, and mended). WC-5, a job that lost its connection keeps its block and admission through its grace period (checked since, and mended). WC-6, a header hold overtaking at `_hello` (checked since, and mended). WC-7, the spinners restarted between unit-level `system-load` units (checked since, and mended). WC-8, a client sending `ping` in a tight loop starving the tick (checked since, and mended; not with `ping`).
- **Drover:** DR-2, units put back, and their folders removed, before the copy leaves (checked since, and mended). DR-3, pushback on "Follow the spec": a later copy that exits before `listed` fails healthy units (checked since, and mended). DR-4, the temp folder's host in a namespace that spans Windows and WSL (checked since, and mended). DR-5, `after` that names a large process, or `after: all`, costs O(N²) (checked since, and mended). DR-6, the loop blocks while `wsl.exe` starts and on `taskkill` (checked since, and mended). DR-7, a 2 s block, then an `error` for a unit that was never sent (checked since, and mended).
- **Warden's other modules:** WP-2, a port judged free on IPv4 only (checked since, and mended). WP-3, a temp-root error blamed on "another Warden" (checked since, and mended). WP-4, a 60 s `subprocess.run` on the loop; STATUS's line on services leaving their job object may be stale (checked since: neither is so). WP-5, a store batch dropped silently (checked since, and mended). WP-6, an unopenable history means job numbering starts again at J-1 (checked since, and mended). WP-7, a fault in a connection thread calls `os._exit(1)` (checked since, and mended).
- **The design:** DS-4, an unbounded wait for a stopping Warden (checked since, and mended). DS-5, an answer to `watch once` slower than 5 s skips the replacement check (checked since, and mended). DS-7, the cost of `--width` blocks (taken up since: at most N lanes, `width-cap.md`). DS-10, a simulator that checks draining but not liveness (taken up since: `dispatch-sim.md`, "The random test"; the three ways it found in which a unit was overtaken without end are mended). DS-11, protocol versioning (taken up since: `design-protocol.md`, "How it changes"; checked field by field, nothing a job file can say needs a Warden newer than 0.20, so no refusal was built; the floor is raised to 0.21.13, and five members of `welcome` are gone). DS-9, the time of offer missing from the history (taken up since: `history-store.md` section 9). DS-6, design pushback: operational weight (its cheap half taken up since: the word that names a release covers installing it, and no project is told of a release that is Warden's alone, `releasing.md`; a Warden that can be replaced under jobs is designed and being built, `replace-under-jobs.md`). DS-8, design pushback: freezing `timing` and system load (closed by the owner, 2026-12-20: both stay as they are, system load having come into use since).
- **Lookout** (all checked since, and mended): LK-1, auto-hide taskbar. LK-2, a window that grows on a monitor whose DPI differs from the primary. LK-3, a thin top resize band. LK-4, the caption buttons have no accessibility. LK-6, untested limits of the JSON reader. LK-7, a huge job id allocates about 2 GB.

## A proposed order

1. DR-1 (a regression that leaks lanes in every job with a build).
2. WC-1 (holds leak until restart).
3. DS-2/WC-2 and DS-3 together: both are dispatch rules. Each needs the owner's word, since DS-2
   narrows a decision, and each needs a scenario in `sim/test_scenarios.py` that fails on the
   current code (the probes are ready).
4. DS-1, LK-5, WP-1.
5. The rest, and DS-10's liveness properties for the simulator, which would have caught DS-2
   and DS-3.
