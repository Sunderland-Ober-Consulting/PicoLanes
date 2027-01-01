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

```json
{"t":"lease","k":7,"desktop":true,"port":false,"tag":"app:ui/copy 2","wait":true}
{"t":"leased","k":7,"lease":181,"slot":3,"desktop":"tbpool-3"}
{"t":"no","k":7,"code":"full","why":"all 32 slots are leased or not yet empty"}
{"t":"release","lease":181}
```

- **`k` is the asker's number for the request,** apart from the numbers of its offers, so an answer to
  a `lease` has to be told from one to an `offer`. In the lines above a `no` is told by its `code`.
- **Any process of the user's may ask,** with no `hello`, as for `watch`; a Drover asks on the
  connection of its job. *Confirmed*, over jobs alone.
- **A lease is kept by the process that asked, not by its connection** (*confirmed*). Warden knows which process is at
  the pipe's other end, and has the broker `hold` that process at once. So a lease
  outlives a swap of Wardens, and a Warden that is lost, and ends with the process or at `release`.
- **The broker needs one addition for `release` after a swap.** It answers `not-yours` to any connection
  but the one that took the lease. So (*confirmed*) a member `keeper` in `hello`; the leases of a keeper are
  any connection's that says the same name. Protocol 1 ignores members it does not know, so under
  today's broker such a lease ends with its process only.
- **Warden starts the broker when it is first asked** and none answers, outside Warden's own job, and never stops it (*confirmed*).
- **Waiting is the broker's queue,** the same for everybody. A wait never holds up Warden's loop: the
  link to the broker has a thread of its own.
- **A `lease` that still waits as Wardens are swapped is lost** with the connection or the old Warden's link, and is asked
  again of the new one. It then waits at the end of the queue.
- **A broker that is lost** voids its leases, as now. Warden says so to those who have one (`unleased`).

**Drover's `desktop` field** asks for one lease for each copy of the process, sets `DROVER_DESKTOP` to
the name and a variable for the slot, and releases it as the copy ends. It asks before it offers the
copy's units, so that no lane waits for a desktop. To be looked at before it is built: where in Drover
a copy's start can wait so. A Warden of before has no `lease`; `welcome` says which has.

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
