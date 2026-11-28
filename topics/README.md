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

- [owner-decisions.md](owner-decisions.md): every decision the owner made on 2026-11-27 and 28, in the
  owner's words, and the earlier ones that were reversed. Read this before changing the design.

- [design-server.md](design-server.md): Warden, the server (draft 4): dispatch by `go` per unit, named
  resources, services, desktops and temporary directories, the account, history, failure behaviour.
- [design-runner.md](design-runner.md): Drover, the shared runner (draft 4): the job file, the process
  interface, copies, unit size, limits, Python, Node.js and vitest, WSL, and the order of moving the projects
  over.
- [design-protocol.md](design-protocol.md): the messages between Drover and Warden (draft 4): offer, go,
  done, and the rules Drover follows.
- [design-review.md](design-review.md): an adversarial review of draft 1: failure scenarios in the lanes,
  resources, restart, death and priority rules, and where the owner's decisions pull against each other.
- [plan-wsl-project.md](plan-wsl-project.md): wsl-project's batch cut into about 110 units, with its critical
  path and what draft 1 could not express. Its units and times stand; its form predates the job file and
  needs converting before the prototype uses it.
- [fit-ide-project-win32-project.md](fit-ide-project-win32-project.md) and
  [fit-docs-vitest-project-page.md](fit-docs-vitest-project-page.md): the other five projects tried against draft 1, feature
  by feature, with the gaps found. The gaps were answered in drafts 2 to 4; the feature lists stay useful
  for each project's move.
- [environment-probes.md](environment-probes.md): what was measured on this machine: the app's job and
  redirected folders, transports across the app's boundary, routes between WSL and Windows, ninja versions.
- [prior-art.md](prior-art.md): ninja and the GNU make jobserver, existing schedulers, Windows limiting
  mechanisms, WSL networking, event formats; with sources.

## Phase 1, continued: shared services

- [tbbroker.md](tbbroker.md): the lease broker for slots, desktops and ports, as it is.
- [llvm-cache.md](llvm-cache.md): twinBASIC's LLVM cache server and the lease that keeps it alive.
