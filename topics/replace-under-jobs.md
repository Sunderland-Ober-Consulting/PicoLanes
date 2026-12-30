# Replacing Warden while jobs run

**A design, approved and built, in release 0.22.1** (section 7): a trial Warden can be replaced so, and
the machine's own once it is of that release or later. It is the larger half of DS-6
(`review-0.21.2/design.md`); the owner,
2026-12-19: "Start the design", and, with the four questions of section 8 answered, "Approve, start
step 1".

In short: a new Warden can take over from a running one, with the jobs and the services both kept.
The old Warden says who there is, each Drover says what it holds, and the services are handed
across by Windows handles. A Warden that crashes still ends its jobs.

## 1. What it would gain, by the record

The review calls this the cause of nearly all the operational weight. The history and Warden's log
(read 2026-12-19) bear out a part of that:

- **Most releases reach the machine soon.** A run replaces an older Warden that it finds idle. The
  last ones took, from the tag to the new Warden: 0.21.7 9 min, 0.21.11 25 min, 0.21.13 20 min,
  0.21.14 42 min. 0.22.0 took 1 min, with a restart at the owner's word.
- **The exception took 11 hours:** 0.21.12, tagged at 04:03, had to wait until 15:16 for a mutation
  run of a project of long Python units under WSL (710 min).
- **Such runs are more than half of the busy time.** In seven days there were eleven stretches of
  more than an hour with no idle moment. Four were of about 12 to 13 h, each with one mutation job all
  through it, and make 49 of the 86 h in which some job ran; the other seven were of 1 to 2 h, most of
  them of many jobs that overlapped. From a moment at which a job runs to the first idle one: median
  91 min, one in ten over 10 h. Nine of 2,598 jobs lasted more than an hour.
- **No stop has cost a job:** all 51 in the log since 2026-12-02 found none under Warden, and so did
  the one `--abort`. What is paid is the waiting.
- **Warden has not crashed** on the usual pipe in that time: the log has no `CRASHED`.

So the gain is: a mend of Warden's reaches the machine in seconds, also under a 12 h job; nobody is
asked to hold; and a restart stops being an event. The cheap half of DS-6 has taken a part of the
weight already. **What it does not do is remove the machinery at once,** as the review has it:
`--stop` stays, and so does the wait for a stopping Warden; replace-when-idle and the drain before it
stay for as long as a Drover that cannot move is among the pins.

## 2. Two ways to lose a Warden

| | Replaced on purpose | Crashed, or ended by `--abort` |
|---|---|---|
| The old Warden | is there to say who its jobs are, and to let go in order | is gone |
| Services | can be handed over (section 5) | die with it: their job objects close |
| What was under way on the pipes | is read to the end | is lost: a `go` or a `done` may be |
| What made it end | a newer release | a fault, which the same jobs may bring about again |
| In the log since 2026-12-02 | about 50 | none |

**The design covers the first only.** The second would need more: a list of jobs kept on disk, a way
for the Drovers to agree on who starts the next Warden, an answer for jobs with services, and a rule
against a fault that comes back. A pipe that breaks without a word before it means what it means now:
the units end, exit code 3. `--abort` therefore still ends everything.

## 3. Who knows what

What Warden has of a job comes from three places, and each is asked for its own.

| What | Who says it to the new Warden | Why |
|---|---|---|
| Which jobs there are: id, process and when it began, temporary folder; the last job number | the old Warden | The new one may grant nothing before it knows whom to wait for |
| Services: declaration, process, log, users, and the handles | the old Warden | They are its children |
| What the job declares: `needs`, `resources`, `services`, `width`, ports | its Drover, in `hello` as ever | It has the job file |
| What it holds: each grant with its lanes, resources, kind, and the time it has run | its Drover | It holds the processes. Warden's own form of this changes from release to release; the protocol's does not |
| Units listed, offers, `sated`, `stuck`, `stopping` | its Drover, by the messages there are | Said anew |
| Settings, expected times, the last two hours | the settings file and the history | As at any start |

The other way was to have the old Warden hand over its whole state. It knows it exactly, but then
`dispatch.py`'s insides become a format between releases, which every change of a rule would have to
keep. The list of jobs and services is small and says nothing of the rules.

**What is lost, and what that does:** the allowance a job has used, its turn for a resource, lanes
kept for a wide unit, how long a unit has been on offer. Who goes first is reckoned anew, once for
each replacement. A job keeps its age, so the oldest still comes first.

## 4. The exchange

`W1` is the Warden that runs, `W2` the one that takes over.

1. **W2 is started and loads,** from the newest installed release. It does not open the pipe, which
   W1 has; it connects to it and says `replace`.
2. **W1 says whether it can.** It answers `no`, with the reason, while a job is under it whose Drover
   has not said `"moves": true` in its `hello`, while a service is starting or stopping, while
   a job has lost its connection, since it cannot come back, and while `system-load` is held, since its
   busywork would pause under a test that relies on it. Then W2 leaves and nothing has changed.
3. **W1 stops granting,** and says `moving` to each job, the last thing it sends there. Every `go`
   before it has been read by then, since a pipe keeps its order.
4. **Each Drover** sends what it has queued, closes the connection and goes on: its units run, and
   none is started. W1 reads each connection to its end, so that no `done` is lost. A Drover that has
   not closed within 5 s is on the list all the same.
5. **W1 gives W2 the list** of jobs and services. W2 takes the services' handles and says `taken`.
   **Until then W1 can still go back:** if W2 fails or says nothing for 10 s, W1 lets the Drovers
   come back to it, by the same `hello` with `resume`.
6. **W1 closes its history, then its pipe, and exits,** ending no service and emptying no folder.
7. **W2 opens the pipe,** with the jobs of the list as expected. It leaves their temporary folders
   alone: today a Warden that starts renames aside every folder in which nothing is open.
8. **Each Drover connects again** and says `hello` with `resume`: its job's id, its age, and its
   open grants. W2 checks the id and the process against the list, takes the grants as given, also
   above the budget, as after a lowered budget, and answers `welcome`.
9. **W2 grants nothing until every expected job is back** or its process has gone. One that does not
   come within the grace (30 s), and 30 s at least whatever the grace is (`swap.COME`; the review
   of 0.29.0, WK-2), is ended, as a Drover whose connection is gone is now. A service's users are
   those on the list (WK-1): a job that waited to begin comes anew, under another id.

A job that waits for its `welcome` holds nothing: it says `hello` anew, and keeps its age. A monitor
sees its pipe close, and connects again, as Lookout does after any restart.

**How long nothing starts:** about 1.1 s with a copy of the machine's history, 61 MB: between two
Wardens started through WMI with three jobs of short units under them, three swaps in a row
(2026-12-19); the command took 1.7 s. With no history to read it was 0.1 s, and 0.3 to 0.5 s.
Running units notice nothing, and a build keeps the tokens it has.

**Built otherwise than written above** (`warden/swap.py`; in Drover `Session.leave`, `arrived`, `gone`),
which stands (the owner, 2026-12-19: "All four stand, with one tweak"):

- **W2 is at high priority, the highest below real time, from its start until it has every job** (the
  owner's tweak, the same day), and at normal from then on: the jobs can start nothing meanwhile, while
  their units keep every processor busy. Windows starts it so, before Python is loaded. A job that does
  not come back keeps it there for the grace, and 30 s at least. W1 is at normal priority throughout.
- **The command says that it is done once every job is back,** and how many there are.
- **W2 listens on the pipe beside W1, before it says `taken`,** and not once W1 has gone. So there is no
  moment without a Warden, in which a run would start a third. Whoever connects comes to either; what
  comes to W1 meanwhile waits there unanswered, and looks again when W1 goes, or is heard if it stays.
- **`taken` is answered by `gone`,** and W2 goes on only then. Without it W1 could go back just as W2 went
  on, and both would have the services. **Unless W1 has died** (since release 0.29.5; the review of
  0.29.0, WK-6, the owner, 2026-12-27: "Yes, handle on W1"): W2 holds a handle on W1's process from
  `given` on, and once it has taken the services, a link to W1 that ends with no `gone`, or a
  `taken` that cannot be sent, is weighed by it for up to 2 s (`swap.DIED`). W1 gone, its handles
  went with it and W2's are the services' last: W2 goes on with the jobs and services, and its log
  says that W1 died in the swap. W1 alive has gone back, and W2 refuses as before. Before, W2 let go
  in both cases, and a W1 that died there took every service and job with it. What ends W2 after
  `gone` is written to its log as a crash, as in its loop.
- **The list has the jobs that have begun.** One that waits to begin says `hello` anew with its age, and
  gets a new number.
- **W1 that goes back** forgets its jobs and has them come as they would to W2: one way for both. It closes no
  job's connection: the Drover does, once it has read `moving`. Up to release 0.23.0 W1 closed those still
  open, and a job was lost (exit code 3) if the other Warden went before `moving` was written.
- **In the history** a unit that ran across a swap has two records: the first ends with W1 (`lost`), the
  second with the unit, whose whole time its `done` says. Expected times go by that, and are right.
  **So does a unit that ends while the job is between Wardens** (since release 0.29.5; the review of
  0.29.0, DV-7, the owner, 2026-12-27: "Hold till welcome"): Drover holds its `done` from `moving`
  until the `welcome`, the grant among those the resume says and not in its `done` and `cpu`, and
  says it once welcomed. Before, it was said on the link that was left, or on one that met W1 once
  more, and only the `lost` record was kept.
- **A job whose last unit ends in a swap** waits for the `welcome` 5 s at most, once its processes are over, and says
  its `done` then (the review of 0.33.0, DV-5; `session.LAST_WORD`). Its own result does not hang on it.
- The times: 5 s for the Drovers to leave, 10 s for W2 to take, 60 s for a job to find the one that
  took over, after which it is lost (exit code 3).

## 5. Services go across

The review took this for the part that cannot be done without a holder of its own for each service.
**It can.** A service lives as long as a handle to its job object is open, and Windows copies a
handle from one process into another (`DuplicateHandle`). Tried 2026-12-19 with a process in a
`kill_on_close` job object and a pipe as its standard input, as `services.py` makes them. After
the job, the process and the pipe's end were copied and the first holder was ended:

- the service lived on;
- closing the copied end of the pipe asked it to leave, and it left;
- closing the last handle to the job object ended it.

So W2 has all that W1 had, and the rule that no service outlives its Warden still holds.

**Built** in `warden/services.py`: `give` says every
service as plain data, with the numbers of its handles; `take`, in the other process, copies them, all
or none; and `let_go` closes the first one's own, which ends nothing. Until then both have the services,
so whichever goes, the other has them. A service that came across is a `Taken` where one of Warden's own
is a `Popen`. Its hold-on time goes on where it was, its users are still its users, and its stop command
runs as before.

**Tried between two processes started through WMI,** as the machine's Warden is, each with a `Services` of
its own (`tests/fixtures/handservice.py`): the service outlived the one that started it, left when the
other closed its input, and ended with the other when that ended without a word. They were not whole
Wardens, which cannot speak of it before step 4.

**For step 4:** between `give` and `let_go` W1 must not look at its services (`tick`), or one whose hold-on
time ends just then is stopped under W2. `unsettled` names those that start or stop, for which W1 says
`no`.

## 6. What changes

- **The protocol,** by members and messages, with `proto-1` as it is: `moves` and `resume` in
  `hello`, `moving`, and `replace` with its answers. **Rule 9 changes** ("Do not reconnect and
  resume"): it stands for a pipe that breaks with no `moving` before it.
- **Drover** has a record of its open grants, `Session.held` (built): each as it was offered, with the
  lanes granted and the time of its `go`, from that `go` until its `done` or `void` is sent
  (`give_back`). Before it a grant was known by a unit's number in `Unit.grant`, by a build's tokens,
  and for a copy that is leaving only by a function called later, with `Unit.grant` empty while the
  lanes were still held. A build's first tokens end with its unit in it, as they do at Warden. The
  wait clock is to stand still during the exchange, as in Warden's silence.
- **Warden:** the list, the expected jobs, grants taken as given in `dispatch.py`, the services that
  came across, and a history in which a job goes on under another Warden.
- **The simulator:** an exchange at a random moment of a random schedule, checked for no lane or
  resource given twice and none lost (built). This is the test that matters most: what can go wrong
  here is an exclusive resource with two holders, which the project would see as a test that fails by
  chance.

**Found in building step 2, for step 4:**

- **Drover forgets that lanes were wanted of a build** (`Build.sparing`) when it comes to W2. W2 says it
  anew, and with the first word drops the build's offers that stand; Drover drops them only if it did
  not know, and else would wait for ever on offers that W2 no longer has.
- **The jobs come back in any order, and those that wait to begin are asked the oldest first,** so W2 sorts
  them by age once all are back.
- **`take` refuses nothing.** Two jobs that say they have one place both run, and forgetting one would let
  in a third. It returns the resource's name, for W2 to log (the owner, 2026-12-19: "Both stand").
- **A job that has lost its connection** before the exchange cannot come back, and W2 would grant nothing
  until its process has gone, 30 s at most. So W1 answers `no` while there is one ("Both stand").
- **Nothing in the job file.** `spec/README.md`, "Which Warden is running", and `spec/running.md` say
  when a Warden is replaced.

**When it begins to work:** only once every job under Warden has a Drover that can move. Until a
project's pin is at that release, W1 answers `no` while that project's job runs, and the idle
replacement goes on as now.

## 7. The order of building

All five steps are in release 0.22.1.

Each step is of use or is tested by itself, and the first three change nothing that anyone sees.

1. Drover's record of open grants, with `done` and `void` going by it. **Built:**
   every test of `test_warden.py` whose Drover runs in the test's process compares it, after each
   message and each pass, with an account worked out from the messages alone (`Account`).
2. Grants taken as given in `dispatch.py` (`Warden.take`, and `hold` for what a job has for its
   run), with the simulator's exchange. **Built.** `sim/test_random.py` has five mixes in which a Warden takes over at random moments
   ([dispatch-sim.md](dispatch-sim.md), "The random test").
3. Services that go across, and the trial of section 5 through WMI. **Built.**
4. The messages and the exchange, on a pipe that is named: a trial Warden, by a command,
   `bin\warden.cmd --pipe NAME --replace`. **Built.** Tried with units, resources,
   holds for a run, services, a ninja build, a W2 that goes or says nothing at each step, and a job that
   no Warden takes (`test_warden.Swaps`, `SwapBuilds`, `SwapCommand`; `test_warden_clock.Back`;
   `test_drover.Moves`). Not tried: a W2 of another release, on real jobs.
   **Tried by hand with WSL and the shared services** (2026-12-20, release 0.22.1, the owner's order; a
   trial Warden of budget 8, three swaps under two jobs and a fourth with the services in their hold-on
   time, 0.1 s without a Warden for the jobs each time): plain and Droverish units inside WSL with their
   Linux folders, and a resource one of them held; the real tbbroker on a pipe and desktop names of its
   own, with one lease over three swaps; `llvm-cache/hold.py` with the stand-in server of its tests.
   Both services left 12 s after their job, as declared. **Not tried: the real LLVM cache server,** whose
   pipe's name is in twinBASIC's DLL and so is one for the whole machine, and a compile in it (the owner, the same day: "Stand-in is enough").
5. The usual pipe, by the same command, `bin\warden.cmd --replace`. **Built:**
   - The newest installed takes over, whichever checkout gives the command. **With none installed it is
     refused:** elsewhere a start takes the checkout's code then, and here that would put work in hand
     under every project's jobs. It is refused too if the newest installed cannot take over.
   - It may be the release that runs already: nothing compares the two.
   - The settings are read anew from the file, but for `temp`.
   - Tried on the usual pipe of a user that the test makes up, with settings, a history and two
     releases of its own (`test_installed.Replaced`), and never on the machine's Warden. A Warden of
     release 0.22.0 on a pipe of its own refused, and ran on.

## 8. What the owner decided

1. **How far it goes: replaced on purpose only** (the owner, 2026-12-19: "Planned swaps only"). Chosen
   over a crash too, which needs what section 2 lists, and over not building it.
2. **Who starts an exchange: a command, first** (the owner, 2026-12-19: "Command first"). Any run that
   finds a Warden older than the newest installed may start one later, once the command has been used
   for some time; that is a word of its own.
3. **What the word that names a release covers:** not an exchange, which takes the owner's word each
   time, as a restart does. It was put so with question 2.
4. **With a job whose Drover cannot move, the command refuses,** names each such job, and changes
   nothing (the owner, 2026-12-19: "Refuse, name it"). Chosen over waiting for it to end, which can
   last 12 h, with the exchange then coming when nobody is looking.
