# What holds long jobs back

A note of 2027-01-01 (the owner, of why long jobs use few lanes: "Look at that"). Read from this machine's history of the seven days before: 7,545 runs, 648 lane-hours. The
scripts were the session's, not kept. Nothing is built.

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
- **The units use the lanes they say.** Counted with the lanes that a following process is given, none uses many more than it has; vitest's 93 lane-hours had 100 hours of CPU time.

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
- **If the run with the least left to do went first,** by the times Warden already keeps, the many would end sooner and the few later, by less in proportion. By how much is not known, and
  cannot be read from the history alone: it takes the simulator (`sim/`), given the week's runs. To be looked at with it: that a long run is never starved.
