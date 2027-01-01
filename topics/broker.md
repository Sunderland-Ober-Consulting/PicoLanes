# The broker in Python

tbbroker, the broker of private desktops, slots and ports, becomes a Python program of this
repository. What it is today is in [tbbroker.md](tbbroker.md). **Nothing here is built.** Section 1
is the owner's (2027-01-01, `owner-decisions.md`, "Services"), and so are four points of section 3, marked
*confirmed*; the rest is the session's proposal.

## 1. Decided

- The broker is maintained here, as part of the Python code, and no longer as a twinBASIC program.
- It runs as a process of its own, not inside Warden.
- Its own protocol stays, and **Warden offers the same brokerage in its own messages.**

## 2. The slices, in the order to build them

| Slice | What | Where |
|---|---|---|
| 1. Contract | The protocol as the docs repository's `WIP.Broker.md` has it, and its 14 tests, run first against `tbbroker.exe` and then against the new broker | `spec/`, `python/tests/` |
| 2. Pool | Slots, leases, held processes, the queue, dirty desktops. It calls nothing of Windows, so it is tested on a virtual clock | `python/broker/` |
| 3. Windows' calls | Make and open a desktop, count its windows. Process handles and the check of a port are there | `python/lanebase/` |
| 4. Pipe server | One JSON object a line, in byte mode. Warden's connections are framed as messages and do not serve for it | `python/broker/` |
| 5. Command and start | `start`, `status`, `stop`; an installed copy, as Warden has; a start outside the app's job through WMI | `python/broker/`, `warden/install.py`, `warden/outside.py` |
| 6. Warden's messages | Section 3 | `python/warden/` |
| 7. Clients | `hold.py`, `lookout/trial.py`, and Drover's `desktop` field through section 3 | as named |

## 3. Brokerage in Warden's messages

**The broker alone owns the pool.** Warden is a client of it, keeps no second pool and gives no slot
numbers of its own, so a lease taken through Warden and one taken from the broker never collide.
This is no part of dispatch: a lease holds no lane.

**All that the broker offers passes through, and the broker's scope stays as it is** (the owner, 2027-01-01): a slot,
its desktop, a port, `hold`, `release`, the queue and the status. No temporary folders, which it never had.

```json
{"t":"lease","k":7,"ports":6,"tag":"app:ui/copy 2","wait":true}
{"t":"leased","k":7,"lease":181,"slot":3,"desktop":"tbpool-3","ports":[48000,48001,48002,48003,48004,48005]}
{"t":"no","k":7,"code":"full","why":"all 32 slots are leased or not yet empty"}
{"t":"hold","lease":181,"pid":4242}
{"t":"release","lease":181}
{"t":"leases"}
```

- **A lease is always a slot with its desktop,** and as many ports as `ports` says, none by default (section 3a).
- **`hold`** has one more process keep the lease, such as an IDE that outlives the tool that started it. **`leases`** is
  answered with the broker's `status`. The broker's `stop` is not passed on: it voids everybody's leases.
- **The codes of a `no`** are the broker's (`full`, `no-port`, `desktop`, `no-lease`, `not-yours`, `no-process`).
- **`k` is the asker's number for the request,** apart from the numbers of its offers, so an answer to
  a `lease` has to be told from one to an `offer`. In the lines above a `no` is told by its `code`.
- **Any process of the user's may ask,** with no `hello`, as for `watch`; a Drover asks on the
  connection of its job. *Confirmed*, over jobs alone.
- **A lease is kept by the process that asked, not by its connection** (*confirmed*). Warden knows which process is at
  the pipe's other end and names it to the broker. So a lease outlives a swap of Wardens, and a Warden
  that is lost, and ends with the process or at `release`, once no process of a `hold` runs.
- **The broker needs two additions for that.** `keeper` in `hello` (*confirmed*): the leases of a keeper are any connection's
  that says the same name, where today `release` from another connection is `not-yours`. And `for` in a keeper's `lease`, a
  process id: that process keeps the lease in the place of the connection, and `release` lets go of it. The broker's
  `hold` does not serve for this, since a lease does not end at `release` while a held process runs.
- **Under a broker without them,** today's `tbbroker.exe` or tblaunch's, Warden answers a `lease` with `no` and says why; its `hello`
  would say what a broker has. Clients of the broker's own protocol go on with either.
- **Warden starts the broker when it is first asked** and none answers, outside Warden's own job, and never stops it (*confirmed*).
- **Waiting is the broker's queue,** the same for everybody. A wait never holds up Warden's loop: the
  link to the broker has a thread of its own.
- **A `lease` that still waits as Wardens are swapped is lost** with the connection or the old Warden's link, and is asked
  again of the new one. It then waits at the end of the queue.
- **A broker that is lost** voids its leases, as now. Warden says so to those who have one (`unleased`).

**In Drover,** `"desktop": true` asks for one lease for each copy of the process and releases it as the copy ends.

| The process finds | In | And as |
|---|---|---|
| The desktop's name | `DROVER_DESKTOP` (specified, not built) | `{desktop}` |
| The slot's number | `DROVER_SLOT` | `{slot}` |
| The port | `DROVER_PORT` (built) | `{port}` (built) |

- It asks before it offers the copy's units, so that no lane waits for a desktop. To be looked at before it is built:
  where in Drover a copy's start can wait so. A Warden of before has no `lease`; `welcome` says which has.
- **A slot here is not the `slots` of Droverish,** which are the units a process can run at once; the spec has to say so.
- **Ports in Drover are Warden's own,** 7700 to 7999, and not the broker's (section 3a; [ports.md](ports.md)).

## 3a. Several ports

**Needed** (the owner, 2027-01-01): a twinBASIC IDE and its compiler talk over WebSockets on TCP, and each compiler has several.
**Decided** (the same day): a process that speaks Droverish asks for `n` ports while it runs and is answered; what it does with them,
and how a compiler is told them, is the owner's. The form below is the session's proposal.

```
@drover {"ports":6,"id":"c1","unit":"build a"}
@drover {"ports":[7712,7713,7714,7715,7716,7717],"id":"c1"}
@drover {"ports":null,"id":"c1","why":"6 ports were asked for, and fewer are free in 7700-7999"}
```

- **The first line is the process's, on standard output; the answer comes on its standard input,** between `run` lines, and is told by
  its `id`. Several may be asked for at once.
- **All or none, and no waiting:** the process decides whether to ask again. They are not promised to be consecutive, and are free when
  given, not kept from a program outside PicoLanes, as a `port` is today.
- **Held until the unit named is done,** or with no `unit` until the copy has ended.
- **From Warden's range, and not the broker's.** Drover asks Warden in a message of its own, and a run alone picks them itself. So it works on
  Linux and with no broker, and needs none of the slices of section 2. `"port": true` stays as it is, from the same range.
- **A Drover of before answers nothing** and warns of a line it does not know, so a process looks at `DROVER_SPEC` first. Under an
  older Warden the answer is `null` with the reason, and so it is for a WSL process, which has no `port` today either.
- **Our modules** get a call for it: `unit.ports(n)` in Python and in Node.js.
- **How many a compiler wants:** it binds 6 and the IDE's page server 1, by tbLauncher's `REPORT.md` (read, not measured here; an early
  BETA, 0.15.995), each at port 0, which takes what Windows gives.

**In the broker's own protocol and in Warden's `lease`,** `ports` is a count and its answer a list; the broker's `port: true` stays as it is
and is one port. All or none there too (`no-port`). The broker's 200 ports are few for that, and on this machine they lie inside what
Windows lends to outgoing connections, from 10081 up: a wider range below that is to be chosen.

## 4. What the move has to mind

- **One project's test runner goes by the program's name:** it takes the server of the pipe for the broker only if
  its image is `tbbroker.exe` or the service's copy of it. A Python process is refused there, and the
  runner then makes desktops of its own, which leak in DWM. It changes before the service does.
- **tblaunch compiles 9 of the 11 twinBASIC modules** and serves the same pipe itself when no broker
  answers. Where those sources live after the move is not decided.
- **Several clients start `tbbroker.exe` themselves.** They can go on: only one broker can be the first on the
  pipe, and the protocol is the same.
- **The service gets a new `version`,** so jobs at the old one and at the new one take turns until each project
  has moved.
- **The licence:** the port derives from the docs repository's sources, whose notice stays.
