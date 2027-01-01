# The broker's protocol

The **broker** hands out private desktops, slot numbers and TCP ports to the programs of one user,
and takes each back when the processes that use it have ended. This file is what a client of it is
written against, and what a broker has to do: `python/tests/test_broker.py` holds a broker to it.
Several programs are such a broker, and **whichever serves the pipe is the user's broker:** `bin\broker.cmd` of this repository, which the machine's Warden
starts where none runs (section 8), and `tblaunch` and `tbbroker.exe` of twinBASIC's tools. What only this repository's has is marked **(new)**.

A process under Drover needs none of this. It says `"desktop": true` in its job file ([job-file.md](job-file.md) section 6i), and asks for ports
in Droverish ([droverish.md](droverish.md) section 4d).

The text is made from `WIP.Broker.md` of the twinBASIC documentation repository, and from that
broker's source where the text there is silent. It is version 1 of the protocol.

## 1. What is handed out

- **A slot** is a number from 1 to the broker's `--max`, which no two live leases have. A client names
  its own things by it, such as a temporary folder. A slot is used again once its lease has ended, so a client
  empties what it names by the slot before it uses it.
- **A desktop** goes with each slot: slot *n* is always the desktop `<prefix>n`, such as `tbpool-3`, in
  the window station `WinSta0`. The broker makes it when a lease first needs it, and holds it open until the broker
  ends. A client starts its processes on it by name (`STARTUPINFO.lpDesktop`). Desktops are kept and handed
  on because each one made leaves something behind in `dwm.exe` for good.
- **A port** comes with a lease that asks for one: the lowest of the broker's range that no live lease has
  and that can be bound on 127.0.0.1 with `SO_EXCLUSIVEADDRUSE`. A broker may ask more of it, such as that
  nothing listens on it at any other address. It is looked at when the lease is taken and reserved by nothing afterwards, so a client binds it soon.
- **A lease** is a slot with its desktop, and a port if one was asked for. It belongs to the connection that
  took it. **It ends when that connection has released it or closed, and every process held for it has
  ended.** A held process is watched by its handle, so another process that gets its number keeps
  nothing.
- **A lease takes the lowest free slot whose desktop is made,** and only if there is none the lowest whose
  desktop is not.
- **A desktop is dirty** when its lease has ended and windows are still on it. It is handed out again
  only once they have gone. A broker that starts and finds a desktop of its names already there holds it, and
  counts it as dirty until it is empty.

The broker looks at held processes, dirty desktops and waiting requests about four times a second.

## 2. The pipe

- **The pipe** is `\\.\pipe\tbbroker-<USERNAME>`, by the environment's user name, unless the broker was given another.
  It is in byte mode and takes local clients only.
- **A message is one JSON object on one line,** in UTF-8, ended by a line feed. A carriage return
  before it is allowed. An empty line is passed over with no reply.
- **Each request gets one reply,** in the order of the requests, but for a lease that waits (section 4), whose reply
  comes once it has a slot. A client tells replies apart by `id`.
- **A client may have 65,536 bytes of a line on the way.** Once more than that has come with no line feed the
  broker answers `too-long` and closes the connection.
- **A client that has not taken a reply within 5 s** is cut off.
- **The pipe may be busy or missing for a moment** while several clients connect or start a broker at once: a
  client tries again for some seconds.

## 3. Requests and replies

A request has `op` and may have `id`, which is any JSON value. Members an op does not know are
ignored, and so is one of the wrong type, where the op can do without it.

A reply is `{"id":...,"ok":true,...}` or `{"id":...,"ok":false,"error":"<code>","message":"<text>"}`.

- **`id` comes back as the text it was written in,** character for character: `1.50` stays `1.50`, and an object keeps its
  spaces. A request with no `id` is answered without one.
- **A line that is no JSON object** is answered `bad-request`. Its `id` comes back only if it was read before the mistake.

| `op` | Members | The reply's members |
|---|---|---|
| `hello` | `client`, optional: a name for this connection, shown by `status`. `keeper`, optional (new): section 3a | `protocol`, 1; `version`, a string; `pid`, the broker's; `client`, the process id of the caller as the broker sees it; `can` (new), a list of what this broker has beyond the first: `keeper`, `ports`, `idle` |
| `lease` | `port` (bool), a port as well; `tag` (string), what it is for, shown by `status`; `wait` (bool), wait for a slot; `ports` (new), how many ports, 32 at most, beside that of `port`; `for` (new), section 3a. All optional | `lease`, its number; `slot`; `desktop`, its name; `port`, 0 if none was asked for; `ports` (new), a list, if any were asked for so |
| `hold` | `lease`, `pid`; `for` (new) | None. The lease is kept for as long as that process runs too. A lease may have several held processes |
| `release` | `lease`; `for` (new) | None. This connection keeps the lease no longer. It ends at once if no held process runs, else when the last has ended |
| `status` | | `broker`, `connections`, `slots`, `leases`, `waiting` (section 5) |
| `stop` | `idle` (bool; new, where `can` has it): only if nobody uses the broker. **One without it in `can` passes it over and stops** | None. The broker then ends, and its desktops and every lease with it |

| Code | When |
|---|---|
| `bad-request` | The line is no JSON object, has no `op`, or lacks a member the op needs |
| `unknown-op` | The broker has no such op |
| `full` | A `lease` without `wait`, and every slot is leased or dirty |
| `no-port` | A `lease` with `port`, and no port of the range is free, or the broker has no range. No slot is taken |
| `desktop` | The desktop could not be made. The message has Windows' error |
| `no-lease` | `hold` or `release` of a lease that is not there, or no longer |
| `not-yours` | `hold` or `release` of a lease that another connection took, or that this one has released |
| `no-process` | `hold` of a process that cannot be opened or has ended |
| `busy` (new) | A `stop` with `idle`, and there is a lease, one that waits or another connection |
| `too-long` | Section 2 |

A lease that finds no slot is `full` also when there is no port either: the slot is looked for first.

**`protocol` stays 1** when something is added: clients ask for exactly 1. A client ignores members it does not
know.

**Several ports are all given or none:** if there are fewer, the answer is `no-port`. **A client that wants what is new looks for it in
`can`:** a broker without it passes over the member, and gives a lease without it.

## 3a. A keeper, for who takes leases for others (new)

A program that takes leases on behalf of other processes, as Warden does, says a name for itself as `keeper` in `hello`.

- **What one connection of a keeper took, any connection that says the same name** may `hold` and `release`.
- **`for` in a `lease`** is a process id. That process then keeps the lease in the connection's place: the lease ends when it is released or
  the process has ended, and, as ever, once no held process runs. The end of the connection changes nothing. In `status` the process is the lease's `client`.
- **`for` in a `hold` or `release`** says on whose behalf it is: it is `not-yours` if the lease was taken for another process.
- **One that waits** still belongs to its connection, and is dropped with it. It is answered `no-process` if its process has ended by its turn.
- `for` from a connection that said no `keeper` is a `bad-request`.

## 4. Waiting

- **A `lease` with `wait`** that finds no free slot is put behind those that wait already, and answered when
  its turn and a slot have come. The first to ask is the first served.
- **Its port is looked for when it has a slot.** If there is none then, the answer is `no-port`, and it waits no longer.
- **One whose connection closes** is dropped.
- **A `lease` without `wait` is no part of the queue:** it takes a slot that is free at that moment, also while others wait.

## 5. What `status` says

| Member | What it is |
|---|---|
| `broker` | `pid`, `protocol`, `version`, `pipe` (its whole name), `prefix`, `max`, `ports` (`"7100-7599"`, or `""` for none), `started`, `log` (a path, or `""`) |
| `connections` | For each, `connection` (its number), `pid`, `client` (its name from `hello`, or `""`) |
| `slots` | For each slot whose desktop is made, `slot`, `desktop`, `state` (`free`, `leased` or `dirty`), `lease` (0 if none), `windows`, how many top-level windows are on it now |
| `leases` | For each, `lease`, `slot`, `desktop`, `port`, `tag`, `client` (the process that took it), `connected` (whether its connection, or the process it was taken for, still keeps it), `holds` (the held process ids), `taken`; `ports`, a list, and `keeper`, a name or `""` (new) |
| `waiting` | How many leases wait |

`started` and `taken` are local time, as `2027-01-01 17:04:00`.

## 6. The command

```
tbbroker [start] [options]   start the broker unless one runs, and wait until it answers
tbbroker status [--pipe N]   print the reply to `status`, one line of JSON
tbbroker stop [--pipe N]     end the broker
tbbroker --serve [options]   be the broker; what `start` runs
```

| Option | What | Default |
|---|---|---|
| `--pipe` | The pipe, with or without `\\.\pipe\` before it | `\\.\pipe\tbbroker-<USERNAME>` |
| `--prefix` | What the desktops' names begin with. No backslash in it | `tbpool-` |
| `--max` | The most slots, 1 to 256 | 32 |
| `--ports` | The range for ports, first and last, within 1024 to 65535; or `none` | `7100-7599` |
| `--log` | The log file, or `none`. It becomes `.1` at 1 MB | `%LOCALAPPDATA%\tbbroker\tbbroker.log` |

| Exit code | When |
|---|---|
| 0 | `start`: a broker runs. `status`: it answered. `stop`: it took the request |
| 1 | It could not be started, or did not answer |
| 2 | A mistake in the command line |
| 3 | `--serve` alone: another broker serves the pipe |
| 4 | `status` and `stop`: no broker runs |

- **Of two brokers started at once one serves.** The pipe's first instance is made with
  `FILE_FLAG_FIRST_PIPE_INSTANCE`; the other exits with 3, and its `start` reports the one that serves, with 0.
- **`start` prints** `running at <pipe>, pid <n>` for a broker it started, and no pid for one it found.
- **The broker runs until it is stopped or the user logs off.** `start` starts it outside the caller's job where it can;
  otherwise it ends with that job.

## 7. Writing a client

1. Connect once per process, and keep the connection for as long as the process may have a lease.
2. If nothing serves the pipe, run `start`, wait for its exit code 0 and connect again. Send `hello`, and check that
   `protocol` is 1.
3. Take a lease with a `tag` that says what it is for, and start the program on its `desktop`.
4. `hold` a process that lives as long as the program does, if the program is to outlive the connection.
5. `release` the lease when done, or close the connection.
6. **A lost connection voids its leases.** A new broker finds a desktop in use and waits until it is empty, but may
   give the slot's number out again later while an old program still names a folder by it.
7. Make no desktop beside the broker's, and do not run the broker elevated.

## 8. Asking Warden instead (new)

Warden passes on the same brokerage in its own messages, so that a program that talks to Warden needs no second connection. The broker alone has
the pool: a lease taken through Warden and one taken from the broker never collide. **A lease holds no lane.** The connection is that of
[monitor.md](monitor.md) section 2, and any process of the user's may ask, with no `hello`.

```json
{"t": "lease", "k": 7, "ports": 6, "tag": "app:ui/copy 2", "wait": true}
{"t": "hold", "lease": 181, "pid": 4242}
{"t": "release", "lease": 181}
{"t": "leases"}
```

| Message | Members | Answer |
|---|---|---|
| `lease` | `k`, a whole number of the asker's; `ports`, how many, 32 at most; `tag`; `wait`. All but `k` optional | `leased`: `k`, `lease`, `slot`, `desktop`, `ports` (a list, empty if none were asked for) |
| `hold` | `lease`, `pid` | `held`: `lease` |
| `release` | `lease` | `released`: `lease` |
| `leases` | | `leases`: the members of section 5; `broker` alone, `null`, if no broker runs |

- **Any of them may have a `k`,** which its answer then has too. Answers come in any order.
- **A refusal is `no`,** with `code`, one of section 3's, and `why`, and with the `k` and the `lease` of what it answers. One code is Warden's own: `broker`, when the
  broker could not be started or was lost.
- **A lease is kept by the process that asked, not by its connection.** It ends at `release`, or with that process, once no held process runs.
  Only that process, on any connection, may `hold` or `release` it. So a lease outlives a Warden that is replaced or lost.
- **A `lease` that still waits** is lost with its connection, and with that Warden: ask again.
- **Warden starts the broker** when a lease is asked for and none runs, outside its own job, and never stops it. The machine's Warden, on its usual pipe, also
  has it started as it starts itself (since release 0.43.0), so that the broker is there before any job. One that runs already stays, but for one: a broker of this repository's of an
  older release than would be started, if it is idle, is asked to stop, and the newer one started (since release 0.44.0).
- **`{"t": "unleased", "lease": 181}`** is sent, unasked, on the connection that took the lease, if it is still open and to the same Warden, when the broker is lost
  and the lease with it.
- **Any broker that serves the pipe will do** (since release 0.44.0), also one with nothing of what is new, such as `tblaunch`'s. Warden then watches the process that asked by itself, and the
  asker sees two differences: `ports` is 1 at most, else `no-port`; and once the Warden that took a lease has been replaced, no `release` ends it, only the end of its process. If that
  Warden is lost and not replaced, the lease is over at once, and the desktop is given out again once it has no window.
