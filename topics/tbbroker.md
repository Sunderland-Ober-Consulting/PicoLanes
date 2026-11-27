# tbbroker: inventory

tbbroker is a single-threaded twinBASIC Windows program. It serves leases over the named pipe `\\.\pipe\tbbroker-<USERNAME>`. A
lease is a *slot*, which is always a private desktop, plus an optional loopback port. The lease ends when its connection has
closed or released it **and** every process held for it has ended. It knows nothing about cores or named locks. Every lease
takes a desktop slot (32 by default). Its clients are written in Node.js (docs repo), twinBASIC (tblaunch), and Python (wsl-project,
ide-project). From 2026-11-14 to 2026-11-25 the log shows at most 11 leases live at once, a median lease of 2 to 6 s, and no lease
ever queued. Two facts change the picture of "installed once and shared". First, inside the Claude desktop app, `%LOCALAPPDATA%\tbbroker` is
a per-app virtualized folder. Second, the app's job forbids breakaway. Under both, the broker you get depends on who started it.

**Sources and how to read the citations.** `docs:` = `<project>` (HEAD `d12895c1`); `lr:` =
`<project>\.claude\wsl-project`, branch `main` (HEAD `26ac73bd`); `ide-project:` = `<project>` (HEAD `53f9e3b57`); `inst:` = `%LOCALAPPDATA%\tbbroker` = `%USERPROFILE%\AppData\Local\tbbroker`; `pkg:` =
`%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local\tbbroker`. Each claim is tagged **[stated]** (a document says it),
**[read]** (seen in code or on disk) or **[inferred]** (my conclusion, from what is named). Nothing was run, connected to, or
changed. The log figures come from a script of mine run over the log files (in `%TEMP%`).

## 1. What it is and where it lives

| | |
|---|---|
| Sources | `docs:scripts/broker/src/Sources/` (11 `.twin` modules, ~1,700 lines) and `src/Settings`; packed as `docs:scripts/broker/tbbroker.twinproj` [read] |
| Why it exists | each `CreateDesktop` leaks about two handles in DWM that are never freed, so desktops are made once and reused (`docs:WIP.Broker.md:12-25`); fixed ports collided (`:27-38`) [stated] |
| Build | `node scripts/tbbroker.mjs install` runs `scripts/tbbuild.mjs … --build` with `TB_BROKER=off` (`docs:scripts/tbbroker.mjs:62-68`). tbbuild drives a **twinBASIC IDE install** over DevTools (`docs:scripts/tbbuild.mjs:1-7`). So building needs Node, the docs checkout, and a twinBASIC IDE (BETA ≥ 1007 by the docs repo's rule, `docs:WIP.md:131`) [read]. **Not built "by tblaunch"**: tblaunch *compiles the same `Broker*` modules into itself* (below) [read] |
| No gate builds it | `docs:WIP.Broker.md:56-59` [stated]. Its tests (`docs:test/broker.test.mjs`, 14 tests, about 7 s) are in `test.bat` but skip unless `TBBROKER_EXE` is set (`docs:test/broker.test.mjs:17-21`, `docs:test.bat:118-122`) [read] |
| Install location | `node scripts/tbbroker.mjs install` copies the exe to `%LOCALAPPDATA%\tbbroker\tbbroker.exe`. If a running broker holds that exe, the old one is renamed `.old-<ms>` first (`docs:scripts/tbbroker.mjs:75-96`) [read] |
| Installed copy today | `tbbroker.exe` 231,424 bytes, 2026-11-17 23:06, SHA-256 `f955c7f6…38d3`. It is byte-identical to `docs:scripts/broker/Build/tbbroker_win32.exe`, `lr:linux/vendor/tbbroker/tbbroker.exe` and the hash ide-project records (`ide-project:tools/tbbroker/README.md:15`) [read]. The `.old-1795074005331` file decodes to 2026-11-19 08:40:05, the same second the log records `stop requested by pid 21540` and a new broker serving at 08:40:18 [read]. So an install ran then [inferred] |
| Other copies | `lr:linux/vendor/tbbroker/` (`lr:linux/vendor/VENDORED.md:15-26`) and `ide-project:tools/tbbroker/` [read]. tblaunch's in-process copy is served from `tblaunch-broker-<size>-<hash>.exe` in the same folder (`lr:RESUME.md:761-766`; one exists in `pkg:`, dated 2026-10-18) [stated/read] |

**The installed folder is two folders** [read, on disk]. A process inside the Claude desktop app (this session's Git Bash, `cmd`)
lists `%LOCALAPPDATA%\tbbroker` as the `pkg:` folder: both exes, the tblaunch copy, and logs that end 2026-11-16 17:47. A process
outside the app's container (here, Python started through the WindowsApps alias) lists the real `inst:` folder. That folder holds **only**
`tbbroker.log` (to 2026-11-25 07:04) and `tbbroker.log.1`, and **no exe**. ide-project's README explains it the same way. In an app session, writes
under `%LOCALAPPDATA%` land in `Packages\Claude_*\LocalCache\Local\`, which processes outside the app do not see. A broker started
outside the app runs from the package path and logs to the real folder. The pipe is not redirected (`ide-project:tools/tbbroker/README.md:26-44`) [stated].
Consequences [inferred from the above]:
- "Installed once for every checkout" holds only inside the app.
- A Node client run from a terminal outside the app finds no exe (`docs:scripts/lib/tb-broker.mjs:74-77`) unless a broker already serves the pipe.
- wsl-project's Python `deploy()` run outside the app would put its vendored copy into the real folder (`lr:linux/loader/user32/test/tbbroker_client.py:34-60`).

**Starting and stopping** [read unless marked]:
- Any client starts the broker when the pipe does not open, by running `tbbroker.exe start` (`docs:WIP.Broker.md:169-174`). `start` checks whether the pipe answers, then
  `CreateProcess` `--serve` with `DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP|CREATE_BREAKAWAY_FROM_JOB`. On `ERROR_ACCESS_DENIED` it starts it again
  without breakaway, and "the broker then lives as long as the job". It waits up to 10 s for the pipe
  (`docs:scripts/broker/src/Sources/BrokerMain.twin:60,242-297`).
- The docs say Node's own job allows breakaway (`docs:WIP.Broker.md:84-88`) [stated]. ide-project says every process of a Claude app session
  is in a job that **forbids** breakaway, so a broker started there ends with the app. ide-project therefore starts it through WMI
  `Win32_Process.Create` (`ide-project:tools/tbbroker/README.md:32-35`; `ide-project:tools/run-tests.py:1141-1260`) [stated/read]. The two
  log folders fit this. Brokers started inside the app logged into `pkg:` (2026-11-14 to 16). From 2026-11-16 22:27 on, the brokers logged into `inst:`.
  The first lease each of them gave was `ide-project run-tests ide-project` [inferred from the logs].
- It runs until logoff or `tbbroker stop`; there is no idle exit (`docs:WIP.Broker.md:80-82`) [stated]. `stop` is a pipe request (`BrokerServer.twin:346-349`).
- Two copies: the first pipe instance is made with `FILE_FLAG_FIRST_PIPE_INSTANCE`, so the second `--serve` exits 3 and `start` reports
  the one that serves (`BrokerServer.twin:79-87,110-114`; `BrokerMain.twin:276-284`).
- tblaunch's built-in broker ("1.0 tblaunch") serves the **same default pipe** (`lr:src/launcher/Sources/BrokerClient.twin:10-11,63-66`;
  `lr:src/launcher/Sources/BrokerHost.twin:13-17`). Whichever of the two starts first serves everyone; `hello`'s `version` tells them apart [read].
- Not running now: no `tbbroker`/`tblaunch` process and no matching pipe name (process and `\\.\pipe\` listing, 2026-11-27) [read].
- Versioning: there is no version check between a checkout's sources and the installed exe. `version` is the constant "1.0" plus a suffix
  (`BrokerServer.twin:47-49`; `BrokerHost.twin:22`). A running broker keeps running its old exe after an install, until it is stopped, which
  voids every lease (`docs:scripts/tbbroker.mjs:9-12`). wsl-project and ide-project never overwrite an installed exe, whatever its age
  (`lr:linux/vendor/VENDORED.md:23-26`; `ide-project:tools/tbbroker/README.md:22-24`) [read/stated].

## 2. Protocol

Documented in `docs:WIP.Broker.md:122-162` ("the contract a client is written from", `:7-8`). As implemented [read]:

- **Transport.** Named pipe, default `\\.\pipe\tbbroker-` + `%USERNAME%` (`BrokerMain.twin:104-106`). Duplex, overlapped, byte mode,
  `PIPE_REJECT_REMOTE_CLIENTS`, unlimited instances, 64 KB buffers, default security descriptor (`BrokerServer.twin:26-31,112-114`).
- **Framing.** One JSON object per line, UTF-8, LF-terminated, with an optional CR before the LF (`BrokerConn.twin:50-65`). A line longer than 64 KB gets `too-long` and the
  connection is closed (`BrokerServer.twin:42,186-189`). A reply not taken within 5 s cuts the client off (`:44,277-282`).
- **Parser.** A hand-written parser takes strings, numbers, true, false and null. **Object and array members are skipped and read as absent**
  (`BrokerRequest.twin:1-4`). `id` is echoed as its raw JSON text (`:46`).
- **Replies.** `{"id":…,"ok":true,…}` or `{"id":…,"ok":false,"error":code,"message":text}` (`BrokerServer.twin:288-307`).

| op | request members | reply members | code |
|---|---|---|---|
| `hello` | `client` (name, optional) | `protocol` 1, `version`, `pid` (broker), `client` (caller's pid from `GetNamedPipeClientProcessId`) | `BrokerServer.twin:319-322,197` |
| `lease` | `port` (bool), `tag` (string), `wait` (bool) | `lease` id, `slot`, `desktop` name, `port` (0 if not asked) | `:323-329`; `BrokerPool.twin:191-243` |
| `hold` | `lease`, `pid` (numbers) | none | `:330-336`; `BrokerPool.twin:251-278` |
| `release` | `lease` | none | `:337-343`; `BrokerPool.twin:280-296` |
| `status` | none | `broker`{pid, protocol, version, pipe, prefix, max, ports, started, log}, `connections`[], `slots`[] (only made ones), `leases`[{lease, slot, desktop, port, tag, client, connected, holds[], taken}], `waiting` | `:357-373`; `BrokerPool.twin:363-400` |
| `stop` | none | none, then the broker exits | `:346-349` |

Error codes: `bad-request`, `unknown-op`, `full`, `no-port`, `desktop`, `no-lease`, `not-yours`, `no-process`, `too-long`
(`docs:WIP.Broker.md:146-158`), matching the code paths above [read]. Clients require `protocol === 1` exactly
(`docs:scripts/lib/tb-broker.mjs:112-115`; `lr:linux/loader/user32/test/tbbroker_client.py:94-96`; `lr:src/launcher/Sources/BrokerClient.twin:158`) [read].

## 3. Lease model

- **What a lease holds**: `Id`, `Slot`, `Port`, `Tag`, `ConnId` (0 once closed or released), `ClientPid`, `Taken`, and `Holds` (pid
  plus process handle) (`BrokerLease.twin:1-15`) [read]. **Every lease takes a slot, and a slot is a desktop.** The lowest free slot is used. If none is free, the lowest never-made one is made with
  `CreateDesktopW` (`BrokerPool.twin:163-186`) [read].
- **No slot free**: without `wait`, the request fails `full` at once. With `wait`, the request is queued and the client gets **no reply until
  a slot is free**, so a waiting client blocks rather than polls (`BrokerPool.twin:195-212`) [read]. A port request that finds no port fails
  `no-port` at once, even from the queue (`:215-227,352-358`) [read].
- **Fairness**: FIFO. Each 250 ms tick serves waiters in order and stops at the first one that still finds no slot (`BrokerPool.twin:347-361`).
  A request that does not wait is given a free slot even while others wait (`:195`), so it can jump the queue [read]. No priority, no per-client cap [read].
- **How it ends**: `release`, or the connection closing (`ConnClosed`), sets `ConnId = 0`. `Settle` then ends any lease with no connection
  and no held process still running (`BrokerPool.twin:293-338`) [read]. The end of a held process is seen by polling `WaitForSingleObject(h, 0)` on the
  handle taken at `hold` (`OpenProcess(SYNCHRONIZE|PROCESS_QUERY_LIMITED_INFORMATION)`), every 250 ms tick (`:264-276,317-324,341-345`).
  So a reused pid cannot keep a lease alive. **No job objects** are used. A connection close is seen at once, through the I/O completion port
  (`BrokerServer.twin:174-176,231-247`) [read].
- **Cleanup**: when a lease ends, the desktop's top-level windows are counted. With none, the slot is free; otherwise it is *dirty* and is
  rechecked every tick until it is empty (`BrokerPool.twin:111-122,328-335`) [read]. Desktops are never closed while the broker runs. A
  broker that starts and finds pool desktops already there holds them as dirty (`:69-79`) [read]. The broker kills nothing and
  removes no folders. Clients empty what they name by slot (`docs:WIP.Broker.md:98-101`) [stated].
- **Timeouts**: the broker has none on leases; a lease lives as long as its holders. Client side: Node and the wsl-project Python client wait forever for a
  queued lease (`docs:scripts/lib/tb-ide.mjs:160`; `tbbroker_client.py:126`), tblaunch waits 600 s (`BrokerClient.twin:52-54,71-74`) [read],
  and ide-project waits 300 s (`ide-project:tools/run-tests.py:903`) [read, comment].
- **Broker death**: leases are void, and state is kept only in memory [read: no persistence in any module]. A new broker finds the desktops dirty
  until they are empty, but "a slot may be reused while the old program still names folders by it" (`docs:WIP.Broker.md:183-187`) [stated].

## 4. Limits and configuration

| knob | default | where | meaning |
|---|---|---|---|
| `--pipe` | `\\.\pipe\tbbroker-<USERNAME>` | `BrokerMain.twin:104-106,112` | the endpoint |
| `--prefix` | `tbpool-` | `:113,143-148` | desktop names `<prefix>1..max` |
| `--max` | 32 (1 to 256) | `:114,149-158` | **number of slots, so of desktops and of concurrent isolated runs; not cores** |
| `--ports` | 48000-48199 or `none` | `:115-116,159-180` | candidate ports, checked by an exclusive bind on 127.0.0.1 when leased, never reserved after that (`BrokerPool.twin:125-159`) |
| `--log` | `%LOCALAPPDATA%\tbbroker\tbbroker.log` or `none` | `:117,181-182` | rotated to `.log.1` past 1 MB, one generation kept (`BrokerText.twin:19-20,116-132`) |
| tick | 250 ms | `BrokerServer.twin:45` | process-end and dirty-desktop polling, queue service |
| line limit / write timeout | 64 KB / 5 s | `:42,44` | |
| start wait | 10 s | `BrokerMain.twin:60` | |

Client-side knobs [read]: `TBBROKER_EXE` (Node only, `docs:scripts/lib/tb-broker.mjs:30-33`; wsl-project's client deliberately ignores it,
`lr:CROSS-RESUME.md:97-98`); `TB_BROKER=off` (Node `docs:scripts/lib/tb-ide.mjs:114,150-157`, tblaunch `BrokerClient.twin:131`);
`TBLAUNCH_BROKER_PIPE`, `TBLAUNCH_BROKER_OPTIONS` (tblaunch, `BrokerClient.twin:6-11,165-172`). The installed broker has always served
with the defaults: every `serving` line in both logs reads `slots tbpool-1-32, ports 48000-48199` [read].

## 5. Clients

| client | language | file | notes |
|---|---|---|---|
| Node | JS | `docs:scripts/lib/tb-broker.mjs` | `connectBroker` starts the broker if needed, then retries ENOENT/EBUSY for 5 s (`:57-67,98-117`). One socket, unref'd while idle (`:149,162`). Replies matched by id. `onLost` [read] |
| Node wrapper | JS | `docs:scripts/lib/tb-ide.mjs:104-183` | **one connection per process** (`sharedBroker`). `leaseSlot` always asks `wait:true`. `handTo(pid)` = `hold` then `release` [read] |
| wsl-project | Python | `lr:linux/loader/user32/test/tbbroker_client.py` | standard library, Windows only. **One connection per `Lease`** (`:123-126`). `wait:true`. Blocking reads with no timeout (`:102-106`). Released at `atexit` or on close. Starts `tbbroker.exe start` on **any** `OSError` opening the pipe (`:69-85`). `deploy()` copies the vendored exe only if none is installed (`:34-60`) [read] |
| tblaunch | twinBASIC | `lr:src/launcher/Sources/BrokerClient.twin` | one connection per process, `wait:true` up to 600 s, starts `tblaunch broker start` itself. `TB_BROKER=off` or a failure falls back to a desktop of its own, with a note (`lr:RESUME.md:785-786`) [read/stated] |
| ide-project | Python | `ide-project:tools/run-tests.py:890-1260` | its own client and WMI start route; installs its vendored copy only if the hash matches (`ide-project:tools/tbbroker/README.md:16-21`) [read/stated] |
| CLI | twinBASIC | `BrokerMain.twin:300-332` | `tbbroker status` / `stop` send one request and print the reply [read] |

**Call sites, docs repo** [read]:
- `tbbuild` (`scripts/tbbuild.mjs:300`) and `tbrun` (`scripts/tbrun.mjs:411`): one lease per run, held for the run.
- `check_examples`: one lease per lane, `--jobs` default 4 (`scripts/check_examples.mjs:946-952`; `scripts/lib/example-batches.mjs:49`).
- `sweep_attributes`: one per lane, default 4 (`scripts/sweep_attributes.mjs:231,460-463`), plus a preflight lease (`:538`).
- `shoot_docs`: one per job (`:17370`, with a port when the setup asks), plus a "programs" lease (`:11614`).
- `lane-runner` (addin-test, ide-test): one lease per lane, handed to the lane's process, default 2 at once (`scripts/lib/lane-runner.mjs:137,280`).
- `Lane` outside a runner (`scripts/lib/tb-lane.mjs:141`).
- `launchIde` and `launchOnDesktop` lease their own when given no slot (`scripts/lib/tb-ide.mjs:284,534`).
- About 35 files import these helpers (grep of `leaseSlot|launchOnDesktop|launchIde`).

**Call sites, wsl-project** [read]:
- `u32ops.py:641`: one per process, for its private desktop.
- `mbprobe.py:251`: a child process; the lease ends with it.
- `harness_rules_selftest.py:431`: a bare connection for `status`.
- The owner's rule: every desktop a test uses is a tbbroker lease (`lr:CROSS-RESUME.md:88-98`) [stated].

**With no broker** [read]:
- Node: `leaseSlot` throws when the broker cannot be started. A lane then reports `FAILED … no slot for the lane` (`lane-runner.mjs:279-284`).
- Python: `u32ops` goes without a desktop (`:642-643`), and `mbprobe` writes a fatal result and exits 2 (`:252-254`).
- tblaunch: falls back to a desktop of its own.

**Real use, from the logs** [read; figures from my script]:

| log | span | brokers | leases | peak live | lease length (median / p90 / p99 / max) | queued | ports |
|---|---|---|---|---|---|---|---|
| `inst:` (real) | 2026-11-16 22:27 to 11-25 07:04 | 6 | 5,373 | **8** (11-19 15:16: check_examples ×5, shoot_docs ×2, ide-project ×1) | 6 s / 65 s / 174 s / 13.1 h (`ide-project run-tests`) | 0 | 0 |
| `pkg:` (app view) | 2026-11-14 21:24 to 11-16 17:47 (older lines rotated out) | 2 | 4,284 | **11** (11-14 22:42: 10 tblaunch, 1 tbrun) | 2 s / 16 s / 233 s / 20 min | 0 | 0 |

- In the `inst:` window, time with 0 leases live was about 577,000 s, with 1 about 129,000 s, with 2 about 10,700 s, and with 3 or more about 5,500 s.
- Tags by count: `user32 test` 2,320, `ide-project run-tests` 1,281, `check_examples` 400, `tbrun …` many, `shoot_docs` 199. In `pkg:`, `tblaunch …` 2,921 and `tbbuild` 890.
- 4 leases ended dirty in `inst:`.
- Log timestamps are in whole seconds, so short leases round to 0 to 1 s.

## 6. Reach

- **From WSL: not today** [inferred]. The pipe is a Windows named pipe that rejects remote clients (`BrokerServer.twin:29,114`). WSL 2 Linux
  processes run in a VM, and no WSL-side code in wsl-project talks to it. The only broker callers under `lr:linux/` are Windows-side Python, and
  the self-test SKIPs when `os.name != "nt"` (`harness_rules_selftest.py:423-424`) [read]. A Linux process would need a Windows-side
  process to hold the connection for it: an interop-launched `python.exe` or `node.exe`, or a pipe relay. `hold` takes a Windows pid, so a Linux
  process's lifetime could only be tracked through that proxy's connection [inferred from `BrokerPool.twin:264`].
- **Non-twinBASIC projects: yes, as clients** [read]. The protocol is plain JSON lines, and ide-project already has its own Python client. What a client
  needs: Windows, the same user (the pipe name contains `%USERNAME%`, with the default DACL), an installed exe or a running broker, and a
  start route that survives the caller's job (WMI inside a Claude app session, per ide-project). Building or changing the broker still needs
  twinBASIC (§1).

## 7. Fitness for a core budget and named locks

Facts that bear on extending it [read unless marked]:

- **What can be reused as it is.** The lifetime machinery is general: a connection plus held process handles, and `Settle`
  (`BrokerPool.twin:300-338`). The FIFO waiter queue with blocking replies is too (`:347-361`). So are `status` and the log, and the per-process client connection in all
  four clients.
- **What is tied to desktops.** `BrokerLease.Slot` is required, and `Take` always takes a slot and makes its desktop
  (`BrokerPool.twin:191-243`). A core-only or lock-only lease would need a new op, or a `Take` path that takes no slot. Otherwise each core lease would use a desktop, and a slot
  of the 32 (`--max`) [inferred].
- **Queue shape.** There is one queue, and its head blocks everything behind it (`:349-353`). The only resource it counts is slots. N-core grants and
  lock waits need either per-resource queues or a policy for a large request at the head (wait, or let smaller ones pass) [inferred].
- **Wire format.** Request members must be scalars: objects and arrays are skipped (`BrokerRequest.twin:1-4`). A request such as
  `"locks":["afd"]` would need parser work, or one lock per request [read/inferred]. Unknown members are ignored and unknown ops get `unknown-op`, so new ops can
  be added under protocol 1 without breaking old clients. Raising `protocol` breaks every client, since each checks `=== 1` (§2).
- **One thread.** All work runs on one thread. Each reply is a synchronous write that can block the loop for up to 5 s if the client does not read
  (`BrokerServer.twin:261-286`), and the log opens, writes and closes the file for every line (`BrokerText.twin:116-132`). A stalled client delays
  every other client's grants for up to 5 s per reply [inferred]. The docs chose this to avoid the twinBASIC runtime's undocumented thread safety
  (`docs:WIP.Broker.md:214-218`) [stated].
- **Latency.** The end of a held process is noticed on the 250 ms tick, a closed connection at once (§3).
- **State.** Everything is in memory. There is no record of durations or past runs (only the log), so lane balancing by recorded durations would need
  new storage [read].
- **Build and change cost.**
  - Building needs a twinBASIC IDE install, the docs repo's Node `tbbuild`, and `TB_BROKER=off` (§1).
  - The `Broker*` modules are compiled verbatim into tblaunch. Renaming or adding a module, or changing `BrokerHost`'s members, "is done with the tblaunch session"
    (`docs:WIP.md:242`; `BrokerMain.twin:4-8`) [stated/read].
  - A new exe must be copied into wsl-project's vendor folder (and its VENDORED entry), and into ide-project's vendor folder (with the hash constant in `run-tests.py`)
    (`lr:linux/vendor/VENDORED.md:20-21`; `ide-project:tools/tbbroker/README.md:16-21`) [stated].
  - Installing it means `tbbroker stop`, which voids live leases, and clients never replace an installed exe (§1).
- **Reach.** Windows only, and not from WSL (§6). The Afd lock that must be serialised lives on the Linux side today, as an `flock` on
  `work/check-all/afd.lock` inside the checkout (`lr:linux/check-all.sh:22-24,38-40,105`) [read]. So it is per checkout, not machine-wide
  [inferred from the path].

*Opinion (clearly mine).* The lease lifetime and the queue are the parts worth keeping, and they would be small to rewrite. Two things weigh against
extending this program: the twinBASIC build chain with three vendored copies and a shared source with tblaunch, and the lack of WSL reach. A separate broker could use
the same model and wire style. tbbroker would then keep only desktops.

## 8. Known problems

- `tbbroker_client.py`: "a pipe-handle leak in `Broker.__init__`; one broker connection per script" (`lr:CROSS-RESUME.md:1412`) [stated]. In the code, a failure in `hello` other than the protocol check leaves the pipe open (`tbbroker_client.py:90-96`) [read].
- The Claude app's job forbids breakaway, so a broker started by `tbbroker start` from an app session dies with the app. The app's
  file virtualization splits the install and the log into two folders (§1; `ide-project:tools/tbbroker/README.md:26-44`) [stated/read].
- A request that does not wait can take a free slot ahead of queued waiters (`BrokerPool.twin:195`) [read].
- A port is checked, not reserved: "bind it soon" (`docs:WIP.Broker.md:114-116`) [stated].
- After a broker restart, a slot may be reused while an old program still names folders by it (`docs:WIP.Broker.md:183-187`) [stated].
- The log keeps one 1 MB generation, so `pkg:` history before 2026-11-14 21:24 is gone (`BrokerText.twin:19-20,122-124`) [read].
- Old `tblaunch-broker-*.exe` copies were never removed (fixed in r12a: `lr:RESUME.md:791-795`) [stated]. One from 2026-10-18 is still in `pkg:` [read].
- Fixed: clients raced at start-up with ENOENT. The broker now listens again at once after a failed instance (commit `e3339727`;
  `BrokerServer.twin:205-214`; `docs:WIP.Broker.md:170-173`) [read/stated].
- No idle exit, by the owner's choice (`docs:WIP.Broker.md:80`) [stated]. Do not start it elevated (`:93-94`) [stated].
- "Only win32 run" and "a broker started inside a job without breakaway … not tested" were left open for tblaunch's copy (`lr:RESUME.md:790-792`) [stated].

## 9. Open questions

- Which exe the brokers in `inst:`'s log ran from: the package-folder path, as ide-project says, or another. Their command lines are not in the log.
- Whether brokers started from inside the app (the `pkg:` log) died when the app closed. The `pkg:` log just stops (2026-11-16 17:47) with no `stopped` line.
- Which processes inside the app read `%LOCALAPPDATA%` virtualized and which do not. This session's Bash and `cmd` saw `pkg:`. Python through the
  WindowsApps alias saw `inst:`. The Python that wsl-project's batch uses was not checked.
- Whether a Windows interop process started from WSL would be inside the app's job or container.
- Whether ide-project is a twinBASIC project; its broker use is documented only from its README and the call sites named above.
- The desktop-heap cost of raising `--max`, measured nowhere I found.
