# Drover on Linux

Drover is to run on Linux, alone; Warden and Lookout stay Windows-only (the owner, 2026-12-26;
`owner-decisions.md`, "Making Lanes public"). **The small first release's part is built, in release
0.28.0** (section 2); **the tests run on Linux, built and in no release** (section 3); the rest
is decided and not built (section 4). What sections 1 to 3 say was read in the code and tried in
WSL on 2026-12-26.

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

## 2. Built, in release 0.28.0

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

**Tested:** `python/tests/test_posix.py`, every test Linux only; on Windows they are skipped. They
first ran under the Linux bootstrap (section 3), and pass.

**Known limits:**

- Something that left its process's session is ended when the run ends, not when its process is:
  the warning that "something it started kept its standard output ... open: that was ended" is
  true of the session at once, and of what left it only at the run's end.
- What a process left that keeps no pipe open lives on beside later processes until the run ends,
  as on Windows a copy that left by itself keeps what it left.
- A Drover ended by SIGKILL, or by its own watchdog (`os._exit`), ends nothing.

## 3. The tests on Linux, built, in no release

The owner's choices of 2026-12-26 (`owner-decisions.md`, "Making Lanes public"): `suite.py` runs
the tests natively on Linux, under a Linux-capable release, as on Windows under its own; not as a
process inside WSL of the Windows job. **The first such release is the small one of section 2,**
`spec-0.28.0`; the rest is tested under it.

- **`python/tests/bootstrap.txt` has a line for each platform,** `windows` or `linux`, its tag and
  its commit; `suite.py` takes its platform's (`bootstrap`). A missing line, the old form or a
  platform named twice ends the run, nothing run. Only the `windows` line is in the plain run's
  key (`release.plain_key`), so a move of the `linux` one costs no plain run.
- **`bin/tests` and `bin/drover`,** `sh` scripts kept LF by `.gitattributes`, start
  `$WARDEN_PYTHON`, else `python3`; `bin/drover` is what a project's CI on Linux calls. On Linux
  `suite.py` starts `sys.executable`, not the base of a venv, which has none of its packages.
- **All a Linux run keeps is in `bootstrap/linux/`,** in place of `bootstrap/`: its release's copy,
  runs, history and times.
- **Every kind of run but `--skew`** runs there: the tests, `--sim`, `--node` and `--plain`.
  `--skew` is refused with one line, and `--node` with no `node` on the PATH, on either platform.
  The release check stays Windows-only. `node.job.json` names its reporter, `spec`, which Node
  gives on Windows by itself and not where its output is no terminal.
- **A Windows-only test skips itself:** the four Warden modules (`test_warden`,
  `test_warden_clock`, `test_installed`, `test_stragglers`) as they are imported, each one skip,
  which `lanes.py` runs as such; 20 tests of `test_drover` by a `skipUnless` (16 of a process
  inside WSL, 3 of ninja's builds, 1 of a job object), the declarations of the shared services,
  and in `test_docs` the examples of `host: "wsl"`, which make that test a skip there.
- **Mended for Linux, not skipped:** `lanes.py` loads `test_warden` only on Windows and opens no
  file with `O_BINARY`; its output files fall back to the system's temporary folder; the Node
  tests start Drover by `$WARDEN_PYTHON`, else `python3`; `test_release` builds its path with
  `os.path.join`; `test_posix` closes the pipes it opened. And two faults of Drover itself,
  found by the first Linux run, which no release has yet: **a unit's standard error before its
  `done`** was lost from its record and given to the next unit, since the read off Windows took
  bytes from the pipe while `ReadPipe.idle` took the pipe as read (`lanebase/win.py`; it waits by
  `select` now, as on Windows by a read of nothing); and **`drive` never reaped a process it
  ended**, which off Windows `Popen` warns of as still running (`drover/drive.py`).

**Tried** in a clone in WSL (`/root/lanes-trial`, as root, with a venv of
`python/tests/requirements.txt`; the owner, 2026-12-26, "A clone in WSL"): `bin/tests` 338 tests,
250 pass and 88 skip; `--sim`, `--node` and `--plain` pass; `--skew` is refused. No
`ResourceWarning`. The first run, before the mends, had 41 that did not pass.

## 4. Decided, not built

- **Every process starts at `nice` 10, a `timing` unit at 0** (2026-12-26): the nearest to
  Windows' below normal, since Linux shares by weight, about a tenth of a processor beside one busy
  program at 0; the raise needs no privilege, and none is made above 0. `drive`'s `nice` 5 becomes
  10.
- **CPU time from `/proc`** (2026-12-26, with the sessions): not counted, the CPU time of a
  grandchild that has already ended.
## 5. Not yet put

- ninja's jobserver on Linux (a FIFO, ninja 1.13 or later); what `host: "wsl"` means there; a
  service's `ready.pipe` there.
