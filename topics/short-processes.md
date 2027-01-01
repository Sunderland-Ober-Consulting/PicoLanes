# The processes too short to be seen

A note, asked for by the owner (2026-12-31, "Write the note"): whose the processes are that begin and end between two of
Warden's readings, the ways to catch them, what each costs, and whether it needs an administrator. **Ways A and B are built** (the owner, 2026-12-31, "Build the two cheap
improvements"; `causes.compare`, `win.interrupt_time`), in release 0.36.0; the rest is not. What the
readings are is in [brake.md](brake.md) sections 9 to 11, where these processes are the `unseen` of a snapshot: 2.2 processors on the
average of 28 hours while the brake was on.

## 1. What was found

Three samples of 35 to 40 s on 2026-12-31 about 13:25, five or six jobs running, 13 to 14 of 16 processors busy. The table of processes was read each
50 ms, and what slower readings would have seen was worked out from the same readings. In processors:

| | Sample 1 | Sample 2 | Sample 3 |
|---|---|---|---|
| Unseen, by readings 2 s apart, as a snapshot compares them | 0.86 | 1.25 | 1.34 |
| by readings 1 s apart | 0.78 | 0.77 | 1.04 |
| by readings 250 ms apart | 0.65 | 0.61 | 0.88 |
| by readings 50 ms apart | 0.56 | 0.45 | 0.60 |
| Interrupts and the kernel's deferred calls, which belong to no process | 0.45 | 0.29 | 0.40 |

- **A quarter to a half of the unseen is no process at all,** but interrupts. `brake.md` section 10 had 0.26 for them.
- **The short processes are mostly the jobs' own.** Of what processes used that lived for under 2 s, a job had 0.53 of 0.54 processors in sample 2,
  and 0.45 of 0.61 in sample 3; there Claude sessions had 0.05, and 0.11 had no owner that could be told, mostly programs of the same names as
  the jobs'. Sample 1 has no owners, for a fault in the script.
- **They are what units start:** the programs under test, `conhost.exe` and `wsl.exe` by the hundred, compilers.
- **What is a unit's is counted already:** a unit's CPU time is its job object's, which has the processes that have ended. So these are not load that
  nobody knows of; they are only missing from the snapshot.
- **What stays unknown** at 50 ms, interrupts taken off, is 0.1 to 0.2.

**How far this goes:** two minutes of one day. Warden's own snapshots of that hour had 1.5 unseen on the average, and those of 03:45 to 04:59 the same day 2.8;
what those were is not shown by this. Windows counts CPU time by the clock's ticks, so a single process of some ms may have none or too much, and only sums
mean anything.

## 2. The ways

| Way | What it gives | Cost | Administrator |
|---|---|---|---|
| **A. Add up the readings between.** Warden reads the table each second and compares the ends of 2 s; what a process used that was in the middle reading alone is dropped | 0.1 to 0.5 processors more are seen, with their owner | None: the readings are there | No |
| **B. Say interrupts by themselves** | 0.3 to 0.5 processors get a name | One more call a reading, 0.05 ms | No |
| **C. Read each 250 ms** while the load is near the brake's mark | With A, 0.1 to 0.2 more than each second | 14 to 16 ms a reading at some 600 processes: 6% of a processor, for 1.5% now | No |
| **D. The kernel's own events** (Event Tracing, `Microsoft-Windows-Kernel-Process`) | Every process, however short: its parent at the start, and at the end the processor cycles it used | Not measured | **Yes.** Tried: this account is of the group Performance Log Users and may open a session, but to have these events in it was refused |
| **E. The audit of process creation** (events 4688 and 4689) | Every process and its parent, no CPU time | Two entries in the Security log for each process | **Yes,** and it is a setting of the whole machine |
| **F. WMI's trace of process starts** | Every start, no CPU time | A service of its own (`WmiPrvSE.exe`) works for each | Did not start here ("Call cancelled"); why was not looked into |
| **G. A job object around each Claude session,** as Drover has around a unit | The exact CPU time of all that a session starts from then on, short ones too; no names | Next to none | No. But it reaches into processes that are not ours, and cannot be taken off again. Not tried |

- **D is the only one that misses nothing,** and Warden does not run as an administrator, so it would take a second program that does. An administrator can
  also give an account the right to one provider's events; that is not tried.
- **G would answer little:** the sessions' short processes were 0.05 of a processor.

## 3. What the session recommends

1. **A and B, in Warden: built.** They changed what `unseen` means in `spec/monitor.md` section 8e, and B added the member `interrupts`, which Lookout
   shows in a line of its own. The call for B takes 0.05 ms. Tried on this machine for 15 s with 7.3 processors busy: 1.25 unseen by the ends alone,
   0.94 with the reading between, and interrupts 0.09.
2. **C only if** the snapshots with A and B still have much unseen.
3. **Not D to G.** They are for finding strangers, and in the two samples that have owners there were few.

**It makes nothing faster.** It names load that is mostly the jobs' own.

## 4. Seen on the way: the antivirus

`MsMpEng.exe` was in every one of Warden's 104 snapshots of 2026-12-31 from 10:00 to 13:28, with 3.3 processors on the average of those from 10:00 and 1.4 of those from
13:00, and in none of the 96 from 03:45 to 04:59. `brake.md` section 10 found it in none either. **The owner turns its real-time protection off in Windows' settings, and Windows turns it on again after some hours** (the owner, the same
day), which fits. So it is most likely the files the jobs write and the programs they build, looked at as they are made; which, is not known. While it works it
is more than all the short processes. 

**Recorded for an hour** by the owner, 2026-12-31 15:12 to 16:12, with Windows' own recorder, and read beside Warden's history. The machine was idle for the first ten minutes.

- **What it costs:** 1.6 processors on the average of Warden's 164 snapshots of that hour, a tenth above 2.6, 4.4 at the most. Of stride's own runs, which note it, those with
  the protection off had 0.00 and the one with it on 1.73 (`defender: cpu:` in its logs).
- **The scans themselves took 971 s,** by their durations: 0.27 processor over the hour, and at most 0.33 over the fifty busy minutes. So most of the CPU time is not in the scans
  the recorder times. What it is, is not known, and how far an exclusion of a folder lessens it cannot be said beforehand.
- **Where the scans' time went:** the checkouts' folder `D:\wc` 48%, Warden's `C:\lt` 30%, the user's own folder 18%, all else 4%.
- **Neither of the two was excluded then.** stride's documents name both as the machine's setup; its probe found both scanned at 15:42. Its survey of
  2026-11-17 has the exclusions as `D:\OCP\wc` and below, where the checkouts were then and which is no more. The list itself is read only by an administrator.
- **What an exclusion is worth is not shown.** That survey found no gain in a run's time, in a comparison it calls confounded, and a run with both folders excluded still had 0.97 processor.
- One file stands out: the log of the broker of desktops was scanned 3,789 times, 32 s, which looks like a scan for each line written. The broker is
  not this repository's.

**Again with both excluded** (the owner set it and removed the obsolete entries), 16:31 to 19:18 the same day. The mix of jobs was another, so only what is
far apart says anything:

| | Before | After |
|---|---|---|
| Recorded, and lane-hours of jobs in it | 60 min, 8.7 | 167 min, 28.3 |
| Scans, seconds for each lane-hour | 112 | 36 |
| of them in the two folders | 87 | 2.5 |
| The antivirus while the brake is on, processors: mean, and the highest | 1.6, 4.4 | 1.2, 4.3 |
| Beside stride's runs, processors | 1.73 (one run) | 0.85 to 1.31 (four runs) |

- **The exclusions hold,** and the scans of the two folders are all but gone. **The CPU time fell by a quarter only:** the scans are now 0.1 of a processor, so
  1.1 of the 1.2 is not in them.
- **What is likely of the rest:** the watching of processes and what they open. stride measured it for git on 2026-11-21, with the two folders excluded, in alternating
  rounds of one test that starts some 5,900 git processes: 59 to 68 s of the antivirus without an exclusion of git's own program, 19 to 22 s with one, 65 to 71 s once it
  was taken off (its Task 96.23). The test itself took as long either way.
- **The scans left** are in the user's folder: the sessions' own records and outputs, and the broker's log (16,064 scans, 142 s in all).

**To record again,** in a PowerShell started as administrator, with the protection on and jobs running (an hour gave 1 GB, and its report took some ten minutes):

```
New-MpPerformanceRecording -RecordTo "$env:TEMP\defender.etl" -Seconds 600
Get-MpPerformanceReport -Path "$env:TEMP\defender.etl" -Overview -TopProcesses 25 -TopPaths 25 -TopPathsDepth 4 -TopExtensions 25 -TopFiles 25 | Out-File "$env:TEMP\defender.txt" -Width 400
```

The report names folders and files of every project, so it stays out of this repository. What the antivirus is to leave alone is a matter of security, and
the owner's to decide and to set. Whether it helped is read from Warden's snapshots before and after, no recording needed.

**Git's own program is excluded too** since 2026-12-31 23:15 (the owner; that of Git for Windows and that of SmartGit, `mingw64\bin\git.exe` and `cmd\git.exe` of each), and the
machine started anew at 2027-01-01 00:13. **Compared on 2027-01-01** (the owner, "Compare it"), all snapshots of both stretches, each taken with the brake on and 14.2 processors busy on the average:

| | Before, 2026-12-31 16:31 to 19:18 | After, 2027-01-01 00:30 to 02:36 |
|---|---|---|
| Snapshots | 620 | 481, and none later that morning: the brake was not on |
| The antivirus, processors: mean, median | 1.13, 1.07 | 0.97, 0.88 |
| nine in ten below, and the highest | 1.93, 4.3 | 1.92, 5.6 |
| Means of its half hours | 0.87 to 1.23 | 0.29 to 1.24 |
| Beside stride's runs | 0.85 to 1.31 (four runs) | 0.28 to 1.78 (six runs) |

- **No gain is shown.** The mean is a seventh lower, and the figure moves more than that by itself from one half hour to the next, with other jobs in each stretch. (The 1.2 above was of 212
  of the first stretch's snapshots.)
- **It does not show that there is none:** stride's own test, the same work with and without, had the antivirus at a third for a job that starts git by the thousand. In the
  snapshots git itself has 0.02 to 0.03 of a processor, so there is little git at most times.
- **The protection was on throughout:** it is missing from 21 snapshots, one or a few at a time, as a process is that used too little to be listed.

To compare again, from `python/`; an answer has the last 200 of its stretch, so it is asked for in parts:

```python
import time
from drover import monitor

at, end, got = time.mktime((2027, 1, 1, 0, 30, 0, 0, 0, -1)), time.time(), {}
while at < end:
    answer = monitor.history(None, "causes", start=at, end=min(at + 600, end), earlier=True)
    got.update((s["at"], s) for s in answer["causes"])
    at += 600
used = [sum(p["busy"] for p in s["processes"] if p["name"] == "MsMpEng.exe") for s in got.values()]
print(len(used), sum(map(bool, used)), sum(used) / max(1, len(used)), max(used, default=0))
```
