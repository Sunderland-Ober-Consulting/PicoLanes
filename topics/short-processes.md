# The processes too short to be seen

A note, asked for by the owner (2026-12-31, "Write the note"): whose the processes are that begin and end between two of
Warden's readings, the ways to catch them, what each costs, and whether it needs an administrator. **Ways A and B are built** (the owner, 2026-12-31, "Build the two cheap
improvements"; `causes.compare`, `win.interrupt_time`), and in no release yet; the rest is not. What the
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

**How to tell,** by Windows' own recorder, which this machine has. With the protection on and jobs running, in a PowerShell started as administrator (the
owner's to run):

```
New-MpPerformanceRecording -RecordTo "$env:TEMP\defender.etl" -Seconds 120
Get-MpPerformanceReport -Path "$env:TEMP\defender.etl" -Overview -TopProcesses 25 -TopPaths 25 -TopPathsDepth 4 -TopExtensions 25 -TopFiles 25 | Out-File "$env:TEMP\defender.txt" -Width 400
Remove-Item "$env:TEMP\defender.etl"
```

The report names folders and files of every project, so it stays out of this repository. What the antivirus is then to leave alone is a matter of security, and
the owner's to decide and to set.
