# The dispatch rules as code: the simulator (2026-11-29)

The owner's word: "Fix, then simulate". Draft 6 of the design had been reviewed twice on paper
([cdr6-review.md](cdr6-review.md), [cdr6-review-2.md](cdr6-review-2.md)). Each review found about
eight faults where two rules met, and the second found faults in the fixes for the first. The rules
are now also code, and the reviewers' scenarios are tests that pass or fail.

## What it is

Three files in `sim/`, standard library only, about 1,000 lines:

| File | What it is |
|---|---|
| `python/warden/dispatch.py` (moved from `sim/` on 2026-11-30; `sim/dispatch.py` imports it) | Warden's decisions and nothing else: sections 4.1 to 4.5 of [design-server.md](design-server.md) and the waiting rules of its section 5. It is told what happened (`hello`, `offer`, `done`, `void`, `withdraw`, `pause`) and asked to `dispatch(now)`; it answers with the messages Warden would send (`go`, `level`). It starts nothing and has no clock |
| `sim/world.py` | A caller for it: jobs made of numbers, a clock, a Drover of a few rules, and a ninja that behaves as [ninja-toy.md](ninja-toy.md) measured: one slot of its own, a token for each further edge, a look at the semaphore only at its start and when an edge ends |
| `sim/test_scenarios.py` | Twenty scenarios from the reviews, with the figures the reviews quote |

```
cd sim
python -m unittest test_scenarios
```

It runs in about four seconds. Nothing in it starts a process, opens a pipe or touches a project.

`dispatch.py` is written so that a prototype Warden could be built round it: it has no notion of
simulated time or of the world that calls it.

## The scenarios

Each asserts what the design promises for it. Every one also asserts that no more lanes were ever in
use than the budget and the overdraft.

| Scenario | From | What the review had | What the simulator shows |
|---|---|---|---|
| Two jobs of small units | | | 6 and 6 lanes within a second |
| A newcomer with long units beside a run of 0.05 s files | A3 | The newcomer at 12 of 12 within 0.1 s, the other at none for a minute | The newcomer at 6, with expected times known or not |
| A small job on a machine of twelve long units | T11 | By the letter, no lane ever | One lane over the budget, 5 s after it asked |
| A batch beside one serial job | T5 | The batch held to 6 lanes, 5 idle for 420 s | The batch at 11 |
| A build and a test run beside four serial jobs | T5 | 2 or 3 lanes against 6 | 4 and 4 of the 8 that are left |
| 48 units that share one resource, beside small units | R1 | Those units at 12 lanes within a second | 6 and 6; a targeted test starts within 0.5 s |
| wsl-project's units that need `afd` and `petest-apart` | R2, T7 | The batch ends on its wait limit with no test at fault | It ends, at 770 s |
| A second job's Afd test beside that batch | T7 | 184 s behind one job's chain of stops | It waits for one holder |
| Two units that each stop what the other needs | R2 | Each stops the other for good | Both run, one after the other |
| Two wide units in two jobs | A1 | A deadlock at 6 and 6 lanes kept | Both run |
| A wide unit beside five long units | R3 | The machine stopped until a long unit ends | It does not fit; lanes are kept for 87 of 230 s, and the other jobs go on |
| Two wide units beside long units | T2 | The machine held without a break | Lanes are kept at most half the time |
| A wide unit beside a run of 0.05 s files | T1 | It waits for the queue to empty | It starts 5.5 s after it arrives |
| A tool with a width beside that run | R6, T1 | One lane for its whole run | Its share, 6 |
| A tool offered by a job that has 6 lanes | T6 | Its job at 12, the other at none | Its job stays at 6 |
| A job arriving beside a build at 12 lanes | R4 | It waits for the whole build | 6 and 6 within one edge's length |
| A build in a 20 s link beside a queue | R5 | A loop at the speed of the pipe | The build at 1 lane in the link, back at its share 3 s after it; about one `go` for each unit and token |
| A build of 5 s edges beside a queue | T3 | One lane for as long as the queue lasts | Its share, 6 |
| A paused build | R5 | It keeps all its tokens | One lane, and 12 again after |
| A build beside a wide unit | R3 | No yield: the wide unit waits for the build's end | The unit starts 6.7 s after it arrives |

**The tests were tested.** Twelve rules were each broken on purpose and the scenarios run again. Eleven
breaks made a scenario fail, each the one it should. The twelfth, letting step 2 serve any unit that
names a resource, cannot happen in the code as it is built: the step looks only at a resource with a
place free and no shared holder. The first set of tests did not pass this check: four of them passed
whatever the rule, because their units all ended in the same instant, or the unit in question was never
offered. They were rewritten.

## What it showed that neither review had

Three faults in the rules as revised, each found by the first scenarios that ran:

1. **A running build was not counted among the jobs that can use more.** With every token granted, it
   had nothing on offer, so the even share was computed without it and its level fell to nothing the
   moment another job arrived.
2. **The order for unused tokens was sent at every pass**: 857 times in 20 s. It is now a state that
   is said when it changes, in the same message as the level.
3. **Tokens granted as a link began lay unseen for its length.** Drover offered more tokens whenever
   the ones out were in use, and offers made at the last edges of a phase were granted after ninja's
   last look. Drover now withdraws its token offers at a status line that shows a token unused.

And one in how tokens come back after a link: one token for each status line took 11 edges to regain
11 lanes. Offers now follow use: as many again as are in use, and one.

## What is not in it

- **Processes.** There are no process starts, copies or slots beyond a limit on how many units a job
  has in hand; nothing is held for a process's life. So `wanted`, `unwanted`, `stuck`, the cycle check
  and `idle` are not tried.
- **The wait clock**, and everything of section 8: a silent or restarted Warden, a Drover that dies.
- **Messages in flight.** A message arrives the instant it is sent. No `go` crosses a `withdraw`.
- **Real times.** Every duration is one the inventory or a review recorded for a unit running alone.
  Nothing has been measured with suites running together.
- **A real ninja.** Its model is what [ninja-toy.md](ninja-toy.md) measured, and no more: whether
  ninja puts a token back between two edges is not known.
- **Two builds in one job, a `sensitive` tool, a lowered budget.**
- **Memory and disk.**

## What it does not settle

- **Whether the rules are the right ones.** It shows that they do what the text says in twenty cases,
  and that the faults the reviews found are gone in those cases. A wide unit beside long units still
  does not start; the design says so and the scenario asserts it.
- **The figures.** 5 s, 30 s, 2 s, 10 s, 60 s and 2 lanes are the designer's guesses. The simulator
  takes them as settings and could be used to try others.

## A job of fixed width (2026-12-02)

Five scenarios were added for `--width N` under Warden (`warden-slice.md`, "A fault pinned on one
job, and a job of fixed width"); there are 25 now. They assert: a block is granted within half a
second beside small units, and the other job has the rest; an idle block still counts whole; a
block beside long units waits for them and nothing else starts meanwhile; two blocks that do not
fit run one after the other, never over the budget; a ninja build of fixed width stays inside
its block. They are the session's own, not a reviewer's.
