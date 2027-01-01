# The broker in Python

tbbroker, the broker of private desktops, slots and ports, becomes a Python program of this
repository. What it is today is in [tbbroker.md](tbbroker.md). **Its first six slices are built, and of the seventh Drover's `desktop` (section 5), in release 0.43.0. The machine runs it since 2027-01-01 20:27.** **The service `tbbroker` is removed since,** and any broker on the pipe is used (section 6). Section 1
is the owner's (2027-01-01, `owner-decisions.md`, "Services"), and so are four points of section 3, marked
*confirmed*; `for` and the form of several ports stand too (the owner, the same day, "They stand"). The rest is the session's proposal.

## 1. Decided

- The broker is maintained here, as part of the Python code, and no longer as a twinBASIC program.
- It runs as a process of its own, not inside Warden.
- Its own protocol stays, and **Warden offers the same brokerage in its own messages.**
- **Its own protocol goes on giving all three, desktops, slots and ports,** to the applications that speak it, which will be for
  some time. It is retired in the long run, once everything uses Drover.

## 2. The slices, in the order to build them

| Slice | What | Where |
|---|---|---|
| 1. Contract, *built* | The protocol as the docs repository's `WIP.Broker.md` has it, and its 14 tests, run first against `tbbroker.exe` and then against the new broker | `spec/`, `python/tests/` |
| 2. Pool, *built* | Slots, leases, held processes, the queue, dirty desktops. It calls nothing of Windows, so it is tested on a virtual clock | `python/broker/` |
| 3. Windows' calls, *built* | Make and open a desktop, count its windows. Process handles and the check of a port were there | `python/lanebase/`, `python/broker/` |
| 4. Pipe server, *built* | One JSON object a line, in byte mode. Warden's connections are framed as messages and do not serve for it | `python/broker/` |
| 5. Command and start, *built* | `start`, `status`, `stop`; an installed copy, as Warden has; a start outside the app's job through WMI | `python/broker/`, `warden/install.py`, `lanebase/outside.py` |
| 6. Warden's messages, *built* | Section 3 | `python/warden/` |
| 7. Clients | Drover's `desktop` field through section 3, *built*; `hold.py` and the service, `lookout/trial.py` | as named |

## 3. Brokerage in Warden's messages

**Built.** The contract is `spec/broker.md` sections 3a and 8, and `spec/job-file.md` section 6i for Drover; what is here is the reasoning.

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
- **Under a broker without them,** `tblaunch`'s or `tbbroker.exe`, Warden keeps the lease by its own connection and watches the process that asked (section 6).
- **Warden starts the broker when it is first asked** and none answers, outside Warden's own job, and never stops it (*confirmed*). **The machine's Warden has it started as it starts itself** (the owner,
  2027-01-01, "Yes, in 0.43.1", and then "Yes, one release"; release 0.43.0), since a job that declares the service `tbbroker` starts `tbbroker.exe` where none answers, and came first. A broker that is
  stopped meanwhile is not started again until a lease is asked for.
- **Waiting is the broker's queue,** the same for everybody. A wait never holds up Warden's loop: the
  link to the broker has a thread of its own.
- **A `lease` that still waits as Wardens are swapped is lost** with the connection or the old Warden's link, and is asked
  again of the new one. It then waits at the end of the queue.
- **A broker that is lost** voids its leases, as now. Warden says so to those who have one (`unleased`).

**In Drover,** `"desktop": true` asks for one lease for each copy of the process and releases it as the copy ends.

| The process finds | In | And as |
|---|---|---|
| The desktop's name | `DROVER_DESKTOP` | `{desktop}` |
| The slot's number | `DROVER_SLOT` | `{slot}` |
| The port | `DROVER_PORT` (built) | `{port}` (built) |

- It asks before it offers the copy's units, so that no lane waits for a desktop. A Warden of before has no `lease`; `leases` in `welcome` says which has.
- **A slot here is not the `slots` of Droverish,** which are the units a process can run at once; the spec has to say so.
- **Ports in Drover are Warden's own,** 7700 to 7999, and not the broker's (section 3a; [ports.md](ports.md)).

## 3a. Several ports

**Needed** (the owner, 2027-01-01): a twinBASIC IDE and its compiler talk over WebSockets on TCP, and each compiler has several.

**In Droverish this is built, in release 0.41.0,** from Warden's range and with no broker: `spec/droverish.md` section 4d and
[ports.md](ports.md) section 1a. How a compiler is told its ports is the owner's. By tbLauncher's `REPORT.md` (read, not measured
here; an early BETA, 0.15.995) a compiler binds 6 and the IDE's page server 1, each at port 0, which takes what Windows gives.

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

## 5. Where to begin

**Slice 1 is built** (the owner, 2027-01-01, "Start slice 1"): `spec/broker.md` has the protocol, and `python/tests/test_broker.py` holds
`services/tbbroker/tbbroker.exe` to it, each test with a broker on a pipe and with desktop names of its own, so that the owner's is never touched.
The new broker is held to the same tests, and passes them all: `Protocol` has those of the pipe and `Command` those of the command line.

**Slice 2 is built** (the owner, 2027-01-01, "Start slice 2"): `python/broker/pool.py`, tested by `python/tests/test_broker_pool.py` on a machine and a clock
that the test sets, and by 200 random schedules. Each of ten faults put into it on a copy was caught.
- **The pool asks a `machine`** for all that is Windows': seven calls, listed at the head of `pool.py`. Slice 3 is that class, real.
- **It has no time of its own:** slice 4 calls `tick` four times a second and sends the answers it returns to those that waited.
- **Who keeps a lease is an `owner`,** which the pool only compares: a connection now, and the name of a `keeper` once slice 6 has it. `keeper`, `for` and
  several ports came with slice 6.
- **It behaves as the twinBASIC one does,** the gap before a tick too: a slot let go is given to those that wait at the next tick, up to 250 ms later, and
  a lease without `wait` that comes between takes it.

**Slice 3 is built** (the owner, 2027-01-01, "Start slice 3"): `python/lanebase/desktops.py`, and `python/broker/machine.py`, the `machine` the pool asks. Its
five tests, `python/tests/test_broker_machine.py`, make two desktops; each of six faults put in on a copy was caught.
It is stricter than the twinBASIC broker in three things, found by trying each call:

- **A desktop whose windows Windows will not count is not handed out.** It counts as having one; the other takes the failure for an empty desktop.
- **A port is free only if nothing listens on it at any address.** A bind on 127.0.0.1 alone succeeds beside a listener on 0.0.0.0 or `::`.
- **A process id past 32 bits is no process.** Windows takes the low 32 bits, and so another process.

**Slice 4 is built** (the owner, 2027-01-01, "Start slice 4"): `broker/pipe.py` is the pipe and the loop, `request.py` and `answers.py` what is read and answered,
`log.py` the log, and `__main__.py` has `--serve` with all its options. It passes the 13 tests of the protocol that `tbbroker.exe` passes, three of its own on a
real pipe, and those of `test_broker_answers.py` with none. Each of nine faults put in on a copy was caught.

- **One thread and one completion port,** by `_overlapped`, the standard library's module under `asyncio`, which is not documented: a new Python may change it.
- **A client that takes no reply holds up nobody.** The twinBASIC broker waits for it, up to 5 s for everybody. Either cuts it off after 5 s.
- **A fault in the program costs one client its connection,** and is in the log as `FAULT`; the broker, and everybody's leases, stay.
- **Its `version` is `1.0 PicoLanes` and the release.** A limit is stricter: a line over 64 KB is `too-long` also when it came whole.
- **Measured once on 2027-01-01, idle:** no processor time in 20 s, 13 MB, 0.3 s from its start to its first answer, 0.1 ms for a `status`.
- **Not tried:** the Node client of the docs repository and the other projects' clients on it, which is to be done before the service changes.

**Slice 5 is built** (the owner, 2027-01-01, "Start slice 5"): `python -m broker`, or `bin\broker.cmd`, with `start`, `status` and `stop`, the options and exit
codes of `tbbroker.exe`. Each of nine faults put in on a copy was caught.

- **`start` always goes through WMI,** as Warden's start in the background does, so that the broker outlives the Claude app; `tbbroker.exe start` ends with it.
  Where WMI starts nothing it is started as a child, with a warning. That a process is in a job says nothing: on this machine every process is in one
  (`environment-probes.md`). A test ends the job that `start` ran in, and the broker goes on.
- **The broker is installed with Warden,** in the same folder of a release: `bin\warden.cmd --install` takes `python/broker` too, if the tag has it. On the usual
  pipe `start` takes the newest installed release that has one, else the checkout it is run from. Release 0.43.0 is the first that has it.
- **A release that a broker runs from is in use,** so an install that would remove it leaves it for a later one: a broker runs until the user logs off. A newer one
  installed does not replace it, since that would void every lease.
- **`outside.py` is `lanebase`'s now,** moved from `warden/`, since both start programs so.
- **Its log is where the twinBASIC one's is,** `%LOCALAPPDATA%\tbbroker\tbbroker.log`.

**Slice 6 is built** (the owner, 2027-01-01, "They stand, start 6"): `keeper`, `for` and `ports` in the broker, and `python/warden/brokerage.py`, which passes
`lease`, `hold`, `release` and `leases` on. `python/tests/test_brokerage.py` has a Warden and a broker of its own for each test. Each of nine faults put in on a copy
was caught. The session's choices in it, none read by the owner:

- **The broker says what it can in `can`,** a list in its answer to `hello`, and Warden goes by that. `tbbroker.exe` has none, and so gives none through Warden.
- **`for` in a `hold` and a `release` too.** Without it any process could let go of any other's lease through Warden, which itself keeps no list that would
  survive a swap. So the broker checks it.
- **The link is two threads',** begun when the first asks: a Warden that nobody asks for a lease is as before. `leases`, `hold` and `release` start no broker.
- **The answers `held` and `released`,** and the code `broker` for a broker that cannot be had.
- **A lease that was waited for by a connection now closed** is given back as it comes. Until then it has its turn.
- **After a swap of Wardens nobody is told `unleased`** of a lease taken before it: the new Warden does not know who asked. The lease itself is as good as before.
- **Not there:** a real swap by `--replace` with a lease out, tried only as one Warden
  stopped and another started.

**Of slice 7, Drover's part is built** (the owner, 2027-01-01, "Start with Drover"): `python/drover/desktops.py`, as version 0.43 of the text. It is
tested on the set clock (`test_drover_clock.Desktops`) and with a real Warden and broker; each of eight faults put in on a copy was caught. The session's choices, none read by the owner:

- **A copy is started on its desktop,** and not only told its name. Python's `subprocess` cannot, also not from a thread that is on the desktop, so `lanebase/ondesktop.py` has a `Popen` of its
  own for that one step. It overrides a private method of `subprocess.Popen`: a new Python may change it, and a test would say so.
- **Only a job file that says 0.43 gets one.** In an older one `desktop` does nothing, with the warning of before.
- **One that cannot be had is an error,** and the process is not started without: it would open its windows before the user. So it is under an older Warden, and under 0.43.0
  with another program's broker too, until section 6.
- **No more leases are asked for than could run,** as many as the job has lanes, beside those that run. A lease refused because the broker was lost is asked for once more.
- **A run alone** asks by the same code as Warden, `warden/brokerage.py`, in its own process.
- **Not tried:** a desktop's lease through a real swap of Wardens (what Drover says then is tested, `test_drover.Moves`); a real IDE on one; the `{slot}` of a process with a `follows` or a ninja build.

**What is left:** where the twinBASIC sources go.

Of slice 1:

- **The tests are the docs repository's 14, less one of its Node client, and three more,** 16 in all: whom `hello` and `status` name, the `id` as it was written,
  and a line too long. The one of a full broker also has the order of those that wait and which code comes first.
- **Each desktop made is two handles in `dwm.exe` for good,** so a test takes as few as it can: some 12 desktops for all of them. Over four runs on
  2027-01-01 its handles went from 2,319 to 2,371, other programs' among them.
- **Where the broker's source says what its own document does not,** `spec/broker.md` goes by the source: a `bad-request` has the `id` if that was read before the
  mistake; a lease that waits has its port looked for only once it has a slot; one without `wait` takes a free slot also while others wait; `full` comes before
  `no-port`; an empty line has no reply; the limit of 64 KB is on what has come with no line feed yet. Not tested: a lease without `wait` beside those that wait,
  the 5 s for a reply not taken, `desktop`, and what becomes of the log at 1 MB.

**What to read,** in the docs repository, with the reading tools only:

| For | File |
|---|---|
| The protocol, the contract for clients, and the reasons | `WIP.Broker.md` |
| The tests | `test/broker.test.mjs`, which takes the program from `TBBROKER_EXE` |
| The pool: slots, leases, `Settle`, `Tick`, the queue | `scripts/broker/src/Sources/BrokerPool.twin` |
| The pipe's server, and what each request answers | `BrokerServer.twin` beside it |
| The command, its exit codes, the start | `BrokerMain.twin` beside it |
| The Node client | `scripts/lib/tb-broker.mjs` |

**What was found on 2027-01-01, to save looking again:**

- About 430 of the 1,500 lines of code are JSON, UTF-8 and buffers, which Python's library has.
- **A lease ends only once its connection has let go and every held process has ended** (`Settle`): `release` alone does not end one that a running process holds. Hence `for`, section 3.
- The first instance of the pipe is made with `FILE_FLAG_FIRST_PIPE_INSTANCE`, so a second broker exits with code 3. A Python one has to do the same, and then the two kinds can stand beside each other while clients move.
- The pipe is in byte mode. Python's own `asyncio` makes its pipes in message mode: whether clients that write a long line do as well with that was not tried.
- **A broker started by Warden's service, outside the app, serves the sessions' processes:** seen on the owner's, with IDEs of two jobs on its desktops. So a desktop made there can be used from a session, which `design-server.md` section 5b had as open.
- The port check of `lanebase/ports.py` is stricter than the broker's: it also looks at 0.0.0.0 and IPv6.
- Nothing in the protocol says what a broker can do beyond `protocol` 1, which every client wants exactly. So a new member in the answer to `hello`, and no new number.

## 6. Any broker that answers, and no service

The owner, 2027-01-01, once the machine had switched: "if our broker is not running, but the broker's pipe is responding, we should use it. That broker may come e.g. from `tblauncher`, and it's
fine. Ours basically is there to fill a gap for projects that don't use tB". **In release 0.44.0:**

- **Warden takes leases from whichever broker serves the pipe.** To one that does not say `keeper` and `ports` in `can` it speaks the protocol as it first was: the lease is Warden's connection's, and Warden
  releases it at the asker's word or as the asker's process ends, looked at in each pass of its loop (`warden/brokerage.py`, `Kept`). `hold` would not do for that: a held process that runs
  keeps the lease after `release`.
- **A Warden that stops, or is replaced, has the broker `hold` the asker's process first,** so that the lease outlives it. From then on only the end of that process ends it.
- **An older broker of ours gives way** (the owner, 2027-01-01, "Yes, build it into 0.44.0"): as the machine's Warden starts and finds a broker of this repository's of an older release than would be started, it
  asks it to `stop` if `idle`, five times a second apart, since the Warden before may be connected still, and starts the newer. The broker decides in one step: no lease, none that waits, no other connection. One that
  does not say `idle` in `can`, as 0.43.0's, is left alone, since it would pass the word over and stop; so is another program's.
- **Such a broker gives a lease one port at most.** Warden answers `no-port` to more. It could give more from its own range; nobody asks for that yet.
- **Tried with the real `tbbroker.exe`** on 2027-01-01, on a pipe of its own: leases through Warden, one that outlived its Warden, and a job with `"desktop": true`. The tests have a stand-in
  (`fixtures/plainbroker.py`), since the executable is no longer carried here. Not tried with `tblaunch`'s own.

**The service `tbbroker` is removed** (the same day: "The service should be removed I think. That will force the projects that use newest PicoLanes to update, and I do want that"), with its `hold.py` and the copy of
`tbbroker.exe`. Drover refuses a job file that still declares it and says what to do. A project on an older pin has its own copy, and is as before. **`lookout/trial.py` has its desktop through Drover.**

**The ports are 7100 to 7599** (the owner, 2027-01-01, "Yes, 7100 to 7599"), and were 48000 to 48199, which lie in what Windows lends here, from 10081 up to 65535. The range is below that, 500 ports in place of
200 (32 leases of 6 want 192), just below Warden's 7700 to 7999, with no listener and no exclusion of Windows' in it that day, and with none of the ports to which Chromium refuses a
WebSocket (6000, 6566, 6665 to 6669, 6679, 6697 and 10080 are the near ones, by memory and not looked up). A port in use is passed over in any case, as 7474 would be where a Neo4j runs.
