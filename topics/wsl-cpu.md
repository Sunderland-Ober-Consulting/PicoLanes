# CPU time and CPU limits inside WSL

**Built, in no release yet** (the owner, 2026-12-20: "Start WSL CPU", "Both, as on Windows", in
place of the decision of 2026-12-04, "Windows only"). All of it is Drover's and its Python module's, so it
reaches a project with its pin, and needs no restart of Warden.

## 1. Before it, up to release 0.23.0

- Drover measures no WSL process. Its plain units, and those of a copy that runs one at a time, have
  no CPU time in the history; their `cpu` limits are not enforced, with a warning.
- **A copy with `slots` gives a figure that is too low.** The Python module sends the CPU time of the unit's
  thread and, inside WSL, leaves its children out. wsl-project's `mutants` (up to 16 units at once, each
  starting compilers and tests) so has 0.01 s a unit in the history where a unit runs for 18 s.
- In the seven days to 2026-12-20 wsl-project's mutation jobs held about 234,000 lane-seconds of
  1,214,000 with almost no CPU time recorded, and its job `all` about 111,000 with none.
- No job file in wsl-project's `jobs` and `linux/batch` names a `cpu` limit (looked at the same day).

## 2. What was measured (2026-12-20)

One run, with the projects' jobs going on beside it. Each copy of a WSL process has a cgroup since release
0.23.0 (`wsl-timing.md`), and its `cpu.stat` has the CPU time of all that ran in it, also once that has ended.

| A reading of `cpu.stat` | Median | Longest |
|---|---|---|
| A `wsl.exe` for each (8) | 141 ms | 151 ms |
| The file through `\\wsl.localhost` (50) | 3.3 ms | 14.5 ms |
| A shell inside WSL that stays, asked by a line (299) | 0.5 ms | 2.7 ms |

- **A group inside the copy's group for each unit works,** with no controller enabled in it, while the process
  itself stays in the copy's. Two units side by side that burnt 0.3 and 0.9 s in a grandchild, in a session
  of its own, had 0.35 and 0.95 s, and the copy's group the sum. What a removed group used stays in the sum.
- Making and removing such a group takes 0.15 ms, and a reading from Python 0.05 ms.
- A group cannot be removed for a moment after its last process has ended: a removal has to be tried again.

## 3. The design

**Step 1, Drover: plain processes and copies that run one unit at a time.**

1. One shell for each job with WSL work stays inside WSL, started with the first copy there. Drover writes a
   group's name and has back its CPU time; the shell ends when its input closes.
2. A copy inside WSL then has a meter as one on Windows has. A listed unit's time is what the group used
   from its `run` to its `done`; the job's is that of every copy, start-up included.
3. Drover's loop does not stand still for an answer (`python/drover/wslcpu.py`). A running copy is read only
   where a limit bounds it, at the soonest that the limit could be reached, as on Windows. A `done`, and the
   end of a copy, wait for a last reading: 1 s at most, or 5 s while the shell has answered nothing yet;
   then the latest figure stands.
4. `cpu` limits of units and of the job go by it, with the rules and messages there are.
5. With no group (a user who is not root), or once the shell has ended by itself, nothing is measured, as
   before: a unit or a job with a `cpu` limit is warned of, and no unit fails for it.
6. The units of a copy with `slots` are limited by what the process reports of each, as on Windows; with no
   group they are not, with a warning. The job's limit counts the whole copy.

**Step 2, the Python module: copies that run several units at once.**

1. A unit's children go into a group of the unit's own inside the copy's (`UnitGroup` in
   `python/drover/cpu.py`): those started with `unit.popen`, and with `serve(..., children=True)` those of
   `subprocess`, as on Windows. The unit's thread is counted beside it, as before.
2. **The process enters the unit's group, starts the child, and goes back,** one start at a time. So the child
   and all it starts are there from the first, and `Popen` behaves as ever. What another thread of the process
   uses or starts in that moment counts for the unit.
3. A unit's group is removed as it ends. One in which something still runs is tried again as a later unit ends, and
   goes with the copy's group at the latest.
4. So wsl-project's `mutdrover.py`, which calls `serve` without `children`, needs that one argument, in its own
   session, beside the pin.

**Ways into the group** (2026-12-20, one run, a child that forks two at once, which burn 0.15 s each):

| Way | A start takes, one unit | Eight units at once | What was counted of 0.3 s, six tries |
|---|---|---|---|
| `Popen` alone | 0.28 ms | 1.6 ms | |
| The child's number written to the group after its start | 0.29 ms | 3.4 ms | 0.31 s once, nothing five times |
| **The process enters, starts it, and goes back** | 0.38 ms | 5.5 ms | 0.31 s each time |
| A shell in front, which enters and then runs the command | 0.43 ms | 1.4 ms | 0.31 s each time |

With the shell in front a command that is not found is exit code 127, where `Popen` raises
`FileNotFoundError`. Code between fork and exec (`preexec_fn`) was not tried: it is not safe with threads.

**Not in it:** the Node.js module, which cannot measure a unit on Windows either; a service's CPU time; rows
already in the history.
