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

## Phase 2: the design (draft 7, approved 2026-12-04)

- [owner-decisions.md](owner-decisions.md): every decision the owner made from 2026-11-27 to 29, in the
  owner's words, and the earlier ones that were reversed. Read this before changing the design.

- **Draft 7 of the design** (2026-12-04) is draft 6 brought up to the code and to the owner's
  decisions of 2026-11-30 to 2026-12-04, with no new design; the owner approved it that day. Each of the three files begins with
  how to read it and a table of what is built.
- [design-server.md](design-server.md): Warden, the server (draft 7): dispatch by `go` per unit, a job
  of fixed width, named resources, services, desktops and temporary directories, the account, history,
  failure behaviour. Each section begins with "As built"; section 12c lists what the comparison
  with the code turned up and nobody has decided.
- [design-runner.md](design-runner.md): Drover, the shared runner (draft 7): what it is made of, copies and
  slots, unit size, limits, Python, Node.js and vitest, ninja, WSL, where the projects are, and what
  the prototype has shown. The job file and the process interface are specified in `../spec/`.
- [design-protocol.md](design-protocol.md): the messages between Drover and Warden (draft 7): every
  message as the code speaks it, marked built, built otherwise or not built, and the rules Drover
  follows with what the runner does. Not part of the specification.
- [design-review.md](design-review.md): an adversarial review of draft 1: failure scenarios in the lanes,
  resources, restart, death and priority rules, and where the owner's decisions pull against each other.
- [plan-wsl-project.md](plan-wsl-project.md): wsl-project's batch cut into about 110 units, with its critical
  path and what draft 1 could not express. Its units and times stand; its form predates the job file and
  needs converting before the prototype uses it.
- [fit-ide-project-win32-project.md](fit-ide-project-win32-project.md) and
  [fit-docs-vitest-project-page.md](fit-docs-vitest-project-page.md): the other five projects tried against draft 1, feature
  by feature, with the gaps found. The gaps were answered in drafts 2 to 4; the feature lists stay useful
  for each project's move.
- [jobfile-wsl-project.md](jobfile-wsl-project.md): the paper trial of wsl-project's batch as a job file
  under draft 4, with 26 findings and time estimates. Most findings are settled in `spec/`; four fall to
  Warden and are open (design-server section 12).
- [fit-ide-project-flag.md](fit-ide-project-flag.md): ide-project under a `--drover` flag on its own runner: what fits,
  and the gaps that led to slots, the last unit and seven small points of the spec.
- [environment-probes.md](environment-probes.md): what was measured on this machine: the app's job and
  redirected folders, transports across the app's boundary, routes between WSL and Windows, ninja versions.
- [cdr-summary.md](cdr-summary.md): the critical design review of draft 5 (2026-11-29), merged: the
  verdict, what was checked, the findings by theme, and the ones that argue against an owner's decision.
  The eight reviewers' own files are `cdr-allocation.md`, `cdr-failures.md`, `cdr-simplicity.md`,
  `cdr-platform.md`, `cdr-spec-code.md`, `cdr-fit-docs.md`, `cdr-fit-vitest-project-page.md` and
  `cdr-fit-win32-project.md`. Start with the summary.
- **Draft 6 of the design** (2026-11-29) answered the review's
  themes 1 and 2: design-server sections 4, 5 ("Waiting") and 8 were rewritten, design-protocol was rewritten,
  and design-server section 12a lists six questions for the owner. Section 13 there maps each finding to
  what was done. Draft 6 as it stood is the three files at the commit before draft 7.
- [cdr6-review.md](cdr6-review.md): one adversarial review of draft 6 (2026-11-29), on the session's
  model: 3 blockers, 7 major and 5 minor findings (R1 to R15), and a verdict on each row of draft 6's
  table of changes. Draft 6 was revised for every finding the same day (design-server section 13);
  that revision was reviewed in turn (below).
- [cdr6-review-2.md](cdr6-review-2.md): a second adversarial review (2026-11-29), of draft 6 as revised:
  the first review's fifteen findings re-run (10 defeated, 5 in part), and new findings T1 to T15: no
  blocker, 8 major, 7 minor. All acted on (design-server section 13).
- [dispatch-sim.md](dispatch-sim.md): the dispatch rules as code (`sim/`, 2026-11-29): what the
  simulator is, the twenty scenarios from the reviews that run as its tests, the three faults it showed
  that neither review had, and what is not in it.
- [warden-slice.md](warden-slice.md): the prototype Warden cut by cut, from the first slice
  (2026-11-30) to the settings file (2026-12-02): what is in each, what was tried, what is not
  in it, and the first real use.
- [services.md](services.md): long-lived processes that Warden starts (2026-12-03): the owner's
  decisions, the form in the job file, what is built and what was tried. Design-server section
  5a is now a summary of it.
- [ninja-toy.md](ninja-toy.md): ninja support in the runner (2026-11-29): how the runner is a build's
  jobserver, the trial on a toy build with lanes moving between the build and a process of units, and
  what it leaves open.
- [design-survey.md](design-survey.md): a second survey (2026-11-29), of designs where prior-art.md is of
  mechanisms: protocols between a runner and a long-lived worker, what the sharing rule corresponds to in
  the scheduling literature and its known failure modes, changing a build's width while it runs, keeping
  Windows 10 responsive, test history stores, and a new tool with Warden's purpose.
- [prior-art.md](prior-art.md): ninja and the GNU make jobserver, existing schedulers, Windows limiting
  mechanisms, WSL networking, event formats; with sources.
- [following-width.md](following-width.md): release 0.9.0 (2026-12-04): a plain process
  whose width follows the lanes while it runs, for a tool that is not ninja; the field `follows`, the
  lines `width` and `held`, and what becomes of a breach: the approved draft, vitest-project's answer, and what was built.
- [ninja-build-flake.md](ninja-build-flake.md): the `Builds` tests that failed under load
  (2026-12-04): three assumptions of timing in the tests, shown by forcing and by heavy load, the
  tests made sound, and a finding about when Drover offers a build its first tokens. The session's
  findings, not yet seen by the owner.

## Phase 1, continued: shared services

- [shared-services.md](shared-services.md): one definition for a service that several
  repositories use (2026-12-07): what a mismatch costs, what the projects declare today,
  the draft and its nine choices, and what was built first: tbbroker, from a copy of its
  executable behind a holder in Python.
- [system-load.md](system-load.md): the owner's design for load made by Warden (2026-12-08,
  built, not released): a resource that raises the lanes to the logical processors and two,
  busywork on the lanes left over that ends at once when a lane is granted, the eleven
  choices of the draft, what was built with eight more, and what is not tried.
- [which-warden.md](which-warden.md): which release of Warden a machine gets (2026-12-07): the
  older Warden a project's pin brought up after a restart, the file that starts Warden at
  logon, and a newer run that replaces an idle older Warden, with its eight rules and tests.
- [tbbroker.md](tbbroker.md): the lease broker for slots, desktops and ports, as it is.
- [llvm-cache.md](llvm-cache.md): twinBASIC's LLVM cache server and the lease that keeps it alive.
- [mspdbsrv.md](mspdbsrv.md): the probe of MSVC's `mspdbsrv.exe` on a toy build (2026-12-04): the
  failure shown under Drover, the variable `_MSPDBSRV_ENDPOINT_`, the server as a Warden service
  (fits as built), an endpoint of the job's own as the other answer, and what a port of ide-project or
  win32-project must know; and, at its end, what was built at the owner's choice: Drover gives
  every job an endpoint of its own.
