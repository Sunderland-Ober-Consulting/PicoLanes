# For automated sessions

**Working on PicoLanes itself,** in this repository: the rules are [WIP.md](WIP.md), and how things
stand is [STATUS.md](STATUS.md). Read those, not this.

**Working in a project that uses PicoLanes,** with this repository as its submodule or clone: read
[README.md](README.md) for what PicoLanes is and the order to read the rest in, and keep these rules.

- **The project's own instructions come first.** Its rules for running its tests, for what may be
  committed and for what needs its owner's word bind the work as before.
- **A routine run uses neither `--width` nor `--alone`.** A project's normal build and test is
  `python -m drover run JOBFILE`, under Warden on Windows, which shares the lanes; on Linux it runs
  alone by itself. The two options are for special circumstances only, such as reproducing a
  failure at a fixed width, and then with the owner's word on the width. With no Warden, nothing
  holds two runs to one budget: two runs of `--width 12` on 16 logical processors are 24. A run
  that finds no Warden starts one by itself, with the owner's settings; beyond that, do not start
  or stop a Warden and do not change its settings: those are the owner's to do.
- **The same name is the same work.** Warden expects a unit to take what its project, job, parameters and name took
  before. A one-off job has a name of its own that says what it does; unlike commands are never run under one job and unit name, such as
  `one` or `run`; a job file that runs any command takes it as a `--param`; and work that is done again keeps its name, with no date or
  counter in it (`spec/job-file.md` section 1a).
- **What a run starts ends with the run.** Every process a job starts, and what those start, is
  ended when Drover ends. A helper that must outlive the job, such as a cache server, is a
  service (`spec/job-file.md` section 6b); one that several repositories use is defined here
  (`spec/shared-services.md`).
- **Do not lean on what Drover ignores.** The table in `spec/README.md` says which fields are
  accepted and not acted on. The runner warns of each; treat the warnings as findings.
- **Do not edit this repository from a project.** Take it as a submodule at a tag; adding, moving
  or updating it is the owner's to do. A fault in the specification, the package or these files is
  reported to the owner. Say what was run, what was expected and what came out.
- **Do not write against what is reserved:** `judge`, `cases`, `runs`, `fresh`, `group`,
  `measure`, and the `ready` line. A project that needs one of them says so; that is how it gets
  specified.
- **Releases follow semantic versioning.** A new patch changes nothing a job file or a program
  relies on. Below 1.0 a new minor version may break the last. A job file names its version as a
  string (`"0.11"`, or an earlier one, which still runs), a process names its own, and Drover
  refuses what it does not speak and says which side to update.
