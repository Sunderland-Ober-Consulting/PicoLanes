# What holds long jobs back

A note of 2027-01-01 (the owner, of why long jobs use few lanes: "Look at that"). Read from this machine's history of the seven days before: 7,545 runs, 648 lane-hours. The
scripts were the session's, not kept. What came of it is section 5, in release 0.38.0, **and was undone the same day: section 6.**

## 1. Where a long run's time goes

Runs of more than 60 s: 2,845, 282 hours between the first offer and the last end, 2.1 lanes in use on the average. At each moment, by what the run's units waited for:

| | Part of the time |
|---|---|
| Ready units wait, the brake is on | 30% |
| Ready units wait, every lane is taken, other jobs having at least as many lanes as this one | 28% |
| Every lane is taken, mostly by the run itself | 3% |
| Lanes are free, or kept for another, and the unit does not fit | 3% |
| A named resource is waited for, nearly all of it `system-load` | 3% |
| Nothing waits: the run has no more to offer, and uses one lane | 15% |
| The same, two or three lanes; four or more | 11%; 7% |

- **So some 60% is the queue for the machine,** and a third is the job's own shape: units that follow each other, copies that are all busy, one long unit at the end.
- **It differs by job.** PELoader's whole batch, stride's `dev`, this repository's tests and z80js's lockstep wait for the machine 80 to 95% of the time. By their own shape, mostly:
  tbIDEAutomation's conformance (the longest unit is 95% of the run, at two to three lanes), z80js's `perf-count`, and the docs site's `one`. tbLauncher's `tblaunch-automation` waits for
  `system-load` a quarter of its time.

## 2. Is there room that is not used

- **Hardly.** With units waiting and the brake on, 13.9 of 16 processors were busy, and 9.2 lanes in use. With the brake off and every lane taken, 12 or more were busy for most of the time.
- **A budget that grew while processors stand idle** would have had at most 23 processor-hours in the week, up to 13 busy, which is 3.6% of the lane-hours. Up to 14 it is 36, and there the brake comes on.
- **Lanes that stood free while a unit that fitted waited** were 0.5% (`python -m warden.waits 168`).
- **Most units use the lanes they say.** Counted with the lanes that a following process is given, vitest's 93 lane-hours had 100 hours of CPU time. That none uses many more than it has, as this note
  first said, was wrong: some use 5 to 9 times as many, 12% of the week's CPU time in all (`brake.md` section 12).

So no rule of Warden's makes the whole of the work end sooner by more than some hundredths. What can change is how much work there is, and **whose comes first**.

## 3. Whose work comes first

| A run of up to, lane-seconds | Runs | It took, median and mean | Of the mean, units of it waited for the brake or other jobs |
|---|---|---|---|
| 30 | 2,827 | 7 s, 16 s | 7 s |
| 100 | 1,865 | 38 s, 53 s | 22 s |
| 300 | 1,358 | 81 s, 112 s | 51 s |
| 1,000 | 977 | 254 s, 325 s | 179 s |
| 3,000 | 375 | 456 s, 653 s | 402 s |
| more | 138 | 1,491 s, 1,817 s | 1,245 s |

- **93% of the runs are of less than 1,000 lane-seconds, and have 38% of the lanes' time.** The other 7% have the rest.
- Warden shares evenly between jobs, past a job's first 30 lane-seconds, which come first (`design-server.md` section 4.3; the 30 is the owner's figure). So a run of two minutes' work shares
  with one of an hour's to its end.
- **If the run with the least left to do went first,** by the times Warden already keeps, most would end sooner: section 4.

## 4. Tried on the week's runs (2027-01-01, the owner: "Simulate it")

**How.** All 7,570 runs of the week, 446,666 units, were given to `warden/dispatch.py` itself on a clock of events, with only its last choice, which job is served (steps 3 and 4 of `design-server.md` section 4.3),
put in by the order tried. A unit takes as long as it took, and is ready so long after the unit before it ended or started as it was then. A run starts when it came, or after the run of its folder that it came
after. The brake is there, by the units' CPU time and what else the machine did at that hour. What a run has left is reckoned from the middle of its units' last ten passing runs before it, as Warden would know it.

**Today's rule so replayed** gives the means of what happened less 11 to 17% from 30 lane-seconds up (25% below that), the medians closer, and the brake on for 14 hours where it was 24. It queues less than the machine did, so a gain is
more likely understated than overstated.

Mean seconds of a run, by its size in lane-seconds:

| | up to 30 | 100 | 300 | 1,000 | 3,000 | more | all | the longest |
|---|---|---|---|---|---|---|---|---|
| Today | 12 | 45 | 101 | 288 | 544 | 1,606 | 127 | 5,395 |
| Least left first | 12 | 42 | 91 | 262 | 475 | 1,520 | 117 | 4,500 |
| The same, but a job with no lane has one first | 12 | 42 | 94 | 268 | 497 | 1,535 | 119 | 4,542 |
| The same, but what is left counts for less the longer the job is there (half at 5 minutes) | 12 | 42 | 93 | 271 | 491 | 1,470 | 118 | 4,137 |
| Least left first, every time known exactly | 12 | 41 | 89 | 255 | 476 | 1,531 | 115 | 4,922 |
| Today, the first 300 lane-seconds served first, not 30 | 13 | 43 | 96 | 284 | 543 | 1,600 | 126 | 5,145 |

- **A run ends 8% sooner on the average, on each of the five days by 4 to 11%.** With one or two runs at once there is no gain for those under 1,000 lane-seconds; with seven or eight it is 12%, with nine or more 16%.
- **The long ones do not pay for it,** as a class: they end 5% sooner too, since they also stand in each other's way.
- **Single runs do.** 469 end more than a minute sooner and 120 more than a minute later, 73 and 16 by more than five minutes. With the third order it is 66 sooner and 10 later by five minutes, and the longest run is the shortest
  of all the orders.
- **Most runs do not notice:** the median change is none.
- **The estimates are good enough:** to know every time exactly gives 9% in place of 8.
- **Serving more of each job first, a change of one number, gives 1%.**

**Not in it:** resources (a wait for one is taken as it was), a process that follows the lanes (its mean width), and that a session starts its next run sooner when the one before ends sooner.

## 5. Built, and no longer the default: the least left first, and only by times that are not in doubt

The owner, 2027-01-01: a unit whose CPU time was never measured is one whose time is not known; the files that projects read are to say that unlike work has unlike names
(`spec/job-file.md` section 1a); and the projects' sessions are told. "Only then I see a chance of success." Then: "Go ahead with your work."

- **The order** (`dispatch.Warden.rank`, `Settings.order`): of the jobs with a unit that could start, the one with the lowest figure is served. The figure is the lane-seconds it has left, less what its running
  units have done. It counts for less the longer the job is there: for half at 5 minutes, a third at 10. That was to keep any from waiting for ever, and does not (section 6).
- **A time is not known** (`times.Times.sure`) for a unit that has never passed, one whose CPU time was never measured, and one whose last ten times are more than three times apart, from three on, times under
  half a second counting as that. A build that compiles now much and now nothing is such a one, under the best of names. Nor is it known what a unit takes whose lanes come and go (one with a
  `width`, and a build once it has a token), nor what a process has that has yet to list.
- **A job with anything not known is not guessed at:** its figure is what it has used so far, 30 lane-seconds, and what is known of the rest. A new one comes early, and one that goes on falls back.
- **Everything else of the order stays:** lanes kept for a wide unit, turns at a resource, the brake, the share that builds and processes of a width are held to.
- **The setting** `order` in `warden.json`: `"least"` if the file did not say, in releases 0.38.0 to 0.41.0, `"even"` to have the old order, at once on `--reload`. A Warden with no settings file goes evenly, and so does a run alone.
- **Whether a unit's CPU time was ever measured** is in the history (`unit.measured`); a file from before is given it from the rows it has.

**How good the times are,** in the week: of 447,000 units, 5% had no passing run before, with 23% of the lane time; where there was one, half of the times were within a seventh of the middle one, and nine in ten within
1.6 times. CPU time never measured: 3% of the lane time with a time on record, which was as good as the rest. Times far apart: 18%. In all, 44% of the lane time is not known.

**The week replayed on the code as built:** 118 s a run on the average, where the even order has 128, 8% less; 211 runs of 4,786 are slower by more than a quarter. That a process has yet to list, as tests that wait for a build, is not in the replay, which
has all of a run's units from the start: there the gain will be less.

**The jobs of one name that did unlike things** were `one`, `one-wide` and `one-timing` of the docs site, 796 runs in 30 days. Its session took them out on 2026-12-29 by itself: a job now has the name of its tool, and the unit that of its command line.

**How it was to be looked at after a week of use,** had it stayed (the machine had it on 2027-01-01 from 13:32 to 16:28): `python topics/run-times.py "2027-01-01 13:32"`, against the same for the time before,
`python topics/run-times.py "2026-12-25 00:00" "2027-01-01 13:32"`, which the history has until about 2027-01-24:

| A run of up to, lane-seconds | Runs | Median, s | Mean, s | Nine in ten below, s |
|---|---|---|---|---|
| 30 | 3,259 | 7 | 15 | 29 |
| 100 | 2,064 | 38 | 52 | 88 |
| 300 | 1,517 | 82 | 112 | 203 |
| 1,000 | 1,086 | 254 | 322 | 604 |
| 3,000 | 431 | 464 | 648 | 1,364 |
| more | 156 | 1,600 | 1,833 | 3,584 |
| all | 8,513 | 36 | 146 | |

There were 4.5 runs at once then, with 9.7 lanes in use. **The mean of all says little,** since it goes by which jobs were run: compare size by size, and only if the machine was about as busy. The replay promised 8%, and less is expected.
Also: whether a long run was passed over for long, by the longest of its units' waits (`python -m warden.waits 168 --job PROJECT:JOB`); and the two figures that are the session's guesses, the 5 minutes and the three times.

## 6. Undone: short jobs that keep coming shut a long one out

The owner, 2027-01-01, of the machine that afternoon: "it preempts longer jobs with shorter ones. In principle, a barrage of short jobs will be a denial of service. So we have to undo
that change". It ends nothing that runs; a long job gets no lane that comes free.

**Why.** What a job has left counts for half after 5 minutes. So a job with 10,000 lane-seconds left comes before a new one of 30 only once it has waited some 28 hours. The week replayed in section 4 had no such
barrage, and its table of means shows nothing of one: the session's claim that none waits for ever was not tried, and was wrong.

**Measured** on `dispatch.py`, 12 lanes: one long job beside sessions that each submit a short job again as soon as the last is over, for 20 minutes.

| Short jobs | Lanes of the long job, least | Even | The longest it was given nothing, least | Even |
|---|---|---|---|---|
| 6 sessions, 4 units of 5 s | 0.1 | 6.0 | all 20 minutes | 15 s |
| 6 sessions, 20 units of 5 s | 0.1 | 2.1 | all | 25 s |
| 12 sessions, 20 units of 5 s | 0.1 | 1.1 | all | 40 s |
| 14 sessions, 4 units of 5 s | 0.1 | 0.9 | all | 30 s |
| 20 sessions, 4 units of 5 s | 0.1 | 0.1 | all | all but 30 s |
| 20 sessions, 20 units of 5 s | 0.1 | 1.0 | all | 40 s |

On the machine a unit of PELoader's `all` stood on offer for 2,899 s that afternoon, for lanes alone.

- **The default is `"even"` again,** and the machine's settings file says it since 16:28 that day, because the release that runs there takes `"least"` for a file that says nothing. `"least"` can still be asked for.
- **The even order had a smaller hole, as old as Warden,** the row of 20 sessions: a job was served first for its first 30 lane-seconds, so that jobs smaller than that shut a long one out too, once more of them were
  there at once than lanes. **Closed in two steps, in release 0.42.0:**
  1. **The setting `boost`,** those lane-seconds, 0 by default, which is none (the owner, 2027-01-01: "Let's add a setting to adjust the initial 30-lane-second boost, 0 means disabled. Make 0 the default.").
  2. **Among jobs with as few lanes, the one that has waited longest goes first,** since its last `go` or since it came (the session's own, not asked for). Before, one that never had a lane went before all others: with no boost alone,
     jobs of one unit still shut a long one out.
- **The lanes over the budget** still go to a job that had fewer than 30 lane-seconds and has waited 5 s, whatever `boost` is: they are none of the budget's.

**Measured again,** the units taking 0.6 to 1.4 of their time and a session coming back after 0.5 to 1.5 s, so that nothing falls in step:

| Short jobs | Lanes of the long job, boost 30 | 0 | The longest it was given nothing, 30 | 0 | A short job's median, 30 | 0 |
|---|---|---|---|---|---|---|
| 12 sessions, 1 unit of 5 s | 3.6 | 3.6 | 14 s | 14 s | 6 s | 6 s |
| 20 sessions, 1 unit | 0.1 | 1.1 | 760 s | 14 s | 7 s | 8 s |
| 40 sessions, 1 unit | 0.1 | 0.9 | all 20 minutes | 14 s | 16 s | 17 s |
| 30 sessions, 2 units | 0.1 | 1.0 | all | 14 s | 24 s | 26 s |
| 20 sessions, 4 units | 0.1 | 1.1 | all | 14 s | 32 s | 35 s |
| 40 sessions, 4 units | 0.1 | 0.7 | all | 19 s | 65 s | 69 s |
| 12 sessions, 20 units | 1.0 | 1.1 | 35 s | 14 s | 108 s | 109 s |

**A change of the order is tried on this first:** `python topics/barrage.py`, with settings such as `boost=30` or `order=least`. It is this table's simulation, kept; single figures differ a little.

(The column of 30 has the second step too, which changes nothing there.) The price is a short job's start on a full machine: it waits its turn. How much that is on real work was not looked at.

- `sim/test_scenarios.py` holds that a stream of short jobs leaves a long one its share, with jobs of one unit too.
