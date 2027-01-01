# The broker, and its leases through Warden

The broker hands out private desktops, slots and ports. Since release 0.43.0 it is a Python program of this repository, in place of the twinBASIC one
([tbbroker.md](tbbroker.md)), and Warden passes its leases on. The contract is [../spec/broker.md](../spec/broker.md), and for Drover `spec/job-file.md` section 6i; this file has what
was decided, how it is built and why, and what is not tried. All of it is of 2027-01-01.

## 1. What the owner decided

In `owner-decisions.md`, "Services", with the words.

- The broker is maintained here, in Python, and runs as a process of its own, not inside Warden.
- Its own protocol stays, for the applications that speak it, until everything uses Drover. Warden offers the same brokerage in its messages: slots, desktops and ports, no temporary folders.
- **It fills a gap,** for projects that do not use twinBASIC. **Whichever broker serves the pipe is used,** `tblaunch`'s too.
- Any process of the user's may ask Warden. A lease is kept by the process that asked and not by its connection, by way of `keeper` and `for` in the broker's protocol.
- The machine's Warden has the broker started as it starts itself, and any Warden at the first lease that is asked for; none ever stops it, but for an older one of ours that is idle.
- The shared service `tbbroker` is removed (0.44.0), so that projects that move their pin have to update.
- The ports are 7100 to 7599.

## 2. Where things are

| What | Where |
|---|---|
| The pool: slots, leases, held processes, the queue, dirty desktops. It decides, and calls nothing of Windows | `python/broker/pool.py` |
| What the pool asks of Windows | `python/broker/machine.py`, `python/lanebase/desktops.py` |
| A line of the protocol, and its answer | `python/broker/request.py`, `answers.py` |
| The pipe and the loop; the log | `python/broker/pipe.py`, `log.py` |
| The command, `bin\broker.cmd`: `start`, `status`, `stop` | `python/broker/__main__.py`, `options.py`, `start.py`, `client.py` |
| Warden's link to whichever broker there is | `python/warden/brokerage.py` |
| Drover's `"desktop": true`, and a start on another desktop | `python/drover/desktops.py`, `python/lanebase/ondesktop.py` |

| Tests | Of what |
|---|---|
| `test_broker.py` | The contract, on a real pipe. `tbbroker.exe` passed the same 16 |
| `test_broker_pool.py`, `test_broker_answers.py` | The decisions, on a set clock and with no pipe |
| `test_broker_machine.py` | The calls of Windows |
| `test_brokerage.py` | A real Warden with a real broker, ours, an older one (`fixtures/olderbroker.py`) and another program's (`plainbroker.py`) |
| `test_drover_clock.Desktops`, `test_drover.Moves` | Drover's side, a swap of Wardens among it |

Each desktop made leaves two handles in `dwm.exe` for good, so a test takes as few as it can.

## 3. How it is built, and why

**The broker**

- **One thread and one completion port.** So a client that takes no reply holds up nobody, and is cut off after 5 s; the twinBASIC one waited for it.
- **A fault in the program costs one client its connection,** and is in the log as `FAULT`. The broker, and everybody's leases, stay.
- **`start` always goes through WMI,** as Warden's does, so that the broker outlives the Claude app. That a process is in a job says nothing: on this machine every one is.
- **It is installed with Warden,** in the release's folder. That folder is in use while a broker runs from it, and an install leaves it for a later one.
- **It is stricter than the twinBASIC one:** a desktop whose windows Windows will not count is not handed out; a port is free only if nothing listens on it at any address; a process id
  past 32 bits is no process.
- **As the twinBASIC one does,** it gives a slot let go to those that wait at its next look, up to 250 ms later, and a lease without `wait` that comes between takes it.
- **`can` in the answer to `hello`** says what it has beyond the first protocol: `keeper`, `ports`, `idle`. `protocol` stays 1, which every client asks for exactly.

**Warden's link** is two threads', so that no wait holds up its loop.

- **With our broker** each lease is taken `for` the process that asks. The broker watches it, so the lease outlives a swap of Wardens and a Warden that is lost. `for` goes with `hold` and `release` too, or
  any process could let go of another's lease: Warden keeps no list that would survive a swap.
- **With another program's** the lease is Warden's connection's. Warden watches the process that asked and releases the lease as that ends. `hold` would not do: a held process keeps a lease after its `release`.
  A Warden that leaves has the broker `hold` the process, and only its end ends the lease then. Such a broker gives one port at most.
- **An older broker of ours gives way** as the machine's Warden starts: it is asked to `stop` if `idle`, five times a second apart, since the Warden before may be connected still. It decides in one
  step: no lease, none that waits, no other connection. One that does not say `idle`, as 0.43.0's, is left alone, since it would stop in use.
- **A broker that is lost,** or stopped by hand, is not started again until a lease is asked for.

**Drover** asks before it offers a copy's units, so that no lane waits for a desktop, and for no more leases than could run.

- **A copy is started on its desktop,** not only told its name. Python's `subprocess` cannot do that, so `ondesktop.Popen` overrides one private method of it.
- **Only a job file that says 0.43 or later gets one.** One that cannot be had is an error, and the process is not started without: its windows would open before the user.
- **A run alone** asks the broker by the same code as Warden, in its own process.

**Two things a new Python could break,** each with tests that would say so: `_overlapped`, the undocumented module under `asyncio` (the pipe), and `subprocess.Popen._execute_child` (the start on a desktop).

**The ports:** Windows lends 10081 to 65535 here, in which the old 48000 to 48199 lay. 7100 to 7599 is below that and beside Warden's 7700 to 7999; 32 leases of 6 ports want 192. Chromium refuses a WebSocket to some
ports, and by memory, not looked up, none of them is in the range.

## 4. The session's choices that the owner has not read

Each was in a report and not remarked on, or is only here: all of section 3 but what section 1 has; the names `can`, `held`, `released`, `unleased`, `busy` and the code `broker`; that Drover's checker refuses
the old service by the path of its `hold.py`, and says what to do; the text of `spec/broker.md` and of job-file.md section 6i.

## 5. Not tried, and open

- A real IDE on a desktop of Drover's. A `--replace` of Warden with a lease out. `tblaunch`'s own broker under Warden: the real `tbbroker.exe` was tried, which is of the same sources.
- `{slot}` in a process with `follows` or in a ninja build.
- No test has: a lease without `wait` beside those that wait on a real pipe, `desktop` from a real failure, the log at 1 MB in a running broker.
- **Not decided:** where the twinBASIC sources go, in the docs repository now (`scripts/broker/`). tblaunch compiles 9 of their 11 modules.
- The docs repository's `WIP.Broker.md`, `test/broker.test.mjs` and `scripts/lib/tb-broker.mjs` are the protocol's origin, its tests and its Node client.
