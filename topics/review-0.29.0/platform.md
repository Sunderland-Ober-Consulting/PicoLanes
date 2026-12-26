# Review of PicoLanes at 6ba7445: Linux and the platform layer (reviewer LX)

Read only. Nothing was run but one probe of a pure function (below). Files at `6ba7445`.
Probe: `%TEMP%\...\scratchpad\review\probes\LX\meter_accounting.py`
(feeds `ProcMeter.take` fixed readings; level 0, so no `setpriority`, no /proc, no process).

## 1. Verdict

The Linux layer is small, careful and mostly correct in what it set out to do: the lock, the
user's folder, the /proc parser and the meter's accounting hold up (the probe agrees on three
of four cases). Its weak points are where a Linux mechanism does less, or more, than the Windows
mechanism it stands in for. **Drover as subreaper never reaps what it adopts**, so zombies pile up
for the whole run, and to `kill -0`, `pgrep` and /proc a daemon a test killed still looks alive.
**A session is metered whole but ended by its leader's process group only**, so a group made
inside it (`timeout`, `set -m`, `setpgid`) lives through a CPU or wall limit. **Pids in
`_groups` go stale** and are SIGKILLed at exit, whoever has the number by then. **`nice` is a
weak stand-in for below normal**: it acts per thread, only within an autogroup, and Drover gives
every copy a session (and so an autogroup) of its own. **A run's width comes from
`os.cpu_count()`**, the host's processors, inside a container with fewer. **The lock folder
depends on the environment**, so two runs of one user can both hold a machine resource. The
Windows changes since 0.21.2 (the keeper, `copy_handles`, the POSIX `ReadPipe` read) are sound.

## 2. Findings

### LX-1 major: the subreaper never reaps; adopted orphans stay zombies until the run ends
- Where: `python/drover/__main__.py:259` (`posix.subreaper()`); `python/lanebase/posix.py:197-216`.
  The only reaping of an adopted process is `end_children`, after `run_job` returns. Nothing in
  `python/` handles SIGCHLD or calls `waitpid` during the run (grep).
- Scenario: a unit's script starts a daemon that leaves its parent: `( srv & echo $! >pid )`,
  `redis-server --daemonize yes`, `ssh-agent`, `gpg-agent --daemon`, a double fork. It is
  reparented to Drover, the subreaper. When the test kills it, it becomes Drover's zombie and stays
  one. `kill -0 $pid`, `pgrep`, `psutil.pid_exists`, `start-stop-daemon --retry` and an `assert
  no stray processes` all see it as running, so a test that kills its daemon and waits for it to
  go waits until its wall limit. Each zombie also holds a pid against `pids.max` (a container's
  `--pids-limit`, or systemd's `TasksMax`) until the run ends. The same holds when Drover is PID 1
  of a container, which is the usual reason for `tini`.
- Confidence: confirmed (code; zombies answer `kill(pid, 0)` and keep their /proc entry).
- Mend: in the `Reader` thread (or on SIGCHLD), reap the children of Drover that `/proc` shows in
  state Z and that are **not** Popen children of Drover's own. Reaping one of those would make
  its exit code 0: CPython's `Popen._try_wait` sets `sts = 0` on `ChildProcessError`. Before
  reaping a zombie, read its ticks into its session's meter (see LX-12). Test: a plain unit runs
  `sh -c '( sleep 60 & echo $! > P ); sleep 0.2; kill $(cat P); for i in $(seq 50); do kill -0
  $(cat P) 2>/dev/null || exit 0; sleep 0.1; done; exit 1'` under `python -m drover run`. It fails
  on the code as it stands.

### LX-2 major: a copy's session is metered whole and ended only as its leader's process group
- Where: `python/lanebase/posix.py:129-146` (`os.killpg(popen.pid, sig)`), `:229-264` (`scan`
  groups by **session**), `ProcMeter.end` `:346-348`, `python/drover/start.py:140-142`,
  `python/drover/drive.py:83-89`.
- Scenario: a plain process `sh -c "timeout 300 ./slow_test"` with `"wall": 10`. Coreutils
  `timeout` calls `setpgid(0, 0)` unless `--foreground`, so `timeout` and `slow_test` are in a
  second process group of the same session. At 10 s, `copy.end()` → `ProcMeter.end()` →
  `killpg(leader)` ends `sh` only. `timeout` and `slow_test` run on, still holding stdout. After
  `HELD_OPEN` the copy is marked over with the warning "that was ended", which is not true. They
  keep running beside later units until the run ends (when `end_children` finds `timeout`,
  adopted), and in module use they are never ended. The same holds for a CPU limit: the meter
  counts the second group (it is in the session), so the processes that went over the limit are
  the ones that are not ended. It also covers a shell with `set -m`, `os.setpgrp()`, Python
  3.11's `process_group=0`, and any test harness that kills its own trees by group.
- Confidence: confirmed (code; `killpg` reaches one group, a session can hold many).
- Mend: `end_group` ends the **session**: `killpg`, then SIGKILL to every pid that `scan(0)` finds
  with that sid, repeated until none is left (a few rounds). Test: start `sh -c 'timeout 60 sleep 60
  & wait'` with `own_session()`, call `_kill`, and assert that the `sleep` is gone. It fails today.
- **Pushback on a decision:** "Sessions and a subreaper" says "ended with its group". The session
  is what the decision holds a tree by, and what the meter counts.

### LX-3 major: stale pids in `_groups` are SIGKILLed at exit, whoever has the number by then
- Where: `python/lanebase/posix.py:115-123` (added at each start), `:143-145` (dropped only when an
  `end_group` finds no group), `:149-158` (`end_all_groups`, at exit and from `cmd_run`).
- Scenario: a copy that exits by itself and is never ended keeps its pid in `_groups` for the whole
  run. Once its session is empty its number is free (Linux keeps a pid only while it is in use as
  a pid, a pgid or a sid). On a host with `pid_max` 32768 (kernels whose systemd does not raise it:
  RHEL 8, Debian 10, containers on them), a long build or test run wraps the pids. At the run's
  end, `killpg(n, SIGKILL)` goes to whatever group of the same user has number `n`: another Drover's
  copy (each is a group leader), a shell's job, an editor. Each of N stale numbers has a fair
  chance against the user's live pgids, and the kill is SIGKILL.
- Confidence: confirmed that the entries persist (code). The reuse needs a pid wrap within one run.
- Mend: drop an entry once its leader is reaped and a reading finds its session empty. No number
  is reused while any member lives, so what is left in `_groups` is then always live. Test: a copy
  that exits with nothing left; after one `EVERY`, its pid is no longer in `posix._groups`.

### LX-4 major: `nice` is set on one thread; threads a process made before its lowering stay at 0
- Where: `python/lanebase/posix.py:309-314` and `:390-395` (`os.setpriority(PRIO_PROCESS, pid,
  …)`), `python/drover/start.py:517-530`.
- Scenario: on Linux the nice value belongs to a thread. `setpriority(PRIO_PROCESS, pid)` changes
  only the thread whose id is `pid` (setpriority(2), BUGS), and a new thread takes its creator's
  value. A Droverish Node or JVM copy is lowered "once its process has listed". By then V8's
  worker threads, or a JVM's GC, JIT and application threads, exist at 0 and stay there. Each
  reading looks at field 19 of `/proc/<pid>/stat`, the main thread's, sees 10 and does nothing.
  A plain `java`/`gradle`/`mvn`: the java launcher starts the JVM's main thread within its first
  milliseconds. Drover lowers it only after `meter.add` and a full `/proc` pass (`lower` →
  `read(fresh=0)`), so the whole Java program can run at 0. `test_posix.Levels` reads `os.nice(0)`
  in the main thread, so it cannot see this.
- Confidence: mechanism confirmed (kernel semantics and code). Which runtimes lose the race:
  suspected. Settle it with a unit that starts a busy thread before it lists, then reads the
  nice of each `/proc/self/task/*/stat` after it is lowered.
- Mend: at `lower`, and for each pid new at a reading, set every tid in `/proc/<pid>/task/`.
  For a plain process, start it from one Drover thread that is itself at 10: fork takes the
  calling thread's nice, so the child begins low and runs no code before exec. **Pushback on a
  decision:** "Lower it after start" was chosen over "starting each such process from a thread
  of Drover's kept at 10". Its reason ("what it starts in its first instant is at 0 until the next
  reading") holds for processes and not for threads, which no reading lowers.

### LX-5 design: a session per copy gives each copy an autogroup of its own, against which `nice` does nothing
- Where: `posix.session()` `:109-112`, used for every copy; `topics/priority.md`, the Linux part.
- Scenario: with `kernel.sched_autogroup_enabled=1` (the default in Ubuntu, Debian and Fedora
  kernels), for tasks whose cpu cgroup is the root one, `setsid` makes a new autogroup, and "nice
  … has an effect only for scheduling relative to other processes executed in the same session"
  (sched(7)). So each copy is a group of weight 1024 whatever its nice, nice 10 does nothing
  against the desktop's sessions, and twelve copies get twelve shares where one terminal gets one:
  the opposite of below normal. Where systemd's cpu controller does reach the user's scopes, nice
  counts only inside the terminal's scope. WSL's own trial (wsl-timing.md section 2) put the probe
  and the loops in one session, so it could not show either effect.
- Confidence: suspected for a given machine. Settle it with
  `cat /proc/sys/kernel/sched_autogroup_enabled`, the copy's `/proc/<pid>/cgroup`, and two
  burners on one CPU (`taskset`), one of them a Drover copy at nice 10.
- Mend: write the copy's level to `/proc/<sid>/autogroup` once per session (an owner may lower
  it; one write covers the session and every thread in it). Say in `priority.md` what nice cannot
  do across cgroups.

### LX-6 major: alone on Linux, the width and the `timing` lanes come from `os.cpu_count()`, the host's
- Where: `python/lanebase/__init__.py:39-48` (`TIMING`, `PROCESSORS`, `budget`),
  `python/drover/run.py:2797-2800`.
- Scenario: `bin/drover run` in CI inside `docker run --cpus=2` (or `--cpuset-cpus=0-1`, or a
  Kubernetes CPU limit) on a 32-thread host. `os.cpu_count()` is 32, so the width is 24 and 8 lanes
  go to `timing`: 24 units at once on 2 CPUs, wall limits reached, flaky timeouts. That is the
  overload PicoLanes exists to prevent, on the platform where `bin/drover` "is what a project's CI
  on Linux calls".
- Confidence: confirmed (code). `os.cpu_count()` ignores affinity and quotas; Python 3.13's
  `os.process_cpu_count()` counts affinity only.
- Mend: off Windows, count `len(os.sched_getaffinity(0))`, capped at `ceil(quota / period)` from
  `/sys/fs/cgroup/cpu.max` where it can be read. Leave Warden's Windows count alone. Test: patch
  both, and check `budget()`.

### LX-7 major: the lock folder depends on the environment, so two runs of one user can both hold a resource
- Where: `python/lanebase/posix.py:39-47`, `:58-59`; `python/drover/alone.py:102-108`, `:148`.
- Scenario: (a) a run from a desktop terminal (`XDG_RUNTIME_DIR=/run/user/1000`) and one from cron,
  a systemd service, `env -i`, `su` or a CI agent of the same user (no `XDG_RUNTIME_DIR`) lock
  different files: both hold `machine` resource "the device", or tree X, at once. (b) A run started
  under `nohup` over ssh holds `/run/user/<uid>/drover/…`. logind removes that folder at the last
  logout, and the next login's run takes a fresh file on the same path. (c) The XDG branch makes
  the folder without `user_folder`'s checks. A root run that inherits the variable (`sudo -E`, `su`,
  perhaps WSLg's shared `/mnt/wslg/runtime-dir`) makes it root's, and every later run of the user
  dies at its first such resource: `os.open` in `FileLock.take` raises, uncaught, and the run is
  BROKEN with a traceback. (d) The folder is checked only when the first lock is made, mid-run,
  where `temp_base` is checked at the start (run.py:2694).
- Confidence: (a), (c) and (d) confirmed (code); (b) suspected (logind's `RemoveIPC` and runtime-dir
  removal).
- Mend: one folder by uid alone, `/tmp/drover-<uid>` through `user_folder`, checked at the run's
  start with a one-line refusal. **Pushback on a decision** ("Per user": "a file in
  `$XDG_RUNTIME_DIR/drover`, else `/tmp/drover-<uid>`"): the variable is not the same in every run
  of one user, and the decision's purpose, "so that two runs of one user find the same"
  (posix.py:41), needs a place that does not depend on it.

### LX-8 minor: signals as KeyboardInterrupt cut the wind-up short
- Where: `python/drover/__main__.py:245-262`; `run.py:2174-2230`; the watchdog `run.py:202-260`.
- Scenario: (a) SIGINT, then SIGTERM a few seconds later (a CI cancel), or Ctrl+C twice, while the
  wind-up waits up to `leave`, `END_STEP` or `STOP_WITHIN`: the second KeyboardInterrupt is raised
  inside the `finally`. Trees are left half ended until `cmd_run`'s `finally`, and no
  `result.json` is written. (b) SIGTERM before the loop's `try`, e.g. while `take_job_needs` waits
  for a tree: KeyboardInterrupt goes past `except Exception` and the run ends with a traceback and
  exit 130, where 2 is promised. (c) SIGHUP from a closed terminal: printing then fails with EIO
  (suspected), and the wind-up ends at the first `say`. (d) The watchdog's `os._exit` ends nothing
  (a known limit), although `end_all_groups()` sends signals only and could run first.
- Mend: the handler raises once and then only sets a flag; after SIGHUP, standard output and error
  go to the log; the watchdog calls `posix.end_all_groups()` before `_exit`.

### LX-9 minor: `end_children` can wait forever
- Where: `python/lanebase/posix.py:207-216`.
- Scenario: a test runs `sudo tcpdump …` and is ended. The root command is adopted by Drover, and
  `kill` gets `PermissionError`, which is passed over. Then `os.waitpid(pid, 0)` blocks until that
  process exits by itself. No watchdog covers `cmd_run`'s `finally`, so the CI step hangs until
  its timeout. A child in state D (NFS, FUSE) does the same.
- Mend: `WNOHANG` with a deadline, then a line naming what was left.

### LX-10 minor: a stale warning and a stale contract about CPU time on Linux
- Where: `python/drover/run.py:2049-2053` warns "`limits.cpu` is not enforced: CPU time is measured
  on Windows only" on every Linux run whose job sets `limits.cpu`, although `_limits` enforces it
  there (`run.py:1897-1899`). Commit 7ea0675 changed the per-unit text (`run.py:772-773`) and not
  this one. `spec/running.md:154` says `cpu` is null "off Windows", and section 3 gives only
  `%TEMP%\drover\logs\…`.
- Confidence: confirmed.
- Mend: warn where `cpu.tree_meter()` gives None, and update `running.md`. Test: a Linux job with
  `limits.cpu`, with no "not enforced" in `warnings`.

### LX-11 minor: each limit check is a full /proc pass, at the loop's rate
- Where: `run.py:2170` (`_limits()` on every pass), `:1897-1902` → `ProcMeter.seconds` →
  `read(fresh=0.02)` (posix.py:316-324).
- Scenario: a job or a unit with a `cpu` limit and a unit that prints all the time. The loop
  wakes for every batch, and every 20 ms its check walks all of `/proc`, holding `_scan_lock`
  against the reader: up to 50 passes a second. On a desktop with about 1000 processes a pass costs
  about 10 ms (suspected; measure it), so the loop is busy for a large part of its time. `EVERY` is
  0.5 s and then bounds nothing.
- Mend: limit checks take the latest reading; only a unit's end and the job's end read afresh.
  **Pushback on a decision:** "a unit's end or a limit's check reads once more" ("Every half
  second").

### LX-12 minor: an orphan and its parent that end within one interval are not counted (probe)
- Where: `ProcMeter.take`, posix.py:300-306. The probe's case 4 got 25 where 55 was expected: the
  orphan's last parent was in `live`, so its time is taken to be in that parent's account. Today
  this happens in module use only, since a program's subreaper keeps the zombie. LX-1's mend would
  make it happen to every run unless the zombie's ticks are read before it is reaped.

### LX-13 minor: three seams that fail late or wrongly off Windows
- `ready.pipe` of a service is accepted by `check` on Linux. `pipe_there` is always False there
  (services.py:88-90), so the service is declared "not ready within 30 s" whatever it did. Refuse
  it as `tool: "ninja"` is refused (run.py:2036-2039).
- `find` falls back to `shutil.which(cmd, path=cwd)` (lanebase/command.py:46). A bare command found
  only in the process's folder passes `check`, but POSIX exec does not look there, so the run
  says "cannot start" (exit 1, not 2). Leave out the fallback off Windows.
- `pipe_name()` (lanebase/__init__.py:67) is called at every run start, `--alone` too
  (`installed.newest(warden or pipe_name())`, run.py:2686). For a uid with no passwd entry and no
  `USER` or `LOGNAME` (`docker run -u 12345`), `getpass.getuser()` raises KeyError on 3.8 to 3.12,
  and the run ends in a traceback. Do not compute a pipe off Windows.
- Confidence: confirmed (code), each.

### LX-14 minor: the POSIX `ReadPipe` waits with `select.select`
- Where: `python/lanebase/win.py:689`, `:750`. A descriptor of 1024 or more raises ValueError, read
  returns `b""`, standard error is taken as ended and its pipe closed, and the child's next write
  there kills it with SIGPIPE. That needs `ulimit -n` raised and some 250 copies at once. Mend:
  `select.poll`.

## 3. Looked at and found sound

- `FileLock`: a take counts up in the thread that holds the lock and is refused in any other thread
  or process, as the Windows mutex is; `O_CLOEXEC`; free at its holder's death; give in the thread
  that took (all takes and gives are in the loop thread).
- `user_folder`: `lstat`, refusal of a symlink or another user's folder, chmod 0700; the sticky
  `/tmp` keeps the folder from being renamed.
- The `/proc/<pid>/stat` parser: `rfind(")")`, the fields of ppid, session, utime to cstime and
  nice, a process gone between `listdir` and `read`. The scan's cache stamped ahead.
- `ProcMeter` accounting: a collected child is not counted twice; a process reaped outside is
  kept (probe cases 1 to 3 agree). `last()`'s `waitid(WNOWAIT)` reaps nothing, and ECHILD there
  is harmless. The start and stop of `Reader`.
- Descriptors: `os.pipe` and `os.dup` are not inherited, `close_fds` is the default, and
  `creationflags` is 0 on POSIX.
- `tool: "ninja"` is refused on Linux with one line (run.py:2036). `host: "wsl"` is refused by
  `check` ("no drive letter"); the message could name Linux.
- `win.py` since 0.21.2: `_Keeper` and `strays`, `processes`, `parents` (PROCESSENTRY32W's layout),
  `image`, `process_began`, `JobObject.pids` (grows on ERROR_MORE_DATA), held handles closed once
  (`job.held` is swapped before they are closed), `copy_handles` (closes what it copied on
  failure). One note: the keeper holds its lock through a whole look, and `JobObject.end` waits for
  it, for milliseconds. The POSIX `ReadPipe` wait-then-read and `idle`.
- `wslcpu.Reader` and `GroupMeter`: their locks, `told(None)` for what is left when the shell
  ends, no double decrement. `WSL_SHELL`'s cgroup steps.
- `bin/drover` and `bin/tests`: LF by `.gitattributes`, mode 100755, `exec` (so signals reach
  Python), an empty `PYTHONPATH` handled. Bootstrap's line for each platform.
- Python 3.8: no API of 3.9 or later in `drover/` or `lanebase/` (grep); `os.waitid` and
  `os.setpriority` are there.
- `awake` on Linux: `perf_counter` is CLOCK_MONOTONIC, which leaves out suspend already.
