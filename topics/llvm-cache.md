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

## 9. Open questions

- What `--threads` the shared server actually runs with in practice, since the first starter decides. `listCacheServers` would show it, but nothing records it.
- How much CPU one LLVM build puts into the server, as against the compiler process.
- Whether a lease taken from inside a Claude app session survives the app, given that the library starts the server with no breakaway and no WMI. tbbroker's
  findings (`tbbroker.md` §1) suggest it does not [inferred].
- How many LLVM leases are live at once in real use. Nothing logs them.
