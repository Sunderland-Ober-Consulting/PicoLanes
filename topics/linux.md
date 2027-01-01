# Drover on Linux

Drover is to run on Linux, alone; Warden and Lookout stay Windows-only (the owner, 2026-12-26;
`owner-decisions.md`, "Making PicoLanes public"). **The small first release's part is built, in release
0.28.0** (section 2); **the tests run on Linux, and priority and CPU time are measured there,
in release 0.29.0** (sections 3 and 4). What sections 1 to 4 say was read in the code and
tried in WSL on 2026-12-26.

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
  `/tmp/drover-<uid>` whatever `TMPDIR` or `XDG_RUNTIME_DIR` say, the user's alone, made and
  checked at the run's start: one that cannot be had ends it with one line, nothing started, exit
  code 2 (the owner, 2026-12-26; 2026-12-27, the review of 0.29.0, DE-2/LX-7: it was
  `$XDG_RUNTIME_DIR/drover` first, which a terminal's run has and cron's does not). As the Windows mutex, it is held by a thread: a second take in the thread
  that holds it counts up, a take in another thread or process is refused. Two runs of one user
  exclude each other; two users do not.
- **A session for each process** (`drover/drive.py`, `own_session`, `in_session`, `_kill`): every
  process Drover starts off Windows, a copy, a service, its stop command and a process `drive`
  starts, has a session of its own, and is ended with its session, also after it has exited,
  when what it left keeps its output open: its leader's group, then every process `/proc` shows
  in the session, a few rounds, since one may have made a group of its own in it, as `timeout`
  and `set -m` do (the review of 0.29.0, LX-2; it was the leader's group alone). What is left of
  every session is ended at the process's exit (`atexit`), as a job object of Windows ends it;
  a session that a reading finds empty is forgotten first, so that its number, free by then, is
  not killed at the end (LX-3).
- **Drover as subreaper, and SIGTERM** (`drover/__main__.py`, `_as_program`): for a run that is the
  program, Drover is the subreaper of what its processes leave, collects what of it has exited at
  each reading of `/proc` (`posix.reap`; the review of 0.29.0, LX-1: it was a zombie, which
  `kill -0` takes for running, until the run ended), ends every session and every child
  when the run ends, and takes SIGTERM and SIGHUP as Ctrl+C: every tree ended, `result.json`
  written as interrupted, exit code 2 (the owner, 2026-12-26). **A signal that comes while the job
  is being ended is passed over** (`run.ENDING`; the review of 0.29.0, LX-8), since it broke the ending
  off; one before the job begins ends the run with exit code 2 and no traceback; once the terminal
  has gone, output goes to `/dev/null`; and a signal that was ignored when Drover started stays so,
  as `nohup` has it. A child that cannot be ended within 5 s, as another user's, is named and left
  (`end_children`; LX-9). **A second Ctrl+C during the ending** cuts
  it short, as on Windows (the owner, 2026-12-31; since release 0.36.0): the sessions the run started are killed first, by a thread, since what the signal
  interrupted may hold their lock, and `result.json` may be missing. One within half a second of the first is passed over, since a
  wrapper may pass one key press on twice; so are SIGTERM and SIGHUP, and any signal once the last of the run is being killed. Not when Drover is used as a module,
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
- A Drover ended by SIGKILL ends nothing. Its own watchdog ends each session's first process group, and not
  a group made inside it.

## 3. The tests on Linux, in release 0.29.0

The owner's choices of 2026-12-26 (`owner-decisions.md`, "Making PicoLanes public"): `suite.py` runs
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
  The release check runs `bin/tests` in the clone as a step of its own (2026-12-27, "A step in
  release-check"; `releasing.md`). `node.job.json` names its reporter, `spec`, which Node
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
  `poll` now, as on Windows by a read of nothing); and **`drive` never reaped a process it
  ended**, which off Windows `Popen` warns of as still running (`drover/drive.py`).

**Tried** in a clone in WSL (`/root/lanes-trial`, as root, with a venv of
`python/tests/requirements.txt`; the owner, 2026-12-26, "A clone in WSL"): `bin/tests` 338 tests,
250 pass and 88 skip; `--sim`, `--node` and `--plain` pass; `--skew` is refused. No
`ResourceWarning`. The first run, before the mends, had 41 that did not pass.

## 4. Priority and CPU time, in release 0.29.0

The owner's choices of 2026-12-26 (`owner-decisions.md`, "Making PicoLanes public"), tried in the
clone in WSL as root.

- **A copy's tree is metered from /proc** (`lanebase/posix.py`, `ProcMeter`; `cpu.tree_meter`),
  where Windows has its job object: its session, as `scan` reads every process's own CPU time
  with what it has collected of its children. Each process's figure is kept as last seen, also
  once it has gone; one collected by a process of the session went into that one's, and is not
  counted twice. **One thread of the run reads every metered session every half second**
  (`Reader`, `EVERY`), and a unit's end and the job's total read once more. A limit's check goes by the last
  reading (`ProcMeter.latest`; the owner, 2026-12-31; the review of 0.29.0, LX-11): the loop checks at each pass,
  and a unit that printed all the time had `/proc` walked up to 50 times a second. As a
  copy exits it is read once more before it is collected (`ProcMeter.last`, by `waitid` with
  `WNOWAIT`), so its own last half second is counted. `cpu` limits and the job's are enforced as
  on Windows. **Not counted:** a process that lived and went between two readings and that no
  process of the session collected; one that left the session. A process inside WSL keeps its
  cgroups (`wslcpu.py`), and a Droverish process that runs several units at once reports their
  time itself, as on Windows; `process.py` meters no unit's children off Windows and WSL.
- **Below normal is `nice` 10, normal 0; none is made above 0.** A plain process is set to its
  level just after its start: 10, or 0 for one of priority `timing` or a `sensitive` process. A
  Droverish copy starts at 0, since a user may lower a process and not raise it back, and its
  tree goes to 10 for good once its process has listed and none of its units left is `timing`
  (`Runner._lower`, `Copy.lower`); a later copy of it starts at 10. Each reading lowers what its
  session has above its level, so what a process starts in its first instant is at 0 until the
  next. **Every thread is set** (`posix.lower_threads`; the owner, 2026-12-27, "Every thread";
  the review of 0.29.0, LX-4): a nice is a thread's, and threads made before the lowering, a
  runtime's workers, kept 0 when only the process's first thread was set. `raise_to` does nothing off Windows. `drive` lowers its process the same way; its
  `preexec_fn` is gone.
- **Found by the plain run:** a test's made-up clock had been read for a cached pass over /proc,
  and every pass after it, in one process of every test, was that one's; a pass stamped ahead of
  the clock is not taken, and the reader waits on an event of its own, not `time.sleep`.

**Tested:** `test_posix.Meters` and `test_posix.Levels` (10 tests; one, a process raised by root and
lowered by the next reading, as root only), and seven tests of `test_drover.Run` of CPU time and
limits that were Windows only (`METERED`). All but the test of a pass stamped ahead, added after
the plain run, failed on the code before, on a copy in the clone.

## 5. A ninja build, in release 0.34.3

Built 2026-12-31 (the owner: "Let's tackle other work that we could start now").

- **The jobserver is a fifo** (`drover/builds.py`, `FifoSemaphore`), a token a byte that lies in it,
  as GNU make 4.4 has it and ninja 1.13 reads it: `--jobserver-auth=fifo:PATH` in `MAKEFLAGS`. The
  thread that waits for tokens is the one of Windows (`Semaphore`), which holds what the two share.
  What the runner does with the tokens is the same code on both.
- **That thread stands in a read that blocks.** Windows hands a token that is given back to who waits for it;
  a fifo does not, and ninja looks for a token for its next edge right after it has put one in. A thread that waited by
  `poll` and then read was woken 18 times and had 2 or 3 tokens, the most of them at the build's end; one already in its read had
  all three within half a second, in each of four tries, two of them beside other work. By `poll`, units that waited for a
  lane got none until the build was over. It is still a race: a token it loses it gets at a later edge's end.
- **A signal calls that thread off,** SIGURG, sent to it alone, with a handler of C's that does nothing: a read of a fifo
  ends by nothing else. It is sent again every 2 ms until the thread is back, as one that comes before the read is lost.
- **It is `js-<pid>-<random>` in `/tmp/drover-<uid>`,** the folder of the user's locks, 0600, and not
  in the run's folder: `MAKEFLAGS` is split at its spaces, which a `TMPDIR` may have. It goes with
  the build. A Drover ended by SIGKILL leaves it, a file of no size that nothing cleans up.
- **Drover holds it open for reading and writing,** so that it opens with no ninja there, and the
  tokens in it stay as one ninja closes it and the next opens it.
- **Ubuntu 24.04's own ninja is 1.11.1,** which ignores a jobserver: its build is ended at two edges at
  once, as on Windows. It is a plain process with a `width` until there is a newer one.

**Tested** by `test_drover.Ninja` and the three tests of a build beside a tool that follows, on Linux as on
Windows, with the stand-in ninja (`fixtures/fakeninja.py`), which opens the fifo as ninja's documentation
says, and with a real one, 1.13.2 from PyPI (`/root/lanes-venv/bin/ninja`, the owner, 2026-12-31, "Install ninja"):
a toy build beside units, and one that first brings its manifest up to date. The two tests find a
ninja beside the Python that runs them, so the release check's Linux step has them too. They showed the fault of `poll`,
which the stand-in, slower between its edges, did not. Before that they failed at first for the fixtures' clock and not for the
build: `/proc` rounds a process's start down to 10 ms, so an edge was noted as begun some ms before the one it followed had
ended.

**Tried on a real project** (2027-01-01; the owner, "Run all three steps"): PELoader's commit `a9f886a` in a fresh clone in WSL, with Drover of 0.36.0,
alone at a width of 4, the whole of it a unit of four lanes under the machine's Warden.

- **Its own builds,** gcc and clang by ninja 1.11.1 with a fixed `-j`, from a clean tree: 47 s by Warden's rules and 46 s the older
  way (`DROVER_ALONE_RULES=own`), one run each, and the same outputs to the byte.
- **The same code as two builds with `tool: "ninja"`,** ninja 1.13.2, both at once beside 16 short units and a wide one: three rounds, some 380 edges a build, all
  passed; never above four lanes, looked at each 20 ms; no token file and no process left. Beside a wide unit of two lanes it took 45 s, all four lanes
  in use nearly throughout, and that unit began some 8 s after it was ready.
- **Its whole Linux job,** `batch/linux.job.json` with `/mnt/c` hidden: 54 processes, 1,392 units, all passed at the first try, in 770 s.
- **Found: a unit that cannot fit beside the job's builds starves them.** With the wide unit at three lanes the round took 66 s: two builds keep a lane each, so three of four were never
  free, and for some 50 s two lanes stood idle. While a unit of the job waits for lanes alone, its builds are offered no token
  (`Builds.own_units_first`; the older way, since removed, did the same), whether or not it could fit. By the code it is so under Warden and on Windows too, where the
  lanes may go to other jobs; seen here alone. **Mended** the same day in Drover ("Mend it"; `design-server.md` section 4.5), in release 0.37.0. Shown on the set clock
  (`test_drover_clock.BesideBuilds`), and by that round again on the mended code ("Repeat it", the same day): 42 s, all four lanes in use from the builds' start
  nearly to the end, and the wide unit began as the first build ended.

These builds are short, a minute at most. A long one was not tried.

## 6. Decided and not built: where a run goes alone

The owner, 2027-01-01 (`owner-decisions.md`, "Making PicoLanes public"): alone by force on Linux CI and inside WSL, and nowhere else, with a short note where `--alone` was not given; a Mac is to have
Warden, and any other Linux is as a Mac. **Today every system but Windows goes alone** (`supported.WARDEN`). A Drover started inside WSL has a width of its own, beside the budget of the
Windows Warden, which sees it only as load. To keep one within the budget, it is run as a unit of N lanes of a Windows job, with `--width N`. A process with `"host": "wsl"` in a job run on Windows
is under Warden as any other.

## 7. Not yet put

- What `host: "wsl"` means on Linux (such a job file is refused); a service's `ready.pipe` there.
