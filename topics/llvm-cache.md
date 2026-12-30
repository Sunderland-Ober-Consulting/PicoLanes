# The LLVM cache server and its lease: inventory

The "LLVM cache server" is twinBASIC's own process, `<install>\bin\twinBASIC_win64.exe --threads=<n> --keepalive=0 --cache=1`.
Every LLVM compiler on the machine finds it through one machine-wide pipe. It runs LLVM compile work on `--threads` worker threads, so it uses
CPU on behalf of every suite at once, outside any suite's process tree. The "lease" is not a broker: it is a small Node library (`llvm-cache.mjs`)
that registers a holder process with the server, so the server stays alive between builds and is never started inside one run's
kill-on-close job. There is no limit, no queue and no refusal. The library has one machine-wide *start lock*, a named pipe held only
while a server is started. It is vendored in the docs repository as `docs:scripts/lib/llvm-cache/`.

The shared service built on it is `services/llvm-cache` (`shared-services.md` section 7), a holder in Python that follows the
same contract.

**Citations.** `docs:` = the docs repository (twinBASIC-documentation). `README` and `llvm-cache.mjs` are the library's files, as in
`docs:scripts/lib/llvm-cache/`; tblaunch reimplements the same contract in twinBASIC. Tags: **[stated]**, **[read]**,
**[inferred]**, as in `tbbroker.md`. Sections 1 to 7 were read, not run; sections 8b to 8h are what trials showed.

## 1. What it is and where it lives

- **The server is a twinBASIC binary, not ours** [stated]. A compiler starts it at its first LLVM build, with `--threads=<n>` taken from the IDE
  setting `llvmThreadCount` and `--keepalive` from `llvmKeepCacheAlive` [stated]. Its cache is in memory [stated].
- **Build and toolchain**: none for the library (Node built-ins only, Windows only; `README:24`) [stated]. The server comes with each twinBASIC install [stated].
- **Start, stop, two copies**:
  - A server is started by whoever finds the registration pipe missing: the library, tblaunch, or a compiler [read].
  - It stops on its own about 15 s after its last registered *process* ends, with `--keepalive=0` (`README:37-40`). With `--keepalive=1` it never stops by itself [stated].
  - Another way to stop it is request 44, which the IDE sends when a cache setting changes [stated].
  - **Two servers on one pipe both serve** (section 8d): a second one stays, and clients are answered by the two in turn. The start lock keeps a second starter off only among the library, tblaunch and the holder here. Servers of different pipe versions (v5, v6) run side by side (`README:57-60`) [stated].
- **Versioning**: the pipe name `twinBASIC.LLVMCache.Registration.v<n>` is read from the install's compiler DLL, never written down
  (`llvm-cache.mjs:29-50`) [read]. Any server on that pipe is used, whatever install it runs from (section 8a for which installs name which pipe).
  `ownInstallOnly` refuses a foreign one (`llvm-cache.mjs:210-218`) [read].

## 2. Protocol

Documented in `README:26-60` ("The contract") [stated].

- **Registration pipe** `\\.\pipe\twinBASIC.LLVMCache.Registration.v<n>`. A client writes **36 bytes**: 32 random bytes ("two GUIDs") and the pid to
  count, as a uint32 little endian. It reads a **4-byte** reply, the server's pid (`llvm-cache.mjs:102-136`) [read]. Nothing else is said on that
  connection by the library. Compile traffic goes on per-client `Local\` channels [stated].
- **Start lock** `\\.\pipe\tbtools.llvm-cache.start-lock.v<n>` (n = the registration pipe's digits). It is held as the *first instance* of
  that pipe name, and no one connects to it (`llvm-cache.mjs:140-163`; `README:43-52`). tblaunch takes the same name [read].
- **Existence check** by listing `\\.\pipe\`, which costs the server no client (`llvm-cache.mjs:52-60`) [read].

## 3. Lease model

- **What a lease is** [read]. The library's `acquireLlvmCache` starts a holder, an idle child process that exits when its stdin
  closes, and registers the holder's pid with the server (`llvm-cache.mjs:187-194,220-259`). The server counts the registered
  **process**, not the connection: closing the connection does not end a client (`README:37-42`; measured 15.1 s after the last
  process ends, `README:84-99`) [stated].
- **Death of the holder** [read/stated]. The holder's stdin is a pipe from the leasing process, so it exits when that process dies, however it dies
  (`llvm-cache.mjs:182-186`).
  There are no job objects in the lease.
- **Granting, queueing, refusing**: there is none. Any number of clients register, and nothing is ever refused for want of capacity [read: no
  such path in `acquireLlvmCache`]. The only waits are for the start lock, retried every 100 ms for up to 60 s (`lockTimeoutMs`), and for the
  server's pipe to appear, polled every 50 ms for up to 15 s (`startTimeoutMs`). The whole acquire is tried at most 4 times (`llvm-cache.mjs:205,261-307`)
  [read]. tblaunch waits 3 s for the pipe and 60 s for the lock [read].
- **Why the lease exists**: a compiler that finds no server starts one in its IDE's kill-on-close job. When that run ends, every other run's LLVM
  build fails with "LLVM cache process has terminated abruptly" (exit 5) (`docs:scripts/lib/tb-llvm-cache.mjs:5-11`) [stated].

## 4. Limits and configuration

| knob | default | where |
|---|---|---|
| server `--threads` (set **only by whoever starts the server**; later clients get whatever it runs with) | 2 in the shared definition here (since `lease-v6-t2-1`, the owner, 2026-12-23), 4 before; other starters choose their own, from 1 to 4; the IDE's `llvmThreadCount` (default 1) when a compiler starts it | [read] |
| `--keepalive` | 0 from the lease library, tblaunch and the holder here (`llvm-cache.mjs:174`); 1 in some harnesses and the IDE's own default (section 8a) | [read] |
| `ownInstallOnly`, `startTimeoutMs` 15000, `lockTimeoutMs` 60000 | as shown | `llvm-cache.mjs:205` [read] |
| `tblaunch --no-cache-server` | off | [read] |

What the thread count does is measured in section 8f.

## 5. Clients

The callers are the docs repository's tools and other projects' harnesses, through the library, and tblaunch, through code of its
own; each takes a lease before an LLVM build starts [read].

## 6. Reach

- **WSL**: the Windows server is not reachable from Linux processes [inferred: a Windows named pipe], so "machine-wide" means once
  per Windows logon session [inferred].
- **Non-twinBASIC projects**: there is nothing to use. The server exists only for twinBASIC's LLVM back end [inferred].

## 7. Fitness for a core budget and named locks

- **It is not a broker** of anything that could be extended. The lease is a liveness trick against a third-party server's own
  client counting. The only lock is the start lock, a named-pipe first instance that the kernel frees when its holder dies (`README:43-52`). That
  pattern is a working machine-wide named lock for Windows processes, with no queue (pollers retry every 100 ms) [read/inferred].
- **Its CPU** is the relevant fact for a core budget. The server does nine tenths of a build's CPU work (section 8f), on `--threads`
  workers whose number is fixed by whichever starter wins. No suite's process tree contains it. Under Warden the service says its
  lanes (`services.md`, its last section); outside Warden nothing counts them.
- **Its lifetime** follows its registered processes and outlasts them by 15 s. A suite that holds cores for "its" LLVM work does not own that work's process [inferred].

## 8. Known problems

- Without a lease, a compiler-started server dies with its IDE's job and breaks other runs' builds (§3) [stated].
- Two servers on one pipe serve side by side, each with a cache of its own (section 8d). A raw start, a compiler's, is outside the start lock.

## 8a. What a Warden service must know

- **The server is not in the docs repo.** It is `bin\twinBASIC_win64.exe` of an install, a folder
  `twinBASIC_IDE_BETA_<n>` on the Desktop. The docs harness takes `--ide`, else `TB_IDE`, else the
  newest install (`docs:scripts/lib/tb-install.mjs`); other tools set lowest builds of their own.
- **Every install from 1005 to 1052 names pipe v6** [read from each install's DLL]. 997 is v5, 995
  v3, 987 v1; 974 to 983 name none. So one server serves every tool alike.
- **`--keepalive=1`: the server never ends by itself** [seen on 1052]. It
  is the IDE's own default, and some harnesses run it so, each ending its server by pid.
- **Server and clients must be in one logon session:** each client's channel is a `Local\` mapping
  and event [stated]. A private desktop is fine.
- **Stopping it:** request 44 goes from the IDE to its compiler, which ends the server; its form
  between compiler and server is not decoded, and none of our code sends it. Ending the process by
  pid is what every harness does, with no harm on record; the cache is in memory, and no file of
  its own is known. Ended while a client compiles, that build fails ("LLVM cache process has
  terminated abruptly"). Ended while clients are registered and idle: not known; the next compiler
  would then start a server inside its own job, which is the fault the lease exists to prevent.
- **A client uses whatever server is on the pipe,** whatever its threads, its keep-alive or its
  install [stated, and measured for 1007 beside 1010]. Few callers set `ownInstallOnly`.
- **Who would break under a server they did not start:** some harnesses refuse any running server,
  with exit 2. The docs callers, tblaunch and the other leases only register.
- **The window:** the server is a console program; started plainly it shows a window on the
  desktop. Warden starts a service with no window (`services.py`, `CREATE_NO_WINDOW`), and the
  holder here starts the server with none.
- **Threads:** the IDE's setting `llvmThreadCount` defaults to 1; the docs say a value too high
  makes LLVM compilation crash. At four lanes one project saw builds of 28 to 45 s against 9 to 15 s
  alone, and hangs now and then, causes not found.
- **The smallest real client** is `tblaunch build --llvm <project>` (no IDE); in the docs repo
  `node scripts/tbbuild.mjs --llvm`, which starts an IDE on a private desktop with a tbbroker slot.
  Both need a Professional or Ultimate licence.

## 8b. The raw server as a Warden service

BETA 1052's server declared as a service with `ready` on its pipe works:

- Warden starts it and it is ready in 0.3 s.
- **The registration works from a process that is no compiler** (36 bytes written, 4 read).
- It writes nothing to its output or its working folder. Idle it is small: 10 threads and 21 MB
  with `--threads=1`.
- Started by Warden it has no window that a program can see.

## 8c. One real LLVM build through Warden's server

- **tblaunch finds Warden's server and starts none** (`"cacheServer": {"state": "found"}`), and
  the build passes. tblaunch `build --llvm` builds with no IDE and no desktop and reads the
  licence by itself; it looks for a server first and, inside a job that allows no breakaway,
  starts one through WMI.
- So a job file's `services` entry carries the real server for a real build, with nothing
  changed in Warden or Drover.
- **Not tried:** callers that start an IDE and take a lease of their own.

## 8d. A second server on the taken pipe

- **The second server does not exit,** though tblaunch's code expects it to. The server makes its
  pipe with no first-instance flag.
- **Both serve, and the clients are split in turn.** Each has its own cache in memory, and a
  compiler reaches whichever answers its registration.
- **Ending one of two leaves the other serving.**
- **A registered client costs the server two threads and some memory,** and no CPU that shows.

So two servers on one pipe must not happen. A server may be there first, started by a project's
lease, by tblaunch or by an IDE, and the start lock does not cover a raw start. Hence
the service is the lease holder, not the raw server (section 8e).

## 8e. The lease holder as the service

The service is a lease holder, which looks under the starters' lock before it starts a server,
and leaves when Warden closes its standard input (`services.md`, "A service's standard input").
Tried with a project's lease script as it is:

- **With no server there,** the holder starts one, the build finds it, and at the end of the hold
  the holder leaves at once and its server goes with the tree.
- **With a server there first,** the holder registers with it and starts none; at the end the
  holder leaves and **the server that was there first is left running.**

So: a server that the holder found is its starter's, in its threads and in its end; a server the
holder started ends with the service, also under a run that is not Warden's and still uses it.

## 8f. The server's threads against the lanes, on builds of real size

Measured with `tblaunch build --llvm` of generated projects (up to 10,000
procedures, 4.7 MB of source), BETA 1052, win32, one build or two at once, a new server for each
run:

- **The server is the compiler.** It used 85 to 91 % of a build's CPU time with one thread. The
  compiler stub used 4 to 6 s on the large projects.
- **With one thread the builds of every job queue in the server.** Two large builds at once took
  93 s, about the sum of the two alone; each held a lane, and the server used one processor.
- **With four threads a build on one lane uses close to four processors** and is 1.6 to 3.7 times
  as fast. Two builds at once took 21 s where the two alone took 34 s, and used no more
  processors than one: the four threads are shared, not added.
- The server's CPU time was lower with four threads than with one on the large projects. Not
  explained; one run each.
- **No cache on disk was seen:** a second build on a new server took as long as the first.

So the service says its lanes beside its threads, `"lanes": 4` beside four until `lease-v6-t4-4`, and two beside two since `lease-v6-t2-1` (the owner, 2026-12-23) (`services.md`, its last
section). **Not measured:** more than four threads; a real project (the CEF or WebView2
samples); builds for win64; three or more builds at once.

## 8g. The shared definition's holder on a real server

`services/llvm-cache` on BETA 997's server, on the pipe v5 that no tool here uses, with no build
(a build needs v6):

- **With no server there,** the holder starts one, `--threads=4 --keepalive=0 --cache=1`, as its
  own child with no window, registers its own process, and is ready in 0.3 s.
- **With a server there first,** it registers and starts none (`"started": false`, `"threads":
  null`), and the server is left running at the end.
- **A holder leaves with code 1 when its server ends.**
- **A server the holder started must end with the service's tree:** one that outlives it lasts
  until `--keepalive=0` ends it, 15 s later. The holder puts its server in a job of its own for
  this (section 8h).

## 8h. What the install manager's `python` starts, and the jobs

- **The cause:** `python` here is the Python install manager's alias in `WindowsApps`, which
  starts its launcher, a packaged app of release 26.5 under `C:\Program Files\WindowsApps`
  (`PythonSoftwareFoundation.PythonManager_…\python.exe`). **Started by a process in a job, the
  launcher is outside that job.** Put in the job by hand (started suspended), it stays, but the
  interpreter it starts is outside; and what the interpreter starts is outside either way. The
  launcher puts the interpreter in a job of its own with `KILL_ON_JOB_CLOSE` and
  `SILENT_BREAKAWAY_OK` (its `_launch.cpp`; no setting skips it). The older `py` launcher
  (3.13.13) makes the same job, and keeps its interpreter and that one's children in the job it
  is in. So the escape is the packaged app's [inferred]. (Trials of 2026-12-20, inside the Claude
  app's job.)
- **Neither the launcher nor the interpreter can be put back:** `AssignProcessToJobObject` is
  refused, access denied. Ended, the launcher takes its interpreter with it. What the
  interpreter starts can be put back, and what that starts afterwards stays in.
- **What PicoLanes does** (the owner, 2026-12-20: "Both: resolve and recapture"): the alias, named
  bare or by its full path, is started as the interpreter it stands for, in a process and in a
  service (`lanebase/command.py`, `args`); and while a copy's or a service's job has processes,
  a thread lists the machine's processes every 0.2 s, and for each launcher that the job started
  or holds, puts what is outside the job back in it (`lanebase/launchers.py`, `Keeper`). The launcher
  and its interpreter, which cannot be, are held and ended when the job is ended
  (`JobObject.end`): a copy Drover ends, a service Warden ends. Left out: their CPU time; what
  runs between a stray's start and the look that finds it; a launcher left running by a unit
  that ended by itself, or when Drover or Warden ends without ending its jobs. A unit's own job
  inside a process of `slots` (`drover.process`) is not watched: what leaves it goes back in the
  copy's job. The cost: one
  call each 0.2 s for the table of the machine's processes, some 15 ms of a processor, and the program
  of each new process read once.
- **Warden looks for every Drover** (the owner, 2026-12-30, "Build it"; since release 0.34.1). Each Drover
  looked by itself, its job idle or not, and in two lists: 0.151 of a processor each (four idle Drovers, 20 s; 0.000
  with the looking off), some 2 for the 13 that ran that evening. By the one call it was 0.047. Now a
  Drover whose Warden says that it looks does so itself once as its job begins, and after that only from
  Warden's word of a launcher that a process in its own jobs started, until none runs: 0.000 each for twelve idle ones, and
  0.041 for their trial Warden, all its work included. It looks by itself as before with `--alone`, under a Warden that does
  not offer it, and from `moving` to the next `welcome`. The messages are in `design-protocol.md`
  sections 2 and 3. A 32-bit Python looks for no launcher: the table is read as a 64-bit Windows gives it.
- Warden's suspended start of a service (`services.md`) closes another gap.
- **The holder's rule:** the server it starts is put in a job object of the holder's own before
  it runs, and ends when the holder ends (`shared-services.md` section 7). Through the real
  `python` alias under a trial Warden on the tests' stand-in server, the holder and the server
  are both gone at "has stopped".
- **Drover's units** (the review of 0.17.2, RU4 and RU5): a unit's own bare `python` is started
  as its interpreter, and where the first `python` on a Windows process's `PATH` is the alias,
  the interpreter's folder is put in front of it (`lanebase/command.py`, `python_first`); the
  alias by its full path is so too since release 0.24.4.

**Not shown:** a real build through a server the holder started (v6 only); the holder's job on
the real server; tblaunch's lock against the holder's.
