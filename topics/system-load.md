# System load as a resource (a draft, not built)

Proposed by the owner on 2026-12-08 (`topics/owner-decisions.md`, that date). Nothing of it
is built. Sections 1 and 2 are the owner's design as the session read it; section 3 is the
session's own choices, each proposed until the owner has read it.

## 1. Why

A fault that shows only on a busy machine cannot be reproduced at will. The late `done`
(release notes of the mend, 2026-12-08) failed two full runs and no run alone. The session
then loaded the machine with bare processes, outside Warden: 40 at normal priority starved
every job (a 2 s job took 100 s), and 24 below normal priority showed nothing in 40 runs.
The owner: load is to be made under Warden, and better by Warden itself.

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

## 3. The session's choices, proposed

1. **The name and where it is asked.** `system-load` is a reserved name among the named
   resources. A job asks for it in its header's `needs`, and holds it for its whole run; a
   process or a unit may ask for it too, and it is then held while that runs. It is always
   shared: any number of jobs hold it together, and `"mode": "exclusive"` on it is refused
   by the checker.
2. **The count** is `os.cpu_count() + 2`, read when Warden starts, and never less than the
   settings' budget. It is no setting.
3. **No overdraft while it is held.** The two lanes Warden lends above the budget to a new
   small job would make 20 here; while the count is raised nothing is lent.
4. **What the jobs are told.** Each job is sent `budget` with the new count when the first
   holder comes and when the last goes, as `reload` does. A job of fixed width keeps its
   block. A service's lanes count as before.
5. **The busywork is a set of processes Warden keeps,** one for each lane of the raised
   count, started when the resource is first held and ended when it is let go (and with
   Warden). Each reads its standard input and spins one processor from the word `spin` to
   the word `rest`. No process is started or ended as lanes come and go: a process start
   costs tens of milliseconds, and the word costs none to speak of.
6. **After each dispatch Warden has as many of them spin as lanes are free** (the owner's
   "end at once"). A lane in busywork counts as free to the dispatcher, so no unit waits
   for busywork; the spinner is told to rest in the same pass that grants its lane, before
   the unit's `go` is written. There are no blocks and no clock of a quarter second: the
   number that spin changes only when a dispatch changes the free lanes. A unit runs beside
   a spinner only for the time the word takes to be read, which is to be measured.
7. **Priority:** below normal, as Drover gives every process it starts. At normal priority
   the busywork would starve the jobs.
8. **WSL:** nothing spins inside WSL. The processors are the same ones, and Warden's count
   covers both.
9. **`status` says it:** who holds the resource, the count in force, and how many lanes
   spin now. A job that holds it and hangs keeps the machine raised; `status` is how that is
   seen, and no limit is proposed.
10. **Versions.** A name with a meaning is a new field in effect: version 0.11 of the text.
    Under an older Warden the name is a plain resource and nothing spins or is raised;
    Drover says so in a warning, as it does for a service's lanes.
11. **Where the code goes.** The raised count is in `dispatch.py`, so the simulator runs it,
    with scenarios for the raise and for coming down. The busywork is in `server.py` and a
    small program beside it; the dispatcher knows nothing of it.

## 4. What it does not give

- **A unit that shares a core with busywork is slower** than beside an idle sibling thread,
  and a machine with every core busy runs at a lower clock. Both are what a real job on
  that lane would cost.
- **Only processors are loaded.** A fault that needs a slow disk, or slow process starts
  (`taskkill` takes a quarter of a second to start on a busy machine), may not show.
- **This repository's own suite runs outside Warden,** on Wardens of its own. A test here
  is put under load by running it as a job under the machine's Warden that holds
  `system-load`.

## 5. To try, once built

- The late `done`: the test of release 0.10.2's first run, on a copy of the code before the
  mend, as a job that holds `system-load`, some tens of times. Whether 18 lanes on 16
  processors make its process 0.6 s late is not known; 24 bare spinners did not.
- Coming down: how long the machine stays above its budget after the release, beside a
  project's real job.
- A second job that arrives while the count is raised, and one that holds the resource while
  another lets go.
