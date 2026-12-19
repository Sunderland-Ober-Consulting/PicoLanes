# Whether a build wants more lanes: Drover's word to Warden (DI-11)

The owner, 2026-12-13: "Yes, design it", and of its options "A: Drover's word". Built for
release 0.20.1; section 5 says where it differs from the design the owner chose.

## 1. The fault

The even share (design-server 4.3) divides what the jobs that can use no more leave among the
jobs that can use more. Warden counts a job with a running build among the latter for as long
as the build holds a token: "it can always be offered another lane". A build that cannot use
more then keeps another job's build to an even share beside lanes it does not use.

Seen in the simulator (`sim/`, 2026-12-13): a build of two 300 s edges beside another job's
build of 1,200 edges of 1.5 s, on a budget of 12. The first held 6 lanes and used 2; the second
was held to 6; 4 lanes lay idle for as long as both ran.

## 2. Why Warden alone cannot mend it

The reviewer's fix, to count a build as wanting only while it has a token on offer, mends the
scenario and passes the simulator. It fails two tests of `test_warden.Following`: a process that
`follows` and stands at its own greatest width offers no token, since it has room for none, and
uses every lane it holds. Counted as wanting nothing, it was cut to width 1 beside another job,
where its share was 2. Between two status lines a ninja build whose offers were all granted
looks the same to Warden, and wants more.

Warden sees offers and grants. Which build uses what it holds, only Drover sees.

## 3. What Drover knows already

For the even share between one job's own builds (`following-width.md` sections 13 to 19),
Drover judges each build, in `drover/builds.py`:

- `is_hungry(now)`: it uses every lane it has and could be given another. A ninja build by its
  status lines, or by a look at the semaphore when its last line is old; a process that follows
  by its `held` lines, while it has room.
- `idle_lanes()`: lanes it has and has shown it does not use. A ninja build: the tokens it
  passed over, or those that lay in the semaphore at a look (`look`). A process that follows:
  what it was told and does not hold, but not while it only dips (`dips`).

Today these steer only the share between a job's own builds, and only when it has several.

## 4. As built

The owner, 2026-12-13: "A: Drover's word". Built in the working tree for release 0.20.1. It
differs from the design the owner chose in three ways, found while building it (section 5).

**The message, Drover to Warden,** for each build:

```
{"t": "sated", "token": "<build key>", "uses": 2}
{"t": "sated", "token": "<build key>", "uses": null}
```

The first says that the build holds lanes it does not use, and uses `uses` tokens. The second
says that, given more since, it uses more than that again. Drover sends them only to a Warden
whose `welcome` says `"sated": true` (Warden 0.20.0 does not). An older Drover sends none: its
builds count as before.

**Drover** (`Builds.say_sated`, in each pass of `own_units_first`, under Warden only):

- A build not yet sated is said sated when it shows lanes it does not use (`sated_lanes`):
  `uses` is its tokens out less those.
  - A ninja build: the tokens it passed over by its status lines (`passed_over`), or those
    found lying at two looks at the semaphore, `QUIET` (0.5 s) apart, in a stretch with no
    status line (in long edges, or before its first edge ends). One look is not enough: it may
    fall between ninja's giving back an ended edge's token and its taking it again for the next
    edge, before that edge's line is read; a lone build at full width was said sated so, and
    lost half a lane. These looks leave `lying`, the share between a job's own builds, alone.
  - A process that follows: what it was told and has not held for `DIP` (0.25 s), so a pool's
    moment between one worker and the next is none.
- A sated build is said to want again when it shows no unused lane, uses every lane it has
  (`is_hungry`), and has more tokens out than `uses`.

**Warden** (`Warden.sated`, `_wants`, `share`, `_tokens` in `dispatch.py`):

- A job counts as wanting for the even share when a unit of it is ready, or a build of it that
  is not sated has a token on offer or holds tokens. A sated build's offers do not count.
- A job that does not want counts for the lanes it holds, and one lane more while a sated build
  of it has a token on offer: a lane left for it to show whether it uses more.
- Its builds' level is what each uses, and one more while it has a token on offer; cut further
  only as before (the machine above its budget, lanes missing for a wide unit or a block).
  **The one more, once granted, is kept until Drover's next word on the build**
  (`Job.lent`; since release 0.20.5; the owner, 2026-12-17, "A: Warden keeps the lane"). Before,
  the pass that granted it worked the level out again with the offer gone and took it back: a
  build said sated with `uses` 0, as a ninja slow to start under load is when the tokens of its
  `go` lie at two looks, never ran two edges at once again, and so never showed it wanted more.
  Found in a full run of the tests on a loaded machine (a real ninja that ran 80 edges one at a
  time); `test_a_build_slow_to_start_gets_its_lanes_after_it_was_said_sated` in `test_warden`
  and a scenario in `sim/` fail without it. A lane granted so and not used stays the build's,
  idle, until Drover speaks again or the build ends. Drover brings a build down to its level as
  before: a ninja build gives back at once the tokens that lie unused (`settle` takes only
  those), and a process that follows is told the width it holds. What a build uses is never
  taken for being sated.
- **What was said of a build ends with it** (the review of 0.21.2, WC-4): when its unit is put on
  offer again, for a retry, Warden forgets the word, the lane it kept, and the level it had said
  (`Warden.begins`). Drover's new build knows none of them, and says `uses` null only for one that it
  has itself called sated, so the second try was held to what the first used as it ended, and a lane
  or two more.

The cases, in the simulator (`sim/test_scenarios.py`; budget 12):

| Case | Before | Now |
|---|---|---|
| A build of two 300 s edges beside another job's build of 1,200 short edges | 6 and 6, 4 lanes idle | 2 and 10 |
| A build of two 60 s edges and then 600 short ones, beside the same | 6 and 6 throughout | 2 and 10, then 6 and 6 within a few seconds of its short edges |
| Two builds that can both use more | 6 and 6 | 6 and 6 |
| A lone build at full width | 12 | 12 |

A process that follows at its greatest width, every lane in use, is never sated: it narrows to
its share beside another job, as before (`test_warden.Following`).

## 5. Where it differs from the design the owner chose

The owner let these stand (2026-12-16).

1. **The message says what the build uses, and holds until Drover says otherwise.** The design
   had `idle` with the lanes not used, and a build sated until its next token offer. A build
   that had given back what it did not use then showed none unused, and one that asked again
   at its next status line counted as wanting again: the share swung back, and the fault with
   it, for a process that follows as for ninja.
2. **One lane is left for a sated build that asks again.** Without it, a sated build that had
   work again could not show it: the other job's build took every lane that came free, and the
   first stayed at 3 lanes where its share was 6.
3. **Two looks, not one,** for a ninja build that prints nothing (section 4).

## 6. Tried on real ninja builds

The owner, 2026-12-16: "Yes, try it". Two jobs, each one real ninja 1.13.2 build, under a Warden
of their own of budget 12, on a quiet machine; the edges sleep and use no processor. Release
0.20.4 against 0.20.0, from before this. The job's lanes are Warden's count, the edges running
are counted from each edge process's creation. The script was the session's, in its scratchpad,
and is not kept.

| Case | 0.20.4 | 0.20.0 |
|---|---|---|
| Two 30 s edges beside another job's 260 edges of 1 s | 2 and 10 lanes; the other build ran 9.9 edges on average; both done in 30 to 31 s (three runs) | 6 and 6, four lanes idle; done in 39 to 40 s (three runs) |
| Two 15 s edges, then 150 of 1 s, beside 420 of 1 s | 2 and 10, then 6 and 6 within about 3 s of the short edges | 6 and 6 throughout |
| Two builds of 150 edges of 1 s | 6 and 6 | 6 and 6 |

Every build passed. On a busy machine (2026-12-16, one run) the other build held its ten lanes
and ninja counted ten edges running, while fewer of their processes had begun: the edges were
slow to start, which is the machine's and not the lanes'.

Not tried: under the machine's Warden, real compilers, a process that follows beside a ninja build.
