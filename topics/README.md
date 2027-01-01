# Topics

One file per subject, each standing on its own. `WIP.md` names the order to read them in
on a resume. Where a file here and `../spec/` differ, `../spec/` is right.

## Decisions and design

- [owner-decisions.md](owner-decisions.md): the owner's decisions that stand, by subject,
  dated, and what is not answered. Read this before changing the design.
- [design-server.md](design-server.md): Warden, the server (draft 7, approved): dispatch by
  `go` per unit, a job's own width, named resources, services, desktops and temporary
  directories, the account, history, failure behaviour. Each section begins with "As built";
  section 12 lists what is open.
- [design-runner.md](design-runner.md): Drover, the shared runner (draft 7): copies and
  slots, unit size, limits, Python, Node.js and vitest, ninja, WSL, moving the projects over.
  The job file and the process interface are specified in `../spec/`.
- [design-protocol.md](design-protocol.md): the messages between Drover and Warden (draft 7),
  as the code speaks them, and the rules Drover follows. Not part of the specification.
- [dispatch-sim.md](dispatch-sim.md): the dispatch rules as code (`sim/`): what the
  simulator is, its scenarios, and what is not in it.
- [artefacts.md](artefacts.md): a failed unit's files kept in the log folder: `artefacts`:
  the rule and how it is built (release 0.27.0).

## Lookout

- [lookout.md](lookout.md): the monitoring window: its three views, what each needs from
  Warden, and the program as it is.
- [monitor-api.md](monitor-api.md): what Warden says to a monitor: the work that waits, the
  lanes by number, the watch that stays open, the past on request, what a monitor costs, and the
  expected times. The contract is `spec/monitor.md`.
- [history-store.md](history-store.md): the history store, a unit's expected time, a job's
  expected end, and what the expected time is used for.

## Mechanisms as built

- [services.md](services.md): long-lived processes that Warden starts: the form in the job
  file, standard input and stopping, a service that holds lanes.
- [shared-services.md](shared-services.md): one definition for a service that several
  repositories use: the LLVM cache server, from `../services/`; tbbroker was one up to release 0.43.0.
- [llvm-cache.md](llvm-cache.md): twinBASIC's LLVM cache server and the holder that keeps
  it as a service.
- [tbbroker.md](tbbroker.md): the twinBASIC broker that this repository's took the place of: an inventory.
- [broker.md](broker.md): that broker as a Python program of this repository, and brokerage in
  Warden's messages: decided, both built, and Drover's `desktop`, in release 0.43.0; the service removed, and any broker used, in 0.44.0; its section 5 says what is next.
- [ports.md](ports.md): a TCP port for each copy of a process that asks, from Warden's range,
  held for the job's run; and as many as a process asks for while it runs.
- [chain-order.md](chain-order.md): the order within a job by chain length, and the window
  of offers: the owner's five choices of 2026-12-13, in release 0.18.1.
- [following-width.md](following-width.md): a plain process whose width follows the lanes
  (`follows`), and the even share between a job's builds, in Drover and in Warden.
- [build-wants.md](build-wants.md): Drover tells Warden when a build holds lanes it does not
  use (`sated`), so that another job's build is not held to an even share (DI-11).
- [tree-lock-file.md](tree-lock-file.md): a lock file in the checkout that Drover holds
  for a job, so that tools run by hand are shut out too.
- [width-cap.md](width-cap.md): `--width N` under Warden as at most N lanes: the rules, why it is
  no longer a block, and older and newer releases together.
- [system-load.md](system-load.md): the load Warden makes for a job that asks for
  `system-load`, and what is not tried.
- [long-jobs.md](long-jobs.md): what holds long jobs back, by a week's history: a full machine, and who comes first on it; why the
  least left first was undone, the setting `boost`, and `barrage.py`, on which a change of the order is tried.
- [short-processes.md](short-processes.md): whose the processes are that end between two of Warden's readings, and the ways
  to catch them, two of them built; and how to tell what the antivirus works on.
- [brake.md](brake.md): new grants held back while the whole machine is busy, and the dotted
  lanes in Lookout; what it cost, measured; and the snapshots of what kept the machine busy, with the job
  or the Claude session of each process.
- [backstop.md](backstop.md): lanes a load-sensitive process claims and leaves idle: what load
  does to its perf figures, how it is built, and what is open.
- [operating-warden.md](operating-warden.md): the Warden on this machine: settings, logs, start, stop
  and restart, a trial with a Warden of its own, and the traps.
- [testing.md](testing.md): how the tests are run, what a run means, the set clocks, the tests that
  depend on timing, and the traps of writing one; `--changed`, the experiment with it, and
  `runs.csv`.
- [releasing.md](releasing.md): what a release is and how one is made: what it touches, the runs
  before it, the order.
- [bootstrap.md](bootstrap.md): this repository's Python tests as a job of PicoLanes, run by the
  Drover of an earlier release.
- [priority.md](priority.md): `batch` and `timing`, and the limit on `timing` lanes over all
  jobs.
- [wsl-timing.md](wsl-timing.md): priority `timing` inside WSL by a cgroup for each copy, and a
  backstop on a listed unit: how they are built, and what was measured.
- [wsl-cpu.md](wsl-cpu.md): CPU time and CPU limits inside WSL, from the same cgroups: how it is
  built, and what was measured.
- [alone-dispatch.md](alone-dispatch.md): a run alone by Warden's rules: how it is built, how it was compared, and the design.
- [linux.md](linux.md): Drover alone on Linux: where it started, what is built for the first
  Linux release (the user's locks, a session for each process, SIGTERM), what is decided and not
  built, and what is not yet put.
- [which-warden.md](which-warden.md): which release of Warden a machine gets: the file that
  starts Warden at logon, and a newer run that replaces an idle older Warden.
- [installed-warden.md](installed-warden.md): the machine's Warden installed by release, and not run
  from a checkout: the commands, which one a start takes, what bounds it.
- [replace-under-jobs.md](replace-under-jobs.md): a new Warden that takes over from a running one
  with its jobs and services kept (DS-6's larger half), by a command: the design, as built.
- [mspdbsrv.md](mspdbsrv.md): MSVC's `mspdbsrv.exe` under Drover, and the endpoint each job
  gets (`_MSPDBSRV_ENDPOINT_`).
- [ninja-toy.md](ninja-toy.md): how the runner is a ninja build's jobserver.
- [ninja-build-flake.md](ninja-build-flake.md): the ninja build tests and the timing they
  still depend on.
- [fixed-times.md](fixed-times.md): the tests that still rely on fixed times (B2), an agent's
  list for the owner.
- [environment-probes.md](environment-probes.md): what was measured on this machine: the
  app's job and redirected folders, transports across the app's boundary, routes between
  WSL and Windows, ninja versions.

## The projects

Each project's own files (its `CLAUDE.md`, `WIP.md`, `RESUME.md`) say how it is now.

- [inventory-synthesis.md](inventory-synthesis.md): what is left of the projects compared:
  sensitivity to load, the two services' leases, and the traps of this machine.

## Reviews

- [review-0.33.0.md](review-0.33.0.md): the small review of what changed in Lookout since 0.21.2 and in
  Warden and Drover since 0.29.0, with an order of work; the reports and probes are in `review-0.33.0/`.
- [review-0.29.0.md](review-0.29.0.md): the critical review of the design and the Python at
  `6ba7445`, after release 0.29.0, by five reviewers; their reports and probes are in
  `review-0.29.0/`.
- [review-0.21.2.md](review-0.21.2.md): the critical review of Lookout, Warden and Drover at
  `b859092`, after release 0.21.2, by five reviewers; their reports and probes are in
  `review-0.21.2/`.
- [review-0.17.2.md](review-0.17.2.md): the critical review of the design and all the code at
  release 0.17.2, merged: findings by cause, what is mended, what is left, an order of work. The
  nine reports and the probes are in `review-0.17.2/`.
- [cdr-summary.md](cdr-summary.md): what is still open from the review of draft 5, the ports
  and repeated runs, and the findings that argue against an owner's decision.

The earlier reviews, the prototype's cuts, the project inventories, the early fits and the
research surveys are in git history.
