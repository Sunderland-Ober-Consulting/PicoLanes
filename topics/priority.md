# Priority: `batch` and `timing`

`priority` in a job's header, on a process and on a unit (`../spec/job-file.md` section 6f), version
0.17 of the text, release 0.17.0. The owner's proposal of 2026-12-11.

## 1. How it is built

- **A whole tree is raised by its job object** (`cpu.py`, `Meter.priority`): the one that each
  copy of a process has been in since CPU time is measured. Tried on this machine: a child of a
  process above normal priority starts at normal, where one below normal passes its priority on.
  With the job object's priority limit every process in it is raised at once, what it starts
  has the same, and no right beyond the user's is needed.
- **A plain process** starts raised (`run.py`, `_spawn`). **A process that lists units** starts as any
  other and is raised while a `timing` unit runs in it (`_raise`); after that its tree is put back
  to what it was and the limit is lifted, so that it may change its own priority again.
- **A `timing` unit is `exclusive`** (`Unit`), since one process can have one priority at a time.
- **The limit is in the dispatcher** (`dispatch.py`, `Settings.timing`, `timing_used`,
  `timing_bars`), beside the budget, and not a named resource: a resource gives one place for a
  unit, and this counts lanes. A unit that has to wait for it is not `ready`, and so is passed
  over like one that waits for a resource: it holds up nothing behind it, no lanes are kept for
  it, and its job takes no share for it.
- A wait for it is said as one for `timing lanes`, with a job that has them, and the default wait
  limit leaves it out as it does a wait for lanes: those lanes come free when units end.
- **System load is shut out by the resource it is** (`dispatch.py`, `offer`, `_timing_first`): what
  asks for load holds `system-load` shared, and every `timing` unit a place in it. So neither runs
  beside the other, a waiting job is told who is in the way, and the cycle check sees it. That
  `timing` goes first is a rule of its own in `_barred`: no shared hold is given while a `timing`
  unit is on offer that waits for nothing else but lanes. Without that exception a job that holds a
  resource for its run and needs load, and a `timing` unit that needs the resource, would wait for
  each other for ever. A job that asks for load in its header is held to the same rule
  (`server.py`, `_free_for`); up to release 0.17.1 any `timing` unit on offer kept it out.
- **A wait between the two is left out of the default wait limit** (`run.py`, `SPARED`,
  `_wait_counted`), also for a job that asks for load in its header and so waits to begin. Warden
  names another resource before `system-load` when a job waits for both (`server.py`, `_waits`,
  `_admit`), and that wait counts.
- A run alone keeps the limit within itself (`run.py`, `_timing_bars`).

## 2. The session's choices

They stand as they are here (the owner, 2026-12-11: "They stand").

1. A backstop's lanes are not counted: they are idle.
2. A unit that alone wants more than the limit is refused, and a `width` is cut to what is left.
3. `timing` includes what `sensitive` does under Warden; `sensitive` itself is unchanged.
4. A ninja build and a process that follows the lanes cannot be `timing`.
5. **Stands (the owner, 2026-12-11).** Nothing makes a job's own `timing` units run one by one: up to
   four of them run at once, of one job or of several. A job that wants them serial says so with
   `after`, or lists them in one process with one slot. The text says so.
6. The limit is a constant and no setting.
7. **Changed by the owner (2026-12-11).** A `timing` unit that waited did not make its own job's builds
   give lanes back. Beside a build that had four lanes, three units waited until it was over (6 s)
   in two runs of three, where `batch` units waited under 0.5 s. Now Warden says how many lanes such
   units wait for and nothing else (`dispatch.py`, `timing_lacks`; `server.py`, `lacks`), and Drover
   counts them with its other units' (`run.py`, `_own_units_first`). They waited under 0.5 s in 167 of
   172 runs, and 1 s in the others. Held up by the limit or by system load, they ask for nothing.
8. A `timing` unit that also waits for another resource does not keep system load out.
9. The two shut each other out while a unit runs or waits, not for the whole of a job whose header
   says `timing`.

## 3. Open

- Inside WSL nothing is done. Root there may use a negative `nice`, which raises a process against
  others in WSL only.
- A service runs at its own priority. A `timing` unit that waits for a service's work, as a build
  waits for the cache server, is as slow as the service.
- Several `timing` units beside each other preempt nobody among themselves.
- Not tried: what the priority does to a real measurement or to the person at the machine.
- Lookout does not show which units are `timing`; `drover status` does.
