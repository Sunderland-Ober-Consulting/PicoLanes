# Topics

One file per subject, each standing on its own: a project's inventory (`project-<name>.md`), an
exclusive resource, a design question and its answer, a measurement. `CLAUDE.md` links each file
here once it exists and says in a line what it holds.

## Phase 1: the inventory (2026-11-27)

- [inventory-synthesis.md](inventory-synthesis.md): the seven projects compared, the owner's decisions so far,
  and what is still open. Start here.

Each project file has the same ten sections: entry points, how work is started, degree of parallelism,
exclusive and shared resources, what it already does to share the machine, sensitivity to load, durations and
weight, units of work, progress and history, open questions.

- [project-twinbasic-docs.md](project-twinbasic-docs.md): the docs site, every lane.
- [project-wsl-project.md](project-wsl-project.md): the PE loader for Linux and its 58-minute batch.
- [project-ide-project.md](project-ide-project.md): a native Windows IDE and compiler in C.
- [project-vitest-project.md](project-vitest-project.md): the DSL project; it holds the job-slots spec and a per-run broker.
- [project-win32-project.md](project-win32-project.md): a Win32 application in C, built with CMake, ninja and MSVC.
- [project-page.md](project-page.md): a small vitest project in maintenance.

## Phase 2: the design (drafts, not approved)

- [design-server.md](design-server.md): the job server: lanes, named resources, progress, history,
  measurement, failure behaviour, adoption by degrees.
- [design-runner.md](design-runner.md): the shared runner every project uses to execute its units: the plan,
  the three kinds of unit, Python and Node.js integration, WSL, and the order of moving the projects over.
- [design-protocol.md](design-protocol.md): the messages between the runner and the server, and the rules
  the runner follows.
- [environment-probes.md](environment-probes.md): what was measured on this machine: the app's job and
  redirected folders, transports across the app's boundary, routes between WSL and Windows, ninja versions.
- [prior-art.md](prior-art.md): ninja and the GNU make jobserver, existing schedulers, Windows limiting
  mechanisms, WSL networking, event formats; with sources.

## Phase 1, continued: shared services

- [tbbroker.md](tbbroker.md): the lease broker for slots, desktops and ports, as it is.
- [llvm-cache.md](llvm-cache.md): twinBASIC's LLVM cache server and the lease that keeps it alive.
