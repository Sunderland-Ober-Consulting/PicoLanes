# A tree's lock file, held by Drover

Asked for by stride's session on 2026-12-30 (its FW-OR-51), designed at the owner's word ("Design it") and built at it ("Approve,
build it"), against the session's recommendation to decline for now. In release 0.34.0. **The contract is `spec/job-file.md` section 6;**
this is how it was reasoned. The code is `python/drover/lockfile.py`.

## 1. What it is for

A job holds its checkout with `{"tree": "."}`, which shuts out other jobs. It does not shut out a tool that somebody runs
by hand. stride's tools and jobs exclude each other by a lock on `build/checkout.lock`. Each of its
jobs starts a service for that, a Python process that holds the lock until the job ends. Drover holds it in its place.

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
  taken, and says nothing once the lock is free, though it stays there.
- What a job starts does not inherit the lock.

Tried on 2026-12-30 (Windows 10, Python 3.14): the lock was free 4 ms after its holder was killed. The file cannot be removed
while it is held, so a clean that removes `build/` has to leave it, as with the service. Built with `msvcrt.locking`, as
stride's tools do it, and not with `LockFileEx`, which was tried too and is refused by the other likewise.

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

## 7. The session's choices

Named as such in the proposal, and approved with it: the refusal after one second even where `wait` is true; Windows only at first;
the record in the file, in the form stride's tools read; the fixed offset.

**In building it,** not in the proposal: in a run alone the tree itself is given back after the services have ended, and not before them, for a
job with a lock file: another job that got the tree meanwhile would be refused for the lock.

stride's own part: its pin, its check for a mutant moved into the start of its jobs, and then the service dropped.
