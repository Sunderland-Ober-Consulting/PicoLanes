# tbbroker: inventory

**Of the twinBASIC program, as it was read.** This repository's broker is in [broker.md](broker.md), and carries no copy of this one since release 0.44.0.

tbbroker is a single-threaded twinBASIC Windows program. It serves leases over the named pipe `\\.\pipe\tbbroker-<USERNAME>`. A
lease is a *slot*, which is always a private desktop, plus an optional loopback port. The lease ends when its connection has
closed or released it **and** every process held for it has ended. It knows nothing about cores or named locks. Every lease
takes a desktop slot (32 by default). Two facts change the picture of "installed once and shared". First, inside the Claude desktop app, `%LOCALAPPDATA%\tbbroker` is
a per-app virtualized folder. Second, the app's job forbids breakaway. Under both, the broker you get depends on who started it.

Under PicoLanes it is the shared service `tbbroker` (`shared-services.md` section 6): a holder in Python makes sure a broker runs, from
this repository's copy of the executable, and does not end it.

**How to read the citations.** `docs:` = the docs repository (twinBASIC-documentation), where the
broker's sources are; a bare `Broker*.twin` is one of them. `inst:` = the real
`%LOCALAPPDATA%\tbbroker`; `pkg:` =
`%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local\tbbroker`. Line numbers are those of
the sources as they were read. Each claim is tagged **[stated]** (a document says it), **[read]**
(seen in code or on disk) or **[inferred]** (a conclusion, from what is named). Nothing here was
run, connected to, or changed.

## 1. What it is and where it lives

| | |
|---|---|
| Sources | `docs:scripts/broker/src/Sources/` (11 `.twin` modules, ~1,700 lines) and `src/Settings`; packed as `docs:scripts/broker/tbbroker.twinproj` [read] |
| Why it exists | each `CreateDesktop` leaks about two handles in DWM that are never freed, so desktops are made once and reused (`docs:WIP.Broker.md:12-25`); fixed ports collided (`:27-38`) [stated] |

**The installed folder is two folders** [read, on disk]. A process inside the Claude desktop app (this session's Git Bash, `cmd`)
lists `%LOCALAPPDATA%\tbbroker` as the `pkg:` folder: both exes, tblaunch's copy of its broker, and logs that end 2026-11-16 17:47. A process
outside the app's container (here, Python started through the WindowsApps alias) lists the real `inst:` folder. That folder holds **only**
`tbbroker.log` (to 2026-11-25 07:04) and `tbbroker.log.1`, and **no exe**. In an app session, writes
under `%LOCALAPPDATA%` land in `Packages\Claude_*\LocalCache\Local\`, which processes outside the app do not see. A broker started
outside the app runs from the package path and logs to the real folder. The pipe is not redirected [stated].
Consequence [inferred from the above]: "installed once for every checkout" holds only inside the app.

**Starting and stopping** [read unless marked]:
- Any client starts the broker when the pipe does not open, by running `tbbroker.exe start` (`docs:WIP.Broker.md:169-174`). `start` checks whether the pipe answers, then
  `CreateProcess` `--serve` with `DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP|CREATE_BREAKAWAY_FROM_JOB`. On `ERROR_ACCESS_DENIED` it starts it again
  without breakaway, and "the broker then lives as long as the job". It waits up to 10 s for the pipe
  (`docs:scripts/broker/src/Sources/BrokerMain.twin:60,242-297`).
- The docs say Node's own job allows breakaway (`docs:WIP.Broker.md:84-88`) [stated]. Every process of a Claude app session
  is in a job that **forbids** breakaway, so a broker started there ends with the app; a client there has to start it another way,
  such as WMI `Win32_Process.Create` [stated].
- It runs until logoff or `tbbroker stop`; there is no idle exit (`docs:WIP.Broker.md:80-82`) [stated]. `stop` is a pipe request (`BrokerServer.twin:346-349`).
- Two copies: the first pipe instance is made with `FILE_FLAG_FIRST_PIPE_INSTANCE`, so the second `--serve` exits 3 and `start` reports
  the one that serves (`BrokerServer.twin:79-87,110-114`; `BrokerMain.twin:276-284`).
- tblaunch's built-in broker ("1.0 tblaunch") serves the **same default pipe**. Whichever of the two starts first serves
  everyone; `hello`'s `version` tells them apart [read].
- Versioning: there is no version check between a checkout's sources and the installed exe. `version` is the constant "1.0" plus a suffix
  (`BrokerServer.twin:47-49`). A running broker keeps running its old exe after an install, until it is stopped, which
  voids every lease (`docs:scripts/tbbroker.mjs:9-12`) [read/stated].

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
(for one, `docs:scripts/lib/tb-broker.mjs:112-115`) [read].

## 3. Lease model

- **Broker death**: leases are void, and state is kept only in memory [read: no persistence in any module]. A new broker holds the
  desktops it finds as dirty until they are empty, but "a slot may be reused while the old program still names folders by it" (`docs:WIP.Broker.md:183-187`) [stated].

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

## 5. Clients

The broker's own CLI, `tbbroker status` and `tbbroker stop`, sends one request and prints the reply
(`BrokerMain.twin:300-332`) [read]. The other clients are the projects' own.

## 6. Reach

- **From WSL: not today** [inferred]. The pipe is a Windows named pipe that rejects remote clients (`BrokerServer.twin:29,114`). WSL 2 Linux
  processes run in a VM; in a project of long Python units under WSL, only its Windows-side Python talks to the broker [read]. A Linux process would need a Windows-side
  process to hold the connection for it: an interop-launched `python.exe` or `node.exe`, or a pipe relay. `hold` takes a Windows pid, so a Linux
  process's lifetime could only be tracked through that proxy's connection [inferred from `BrokerPool.twin:264`].
- **Non-twinBASIC projects: yes, as clients** [read]. The protocol is plain JSON lines, and a native C IDE's Python test runner already has its own
  client. What a client needs: Windows, the same user (the pipe name contains `%USERNAME%`, with the default DACL), an installed exe or a
  running broker, and a start route that survives the caller's job (WMI inside a Claude app session). Building or changing the broker
  still needs twinBASIC.

## 7. Fitness for a core budget and named locks

tbbroker was not extended: Warden is a separate server, and tbbroker keeps only desktops. What
stands in the way of extending it [read unless marked]:

- **A lease is tied to a desktop.** `BrokerLease.Slot` is required, and `Take` always takes a
  slot and makes its desktop (`BrokerPool.twin:191-243`). A lease of cores or of a lock would
  use one of the 32 slots (`--max`) or need a new op [inferred].
- **One queue,** whose head blocks everything behind it (`:349-353`); the only resource it
  counts is slots. N-core grants and lock waits would need per-resource queues [inferred].
- **Request members must be scalars:** objects and arrays are skipped (`BrokerRequest.twin:1-4`).
  New ops can be added under protocol 1, since unknown ops get `unknown-op`; raising `protocol`
  breaks every client, since each checks `=== 1` (section 2).
- **One thread.** A reply is a synchronous write that can block the loop for up to 5 s if the
  client does not read (`BrokerServer.twin:261-286`); the docs chose this to avoid the
  twinBASIC runtime's undocumented thread safety (`docs:WIP.Broker.md:214-218`) [stated].
- **State is in memory only,** with no record of durations.
- **Windows only, and not from WSL** (section 6). A lock that a project under WSL must serialise
  on may be an `flock` inside its checkout: per checkout, not machine-wide [read].

## 8. Known problems

- The Claude app's job forbids breakaway, so a broker started by `tbbroker start` from an app session dies with the app. The app's
  file virtualization splits the install and the log into two folders (§1) [stated/read].
