# A backstop: lanes claimed and left idle

`backstop` on a plain process (`../spec/job-file.md` section 6e), version 0.16 of the text. The
owner's proposal of 2026-12-11, for load-sensitive work such as the `perf` of a vitest suite of
thousands of short tests. Since 2026-12-20 also on a unit that a process lists, version 0.23 of
the text, release 0.23.0.

## 1. What load does to the vitest suite's perf

From the records that its perf kit kept (140 usable files, read 2026-12-11).
`python topics/perf-records.py --folder RECORDS` reads them again, all or those of some days.
`ext` is the kit's own figure: the processors that anything but the measured run kept busy. The
ratio between two arms of one round is what the kit judges by; its error here is its distance
from the file's median ratio.

| `ext` | Rate, of the arm's best (median) | Error of the ratio, median | 90th percentile |
|---|---|---|---|
| 0 to 2 | 97% | 2.2% | 8% |
| 2 to 4 | 94% | 3.7% | 12% |
| 4 to 6 | 88% | 6.6% | 20% |
| 6 to 8 | 81% | 12% | 40% |
| 8 to 10 | 74% | 17% | 49% |
| 10 to 12 | 68% | 12% | 36% |
| 12 to 14 | 64% | 6.4% | 18% (12 and more) |

- The rate is per CPU second, so this is not time lost to other processes: it is what shared
  cores, caches and clock speed cost.
- **It falls evenly; there is no number of lanes from which on all is well.** The ratio is worst
  where the load differs most between the two arms of a round, at 6 to 10, and better again when
  the machine is steadily full.
- So with 12 lanes a backstop of 4 leaves 7 for others, which is still in the noisy part, and
  one of 8 leaves 3.
- The records mix workloads, dates and what ran outside PicoLanes. They show no run with a backstop.

## 2. How it is built

- **Drover** (`jobfile.py`; `run.py`, `Unit.backstop`): the unit's `w` is its own lanes and the
  backstop; with a `width`, both ends of the range are raised by it. The process is told what it
  is granted less the backstop. A listed unit says `backstop` itself, or its process for all of
  them in `defaults` (`droverish.py`, `UnitSpec`); for Warden the two are the same.
- **Warden grants those lanes like any others, but lends it none** (the owner, 2026-12-19: "Yes,
  wait"; the review of 0.21.2, WC-3). It starts once all its lanes are free, where another wide unit
  may start on two lanes above the budget (`Warden._lent`), and a build is asked to give back all
  that it lacks. Of the 25 runs of the suite's perf with a backstop from 2026-12-11 to 12-19, 14 had
  begun with 14 lanes in use of 12; they were back within 12 after about 1 s (median), the worst two
  after 11 s of a run of 53 and 29 s of one of 298. The offer says `backstop` beside `w`. Warden
  says it on in the state, the `go` event and the record. Which lanes they are is settled by one
  rule: the last of the grant's `rows`.
- **The history on disk** has a column more, `backstop`. The layout's number stays 1, and a file
  from before is given the column: release 0.15.0 names the columns it writes and reads, and so
  goes on with such a file, where a new number would have made it set the file aside.
- **Lookout:** a crossed frame on the strip, hatching in the lane strips and, in the chart, on top
  of the job's lanes that work. The lines are drawn one by one: GDI's hatch brush came out black
  on white in the buffer.

## 3. Open

- **What it does to the suite's perf is not known.** The records of 2026-12-11 were too few and too
  mixed to say: more than half had `ext` above 8, while another job held system load for long
  stretches and 18 lanes were shared. With priority `timing` perf would not run beside system
  load at all; its job file does not say it.
- **The start.** It waits for all its lanes, and beside units that run for minutes it may wait
  long (`dispatch-sim.md`: a wide unit beside long units does not start). The other way is to
  start at once and fill the backstop as lanes come free, as a service with `"busy": "start"`
  does. That needs a change in dispatch, and the first rounds would be measured under load.
- **A one-lane `sensitive` unit** may still start on a lane above the budget: it asks for no idle
  lanes, and for units of any kind that began so it took 7 s (median) until the machine was back
  within its budget, and over two minutes for one in ten.
- **One number for every run.** A job file's parameters reach `run`, `cwd` and `env` only, so a
  run cannot choose its own backstop.
- **`system-load` and a service that starts above the budget** still add load beside it.
