# System load as a resource

**It and work of priority `timing` shut each other out** since release 0.17.0, and the `timing`
work goes first (`priority.md`).

Released in 0.11.0, the first of version 0.11 of the text. The contract is
`spec/job-file.md` section 6d. Sections 2 and 3 are the design the owner approved; section 4
is what was built; `owner-decisions.md` has the decisions.

## 1. Why

A fault that shows only on a busy machine cannot be reproduced at will. Load made by bare
processes outside Warden either starves every job (at normal priority) or shows nothing. So the
load is made under Warden, by Warden itself.

## 2. The owner's design

- **A resource, `system-load`, that any job can claim.** While at least one job holds it:
- **The lanes to share are the machine's logical processors and two more** (18 on this
  machine, where the settings say 12). The extra lanes are for every job, by the usual order.
- **Warden keeps every lane that no unit has busy** with busywork of its own. All lanes in use
  means no busywork.
- **The busywork ends at once** when its lane is granted to a unit, and begins again when a
  lane falls free.
- **When the last holder lets go, the count is the settings' budget again.** Nothing is ended:
  the running units end by themselves and the machine comes down to its budget, as after
  `reload` with a lower budget.
- **It is done in Warden,** not by a job of spinning units.

While one job holds the resource, every other job runs on a machine above its usual budget, and
may show load-sensitive faults of its own.

## 3. The choices of the draft, which stand

1. **The name and where it is asked.** `system-load` is a reserved name among the named
   resources. A job asks for it in its header's `needs`, and holds it for its whole run; a
   process or a unit may ask for it too, and it is then held while that runs. It is always
   shared: any number of jobs hold it together, and `"mode": "exclusive"` on it is refused by
   the checker.
2. **The count** is `os.cpu_count() + 2`, read when Warden starts, and never less than the
   settings' budget. It is no setting.
3. **No overdraft while it is held.**
4. **What the jobs are told.** Each job is sent `budget` with the new count when the lanes are
   raised and when they come down, as `reload` does. A job of fixed width keeps its block. A
   service's lanes count as before.
5. **The busywork is a set of processes Warden keeps,** each spinning one processor from the
   word `spin` on its standard input to the word `rest`.
6. **After each dispatch Warden has as many of them spin as lanes are free.** A lane in
   busywork counts as free to the dispatcher; the spinner is told to rest in the same pass
   that grants its lane, before the unit's `go` is written. No blocks and no clock.
7. **Priority:** below normal, as Drover gives every process it starts.
8. **WSL:** nothing spins inside WSL.
9. **`status` says it:** who holds the resource, the count in force, and how many lanes spin.
   No limit on how long it is held.
10. **Versions.** Version 0.11 of the text. Under an older Warden the name is a plain resource
    and nothing spins or is raised; Drover says so.
11. **Where the code goes.** The raised count in `dispatch.py`, with scenarios; the busywork in
    the server and a small program beside it.

## 4. As built

- **The dispatcher** (`python/warden/dispatch.py`): `load` names the resource and the raised
  count; `loaded()` is true while a hold raises the lanes (section 8); `budget` is the lanes
  to share now, and stands wherever the settings' budget stood. `_overdraft_left` lends nothing
  while loaded. Scenarios in `sim/test_scenarios.py`.
- **The server** (`python/warden/server.py`): the resource `m|system-load` is declared when
  Warden starts and is never swept. `Job.qualify` gives it for the name, whatever a job
  declares. `_budget` tells the jobs the lanes to share when they change, for `reload` too.
  `_spin` runs after each dispatch and before its `go`s are written. `state` has `load`
  (`lanes`, `usual`, `held`, `holders`, `spinning`), and its `budget` is the count in force.
- **The busywork** (`python/warden/load.py`, `Spinners`; `spin.py`): a spinner leaves when its
  standard input ends, so none outlives Warden however Warden ends.
- **Drover** (`python/drover/jobfile.py`, `run.py`, `link.py`): the checker knows the name;
  every request for it is sent shared; `status` has a line for it; `welcome` says
  `system_load`, and without it Drover says that no load is made.
- **Tests:** `SystemLoad` and `Busywork` in `test_warden.py`; they set the raised count to
  four and start real spinners.

### The session's choices in what was built, which stand

1. **Spinners are started as lanes first fall free,** not all at once: one process for each
   lane that has been free at once while the resource was held, kept until it is let go. The
   first busywork on a lane waits for a process start.
2. **Drover declares `system-load` in every `hello`,** as a machine resource of one place.
   Warden's own passes the declaration over; an older Warden takes it as a plain resource and
   the job runs.
3. **Drover's warning under an older Warden is said for the header's `needs` only.**
4. **A trial Warden takes `--load N`,** the lanes to share while the resource is held. Without
   it a trial Warden of budget 2 would raise itself to 18 and spin them.
5. **A block wider than the settings' budget is still refused,** also while the lanes are
   raised. A unit's weight is checked against the largest budget of the settings since its job
   began, and against the raised count only if its job asks for the load itself, in its header or
   in that unit (the owner, 2026-12-12: "A: settings', own load"; the review of 0.17.2, DI-10).
   Before, another job's load let a unit through that then waited for ever once the load was
   let go. Not yet in a release.
6. **A run alone ignores the name** but for one line said: no lock is taken for it.
7. **The job file's `version` is not checked for it.**
8. **Warden says two lines in its log:** when system load is first held, with the holders and
   the two counts, and when it is let go, with the lanes still in use.

## 5. What it does not give

- **A unit that shares a core with busywork is slower** than beside an idle sibling thread, and
  a machine with every core busy runs at a lower clock. Both are what a real job on that lane
  would cost.
- **Only processors are loaded.** A fault that needs a slow disk, or slow process starts
  (`taskkill` takes a quarter of a second to start on a busy machine), may not show.
- **This repository's own suite runs outside Warden,** on Wardens of its own. A test here is
  put under load by running it as a job under the machine's Warden that holds `system-load`.

## 6. Tried on the machine's Warden (2026-12-08)

Once, with a job of 30 runs of a test that had failed in a full run, on the Drover from before
its fault was mended. System load did what it is to do: 18 lanes to share, 17 in busywork, and
12 with none spinning before and after; no spinner was left. It did not reproduce the fault:
30 of 30 passed, each a few tenths of a second slower than on a quiet machine. So what made
that test fail in full runs was not processor load alone: real jobs also start processes and
touch the disk. The files are in `%TEMP%\lanes-load-trial`.

## 7. Not tried

- Beside a project's real job: the lanes raised for it, a spinner resting for its unit, and
  coming down under it. (It has been used once beside a real job of tblaunch's, which passed.)
- How long the word `rest` takes to be read: a unit runs beside its lane's spinner for that
  long. The spinner's switch interval is a millisecond; nothing was measured.
- A ninja build or a process that follows while the lanes are raised and lowered; a job of
  fixed width beside it; WSL.
- Ways to make it bite, neither built: busywork that also starts short processes and touches
  the disk; a raised count above the logical processors and two.

## 8. A job that asks for the load had none of the raised lanes at first (released in 0.11.4)

- **The rule** (`dispatch.py`, `loaded`, `_raises`, `Job.spoke`). A job's hold for its run
  raises the lanes once the job has had something on offer, a unit or a token, and from then
  for its whole run. The raise comes in the pass that has its first unit, and the usual order
  shares the raised lanes, so the newcomer has its part of them. A unit that holds the load
  raises them while it runs. A hold of a job the dispatcher does not know raises them.
- **Why:** a job says `hello` and offers its units a moment later. Raised at the `hello`, the
  lanes went to the jobs already there, and the job that asked for the load waited for one of
  their units to end. No other case is known where a job's own `hello` makes lanes.
- **What a job sees.** It is welcomed at the usual lanes and told the raised count in a
  `budget` message a moment later. A job that holds the load and never has a unit on offer
  raises nothing. The lanes stay raised between two units of the job.
- **Shown:** the scenario
  `test_a_job_that_holds_system_load_raises_the_lanes_when_it_has_a_unit_on_offer`, and
  `SystemLoad.test_a_job_that_arrives_has_a_raised_lane_for_its_first_unit`.
- **Open:** whether a service that says `"busy": "start"` should be let above the raised lanes
  (seen: 20 in use of 18).
