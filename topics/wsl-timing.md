# Priority `timing` inside WSL, and a backstop on a listed unit

Built, in release 0.23.0, version 0.23 of the text. The owner, 2026-12-20: "I would also want to implement
timing in WSL", and "Yes, cgroups", chosen over `nice`. The use at hand is the Afd work of a project of
long Python units under WSL, which is to have a backstop of 2 and priority `timing` in place of its
lock. All of it is Drover's, so it reaches a project with its pin, and needs no restart of Warden.

## 1. Before it, up to release 0.22.1

- Warden counted a WSL unit of priority `timing` (4 lanes over all jobs) and shut out system load for
  it. Drover raised nothing and gave a warning.
- A process inside WSL that left its session outlived its `wsl.exe`, and so its job.
- A listed unit had no `backstop`. It said idle lanes in `w`, and those count among the `timing`
  lanes: with `"w": 3` one such unit runs at a time.

## 2. What was measured (2026-12-20)

WSL 2, kernel 6.18, Ubuntu 24.04 with systemd, cgroup version 2, 16 processors. A probe that sleeps 5 ms and
then does a fixed piece of work, beside six busy loops, all on two processors; 2.5 s a row, one run (J-2930).

| The probe | Late, median | Late, 99% | Work, median | Work, 99% |
|---|---|---|---|---|
| Nothing beside it | 0.17 ms | 0.31 ms | 4.8 ms | 10.0 ms |
| As now | 5.07 ms | 20.7 ms | 15.0 ms | 56.9 ms |
| `nice -10` | 0.13 ms | 8.6 ms | 6.7 ms | 19.0 ms |
| `nice -20` | 0.12 ms | 5.0 ms | 5.2 ms | 14.4 ms |
| The loops at `nice 10` | 0.10 ms | 3.9 ms | 5.0 ms | 10.2 ms |
| `SCHED_FIFO` | 0.06 ms | 2.3 ms | 5.2 ms | 11.4 ms |
| **A cgroup of weight 10000, the loops in one of 100** | 0.10 ms | 0.85 ms | 4.1 ms | 7.1 ms |

Tried through `wsl.exe`, with no load: a shell enters a group it has made and all it starts is in it;
a group at the top level works beside systemd's; writing the weight in the call that makes a
unit's folder took 130 ms, and that call alone 112 ms (8 of each); a process that had left its session
was in the group after `wsl.exe` was ended, and `cgroup.kill` ended it; `cpu.stat` has the CPU time of all of it.
A user who is not root can write none of it.

**Against Windows work** (the owner, 2026-12-20, "Measure now"): the same probe for 5 s on any processor,
without and with `system-load` held (J-2982, J-2983), the projects' jobs going on beside it. One run.

| The probe | Late, median | Late, 99% | Work, median | Work, 99% |
|---|---|---|---|---|
| WSL, no load (two) | 0.16, 0.13 ms | 0.35, 0.29 ms | 3.3, 3.2 ms | 10.5, 4.8 ms |
| WSL, under load (two) | 0.14, 0.19 ms | 0.97, 0.39 ms | 9.6, 5.8 ms | 20.3, 11.7 ms |
| Windows `batch`, no load | 0.52 ms | 1.04 ms | 4.5 ms | 8.6 ms |
| Windows `batch`, under load | 8.49 ms | 127 ms | 8.8 ms | 52.2 ms |

So Windows' `batch` work and busywork, below normal priority, do not keep WSL's work from waking in time,
where they do so to Windows' own `batch` work. The work itself takes two to three times as long, as it
shares cores and clock speed: a backstop is for that. The weight is then the part that is missing. Not
measured: WSL beside Windows work of normal priority or of priority `timing`; and what WSL's `batch`
work does to Windows' `batch` work, which by these figures it goes before.

## 3. The groups

In `python/drover/start.py`: `WSL_SHELL`, `WSL_MAKE`, `WSL_END`, `WSL_CLEAR`, `weight`.

1. **Each copy of a WSL process has a cgroup,** `/sys/fs/cgroup/drover.<job's folder>.<number>`, at
   the top level. Under a group for the job, the job's weight would bound its copies'.
2. **The shell that starts the copy makes the group and enters it** before anything of the copy runs.
3. **A `timing` unit's copy has weight 10000.** A plain process has it from its start. A copy that
   lists units has it from the call that makes the unit's folder, before the unit is named, so it
   costs no start of `wsl.exe` more. The next unit's call says the weight anew. A `timing`
   unit has its copy to itself already.
4. **Any other copy's weight is 100 for each lane** its running units work on, a backstop's left out.
   With the same weight for all, a build on eight lanes would have no more than a test on one (the
   owner, 2026-12-20: "By lanes"). It is said as a unit is named, so a copy that runs several keeps
   it for a while after one has ended.
5. **What a copy leaves running goes as on Windows** (the owner, 2026-12-20: "End it", then "Same as
   Windows"): with the job, or with its copy where Drover ends that. So every copy has a group, and
   not only one with `timing` work. The call that removes the job's folder inside WSL ends and removes
   every group of the job (`cgroup.kill`), with groups made inside them.
   That project's WSL runners start much in a session of its own (`start_new_session`), to end it as
   one; a search on 2026-12-20 found nothing there meant to outlive its job.
6. **Where no group can be had** (a user who is not root, no `cpu` controller of cgroup version 2) the
   job runs as before. The shell says so on standard error, with the reason; Drover puts that in the
   process's log, and warns if a `timing` unit is concerned. What counts is whether the copy's shell
   can make the group, not what the header's `wsl` says: a distribution's own user may be root. Root
   only is the owner's choice for now (2026-12-20). For another user Drover could enter the group as root
   and then put the user on (tried), but the process would not have what WSL gives that user at its
   start.
7. **A Drover that is killed** leaves the group, and what left its session in it, as before. Nothing
   sweeps it: to end what is in a group, one has to know that its job is gone.
8. **`/tmp/drover` is open to every user,** as `/tmp` is. Made by a job of root's, it let no job of
   another user make its folder, which then failed.

## 4. A backstop on a listed unit

- `"backstop": 2` in a unit's list entry or its process's `defaults`, as on a plain process: `w` is the
  lanes it works on, the backstop comes on top, and all are granted together.
- It is not among the `timing` lanes, and the unit starts once all its lanes are free. Both were
  Warden's rules already, by the `backstop` of an offer, whoever sends it. The change is in Drover:
  the attribute, the checker, and the unit's whole weight.
- **An older Drover** refuses it in `defaults`, and ignores it in a list without a word. A process that
  lists it can look at `DROVER_SPEC`.
- With it an Afd unit says `"backstop": 2, "priority": "timing"`: three lanes, one of them of the four
  for `timing`. Four run at once on a budget of 12 with nothing else there. Since a `timing` unit has
  its copy to itself, that takes four copies of the process.

## 5. Not done

- The CPU time of a copy, from `cpu.stat` of its group, is in [wsl-cpu.md](wsl-cpu.md).
- The tests of the real groups (`test_drover.Groups`) start WSL, and so run with `DROVER_TEST_WSL=1` only,
  as the release check does.
