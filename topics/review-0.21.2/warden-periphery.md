# WP: Warden's periphery and lanebase, at 5ee2c1c

Read: `python/warden/` store, past, rows, times, services, procs, outside, folders, install, watch,
monitors, `__main__`, with connections, answers, clock and the parts of server.py that call them;
`python/lanebase/` all of it; the topics and spec files named in the task; the 0.17.2 server and
platform reports. Probes (pure scripts in `scratchpad\wp\`, writing only there): a synthetic history
of 1.5 million rows (`probe_store.py`, `probe_jobs.py`, `probe_lanes.py`), damaged SQLite files
(`probe_corrupt.py`), and `lanebase.ports.free` against IPv6 listeners on port 47391 (`probe_ports.py`).

## 1. Verdict

The periphery is in good shape. The store is careful: one writer, batches that roll back, maps
restored when a batch fails, damage known by its error (the probe confirms that SQLite's CORRUPT
codes come through as plain `DatabaseError`, so the PL-3 mend holds), the prune done in slices, and a
schema that older releases can still read. Services, folders and installing a release follow the
"rename aside, then remove" and "suspended, then into the job object" rules throughout. The awake
clock is right as far as its documented limit. I found no wrong grant and no lost work.

What I did find is at the edges:
- the pipe's client side has no impersonation guard, though Lookout has one;
- the port check misses every IPv6 listener, Node's default dual-stack one included (confirmed by probe);
- a folder fault at start is logged as "another Warden has it";
- the service start puts a blocking `subprocess.run` on the dispatch loop, and the docs about it
  are stale;
- some faults die silently: a thread exception from a connection still means `os._exit(1)`, and a
  writer fault in the store is said once and then never again, with `status` clean.

## 2. Findings

### WP-1 minor (security). Drover and `lanebase.ask` let whoever holds Warden's pipe name impersonate the user
- **Where:** `python/drover/link.py:47-55` (`Link.connect` → `multiprocessing.connection.Client`),
  `python/lanebase/__init__.py:79-98` (`ask`, used by `warden --stop/--reload/--installed`,
  `ask_state`, `background`). Compare `lookout/pipe.c:44-45`, which opens the same pipe with
  `SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION`.
- **Scenario:** the pipe namespace is machine-wide, so any account can create
  `\\.\pipe\warden.<user>` before Warden does. Examples are another interactive user, or a service
  running as LocalService, NetworkService or an app-pool identity. Warden then fails to start, and
  its log says "another Warden has it, most likely". Its pipe is opened with
  `FILE_FLAG_FIRST_PIPE_INSTANCE`, which is correct.
  - A Drover connects anyway. `multiprocessing`'s `PipeClient` calls `CreateFile` with no SQOS flags
    (checked in the 3.14.4 source), so the default level is SecurityImpersonation.
  - The squatter can then call `ImpersonateNamedPipeClient` and act with the owner's token. Every
    service account holds SeImpersonatePrivilege.
  - Short of that, the squatter also feeds `welcome`/`go` to every run, and `--stop` and
    `--installed` believe its state. `install.running` takes the state's `folder` at its word.
- **New beyond SE13:** SE13 covered the pipe's default DACL and the `pid` that `hello` gives. Lookout
  shows the guard was known; the Python clients lack it.
- **Confidence:** confirmed by reading (that the SQOS flags are absent and the name can be squatted).
  Exploiting it needs a second, compromised account on the machine.
- **Mend:**
  - Open the pipe in `lanebase` with ctypes `CreateFileW(..., FILE_FLAG_OVERLAPPED |
    SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION)` and wrap the handle in `PipeConnection`, which
    is what `PipeClient` does.
  - Optionally check that the token user of `GetNamedPipeServerProcessId`'s process is the caller.
  - On Warden's side, create the pipe with an owner-only DACL and `PIPE_REJECT_REMOTE_CLIENTS`. This
    also closes SE13's first half.
- **Test:** a test creates a pipe on a test name, runs `Link.connect`, calls
  `ImpersonateNamedPipeClient` and reads the thread token's impersonation level. Today it is
  SecurityImpersonation; with the mend it is SecurityIdentification.

### WP-2 minor. `ports.free` does not see IPv6 listeners, not even Node's default dual-stack one
- **Where:** `python/lanebase/ports.py:167-180`, used by `pick` for Warden's `welcome` (server.py, in
  `_admit`) and by a run alone.
- **Scenario:**
  - A process listens on a port in Warden's range (7700–7999) on `[::1]` (Node 17 and later turns
    `localhost` into `::1` first) or on `[::]` (Node's `listen(port)` with no host, which is
    dual-stack). Examples are a job's server that outlived its job (a `python`-alias child escapes
    every job object, `STATUS.md`), or a tool started by hand.
  - `free()` binds 127.0.0.1 and 0.0.0.0 with `SO_EXCLUSIVEADDRUSE`. Both binds succeed, so the port
    is "free" and is handed to a job.
  - The job's server then fails with EADDRINUSE. If it binds IPv4 only, it starts, and its clients
    that dial `localhost` reach the old server instead.
  - `spec/job-file.md` 6g promises a port "only if it can be bound now".
- **Confidence:** confirmed by probe (`probe_ports.py`). With a listener on `[::1]` v6-only, on `[::]`
  dual-stack and on `[::]` v6-only, `free(47391)` returned True each time.
- **Mend:** in `free`, also bind `socket.AF_INET6` on `::1` and on `::`, with `IPV6_V6ONLY` set,
  where `socket.has_ipv6` is true. Treat a failure of either as "not free".
- **Test:** listen on `("::", P)` dual-stack and assert `free(P)` is False. It fails on the code
  before.

### WP-3 minor. A temporary root that cannot be made or listed stops Warden, and the log blames another Warden
- **Where:**
  - `python/warden/server.py:416-418`: `start()` runs `conns.open()` and then `folders.start()`.
  - `python/warden/folders.py:161-162`: `_empty_root` calls `os.makedirs` and `os.listdir` with no
    guard.
  - server.py, `main`, the `except OSError` after `server.start()`, which logs "cannot open %s:
    another Warden has it, most likely".
- **Scenario:** the settings' `temp` names a folder that cannot be made or read at that moment.
  Examples are a drive not there yet (a `subst` or removable drive at logon), a file of that name,
  or access denied.
  - `_empty_root` raises an OSError. `main` takes it for the pipe's error, logs the wrong cause and
    exits 1.
  - Drover's `start_warden` then reports "does not listen on … after 15 s; look in its log", and the
    log points at a Warden that does not exist. No job runs until someone reads the error closely.
- **Confidence:** confirmed by reading. Not run.
- **Mend:**
  - Give the root its own `try` in `start()` with its own words (the folder, the error).
  - Better, go on without emptying, as the store goes on without its file. A job whose folder
    cannot be made is already handled per job.
- **Test:** a `Server` with `root` set to the path of an existing file. Assert that the log names
  the folder and not "another Warden".

### WP-4 minor. A service run as `python` is resolved on the dispatch loop, and the docs still say it escapes
- **Where:** `python/warden/services.py:268-270` (`_popen` → `command.args`), into
  `python/lanebase/command.py:282-287` and `201-226` (`interpreter`). That is reached from
  `Services.want`, which is reached from `_admit`, on the loop thread.
- **Scenario:**
  - The shared services are declared as `["python", "...hold.py"]` (`spec/shared-services.md`
    55, 92). When the first `python` on Warden's `PATH` is the install manager's alias, the first
    start of such a service runs `subprocess.run([alias, "-c", "import sys; print(sys.executable)"],
    timeout=60)` on the loop.
  - Nothing is granted meanwhile. That is about 0.1–0.5 s normally, and up to 60 s if the alias
    stalls (the first use after an install manager update, for example). It is cached for the life
    of that Warden only, so it recurs after every restart or replacement.
  - The same path means a service *is* now started as its interpreter, since `ffcfae2`
    (2026-12-13). `STATUS.md` ("A child of a `python` process": "a service Warden starts still
    leave") and `topics/llvm-cache.md` 8h were written on 2026-12-12 (`df19cdc`), before services
    went through `command.args`. They look stale. That is good news, but nobody has shown it.
- **Confidence:** the loop call is confirmed by reading. That the docs are stale is suspected: a trial
  Warden starting a service as bare `python`, and checking that its child is in the service's job,
  would settle it.
- **Mend:**
  - Resolve the alias once, when Warden starts and before `conns.accept()`, by calling
    `command.interpreter(shutil.which("python", path=PATH))`. Or resolve it on a thread.
  - Then put the result right in `STATUS.md` and `llvm-cache.md` 8h.
- **Test:** monkeypatch `command.interpreter` to sleep 2 s, start a service and assert that the tick
  returned within 0.5 s. It fails today.

### WP-5 minor/design. A writer fault outside `ENTRY` loses whole batches, silently after the first, with `status` clean
- **Where:** `python/warden/store.py:329-339` (only `ENTRY` is caught per entry) and `297-306` (the
  batch is dropped, `_faulty` latches, `why` is never set).
- **Scenario:**
  - An entry raises something outside `ENTRY`: `AttributeError`, `AssertionError`,
    `ZeroDivisionError`, `RecursionError`, or a new kind in a later release. The exception leaves
    the per-entry loop, so the whole batch rolls back and is dropped (`waits = []`).
  - That second's entries from every job go with it: begins, ends, job rows, the units' summaries.
    The ends then recreate their rows, but with no job and no name.
  - The first such fault is logged with its traceback. Every later one is dropped without a word,
    and `picture()["why"]` stays None. So `drover status` shows no trouble, which is what `STATUS.md`
    tells the next session to look at ("That `status` shows no trouble with the history").
  - It needs a bug to start it, but the safety net then hides the bug's effect.
- **Confidence:** confirmed by reading.
- **Mend:**
  - Catch `Exception` per entry, as `ENTRY` is caught, so that one bad entry is the only loss.
  - Keep a count of what was left out and show it in `picture()`, with the first traceback in the
    log, as `_fault_shown` does in the server.
- **Test:** queue three entries, the middle one with a record that raises `AttributeError` in
  `_on_begin`. Assert that the other two are written and that `picture()` shows one entry left out.

### WP-6 minor. A history that cannot be opened at the start costs that Warden its expected times and its job numbers for its whole life
- **Where:** `python/warden/store.py:133-141`; `python/warden/server.py:422-447`. `walls`, `numbered`
  and `recent` are read once, right after `store.start()`.
- **Scenario:**
  - `_ready` fails at the start with an `OperationalError`: locked for more than `BUSY` (5 s), the
    disk full for a moment, an I/O error. The writer opens the same file 15 s later and writes on.
  - Meanwhile the server has taken `walls=[]`, `numbered=0` and `warden=None`, and never reads them
    again. That Warden then has no expected times (chain order in `welcome`, the monitors' times),
    and numbers its jobs from J-1 again. That goes against the owner's 2026-12-13 decision to carry
    the file's numbers on. The new ids sit in the file beside the earlier J-1.., told apart only by
    their `warden`. It also has none of the last two hours in memory.
  - `status` shows the trouble only for those 15 s.
  - It is unlikely on this machine: no other program writes the file. The likeliest way is a
    draining Warden's last batch overlapping the new one's `begin immediate`.
- **Confidence:** confirmed by reading.
- **Mend:** when the writer's later `_ready` succeeds, post `walls` and `numbered` to the loop's
  queue, and have the loop feed `Times` and raise `self.n`. Or retry `_ready` a few times in `start()`
  before giving up.
- **Test:** hold a `begin immediate` on the file from another connection for 6 s across
  `Server.start()`, release it, and assert that `times` is filled and the next job's id is above the
  file's highest.

### WP-7 minor (suspected). An exception in a connection thread still ends Warden
- **Where:**
  - `python/warden/server.py:252-258`: `serve_logged` turns any uncaught thread exception into
    `os._exit(1)`.
  - `python/warden/connections.py`: `Outbox._write` catches only `OSError, ValueError` (44-47);
    `_read` catches only `EOFError, OSError` (103-108); `_accept` catches only `OSError` (91-95).
- **Scenario:** every job ends with Warden, in any of these:
  - (a) The loop closes a connection (`_cut`, server.py:702; `_on(conn, None)`, 733; `_shown`'s
    drop, 1625) while that connection's writer or reader thread is between `_check_closed()` and
    `_winapi.WriteFile/ReadFile(self._handle, ...)`. The handle is now None, and the call raises
    `TypeError`. This is the race that the 0.17.2 server report listed under "not looked at"; nothing
    since guards it.
  - (b) `Thread.start()` in `_accept` raises `RuntimeError` when no more threads can be had. Each
    connection costs two threads with no cap. Under the default DACL, another account may open the
    pipe read-only, and Warden's reader then waits on it for ever.
  - (c) `recv_bytes()` with no `maxsize` raises `MemoryError` on a huge message.
- **Confidence:** suspected. The window in (a) is a few bytecodes, and (b) and (c) need a buggy or
  hostile client. A test that drives `Outbox` with a connection whose `send_bytes` raises
  `TypeError` would show (a)'s effect.
- **Mend:**
  - Catch `Exception` in the three loops (log once, then end that connection alone).
  - Give `recv_bytes` a `maxsize`.
  - Have the loop ask a connection's reader thread to close it, rather than closing the handle under
    that thread.

## 3. Smaller notes, not findings

- **`lanes` requests have no `ASKED` bound** (`answers.py:66-73` counts `units` only). Their answers
  are `keep=True` and go through one thread, while holding the GIL against the loop. Measured on
  1.5 million rows over 30 days: 1.5 days takes 0.16 s, 7 days 0.8 s, 30 days 4.3 s. So Lookout's
  re-asking after 10 s cannot pile them up at today's sizes. A count like the one for `units` would
  bound it anyway.
- **`store.jobs` scans the `job` table backwards** for each key (no index on `(warden, id)`): 0.5 ms
  a key against 30,000 jobs. It runs on the loop at the start for the last two hours' keys, and on
  the answers thread otherwise.
- **`recent()` at the start scans `held` whole** (no index on `ended`): 0.2 s on 1.5 million rows,
  cached. That is acceptable.
- **`times.of_job` walks every name (up to 50,000) at each `hello`.**
- **`Folders.left` and a `leaving` entry whose folder an escaped orphan keeps open** are kept, and the
  rename retried at each tick, for the Warden's life.

## 4. Looked at and found sound

- **store.py:**
  - the batch and rollback, with the maps restored; nothing written twice;
  - the waits bound (100,000, oldest dropped, and an end re-creates its begin);
  - damage set aside: the error class was probed and is plain `DatabaseError` for CORRUPT and
    CORRUPT_INDEX;
  - the prune in 2,000-row slices; names kept for a year and not while a row has them;
  - the two-query `read`/`held` split at `LONG`, which is complete and disjoint, and matches the
    partial index's predicate;
  - read-only URI escaping;
  - the `backstop` column added in place, which every release from 0.17.3 also does, so older pins
    read and write the same file.
- **past.py, rows.py, times.py, watch.py, monitors.py:**
  - ordering by end under clock steps;
  - the record's store numbers;
  - the events list trimmed to the slowest watcher, and reset when none watches;
  - `squeeze`'s placeholders keep indices stable;
  - `forget` followed by the watchers being dropped keeps `base` consistent.
- **services.py:**
  - suspended start, `_contain`, resume in `finally`;
  - the stop command in the job;
  - nothing waited for on the loop (SE6 mend holds);
  - a log per instance (SE5 holds);
  - all-or-none `want_all` (DI-14), with `leave` on every refusal path in `_admit`.
- **folders.py:**
  - the mark (SE7 holds);
  - rename aside, then remove off the loop;
  - a top-level junction is not followed: `shutil.rmtree` refuses it and `again` only re-calls
    `islink`;
  - handles move with the entry and are closed once.
- **install.py, installed.py, outside.py:**
  - `.part-` then rename;
  - a release counts only when whole;
  - KEEP refuses an install that would remove itself at once;
  - the rename-before-remove guard (a Warden's cwd is its release folder, and nothing calls
    `chdir`);
  - the command line passed to WMI through the environment (no injection);
  - two Drovers starting Warden at once: the loser fails on `FIRST_PIPE_INSTANCE` before touching
    the root or the history; `background` returns the winner's state.
- **lanebase/win.py:**
  - every handle-returning prototype is `c_void_p`;
  - `INVALID_HANDLE_VALUE` compared as `c_void_p(-1).value`;
  - `use_last_error=True` matches `ctypes.get_last_error()` in server.py;
  - the OVERLAPPED layout (32 bytes);
  - `ReadPipe`'s zero-byte read, peek and `_gen` protocol for `idle`;
  - the private output pipe is first-instance and rejects remote clients.
- **lanebase/awake.py:**
  - the gap logic (a step back is not counted; a gap lies just before the look that found it;
    `slept_since` needs only the last gap);
  - the time-critical looker. It needs the GIL, but a GIL holder starved under load is boosted
    within about 4 s by Windows' balance-set manager, which keeps it under GAP.
- **lanebase/command.py:** case-insensitive `with_env`; the batch-file quoting (already in 0.17.2's
  "keep" list).
- **Not looked at:** dispatch, Drover's run loop beyond `link.py`, Lookout's C beyond `pipe.c`'s
  `CreateFileW`, real services and holders, a real sleep, the real machine's history file.
