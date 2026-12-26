# Drover on Linux

Drover is to run on Linux, alone; Warden and Lookout stay Windows-only (the owner, 2026-12-26;
`owner-decisions.md`, "Making Lanes public"). **The small first release's part is built and in no
release yet** (section 2); the rest is decided and not built (section 3). What sections 1 and 2
say was read in the code and tried in WSL on 2026-12-26.

## 1. Where it started

Tried inside WSL (Ubuntu 24.04, Python 3.12.3, as root, kernel 6.18), on small jobs run from this
checkout, before any change. A plain run on Linux already ran alone, and said "no Warden" in its
first line: only on Windows does a run start a Warden (`drover/run.py`, `_look_and_run`), and
`Link.connect` gives none elsewhere. Plain, ordered and Droverish processes, their failures and exit
codes, `check`, `try`, `--echo json`, `--logs` and `stop` behaved as on Windows. What broke:

1. A resource of scope `project` or `machine`, and a header `needs` of a tree, ended the run BROKEN:
   `Lock` was a Windows named mutex only.
2. `_kill` (`drover/drive.py`) ended the direct child only; what it started lived on after a wall
   limit, a graceful end, `stop`, Ctrl+C and SIGTERM, and Drover said of it "that was ended".
   SIGTERM ended Drover with no summary and no `result.json`.
3. CPU limits held only where a Droverish process reports its own time; `priority` did nothing.
4. Logs went under `/tmp/drover`, which all users share.

## 2. Built (in no release yet)

- **Locks** (`lanebase/posix.py`, `FileLock`; `drover/alone.py`, `Lock`): off Windows a resource of
  scope `project` or `machine`, and a tree, is `fcntl.flock` on `drover-<hash>.lock` in
  `$XDG_RUNTIME_DIR/drover`, else `/tmp/drover-<uid>` whatever `TMPDIR` says, the user's alone (the
  owner, 2026-12-26). As the Windows mutex, it is held by a thread: a second take in the thread
  that holds it counts up, a take in another thread or process is refused. Two runs of one user
  exclude each other; two users do not.
- **A session for each process** (`drover/drive.py`, `own_session`, `in_session`, `_kill`): every
  process Drover starts off Windows, a copy, a service, its stop command and a process `drive`
  starts, has a session of its own, and is ended by its group, also after it has exited, when
  what it left keeps its output open. What is left of every session is ended at the process's
  exit (`atexit`), as a job object of Windows ends it.
- **Drover as subreaper, and SIGTERM** (`drover/__main__.py`, `_as_program`): for a run that is the
  program, Drover is the subreaper of what its processes leave, ends every session and every child
  when the run ends, and takes SIGTERM and SIGHUP as Ctrl+C: every tree ended, `result.json`
  written as interrupted, exit code 2 (the owner, 2026-12-26). Not when Drover is used as a module,
  as the tests do, where its process's other children are not its own.
- **The run's folder** (`lanebase/posix.py`, `temp_base`): `<temp>/drover-<uid>`, made 0700; one
  that is no folder, or another user's, ends the run with one line, nothing started, exit code 2.
  A file system that keeps no modes, such as a Windows drive inside WSL, shows it writable by all
  after that, and it is taken.

**Tried** in WSL as root (the second trial, 2026-12-26; its files are in
`%TEMP%\lanes-linux-trial\round2`): the first trial's jobs give the same results; two runs on one
machine resource, and on one tree, run one after the other, and `"wait": false` is refused while
it is held; after a wall limit, a background child, a child in a session of its own, SIGINT,
SIGTERM, SIGHUP and `stop` once and twice, nothing the trials started is left; SIGTERM, SIGHUP
and SIGINT end with "interrupted", exit code 2 and `result.json`; logs are in `$TMPDIR/drover-0`.
A SIGKILL of Drover leaves its processes, as expected. **Not tried as a user who is not root:**
WSL here has none.

**Tested:** `python/tests/test_posix.py`, every test Linux only. On Windows they are skipped, and
they have not run: they run once the Linux bootstrap can run the suite.

**Known limits:**

- Something that left its process's session is ended when the run ends, not when its process is:
  the warning that "something it started kept its standard output ... open: that was ended" is
  true of the session at once, and of what left it only at the run's end.
- What a process left that keeps no pipe open lives on beside later processes until the run ends,
  as on Windows a copy that left by itself keeps what it left.
- A Drover ended by SIGKILL, or by its own watchdog (`os._exit`), ends nothing.

## 3. Decided, not built

- **Every process starts at `nice` 10, a `timing` unit at 0** (2026-12-26): the nearest to
  Windows' below normal, since Linux shares by weight, about a tenth of a processor beside one busy
  program at 0; the raise needs no privilege, and none is made above 0. `drive`'s `nice` 5 becomes
  10.
- **CPU time from `/proc`** (2026-12-26, with the sessions): not counted, the CPU time of a
  grandchild that has already ended.
- **The tests run on Linux by a Linux bootstrap** (2026-12-26): `suite.py` runs them natively,
  under a Linux-capable release, as on Windows under `bootstrap.txt`'s; not as a process inside
  WSL of the Windows job. **The first such release is the small one of section 2,** tested on
  Windows as every release is and by a trial in WSL, then named as the Linux bootstrap; the rest is
  tested under it.

## 4. Not yet put

- ninja's jobserver on Linux (a FIFO, ninja 1.13 or later); what `host: "wsl"` means there; a
  service's `ready.pipe` there; `suite.py`'s Linux path and how it names its bootstrap.
