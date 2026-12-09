# A width that follows the lanes, for a process that is not ninja

Released in 0.9.0. **The contract is `spec/job-file.md` section 6c; where this file and that
differ, that is right.** Sections 1 to 10 are the draft the owner approved, cut to a line each;
section 11 says what was built, and the sections after it what was tried and added since. The
owner's choices are in `owner-decisions.md`.

## 1. What it is for

A plain process with a `width` has it chosen once, when it starts; this lets a tool that can
change its width while it runs follow the lanes, as a ninja build does through Drover's
jobserver.

## 2. The job file

The field `follows`, on a plain process with a `width` and no `tool`; version 0.9. As built:
section 11 and the spec.

## 3. The lines

`@drover {"width": n}` to the process, `@drover {"held": k, "width": n}` from it, and the rules
for the process (say `held` at the start, answer each `width`, say `held` when it changes, keep
within the width, a breach is a fault). As built: the spec, section 6c.

## 4. What Drover does

Widening by a token from Warden, narrowing when lanes are wanted, lanes given back at the
process's word. As built: section 11.

## 5. What Warden does

Nothing new: the process is one unit of `least` lanes and each further lane a token, shared
by `dispatch.py` as a ninja build's are.

## 6. What it does not do

Drover believes what the process says; it is not the vitest gate; a wrapper has to pass both
streams through, or the process keeps its least width. Measuring the tree's CPU use against
its width is not built.

## 7. What vitest-project would change (theirs, not checked)

vitest-project's allocator would take its number of slots from the `width` lines; that is vitest-project's to
build.

## 8. Open in this draft

Settled by the build: the names stand, and `follow()` in `node/drover.mjs` is the helper.

## 9. vitest-project's answer (2026-12-04, night)

vitest-project's answer to the draft is in git history; what it changed is section 10.

## 10. What the answer changes in the draft

Approved and built: "at once" has no bound; `held` counts lanes given to work; `follow()` is
in `node/drover.mjs`. A parked vitest fork's start is CPU that no lane counts.

## 11. As built

- **Where:** the checker (`jobfile.py`, `follows`); Drover (`run.py`, the class `Follower`,
  `_tell`, `_on_held`); `node/drover.mjs`, `follow()`; the spec, job-file.md section 6c.
- **Warden has no code for it.** The process is offered as one unit of `least` lanes and its
  other lanes as tokens, which `dispatch.py` shares.
- **The first width is always `least`.** The process is told wider at its first `held`. A
  unit's lanes are one grant that cannot be made smaller, so with the unit at `least` every
  other lane is a token that can come back. A process that never speaks keeps `least`.
- **One `width` line is unanswered at a time.** Drover sends the next only when the last is
  answered, so a `held` line that names the width told last answers it.
- **A malformed `held` line is a breach** (`held` or `width` not a whole number).
- **A process that closes its standard input** is told no further width and keeps what it has.
- **Offers under Warden:** at its first `held` the process is offered every lane up to `most`;
  when it holds less than it was told the offers are withdrawn; when it holds all it was told
  it is offered as many again. When Warden says lanes are wanted, what it was told and does
  not hold is asked back (but see section 21).
- **Tested:** `test_drover.py`, class `Follows` (no Warden); `test_warden.py`, class
  `Following` (under a Warden of the tests' own); `node/test`, one of them a real Node
  process under `drover run --alone`.
- **Not tried:** vitest-project's own allocator, which is theirs. Two that follow in one job, one
  beside a ninja build, and one inside WSL were tried: sections 12 and 15.

## 12. Tried: two that follow in one job, and one beside a ninja build

Without an even share, the build that could take lanes first had every one, and the other
stayed at its least width while the first lasted; an idle process could keep lanes it was told
and did not use. Tried on stand-ins, alone and under a trial Warden. Section 14 is the answer.

## 13. An even share between a job's builds: the draft

"Build" is what `run.py` calls one: a ninja build or a process that follows. Both have a part
that is their unit's (ninja's one slot, a follower's `least`) and tokens above it. The owner
chose: in Drover only, whole lanes, a ninja build as an equal, and the figures below. Section
14 is what was built and where it differs.

### 13.1 What it is to do

- Two builds of one job that run at once and can both use more end up within one lane of each
  other, whoever came first.
- A build that can use no more gives what it does not use to one of the same job that can.
- Nothing changes for a job with one build, for the job's own units (which still come first),
  or between jobs.

### 13.2 Where: in Drover only (recommended)

In Drover only (`run.py`): alone in `_share`, under Warden by asking the larger build for a
token, which goes back to Warden as `done` while the hungry build's offer stands. The even
share between a job's builds in Warden came later, in section 20.

### 13.3 Which build is hungry, and which can use no more

As built, in section 14.

### 13.4 The rule

Counted in whole lanes: the unit's part and the tokens together.

1. **What is not used goes first.** While a build of the job is hungry and no lane is free for
   it, each other build gives back what it can use no more of (as built, but for one lane:
   section 14, point 1).
2. **Then the larger gives.** While a build is hungry, no lane is free for it, and the job's
   largest build has two lanes or more above it, the largest is asked for one token.
3. **The larger does not take it back.** A build that has two lanes or more above a hungry one
   is offered no token, and under Warden makes no offer.
4. **A difference of one is left,** so two builds do not pass a lane to and fro.
5. **"No lane is free"** is said after the hungry build has gone without for `QUIET` (0.5 s).

### 13.5 What it costs, and what it does not do

- **A token moves only as fast as its holder lets go:** a process that follows at its own
  word, ninja at an edge's end. Two builds that start together are uneven for the first
  seconds, then even out.
- **A ninja build still has every first token,** put before ninja starts.
- **Even is not best:** nothing weighs builds.
- **It can lose the job a lane under Warden,** when a lane given back goes to another job.
- **Not covered:** a build and a process with slots, which stay "units first".

### 13.6 What would be built, and how it is shown

As built: section 14.

### 13.7 What was open in this draft, and the owner's answers (2026-12-06)

All answered as said at the head of section 13.

## 14. The evening as built (released in 0.9.5)

- **Where:** `python/drover/run.py`: `_even`, with `_hungry`, `_idle_lanes`, `_lanes_of` and
  `_home`; `_share` for a run alone; `_own_units_first`, `_settle`, `_on_held` and
  `_build_line` under Warden; the constant `EVEN_GAP`.
- Rules 2 to 5 of section 13.4 hold as written; whole lanes; a ninja build as an equal.

**Where it differs from the draft:**

1. **One unused lane is left with its build.** A process at one lane of one, and a ninja build
   in one long edge, cannot be told from a build that would use more. Taking that lane would
   make the build look hungry again and the lane would go to and fro. The cost is one lane
   counted and not used for each such build.
2. **A free lane goes first to a build that has not shown it can use no more,** where a job
   has two builds or more.
3. **A lane that came back for a hungry build starts the half second anew** for every hungry
   build (`t_even`), so the larger is not asked for a second lane while the first is on its
   way.
4. **Under Warden a hungry process that follows keeps one offer standing.**
5. **A run alone looks at its builds every half second** when it has two or more
   (`_next_deadline`).
6. **A run alone dates a ninja build's tokens** (`Jobserver.tokens`), to tell which were
   passed over.
7. **The trace says "to the build"** of a process that follows too: two tests read those words.

**What "hungry" is.** A process that follows: it has spoken, no width is unanswered, nothing is
wanted back of it, it holds what it was told or more (a short dip forgiven: section 17), and it
is below its `most`. A ninja build: it has said it found the jobserver, and by its last status
line, which counts the ended edge as running, every token out was held; a token put since that
line does not count until the next. A ninja build quiet for half a second is judged by its
semaphore instead (section 19).

**How fast.** One lane for each half second and the holder's letting go.

**Tests:** in `test_drover.Follows`, two greedy that come to four and four; an idle one first
that gives its lanes but one; a process beside the fake build that comes to three of six. In
`test_warden.Following`, the first two under a Warden. `fixtures/follow.py` takes a delay
before it first speaks.

## 15. The cases not tried, tried

Tried once each, alone and under a trial Warden, on stand-ins, a real ninja 1.13.2 and inside
WSL: three builds; two ninja builds; two that follow inside WSL, where the lines pass through
`wsl.exe` both ways; two that follow while a second job comes and goes. Each came to an even
share and kept it within one lane beside the other job.

- **The larger build makes no offer while a build of its job with fewer lanes goes without**
  (`_yields`, which the three places that make a token offer ask). Without it the larger
  build's offer and the `done` of its token reached Warden together and the larger took its
  lane back. Test:
  `test_warden.Following.test_the_larger_makes_no_offer_while_the_smaller_goes_without`.
- A ninja build in a long edge kept lanes it did not use: section 19.
- Two faults in Warden's levels for a job with two builds: section 20.

## 16. The real tool, run: the share comes late or not at all

A pool of workers on `follow()` says `held` one lower at each worker's end and one higher when
the next starts (a dip). Each dip ended the smaller build's going without and took back what
was asked of the larger, so the share came late or not at all. The tests' stand-in
`follow.py` dips only in its mode `pool`. Mended in section 17.

## 17. The dips mended in Drover (released in 0.9.6)

In `run.py` only.

- **A dip is not the end of going without.** A process that follows, went without, and now
  holds less than it was told still goes without for `DIP` seconds, 0.25 (`_dips`, from
  `_even`). Its half second does not begin anew, and what was asked of the larger build stands
  through the dip. A dip has no depth: holding nothing for a moment is still a dip. A dip
  longer than `DIP` ends the going without.
- **A dip is not an unused lane.** `_idle_lanes` gives 0 for a process that goes without.
- **Under Warden its offers stand through a dip** (`_on_held`); after `DIP` they are withdrawn
  (`_own_units_first`).
- **A job with one build:** nothing goes without, so a dip withdraws its offers.
- The spec's text does not say that a short dip is forgiven.

**Tests:** `follow.py` mode `pool` says one lane fewer every 0.15 s and one more 0.03 s later.
`test_two_whose_held_dips_come_to_an_even_share` in `test_drover.Follows` and
`test_warden.Following`.

Tried once alone and once under a trial Warden on the real tool, on a loaded machine: an even
share, and no width raised again. Not run on a quiet machine.

## 18. A lone process that follows, narrowed once, stayed narrow (mended in 0.9.6)

`_own_units_first` keeps one offer standing for any process that follows which uses all it has
and could be given more (`_hungry`), lone or not, when no unit of the job waits. One lane is
offered, in the first pass in which no unit of the job waits; the process's answer brings
offers for the rest (`_on_held`). A run alone gives every free lane in every pass and never had
the fault.

**Test:** `test_narrowed_for_units_of_its_own_job_it_widens_again_when_they_are_done` in
`test_warden.Following`. Shown by the test, not by a project's run.

## 19. A ninja build in long edges gives what it passed over (released in 0.9.7)

A ninja build in one long edge prints no status line, so Drover could not see the tokens it
passed over. In `run.py` only:

- **The look** (`_look`, from `_even`). Only when a build of the job goes without, in every
  pass while it does: a ninja build of that job that has printed no status line for half a
  second (`QUIET`, counted from its last line or from the making of its process) has its
  semaphore looked into. Every token there is taken and put back, and those not put since
  ninja last looked are counted as passed over (`lying`). They are given as any unused lane
  is, but for one the build keeps (section 14, point 1), so a build in one long edge keeps two
  lanes and uses one. Under Warden the build's standing offers are withdrawn. A look is at
  most `DIP` (0.25 s) old.
- **Before the build's first status line** ninja's last look was at its start: a token put
  before the build's process was made is dated -1, one after it 0; only the first kind can
  count as passed over while no line has come. Tokens put since ninja's last look are never
  counted.
- **It does not wait for ninja to say it found the jobserver.** The real ninja 1.13.2's line
  `ninja: Jobserver mode detected` reaches Drover only with its first status line. So a ninja
  older than 1.13 has its tokens given to a sibling too; and a build that first brings its
  manifest up to date for over half a second (CMake's "Re-running CMake") loses its first
  tokens but one to a sibling that goes without, and has them again only by the even share,
  one at a time.
- **A status line ends it:** `lying` is 0 again. A run alone notes when each line came
  (`t_line`).
- **A ninja build whose last status line is older than half a second** goes without only if no
  token lies in its semaphore (`_hungry`, `_lies`). Its last line counts an ended edge as
  running, so by its lines alone it would look hungry.
- Warden's own look (`_settle`, when lanes are wanted) is unchanged, and still waits for a
  first status line.

**Tests:** in `test_drover.Follows` and `test_warden.Following`,
`test_a_build_in_one_long_edge_gives_the_tokens_it_passed_over` (the fake ninja's kind `late`,
which says the jobserver line only with its first status line) and
`test_a_build_whose_short_edges_are_over_is_not_taken_to_want_more` (its last argument, a long
first edge).

**Its risk:** in the instant of a look the semaphore is empty. A ninja whose edge ends just then
starts less than it could until its next edge ends; Warden's own look has the same window.

### Two ninja builds, one of them in long edges (tried on 2026-12-07)

Tried once each, alone and under a trial Warden, with real ninja 1.13.2: the build in its long
edge is left two lanes and the other has six until the long edge ends, and no lane goes to and
fro.

### A real CMake build (tried on 2026-12-07)

Tried once each with a CMake 4.3.1 build for ninja and MSVC beside a stand-in that follows. The
cost of the third point above, measured: a build that runs CMake again first comes to its even
four lanes 2.2 to 2.7 s after CMake is done, starting from two; meanwhile the stand-in has six
lanes in place of four. A build with nothing to bring up to date is not touched. CMake's own
trial compiles, when a build folder is made, start an `mspdbsrv` outside any job.

## 20. The two faults in Warden, mended (released in 0.11.1)

In `dispatch.py`, `_tokens`; Drover is not changed.

**A job's builds are counted together.**

- What the job's builds may have out between them is counted once: its share less the lanes its
  units hold; less by the excess while the machine is above its budget, and by what is missing
  for a wide unit or a block.
- While the builds have less than that, each level is that count less the others' tokens.
- While they have more, the levels are cut from the largest build, one lane at a time (`_cut`).
  Each lane over is cut once, and what is left is as even as it can be.
- **A job has a count of its own** (`Job.cap`): no token is granted that would bring it above
  its units' lanes and that count. It is not kept for a job with no build, and a job of fixed
  width has none.
- For a job with one build every figure is as it was.

**A level that has risen is said before the grants** as well (`_tokens` with `rise`, `_tell`),
so the token it allows is granted in the same pass, and the level is sent before the token's
`go`. Only a rise is said before the grants; `spare` is said after them, since said before it
would go off when a lane came free and on again when it was granted, and going on drops the
build's token offers. This holds for one build too.

**Shown:** `sim/test_scenarios.py`,
`test_a_job_with_two_builds_keeps_its_share_when_another_job_arrives`,
`test_two_builds_that_are_uneven_are_cut_from_the_larger`,
`test_a_lane_freed_for_a_sibling_build_is_granted_in_the_same_pass`. Each drives the dispatcher
itself, since the simulator's world has one build to a job.

**Open:** between several jobs that each have a build, each is still lowered by the whole of
what the machine is above its budget.

### Tried on the stand-in, beside a second job (2026-12-08, after the release)

Three runs on each of 0.11.0 and 0.11.1, under trial Wardens: on 0.11.1 the job is never below
its share beside the second job, and its builds come down even at once.

### Tried on the real tool (2026-12-08; the owner: "Run it now")

One run on each release, two Node.js processes on `follow()`: 0.11.1 tells each its share at
once. The run also showed a pool told a lane fewer at each worker's end: section 21.

## 21. A pool told a lane fewer at every worker's end, mended in Drover (released in 0.11.2)

Under `spare` (another job has a ready unit and no lane), Drover asks a process that follows
for the lanes it was told and does not hold (`_settle`). A pool holds one lane fewer between
one worker's end and the next one's start.

**As built** (`run.py`: `Follower.lasting`, `slack`; `_settle`; `_next_deadline`): under
`spare`, such a lane is asked back only when it has gone unheld for `DIP`, a quarter of a
second, without a break. The mark is cleared when the process says it holds all it was told,
and when its width changes. Drover wakes when the quarter second is over, so a lane that does
lie unused comes back a quarter of a second later, and no later. A run alone is never told that
lanes are wanted; a ninja build is asked by its status lines.

**Shown:**
`test_warden.Following.test_a_pool_beside_another_job_keeps_its_share_at_each_workers_end`.

**Read and not changed:** at a `held` line below the width, a process that follows and is not
going without has its token offers withdrawn (`_on_held`), and `_own_units_first` offers one
again when it holds all it has. For a lone process that follows that is an offer withdrawn and
made again at each worker's end. No lane moves.

### The mend tried on the real tool (2026-12-08; the owner: "Run it now")

One run under a trial Warden: beside the second job each tool was told its width once, and no
width was told at a worker's end.
