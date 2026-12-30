# Ports

A TCP port on 127.0.0.1 for each copy of a process that says `"port": true` (version 0.18,
release 0.18.0; `spec/job-file.md` section 6g). Asked for by a project that is to run
several copies at once, each driving its own program over a TCP port, where today one runs at a
time. The owner's choices of 2026-12-13 are in `owner-decisions.md`, under "Projects
and other sessions".

## 1. As built

- **For the job's run** (the owner: "For the job's run"). Drover counts the copies of the selected
  processes that ask and sends the count in `hello` (`ports`). Warden picks them when it welcomes
  the job, after its resources, and sends them in `welcome` (`ports`, a list). They are Warden's
  again when the job is forgotten (`_forget`), however it ended. Drover deals them out in the
  order of the job file, a process's copies together (`Runner.deal_ports`), and a copy takes the
  first of its process's ports that no copy of it still running has (`Runner.start_copy`).
- **From a range of Warden's** (the owner: "A range of Warden's"). The setting `ports`,
  `[first, last]`, by default 7700 to 7999 (`lanebase/ports.py`, `DEFAULT`); `--ports FIRST-LAST`
  for a Warden with no settings file. On this machine Windows lends ports for outgoing
  connections from 10081 up (Hyper-V and WSL moved the dynamic range down), and reserves blocks
  between 23371 and 26574; the default lies below all of that. A change of the setting by
  `--reload` takes effect for the jobs that come after; the ports given stay with their jobs.
- **Free when given:** `ports.free` binds the port with `SO_EXCLUSIVEADDRUSE` on 127.0.0.1, on
  0.0.0.0 and on `[::]` for both families at once (`IPV6_V6ONLY` off), and closes it each time. The
  last one alone sees a listener for both, such as Node's with no host given; where the machine
  has no IPv6 it is left out. A port that is in use, or that Windows reserves, is passed over. The
  search begins after the last port given and goes round, so that a port given back is not given
  again at once. Nothing holds the port between Warden's check and the process's bind.
- **Too few free:** Warden refuses the job (`no`, "N port(s) were asked for, and fewer are free in
  FIRST-LAST"); Drover ends it BROKEN, exit code 2.
- **Run alone:** Drover picks from the default range with the same check (`Runner.own_ports`).
  Under a Warden that gives too few in `welcome`, the job is refused; every Warden since 0.20
  gives them (owner, 2026-12-18: "Remove the nine").
- **In the process:** `DROVER_PORT`, set after the job file's `env`, and `{port}` in `run`,
  `wrapper` and `env` (`Process.command`, `Process.environment`). `{port}` in the header's `env`
  or in a `cwd` names nothing: those are read before a copy has a port. `port` is a reserved
  parameter name. The checker refuses `port` on a WSL process.

## 2. The session's choices

They stand (the owner, 2026-12-13, `owner-decisions.md`, "The session's choices up to release 0.20.0 stand").

- The names: `"port": true`, `DROVER_PORT`, `{port}`; `ports` in `hello`, `welcome` and the
  settings.
- Version 0.18 of the text, a new field; Droverish and the monitor's messages gain nothing, so
  `warden/watch.py` and `drover/monitor.py` still speak 0.17.
- A job that wants more ports than are free is refused, and does not wait for them.
- Not for a WSL process.
- Warden's state does not show a job's ports.

## 3. Open

- **Not tried:** a WSL process's port (refused); a service's port (services have none); the
  check against a port that another program binds between Warden's check and the copy's bind.
- **The approved design** gave a port with the `go` of a process start (`design-protocol.md`,
  `start`), which is not built. Ports held for the job's run need no grant of a start, and leave
  that cut as it was.
