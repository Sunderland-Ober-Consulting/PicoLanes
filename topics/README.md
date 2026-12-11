# Topics

One file per subject, each standing on its own. `CLAUDE.md` names the order to read them in
on a resume. Where a file here and `../spec/` differ, `../spec/` is right.

## Decisions and design

- [owner-decisions.md](owner-decisions.md): the owner's decisions that stand, by subject,
  dated, and what is not answered. Read this before changing the design.
- [design-server.md](design-server.md): Warden, the server (draft 7, approved): dispatch by
  `go` per unit, a job of fixed width, named resources, services, desktops and temporary
  directories, the account, history, failure behaviour. Each section begins with "As built";
  section 12 lists what is open.
- [design-runner.md](design-runner.md): Drover, the shared runner (draft 7): copies and
  slots, unit size, limits, Python, Node.js and vitest, ninja, WSL, where the projects are.
  The job file and the process interface are specified in `../spec/`.
- [design-protocol.md](design-protocol.md): the messages between Drover and Warden (draft 7),
  as the code speaks them, and the rules Drover follows. Not part of the specification.
- [dispatch-sim.md](dispatch-sim.md): the dispatch rules as code (`sim/`): what the
  simulator is, its scenarios, and what is not in it.

## Lookout

- [lookout.md](lookout.md): the monitoring window: its three views, what each needs from
  Warden, the program, the six steps it is built in (section 7), all built,
  and the window as it is built (sections 9 and 10).
- [monitor-api.md](monitor-api.md): what Warden says to a monitor: the work that waits, the
  lanes by number and the watch that stays open (all built; the contract is
  `spec/monitor.md`), the past on request (built for two
  hours back, release 0.13.0), what a monitor costs, and the expected times as built
  (section 9; release 0.14.0).
- [history-store.md](history-store.md): the history store and how it is built (section 8), a unit's expected time, a job's
  expected end, and what the expected time is used for.

## Mechanisms as built

- [services.md](services.md): long-lived processes that Warden starts: the form in the job
  file, standard input and stopping, a service that holds lanes.
- [shared-services.md](shared-services.md): one definition for a service that several
  repositories use: tbbroker and the LLVM cache server, from `../services/`.
- [llvm-cache.md](llvm-cache.md): twinBASIC's LLVM cache server and the holder that keeps
  it as a service.
- [tbbroker.md](tbbroker.md): the lease broker for slots, desktops and ports.
- [following-width.md](following-width.md): a plain process whose width follows the lanes
  (`follows`), and the even share between a job's builds, in Drover and in Warden.
- [system-load.md](system-load.md): the load Warden makes for a job that asks for
  `system-load`, and what is not tried.
- [backstop.md](backstop.md): lanes a load-sensitive process claims and leaves idle: what load
  does to vitest-project's perf, how it is built, and what is open.
- [bootstrap.md](bootstrap.md): this repository's Python tests as a job of Lanes, run by the
  Drover of an earlier release.
- [priority.md](priority.md): `batch` and `timing`, and the limit on `timing` lanes over all
  jobs.
- [which-warden.md](which-warden.md): which release of Warden a machine gets: the file that
  starts Warden at logon, and a newer run that replaces an idle older Warden.
- [mspdbsrv.md](mspdbsrv.md): MSVC's `mspdbsrv.exe` under Drover, and the endpoint each job
  gets (`_MSPDBSRV_ENDPOINT_`).
- [ninja-toy.md](ninja-toy.md): how the runner is a ninja build's jobserver.
- [ninja-build-flake.md](ninja-build-flake.md): the ninja build tests and the timing they
  still depend on.
- [environment-probes.md](environment-probes.md): what was measured on this machine: the
  app's job and redirected folders, transports across the app's boundary, routes between
  WSL and Windows, ninja versions.

## The projects

- [inventory-synthesis.md](inventory-synthesis.md): the projects compared. Each project
  file has the same ten sections: entry points, how work is started, degree of parallelism,
  exclusive and shared resources, what it already does to share the machine, sensitivity to
  load, durations and weight, units of work, progress and history, open questions.
- [project-twinbasic-docs.md](project-twinbasic-docs.md): the docs site, every lane.
- [project-wsl-project.md](project-wsl-project.md): the PE loader for Linux and its batch.
- [project-ide-project.md](project-ide-project.md): a native Windows IDE and compiler in C.
- [project-vitest-project.md](project-vitest-project.md): the DSL project.
- [project-win32-project.md](project-win32-project.md): a Win32 application in C, built with
  CMake, ninja and MSVC.
- [project-page.md](project-page.md): a small vitest project in maintenance.
- [fit-ide-project-flag.md](fit-ide-project-flag.md): ide-project under a `--drover` flag on its own runner.
- [fit-ide-project-win32-project.md](fit-ide-project-win32-project.md),
  [fit-docs-vitest-project-page.md](fit-docs-vitest-project-page.md),
  [plan-wsl-project.md](plan-wsl-project.md) and
  [jobfile-wsl-project.md](jobfile-wsl-project.md): the projects tried against early drafts.
  Out of date in their wording; their feature lists, units and times stand.

## Reviews and research

- [review-0.17.2.md](review-0.17.2.md): the critical review of the design and all the code at
  release 0.17.2, merged: findings by cause, what was checked, an order of work. Nothing in it is
  decided. The nine reports and the probes are in `review-0.17.2/`.
- [cdr-summary.md](cdr-summary.md): the critical design review of draft 5, merged, with the
  findings that argue against an owner's decision and what the ports and repeated runs found
  that is still open. The reviewers' own files are `cdr-allocation.md`, `cdr-failures.md`,
  `cdr-simplicity.md`, `cdr-platform.md`, `cdr-spec-code.md`, `cdr-fit-docs.md`,
  `cdr-fit-vitest-project-page.md` and `cdr-fit-win32-project.md`.
- [cdr6-review.md](cdr6-review.md) and [cdr6-review-2.md](cdr6-review-2.md): adversarial
  reviews of draft 6.
- [design-review.md](design-review.md): an adversarial review of draft 1.
- [warden-slice.md](warden-slice.md): the prototype Warden cut by cut, as first built.
- [design-survey.md](design-survey.md): designs with Warden's purpose, protocols, scheduling
  literature, test history stores.
- [prior-art.md](prior-art.md): ninja and the GNU make jobserver, existing schedulers, Windows
  limiting mechanisms, WSL networking, event formats; with sources.
