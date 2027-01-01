# The dispatch rules as code: the simulator

Warden's sharing rules are code, and the reviewers' scenarios of drafts 5 and 6 are tests that
pass or fail.

## What it is

Standard library only:

| File | What it is |
|---|---|
| `python/warden/dispatch.py` (`sim/dispatch.py` imports it) | Warden's decisions and nothing else: sections 4.1 to 4.5 of [design-server.md](design-server.md) and the waiting rules of its section 5. It is told what happened (`hello`, `offer`, `done`, `void`, `withdraw`, `pause`) and asked to `dispatch(now)`; it answers with the messages Warden would send (`go`, `level`). It starts nothing and has no clock |
| `sim/world.py` | A caller for it: jobs made of numbers, a clock, a Drover of a few rules, and a ninja that behaves as [ninja-toy.md](ninja-toy.md) measured: one slot of its own, a token for each further edge, ended edges handled one at a time with a look at the semaphore after each (`LOOK`, 1 ms later) and at its start. Drover's side of a build is Drover's own `Builds` and `Jobserver` (`python/drover/builds.py`), with a semaphore made of numbers whose thread's tokens Drover reads `READ` (5 ms) later |
| `sim/test_scenarios.py` | The scenarios: those from the reviews, with the figures the reviews quote, and those added with later changes of `dispatch.py` |
| `sim/test_random.py` | Schedules made at random, with a driver of its own in place of `world.py`; what it checks is under "The random test" |

```
cd sim
python -m unittest test_scenarios
```

Beside them, `topics/barrage.py` shows what a long job gets while short ones keep coming
([long-jobs.md](long-jobs.md) section 6): a change of the order among jobs is tried on it too.

It runs in about ten seconds. Nothing in it starts a process, opens a pipe or touches a
project. `dispatch.py` has no notion of simulated time or of the world that calls it; Warden
is built round it. A new scenario is shown to fail on the old dispatcher before it is kept.

## The scenarios

Each asserts what the design promises for it. Every one also asserts that no more lanes were
ever in use than the budget and the overdraft. The first twenty, from the reviews:

| Scenario | From | What the review had | What the simulator shows |
|---|---|---|---|
| Two jobs of small units | | | 6 and 6 lanes within a second |
| A newcomer with long units beside a run of 0.05 s files | A3 | The newcomer at 12 of 12 within 0.1 s, the other at none for a minute | The newcomer at 6, with expected times known or not |
| A small job on a machine of twelve long units | T11 | By the letter, no lane ever | One lane over the budget, 5 s after it asked |
| A batch beside one serial job | T5 | The batch held to 6 lanes, 5 idle for 420 s | The batch at 11 |
| A build and a test run beside four serial jobs | T5 | 2 or 3 lanes against 6 | 4 and 4 of the 8 that are left |
| 48 units that share one resource, beside small units | R1 | Those units at 12 lanes within a second | 6 and 6; a targeted test starts within 0.5 s |
| Units of a project of long Python units under WSL that need `afd` and `petest-apart` | R2, T7 | The batch ends on its wait limit with no test at fault | It ends, at 770 s |
| A second job's Afd test beside that batch | T7 | 184 s behind one job's chain of stops | It waits for one holder |
| Two units that each stop what the other needs | R2 | Each stops the other for good | Both run, one after the other |
| Two wide units in two jobs | A1 | A deadlock at 6 and 6 lanes kept | Both run |
| A wide unit beside five long units | R3 | The machine stopped until a long unit ends | It does not fit; lanes are kept for 87 of 230 s, and the other jobs go on |
| A wide unit that needs what another unit holds for 600 s, beside a stream of 20 s units | DS-2 of the review of 0.21.2 | 31 % of the lanes free | 1 % free if the holder's time is known; if not, 4 % for a unit of 2 lanes and 14 % for one of 6 |
| Two wide units beside long units | T2 | The machine held without a break | Lanes are kept at most half the time |
| A wide unit beside a run of 0.05 s files | T1 | It waits for the queue to empty | It starts 5.5 s after it arrives |
| A tool with a width beside that run | R6, T1 | One lane for its whole run | Its share, 6 |
| A tool offered by a job that has 6 lanes | T6 | Its job at 12, the other at none | Its job stays at 6 |
| A job arriving beside a build at 12 lanes | R4 | It waits for the whole build | 6 and 6 within one edge's length |
| A build in a 20 s link beside a queue | R5 | A loop at the speed of the pipe | The build at 1 lane in the link, back at its share 3 s after it; about one `go` for each unit and token |
| A build of 5 s edges beside a queue | T3 | One lane for as long as the queue lasts | Its share, 6 |
| A paused build | R5 | It keeps all its tokens | One lane, and 12 again after |
| A build beside a wide unit | R3 | No yield: the wide unit waits for the build's end | The unit starts 6.7 s after it arrives |

**The tests were tested:** each of twelve rules was broken on purpose, and each break that can
happen in the code made the scenario it should fail.

## The random test

`test_random.py` runs 60 schedules in each of 22 mixes of features. After each pass it checks:

- **Safety:** no more lanes, places or `timing` lanes than there are, and no job above its width.
- **Nothing that could start waits beside free lanes** that are kept for nobody, and lanes are kept for
  no longer than a keeping lasts (DS-10 of the review of 0.21.2).
- **No job holds a resource for its run past a unit that waited for it first** and that only lanes
  keep from starting, one unit of each job (DS-10).
- **Units take turns for a resource:** a job takes it past an older request of another job, one that
  could have started, once at most until that job has had it, and not at all if it is a newer job.
  A wide unit that lanes were kept for, or that starts on lent ones, goes first.
- **A sated build keeps the one lane more** it was granted on asking again, while lanes are free.
- **What is granted is what runs:** the driver keeps its own account of each grant, with its lanes and since
  when, and of who has each resource, and the dispatcher's is the same.

In five of the mixes another Warden takes over now and then
([replace-under-jobs.md](replace-under-jobs.md)): a new dispatcher is told by each job, in any order,
what it declares and holds, while time passes and units end; nothing is granted until all are back.
The checks go on as before, but that who goes first is reckoned anew. Each of seven faults put in on
purpose makes it fail: a resource, a lane, the time run or a build's tokens not taken over rightly, a
shared hold taken as a place, a grant left out, and a Warden that grants before all are back.

At the end nothing more arrives, and every unit has to be granted and end within ten minutes. What a
job's ended units free is offered one pass after their `done`, as the real Drover does. With the
mend of DS-2, of DS-3, of the turns or of the sated build's lane taken out, it fails.

**What it does not see:** `ready` and `_fits` are the
dispatcher's own, so a unit that they wrongly hold back is seen only if it never starts.

## What is not in it

- **Processes.** There are no process starts, copies or slots beyond a limit on how many units
  a job has in hand; nothing is held for a process's life. So `wanted`, `unwanted`, `stuck`,
  the cycle check and `idle` are not tried.
- **The wait clock**, and everything of design-server section 8: a silent or a lost Warden,
  a Drover that dies. Of a Warden that is replaced there is what the dispatcher is told, and not the
  messages.
- **Messages in flight.** A message arrives the instant it is sent. No `go` crosses a
  `withdraw`.
- **The real Drover's gap between two messages.** The simulator's Drover offers in the same
  instant as it says `done` or `hello` (`sim/world.py`, `unit_done`, `_arrive`); the real one
  sends two messages, and Warden makes a pass between them. No other place has been looked for
  where Warden shares lanes between two messages of one Drover.
- **Real times.** Every duration is one the inventory or a review recorded for a unit running
  alone.
- **A real ninja.** Its model is what [ninja-toy.md](ninja-toy.md) measured, and no more.
- **Two builds in one job** in the world: the scenarios for them drive the dispatcher
  directly. A `sensitive` tool; a lowered budget.
- **Memory and disk.**

## What it does not settle

- **Whether the rules are the right ones.** It shows that they do what the text says in its
  cases. A wide unit beside long units still does not start; the design says so and the
  scenario asserts it.
- **The figures.** 5 s, 30 s, 2 s, 10 s, 60 s and 2 lanes are the designer's guesses. The
  simulator takes them as settings and could be used to try others.

## A job with a width of its own

Scenarios for `--width N` under Warden assert: the job keeps to N and the others have the rest; no
lane is set aside for it; it stops nobody's starts; a ninja build stays within it, and an even share
gives the others what it cannot use; a width over the budget is bounded by the budget; a unit that
the width holds back has no lanes kept, stops no resource and keeps no load out; the job's build, and
no other's, is asked for lanes for it; and the deadlock of a block (DI-8b) does not come. The random
test holds every job to its width, beside jobs that hold a resource for their run too.
