# The LLVM cache server and its lease: inventory

The "LLVM cache server" is twinBASIC's own process, `<install>\bin\twinBASIC_win64.exe --threads=<n> --keepalive=0 --cache=1`.
Every LLVM compiler on the machine finds it through one machine-wide pipe. It runs LLVM compile work on `--threads` worker threads, so it uses
CPU on behalf of every suite at once, outside any suite's process tree. The "lease" is not a broker: it is a small Node library (`llvm-cache.mjs`)
that registers a holder process with the server, so the server stays alive between builds and is never started inside one run's
kill-on-close job. There is no limit, no queue and no refusal. The library has one machine-wide *start lock*, a named pipe held only
while a server is started. Its source is wsl-project's `tools/llvm-cache/`. It is vendored as `docs:scripts/lib/llvm-cache/` and
`lr:linux/vendor/llvm-cache/` (not under `tools/` in the docs repo). On Linux the same contract is followed inside peload's emulated
namespace, not Windows'.

**Citations.** `docs:` = `<project>` (HEAD `d12895c1`); `lr:` = `<project>\.claude\wsl-project`,
branch `main` (HEAD `26ac73bd`). `README` = `tools/llvm-cache/README.md`. Its three copies are the same git blob `b80371fe`, so its line numbers
hold in each. Likewise `llvm-cache.mjs` (blob `4ff74356` in all three). Tags: **[stated]**, **[read]**, **[inferred]**, as in
`tbbroker.md`. Nothing was run or connected to.

## 1. What it is and where it lives

- **The server is a twinBASIC binary, not ours** [stated]. A compiler starts it at its first LLVM build, with `--threads=<n>` taken from the IDE
  setting `llvmThreadCount` and `--keepalive` from `llvmKeepCacheAlive` (`lr:phase3/2c-cache-lanes/NOTES.md:8-9,19`). Its main loop starts
  `--threads` workers, then serves any number of clients, one handler thread and one watcher thread per client. "Compile work reaches the
  `--threads=N` workers" (shared queue assumed, internals not read) (`:27,52`). Its cache is in memory (`:51`).
- **Where the library lives** [read]:

  | copy | path | state |
  |---|---|---|
  | source | `lr:tools/llvm-cache/` (`README.md`, `llvm-cache.mjs`, `probe.mjs`, `jobtest.ps1`) | `main`; last change `8d724be7` (2026-10-18, `probe.mjs` only) |
  | docs repo | `docs:scripts/lib/llvm-cache/` + `VENDORED.md` | copied from `4a2ecd6` (`docs:scripts/lib/llvm-cache/VENDORED.md:3-5`). Blobs equal the source's for the library and README. `probe.mjs` lacks `8d724be7`'s ShowWindow change [read: blob ids, diff] |
  | wsl-project Linux side | `lr:linux/vendor/llvm-cache/` | the same as the docs copy (`lr:linux/vendor/VENDORED.md:3-13`) [read] |
  | tblaunch | `lr:src/launcher/Sources/CacheServer.twin` (574 lines) | a twinBASIC reimplementation of the same contract (`:1-26`) [read] |
  | Linux client | `lr:linux/accept/llvm_lease.py` | the contract through k32state (`:1-21`) [read] |

  Worktrees under `docs:.claude/wsl-project*` carry further copies [read: directory listing].
- **Rule**: a copy is never edited, and changes are made at the source and copied over (`docs:WIP.md:245-247`; `README:101-104`; `lr:linux/vendor/VENDORED.md:6-7`) [stated].
- **Build and toolchain**: none for the library (Node built-ins only, Windows only; `README:24`) [stated]. The server comes with each twinBASIC install [stated].
- **Start, stop, two copies** [read]:
  - A server is started by whoever finds the registration pipe missing: the library, tblaunch, or a compiler.
  - It stops on its own about 15 s after its last registered *process* ends, with `--keepalive=0` (`README:37-40`). With `--keepalive=1` it never stops; a server that never had a client never ends (`README:39-40`) [stated].
  - Another way to stop it is request 44, which the IDE sends when a cache setting changes (`lr:phase3/2c-cache-lanes/NOTES.md:19-20`) [stated].
  - Two copies: **one server per registration-pipe name**. A second starter is held off by the start lock (§3). Servers of different pipe versions (v5, v6) run side by side (`README:57-60`) [stated].
- **Versioning**: the pipe name `twinBASIC.LLVMCache.Registration.v<n>` is read from the install's compiler DLL, never written down
  (`llvm-cache.mjs:29-50`) [read]. Any server on that pipe is used, whatever install it runs from (BETA 1005, 1007 and 1010 all use v6)
  (`README:57-60`). `ownInstallOnly` refuses a foreign one (`llvm-cache.mjs:210-218`) [read].
- **Not running now**: no `twinBASIC_win64.exe` process, and no `twinBASIC.LLVMCache…` or `tbtools.llvm-cache…` pipe (listing, 2026-11-27) [read].

## 2. Protocol

Documented in `README:26-60` ("The contract"), and in `lr:phase3/2c-cache-lanes/NOTES.md` (reverse-engineered) [stated].

- **Registration pipe** `\\.\pipe\twinBASIC.LLVMCache.Registration.v<n>`. A client writes **36 bytes**: 32 random bytes ("two GUIDs") and the pid to
  count, as a uint32 little endian. It reads a **4-byte** reply, the server's pid (`llvm-cache.mjs:102-136`) [read]. Nothing else is said on that
  connection by the library. Compile traffic goes on per-client `Local\` channels (`NOTES.md:51`) [stated].
- **Start lock** `\\.\pipe\tbtools.llvm-cache.start-lock.v<n>` (n = the registration pipe's digits). It is held as the *first instance* of
  that pipe name, and no one connects to it (`llvm-cache.mjs:140-163`; `README:43-52`). tblaunch takes the same name (`CacheServer.twin:15-23,30`) [read].
- **Existence check** by listing `\\.\pipe\`, which costs the server no client (`llvm-cache.mjs:52-60`) [read].

## 3. Lease model

- **What a lease is** [read]. `acquireLlvmCache` spawns a holder: an idle `node -e` child that exits when its stdin closes. It registers the
  holder's pid, keeps the socket, and returns `{pipe, serverPid, holderPid, started, release(), releaseSync()}`. `release` destroys the socket and kills the holder
  (`llvm-cache.mjs:187-194,220-259`). The server counts the registered **process**, not the connection: closing the connection does not end a
  client (`README:37-42`; measured 15.1 s after the last process ends, `README:84-99`) [stated].
- **Death of the holder** [read/stated]. The holder's stdin is a pipe from the leasing process, so it exits when that process dies, however it dies
  (`llvm-cache.mjs:182-186`). The server watches each client process with `OpenProcess(SYNCHRONIZE)` on a thread of its own (`NOTES.md:20`).
  There are no job objects in the lease. The docs harness also releases on `process.on("exit")` (`docs:scripts/lib/tb-llvm-cache.mjs:53-54`).
- **Granting, queueing, refusing**: there is none. Any number of clients register, and nothing is ever refused for want of capacity [read: no
  such path in `acquireLlvmCache`]. The only waits are for the start lock, retried every 100 ms for up to 60 s (`lockTimeoutMs`), and for the
  server's pipe to appear, polled every 50 ms for up to 15 s (`startTimeoutMs`). The whole acquire is tried at most 4 times (`llvm-cache.mjs:205,261-307`)
  [read]. tblaunch waits 3 s for the pipe and 60 s for the lock (`CacheServer.twin:36-39`) [read].
- **Start route**: the library spawns the server detached and hidden, with stdio ignored, but **without `CREATE_BREAKAWAY_FROM_JOB`**: "a
  caller inside a job without breakaway still has the server in that job" (`llvm-cache.mjs:167-177`) [read]. tblaunch uses breakaway where it
  is allowed, else WMI `Win32_Process.Create`, else a plain start, and reports `cacheServer.route` (`CacheServer.twin:15-23`). The library lacks the WMI route (`README:53-56,64-69`) [stated].
- **Why the lease exists**: a compiler that finds no server starts one in its IDE's kill-on-close job. When that run ends, every other run's LLVM
  build fails with "LLVM cache process has terminated abruptly" (exit 5) (`docs:scripts/lib/tb-llvm-cache.mjs:5-11`;
  `CacheServer.twin:3-8`; `lr:RESUME.md:1338-1342`, which reports 1 of 5 and 2 of 5 failures on 4 lanes) [stated].

## 4. Limits and configuration

| knob | default | where |
|---|---|---|
| server `--threads` (set **only by whoever starts the server**; later clients get whatever it runs with) | 4 in the library (`llvm-cache.mjs:205`); 1 in tblaunch (`CacheServer.twin:51`, `--cache-threads` 1 to 64, `:40,73-87`); 1 in `lr:linux/accept/llvm_lease.mjs:15` and `llvm_lease.py:220`; the IDE's `llvmThreadCount` when a compiler starts it (`NOTES.md:9`) | [read] |
| `--keepalive` | 0 from every one of our starters (`llvm-cache.mjs:174`; `CacheServer.twin:406`) | [read] |
| `ownInstallOnly`, `startTimeoutMs` 15000, `lockTimeoutMs` 60000 | as shown | `llvm-cache.mjs:205` [read] |
| `tblaunch --no-cache-server` | off | `CacheServer.twin:67-71` [read] |

The docs harness's `holdLlvmCache` passes no `threads`, so the library's default of 4 applies (`docs:scripts/lib/tb-llvm-cache.mjs:49`) [read].
The effect of the thread count is unmeasured (`README:75-77`) [stated]. With `--threads=1`, "two lanes' LLVM compiles would be serialised
inside the server" (`NOTES.md:27`) [stated, not tested].

## 5. Clients

**docs repo** [read]. Every call goes through `docs:scripts/lib/tb-llvm-cache.mjs` (`holdLlvmCache`, and `asksForLlvm` to decide whether a run needs one). A lease is taken before the IDE starts and released after it ends. A tool with many LLVM runs holds one for its whole run (`:13-16`). The callers:
- `scripts/tbbuild.mjs:91` and `scripts/tbrun.mjs:189`, for LLVM runs only.
- `scripts/check_examples.mjs:161` (held across lanes, `:1318`).
- `scripts/bug_repro.mjs:147`.
- `scripts/shoot_docs.mjs:293` (`:7321`).
- `test/ide/building-llvm-box.test.mjs:22`.

There is one lease per process. If the lease cannot be taken, that is a harness failure, exit 2 (`tb-llvm-cache.mjs:44-52`).

**wsl-project** [read]:
- tblaunch's `CacheServer.Ensure` runs before `build` and `run` when LLVM may be used (`CacheServer.twin:10-23`).
- `linux/accept/wref.py:83-92` runs `node llvm_lease.mjs` for a whole Windows-side run.
- `linux/accept/lrun.py:259-278` runs `llvm_lease.py hold` for a Linux-side run.
- The phase2 and phase3 probes: `phase2/llvm-cache-v6.mjs`, `llvm-cache-r21a.mjs`, `phase3/r20a-lease.mjs`.
- Still pending: `phase2/cmp-corpus.mjs` "has server code of its own" (`README:78-80`) [stated].

**Real use**: the server keeps no log and the library writes none, so no usage history exists to measure [read: no log path in either]. How
many leases are live at once and for how long could not be determined.

## 6. Reach

- **WSL**: the Windows server is not reachable from Linux processes [inferred: a Windows named pipe]. wsl-project does not try. On Linux the
  server runs inside peload's emulated namespace (k32state: named pipes, objects and pids between loader processes), and `llvm_lease.py` talks
  to it through `libtbk32state.so` (`llvm_lease.py:1-6`; `lr:linux/vendor/VENDORED.md:9-13`) [stated]. So "machine-wide" means once per
  Windows session, and once per k32state namespace on Linux [inferred].
- **Non-twinBASIC projects**: there is nothing to use. The server exists only for twinBASIC's LLVM back end [inferred].

## 7. Fitness for a core budget and named locks

- **It is not a broker** of anything that could be extended. The lease is a liveness trick against a third-party server's own
  client counting. The only lock is the start lock, a named-pipe first instance that the kernel frees when its holder dies (`README:43-52`). That
  pattern is a working machine-wide named lock for Windows processes, with no queue (pollers retry every 100 ms) [read/inferred].
- **Its CPU** is the relevant fact for a core budget. One shared process runs every LLVM compile on `--threads` workers, and that number
  is fixed by whichever starter wins (1, 4 or the IDE's setting) [read, §4]. No suite's process tree contains it. A core budget would have to
  count those threads separately or pin `--threads` for every starter. Starters do not agree today [inferred].
- **Its lifetime** follows its registered processes and outlasts them by 15 s. A suite that holds cores for "its" LLVM work does not own that work's process [inferred].

## 8. Known problems

- The library has no WMI start route, so a Node acquirer inside a job without breakaway puts the server in that job (`README:64-69`;
  `llvm-cache.mjs:167-169`) [stated/read].
- The thread count is unmeasured (`README:75-77`) [stated].
- `phase2/cmp-corpus.mjs` still has its own server code (`README:78-80`) [stated].
- The vendored copies are one commit behind the source in `probe.mjs` (`8d724be7`, ShowWindow 7 for the WMI case) [read].
- The worker and handler internals were not read, so "N threads share one queue" and "a failing compile kills the server" are untested (`NOTES.md:52`) [stated].
- Without a lease, a compiler-started server dies with its IDE's job and breaks other runs' builds (§3) [stated].

## 8a. Read again for a first trial as a Warden service (2026-12-05)

By an agent that read the two repositories and ran nothing (docs at `fffda67b`, lr at `b80b0db2`).
**Its account, not checked here,** but for the pipe versions, which the main session read from each
install's DLL. Where it corrects the sections above, it is the newer.

- **The server is not in the docs repo.** It is `bin\twinBASIC_win64.exe` of an install, a folder
  `twinBASIC_IDE_BETA_<n>` on the Desktop. The docs harness takes `--ide`, else `TB_IDE`, else the
  newest install of 1007 or later (`docs:scripts/lib/tb-install.mjs`), today 1052. wsl-project's
  `linux/` work uses 1033 only; its tblaunch tools refuse anything older than 1010.
- **Every install from 1005 to 1052 names pipe v6** [read here, 2026-12-05: 1005, 1007, 1010, 1033,
  1034, 1042, 1045, 1052]. 997 is v5, 995 v3, 987 v1; 974 to 983 name none. So one server serves the
  docs repo and wsl-project alike.
- **`--keepalive=1`: the server never ends by itself** [stated, from a decompile], and wsl-project's
  phase 3 harnesses have run it so many times (`corpus-build-mode.mjs`, `2c`, `2d`, `4c`, `2e`), on
  1005 and 1010 only, each ending its server by pid. It is also the IDE's own default. Section 4's
  "0 from every one of our starters" holds for the lease library and tblaunch only.
- **A second server on a pipe that is taken was never tried.** By the decompile the server makes its
  pipe with no first-instance flag and 255 instances, so a second one would serve beside the first
  and a client would reach either [inferred there]. tblaunch's code expects the second to exit
  [read], which is untested. The start lock covers only the library and tblaunch: a raw start, a
  compiler's or Warden's, is outside it.
- **Server and clients must be in one logon session:** each client's channel is a `Local\` mapping
  and event [stated]. A private desktop is fine.
- **Stopping it:** request 44 goes from the IDE to its compiler, which ends the server; its form
  between compiler and server is not decoded, and none of our code sends it. Ending the process by
  pid is what every harness does, with no harm on record; the cache is in memory, and no file of
  its own is known. Ended while a client compiles, that build fails ("LLVM cache process has
  terminated abruptly"). Ended while clients are registered and idle: not known; the next compiler
  would then start a server inside its own job, which is the fault the lease exists to prevent.
- **A client uses whatever server is on the pipe,** whatever its threads, its keep-alive or its
  install [stated, and measured for 1007 beside 1010]. `ownInstallOnly` is set by one probe only.
- **Who would break under a server they did not start:** wsl-project's phase 2 and 3 harnesses that
  refuse any running server, with exit 2 (`corpus-build-mode.mjs` in its shared mode, `2a-lib.mjs`
  `guardCache`, `4c-cache-race.mjs`, `2d-guard-test.mjs`, `phase2/llvm-cache-v6.mjs`,
  `llvm-cache-r21a.mjs`). The docs callers, tblaunch and the `linux/` leases only register.
- **The window:** the server is a console program; started plainly it shows a window on the
  desktop. Warden starts a service with no window (`services.py`, `CREATE_NO_WINDOW`).
- **Threads:** the IDE's setting `llvmThreadCount` defaults to 1; the docs say a value too high
  makes LLVM compilation crash. The lease library starts with 4, tblaunch and `linux/` with 1.
  At four lanes wsl-project saw builds of 28 to 45 s against 9 to 15 s alone, and hangs now and
  then, causes not found.
- **The smallest real client** is `tblaunch build --llvm <project>` (no IDE; about 2.4 s for a
  tiny project), from wsl-project's `out/launcher/`; in the docs repo `node scripts/tbbuild.mjs
  --llvm`, which starts an IDE on a private desktop with a tbbroker slot. Both need a Professional
  or Ultimate licence. wsl-project's `linux/` rules forbid starting the IDE and LLVM runs there.
- **No plan for the cache server under Warden** is written in either repository.

## 8b. The first trial as a Warden service: step 1, no compile (2026-12-05)

At the owner's word ("Yes, run step 1"). Run by the main session; every figure below was read
from the kept logs.

- **What ran.** A trial Warden on `\\.\pipe\warden.trial-llvm`, started with `--background`
  (outside the app), budget 2, from this checkout (release 0.9.3 with the two commits after
  it). A job file in `%TEMP%\lanes-llvm-trial` with one service and one plain unit:

  ```json
  "services": [
    { "name": "llvm-cache",
      "run": ["%USERPROFILE%\\Desktop\\twinBASIC_IDE_BETA_1052\\bin\\twinBASIC_win64.exe",
              "--threads=1", "--keepalive=1", "--cache=1"],
      "scope": "machine", "version": "v6",
      "ready": { "pipe": "\\\\.\\pipe\\twinBASIC.LLVMCache.Registration.v6", "within": 20 },
      "hold": 25 } ]
  ```

  The unit is a Python client of ours: it writes the 36 bytes of the registration (32 random,
  its own pid) and reads the 4 of the answer, stays 3 s and leaves.
- **Before:** no twinBASIC process and no cache pipe on the machine.
- **Started and ready in 0.3 s** by Warden's log; the job was told "waiting for service
  llvm-cache: it is starting" and then ran.
- **The registration works from a process that is no compiler:** answered in 4 ms with pid
  25448, the process Warden started (its parent was the trial Warden; session 1).
- **`--keepalive=1` holds on BETA 1052:** the client left at 00:11:55 and the server was still
  there, with its pipe, at 00:12:19, 24 s later. With `--keepalive=0` it would have gone after
  15 s.
- **Warden ended it at the hold-on time,** 25 s after the job (00:12:20), by ending its tree;
  there is no stop command. The pipe was gone in the same second.
- **No window by what a program can see:** the process's main window handle was 0 throughout.
  Whether anything showed on the desktop is the owner's to say.
- **It wrote nothing that was found:** nothing to its output (Warden's log for it has only
  Warden's own first line) and nothing in its working folder. `%TEMP%` was not compared.
- **Idle it is small:** 10 threads and 21 MB with `--threads=1` and no client.
- **After:** the trial Warden stopped by `--stop`; no process and no pipe left; the machine's
  own Warden was not touched.

**Not shown by this step:** a compile through the server; what a compiler that finds it does;
a second server on the taken pipe; a server ended while clients are registered; the threads
against the lanes; `--keepalive=1` on 1033.

**Left in `%TEMP%`, harmless:** `lanes-llvm-trial\` (the job file, the client, the watcher and
their logs), `lanes-llvm-trial-wt\`, `lanes-llvm-trial-wt.services\`, `lanes-llvm-trial-wt.log`.

## 8c. Step 2: one real LLVM build through Warden's server (2026-12-05)

At the owner's word ("Only 1052"). Run by the main session; the figures are from the kept logs
(`%TEMP%\lanes-llvm-trial\run-2.txt`, `watch-2.log`, and the unit's `build.log`).

- **What tblaunch is,** by an agent's reading of its contract (its account, borne out here where
  this run touched it): a command-line host of the compiler, of the branch `tbLaunch` in the
  worktree `.claude\wsl-project-tbLaunch`, version 17.0 there (contract 17, built 2026-10-20).
  `build <folder or .twinproj> --llvm --out <folder> --json` builds with no IDE and no desktop,
  never writes the project, reads the licence from the registry itself, and before the build
  looks for a cache server: `found` if the pipe is there, else it starts one (through WMI when
  it is inside a job that allows no breakaway, as under Drover). It was checked on BETA 995 to
  1010 only. wsl-project's main checkout has a newer 20.0, not used here.
- **What ran.** The same trial Warden and service as in step 1 (BETA 1052's server,
  `--threads=1 --keepalive=1`, hold 25 s), and one plain unit:

  ```
  <worktree>\out\launcher\tblaunch.exe build <worktree>\projects\llvmbuild\src --llvm --arch win32
      --ide %USERPROFILE%\Desktop\twinBASIC_IDE_BETA_1052\twinBASIC.exe
      --out %TEMP%\lanes-llvm-trial\out2 --json
  ```

  The project is `LlvmBuildProbe`, a Standard EXE of two modules. `TEMP` was the unit's own, as
  Drover gives every unit.
- **Before:** no job under the machine's Warden, no twinBASIC process, no cache pipe.
- **The build passed:** exit 0 in 2.7 s by tblaunch's clock (3.1 s for the job), `[LINKER]
  SUCCESS`, an exe of 76,288 bytes in the trial folder. tblaunch said, as expected, that it was
  not checked against BETA 1052.
- **tblaunch found Warden's server and started none:** `"cacheServer": {"state": "found",
  "inJob": true, "breakaway": false, "outsideJob": false}`. The watcher saw one server from
  start to end, Warden's.
- **The server did work for the build, and little:** its CPU time went from 0.05 s to 0.09 s,
  its threads from 10 to 14 and its memory from 21 to 45 MB while the build ran, and back
  after. The compiler stub (`twinBASIC_win32_noDEP.exe --compiler=0`, with a child
  `twinBASIC_nativedbg_win32.exe`) used 0.47 s of CPU on 46 threads and 193 MB; tblaunch 0.16 s.
  The whole build is about 0.7 s of CPU in 3 s on one lane. **This project is too small to say
  what a server costs:** a real one would have to be measured.
- **No window by what a program can see:** every process's main window handle was 0.
- **Warden ended the server** 25 s after the job; nothing was left running; no `tblaunch-*`
  folder was left in `%TEMP%`; `git status` of the worktree is as before (one untracked folder
  that was there). The trial Warden was stopped; the machine's own was not touched.

**So a job file's `services` entry carries the real server for a real build, with nothing
changed in Warden or Drover.** Still not shown: a second server on the taken pipe; a server
that was there before Warden's start; a server ended while clients are registered; the threads
against the lanes on a build of real size; the docs repo's own callers (`tbbuild`, `tbrun`),
which start an IDE and take a lease of their own; two jobs sharing the server.

## 8d. Step 3: a second server on the taken pipe (2026-12-06)

At the owner's word ("Run the probe"), on an idle machine: no job under the machine's Warden, no
twinBASIC process, no cache pipe, a CPU load of 7 %. Run by the main session; the figures are from
the kept logs (`%TEMP%\lanes-llvm-trial\run-3.txt`, `watch-3.log`, the unit's `second.log`).

- **What ran.** The trial Warden and the service of steps 1 and 2 (BETA 1052's server,
  `--threads=1 --keepalive=1`, hold 20 s). One plain unit, `second.py`: it registers three times,
  starts a second `twinBASIC_win64.exe --threads=1 --keepalive=0 --cache=1` of the same install
  with no window as its own child, waits 3 s, registers ten times 0.2 s apart, ends the second,
  and registers three times more. It keeps every connection open to its end.
- **The second server does not exit.** It was running after 3 s and after 5 s, until the unit
  ended it.
- **Both serve, and the clients are split in turn.** Before: Warden's server answered 3 of 3.
  With both: Warden's answered 5 and the second 5, strictly alternating, the first of the ten
  by Warden's. After the second was ended: Warden's again, 3 of 3.
- **So the decompile's reading holds** (the pipe is made with no first-instance flag) **and
  tblaunch's assumption does not** (`CacheServer.twin`, "another server registered first; the
  one started ended"): a server started beside another stays. Each has its own cache in
  memory, and a compiler reaches whichever answers its registration.
- **Ending one of two leaves the other serving:** the three registrations after were answered
  at once.
- **A registered client costs the server two threads and some memory:** Warden's server went
  from 10 threads and 21 MB to 26 threads and 87 MB with eight of our connections open, and
  used no CPU that the watcher's two decimals show.
- **After:** Warden ended its server 20 s after the job; the trial Warden was stopped; no
  process and no pipe left.

**What follows.** Two servers on one pipe must not happen, and Warden as built does not look:
it starts a service whenever it has not itself started one of that name. On this machine a
server may be there first, started by the docs harness's lease, by tblaunch, or by an IDE. And
the start lock that the lease library and tblaunch take does not cover Warden's start. What to
do about it is put to the owner.

## 8e. Step 4: the lease holder as the service (2026-12-06)

The owner's answer to step 3 was that the service be the lease library's holder, and, since that
holder leaves when its standard input ends, that Warden keep a service's standard input open and
close it to ask the service to leave (`services.md`, "A service's standard input"; built and
committed as `692e4e4`, in no release). This step tried it, at the owner's word ("Yes, try it"),
beside a job of vitest-project's on the machine's Warden, also at the owner's word. Run by the main
session; the figures are from the kept logs (`%TEMP%\lanes-llvm-trial\run-4a.txt`, `run-4b.txt`,
`watch-4a.log`, `watch-4b.log`, the trial Warden's log and the service's output).

- **What ran.** A trial Warden from this checkout, with the new code. The service, as it is in
  wsl-project's main checkout, read and not written:

  ```json
  { "name": "llvm-cache",
    "run": ["node", "<wsl-project>\\linux\\accept\\llvm_lease.mjs",
            "%USERPROFILE%\\Desktop\\twinBASIC_IDE_BETA_1052", "1"],
    "scope": "machine", "version": "lease-v6",
    "ready": { "line": "\"serverPid\"", "within": 30 },
    "hold": 15 }
  ```

  It has no `stop` command. The unit is step 2's `tblaunch build --llvm` of `LlvmBuildProbe`.
- **Case 1, no server there.** The holder started one in 67 ms (`"started": true`; a child of
  the holder, with `--keepalive=0`) and was ready in 0.3 s. The build found it (`"state":
  "found"`) and passed. 15 s after the job Warden closed the holder's input: "is asked to stop"
  and "has stopped" are in the same second, so the holder left by itself, not at the end of its
  10 s. Warden then ended what was left of its tree, and the server and its pipe were gone in
  that same second, not 15 s later as `--keepalive=0` alone would have it. One server
  throughout.
- **Case 2, a server there first.** The session started BETA 1052's server itself beforehand,
  hidden, with `--threads=4 --keepalive=1`, to stand for an IDE's or another harness's. The
  holder registered with it and started none (`"started": false`, the same pid), the build
  found it and passed, and at the hold-on time the holder left within a second. **The server
  that was there first was left running,** with its own four threads; the session then ended
  it by its pid. One server throughout.
- **After:** no twinBASIC process, no holder and no cache pipe left; the trial Warden stopped;
  both of wsl-project's trees as before.

**So the answer to step 3 works as it was decided:** the lease holder, unchanged, is the
service; it looks before it starts, under the starters' lock; and Warden's closed input is what
lets it go. **Still as it is:** a server that the holder found is its starter's, in its
threads and in its end; a server the holder started ends with the service, also under a run
that is not Warden's and still uses it; the threads against the lanes on a build of real
size; the docs repo's own callers; two jobs sharing the service; the release that carries the
change, and the restart of the machine's Warden.

## 8f. Step 5: the server's threads against the lanes, on builds of real size (2026-12-07)

At the owner's word ("Cache server's threads", then "Run it"). Run by the main session; the
figures are from the kept files in `%TEMP%\lanes-llvm-trial\threads\<run>` (`run.txt`,
`watch.csv`, `read.txt`, `logs`), and the runs' outputs in the session's scratchpad.

- **What ran.** A trial Warden of budget 4. The service is step 4's lease holder with the
  server's threads as its last argument, 1 or 4, a hold of 2 s, and a new server for every
  run, so no run found another's cache. Each unit is a plain process on one lane:

  ```
  <worktree>\out\launcher\tblaunch.exe build <worktree>\experiments\r34a-liveness\projects\<project>
      --llvm --arch win32 --ide %USERPROFILE%\Desktop\twinBASIC_IDE_BETA_1052\twinBASIC.exe
      --compile-timeout 120 --build-timeout 500 --out %TEMP%\lanes-llvm-trial\threads\<run>\out-<project> --json
  ```

  The projects are wsl-project's generated ones, read and not written: `big-30x40` (30
  modules of 40 procedures, 572 KB of source), `big-100x100` (10,000 procedures, 4.7 MB) and
  `big-300x30` (9,000 procedures, 4.3 MB). A watcher read every twinBASIC and tblaunch
  process's CPU time four times a second.
- **Before each run:** no job under the machine's Warden, no twinBASIC or tblaunch process, no
  cache pipe. The load read then was 5 to 17 %, but 59 % before `big-300x30` at four threads
  and 40 % and 29 % before the two runs of case B: something outside Warden ran.
- **Every build passed** (ten, the first check included), each found the service's server,
  and the exes are 2.5, 21.0 and 18.9 MB.

| Run | Threads | Wall | Server's CPU | Compilers' CPU | Most processors in one second, all processes |
|---|---|---|---|---|---|
| `big-30x40` | 1 | 7.7 s (7.5 s in the first check) | 5.1 s (4.7 s) | 0.7 s | 1.2 |
| `big-30x40` | 4 | 4.9 s | 6.1 s | 0.8 s | 3.8 |
| `big-100x100` | 1 | 43.7 s | 39.5 s | 3.8 s | 1.7 |
| `big-100x100` | 4 | 19.0 s | 34.4 s | 3.8 s | 3.7 |
| `big-300x30` | 1 | 54.4 s | 49.7 s | 3.9 s | 1.9 |
| `big-300x30` | 4 | 14.9 s | 21.4 s | 5.8 s | 4.3 |
| both large ones at once | 1 | 93.3 s | 84.0 s | 9.4 s | 2.6 |
| both large ones at once | 4 | 21.1 s | 40.4 s | 7.9 s | 4.4 |

- **The server is the compiler.** It used 85 to 91 % of a build's CPU time with one thread
  (5.1 of 6.0 s, 39.5 of 43.6 s, 49.7 of 54.5 s). wsl-project's account (its
  `experiments/r34a-liveness/RESUME.md`, 2.7) is borne out; its "compiler process is idle" is
  not quite so: the compiler stub used 4 to 6 s on the large projects, a processor's worth
  for a few seconds.
- **With one thread the builds of every job queue in the server.** Two builds at once took
  93 s, the 98 s of the two alone but for 5 s. Each held a lane for the whole 93 s, and
  the server used one processor: two lanes, one of them idle.
- **With four threads a build on one lane uses close to four processors** (the server's own
  most in a second was 2.7 to 3.1, with the compiler 3.7 to 4.4), and is 1.6 to 3.7 times
  as fast. Two builds at once took 21 s where the two alone took 34 s, and used no more
  processors than one did: the four threads are shared, not added.
- **The server's CPU time was lower with four threads than with one** on the large projects
  (34 against 39 s, 21 against 50 s, and 40 s for both where 84 s were used with one). Not
  explained; one run each.
- **No cache on disk was seen:** the second build of `big-30x40` on a new server took as
  long as the first.
- **After:** the server and its pipe were gone 3 s after each job; the trial Warden was
  stopped; no process and no pipe left; the worktree's `git status` as before (the one
  untracked folder that was there).

**What follows for the lanes.** No lane counts the server, and its thread count is set by
whoever starts it first (1 from tblaunch and wsl-project's holders, 4 from the docs
harness's library, the IDE's setting from a compiler). With 1, N builds hold N lanes and
use about one processor. With 4, one build on one lane uses four. How the lanes are to
count it is put to the owner. Not measured: more than four threads; a real project (the
CEF or WebView2 samples); builds for win64; three or more builds at once; a quiet machine
for the last three runs.

## 8g. Step 6: the shared definition's holder on BETA 997's server (2026-12-09)

At the owner's word ("Yes, run it on 997"), after "The machine generally isn't quiet". BETA
997's server serves the pipe v5, which no tool on this machine uses (they run 1005 or
later, on v6), so the trial ran beside the projects' jobs and touched no one's builds. Run
by the main session; the files are in `%TEMP%\lanes-llvm997-trial` (`hold.json`,
`run-a.txt`, `run-b.txt`, `watch-a.log`, `watch-b.log`, the probes) and the trial Warden's
log `%TEMP%\llvm997-wt.log`.

- **What ran.** A trial Warden of release 0.11.4 from this checkout, budget 6, on
  `\\.\pipe\warden.trial-llvm997`. The service is `services/llvm-cache`'s declaration
  with `--install` naming BETA 997, under the version `lease-v5-trial` and a hold of 8 s;
  the unit only waits 6 s and says `uses`. No build: a build needs 1052, on v6.
- **Before:** no twinBASIC process, no cache pipe of any version.
- **Case 1, no server there.** The holder started BETA 997's server, `--threads=4
  --keepalive=0 --cache=1`, as its own child with no window (main window handle 0
  throughout), registered its own process, and was ready in 0.3 s (`"started": true`).
  The unit passed. 8 s after the job Warden closed the holder's input, and "is asked to
  stop" and "has stopped" are in the same second.
- **But the server was not ended with the service's tree:** it was there 15 s more, and
  went at 01:24:19, 15 s after the holder left, by `--keepalive=0`. Because:
  - the service's `run` is `python`, which here is the Python install manager's alias in
    `WindowsApps`. Under Warden it is a launcher: the process Warden started (50324) was
    not the holder (47940), whose parent it was;
  - Warden starts a service and only then puts it in its job object (`services.py`,
    `_start`); the launcher had made the interpreter in that moment, outside the job.
    This is the known limit "a child of its first milliseconds could escape", seen here
    on every service run as `python`;
  - shown by a probe under the same trial Warden: a service run as `python` was a child
    of the process Warden started; one run by the interpreter's full path was that
    process itself. Inside the Claude app `python` gives one process, so the tests here
    do not show it;
  - Drover starts its units suspended and puts them in its job before they run, so units
    are not concerned.
- **Case 2, a server there first.** The session started BETA 997's server itself,
  hidden, with `--threads=2 --keepalive=1`. The holder registered with it and started
  none (`"started": false`, `"threads": null`, the same pid), the unit passed, and at the
  hold-on time the holder left; **the server was left running,** as it should be.
- **A holder leaves when its server ends:** registered by hand with that server, which
  the session then ended by its pid, the holder left with code 1 in 10 ms and said "went
  away".
- **After:** the trial Warden stopped by `--stop`; no process, no pipe of the trial, no
  cache pipe left. The machine's own Warden was not touched.

**Mended on 2026-12-09, in release 0.11.5, at the owner's word** ("Mend Warden to start a
service suspended"): Warden starts a service suspended, puts it in its job and then lets it
run (`topics/services.md`). A test widens the moment between the start and the job and
shows a child of the service's first instant ended with it; on the code before, the child
outlived it. Not tried again on the real server: the machine's Warden has the mend only
from a release, a pin and an idle replacement, or a restart.

**The mend did not keep the server in the tree** (found 2026-12-09 by `<session>`,
section 8h). The cause read above was wrong.

## 8h. Under Warden 0.11.5 the server still outlived the service (2026-12-09)

- **Reported by `<session>`:** tblaunch's worktree, pinned to `spec-0.11.5`, ran its
  settle-probe job with the shared declaration. Its run replaced the idle 0.11.4 Warden
  with 0.11.5 (process 33664; checked in Warden's log). The service was the
  `WindowsApps\python.EXE` alias (51120; checked in the service's log), the holder 50932,
  the server 35944. "Has stopped" at 09:01:11; the server was there at 09:01:15 and
  09:01:21 (their account, not checked).
- **The cause, shown by a probe** under a trial Warden of release 0.11.5 from this
  checkout (`%TEMP%\lanes-alias-probe`): a service that says which job it is in and starts
  a child that sleeps.
  - Run as `python` (the alias): the interpreter is a child of the process Warden started,
    and its innermost job has the limits `0x3000`, `KILL_ON_JOB_CLOSE` and
    `SILENT_BREAKAWAY_OK`. That job is the launcher's own, not Warden's (`0x2000`). **The
    interpreter's child outlived the service.**
  - Run by the interpreter's full path: the innermost job is Warden's (`0x2000`), and the
    child was ended with the service.
  - So the launcher puts the interpreter in a job of its own that lets its children leave
    silently, and what the interpreter starts leaves Warden's job with it. It is not the
    moment between the start and the job, which release 0.11.5 closed: that moment is real
    for some launcher (the test shows one), but it is not this one.
- **Not checked:** whether Drover's units run as `python` have the same escape (their
  children's children would outlive Drover's job; likely, by the same launcher); whether
  `py` does the same.
- **Mended in the holder** (the owner: "Holder jobs the server"; version `lease-v6-t4-2`,
  release 0.11.6): the server it starts is put in a job object of the holder's own before
  it runs, and ends when the holder ends (`topics/shared-services.md` section 7). Tried
  through the real `python` alias under a trial Warden of release 0.11.5 on the tests'
  stand-in server: the launcher was 41484, the holder 25912, the server 28180; at "has
  stopped" the holder and the server were both gone. Not tried on the real server.

**So the holder carries the real server, by the same registration and arguments as on
1052.** Not shown: a real build through a server the holder started (v6 only); tblaunch's
lock against the holder's.

## 9. Open questions

- What `--threads` the shared server actually runs with in practice, since the first starter decides. `listCacheServers` would show it, but nothing records it.
- How much CPU one LLVM build puts into the server, as against the compiler process.
- Whether a lease taken from inside a Claude app session survives the app, given that the library starts the server with no breakaway and no WMI. tbbroker's
  findings (`tbbroker.md` §1) suggest it does not [inferred].
- How many LLVM leases are live at once in real use. Nothing logs them.
