# A tree's lock file, held by Drover: a proposal

**Not approved, and nothing of it is built.** Asked for by stride's session on 2026-12-30 (its FW-OR-51), and to be designed at
the owner's word ("Design it"), against the session's recommendation to decline for now.

## 1. What it is for

A job holds its checkout with `{"tree": "."}`, which shuts out other jobs. It does not shut out a tool that somebody runs
by hand. stride's tools and jobs exclude each other by a lock on `build/checkout.lock`. Each of its
jobs starts a service for that, a Python process that holds the lock until the job ends. Drover would hold it in its place.

**What it saves** is one process for each job, and the wait for it: 0.3 s in the median of 283 starts, 6.0 s at the most.

## 2. In the job file

```json
"needs": [ { "tree": "..", "wait": false, "lock": "build/checkout.lock" } ]
```

- **`lock`** is a path from the tree's root, with `/`. An absolute path, or one that leaves the tree, is a mistake in the
  job file. The file and its folder are made if they are not there, and the file is never removed.
- **Not with `"mode": "shared"`:** the lock is exclusive, so two such jobs would refuse each other. That is a mistake in
  the job file too.
- It needs a new version of the text, 0.34. An older Drover refuses a file that uses it. Warden is not
  changed and needs no release: the lock is Drover's, alone and under Warden alike.

## 3. What is locked

- **One byte, at offset 1073741824 (1 << 30),** exclusively. A tool tests it by locking the same byte, in Python with
  `msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)` after a seek to it. The place is fixed by the text, and no field of the job file.
- **The file's start says who holds it,** which can be read while the lock is held: one JSON object with `pid`,
  Drover's; `who`, the job as `project:job`; and `since`, as `2026-12-30 13:45:00`. It is written anew each time the lock is
  taken, and says nothing once the lock is free.
- What a job starts does not inherit the lock.

Tried on 2026-12-30 (Windows 10, Python 3.14): `LockFileEx` in one process and `msvcrt.locking` in another
refuse each other at that byte, the record is readable meanwhile, and the lock was free 4 ms after its holder was
killed. The file cannot be removed while the service's kind of lock is held, so a clean that removes `build/` has to
leave it today; Drover would open it so that this stays as it is.

## 4. When it is taken, and when given back

1. The job gets its tree and its services as today.
2. Drover takes the lock, before the first process. If it is held, Drover tries again for one second, since a
   tool's check holds it for an instant.
3. Still held, **the job is refused, whatever `wait` says,** with exit code 2 as when a tree is taken: `build/checkout.lock is held
   by another program: pid 4852, mutate.py, since 13:41:07`. `wait` is for the tree. Only a program outside
   PicoLanes can have the lock then, since every other job that would take it waits for the tree.
4. It is given back when the last process of the job has been ended, on every way out: the end, a failure,
   a limit, Ctrl+C, `drover stop`, a lost Warden. A swap of Warden does not touch it.

## 5. What it does not do

- **A job's services are not covered under Warden.** Warden starts them before it grants the tree and stops them after the
  job has gone, so one that writes in the checkout does so outside the lock, as it does outside the tree now. In a run alone the
  lock is taken before they start and given back after they end.
- **If Drover itself is killed,** Windows frees the lock and ends the job's processes at the same moment. Which
  comes first is not promised: a tool could get the lock some milliseconds before the last process is gone.
- **Windows only at first.** On Linux a job file with `lock` is refused, with a line that says so. Nobody has asked for it there.
- It knows nothing of a project's other reasons to refuse. stride's check for a mutant left in the tree stays stride's, and
  has to move into the start of its jobs before the service can go.

## 6. Considered, and not proposed

- **Taking the lock before the job asks Warden for its tree.** It would cover the services. But a job that waits for a
  tree would find the lock held by the job that has it, and be refused, or would wait out of Warden's sight.
- **Waiting for the lock when `wait` is true.** The job would hold its tree and services while it waited for a program
  that Warden cannot see or name. It can be added later without a change to files already written.
- **The offset as a field,** for projects that lock another byte already. There is no such project.
- **A command to run at the job's start and end,** in place of a lock. It is what a service is already.

## 7. What it takes

- Drover: the check of the field (`jobfile.py`), the lock (`lanebase/win.py`), and taking and giving it (`run.py`). In the spec,
  section 6 of `job-file.md`, and version 0.34.
- Tests, each on real processes: refused both ways between a job and a tool; the record; a short hold that is waited out; free
  after each way out in section 4, a killed Drover included; alone and under Warden; held through a swap; the three mistakes in a
  job file.
- stride then moves its pin, moves its mutant check, and drops the service. That is work of its own there.

## 8. To be decided

The whole is put for approval as it stands. The session's own choices in it, which the owner may want otherwise:

1. The refusal after one second even where `wait` is true (section 4).
2. Windows only at first (section 5).
3. The record in the file, in the form stride's tools read already (section 3).
4. The fixed offset (section 3).
