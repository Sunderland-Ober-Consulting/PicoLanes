# A width that follows the lanes, for a process that is not ninja

**The contract is `spec/job-file.md` section 6c; where this file and that differ, that is right.**
The field `follows` is of version 0.9. Sections 1 to 11 say what it is and how it is built;
sections 12 to 21 say how the even share between a job's builds works. The owner's choices are
in `owner-decisions.md`.

## 1. What it is for

A plain process with a `width` has it chosen once, when it starts. `follows` lets a tool that can
change its width while it runs follow the lanes, as a ninja build does through Drover's
jobserver.

## 2. The job file

The field `follows`, on a plain process with a `width` and no `tool`. See section 11 and the
spec.

## 3. The lines

`@drover {"width": n}` to the process, `@drover {"held": k, "width": n}` from it. The process
says `held` at the start, answers each `width`, says `held` when it changes, and keeps within the
width; a breach is a fault. See the spec, section 6c.

## 4. What Drover does

Widens by a token from Warden, narrows when lanes are wanted, and takes lanes back at the
process's word. See section 11.

## 5. What Warden does

Nothing new: the process is one unit of `least` lanes and each further lane a token, shared by
`dispatch.py` as a ninja build's are.

## 6. What it does not do

Drover believes what the process says; it is not the vitest gate. A wrapper has to pass both
streams through, or the process keeps its least width. Measuring the tree's CPU use against its
width is not built.

## 7. to 10.

vitest-project's allocator would take its number of slots from the `width` lines; that is vitest-project's to
build. The names stand, and `follow()` in `node/drover.mjs` is the helper. "At once" has no
bound; `held` counts lanes given to work. A parked vitest fork's start is CPU that no lane counts.

## 11. As built

- **Where:** the checker (`jobfile.py`, `follows`); Drover (`builds.py`, the class `Follower`,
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
- **Not tried:** vitest-project's own allocator, which is theirs.

## 12. Without an even share

Without an even share the build that could take lanes first had every one, and the other stayed
at its least width while the first lasted; an idle process could keep lanes it was told and did
not use. Sections 13 and 14 are the answer.

## 13. An even share between a job's builds

"Build" is what `builds.py` calls one: a ninja build or a process that follows. Both have a part
that is their unit's (ninja's one slot, a follower's `least`) and tokens above it. The owner
chose: in Drover only, whole lanes, a ninja build as an equal. Section 14 is where it is built.

### 13.1 What it does

- Two builds of one job that run at once and can both use more end up within one lane of each
  other, whoever came first.
- A build that can use no more gives what it does not use to one of the same job that can.
- Nothing changes for a job with one build, for the job's own units (which still come first),
  or between jobs.

### 13.2 Where

In Drover only (`builds.py`, the class `Builds`): alone in `share`, under Warden by asking the larger build for a
token, which goes back to Warden as `done` while the hungry build's offer stands. Warden counts
a job's builds together: section 20.

### 13.4 The rule

Counted in whole lanes: the unit's part and the tokens together.

1. **What is not used goes first.** While a build of the job is hungry and no lane is free for
   it, each other build gives back what it can use no more of (but for one lane: section 14,
   point 1).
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

## 14. As built

- **Where:** `python/drover/builds.py`, the class `Builds`: `even`, with each build's
  `is_hungry`, `idle_lanes`, `lanes_of` and `home`; `share` for a run alone;
  `own_units_first`, `settle`, `held` and `line` under Warden; the constant `EVEN_GAP`.
- Rules 2 to 5 of section 13.4 hold as written.

**Where it differs from the plain rule:**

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

## 15. Three or more builds, and a second job

On stand-ins, a real ninja 1.13.2 and inside WSL, three builds, two ninja builds, two that
follow inside WSL (the lines pass through `wsl.exe` both ways), and two that follow while a
second job comes and goes each come to an even share and keep it within one lane beside the
other job.

- **The larger build makes no offer while a build of its job with fewer lanes goes without**
  (`yields`, which the three places that make a token offer ask). Without it the larger
  build's offer and the `done` of its token reach Warden together and the larger takes its
  lane back. Test:
  `test_warden.Following.test_the_larger_makes_no_offer_while_the_smaller_goes_without`.
- A ninja build in a long edge: section 19.
- A job with two builds in Warden's levels: section 20.

## 16. A pool of workers dips

A pool of workers on `follow()` says `held` one lower at each worker's end and one higher when
the next starts (a dip). A dip must not end the smaller build's going without or take back what
was asked of the larger; section 17 is the rule. The tests' stand-in `follow.py` dips only in
its mode `pool`.

## 17. Dips

In `builds.py` only.

- **A dip is not the end of going without.** A process that follows, went without, and now
  holds less than it was told still goes without for `DIP` seconds, 0.25 (`Follower.dips`, from
  `even`). Its half second does not begin anew, and what was asked of the larger build stands
  through the dip. A dip has no depth: holding nothing for a moment is still a dip. A dip
  longer than `DIP` ends the going without.
- **A dip is not an unused lane.** `Follower.idle_lanes` gives 0 for a process that goes without.
- **Under Warden its offers stand through a dip** (`held`); after `DIP` they are withdrawn
  (`own_units_first`).
- **A job with one build:** nothing goes without, so a dip withdraws its offers.
- The spec's text does not say that a short dip is forgiven.

**Tests:** `follow.py` mode `pool` says one lane fewer every 0.15 s and one more 0.03 s later.
`test_two_whose_held_dips_come_to_an_even_share` in `test_drover.Follows` and
`test_warden.Following`. On the real tool, on a loaded machine, the share is even and no width
is raised again. Not run on a quiet machine.

## 18. A lone process that follows, narrowed once

`own_units_first` keeps one offer standing for any process that follows which uses all it has
and could be given more (`is_hungry`), lone or not, when no unit of the job waits. One lane is
offered, in the first pass in which no unit of the job waits; the process's answer brings
offers for the rest (`held`). A run alone gives every free lane in every pass.

**Test:** `test_narrowed_for_units_of_its_own_job_it_widens_again_when_they_are_done` in
`test_warden.Following`.

## 19. A ninja build in long edges gives what it passed over

A ninja build in one long edge prints no status line, so Drover cannot see the tokens it
passed over. In `builds.py` only:

- **The look** (`Jobserver.look`, from `even`). Only when a build of the job goes without, in every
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
  one at a time. On a real CMake build it comes to its even share 2.2 to 2.7 s after CMake is
  done, starting from two. A build with nothing to bring up to date is not touched. CMake's
  own trial compiles, when a build folder is made, start an `mspdbsrv` outside any job.
- **A status line ends it:** `lying` is 0 again. A run alone notes when each line came
  (`t_line`).
- **A ninja build whose last status line is older than half a second** goes without only if no
  token lies in its semaphore (`Jobserver._hungry`, `lying_now`). Its last line counts an ended edge as
  running, so by its lines alone it would look hungry.
- Warden's own look (`settle`, when lanes are wanted) is unchanged, and still waits for a
  first status line.
- With two real ninja 1.13.2 builds, one in a long edge: it is left two lanes, the other has
  six until the long edge ends, and no lane goes to and fro.

**Tests:** in `test_drover.Follows` and `test_warden.Following`,
`test_a_build_in_one_long_edge_gives_the_tokens_it_passed_over` (the fake ninja's kind `late`,
which says the jobserver line only with its first status line) and
`test_a_build_whose_short_edges_are_over_is_not_taken_to_want_more` (its last argument, a long
first edge).

**Its risk:** in the instant of a look the semaphore is empty. A ninja whose edge ends just then
starts less than it could until its next edge ends; Warden's own look has the same window.

## 20. A job's builds are counted together in Warden

In `dispatch.py`, `_tokens`; Drover is not changed.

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
itself, since the simulator's world has one build to a job. On a stand-in beside a second job
the job is never below its share, and on two Node.js processes on `follow()` each is told its
share at once.

**Open:** between several jobs that each have a build, each is still lowered by the whole of
what the machine is above its budget.

## 21. A pool told a lane fewer at every worker's end

Under `spare` (another job has a ready unit and no lane), Drover asks a process that follows
for the lanes it was told and does not hold (`settle`). A pool holds one lane fewer between
one worker's end and the next one's start.

**The rule** (`builds.py`: `Follower.lasting`, `slack`; `settle`; `run.py`, `_next_deadline`): under
`spare`, such a lane is asked back only when it has gone unheld for `DIP`, a quarter of a
second, without a break. The mark is cleared when the process says it holds all it was told,
and when its width changes. Drover wakes when the quarter second is over, so a lane that does
lie unused comes back a quarter of a second later, and no later. A run alone is never told that
lanes are wanted; a ninja build is asked by its status lines.

**Shown:**
`test_warden.Following.test_a_pool_beside_another_job_keeps_its_share_at_each_workers_end`. On
the real tool beside a second job each tool is told its width once, and none at a worker's end.

**Left as it is:** at a `held` line below the width, a process that follows and is not going
without has its token offers withdrawn (`held`), and `own_units_first` offers one again
when it holds all it has. For a lone process that follows that is an offer withdrawn and made
again at each worker's end. No lane moves.
