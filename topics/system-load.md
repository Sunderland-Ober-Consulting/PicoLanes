# System load as a resource

Proposed by the owner on 2026-12-08 and built that day (`topics/owner-decisions.md`, that
date). **Released in 0.11.0, the first of version 0.11 of the text.** The contract is
`spec/job-file.md` section 6d. Sections 1 to 3 are the design and the choices the owner
approved ("The choices stand, build."); section 4 is what was built, with the session's
choices in it, which the owner has read: "They stand" (2026-12-08).

## 1. Why

A fault that shows only on a busy machine cannot be reproduced at will. The late `done`
(mended on 2026-12-08) failed two full runs and no run alone. The session then loaded the
machine with bare processes, outside Warden: 40 at normal priority starved every job (a 2 s
job took 100 s), and 24 below normal priority showed nothing in 40 runs. The owner: load is
to be made under Warden, and better by Warden itself.

## 2. The owner's design

- **A resource, `system-load`, that any job can claim.** While at least one job holds it:
- **The lanes to share are the machine's logical processors and two more** (18 on this
  machine, where the settings say 12). The extra lanes are for every job, by the usual
  order: "If useful work is available, it shall fill those lanes, using normal rules."
- **Warden keeps every lane that no unit has busy,** with busywork of its own. "It never
  adds load to a fully busy system, i.e. all lanes in use means no busywork."
- **The busywork ends at once** when its lane is granted to a unit, and begins again when a
  lane falls free. The owner first said blocks of 250 ms, and then, the draft having put
  both ways: "please switch to end at once, it makes more sense."
- **When the last holder lets go, the count is the settings' budget again.** Nothing is
  ended: the running units end by themselves and the machine comes down to its budget, as
  it does after `reload` with a lower budget.
- **It is done in Warden,** not by a job of spinning units.

What follows from it, to know: while one job holds the resource, every other job runs on a
machine above its usual budget, and may show load-sensitive faults of its own.

## 3. The choices of the draft, which stand

1. **The name and where it is asked.** `system-load` is a reserved name among the named
   resources. A job asks for it in its header's `needs`, and holds it for its whole run; a
   process or a unit may ask for it too, and it is then held while that runs. It is always
   shared: any number of jobs hold it together, and `"mode": "exclusive"` on it is refused
   by the checker.
2. **The count** is `os.cpu_count() + 2`, read when Warden starts, and never less than the
   settings' budget. It is no setting.
3. **No overdraft while it is held.**
4. **What the jobs are told.** Each job is sent `budget` with the new count when the first
   holder comes and when the last goes, as `reload` does. A job of fixed width keeps its
   block. A service's lanes count as before.
5. **The busywork is a set of processes Warden keeps,** each spinning one processor from the
   word `spin` on its standard input to the word `rest`.
6. **After each dispatch Warden has as many of them spin as lanes are free.** A lane in
   busywork counts as free to the dispatcher; the spinner is told to rest in the same pass
   that grants its lane, before the unit's `go` is written. No blocks and no clock.
7. **Priority:** below normal, as Drover gives every process it starts.
8. **WSL:** nothing spins inside WSL.
9. **`status` says it:** who holds the resource, the count in force, and how many lanes spin.
   No limit on how long it is held.
10. **Versions.** Version 0.11 of the text. Under an older Warden the name is a plain
    resource and nothing spins or is raised; Drover says so.
11. **Where the code goes.** The raised count in `dispatch.py`, with scenarios; the busywork
    in the server and a small program beside it.

## 4. As built (2026-12-08)

- **The dispatcher** (`python/warden/dispatch.py`): `load` names the resource and the raised
  count; `loaded()` is true while anything holds it; `budget` is the lanes to share now, and
  stands wherever the settings' budget stood. `_overdraft_left` lends nothing while loaded.
  Two scenarios in `sim/test_scenarios.py`.
- **The server** (`python/warden/server.py`): the resource `m|system-load` is declared when
  Warden starts and is never swept. `Job.qualify` gives it for the name, whatever a job
  declares. `_budget` tells the jobs the lanes to share when they change, for `reload` too.
  `_spin` runs after each dispatch and before its `go`s are written. `state` has `load`
  (`lanes`, `usual`, `held`, `holders`, `spinning`), and its `budget` is the count in force.
- **The busywork** (`python/warden/load.py`, `Spinners`; `spin.py`): a spinner leaves when
  its standard input ends, so none outlives Warden however Warden ends.
- **Drover** (`python/drover/jobfile.py`, `run.py`, `link.py`): the checker knows the name;
  every request for it is sent shared; `status` has a line for it; `welcome` says
  `system_load`, and without it Drover says that no load is made.
- **Tests:** `SystemLoad` (eight) and `Busywork` (one) in `test_warden.py`. All fail on a
  copy of the code before, by the names that are not there.

### The session's choices in what was built, which stand

1. **Spinners are started as lanes first fall free,** not all at once: one process for each
   lane that has been free at once while the resource was held, kept until it is let go.
   The draft said one for each lane of the raised count. Fewer processes stand idle; the
   first busywork on a lane waits for a process start.
2. **Drover declares `system-load` in every `hello`,** as a machine resource of one place.
   Warden's own passes the declaration over. It is there so that a Warden from before this
   release takes the name as a resource like another and the job runs.
3. **Drover's warning under an older Warden is said for the header's `needs` only.** A
   process or a unit that asks for it there is not named.
4. **A trial Warden takes `--load N`,** the lanes to share while the resource is held. The
   count stays no setting of the machine's Warden. Without it a trial Warden of budget 2
   would raise itself to 18 and spin them, unseen by the machine's Warden.
5. **A block wider than the settings' budget is still refused,** also while the lanes are
   raised: it could never have its lanes once they come down. A unit's weight is checked
   against the largest count in force since its job began, as before.
6. **A run alone ignores the name** but for one line said: no lock is taken for it, so two
   runs alone do not shut each other out over it.
7. **The job file's `version` is not checked for it.** As with the other fields, a file
   says the version of the newest field it uses, and nothing enforces it.
8. **Warden says two lines in its log:** when system load is first held, with the holders
   and the two counts, and when it is let go, with the lanes still in use.

## 5. What it does not give

- **A unit that shares a core with busywork is slower** than beside an idle sibling thread,
  and a machine with every core busy runs at a lower clock. Both are what a real job on
  that lane would cost.
- **Only processors are loaded.** A fault that needs a slow disk, or slow process starts
  (`taskkill` takes a quarter of a second to start on a busy machine), may not show.
- **This repository's own suite runs outside Warden,** on Wardens of its own. A test here
  is put under load by running it as a job under the machine's Warden that holds
  `system-load`.

## 6. Tried on the machine's Warden (2026-12-08)

At the owner's word ("Commit, restart, try") the machine's Warden was stopped with no job
under it and started from this checkout (process 34336; it still says release 0.10.2).

- **The job:** the test that failed release 0.10.2's first run
  (`test_a_limit_ends_one_unit_and_the_others_are_run_again`), with the Drover of a copy of
  the code before the mend, 30 times one after another (each a plain process that holds a
  resource of one place), in a job whose header asks for `system-load`. The files are in
  `%TEMP%\lanes-load-trial` (`job.json`, `run.txt`, `states.txt`, `logs`).
- **System load did what it is to do.** `status`, read every two seconds: 18 lanes to
  share, one in use, 17 in busywork, for the 77 s of the job; before and after, 12 lanes
  and nothing spinning. No spinner process was left. No other job ran in that time.
- **It did not reproduce the fault: 30 of 30 passed.** Each run took 2.2 to 3.2 s, where it
  takes about 2.0 s on a quiet machine. The fault needs the process to be some 0.6 s late,
  and 17 spinning processors on 16 made it a few tenths late at most.
- **So what made the two full runs fail is not processor load alone.** Then, three
  projects' jobs filled the lanes and the suite itself ran outside Warden: real jobs start
  processes, read and write the disk and are scanned as they do. Busywork that only spins
  does none of that. This is the limit section 5 names, met on the first fault tried.

## 7. Not tried

- Beside a project's real job: the lanes raised for it, a spinner resting for its unit,
  and coming down under it.
- How long the word `rest` takes to be read: a unit runs beside its lane's spinner for that
  long. The spinner's switch interval is a millisecond; nothing was measured.
- Coming down beside a project's real job; a ninja build or a process that follows while
  the lanes are raised and lowered; a job of fixed width beside it; WSL.

## 8. A job that asks for the load had none of the raised lanes at first (2026-12-09; release 0.11.4)

Found by the timeline of a test (`cdr-summary.md`, "Found by repeated runs (2026-12-08)").
The owner: "Look into the job that arrives with nothing on offer".

- **What happened.** A job says `hello` and offers its units a moment later. A hold of
  `system-load` from the header's `needs` raised the lanes at that `hello`, and the pass
  that followed shared them: the jobs already there had units on offer and took every
  raised lane. The job that asked for the load started its first unit when one of theirs
  ended.
- **Only system load.** Lanes that are free when a job arrives were wanted by no job; the
  newcomer has them when it offers. No other case was found where a job's own `hello`
  makes lanes.
- **Shown.** A scenario on the dispatcher before
  (`test_a_job_that_holds_system_load_raises_the_lanes_when_it_has_a_unit_on_offer`): the
  lanes were six at the `hello`, with nothing of the job on offer. And a real test
  (`SystemLoad.test_a_job_that_arrives_has_a_raised_lane_for_its_first_unit`, two lanes
  raised to four, a job of eight units of 1.5 s there first): three failures of three,
  `first` beginning 1.5 s late, when a unit of the other job ended.
- **The mend, in `dispatch.py`** (`loaded`, `_raises`, `Job.spoke`). A job's hold for its
  run raises the lanes once the job has had something on offer. The raise comes in the
  pass that has its first unit, and the usual order shares the raised lanes: of two lanes
  raised, the newcomer has one and the job that was there the other. A unit that runs
  raises them as before. A hold of a job the dispatcher does not know raises them, which
  the older scenario goes by.
- **What a job sees.** It is welcomed at the usual lanes and told the raised count in a
  `budget` message a moment later, where it was welcomed at the raised count. A job that
  holds the load and never has a unit on offer raises nothing; before, it raised the lanes
  for its whole run. The lanes stay raised between two units of the job.
- **Tried.** Mended, the scenario passes and the test passed three times of three on a
  copy, and in two full runs alone. Not tried on the machine's Warden, nor beside a
  project's job.
- **The session's choices, which stand by the owner's "Commit and tag 0.11.4":** this
  rule, rather than lanes held back for a newcomer or offers sent with the `hello`; "has
  had something on offer" is kept for the job's whole run, and a token counts as a unit
  does.
