# PL: the operating-system layer and the data side (release 0.17.2)

Probes are beside this file: p_log.py, p_store.py, p_big.py, p_watch.py (property test), p_watchf.py
(the same on a copy with PL-5 fixed), p_busy.py, p_env.py, p_misc.py, jobpath/jobenv/jobhold/jobbad.json.

## Verdict
The ctypes work is correct where it matters (handle widths, suspended start before the job object,
ownership) and the history/monitor design is good: one place makes a record, dispatch never waits,
a difference plus events. The weak spots are the failure paths around them: Warden's loop has no
fence round its tick and its own log can kill it; the store's recovery misses two of the three cases
it claims; and process-starting semantics are written three times, with the same bugs three times.

## Findings

### PL-1 HIGH, CONFIRMED (p_log.py log, store, temp). A full disk, or one job's folder, ends Warden and every job
`server.py:282` `Log.say` lets OSError out of write/flush. It is called from the loop everywhere
(`_end`, `_tick`, `_fault` itself). `_serve` (613-637) fences only `_on` for a message; `_tick` and what
it calls are bare. Seen: log write raising ENOSPC, then one job ends -> `_fault` says -> raises again ->
the loop is gone, every job is lost. Also seen: `_admit` from `_tick` -> `os.makedirs(job.temp)` ENOSPC ->
CRASHED, rc 1, all jobs lost for one job's folder. And the store, which is written to survive a full
disk, calls `say` from `_bad` (store.py:254): the writer thread dies (thread excepthook fails in the log
as well, so `die` is never called), nothing is written or said any more, and `_q` grows without bound because
WAITING is applied by the dead thread.
Fix: `Log.say` never raises (keep the last error for the state); fence each job's and service's part of
`_tick` as `_fault` does for a message.

### PL-2 HIGH/MEDIUM, CONFIRMED (p_busy.py). Both service holders' wait for a busy pipe is dead code
`services/llvm-cache/hold.py:166` and `services/tbbroker/hold.py:82` test `e.winerror == 231` on an
error of the builtin `open`. That goes through the C runtime: a busy pipe gives `OSError(22, 'Invalid
argument')` with `winerror` None. Both give up after 0.000 s of their 5. The holder exits 1, Warden says
the service did not start, and every job that waits for it is refused. The window is the moment between a
client's connect and the server's next instance: short, but most likely when many compilers connect,
which is when the service matters. tbbroker's first connect has `within` 0.0 and catches only
FileNotFoundError, so it would not wait even with the test mended. Fix: open with `_winapi.CreateFile`
(has winerror) and `WaitNamedPipe`, in both; new `version`s.

### PL-3 MEDIUM, CONFIRMED (p_store.py B). A history with a damaged page is never set aside
`store.py:_bad` sets `_broken` only if `self._db is not None`. Damage in `held` is met by the `update held
... where ended is null` in `_ready`, when `_db` is still None. So each Warden start, and each retry at
15 s, fails with "database disk image is malformed", for ever; history and expected times stay off until a person deletes
the file. history-store.md section 8 says such a file is set aside. Fix: decide "damaged" from the
exception alone.

### PL-4 MEDIUM, CONFIRMED (p_store.py A). A batch is written twice when the prune after it fails
`_batch` commits, then calls `_prune` (store.py:317). A locked or full file there raises; `_write` keeps
`waits` and replays the committed batch. Seen: two rows for one unit, `runs` 2, the wall time twice, two
job rows. The design says "nothing written twice". Fix: prune is its own step with its own `except`,
after `waits = []`.

### PL-5 MEDIUM, CONFIRMED (property test, p_watch.py). Monitors keep lanes that no longer exist
`dispatch._with` (185) ends a build's first tokens when its unit's grant ends, but `token off`/`void` events
are emitted only in `server._end_grant` (for the k named by Drover), and the state's difference leaves `grants` out
(watch.py:26). Two real paths: ninja cannot be started (`run.py:_not_started` voids the unit, and the tokens granted with
it are never named); and a `go` for a token of `with` crossing the build's end. The monitor and Lookout then draw
that lane as in use until the job ends, over what really runs on it. 6 of the first 14 random runs failed. With a
fix of three lines in `_number` (where the record is already ended for exactly these keys), 399 of 400 runs of 300 steps agree with
Warden's state; the other one is a second's tick of `expected` between two looks of the test.
Fix: emit grants' events from that one place (`_number`, beside `past.begin/end`), and keep the property test in the suite.

### PL-6 MEDIUM, CONFIRMED (jobpath.json). The program checked is not the one started
`launch.find` resolves with the job's PATH and the process's cwd; `launch.args` uses that only for batch files and hands any other command
to CreateProcess as written, which searches Drover's own PATH and cwd. Seen: `env.PATH` names a
folder with pltool.exe; another pltool.exe on Drover's PATH was run and the unit PASSED. Seen: `cwd: "exe"`, `run: ["sub/pltool.exe"]`
passes the check, then "cannot start". Warden's `Services._popen` resolves nothing at all. Fix: start the file `find` found.

### PL-7 MEDIUM, CONFIRMED (p_env.py, jobenv.json). `null` in `env` does not remove a variable with lower-case letters
`dict(os.environ)` has upper-case keys on Windows; `env.pop(k)` uses the job file's spelling. `"LanesProbe": null` (or `Path`,
`NoDefaultCurrentDirectoryInExePath`) does nothing and says nothing, against job-file.md line 35. The same four lines stand in `run.py:793`,
`warden/services.py:229`, `drover/services.py:33`. Two spellings in header and process both stay, too. Also: a name
with `=` raises ValueError, which no caller catches: Drover ends with a traceback (jobbad.json), and under Warden a service declared so
faults `want`, which is fatal when it is first started from `_tick` (PL-1). Fix: one `merged_env`, case-insensitive, and a check of names in jobfile.

### PL-8 MEDIUM, CONFIRMED (jobhold.json). A unit lasts as long as anything that kept its standard output
A plain process is over only at end of file (`run.py:_pump`, `_on_eof`). A program that exits at once and leaves a child with
its output handle held its unit, lanes and resources for the child's 9 s; a daemon holds them for ever, or until the wall limit, which then turns
a pass into an error. cdr-summary F8 mended this in the checker, not in the runner. Fix: watch the process handle; after exit give the pipe a second or so, then end the rest of the
tree by its `Meter` and say so.

### PL-9 MEDIUM, CONFIRMED (p_misc.py). One service's stop command halts the machine's dispatch for 5 s
`warden/services.py:277` waits on the loop's thread: a service that leaves promptly, with a stop command that lingers, gave one `tick` of 5.01 s (10
at worst). No `go`, `pong` or batch goes meanwhile. The stop command is also in no job object. Fix: put it in the service's job; hand the
waiting to a reaper thread, or look again at the next tick.

### PL-10 LOW/MEDIUM, CONFIRMED (p_misc.py). The pipe's name comes from the environment
`getpass.getuser()` reads LOGNAME, USER and LNAME before USERNAME (`link.py:21`). A shell with another LOGNAME goes to `warden.<other>`, finds none, and
starts a second Warden with a second budget and no settings file. Fix: GetUserNameW. Keep WARDEN_PIPE.

### PL-11 LOW. The store over months
- Names' summaries stay for good (the session's proposal, choice 7, and unlike section 4a). Each start reads all of them and gives them to `Times`, which keeps 50,000; with
  60,000 names and 1.5 million rows (156 MB, cached) a start took 1.5 s + 1.5 s before Warden answers. `_names` is never let go either. Let a name go a year after its last run, and read at most NAMES.
- `update held ... where ended is null` scans the whole table at each start (0.4 s cached); a partial index on open rows costs nothing.
- One `.old` only: when LAYOUT first changes, two pins in turn each set the other's file aside, and the second turn destroys the first history. Name the aside file with its layout before LAYOUT is ever raised.
- `_prune` believes the wall clock: one start with the date a month ahead deletes everything. (traced)

### PL-12 LOW, traced. The holder's times do not fit Warden's
llvm-cache's holder waits 60 s for the lock and 15 s for the server; its service.json has no `ready.within`, so Warden ends it at 30 s and the holder's own words are never
printed. `register` and tbbroker's `request` read with no time limit (Warden's 30 s is the only bound). Say `within`.

### PL-13 Factoring: the Windows layer has no home
Evidence: the kill-on-close job object with its two structures in `run.py:2912`, `warden/services.py:49` (and `hold.py`, rightly alone); resume in `cpu.py:123` and
`services.py:82`; kernel32 prototypes declared anew in five places, four in `server.py:213-242`; `pipe_there` twice; `remove_tree` twice, word for word (`clean.py`, `server.py:245`); the env merge three times with one bug; a service's whole life
twice (`drover/services.py`, `warden/services.py`), whose batch-file handling already differs (a "known limit").
Cut: one module used by both, say `python/lanes_win/` (Warden always lies beside Drover; `start_warden` relies on it): `Job` (kill-on-close, accounting, priority, end),
`spawn(cmd, cwd, env_changes, job, priority, stdin, stdout)` that resolves, merges, starts suspended, assigns and resumes, `ProcessHandle`, `user_pipe_name`, `remove_tree`. PL-6, PL-7 and the batch-file limit are then
mended once. Cost: the import line moves in both packages, and a pin must bring the third folder. `Jobserver`, `Follower`, `Lock` and `Watchdog` can leave `run.py` as they stand: they share no state with Runner but its queue.

## Keep
- A process is started suspended, put in its job object, then run; job accounting instead of sampling; `Meter.priority` with and without hold.
- Handles: c_void_p throughout, Popen's handle list, stdin as the word to leave; the process handle taken at `hello`, so a pid given out again does no harm later.
- `Jobserver._still`/`came`: exact counting. I found no lost token.
- `launch.py`'s batch quoting: refuses what cannot be passed.
- Store: one writer thread, a row at begin and at end, rollback of the in-memory maps, `lost`, the two-index read. Two hours from 1.5 million rows: 34 ms. A prune slice: 4 ms.
- `watch.py` and `monitor.apply` are pure and so testable; clocks said once. But for PL-5, the difference held over 120,000 random steps.
- The llvm holder's own job object and its use of the starters' lock.

## Not looked at
WSL was read only (command building looked sound for names Drover makes; not run). Lookout's C. Real twinBASIC servers and the broker. A real full disk (the error was injected).
Power loss. The node module. dispatch.py but where a grant ends.
