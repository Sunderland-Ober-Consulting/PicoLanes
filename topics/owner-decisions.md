# The owner's decisions

Everything the owner decided while the inventory and the design were made, from 2026-11-27 to 2026-11-29, in
the owner's words where they were given. The design documents quote the same words where they apply them.
This file is the record; `CLAUDE.md` carries only the design in brief.

Read the next section first: several early decisions were reversed, and the reversed ones must not come back
by accident.

## Reversed along the way

| Earlier decision | What replaced it |
|---|---|
| With the server down, a run finishes its units, keeps its queue and carries on one unit at a time (2026-11-27) | A job needs Warden: with none it exits, and if Warden is lost it ends its units and exits (2026-11-28) |
| Each job has one free unit, first on top of the 12 lanes (2026-11-27), then within them (2026-11-28) | No free unit or lane. A new job is served by the small-first rule (2026-11-28) |
| Small jobs first, told by predicting a job's length from history (2026-11-27) | Small first by allowance: every job is served first for its first 30 lane-seconds (2026-11-28) |
| The server never runs anything, then: Warden runs shared services (the designer's reading, 2026-11-28) | Drover starts a service suspended and hands it to Warden, which only keeps and ends it (2026-11-28) |
| Drover starts a service suspended and hands it to Warden, which only keeps and ends it (2026-11-28) | Warden starts services itself, at a job's request; it still starts no unit and no ordinary process (2026-12-02). A process cannot leave the job it was created in, so the hand-over never got a service out of Drover's job or the app's |
| Desktops stay with tbbroker (the designer's draft), then: Drover creates them (2026-11-28) | Warden brokers desktops; Drover asks on a process's behalf; tbbroker stays for people without Drover (2026-11-28) |
| Resources have two lifetimes, the unit's and the job's (2026-11-28) | Three: the unit's, the process's and the job's (2026-11-28) |
| Lanes are handed out as counts that a runner follows (drafts 1 and 2) | Warden says `go` for each unit; the runner offers what is ready (2026-11-28) |
| A project supplies a plan of units, of three kinds, with a plan API per language (drafts 1 to 3) | A job file lists processes; each process lists its units and runs the one it is told to (2026-11-28) |
| A listed name means the same unit wherever in the job it is listed (draft 4) | A name is scoped to a namespace, by default the process's own; processes share units only when the job file puts them in one namespace (2026-11-28) |
| `list` and `each` in the job file: Drover adapts a program with its own `--list` and `--only`, one fresh process per unit, "with no change to the program" (draft 4) | Dropped. An existing program gets a flag that makes it speak the process interface; without the flag it runs as it does today. Drover knows the pipe interface and plain commands, nothing else (2026-11-28) |
| Drover is, for now, a Node.js module with a thin wrapper, usable by the vitest plug-in (2026-11-28) | Drover is a Python package; the checker and the module for test programs are its first pieces (2026-11-28, later the same day) |
| vitest two ways round: started by Drover, or started by a person with the plug-in loading Drover (draft 3) | Under Drover only; a `vitest` started by hand is not counted (2026-11-28) |
| A pytest adapter (the designer's draft) | Dropped: no project in scope uses pytest (2026-11-27) |
| Drover on Linux for machines without Warden, such as CI (the designer's reading) | Drover on Linux is for WSL, so that the one Warden counts the virtual machine too; CI uses neither (2026-11-28) |
| Two jobs that declare one project-wide or machine-wide resource with different counts: the later job is refused (2026-11-28) | The smaller count is in force and the later job waits (2026-11-29) |
| A stalled Warden is a lost one: a waiting Drover ends its job after 4 s without an answer (the designer's reading, drafts 3 to 5) | Silence is waited out for up to 5 minutes; only a broken pipe ends a job at once (2026-11-29) |
| Batches run from committed, tested scripts (docs repo and wsl-project, 2026-11-23) | "Write a jobfile" once Drover can be used; until then the old rule stands (2026-11-28) |

## The decisions as they stand

- **Builds count as much as tests.**
- **Runners work in small units.** "A runner should have work chopped up in reasonably small units,
  and distribute it among the lanes in real time - basically first available lane takes the next
  work chunk."
- **There is a central server.** The 2026-09-16 decision against one "is likely wrong". The server
  sees the progress of every job submitted (a job is, for example, one project's test suite run)
  and shows all jobs in one small stay-on-top window; it hands a build system such as ninja a number
  of logical processors chosen from what else is running; it keeps a history of jobs, to predict
  what a job needs next time.
- **A job needs Warden** (2026-11-28, reversing the 2026-11-27 rule that a run without the server
  carries on one unit at a time): "A worker detecting a stalled Warden is fine, but mostly just to
  terminate itself or wait until a new warden pops up. I don't want to mess with 'failover to single
  lane'. This is for my dev machine, not for a data center. [...] We write Warden, we use Warden, if
  it stalls we debug it and fix it." With no Warden a run says so and exits; if Warden is lost
  mid-run the run ends its units and exits; a restarted Warden starts clean.
- **Warden decides each unit's start** (2026-11-28). A job keeps its own queue and offers Warden the
  units that are ready; Warden "lets it know when each unit can go". Workers load what they need
  and sit idle until then; a worker need not be long-lived, "only living long enough to be able to
  do a reasonable amount of work to justify the overhead of its starting".
- **Units have a floor on size:** "a unit should not take less than say 1-2 Windows ticks. Anything
  less would be IMHO counterproductive" (2026-11-28). Smaller cases are grouped; a set of very small
  cases is one unit, and a set of heavy ones is served by several identical workers.
- **One interface between Drover and what it runs** (2026-11-28): "a test just tells Drover: here
  are the processes to start for my job, run them, and coordinate. When a process starts, it puts
  its list of units on stdout. Drover can start additional copies of the process as needed. When
  Drover wants a process to release a unit, it writes the unit's (unique within a job) name on the
  process's stdin. The process replies on stdout when the unit is done." Lists may overlap; "every
  unit is meant to run a fixed number of times, by default one, but for 'flakes' it may be more
  than one." Agreed additions: protocol lines carry a prefix, a list entry carries attributes,
  starting a process is gated by Warden, processes have an order, plain commands need not speak it.
- **No adapter in Drover; existing programs learn the interface** (2026-11-28, after the paper trial
  found `list`/`each` unspecified and at odds with the programs' regex `--only`): "One fresh process
  per unit may be a lot of overhead. I would make the existing wsl-project process accept a flag
  that makes it speak Drover's language via the pipe. It shouldn't be too hard to add, and it still
  can be used exactly as it is today by not providing that flag." `list` and `each` leave the
  design; a process either speaks the interface or is a plain command of one unit. On a hung unit
  costing its whole process: "those are bugs, so it won't slow down a normal passing test run at
  all." If a tool that cannot be changed ever needs adapting, a separate adapter program can be
  written then (the designer's note).
- **Drover is a Python package** (2026-11-28, reversing "Drover is, for now, a Node.js module").
  Asked whether the checker should be in Node.js or Python: "How about we write it in Python, and
  make Drover a Python package instead?" And before it: "let's commit, and add the checker and the
  shared python module. We'll tag the spec later." The designer agrees and gave these reasons:
  Python is already inside the WSL distribution and Node.js is not; `ctypes` reaches job objects, a
  suspended start and named desktops with no native helper, which closes design-runner section 2a;
  and three of the projects' runners are Python already. What it leaves open: the vitest plug-in
  can no longer load Drover into vitest's main process, so vitest either runs as a process under
  Drover speaking Droverish, or needs a small client of its own for the second way round (a person
  starting `vitest` themselves).
- **The syntax the designer chose while writing the checker stands** (2026-11-28): "The syntax
  choices are fine." They are: in `after`, a string must have passed, `{"name": ..., "ended": true}`
  need only have ended, and `"after": "all"` runs last; a resource request is a name (exclusive),
  `{"name": ..., "mode": "shared"}` or `{"tree": "."}`; `width` is `[least, most]` and the width
  replaces `{n}`; an `env` value of `null` removes the variable; a field the specification does
  not name is a mistake; a process given a name it did not list answers `done` with `error`; a
  protocol line must begin a line; a process exits with code 0 when standard input closes.
- **vitest takes part only as a process under Drover** (2026-11-28): "Yes, under Drover only - why
  not." A person starting `vitest` by hand (watch mode, an editor) is outside Lanes and is not
  counted. This drops the second of the two ways round in design-runner 6.3.
- **There is a `drover` module for Node.js too** (2026-11-28): "let's also implement a drover
  module for node.js, just to make life easier." It is the process side of Droverish only
  (`node/drover.mjs`); Drover and the checker stay Python.
- **The specification is versioned by tags, and projects take it as a submodule** (2026-11-28):
  "add tags to our repo, for each 'spec version' or 'protocol version' or whatever we want to call
  it. I will want to add this repo as a submodule into e.g. `wsl-project`, in its session. And then
  in that session work on getting a jobfile written, and the processes speaking Droverish (or
  Drovish?)". The normative text lives in `spec/`, apart from `topics/` ("Yes, add spec/"). Not yet
  settled: the tag scheme, and whether a checker ships with the spec. The language's name:
  "Droverish please."
- **A job file may declare a resource of any reach, machine-wide included** (2026-11-28): "Allow
  machine scope", chosen over the designer's recommendation that machine-wide names live only in
  Warden's list. A declaration in the header has a `scope`: `job` (the default), `project` (every
  job of the same project, in any worktree) or `machine`. The designer's rules with it: a name used
  must be declared in the job file or in Warden's list; jobs that declare the same project-wide or
  machine-wide name must agree on its count, and the one that disagrees is refused. A misspelt name
  in a declaration that is also misspelt where it is used makes a separate lock; nothing catches
  that.
- **The WSL distribution and user are named once, in the job file's header** (2026-11-28, chosen
  over naming them per process): "Yes, in the header". An optional `wsl` object with `distro` and
  `user`; a process says only `host: wsl`; left out, the machine's defaults apply. Put to the owner
  with it and not objected to (the designer's rules): Drover resolves a `subst` drive and maps
  `D:\x` to `/mnt/d/x`; `{jobdir}` inside WSL is the same Windows folder seen through `/mnt`.
- **Placeholders in a job file** (2026-11-28, on the designer's proposal of `{name}` for a
  parameter, `{root}` for the job file's folder and `{jobdir}` for the job's own folder, expanded
  in `run`, `cwd` and `env`, with a relative `cwd` starting from the job file's folder, and the
  Linux form of a path on a WSL process): "Yes add placeholders." A matrix (one process written
  once for several compilers) was left out and not decided.
- **Unit names are scoped to a namespace, by default the process's own** (2026-11-28, after the paper
  trial of wsl-project's job file found that two processes listing the same names, such as linuxtest
  for gcc and for clang, would be one set of units): "Scope to process unless the job submittal
  provides an annotation that a given process belongs to a namespace same as another process.
  Namespaces are optional, by default each process gets a unique namespace." Copies of one process
  share its namespace. The designer's reading: a unit's full name is the namespace and the listed
  name together, and that is what is unique within a job.
- **Limits:** "there should be cpu-time and wall-time ones, separate from each other"; a unit with
  all defaults "runs once, and the timeouts etc. come from the job's total resource limits"
  (2026-11-28).
- **A unit may be ended on history's evidence**, when it has used many times its usual CPU time:
  "It can be ended. A failed unit can always be forced to have longer timeout if its nature has
  changed so much that it takes many times as long" (2026-11-28).
- **wsl-project's batch, as a first step, should take 20 minutes**: "Make it 20 minutes. I really
  am not sure" (2026-11-28; it takes about 58 today).
- **A job file replaces a chained command.** The docs repo's and wsl-project's rule that batches run
  from committed, tested scripts "was very specifically to prevent wasting time when Claude submits
  a long command line of chained processes. [...] So that rule gets changed to: if you need to run
  things one after another, just write a jobfile, not play with fancy command line pipe chains"
  (2026-11-28). wsl-project's `CROSS-RESUME.md` carries the note (its commit `81586bbd`, made from
  here at the owner's word: "You can own that file for a bit"). The docs repo's `WIP.md`, which holds the rule
  in full, carries the same note (its commit `f74ca533`, also at the owner's word). In both, the
  rule stands as written until Drover can be used.
- **The Node.js test library** sits on Node.js's built-in runner: "let's stay on the built-in
  runner at file grain" (2026-11-28).
- **Resources have three lifetimes**: the unit's, the process's and the job's. A process may hold
  resources from its start to its exit: "yes, that keeps it simple" (2026-11-28).
- **A switch for running with no server** (standalone, at a given width) may exist: "we expect not
  to use it. Can't hurt I guess."
- **The server** starts at logon. It hands out 12 lanes by default and shares them as fair share,
  small jobs first: every job is served first for its first 30 lane-seconds, then shares
  (2026-11-28, chosen over predicting which jobs are small). Its window can pause or resume a job and change the total.
- **There is a shared runner** that every project uses to execute its units, so that the job-side
  work is not "repeated, each copy half-baked in its own way". Deep integration is welcome: "having
  the runner host python and expose a pythonic interface that's easy for a project to use. Ditto for
  node.js." "We are not married to anything. If we'll need to write our own minimal node.js test
  runner that sits on top of the shared runner: so be it."
- **Minimal test runners for Python and Node.js**, of one architecture, sit on the shared runner
  for tests that live inside an interpreter. No pytest support: "we don't use it". vitest-project stays on
  vitest.
- **The console is quiet by default**: "Verbose console output is good for debugging but shouldn't
  be the default."
- **There is no free unit or free lane** (2026-11-28, dropping the earlier "one free unit per job",
  first on top of the 12 and then within it). A new job is served by the small-first rule.
- **Shared services** (tbbroker, the LLVM cache server) are "per-Job resources, managed by Warden,
  that can live while any of the job's units are executing", always released by Warden when the job
  ends. "If a project needs several sets of resources with independent lifetimes, those are best
  expressed using several independent jobs" (2026-11-28). Warden starts no process: "Drover starts
  a suspended process based on a command in the job, passes it to Warden, which holds onto the
  process until the job is over, then terminates it 'cleanly'."
- **A service that several jobs need** is kept until the last of them is over, and then for "a
  configurable hold-on period, where the service is kept alive even without clients" (2026-11-28).
- **Linux and WSL:** there is one Warden, on Windows, and it counts WSL's work too. The docs repo's CI is unchanged: its build "should assume Warden
  is not present and take all available logical CPUs", its tests "run serially from a script, not
  using a runner, and that should stay", and book rendering stays as it is. "On Windows, the tests
  should use Drover as a runner." Drover is built for Linux, not for CI, but
  to be "used on WSL so that the Windows 'global' Warden instance can keep handle of logical CPUs
  used either by native processes or under a VM" (2026-11-28).
- **Desktops:** "Stand-alone tbbroker is still useful for other people who work on the docs repo,
  if they don't wish to install Drover. However, Drover should handle desktop leasing"
  (2026-11-28).
- **Warden is the broker of desktops, lanes and temporary directories:** "We have a huge problem
  with temp directories staying behind, sometimes occupying 10s of gigabytes. As long as Warden is
  alive, no temp dir will outlive its job" (2026-11-28).
- **Accounting is unified, per test case:** "what test cases ran, how long each took, etc. [...] I
  want Warden to [...] collect detailed feedback from everything that runs on its lanes"
  (2026-11-28).
- **vitest-project stays on vitest.** "It may well be that vitest would be just another runner besides Drover
  that can talk to Warden and feed back progress and results" (2026-11-28).
- **vitest-project's rule "never launch two runs at once" is lifted** once its runs go through Drover
  (2026-11-28).
- **Unit processes run at below-normal priority by default** (2026-11-28), with an opt-out per unit.
- **Names** (the designer's, at the owner's invitation): the system is Lanes, the server Warden, the
  shared runner Drover, the window Lookout.
- **Measurement goes through the server and runner**, the same way for every project; no job gets
  to pause the whole machine. The first version measures every unit one way and records the load it
  ran under; a quiet core for measured units stays in the design for later (2026-11-28).
- **The primary concern:** "to make each process's jobs make good use of the machine while not
  destroying my UX."
- **Phase 2 produces design documents first**, then a throwaway prototype once they are approved.
- **Drover is, for now, a Node.js module** "with a simple process 'wrapper' that gets it going.
  This module could be used by the vitest plugin" (2026-11-28).
- **The server's language is not decided.** The approach must stay flexible and reusable for future
  projects.
- **`judge` and `cases` stay in the spec for now** (2026-11-29): "Keep `judge` and `cases` for now."
  This follows the ide-project study (`fit-ide-project-flag.md`), which found that ide-project needs neither. The
  designer's lean, which the owner shared before the study, was to delete both; they stay, and
  their syntax remains an open point of the spec.
- **ide-project takes full part in the dynamic allocation** (2026-11-29): "The important thing for ide-project
  is so that suitably sized units get parallelized per available resourced. That is, I don't want
  for ide-project to just take a few lanes available on start and keep using them. It needs to fully
  participate in the dynamic allocation of compute."
- **ide-project runs as one process with many units in flight** (2026-11-29): "Yes, one process." Drover
  sends a `run` line on each `go`; the process runs each unit on its own thread and answers `done`
  in any order. The number in flight follows Warden's grants, up to a ceiling the process states.
  Several copies with one unit each were the alternative. Ending a hung unit ends the process, and
  the other units in flight are run again. Still to settle: whose output a line is (the spec's open
  point 6), CPU time reported by the process, and a threaded `serve`.
- **A unit's output, from a process that runs several at once: in the `done` line, or as tagged
  lines; both are in the spec** (2026-11-29). The designer recommended a log file per unit. The
  owner: "There can be very many units and writing individual log files seems a bit of a drag. I'd
  allow both the done line output, and tagged lines, as far as Drover and the spec are concerned.
  We implement the done line first, and tagged lines only where necessary - and I don't think
  it'll be. Units are meant to be fairly small, on the order of seconds-tens of seconds at most.
  Losing so little work is no big deal I think." This settles the spec's open point 6.
- **Work after a process's last unit is a last unit** (2026-11-29): "A last unit." A unit may say it
  follows all the others of its process; it runs whatever their results were, and Drover sends it
  their results in its `run` line, so a copy restarted after a hang still has them. The alternative
  was closing work done when standard input closes, of which Drover would see only an exit code.
  ide-project needs this for its pass record and its one log.
- **Seven small points of the spec, raised by the ide-project study** (2026-11-29, "Yes, all seven"): a
  case's `wall` is optional; Drover sets `DROVER_DESKTOP` for a process with `desktop`; no child
  may read standard input except a copy of the program started to do the serving; a unit never
  runs twice at the same moment in one job; a process's own time limit is an ordinary `fail`; a
  unit's name may hold anything but control characters; a copy that exits before `listed` is an
  `error` for the process and the job.
- **`judge` and `cases` are placeholders** (2026-11-29, later the same day): "Let's make `judge` and
  `cases` placeholders in the spec: not to be used now, possibly to be specified later." The names
  stay reserved in the job file, they have no meaning, and the checker refuses a job file that
  uses either. This settles the spec's open point 4 and narrows "Keep `judge` and `cases` for now"
  of the same day.
- **Progress inside a long unit** (2026-11-29): "I think when such a unit starts, it tells Drover
  that it has a certain number of work items, and then updates Drover periodically." Written as one
  `progress` line with `done` and `of`; the first line announces the total. The owner agreed that
  it is "no excuse for long units", and that it does not reach a plain process such as a ninja
  build: "we have to deal with `ninja` somehow." This settles the spec's open point 5.
- **Drover itself handles ninja** (2026-11-29): "Yes, in Drover." The owner first asked for "an
  adapter for it in both python and node.js modules", and whether ninja "can be coerced into a
  'machine readable' output mode that'd be more robust than just parsing out `[i of N]`". The
  designer's answer, which the owner took: ninja has no such mode, but `NINJA_STATUS` sets the
  status prefix, and since 1.13 ninja takes its job count from a jobserver, so Drover can set both
  through the environment of a plain process marked as a ninja build. No adapter in the modules.
  The jobserver part is untried.
- **ninja: the most recent version** (2026-11-29, after the critical design review found every project
  on 1.12.1, which ignores the jobserver): "As for ninja: we should use the most recent version.
  Perhaps I should check if MSVC has a newer one - and what version should we use, at minimum?" The
  designer's answer: at least 1.13.0, the first with a jobserver client; 1.13.2 is the newest release
  and is already on this machine in Visual Studio 18. Which copy each project takes is not decided.
- **The order of work after the critical design review** (2026-11-29): the full design is not
  postponed ("we don't gain all that much by postponing the full design"), and the work goes in this
  order, which the owner confirmed ("Yes, that order"): first the spec blockers that touch wsl-project
  and the confirmed defects in the code; then the runner for a job file without Warden, which is what
  wsl-project's port waits on; draft 6 of the full design alongside and after. Kept from the
  reviewer's staging proposal, as the designer's intention and not yet a decision: Warden's first
  version does lanes and named locks only, and every project is wrapped whole before a second one
  gets units.
- **WSL may be started by work done here** (2026-11-29): "You may start WSL BTW." Until then the
  session and its agents were told not to, after an agent had started it unasked on 2026-11-27.
  Running a project's suite inside WSL still needs the owner's word, as it does on Windows.
- **Versions of the spec are to be settled** (2026-11-29): "Re Versions: Address this please." The
  rules the designer then wrote are in `spec/README.md` under "Versions": a version is `major.minor`
  as a string; a job file names its version in `version` and a process in `v` of its `listed`
  line, both required; Drover speaks a stated set, refuses what is outside it and says which side to
  update; below 1.0 any version may break the last, from 1.0 a minor version only adds. The owner
  has not yet read them. The tag's name is still the owner's to settle; `spec-0.1` is proposed.
- **The spec's tags are named `spec-` and the version** (2026-11-29): "Yes, spec-0.1". No tag has
  been made; making one is the owner's word ("We'll tag the spec later", 2026-11-28).
- **Lanes stay shared among jobs** (2026-11-29, draft 6's first question): "Keep by job". Draft 6 had
  proposed to share among checkouts first and then among a checkout's jobs, because a session that
  splits its work into several jobs gets a share and an allowance for each (the review's A7). The owner
  kept the rule of 2026-11-28. The weakness is stated in design-server 4.3 and is not designed around.
  With it the allowance stays one of 30 lane-seconds for each job, with no refill.
- **The allowance is tightened** (2026-11-29, draft 6's second question): "Yes, tighten it". It stays
  30 lane-seconds for each job, served first. Two things are added, after the review's A3 showed a new
  job with long units taking all 12 lanes for about a minute: a `go` charges the allowance with the
  unit's expected time times its weight when that is known (corrected at `done`; a unit with no
  expected time is charged as it runs), and being within the allowance gives first service only up to
  an even share of the budget. This narrows the decision of 2026-11-28 and does not reverse it.
- **Warden may end a Drover whose connection is gone** (2026-11-29, draft 6's third question): "Yes,
  after a grace". When a Drover's connection has closed and its process has not exited within a grace
  (30 s, a setting), Warden ends that process, and its job object ends the units; the same for a Drover
  left over from a Warden before. Until then the window shows the job and its process id. The other
  course was a control in the window only. This is a second exception to "it enforces nothing by
  force", after the services Warden holds: it ends a process of ours, never a unit, and never one
  that is still connected.
- **Counts that disagree: the smaller is in force, and the later job waits** (2026-11-29, draft 6's
  fourth question): "Wait, smaller count". Two job files may declare one project-wide or machine-wide
  name with different counts, as two worktrees on different commits will while a count is tuned. A
  name in Warden's own list has Warden's count; otherwise the smallest count declared by the running
  jobs is in force and the window shows both declarations. **This reverses** the rule that came with
  "Allow machine scope" (2026-11-28), by which the later job was refused; `spec/job-file.md` section 6
  is changed to match. The cost the owner accepted: a wrong count is quieter than a refusal.
- **A silent Warden is waited out** (2026-11-29, draft 6's fifth question): "Yes, wait it out". When
  the pipe is whole and Warden does not answer, a Drover says so after 10 s, lets its running units
  run, starts nothing, and ends the job only when the pipe breaks or the silence has lasted 5 minutes
  (a setting). Every Drover pings every 5 s, with units running or not. A broken pipe still ends the
  job at once. This takes the second half of the owner's sentence of 2026-11-28 ("or wait until a new
  warden pops up"), where drafts 3 to 5 took the first and ended a waiting job after 4 s of silence.
- **The first version is the full prototype** (2026-11-29, draft 6's sixth question): "Full prototype".
  The throwaway prototype of Warden, Lookout and Drover stays as planned, trying the whole design at
  once with wsl-project's batch as its first job. Not taken: the reviewer's staging, which the designer
  had kept as an intention and recommended (a first Warden of lanes and named locks only, every project
  wrapped whole before a second one gets units). It is no longer the designer's intention. What
  follows: the findings draft 6 leaves unanswered (services, temporary directories, desktops, memory
  inside WSL, the history store) are in the prototype's scope and are settled there.
- **Draft 6 is reviewed, revised, and run in a simulator** (2026-11-29). After the six questions the
  owner agreed to each step in turn: one adversarial review ("Yes, review it"); a revision for its
  findings ("Yes, revise it"); a second review of the revision ("Yes, one more pass"); and then, to
  the session's proposal to stop reviewing on paper and write the dispatch rules as a simulator with
  the reviewers' scenarios as tests, "Fix, then simulate". The other course was to fix on paper only.
  This is code written before the design is approved, which the plan had avoided; the owner chose it
  knowing that. It is `sim/`, and `dispatch-sim.md` describes it.
- **A build whose ninja ignores the jobserver is ended** (2026-11-29, after the toy trial): "Yes,
  end it", to the question "Should a build whose ninja ignores the jobserver be ended, as built?"
  Drover ends a `tool: ninja` build that has not printed `ninja: Jobserver mode detected` by its
  first status line, as a fault of the job (exit code 2). The other course, the platform reviewer's
  (P3), was to count such a build at ninja's default width and warn; it is not taken. What follows:
  a build by ninja 1.12.1, which is what ide-project and win32-project have, is a plain process with a
  `width` and no `tool` until the project moves to 1.13. The owner had earlier left both courses
  open ("refuses, or at least reports loudly"). See `ninja-toy.md`.
- **The spec's wording is approved** (2026-11-30): "I approve all wording." This covers the wording
  of `spec/` written after the review of draft 5 and the version rules in `spec/README.md`, which
  were the session's and had been treated as proposed. It was given on the session's summary of what
  stood before a tag, not after a reading the owner reported; the owner's reason holds for the whole
  project: "We will make tweaks later if needed - that's the case with this entire project, since I
  own all the projects it'll be used in."
- **The ninja section is approved provisionally** (2026-11-30): "The ninja section is approved
  provisionally. We will make tweaks later if needed". This covers `spec/job-file.md` section 6a and
  the points the trial proposed (removing `CMAKE_BUILD_PARALLEL_LEVEL`, `MAKEFLAGS` set over `env`,
  a build by an older ninja as a plain process with a `width`).
- **Remotes and submodules are the owner's** (2026-11-30): "I manage remotes, submodule settings,
  etc., so no worries there. Once the tag is set, I'll push it, and work from there." The session
  pushes nothing and sets up no submodule in any project.
- **The first project is wsl-project** (2026-11-30): "The first project would be `wsl-project` I
  think." As planned since the paper trial.
- **Tag, then the port on the runner, then Warden here** (2026-11-30): "I agree: tag, I'll push and
  start the wsl-project port on the runner with `--width` set appropriately. [...] We can then work
  on Warden here." Given to the session's recommendation: tag `spec-0.1`; port wsl-project on the
  runner without Warden, at a width held down by hand; meanwhile build a first slice of Warden here
  (lanes from `sim/dispatch.py`, named resources shared across jobs, a text status command in place
  of the window); port no second project until that slice runs. The recommendation named two things
  as needing the owner's word, and "I agree" was given to the whole: the slice is the "lanes and
  named locks only" step declined on 2026-11-29, taken now as the first cut of the full prototype
  and not as a different plan; and "a job needs Warden" is suspended while the projects move, the
  runner using Warden when one is there and running alone when not. Neither was spoken to singly,
  so ask again before leaning hard on either.
- **A single point of entry for the spec** (2026-11-30): "we should have single 'point of entry'
  file for the spec - a file that other sessions can read to get pointers to the rest of the spec,
  the purpose, etc." It is `README.md` at the root of the repository. Its place and its wording are
  the session's.
- **The porting sessions are the owner's** (2026-11-30): "I will deal with porting sessions myself,
  so you don't have to coordinate this work nor start any sessions yourself." **This reverses** the
  plan by which each project's session coordinates with the session here.
- **Releases follow semantic versioning** (2026-11-30): "version names - semantic versioning
  please", to the session's remark that a runner fix with no change to the spec had no name under
  the two-number rule. Releases are `major.minor.patch` and tags `spec-0.1.0`; `major.minor` stays
  the version of the text, which a job file and a process name; a patch changes nothing they rely
  on. **This reverses in part** "Yes, spec-0.1" (2026-11-29): the prefix stands, the tag gains a
  third number. The tag `spec-0.1`, made earlier the same day and not pushed, was replaced by
  `spec-0.1.0`. That mapping of the three numbers is the session's reading of the owner's word.
- **Both points of "I agree" are confirmed** (2026-11-30): "My I agree indeed covered two points,
  confirmed." The first slice of Warden is the first cut of the full prototype; and while the
  projects move, "a job needs Warden" is suspended: the runner uses Warden when one is there and
  runs alone when not. The note above to ask again no longer applies.
- **The prototype Warden is in Python** (2026-11-30): "Yes, Python", to the session's
  recommendation: it is throwaway, the dispatch code is Python already, and the pipe and process
  calls were measured to work from Python. Before it, "Yes, plan Warden" to the plan of the first
  slice. The language of a Warden that is kept is still not chosen.
- **Warden's first slice is released as a patch** (2026-11-30): "Tag spec-0.1.1 please. Great
  work so far." Before it, "Commit the working tree changes with a sensible message." The owner
  had been told what the slice made without the owner seeing it (`warden-slice.md`), the job
  object's cost among it, and tagged without speaking to those points; they stay proposed.
- **The next cut of Warden is a ninja build's tokens over the pipe** (2026-12-01): "I agree.
  Proceed as suggested." The session had recommended it over the two platform probes, since a
  build was the one thing a run under Warden refused outright. Before it: "wsl-project is now
  implementing spec 0.1.1, I'll let you know how it goes for it."
- **The two platform probes are run** (2026-12-01): "Yes, probe", after "Commit the working
  tree changes with a sensible message" for the second cut. The session ran them itself and not
  through an agent, which the owner's rule on orchestration would have had; each was one script.
- **Warden ends a hung Drover, built** (2026-12-01): "Yes, build it", to the session's
  proposal after the probes. It carries out "Yes, after a grace" of 2026-11-29.
- **Temporary directories from Warden, built** (2026-12-01): "Let's go for the next cut", to the
  session's proposal of that cut. It carries out the owner's words of 2026-11-28 on temporary
  directories for the job's folder; a unit's directory is still removed by Drover.
- **The session asks a porting session, once** (2026-12-01): "Ask `<session>` session about
  the build failures on Linux potentially caused by Drover." An exception, at the owner's word, to
  "I will deal with porting sessions myself" of 2026-11-30; that rule stands otherwise. The answer
  is C25 in `cdr-summary.md`. The fix in the runner was made without the owner asking for it in
  so many words, on the session's earlier promise that faults a port finds are fixed here.
- **Release 0.1.2** (2026-12-01): "Yes, tag it", to the session's question whether to tag
  `spec-0.1.2` so that the ports get the fix for C25. Before it, "Let's commit what we got so far,
  when convenient." It carries the three Warden cuts of that day with the fix; the owner had been
  told that their proposed points stay proposed, and tagged without speaking to them.
- **Warden is made usable day to day** (2026-12-01): "Let's make Warden usable day to day, as you
  suggested." The suggestion was a way to start it outside the app and a status that refreshes,
  and then a real job under it, run by the owner.
- **A log of Warden's crashes, and Warden in the background** (2026-12-02): "Let's commit. Then
  let's ensure that if Warden crashes due to an exception, there's a log file of that - so that we
  could investigate. Finally, let's start Warden in the background, without a monitor, so that it
  stays up for other session's use."
- **Warden in real use, and its budget lowered for a time** (2026-12-02): "wsl-project has been
  using Warden. It is now running a failure reproducer that uses a fixed 10 logical cpus, that's
  Drover-only, and will last a good while." And: "Warden worked just fine it looks like, BTW."
  To the session's proposal to fix the removal of read-only files (C26) and to restart Warden with
  a budget of 2 while the reproducer runs: "Yes, fix it and restart with budget 2". The budget
  of 12 stands; 2 is for the time of the reproducer.
- **Warden starts services** (2026-12-02). **This reverses "Warden starts nothing" for services
  only**, and with it the hand-over of 2026-11-28 (a service started suspended by Drover and
  handed to Warden). It came from the question of the job object's cost: a process meant to
  outlive a run, `mspdbsrv.exe` above all, ends with Drover's job. The session offered three
  ways (leave it and cure it in the build; let a process opt out of the job; a private
  `mspdbsrv` for each job) and recommended the first. The owner: "I would pick option 2. But,
  could we do something like transferring a long-lived process to Warden, or outright having
  Warden manage those long-lived processes? That would sidestep the issue I hope?" The session
  answered that a transfer cannot work on Windows and that a start by Warden does, since Warden
  runs outside the app and every Drover's job, and asked whether to reverse the decision for
  services only. The owner: "Yes, reverse it for services only". Units and ordinary processes
  are still started by Drover on Warden's `go`. Nothing is designed or built for it yet;
  `services` in the job file stays reserved (OPEN 9).
- **A run of fixed width registers with Warden; `--width` and `--alone` are exceptions**
  (2026-12-02). The question: wsl-project's reproducer ran alone at a width of 10 beside a Warden
  that could not see it, neither its lanes nor its named resources. The session's option 2: with
  `--width N` and a Warden listening, Drover takes N lanes as one block for the whole job and
  decides its own starts inside it; Warden counts them, grants the run's named resources and
  shows it; `--alone` still means not to look for Warden. The owner: "Option 2 is fine. Note that
  running anything without Warden is an exception. In case of wsl-project, it was only to
  reproduce and confirm a fix of an error that previously reproduced on a fixed 10-core
  allocation, but never reproduced with Warden. So, `--width N` and `--alone` are for special
  circumstances only. No routine tests/builds shall use them (i.e. the normal build+test in any
  project that uses Drover+Warden would not use these two options)." Under Warden `--width` had
  been ignored (proposed on 2026-11-30); that is replaced. Not built yet.
- **A routine run that finds no Warden starts one** (2026-12-02). The session's options: refuse
  with exit code 3 (the design's "with none it exits"); start Warden in the background, wait
  until it listens and run under it, refusing only if the start fails; or keep running alone at
  the default width and rely on a logon task. With the second went a settings file that every
  start of Warden reads, since the budget can no longer live on one person's command line. The
  owner: "Option 2, with the settings file." **This changes two earlier things:** the design's
  "with none it exits" now holds only when the start fails, and the rule that a session does not
  start a Warden gives way to this indirect start, always with the owner's settings. `--alone`
  becomes the only way to run with no Warden. A logon task is no longer needed for this. Not
  built yet; where the settings file lies and what it holds is to be proposed.
- **A fault inside Warden that can be pinned on one job ends that job only** (2026-12-02). The
  session had made any uncaught exception end Warden, without the owner seeing it. Its options:
  keep that; contain an exception raised while handling one job's message, by ending that job's
  connection (the job exits with code 3) while Warden goes on, with anything else (the clock
  tick, a thread) still ending Warden; or log and go on always. The owner: "Option 2 please."
  Not built yet.
- **Warden's settings, log and history live in `%LOCALAPPDATA%\Lanes`; temporary folders stay
  under `%TEMP%\lanes`** (2026-12-02). The session had put everything under `%TEMP%\lanes` and
  recommended `%USERPROFILE%\.lanes` for what must last, since the Claude app redirects
  `%LOCALAPPDATA%` for processes inside it. The owner: "Option 3, temp folders stay under
  `%TEMP%\lanes`. There really isn't much difference between option 2 and 3: it's folder with
  the same contents, but stored in `%USERPROFILE%` vs `%LOCALAPPDATA%`. The latter location makes
  more sense to me." **Against the session's recommendation.** What follows for the build: only
  Warden reads and writes there, and a Warden that finds itself inside the app must not take
  the redirected folder for the real one. Not built yet.
- **The small proposed points of Warden's slice and cuts are approved** (2026-12-02): "I approve
  them all", to a list of seventeen read out by the session: exit code 3; the random suffix of a
  job's folder; for a ninja build under Warden, units first inside one job, "passed over" told
  from two status lines, and the half second; `--grace` and the seconds in `status`; one
  temporary root for each pipe, `--temp`, Drover naming its folder and Warden making and removing
  it, Drover still removing a unit's and a process's folder; the `bin` scripts and
  `WARDEN_PYTHON`; exit code 0 for a second start; the `CLAUDECODE` warning; the lines for a
  job's beginning and end; the log set aside at 4 MB; `--stop` ending Warden outright;
  Warden's process and log in `status`. The session had named two as guesses worth a second look
  (the half second, and `--stop` with no warning); the owner approved them with the rest.
  **Not in the list, and decided otherwise the same day:** `--width` under Warden, a crash
  ending Warden, where the log lies, the job object's cost, and a run alone not seeing Warden's
  resources (the entries above). **Still proposed:** `--alone` and `DROVER_STANDALONE` as
  spelled, and the wording of the C23 rule, the table "What works at 0.1" and the root
  `README.md`.
- **The settings file is read at Warden's start and on an explicit request** (2026-12-02). The
  session proposed `warden.json` with `budget`, `grace` and `temp`, a file written with the
  defaults when missing, and Warden picking up a change by itself within seconds. The owner:
  "Read the file at start and upon an explicit request to reload. How to pass that request - not
  sure, perhaps you could choose a sensible option." The session chose a message on the pipe,
  sent by `python -m warden --reload`. Before it, to the order of building the five decisions
  and to committing the records: "Yes, go ahead".
- **The session may use `%LOCALAPPDATA%\Lanes`** (2026-12-03). To the session's report that what
  a process inside the Claude app writes under `%LOCALAPPDATA%` goes to the app's own copy: "No
  problem, that's because this Claude app is part of Claude Code Desktop, and it's a Windows
  Store app. You have my permission to access `%USERPROFILE%\AppData\Local\Lanes` as needed."
  This adds that folder to the repository and `%TEMP%` as a place work done here may write. A
  write from inside the app still has to go through a process started outside it.
- **Services: the job holds them** (2026-12-03). The session proposed a form for `services` in
  the job file (`run`, `cwd`, `env`, `scope`, `ready`, `stop`, `hold`), started by Warden before
  `welcome`, and asked first who holds a service: the job, for its whole run, or the processes
  that name it. The owner: "Option 1 is fine." Every service in the header is started before
  the job's first process and kept until the job is over, plus the hold-on time. To the
  proposal as a whole, before it: "Go ahead."
- **Services end with Warden** (2026-12-03). The session's options: each service in a job object
  that closes when Warden's process goes, however it goes; services that survive and are taken
  back by the next Warden from a list on disk; or survival only on a `--stop` that asks for it.
  The owner: "Option 1 is fine." No service outlives the Warden that started it.
- **Two jobs that declare one service differently: the later job waits** (2026-12-03). The
  session's options: the later job uses the service that is running, the name being what
  counts; the later job waits until the running one is gone (its last user over, plus the
  hold-on time) and then gets its own; or the later job is refused. The session recommended the
  first, with an optional `version` string to force a wait. The owner: "Option 2 please."
  **Against the session's recommendation.** It is the same way as for resource counts
  (2026-11-29, "Wait, smaller count"). What counts as "differently" was asked next.
- **What makes two declarations of a service the same** (2026-12-03). The session's options:
  everything compared, full paths included; the files' contents compared and not their paths;
  or a `version` string in the job file, with name, scope and `version` deciding and, where
  there is none, everything compared. The owner: "Option 3 is fine." The design as it now
  stands is in `services.md`.
- **Services are built** (2026-12-03): "Commit the notes, then build please."
- **Fix C27, a ninja that first regenerates its manifest** (2026-12-03): "Yes, go ahead please",
  to the session's question whether to fix the first of five findings that wsl-project's port
  sent at the owner's asking. The session's fix, not one of the three that port proposed: end a
  build only when two or more edges run at once with no announcement of the jobserver. The
  other four findings wait for the owner (`cdr-summary.md`, "Found by a port").
- **Release 0.1.3** (2026-12-03): "Let's tag 0.1.3 with the fix, and let wsl-project know."
  The fix is C27. The session had asked twice whether `services`, a new field of the job file,
  make the text version 0.2, as the rule for a new `minor` would have it; the owner named the
  release 0.1.3, so the text stays 0.1. The release carries everything built on 2026-12-02 and
  2026-12-03; the points listed as proposed in `warden-slice.md` and `services.md` stay proposed.
- **Version 0.2 of the text, release 0.2.0; and the budget is 12 again** (2026-12-03): "OK, I
  obviously messed up, we need spec-0.2 - let's do that, tag it, and inform the other session.
  And the budget is back to 12." **This reverses the naming of release 0.1.3 made earlier that
  day:** `services` is a new field of the job file, so the text is version 0.2 and the release
  0.2.0. The session's reading, not asked: Drover speaks 0.1 and 0.2, so a 0.1 job file and
  program run unchanged; a job file that uses `services` must say 0.2; the tag `spec-0.1.3`
  is left in place and marked as not to be used, since it could not be checked whether it was
  pushed, and deleting it is the owner's to say.
- **The tag `spec-0.1.3` is deleted** (2026-12-03): "Yes, delete it", to the session's question
  whether to delete the local tag. It was an annotated tag at commit `15e813f`. Whether it had
  been pushed could not be checked from a session.
- **The tag `spec-0.2.0` is moved onto the corrected commit** (2026-12-03): "Commit, and move
  the spec-0.2.0 tag onto the corrected commit." From `09b9406` to `2e7ede0`, which differs in
  wording only: it says that there is no release 0.1.3. wsl-project's session was told.
- **`CLAUDE.md` is brought up to date for a new session** (2026-12-03): "Let's update claude.md so
  that we can continue the work in a new session." Its section "Where things stand" was written
  anew; what it left out of the day-by-day account is in `warden-slice.md`, `services.md`,
  `cdr-summary.md` and this file.
- **Warden's temporary root is `D:\lt`** (2026-12-03): "Short root setting", then "D:\lt", to
  the session's question how to shorten the temporary path, the first of wsl-project's four
  open findings (about 87 characters under Warden, against a limit of 99 in one of its tests;
  its figures). The root was `%TEMP%\lanes\warden.<user>`, 46 characters. `temp` in
  `warden.json` was set and Warden restarted with no job under it. The other option, shorter
  names from Drover and Warden, is not taken up; it is what would help inside WSL, where the
  path is `/tmp/drover/...` and Warden's root does not count. **This changes "temporary
  folders stay in `%TEMP%\lanes`" of the same day** on this machine, by the setting and not
  in the code: the default is unchanged.
- **`DROVER_WIDTH` for every plain process** (2026-12-03): "Yes, DROVER_WIDTH", to the
  session's question on the second of wsl-project's open findings. The granted width, or 1 for
  a process with no `width`; the checker's rule that `{n}` must appear with a `width` is gone.
  The session's choices, not asked: the name; Drover's value wins over the job file's `env`; a
  ninja build and a Droverish process get none. Found on the way and fixed: a WSL process with
  a `width` got `{n}` in its `env` as the least width, not the one chosen. Built and tested;
  the wording in `spec/job-file.md` section 2 is proposed. Not released: whether a new
  variable makes the text 0.3 is the owner's to say.
- **Named subsets of a job file: `sets` and `--set NAME`** (2026-12-03): "Yes, add sets", to
  the session's question on the third of wsl-project's open findings; the question said that
  a new field makes the text 0.3, which would carry `DROVER_WIDTH` too. Built and tested; the
  code speaks 0.1, 0.2 and 0.3. **Not released: no tag is made.** The session's choices, not
  asked: a set is `only`, `exclude` or both; `--exclude` adds to a set and `--only` with
  `--set` is refused; one `--set` at a time; the checker refuses a pattern whose head matches
  no plain process and no namespace. Found on the way and fixed: `--exclude` did not leave out
  a plain process when given alone, nor one brought by `--only`, against section 9 of
  `spec/job-file.md`.
- **Release 0.3.0** (2026-12-03): "Commit and tag 0.3.0". Version 0.3 of the text: `sets` with
  `--set NAME`, and `DROVER_WIDTH`; the two fixes found on the way. The wordings stay proposed.
- **Warden's temporary root is `C:\lt`** (2026-12-03): "Yes, C:\lt". **This reverses `D:\lt`
  of the same day,** which stood for some sixteen minutes. wsl-project's session reported that
  on this machine the `D:` volume answers an overlapped `NtQueryDirectoryFile` with
  `STATUS_PENDING` where `C:` answers at once (its measurement of 2026-11-17, not checked
  here), so its Windows k32state goldens need `TEMP` on `C:`. A job file's own `env` cannot
  set `TEMP`: Drover's value wins. A job or a process choosing its drive was not taken up.
  The empty folder `D:\lt` is left for the owner to remove.
- **The followers of an excluded process run** (2026-12-03): "Let the followers of an excluded
  process run", to the session's question after release 0.3.0, where a process that must
  follow an excluded one "passed" was not run and the run failed. The excluded process now
  counts as passed for them. Built and tested; not released.
- **A ninja jobserver inside WSL: a number first** (2026-12-03): "Let's get a number first."
  wsl-project's session answered from its logs (its figures, not checked here): its WSL builds
  took 28 to 38 s as full rebuilds at one lane each, are not on the job's critical path
  (petest, about 800 s on Windows, is), and a jobserver would save about 0 s of the job's wall
  time. It has no figure for the builds since its CMake port, and none under Warden.
- **Release 0.3.1** (2026-12-03): "Commit and give it a release." The followers of an excluded
  process run. The session's choice, not asked: a new tag `spec-0.3.1`, and `spec-0.3.0` left
  where it is, since two project sessions had been told of it.
- **The vitest-project session was answered** (2026-12-03): it asked this session what to know before
  planning to adopt Drover, saying the owner had named this repository. The session answered
  with facts and its own view of the sizing, without the owner's asking; the owner was told.
- **A ninja jobserver inside WSL is kept as an option, not scheduled** (2026-12-03): "We can
  keep the WSL jobserver as an option for the future. Not scheduled for now." After
  wsl-project's measurement (`cdr-summary.md`, "Found by a port"): clean builds of 30 to 38 s
  that do not scale with the width, and about 280 MiB of WSL's memory. With this all four of
  wsl-project's findings of 2026-12-03 are settled: the path (`C:\lt`), `DROVER_WIDTH`,
  `sets`, and this one.
- **A waiting block of lanes freezes the other jobs' new starts, with no limit of time:
  approved** (2026-12-03): "Go for A.", to the first of the session's questions on the
  proposed points (`warden-slice.md`, the cut of 2026-12-02). Before deciding the owner had
  the session ask the two projects whether a fixed width can be avoided: "If so, then
  fixed-width can be avoided, and treated as a special case." Both said it can (their
  accounts, not checked here). wsl-project: only `hunt.py` passed `--width`, from habit, and
  it now runs routinely by default (its commit `de50e60e`); it would have preferred a time
  limit on the freeze. vitest-project: every tool reads one number, nothing needs an exact width, and
  a narrow width makes a run long, not red; its pool could follow lanes that come and go over
  a pipe with want and grant lines, at modest work. That last is an idea for a later version
  of the spec, raised by the session and not decided.
- **Lanes of a block that its job does not use stay lost to the others: approved**
  (2026-12-04): "Yes, keep them lost", to the second question on the proposed points. The
  other reading, to lend them, was not taken.
- **The three smaller rules for a block: approved** (2026-12-04): "Approve all three". A job
  of fixed width takes a free place in a named resource without waiting its turn; two blocks
  that do not fit together run one after the other, oldest first; a width over the budget is
  refused, not cut. The names (`block` in the protocol and in `status`) went with them
  unopposed.
- **A fault that cannot be pinned on one job ends Warden: approved** (2026-12-04): "Yes, end
  Warden", to the fourth question on the proposed points. The clock tick, a reader thread, a
  connection's end: the traceback goes to the log under `CRASHED`, and every job ends with
  exit code 3. The session's note: a Warden that can be restarted under running jobs would
  make this cost nothing.
- **A settings file that cannot be used starts no Warden: approved** (2026-12-04): "Yes, start
  nothing", to the fifth question on the proposed points. A routine run then runs nothing and
  says why. A missing file still means the defaults. With it, unopposed: `--reload` with a bad
  file changes nothing and says so.
- **A service that dies while jobs use it is told to them and not started again: approved**
  (2026-12-04): "Yes, tell only", to the sixth question on the proposed points. The next job
  that asks gets a fresh one. The session's note: to be looked at again once a real service
  has run, since everything so far was tried on a stand-in.
- **A rule the owner gave the vitest-project session, as that session relayed it** (2026-12-04; not
  said in this session, so recorded as relayed and to be confirmed here): "Warden lets Drover
  release a unit (task), based on CPU availability at the time. The slow tier can run with
  unlimited width as long as the units are not longer than a few seconds. If they are, then a
  limited width is required to prevent loading up all of Warden's lanes with long-running
  units." vitest-project added two phases for it: pool tasks as Drover units (406) and long serial
  runs cut into units of a few seconds that resume from a snapshot, ordered by `after` (407).
  What it may ask of this repository later: `slots` in the Node module; how long a chain of
  `after`-ordered units can be; whether a chain's next unit starts promptly.
- **An idle service is ended early for a job that declares it differently** (2026-12-04): "End
  the old one early", to the seventh question on the proposed points. **This changes how the
  decision of 2026-12-03 was built** ("the later job waits until the running one is gone"):
  the wait no longer includes the old service's hold-on time once no job uses it. Built and
  tested, not released. Not dealt with, as the session said: later jobs of the old kind still
  join the running service ahead of the waiting job.
- **The five smaller points of services: approved; and Drover is told when a shared service
  differs** (2026-12-04): "I approve all five. For #2, the Drover should be told about the
  discrepancy, and about what env did the service start with. It's then up to Drover to use
  that information. For now, it doesn't." The five: `services` as a list of objects; the
  header's `env` applies to a service; the three forms of `ready` with 30 s, and 10 s for
  `stop`; a refused job exits with code 2; a service's output in
  `%LOCALAPPDATA%\Lanes\services\<name>.log`. Built for the second: `welcome` carries
  `services`, a list of `{name, differs, env}` for each service the job shares that was
  started from a declaration differing from its own, with the env the service started with.
  Drover keeps it and does nothing with it. The session's additions, not asked: `differs`
  names every differing field (`run`, `cwd`, `env`, `ready`, `stop`), not `env` alone; and
  Warden writes a line to its log. Found by the test: two job files in different folders that
  leave out `cwd` differ in `cwd`, since it defaults to the job file's folder.
- **`--stop` winds down, `--abort` drops everything** (2026-12-04): "Make `--stop` wait for
  things to wind down - let existing jobs wrap up but don't allow new jobs. Have `--abort`
  drop everything and exit." To the ninth question on the proposed points, where `--stop`
  ended Warden's process outright. Built and tested, not released. The session's choices, not
  asked: the `--stop` command itself waits until Warden has gone and says how many jobs are
  left, and interrupting it does not undo the request; a run that arrives while Warden is
  stopping is refused and runs nothing (it does not wait for the next Warden); a job that
  was waiting to be welcomed counts as an existing job; services end with Warden without
  their hold-on time; there is no way to take a stop back; the message is `drain`, and
  `status` says that Warden is stopping. The other day-to-day points of that question (the
  log's upkeep, no start at logon, `--reload` as a message, options refused on the usual
  pipe, no settings file on a pipe of its own, `temp` at the next start, the `bin` scripts)
  were not answered one by one.
- **The other day-to-day points are approved; a run that meets a stopping Warden waits**
  (2026-12-04): "Let's commit what we go. The jobs that need the old warden to wind down
  should wait and let the new one start. The other points are approved." Approved: the log's
  upkeep (4 MB and one `.old`), no start at logon, `--reload` as a message on the pipe,
  `--budget`, `--grace` and `--temp` refused on the usual pipe, no settings file on a pipe of
  its own, `temp` at the next start, and the `bin` scripts with `WARDEN_PYTHON`. **The second
  sentence changes the session's choice** that such a run is refused and runs nothing.
  Built the same day: Drover asks Warden what it is doing before it greets it; one that is
  stopping is waited out, a new one is started in the background, and the run goes under
  that. A `hello` that reaches a stopping Warden all the same is still refused.
- **Release 0.3.2** (2026-12-04): "Commit and tag 0.3.2." The changes to Warden of that day;
  the text stays version 0.3. The owner also said not to restart the running Warden while
  vitest-project's slow tier runs under it: "Restarting Warden would kill them. Let's wait until that
  session finishes." So the running Warden has code from before 0.3.2 until then.
- **The session's choices for `DROVER_WIDTH` and `sets`: approved** (2026-12-04): "Re Q10: all
  five are approved." The name and that Drover's value wins; who gets the variable; a `width`
  needs no `{n}`; a set's form, with `--exclude` added, `--only` refused and one `--set`; the
  checker's test of a pattern's head.
- **The older wordings** (2026-12-04): "Re Q11: (1) As spelled. (3) Review the table with an
  Opus agent to make sure it's current. (Others) - approved." `--alone` and
  `DROVER_STANDALONE` stand as spelled; the C23 wording in `spec/droverish.md` and the root
  `README.md` are approved; the table "What works" in `spec/README.md` is to be reviewed
  against the code before it counts as approved. With this every point listed as proposed up
  to release 0.3.2 has the owner's word, but that table and the spec's wording for services
  (section 6b of `spec/job-file.md`), which was not put as a question.
- **The spec's wording for services is approved** (2026-12-04): "Section 6b of the job file
  spec is approved." With it, the only proposed point left up to release 0.3.2 is the table
  "What works" in `spec/README.md`, under review.
- **The table "What works" was reviewed and corrected** (2026-12-04), by an Opus agent that
  read the code at release 0.3.2 and ran nothing; the session checked its two "wrong" rows
  and the stale headings against the code before changing anything. Stale: the heading and
  three sentences still said 0.2; no row for `sets` or for stopping Warden; the rows for a
  process, for selection, for `services` and for a run with no Warden lacked what 0.3.0 to
  0.3.2 changed. Wrong under Warden: `sensitive` on a unit and `expect` were called ignored,
  and Warden acts on both. Corrected with them: "Version 0.1" at the head of both spec files,
  `drover --check`, two sentences of `python/README.md`. Left as they are and to be decided:
  section 7 of `spec/job-file.md` and section 5 of `spec/droverish.md` say that a `sensitive`
  unit runs at normal priority and that CPU time is measured per unit, which the code does
  not do; the table says so. **The corrected table awaits the owner's word.**
- **The corrected table "What works" is approved** (2026-12-04): "Approve and commit". With
  it every point listed as proposed up to release 0.3.2 has the owner's word, but one
  sentence of section 6a of `spec/job-file.md` (how a ninja build that ignores the jobserver
  is told, C27), and the two places where the spec states what the code does not yet do (a
  `sensitive` unit's priority; CPU time measured per unit).
- **The spec marks what is not yet done; release 0.3.3** (2026-12-04): "Mark them. Then bump
  the spec to 0.3.3." Section 7 of `spec/job-file.md` and the table of unit fields and section
  5 of `spec/droverish.md` now say "not yet" for a `sensitive` unit's priority and for CPU
  time measured by Drover. The session's reading: "bump to 0.3.3" is a release, tagged
  `spec-0.3.3`, of wording only; the text stays version 0.3.
- **The rest, but the push** (2026-12-04): "Do everything with exception of the push please",
  to the session's list of what was left: the C27 sentence in section 6a of
  `spec/job-file.md`, the empty folder `D:\lt`, and bringing `CLAUDE.md` up to date. The
  session's reading: the C27 sentence stands as written, and its "proposed" mark is removed;
  with it no wording in the spec is marked proposed. `CLAUDE.md` was brought up to date.
  `D:\lt` could not be removed: a safety check refuses it to a session, so it is the owner's.
  Warden was restarted that day at the owner's word ("Neither vitest-project nor wsl-project sessions
  use Drover now. Restart Warden please."), with no job under it, and runs the code of
  release 0.3.3.
- **`CLAUDE.md` is brought up to date for a new session** (2026-12-04): "Done. Let's update
  CLAUDE.md so that I can continue this work in a new session." "Done" was the owner's removal
  of the empty folder `D:\lt`. What the file gained: the state at release 0.3.3, the order of
  what waits, the decisions of 2026-12-03 and 2026-12-04 in a table, what real use showed
  since, how the two project sessions are written to, and four more traps.
- **A batch file is started by Drover; release 0.3.4** (2026-12-04): "Option 1 please, then
  tag 0.3.4 and inform the two sessions that use it." vitest-project had found (its Z11) that `drover
  check` accepts `npx` and `npm`, which are `npx.cmd` and `npm.cmd`, and `drover run` cannot
  start them; it relayed the owner's view as "I presume `npx` and `npm` should be handled
  properly, and that'd be its job". Option 1, as put to the owner: the run finds a command as
  the checker does, starts a `.cmd` or `.bat` through `cmd.exe /d /s /c` with Drover doing the
  quoting, and the checker refuses an argument that cannot be quoted safely. Option 2, not
  taken: the checker refuses a command that is only a batch file. The session's choices,
  proposed until read: what is refused is a `%`, a `"` and a line break, and `&`, `|`, `<`,
  `>`, `^` pass inside quotes; `/v:off` is given too; the same goes for a `wrapper`, for
  `drover try`, and for a service of a run with `--alone`; Warden's own start of a service is
  not changed, so the running Warden needs no restart; the wording in `spec/job-file.md`
  (`run`) and the new row of "What works". The code is `python/drover/launch.py`.
- **The session's choices in release 0.3.4 are approved** (2026-12-04): "They stand", to the
  five listed: what a batch file may not be given, `/v:off`, where the launch applies, that
  Warden's own start of a service is unchanged (an argument with `&` and no space is not
  quoted there; a fix needs a change in Warden and a restart), and the two wordings. With it
  nothing is marked proposed.
- **CPU limits come next, as `spec-0.4.0`** (2026-12-04): "Let's work on CPU limits next. They
  will become `spec-0.4.0`."
- **CPU time is measured and limited on Windows only in 0.4.0** (2026-12-04): "Windows only",
  to the session's first question, against a cgroup for each WSL process (exact, never probed
  here, better done once with containment inside WSL) and against summing `/proc` (misses a
  child that left its group or was not reaped). A WSL process's CPU time stays unmeasured and
  its `cpu` limits ignored, with a warning; the job's `limits.cpu` counts Windows processes
  only, and the spec is to say so.
- **In a process with slots, the process reports each unit's CPU time while it runs**
  (2026-12-04): "Let's go with process reports." Against the session's recommendation, which
  was to leave a unit's own `cpu` limit unenforced there in 0.4.0. As put to the owner: the
  `progress` line gains a `cpu` field, `drover.process.serve` sends each running unit's
  thread time every second or two, and Drover enforces the limit per unit; it does not cover
  a unit's children, and it holds only for a process that keeps one unit to one thread. Not
  taken: a limit on the copy as a whole. It is a new field, so the text becomes version 0.4.
- **A unit that ends having used more than its `cpu` limit is `error`** (2026-12-04): "Yes,
  error", as the session recommended: the result then depends on the CPU time used and not on
  when Drover looked.
- **What the session chose in building CPU limits, proposed until read** (2026-12-04):
  - The report is `{"progress": NAME, "cpu": SECONDS}`, which may leave `n` out; `serve` sends
    it once a second for each running unit when `slots` is above 1, and fills `cpu` in `done`.
    A unit may keep `unit.cpu` itself as it runs, for work done in children, and that is sent.
  - `drover.process` says `"v": "0.4"`; `node/drover.mjs` stays at `"0.3"`, since it has no
    slots. No job file has to say `"0.4"`.
  - Whether a process with slots reports is taken from its `v`. One that says an earlier
    version has its units' `cpu` limits not enforced, with a warning; one that says 0.4 and is
    silent is not found out.
  - For a process that runs one unit at a time, Drover's own measure is the unit's CPU time,
    and a `cpu` in its `done` is not used. Inside WSL what `done` says is recorded.
  - A unit's `cpu` in `result.json` is the sum over its tries, as `wall` is; the limit is for
    each try. A try that was not counted (its copy was ended for another unit) is not in it.
  - The same rule for the job as for a unit: a job that ends over `limits.cpu` between two
    readings is stopped with that reason, exit code 2.
  - The job's CPU time is that of every copy's tree, start-up included, also what a copy left
    running after it ended. Services are outside it, and so is Drover itself.
  - Drover looks again when a unit could first reach its limit if it used all its lanes (what
    is left, divided by `w`), at least every second and at most twenty times a second.
  - A copy is started suspended, put in a job object of its own with no limits, and resumed.
    Closing that job ends nothing, so a child a process leaves running lives as before.
  - A WSL process whose module reports its units' CPU time could have its limits enforced from
    those reports. That is not done: "Windows only" was taken to cover it.
  - Not built: Warden's default limits for a job that names none; the limit from history;
    any use of CPU time by Warden; `drover try` enforcing a CPU limit.
- **Those choices are approved; release 0.4.0** (2026-12-04): "Stand, tag 0.4.0". With it
  nothing is marked proposed.
- **A unit's children are counted, in a process with slots** (2026-12-04): the owner asked "Is
  it possible to track CPU time for children of units?", and to the three ways the session
  gave: "Go for options 2 and opt-in 3." Option 2: `unit.popen(...)` starts a child inside a
  job object of the unit's own, and its CPU time is reported with the thread's. Option 3, by
  a flag: `serve(..., children=True)` replaces `subprocess.Popen` while it serves and gives
  each child started on a unit's thread to that unit. Option 1, which worked already: the
  unit measures and keeps `unit.cpu` itself. Windows only; the Python module only, so the
  text stays 0.4. The session's choices, proposed until read: the names `unit.popen` and
  `children`; the unit's job object is closed when the unit is done, which ends nothing; it
  is the session's reading that this is a patch release, 0.4.1. Approved the same day, with
  the release: "Commit and tag".
- **A unit of several threads was ended late at its CPU limit; fixed, release 0.4.2**
  (2026-12-04). vitest-project's phase 402, the first use of CPU limits, found units ended "at" a limit
  of 1 s having used up to 2.9 s. The session found the cause (Drover looked when the limit
  could be reached on the unit's own lanes) and gave two ways: look more often as the limit
  nears, or only say in the message how much was used. The owner: "Yes, fix it", to the
  first, and then "Commit and tag 0.4.2". The session's choices, proposed until read: what is
  left is divided by the machine's logical processors, with the floor of 50 ms kept; the same
  for the job's CPU limit, which vitest-project had not reported; the message is unchanged; that it
  is a patch release. vitest-project's two wishes from the same message (a CPU limit set by the caller
  for one run; Drover echoing a passing process's output) are recorded in `cdr-summary.md`
  and not decided.
- **Draft 7 of the design is approved** (2026-12-04): "The draft is approved". Draft 7 is
  draft 6 brought up to the code and to the decisions of 2026-11-30 to 2026-12-04, with no new
  design; the owner had been told what to read first (design-server's "How to read this
  draft", its section 12c, then 4.3, 5a and 8.1). It is the first draft of the design to be
  approved. The session's reading of what the approval covers: the text as a true account of
  what is decided and built, and its wording. It does not decide the eight points of
  design-server section 12c, which the text itself lists as decided by nobody, nor the parts
  marked not built, which stay the design as draft 6 had it. Not covered, since it is not in
  the draft: the session's choices in release 0.4.2 (the entry above).
- **A command says which Warden is running; version 0.5 of the text** (2026-12-04). The
  session had found that Warden's state names no release, and that after the restart of the
  machine that morning a run of wsl-project's had started the Warden now up, from that
  checkout's copy, so that its release could not be told from here. The owner: "Let's update
  the spec to add the possibility to query Warden's spec version." To the question of its
  form (a command; a variable for processes; both; the pipe message itself): "A command
  (Recommended)". Built the same day: Warden says `release` and `spec` in its state;
  `python -m drover status` prints them, and `status --json` gives them for a script;
  specified in `spec/README.md`, "Which Warden is running". The session's choices, proposed
  until read:
  - that it is a new version of the text, 0.5, and so release 0.5.0, since the spec gains
    something to rely on; with it `drover.process` writes `"0.5"`, as it moved with 0.4;
  - the shape of the JSON: `warden` and `drover`, each with `release` and `spec`, and `state`,
    which is not specified; `warden` is `null` with none listening, and its two values are
    `null` for a Warden before 0.5.0;
  - exit code 0 when a Warden answered and 3 when none listens, and that the command starts
    no Warden;
  - a run under an older Warden warns, in one line and in the record, and runs: it does not
    refuse and does not replace the Warden;
  - a Warden newer than Drover is not spoken of;
  - `warden.VERSION` and `warden.SPEC` are constants of their own, held equal to Drover's by
    a test, since neither package imports the other;
  - Warden's release is also in its first log line and in what a second start prints.
  Released and put to use the same day: "Commit, tag, restart Warden." The Warden of a
  release before 0.5.0 (process 21212, no jobs) was stopped and one of release 0.5.0 started
  from this checkout (process 21324).
- **The session's choices in releases 0.4.2 and 0.5.0 are approved; the per-checkout
  resource will be 0.6.0** (2026-12-04): "Your propositions are approved. The per-checkout
  tree resources will be 0.6.0 when we get to that." The message came while the session was
  answering vitest-project's request for a resource of one checkout (`cdr-summary.md`, "Found by a
  port"), after it had told the owner that its choices in 0.4.2 and 0.5.0 were proposed
  until read. The session's reading: those choices stand, and with them nothing is marked
  proposed; the per-checkout resource is release 0.6.0, version 0.6 of the text, and is not
  to be built now. Whether the approval also covers the session's recommendation for its
  form (`mode` on a tree need, with the fix of the shared need in a header that is held as a
  place) is not certain, since the owner may not have seen it when writing: asked again
  before it is built.
- **A job that only waits is ended after a limit, as designed** (2026-12-04). The first of
  the eight open points of draft 7 (design-server section 12c), put with four options: as
  designed (section 4.7); a warning only; a limit with no field in the job file; leave it.
  The owner: "Yes, as designed". So: a clock that runs while the job has no grant open and
  that a used `go` sets back; past the limit Drover says what it waited for and who held it
  and exits with a code of its own; the limit is `limits.wait` in the job file and 30
  minutes otherwise. Said to the owner with the question: this puts a limit, in effect, on
  a block that waits, which was approved as waiting "with no limit of time" (2026-12-04):
  the block's own job is ended at its wait limit and the others' starts are no longer
  frozen. Not built. Not decided, and to be asked before it is built:
  - whether the session's addition is wanted, a line about a minute into a wait that says
    what the job waits for: the answer's words are the first option's, and the session
    reads it as that option alone;
  - which version of the text `limits.wait` comes in, since 0.6.0 is named for the resource
    of one checkout;
  - whether the clock also covers the wait for `welcome` (open point 6).
  Read in the code that day: Warden tells a Drover what it waits for and who holds it only
  before `welcome` (the `waiting` message, for a header's needs and for services); for a
  unit that waits after it, Drover is told nothing, so "who held it" needs a change in
  Warden and a restart.
- **The cycle check is to be built** (2026-12-04). The second open point of draft 7, put
  with three options: leave it unbuilt, with the wait limit as the remedy (the session's
  recommendation); build it as designed, after the wait limit; drop it from the design.
  The owner: "Build it". Against the session's recommendation. So the design of section 5
  stands and is to be built: Drover says `stuck` and `unstuck`, Warden keeps the graph of
  the holders that have said so, and the request that closes a cycle is refused at once,
  naming the holders and resources. The session's reading: after the wait limit, as the
  option said, and not a word to begin building now. Not built.
- **A unit wider than its job's block is refused at the offer** (2026-12-04). The third
  open point of draft 7, put with three options: refuse the unit at the offer, as the
  budget case is refused (the session's recommendation); refuse the run before it starts;
  leave it to the wait limit. The owner: "Yes, refuse it". So Warden answers the offer with
  a `no` that names the unit's weight and the job's width; the unit is not run, the rest of
  the job runs, and the job fails. A change in Warden, so it needs a restart. Not built.
- **A stop is lifted while another need is held for a job's whole run** (2026-12-04). The
  fourth open point of draft 7, put with three options: bring the code to the text (the
  session's recommendation); bring the text to the code; lift the stop only after the hold
  has lasted some time. The owner: "Yes, lift it". So a holder for a job's or a process's
  life counts as not ending soon, and a stop of the second kind is lifted while it holds,
  as design-server section 5 says; a scenario in the simulator is to assert it. A change in
  `dispatch.py`, so Warden needs a restart. Not built.
- **Warden tells every running Drover of a changed budget** (2026-12-04). The fifth open
  point of draft 7, put with two options: tell them (the session's recommendation, as the
  cheap one and the least pressing of the eight); leave it as a known limit. The owner:
  "Yes, tell them". So on a reload that changes the budget Warden sends the new figure to
  every welcomed job, and Drover uses it from then on; a job with a block keeps its block.
  A message more in the pipe protocol, nothing in the spec's text. Not built. Noticed
  beside it and not verified by a run, to be put as a point of its own: a unit offered
  after the budget was lowered below its weight is refused and not run, where one already
  on offer waits.
- **The wait limit covers a job's wait for its `welcome`** (2026-12-04). The sixth open
  point of draft 7. The session said that most of the point was decided on 2026-11-29 ("Yes,
  wait it out") and only not built: Drover pings every 5 s, says so after 10 s without an
  answer, ends its job after 5 minutes of silence, and never blocks on what it sends; it
  takes that as decided and waiting to be built, and the owner did not say otherwise. What
  was left was a Warden that answers and sends no `welcome`, put with three options: the
  wait clock covers it (the session's recommendation); no limit there; a limit of its own.
  The owner: "Yes, cover it". So the wait clock starts at `hello`, and the wait for
  `welcome` counts like any other wait with no grant open. This settles the third of the
  details left open under the wait limit. Not built.
- **Warden's sends leave its dispatch thread; its file work stays on it** (2026-12-04). The
  seventh open point of draft 7, put with three options: the sends only (the session's
  recommendation); both, as designed; leave it. The owner: "Yes, sends only". So each
  connection gets a queue and a sending thread, with the rule of section 8.1 for a client
  that does not read: shown as "not reading" after 60 s, its connection closed after 60 s
  more. The log, a job's temporary folder, the renaming aside and the reading of settings
  stay on the loop, as a known limit; the reason given was that a log written by a queue
  can lose its last lines before a crash. This goes against the text of section 8.1 for the
  file work ("served by a thread that does no file work"), which is to be changed to say
  so. Not built.
- **A Drover that hangs with its connection whole is ended, by its own watchdog and by
  Warden** (2026-12-04). The eighth and last open point of draft 7, put with four options:
  both (the session's recommendation); the watchdog only, as designed; Warden shows it and
  ends nothing; leave it. The owner: "Yes, both". So Drover gets the watchdog of section
  8.2, which ends the process outright if the path that ends a job takes more than a few
  seconds; and Warden ends a Drover that has not pinged for 5 minutes, a setting, first
  saying so in `status` and in the log. The second is new design and widens what Warden
  may end: until now a Drover whose connection has closed ("Yes, after a grace",
  2026-11-29), now also one whose connection is whole. Said with the question: a Drover
  stopped in a debugger looks the same. It leans on the pings of section 8.1 being sent
  from Drover's main loop. Not built.
- **A line early in a wait says what the job waits for** (2026-12-04). The first of the
  details left open under the wait limit, the session's addition to the design. The owner:
  "Yes, add it". As put: about a minute into a wait with no grant open, Drover prints one
  line saying what the job waits for and, where Warden tells it, who holds it; once for
  each wait, and again only when what the job waits for changes; nothing is ended. Before
  `welcome` Drover already prints Warden's `waiting` message at once. The minute is the
  session's guess. Not built.
- **Release 0.6.0 stays the resource of one checkout; the wait limit is 0.7.0**
  (2026-12-04). Put with three options: this one (the session's recommendation); both
  fields in 0.6.0; the wait limit as 0.6.0 and the checkout resource as 0.7.0, which would
  have reversed the owner's word of that day. The owner: "Yes, 0.6 then 0.7". So version
  0.6 of the text adds `mode` on a tree need and version 0.7 adds `limits.wait`; the
  checkout resource is built first, once the owner has confirmed its form. Said with the
  question and not answered: the decisions that add nothing to the text (points 3, 4, 5, 7
  and 8 of section 12c) can go out as patches, and points 3, 4 and 5 could be a 0.5.1.
- **A unit above a budget that was lowered during its job's run waits** (2026-12-04). Found
  beside point 5 of section 12c, read in the code and not run: a unit offered after a
  reload lowered the budget below its weight is refused and not run, where one already on
  offer waits, so a job that was fitting when it started can fail by the owner's reload.
  Put with three options: it waits (the session's recommendation); keep refusing, as
  designed; a reload warns. The owner: "Yes, it waits". So Warden refuses a unit by the
  largest budget in force since its job's `welcome`: above that it is refused as now;
  within it and above the budget of the moment, it waits like one already on offer. This
  changes the rule of design-server 4.2. Not built.
- **Release 0.5.1: the four small decisions built** (2026-12-04). To "What should be built
  first?", with three options (a patch 0.5.1 of the pieces that add nothing to the text;
  0.6.0 first; stop for the day), the owner: "Patch 0.5.1". While it was built: "After 0.5.1
  is done, inform other sessions, then update `CLAUDE.md` so that we can continue this work
  in a new session. Then stop." The session's reading: the release is to be committed and
  tagged `spec-0.5.1` and both project sessions told; the Warden on this machine is not
  restarted, since that was not said, so it stays release 0.5.0 until the owner says. Built:
  a unit wider than its job's block is refused at the offer; a stop is lifted while another
  need is held for a job's whole run; every welcomed job is told of a changed budget; a
  unit above a budget lowered under its job waits. The session's choices, proposed until
  read:
  - **no lanes are kept for a unit that could not start with every lane free** (its weight
    above the budget and the overdraft together). Not asked. Without it a unit that waits
    for a budget to come back had lanes kept for it for 30 s in every minute, with only
    short units let through; that was so before, for a unit on offer when the budget was
    lowered. A unit up to 2 lanes above the lowered budget still starts on the overdraft
    when every lane is free, as before;
  - the message is `{"t":"budget","n":N}`, the form design-protocol had for it; it is sent
    on a reload that changes the budget, to every welcomed and connected job but one of
    fixed width; Drover says one line when its figure changes, and the record's `width` is
    then the last figure;
  - a job waiting for its `welcome` when the budget changes is not told: it gets the figure
    with its `welcome`;
  - the refusal's words: "weight 3 is above the job's width of 2"; and for the budget the
    figure named is the largest since the job began;
  - `Hold`, what stands for a job's hold of a resource, moved from the server into
    `dispatch.py` so that the simulator can make one; the simulator's `Job` got `holds`;
  - that this is a patch, 0.5.1, with the text at 0.5: nothing a job file or a process may
    rely on was added; the table "What works" got three rows.
  Tests: two scenarios in the simulator (27), both seen to fail on the dispatcher of 0.5.0;
  four tests of Warden's (124 in all).
- **The session's choices in release 0.5.1 stand** (2026-12-04, a new session). Put as one
  question with the list: the choices of the entry above (no lanes kept for a unit that
  could not start with every lane free; the `budget` message and who gets it; the
  refusal's words; `Hold` in `dispatch.py`; that it is a patch) and three readings (that
  "Build it" for the cycle check meant after the wait limit; that the silent-Warden design
  needed no new word; that "After 0.5.1 is done, inform other sessions" meant commit and
  tag, with no restart of Warden). The owner: "They stand". Nothing is now marked
  proposed. The Warden on this machine is still release 0.5.0: a job of vitest-project's was
  running under it when this was asked.
- **The resource of one checkout is `mode` on a tree need** (2026-12-04). Put with two
  options: `{"tree": ".", "mode": "shared"}` in the header's `needs`, the default staying
  exclusive, with the fix of the header's named `shared` need (the session's
  recommendation); or a declared resource of scope `tree`, which units could ask for too
  and which nobody has asked for. The owner: "Mode on tree need". Said with the question,
  as what the session would build, and not objected to: a job waiting for the tree
  exclusively keeps later shared jobs waiting; under `--alone` a shared need is held
  exclusively, with a line saying so; a unit asking for a place in a name its own job
  holds shared is refused by the checker; under an older Warden `mode` is ignored and the
  hold is exclusive, with a warning; it is version 0.6 of the text. These are the
  session's choices, proposed until the owner says otherwise.
- **Release 0.6.0** (2026-12-04). The owner, after the account of what was built:
  "Commit and tag 0.6.0". Read as the word for the commit and the tag, and for telling both
  project sessions as with every release; not as approval of the session's choices, and
  not as the word to restart Warden, which stays release 0.5.0. Built: `mode` on a tree
  request, version 0.6 of the text; a job's need held shared or as a place by Warden, at
  its `welcome` (`server.py`, not `dispatch.py`); `mode` sent in `hello`. The session's
  choices, proposed until read: the four of the entry above; that a unit on offer that
  needs a place also keeps new shared jobs waiting, not only a waiting job; that a job
  waiting behind a waiting writer is told of no holder; that the checker's refusal
  covers scopes `project` and `machine` only; that no scenario was added to the
  simulator, the change being outside the dispatcher. Tests: three of Warden's, two seen
  to fail on the Warden of 0.5.1, and the checker's (127 in all); the simulator's 27
  pass. One CPU-time test failed once on a rounding and passed after; not touched.
- **The session's choices in release 0.6.0 stand** (2026-12-04). Put as one question with
  the list: a run alone holds a shared request exclusively and says so; the checker
  refuses a place in what the job holds shared, for scopes `project` and `machine` only;
  Drover warns under a Warden before 0.6.0; a unit on offer that needs a place also stops
  new shared jobs; a reader waiting behind a waiting writer is told of no holder; no
  scenario was added to the simulator. The owner: "They stand". Before it, at the owner's
  word ("Tell two other sessions that they should stop and inform you, so that you can
  restart Warden. I will resume other sessions manually then"), both project sessions
  stopped and said so, and Warden was restarted as release 0.6.0 (process 24452).
- **The wait limit applies to a run with `--alone` too** (2026-12-04). The one point the
  decisions on the wait limit did not cover, put with two options: alone too (the session's
  recommendation: a job file means the same either way); under Warden only. The owner:
  "Yes, alone too". Said with the question, as what the session would build for release
  0.7.0, and not objected to: `limits.wait` in seconds, 1800 otherwise, version 0.7 of the
  text; the clock from `hello`, set back by a used `go`; the line about 60 s into a wait;
  Warden sends the designed `waiting` message to a welcomed job; the exit code is 4; no
  option on the command line; the clock does not yet stop for a silent Warden or a paused
  holder, neither being built. These are the session's choices, proposed until read.
- **`"wait": null` is no wait limit; the default stays 30 minutes** (2026-12-04). While
  release 0.7.0 was built vitest-project sent a finding at the owner's word: its `mutate` holds the
  checkout exclusively for hours, so a reader behind it, and a short `regen` behind a long
  reader, would be ended at the default though nothing is wrong. The owner had the question
  sent back to vitest-project ("Send the vitest-project question"), with three treatments: as built, with a
  larger `limits.wait` named by the job; a value for no limit; a clock that stands still
  while the holder is running units. vitest-project: under the first it would name 12 hours in
  every job file, a guess at other jobs' lengths; it prefers the third, counting a holder
  as working only while its units use CPU, or the second. The session's recommendation,
  changed by that answer: `null`, the default kept, the third recorded as a candidate. The
  owner: "With null". The standing-still clock is not decided and not built; vitest-project's
  account of it is in `topics/cdr-summary.md`.
- **Release 0.7.0** (2026-12-04). The owner: "Commit and tag 0.7.0". Read as for 0.6.0: the
  commit, the tag and telling both project sessions; not approval of the session's
  choices, and not the word to restart Warden, which stays release 0.6.0. Built: the wait
  clock in Drover, under Warden and alone; `limits.wait`, 1800 s otherwise, `null` for no
  limit, version 0.7 of the text; the line about 60 s into a wait; exit code 4; Warden's
  `waiting` message to a welcomed job. The session's choices, proposed until read: the exit
  code 4 and the last line `WAITED: the job was ended at its wait limit`; the clock goes by
  "no unit of the job running", which under Warden is "no grant open"; with nothing on
  offer Drover says the job waits for "its own processes, with no unit ready to start";
  no option on the command line; no scenario in the simulator, the clock being Drover's;
  the clock does not stand still for a silent Warden or a paused holder, neither being
  built. Tests: two of Warden's, one of a run alone, the checker's (130 in all). An older
  CPU-time test fails now and then on a rounding of 0.001 s; told to the owner, not touched.
  Before the commit one full run failed once in a services test
  (`test_an_idle_service_is_ended_early_for_a_job_that_declares_it_differently`: a job
  ended with code 2, not 4); the message was not kept, and it did not recur in seven runs
  of the services tests or in the next full run, which passed whole. Cause not known.
- **The session's choices in release 0.7.0 stand** (2026-12-04). Put as one question with
  the list of the entry above. The owner: "They stand". Nothing is now marked proposed.
- **The rounding flake's fix is a commit with no release** (2026-12-04). The cause was
  checked as CLAUDE.md gave it: four figures each rounded to three places, so the units'
  sum can pass the job's by 0.001, and `1.359 + 0.001` is less than `1.36` in floats. The
  test's tolerance is now 0.002. Put with two options: a plain commit (the session's
  recommendation); release 0.7.1. The owner: "Commit, no release". Commit `492465c`.
- **The pings and the silent Warden are next** (2026-12-04). Put with the five pieces left
  of the owner's order, the session recommending this one. The owner: "Yes, the pings".
  Read as the word to build it; not as a commit, a release number or a tag. Built, not
  committed: Drover pings every 5 s from its main loop, says so after 10 s without a word
  from Warden, ends its job with exit code 3 after 5 minutes of silence, sends through a
  queue and a thread of its own, holds its wait clock while Warden is silent, and after a
  gap of more than 2 s in its own clock begins its count of the silence and of a start's
  120 s anew. Warden is not changed, and needs no restart. The session's choices,
  proposed until read: any message of Warden's counts as its answer, not a `pong` only;
  the exit code is 3 and the last line is the `BROKEN` one of a lost Warden, with the
  reason in `stopped`; the 5 minutes are a constant in `drover/run.py`, where the design
  says "a setting"; what is still queued when a job ends is given 2 s to be written; the
  ping's keys are `p1`, `p2` and so on; the wordings of the two lines Drover prints; and
  no word of this in `spec/`, which waits for the release. Tests: six new, against a
  stand-in Warden that stops reading (136 in all, one full run passed).
- **The session's choices in the pings stand** (2026-12-04). Put as one question with the
  list of the entry above, and beside it the option of making the 5 minutes a setting. The
  owner: "They stand". So the 5 minutes stay a constant in `drover/run.py`. Nothing is now
  marked proposed. Not covered by that word: the commit, the release number and the tag.
- **Release 0.7.1** (2026-12-04). Put with two options: a release, 0.7.1 (the session's
  recommendation, since the projects pin tags and the change adds no field to the text); a
  plain commit. The owner: "Commit and tag 0.7.1". Read as for 0.7.0: the commit, the tag
  and telling both project sessions; not the word to restart Warden, which stays release
  0.6.0 and needs none for this. The release is the pings and the silent Warden, as the
  two entries above have them; version 0.7 of the text is unchanged but for a row in "What
  works". `warden.VERSION` says 0.7.1 too, though nothing of Warden's changed.
- **The small stale texts are next** (2026-12-04). Put with the four pieces left, the
  session recommending Warden's sends. The owner: "Stale texts". Corrected, not committed:
  the module docstrings of `drover/__main__.py`, `run.py` and `__init__.py` and two places
  in `python/README.md`, which spoke of a runner with no Warden; the status line of
  `spec/README.md`, which called section 6b and the C27 sentence not yet approved; the
  warning in `run.py` that cited "What works at 0.3". Found beside them and corrected too:
  the root `README.md` cited "What works at 0.4"; the docstring of `run.py` said "no CPU
  limits"; the docstring of `__main__.py` lacked exit code 4 and `status --json`. The
  wordings are the session's. `CLAUDE.md` now has wsl-project's pin as `spec-0.6.0`, by
  that session's message of the same day, not checked here.
- **Every run of the tests keeps its full output** (2026-12-04). Said by the owner in the
  middle of the work on Warden's sends, after a full run failed once in a ninja build test
  and the session had kept only the last lines: "Let's ensure we won't run builds without
  keeping the full output. It can waste quite a bit of time." Read as a rule for every run
  of the tests in this repository, the build tests among them: both streams go to a file,
  one for each run. It is in `CLAUDE.md`, under "Tests".
- **Warden's sends are next** (2026-12-04). Put with the three pieces left, the session
  recommending this one. The owner: "Warden's sends". Read as the word to build it; not as
  a commit, a release number or a restart of Warden. Built as decided ("Yes, sends only"),
  not committed: each connection has a queue and a writing thread; a client that does not
  read is shown after 60 s and its connection closed after 60 s more; the file work stays
  on the loop, and section 8.1 now says so. The session's choices, proposed until read:
  "not reading" is measured as a write that has stood still, which happens when the pipe
  is full, and not as any 60 s without a read; when it closes such a connection Warden
  treats the job as one that lost its connection at once, without waiting for its reader
  to see the end; a message is turned into JSON on the loop, so that a fault there is
  still pinned on its job; a stopping Warden gives what is queued 2 s to be written;
  `status` shows `not reading for N s` under the job, and the state has `not_reading`; the
  log has a line when a client reads again; the 60 s are counted by the plain clock, since
  Warden's clocks that leave out a gap are not built; the two figures are constants in
  `server.py`, not settings. Tests: two new (138 in all), the first shown to fail on the
  old Warden; the simulator's 27 pass. Of four full runs two passed whole and two failed
  once each in other tests, under load from three jobs of the projects: a ninja build test
  whose message was not kept, and
  `test_the_job_s_cpu_limit_is_reached_near_it_by_a_wide_unit` (3.031 s where less than
  3.0 was asked; a run alone, which Warden's code does not touch). Neither was changed.
- **The session's choices in Warden's sends stand** (2026-12-04). Put as one question with
  the list of the entry above, and beside it the option of fixing the two flaky tests
  first. The owner: "They stand". Read as approval of the choices, and of going on without
  fixing those two tests first; not as the commit, the release number or the restart of
  Warden. Nothing is now marked proposed.
- **Release 0.7.2** (2026-12-04). Put with two options: a release, 0.7.2 (the session's
  recommendation); a plain commit. The owner: "Commit and tag 0.7.2". Read as for 0.7.1:
  the commit, the tag and telling both project sessions; not the word to restart Warden,
  which stays release 0.6.0 and has none of this until it is restarted. The release is
  Warden's sends, as the two entries above have them; version 0.7 of the text is unchanged
  but for a row in "What works".
  The full run before the commit failed in two tests, with the projects' jobs filling 12
  of 12 lanes: the CPU-limit test named above (3.125 s), and
  `Fixed.test_a_job_of_fixed_width_keeps_to_it_and_the_other_job_gets_the_rest`. The
  second was run twelve times each on the Warden from before the change and on the new
  one, in turn: it failed 4 times on the old and never on the new, so it is a race in the
  test (which job's `hello` comes first) and not the change. The session committed and
  tagged on that reading, and said so to the owner. Neither test was changed. (These
  lines missed the release commit by a slip of the session's and were added after it.)
- **Warden restarted as release 0.7.2** (2026-12-04). Put after the release, with wsl-project's
  word that a job of its own was running. The owner: "Yes, restart". Both project sessions
  were asked to start nothing new and to say when their jobs were over; both answered that
  they held, and then that their jobs had ended. `status` showed no jobs; `warden --stop`,
  then `warden --background` from this checkout: process 22316, budget 12, release 0.7.2.
  Both sessions were told. While it waited, wsl-project's job was ended at its wait limit
  with no lane given it (`topics/cdr-summary.md`, "Found by a port"); told to the owner,
  not decided.
- **The default wait limit leaves out a wait that is only for lanes** (2026-12-04). Put after
  wsl-project's job was ended at 30 minutes behind two long units of vitest-project that held all 12
  lanes, with four options: the default applies only to a wait for something other than
  lanes, and a `limits.wait` the job file names still covers every wait (the session's
  recommendation); leave it, and have projects set `limits.wait`; vitest-project's candidate, a clock
  that stands still while the holder's running units use CPU; a longer default. The owner:
  "Let's go for option 1." **This narrows the decision of release 0.7.0** ("Yes, as
  designed"), under which the 30 minutes covered every wait; said with the question, and
  that a block of lanes that waits is then no longer ended at 30 minutes by default. Said
  too: a holder that hangs with no wall limit keeps a job that waits for its lanes waiting
  until someone looks; no field is added, so it would be a patch, 0.7.3. The release, its
  number and the commit are not in the owner's answer.
  Built the same day, in Drover only (`run.py`, `_waiting`), with three tests; not
  committed, in no release. The session's choices, proposed until the owner has read them:
  - the time waited for lanes alone is left out of the count and the rest still counts, so
    a job that waits 20 minutes for a resource and then for lanes is not ended, and is
    ended 10 minutes after it waits for the resource again; the count is not set back;
  - "for lanes alone" is what Warden's `waiting` message says (`"for": "lanes"`): the short
    time before that message arrives counts, and so does a wait with no unit ready, the
    wait for `welcome`, and any wait under a Warden before release 0.7.0, which says
    nothing;
  - the early line then says "the default wait limit leaves this wait out", and the line
    at the limit names the seconds that were left out;
  - the texts (`spec/job-file.md` section 5, the row in "What works", design-server 4.7 and
    4.8) say "not yet in a release".
  Not checked: that a block of lanes that waits is told `lanes` by Warden.
- **The session's choices in the default wait limit stand** (2026-12-04). Put as one
  question with the four choices of the entry above. The owner: "They stand". Read as
  approval of the choices; not as the commit or a release. Nothing is now marked proposed.
  Checked afterwards, with a fourth test: a block of lanes that waits is told `lanes` by
  Warden, so the default leaves its wait out too, as the owner was told it would.
- **Release 0.7.3** (2026-12-04). Put with two options: a release, 0.7.3 (the session's
  recommendation, since a project gets the change only by moving its pin); a plain commit.
  The owner: "Commit and tag 0.7.3". Read as before: the commit, the tag and telling both
  project sessions; not a restart of Warden. The release is the default wait limit of the
  two entries above, in Drover only; version 0.7 of the text is unchanged but for one
  sentence in job-file.md section 5 and the row in "What works". The Warden that runs stays
  release 0.7.2 and needs nothing of this; a run of this Drover under it says that Warden
  is the older release, which is only a warning.
- **The watchdog comes before the cycle check** (2026-12-04, a new session). The question
  left from the session before, put with the two pieces left of the owner's order, the
  session recommending the watchdog as the smaller one that closes what release 0.7.3 left
  open. The owner: "Watchdog first". Read as the word to build both halves of the decision
  "Yes, both" of that day; not as a commit, a release number, a tag or a restart of Warden.
  Built, not committed, in no release:
  - **In Drover** (`run.py`, `Watchdog`): a thread that stands over the path that ends a
    job. A step that takes more than 15 s has it say so on standard error and end the
    process, and with it what the job started.
  - **In Warden** (`server.py`, `_silence`): a Drover that has pinged and then sends
    nothing, its connection whole, is shown after 60 s in the log and in `status`, and
    after 5 minutes its process is ended with exit code 3. The 5 minutes are `silence` in
    the settings file, as the decision said ("a setting"). The Warden that runs is release
    0.7.2 and has none of this until it is stopped and started.
  The session's choices, proposed until the owner has read them:
  - Drover's watchdog gives each step 15 s, where the design says "a few seconds": ending
    each process, reading the CPU time, closing builds and locks, each service of a run
    alone (25 s), taking leave of Warden, writing the result, and a refusal before the job
    began. The cost of ending a slow but sound run is its result; the gain of 5 s over 15
    is small;
  - its exit code is the one the job was heading for (3 for a lost Warden, 4 for the wait
    limit, otherwise 2), and no result is written;
  - the job's folders are now removed after the result is written, not before, so that a
    removal that stands still (60 s; 45 s inside WSL) ends the process with the job's own
    exit code and costs only the folder;
  - the watchdog counts by its own looks, a look for a second at most, so a machine that
    slept is not taken for a hang;
  - it watches the ending only, as the decision has it, not the main loop: a Drover whose
    main loop hangs is Warden's to end;
  - in Warden, whatever a job sends counts as a sign of life, not a ping only;
  - a Drover that has never pinged is not judged, so that one before release 0.7.1, which
    sends no ping, is never ended for it. What follows: a Drover that hangs before its
    first ping, 5 s into its run, is not caught;
  - the setting is named `silence`, takes 30 s or more, or `null` for never, and is 300 in
    a file that does not name it, so the owner's file needs no change; a trial takes
    `--silence SECONDS`;
  - it is shown at 60 s (`SILENCE_SHOWN`), or at half the setting if that is less; the
    state has `silent`, and `ends_in` for it;
  - a gap of more than 5 s between two of Warden's looks at its clock is left out of every
    job's silence. Without it a machine that slept for 5 minutes would have had every job
    ended as it woke. This is the first of "Warden's clocks that leave out a gap", for
    this one clock only;
  - nothing in `spec/`, which waits for the release, as with the pings.
  Said to the owner with the account: a Drover whose own output is not read for 5 minutes
  is ended too, since it prints from its main loop; and a Drover stopped in a debugger, as
  said with the decision.
  Tests: three of Drover's (one ends a real Drover whose ending hangs, and sees its unit go
  with it), five of Warden's against a stand-in that pings and falls silent, and the
  settings' (150 in all; one full run passed, with a job of vitest-project's on 6 of 12 lanes). The
  simulator's 27 pass; nothing in the dispatcher changed.
- **The session's choices in the watchdog stand** (2026-12-04). Put as one question with
  the ten choices of the entry above, and beside them the two things a hang is taken for (a
  Drover whose output is not read for 5 minutes, and one stopped in a debugger). The owner:
  "They stand". Read as approval of the choices; not as the commit, a release, telling the
  project sessions or a restart of Warden. Nothing is now marked proposed.
- **Release 0.7.4** (2026-12-04). Put with two options: a release, 0.7.4 (the session's
  recommendation, since a project gets Drover's half only by moving its pin); a plain
  commit. The owner: "Commit and tag 0.7.4". Read as before: the commit, the tag and
  telling both project sessions; not a restart of Warden. The release is the watchdog of
  the two entries above, in Drover and in Warden; version 0.7 of the text is unchanged but
  for a row in "What works". The Warden that runs stays release 0.7.2 and lacks its half,
  the end of a Drover that pinged and sends nothing, until it is stopped and started, which
  the owner has not asked for; Drover's half works under any Warden.
- **Warden restarted as release 0.7.4** (2026-12-04). Put after the release: whether Warden
  is to be restarted so that it has its half of the watchdog. The owner: "Yes, restart".
  Both project sessions were asked to stop and said so (vitest-project after its job J-11 had ended;
  wsl-project after its agent in `wsl-project-pf3` had paused); `status` showed zero jobs;
  then `--stop` and `--background` from this checkout. Warden is process 37928, release
  0.7.4, budget 12, and ends a Drover that pinged and sends nothing after 300 s: the
  settings file does not name `silence` and was not changed. The owner resumes the two
  sessions by hand.
- **The cycle check is next, as version 0.8** (2026-12-04). Put after the watchdog, with
  what weighs on the number: `stuck` and `unstuck` are between Drover and Warden and add no
  field to the job file or to Droverish, so by the rules a patch would do; the session
  leaned to 0.8 only if a field were added. The owner: "Yes, as 0.8". Read as the word to
  build it, and that its release is to be version 0.8 of the text, release 0.8.0; not as a
  commit, a tag or a restart of Warden. Built, not committed, in no release:
  - **Drover** says `stuck` when for a second nothing of its job has run and nothing of it
    could start but by the grant of a unit on offer, and `unstuck` when that is over;
  - **Warden** (`dispatch.py`, `cycle`; `server.py`, `_cycle`) looks after every dispatch
    for jobs that are stuck and whose every unit on offer waits for what the others hold
    for their whole run, and refuses the units of the job whose `stuck` came last, with
    `no`, `why: cycle` and one line for each job of the cycle. Those units are not run; the
    job ends with exit code 1, and what it held is free for the others.
  The session's choices, proposed until the owner has read them:
  - the graph is of jobs only, and `stuck` names no process: nothing but a header's `needs`
    is held across waits in what is built;
  - `stuck` does not mean "everything left waits on a resource", as the design words it,
    but "nothing runs, and nothing can start but by a grant": what the units wait for is
    Warden's to know, and it then needs no account of the window or of `after`;
  - the second is 1 s (`STUCK_AFTER`), so that a job between two units says nothing;
  - the job refused is the one whose `stuck` came last, as "the request that closes a
    cycle"; every unit it has on offer is refused, not one, since the cycle is only broken
    when that job ends and gives up what it holds;
  - a job that only waits behind a cycle is not refused;
  - a resource with several places is shut only when the jobs of the cycle alone fill it,
    as designed; stops are not looked at;
  - Warden looks after every dispatch, four times a second, not only when a `stuck`
    arrives;
  - not built with it: `wanted` and its 30 s (no use while only header needs are held);
    and the other half of design-protocol's rule 12, by which a unit that waits for a
    resource would not take up its copy's room;
  - the state Warden reports has `stuck` for each job; `status` does not print it;
  - nothing in `spec/` yet, which waits for the release.
  To settle at the release: what version 0.8 of the text is to say, since no field is
  added. The session's proposal: a paragraph in `spec/job-file.md` section 6 and a row in
  "What works", on a unit that is not run because its job closed a cycle.
  Tests: three scenarios in the simulator (30), two of them seen to fail on the dispatcher
  of release 0.7.4; two of Warden's with real jobs (152 in all; one full run passed).
- **The session's choices in the cycle check stand** (2026-12-04). Put as one question
  with the nine choices of the entry above. The owner: "They stand". Read as approval of
  the choices; not as the commit, a release, what version 0.8 of the text is to say,
  telling the project sessions or a restart of Warden. Nothing is now marked proposed.
- **Version 0.8 of the text is a paragraph and a row** (2026-12-04). Put with two options,
  since the cycle check adds no field: a paragraph in `spec/job-file.md` section 6 and a
  row in "What works" (the session's recommendation, given the owner's "as 0.8"); or
  release 0.7.5 after all, which follows the written rule for versions more closely. The
  owner: "Yes, paragraph and row". So version 0.8 adds no field, and no job file or process
  has to say "0.8"; `drover.process` writes 0.8 as it writes each new version. Written,
  with the version in the packages and their tests, and not committed: the commit and the
  tag wait for the owner's word.
- **Release 0.8.0** (2026-12-04). The owner, after the account of the text: "Commit and
  tag 0.8.0". Read as before: the commit, the tag and telling both project sessions; not a
  restart of Warden. The release is the cycle check of the entries above, in Drover and in
  Warden, and version 0.8 of the text: a paragraph in `spec/job-file.md` section 6 and a
  row in "What works", no field. Said to the owner with the question, as the session's
  wording: "about a second after the last of them has come to a stand". The Warden that
  runs stays release 0.7.4 and lacks its half, so no cycle is found on this machine until
  it is stopped and started, which the owner has not asked for; a Drover of 0.8.0 under it
  says `stuck` to a Warden that ignores it, and prints that Warden is the older release.
- **Warden restarted as release 0.8.0** (2026-12-04). Put after the release: whether Warden
  is to be restarted so that it has the cycle check. The owner: "Yes, restart". Both
  project sessions were asked to stop and said so; `status` showed zero jobs; then `--stop`
  and `--background` from this checkout, at 17:16. Warden is process 38052, release 0.8.0,
  budget 12, with the settings file unchanged. The owner resumes the two sessions by hand.
  With this the owner's order of 2026-12-04 is built, released and running to its end.
- **The tests that fail under load** (2026-12-04, late). Put on resuming, as the session's
  recommendation among what is open: the three tests that fail now and then under load.
  The owner: "Yes, the flaky tests". Read as: fix them in this repository's tests; no
  release, no commit until the owner says so. What was done, not committed:
  - `Fixed.test_a_job_of_fixed_width_keeps_to_it_and_the_other_job_gets_the_rest`: the job
    of fixed width is now under Warden before the other job begins. 20 runs of 20 passed.
  - The job's CPU limit by a wide unit: the cause was not the margin alone. Drover ended a
    tree with `taskkill`, which takes about a quarter of a second to start with every lane
    in use, and the tree used CPU time meanwhile. **The session's own choice, not asked
    first, and proposed until the owner has read it:** Drover now ends the copy's job
    object first (`cpu.py`, `Meter.end`; `run.py`, `_end`), at a unit's limit and at the
    job's end, and `taskkill` after as before. A change in `python/drover/`, so no restart.
    With 12 of 12 lanes in use the job's figure went from 3.3 to 4.4 s to 2.0 to 2.4 s, for
    a limit of 2 s and eight processes. Also the session's: both tests now use eight
    processes, not four, and a bound of 3.5 s, not 3 s (the unit's test is renamed
    `..._on_eight_processors_...`); with the deadline of before release 0.4.2 they give
    5.7 and 6.8 s and fail.
  - The ninja build test: not found. Class `Builds` passed six runs of six, as it had
    before; nothing was changed for it, and its failure of that day stays unexplained.
  - The full suite afterwards, the projects' jobs on 9 to 14 lanes: 152 tests, OK.
- **Ending a copy's job object before `taskkill` stands** (2026-12-04, late). Put with the
  account above, with the other option of keeping Drover as it was and loosening the tests
  alone. The owner: "It stands". Read as covering the change in Drover and the reshaped
  CPU tests listed with it as the session's; not a commit and not a release.
- **Committed, with no release** (2026-12-04, late). Put after "It stands": a commit with
  no release (the session's recommendation), or release 0.8.1. The owner: "Commit, no
  release". So the packages still say 0.8.0, no tag is made and the project sessions are
  not told; they get the change when they next move their pin.
- **The unclosed pipes** (2026-12-04, night). Put on resuming, with a width that follows
  the lanes for vitest as the session's recommendation and the unclosed pipes as the other
  option. The owner: "Unclosed pipes". Read as: find and close them in this repository; no
  release, no commit until the owner says so. What was found and done, not committed:
  - The cause: Drover never closed a copy's three pipes (`run.py`, `_spawn`). With Python's
    development mode the class `Run` of `test_drover.py` alone gave 104 warnings, all from
    that one `Popen`: 49 for standard output, 49 for standard error, 6 for standard input.
  - **The session's own choices, not asked first, and proposed until the owner has read
    them:** each thread that reads a copy's output closes its pipe when the output ends
    (`run.py`, `_pump`), and Drover closes a copy's standard input when the copy is gone
    and at the job's end (`_shut`). The output pipes are not closed from the main thread:
    a close there would wait for a read that a process left behind keeps open, as
    `drive.py` already says of its own. A change in `python/drover/`, so no restart.
  - Also the session's: five places in the tests read a file without closing it
    (`test_warden.py`, a new `text()`; `test_drover.py`, the build's log), which gave the
    nine warnings that were left.
  - Afterwards, with a job of vitest-project on 8 of 12 lanes: class `Run` in development mode, no
    warning; the full suite twice with `-W always::ResourceWarning`, 152 tests, OK, 18
    warnings (nine, each of two lines) before the tests were changed and none after.
  - Not shown: that the pipes had to do with the two failures that were never explained.
    Neither came back in these runs, and neither had been coming back before.
- **The choices in closing the pipes stand** (2026-12-04, night). Put with the account
  above. The owner: "They stand". Read as covering the three choices listed there as the
  session's: the reading threads close the output pipes, Drover closes standard input, and
  the tests close the files they read; not a commit and not a release.
- **Committed, with no release** (2026-12-04, night). Put after "They stand": a commit with
  no release (the session's recommendation), or release 0.8.1. The owner: "Commit, no
  release". So the packages still say 0.8.0, no tag is made and the project sessions are
  not told; they get the change when they next move their pin.
- **A width that follows the lanes, for a process that is not ninja: the shape** (2026-12-04,
  night). Put after the pipes were committed, as the session's recommendation for what comes
  next; the owner: "Width for vitest". Then put as two shapes: a plain process whose width
  follows the lanes, told its width as it changes and saying how many lanes it holds, shared
  by Warden as a ninja build's tokens are, a new field and so version 0.9 (the session's
  recommendation); or the vitest gate of design-runner 6.3, a file per unit, which is
  vitest-project's phase 405 and ends in their proposal. The owner: "Following width". Read as: the
  first shape, to be designed one question at a time; nothing is built yet, and the gate
  stays open for vitest-project's proposal. Not checked by the session and said so: how much of
  vitest-project's allocator assumes a fixed number of slots.
- **A following width: the channel is lines** (2026-12-04, night). Put as four options:
  lines on the two standard streams, `@drover {"width": 5}` from Drover and
  `@drover {"held": 3}` from the process (the session's recommendation); a jobserver
  semaphore as for ninja, which Node cannot open on Windows (the session's knowledge, not
  tried); a file Drover rewrites, its name in the environment; a named pipe of Drover's
  own. The owner: "Lines". Read as: the framing of Droverish on standard input and standard
  output, the process saying what it holds; the exact fields are still the session's to
  propose. Read in vitest-project and not run: `scripts/args-entry.mjs` says by its comment that the
  tool inherits standard input.
- **A following width: a process that holds more than it was told is ended** (2026-12-04,
  night). Put with the session's own sketch of the lines (Drover tells `width`; the process
  answers `held` and names the width it last read; a lane is free only at the process's
  word; a process that never speaks keeps its first width, with a warning), and three
  options: ended as a fault of the job with exit code 2, as a ninja build that ignores the
  jobserver is (the session's recommendation); trusted, with a warning; measured by the
  tree's CPU use. The owner: "Ended as a fault". Read as: the first, for a `held` above the
  width the same line names; a slow narrowing is no breach; measuring is not built. The
  sketch of the lines is still the session's, to be put as text before anything is built.
- **A following width: the draft** (2026-12-04, night). Written as
  `topics/following-width.md`, proposed and not built. **The session's own in it, until the
  owner has read it:** the field `follows` beside `width`; the lines `width` and `held`; a
  process that never says `held` keeps its first width, with a warning; the process holds
  `least` lanes whatever it says; Warden is to be given nothing new. **One thing differs
  from what the owner was told with the question of a breach.** There the breach was "a
  `held` above the width that same line names". That cannot stand: a process that is told
  to narrow answers truly with a `held` above the new width. In the draft a `held` above
  the width it names is a breach only if it is also above the `held` of the line before,
  or if the line names a width Drover never told.
- **A following width: vitest-project is asked before it is built** (2026-12-04, night). Put with the
  draft: it stands and is built, or the vitest-project session is asked first whether section 7 fits
  its allocator (the session's recommendation). The owner: "Ask vitest-project first". Read as: send
  the draft and the questions to the vitest-project session; build nothing meanwhile; the draft is
  not thereby approved.
  Sent that night to `<session>`, the only session of that name `ListAgents` gave: the draft
  in short, where the file is, what the session read in vitest-project, six questions (the
  allocator with a changing number of slots; the lines through vitest's standard streams
  and `args-entry.mjs`; `maxWorkers`; `least` and a long file; a helper in
  `node/drover.mjs`; the names), and a request not to build against it.
- **The draft and the record are committed** (2026-12-04, night). Put while vitest-project's answer
  was awaited. The owner: "Commit". Read as: one commit of the draft, its line in the
  index, these entries and `CLAUDE.md`; no release, no tag, and the draft stays proposed.
- **A following width: the amended draft stands and is built** (2026-12-04, night). Put
  with vitest-project's answer (the draft's section 9, its main claims checked in its source) and
  the session's three amendments (section 10: "at once" has no bound; `held` counts a lane
  from the moment it is given to work; a helper `follow()` in `node/drover.mjs`). The
  owner: "It stands, build it". Read as approving the draft as amended, the session's own
  choices in it included, and as the word to build it as version 0.9; not a commit, a tag,
  a release or a restart of Warden, and nothing in `python/warden/` is touched before the
  owner is told.
- **A following width: built, not released** (2026-12-04, night). At the owner's "It stands,
  build it": the checker's field `follows`, Drover's `Follower`, `follow()` in
  `node/drover.mjs`, the spec's job-file.md section 6c, and the tests
  (`topics/following-width.md`, section 11). Warden did not change, so nothing was restarted.
  **The session's own, not asked first, and proposed until the owner has read them:**
  - **The first width is always `least`,** where the approved draft had a width chosen from
    `least` to `most`. A unit's lanes are one grant of Warden's that cannot be made smaller,
    so a process started at 8 could never narrow; at `least`, every other lane can come
    back. A process that never speaks therefore keeps `least`.
  - Drover has one `width` line unanswered at a time.
  - A `held` line that is not two whole numbers is a breach, as the two the owner chose are.
  - A process that closes its standard input is told no further width.
  - How the lanes are offered under Warden: all up to `most` at the first `held`, withdrawn
    when it holds less than it was told, as many again when it holds all.
  - `SPEAKS` has 0.9 so that the field can be used and tested; `SPEC`, `VERSION` and the
    spec's release numbers are left for the release.
  - No scenario in the simulator, since `dispatch.py` did not change.
- **The choices made while building the following width stand** (2026-12-04, night). Put
  with the account above, the first width being always `least` named as the one that
  differs from the approved draft, while the full suite was still running with one error
  and one failure not yet read. The owner: "It stands". Read as covering the choices listed
  in the entry above; not the two results not yet read, not a commit and not a release.
  Afterwards the full suite: its first run had one error and one failure, both the tests
  that name a version too new for Drover (0.9, now 0.10), and one warning of a process
  ended and not waited for at a job's end, for which Drover now takes its exit code
  (`run.py`, the job's ending; the session's, small). Then 164 tests, OK, no warning, twice
  over the changed tests in development mode and once in full; node 7, the simulator 30.
- **Release 0.9.0** (2026-12-04, night). Put with the results of the full runs: commit and
  tag as release 0.9.0 (the session's recommendation), or commit with no release. The
  owner: "Commit and tag 0.9.0". Read as: the release commit with `SPEC` 0.9 and `VERSION`
  0.9.0 in both packages, the annotated tag `spec-0.9.0`, and telling the project sessions;
  not a restart of Warden, which stays release 0.8.0 until the owner says, and which needs
  no change for this release.
  Done: the commit `25afbff` and the annotated tag `spec-0.9.0`, after the full runs at the
  release's numbers (Python 164, OK, no warning; the simulator 30; node 7). Told that
  night, each by a message that stands on its own: `<session>` (what was built, `follow()`,
  and where it differs from the draft it answered, the first width being `least` above
  all) and `<session>` (nothing changes for it). `<session>` was listed too and
  not written to. Not pushed: the owner pushes. Warden not restarted: it is release 0.8.0,
  with no job under it when `status` was read after the tag.
  `<session>` answered: it is pinned at `spec-0.8.0`, not `spec-0.7.3` as this
  session's record had it (checked: its checkout records `e013c86` for `modules/Warden`),
  nothing of its uses `follows`, and it has no job under Warden.
- **Warden restarted as release 0.9.0** (2026-12-04, night). Put after the tag, with no
  job under Warden: restart now (the session's recommendation), or not now. The owner:
  "Yes, restart". Read as: the usual way, both project sessions asked to hold and to say
  so, `status` checked for no job, then `--stop` and `--background` from this checkout;
  the settings file is not touched.
  Done at 19:21: `<session>` and `<session>` each said they held and had no job
  running; `status` showed no job; `bin\warden.cmd --stop` (process 38052 stopped), then
  `--background` from this checkout at `25afbff`: process 22664, budget 12, and `status`
  says "Warden is release 0.9.0, of version 0.9 of the specification". Both sessions were
  told it is up. Both had meanwhile moved their pins to `spec-0.9.0`, by their messages
  and checked: wsl-project's commit `51ad3244` and vitest-project's `3c423e51` each record
  `25afbff` for `modules/Warden`.
- **The record of release 0.9.0 and of the restart is committed** (2026-12-04, night). The
  owner: "Commit". Read as: one commit of `topics/owner-decisions.md` and `CLAUDE.md`; no
  tag is moved.
- **`CLAUDE.md` cleaned of its history** (2026-12-04, night). The owner: "Let's update
  CLAUDE.md and clean it of historical cruft. I will resume this work in a new session."
  Read as: rewrite the file to say how things are and what is open, and leave how they came
  to be to this file and `git log`; no rule of the owner's is changed. Dropped: the "since
  release" notes in the one-page account, the list of what was done on 2026-12-04, the
  account of the approvals, the items about the pipes and the two tests that were fixed,
  and the story of each release in "Where things stand". Moved: what release 0.7.3 left,
  into the known limits. Added, all from this session's work: the open points of the
  following width, its known limits, the vitest gate as vitest-project's to propose, a commit with
  no release, `test_mistakes` among the tests a release touches, that a full run gives no
  resource warning, and three traps. The session's wording throughout, for the owner to
  read. Not committed.
  Put with what was dropped, moved and added, and with the option of cutting it further.
  The owner: "Commit". Committed as `c9b2225`; the wording stays the owner's to change.
- **The two tests that failed once under load are chased** (2026-12-04, night, a new
  session). Put: what comes next, with four candidates and this one recommended. The
  owner: "Chase flaky tests". Read as: run the tests repeatedly with every run's output
  kept, and explain what comes back; a fix to a test may be made, nothing is committed.
  Found: the service test's failure is a race in the test's own stand-in service, and the
  ninja build test did not fail again (`cdr-summary.md`, "Found by repeated runs").
  The fix to the stand-in was found in the working tree, made at 19:48 while this
  session's runs went on and not by this session; it is the fix this session was about to
  make, and was left as found. Who made it was asked and not answered.
  Put: commit the stand-in fix, with `CLAUDE.md`'s open item brought up to date. The
  owner: "Yes, commit". Read as: one commit of the test, `CLAUDE.md`, `cdr-summary.md` and
  this entry; no release, since nothing a project can see changes. Committed as `629953b`.
  **Corrected the same night: who made the fix is known.** The session had been forked,
  and the fork ("Test resource allocation (fork)") chased the same tests in this same
  checkout: its loop of 150 runs of the one test failed 4 times, each with the stand-in's
  `PermissionError` on its stop file in the service's log; it made the fix at 19:48, and
  its 300 runs of the test after that all passed. Each session took the other's work for
  its own or for nobody's because both wrote in one checkout. Put by the fork: correct
  this entry and commit that. The owner: "Yes, correct it". Read as: one commit of this
  file; the fork leaves `main` to the first session from here on.
- **`mspdbsrv` is probed, in a worktree** (2026-12-04, night, the forked session). Put:
  what could come after the flaky tests, five candidates, the probe recommended. The
  owner: "Let's start a worktree and probe mspdbsrv. When the other session is done
  resolving flaky tests, we'll be able to rebase onto main." Read as: a new session in a
  worktree of its own does the probe on a toy MSVC build and may commit on its branch;
  nothing is pushed, and `spec/`, the release numbers and `CLAUDE.md` are not touched.
  Found (`topics/mspdbsrv.md`): it fits as a service as built, and an endpoint of the
  job's own is the other answer and needs a small change; ide-project needs neither. Its
  proposals are the probe's and not yet approved; which answer a port takes is open.
  Put: rebase the branch onto `main` and bring `main` up to it. The owner: "Yes, rebase".
  Done: `refs/heads/claude/mspdbsrv-probe-e6a46c` rebased in its worktree and `main`
  moved forward to it, `db6f7dd`, while the first session had changes of its own in the
  working tree (`python/drover/run.py`, `python/tests/fixtures/runfx.py`,
  `python/tests/test_warden.py`), which were not touched.
- **For `mspdbsrv`, a port takes an endpoint of the job's own** (2026-12-04, night). Put:
  the job's own endpoint, with Drover setting `_MSPDBSRV_ENDPOINT_` for every Windows
  process of a job that does not name it (recommended by the probe and the session), or
  `mspdbsrv` as a Warden service, with what is built for each, what happens when the
  server is lost, what a job file must know, and the cost. The owner: "Job's own
  endpoint". Read as: the choice between the two answers, and Drover setting the variable
  as the way; the service stays possible for a job file that declares it. Not read as
  the order to build it, nor as a release: the name Drover gives, whether a run alone
  sets it too, and the version of the text it comes in are still to be put.
  Put: build it now in a worktree of its own, to be rebased onto `main` afterwards, with
  four choices of the session's named as such (the value is the last part of the job's
  folder; a run alone sets it too; WSL processes do not get it; release 0.9.1). The
  owner: "Yes, in a worktree". Read as: the order to build, in a worktree; not as
  approval of the four choices, which stay proposed. The probe's session could no longer
  be reached, so a new session ("Drover sets the job's own mspdbsrv endpoint") builds it
  in a fresh worktree cut from `main` at `27d8da0`. Release 0.9.1 was then made on `main`
  for another fix, so the fourth choice is void: this comes in a later release.
  Built on `refs/heads/claude/mspdbsrv-endpoint-0a15dc`, rebased onto `main` at `06dc320`
  (`045335f`, `ba6aaf8`): eight lines in `run.py`, one test, the wording in
  `spec/job-file.md` section 7, and "What was built" in `topics/mspdbsrv.md`. The fork
  read the code, the test and the wording; that the suite passes (166 tests) and the
  check with MSVC are the building session's account. Put, with what was and was not
  checked and the choices still proposed: bring the branch onto `main`, with the record,
  unreleased for now. The owner: "Yes, onto main". Read as: `main` moved forward to
  `ba6aaf8` and this entry committed; no release, no tag, no change of a version, and no
  approval of the choices. Still proposed, the fork's: the value, that a run alone sets
  it too, that a WSL process gets none. The building session's: a `null` for the variable
  leaves the process with none; a service gets none; the session's own value does not
  stand; the name counts in any letter case. That session said eleven choices in all are
  proposed; it was closed before its full list could be read, and `topics/mspdbsrv.md`
  has what it wrote.
  Put: run the full suite on `main` before any release. The owner: "Yes, run it". Done
  at `4e0b51d`: 166 tests, one skipped, no `ResourceWarning`.
  Put: bring `CLAUDE.md` up to date with the endpoint now, ahead of a release. The owner:
  "Yes, update it", and to the change as described, "Yes, commit". Read as: one commit of
  `CLAUDE.md` and this entry. Changed: an entry in the one-page account; "Where things
  stand" says the endpoint is built, unreleased and its choices proposed; the open item
  on `mspdbsrv` says what is left; the test count is 166. The fork's wording, for the
  owner to read.
- **Worktrees and branches cleared, and the ninja-flake branch brought onto `main`**
  (2026-12-04, night, the forked session). The owner: "Please remove unneeded worktrees."
  Read as: those whose work is all on `main`. Removed: the worktree
  `mspdbsrv-probe-e6a46c`; kept: `ninja-build-flake-317f89`, which had two commits not on
  `main`. Put: delete the two merged `mspdbsrv` branches as well. The owner: "Yes, delete
  them". Done.
  The owner: "Bring the ninja-flake branch onto main please." Read as: rebase
  `refs/heads/claude/ninja-build-flake-317f89` onto `main` and move `main` forward to it;
  not as approval of what it says or proposes, which its own session wrote and the owner
  has not read (`topics/ninja-build-flake.md`). Done: rebased in its worktree with no
  conflict (`f48b4e5`, `9afbe3a`) and `main` moved forward. It changes tests and their
  fixtures only (class `Builds`, `fixtures/edge.py`, a new `fixtures/unit.py`); the fork
  read the changes to the tests and the start of the write-up, and checked none of its
  runs. Its proposal about when Drover offers a build its first tokens is not made.
- **Release 0.9.2: the job's own `mspdbsrv` endpoint, and every choice in it approved**
  (2026-12-04, night, the forked session). The owner, while the suite ran on `main` with
  the ninja-flake branch in it: "When ready, commit and tag please." Read as: a release of
  what is on `main`, once the suite has passed; the number was not named, and the session
  took 0.9.2, a patch after 0.9.1, as it had said it would be, and put that as a choice.
  The owner then asked: "What proposed choices do you want me to approve exactly?" Put,
  eleven: (1) the value is the last part of the job's folder; (2) every Windows process
  gets it, with no field to ask for it; (3) a run with `--alone` sets it too; (4) a WSL
  process gets none; (5) the job file's `env` wins, the header's or the process's; (6) a
  `null` there leaves the process with none, so that it shares the default server; (7)
  the name counts in any letter case; (8) the value in the environment of the session
  that started Drover does not stand; (9) a service gets none, and a job that declares
  `mspdbsrv` as a service names the endpoint in its header; (10) no test runs MSVC; (11)
  the release is 0.9.2, a patch: a paragraph in `spec/job-file.md` section 7 and no new
  field. Said with them: that 6 and 8 pull in opposite directions, and that the choices
  of the ninja-flake session are apart from this list. The owner: "All choices approved."
  Read as: the eleven; not what `topics/ninja-build-flake.md` says or proposes.
  The release word covers the commit, the tag and telling both project sessions; it does
  not cover a restart of Warden, whose code did not change.
  The suite on `main` before the release's edits: 166 tests passed, one skipped, with one
  `ResourceWarning` ("subprocess ... is still running", during
  `test_a_service_is_ready_when_its_pipe_is_there`), seen for the first time and not
  explained; it is in `CLAUDE.md`'s open list. The suite on the release's tree: 166
  passed, one skipped, no warning.
- **Release 0.9.1: a unit that waits for a resource keeps no copy from the units behind
  it** (2026-12-04, night). vitest-project reported, at the owner's word there, that under Drover
  0.9.0 its 349 short units did not start while 8 long units held a resource of count 8,
  with lanes and copies free (`cdr-summary.md`, "Found by a port"). Checked in
  `_dispatch_warden` and shown by a test that fails on 0.9.0. Put: commit the fix and tag
  it as release 0.9.1 (recommended, since a project sees the change and vitest-project holds a
  commit for the tag), or commit with no tag. The owner: "Commit and tag 0.9.1". Read as:
  the commit, the annotated tag `spec-0.9.1` and telling both project sessions; not a
  restart of Warden, and not the approval of the session's choices.
  The session's choices, for the owner to read: the fix itself, a copy's free places
  counted once for the units that need a resource Warden grants and once for the others,
  where vitest-project had read the remedy as a further copy for the unit that finds no room;
  that it departs from R10 of the review of draft 6 ("never more units of a process on
  offer than its copies have room for"), so that two units may be released for one place
  and the second gives its grant back; the wording of the row in "What works" and of the
  other texts of the release; and that a run alone is left as it is.
  Done: the full runs at the release's numbers (Python 165, OK, no warning; the simulator
  30; node 7), the commit and the tag. Warden is not restarted: it is release 0.9.0, its
  code is the same, and a run of Drover 0.9.1 under it says that its Warden is older.
  Not pushed. The entry on `mspdbsrv` above this one in the working tree is the forked
  session's and was left out of this commit.
  Told of the release, each by a message that stands on its own: `<session>` (the tag, what
  it will see, that its own job was not run here), `<session>` (nothing changes for
  it) and the forked session (that `main` moved under its work). `<session>` was
  listed and not written to.
- **Warden restarted as release 0.9.1** (2026-12-04, night). Put after the tag: restart
  the usual way (the session's recommendation, so that a run of Drover 0.9.1 does not
  warn of an older Warden), or not now. The owner: "Yes, restart". Read as: the usual
  way; the settings file is not touched.
  Done: `<session>` said it held with no job running; `<session>` said it held and
  let its job J-12 (`wsl-project:all`, from the worktree `wsl-project-pf8`) finish, and
  wrote again when it had ended. `status` showed no job; `bin\warden.cmd --stop` (process
  22664 stopped), then `--background` from this checkout at `9c1bb41`: process 31484,
  budget 12, and `status` says "Warden is release 0.9.1, of version 0.9 of the
  specification". Both sessions were told it is up. Their pins were not looked at.
- **A build's first tokens: granted with the unit's `go`** (2026-12-04). The finding of
  `topics/ninja-build-flake.md`: Drover starts ninja and then offers its tokens, so under
  load ninja looks at the semaphore before the grants are in it and runs its first edges
  narrower than it was granted. Put, three answers: A, start ninja only once the first
  grants are back or after a limit (a new state in Drover); B, offer the tokens with the
  unit's own offer, so that they are granted with its `go` (Warden, Drover and the
  protocol; a restart of Warden); C, start ninja suspended as now and resume it on the
  build's first `level` or after a short limit (Drover alone; the session's
  recommendation). The owner, against the recommendation: "I would choose B, because I
  believe it's the cleanest solution. Drover doesn't need to work under an older Warden.
  We have full control over who runs what. If we want to restart Warden, we tell other
  sessions to stop their Drovers, then we restart, tell other sessions about a new tag to
  use, and all is good. I think :)". Read as: B is the way; a Drover of the new release
  need not run under a Warden of an older one, and the sessions are told to hold, Warden
  is restarted and they are told the new tag. Not read as: the word for a release, a tag
  or a restart, nor approval of the choices inside B, which are put apart.
  Built the same day, in the working tree, not committed. The session's choices inside B,
  for the owner to read, none approved:
  1. The wire form: each first token is an offer of its own with a number of its own, in
     the unit's `offer` message, with `with` naming the unit's `k`; not a count on the unit.
  2. The unit's `go` lists in `tokens` those granted in the same pass, and they have no
     `go` of their own; the others stand on offer and come like any token.
  3. How many: the budget less one are offered, as before; how many are granted is the
     order's, unchanged. A build whose unit gets the last free lane starts with no token.
  4. While its unit waits, a token offered with it is no build to Warden: not granted, no
     share, no `level`, and it does not keep its job out of the cycle check.
  5. The tokens end with their unit: its `withdraw`, `done` or `void` takes them, on offer
     or granted.
  6. `PROTOCOL` stays `proto-1`, and `welcome` says `first_tokens`: a Drover of an older
     release runs under the new Warden as before, its tokens offered after the start.
  7. Under a Warden that does not say `first_tokens`, the new Drover refuses a job that
     has a selected ninja build, exit code 2, and runs any other job with the warning it
     gives today. Read from "Drover doesn't need to work under an older Warden"; the
     other reading, to refuse every job, was not taken.
  8. The code and the texts name the release 0.9.3. The owner names releases.
  9. A run alone is left as it is: ninja is started and its tokens are put a moment later.
  10. A process that `follows` is left as it is: its tokens wait for its first `held`.
  11. In `status`, tokens that wait with their unit are not counted as on offer.
  12. The simulator's builds offer their first tokens the new way, and the dispatcher's
      `go` message has a fifth part, the tokens.
  Put with the report of what was built and run (Python 168 passed, one skipped, no
  warning; the simulator 31; node 7; the new build test fails on the code before), the
  twelve as they stand above, with 7, 6, 8, 9 and 3 named as the ones most worth reading,
  and the question "Do you approve the twelve choices, so that this can be committed?".
  The owner: "Approve all". Read as: the twelve, and the commit of what was built. Not
  read as: the word for a release or a tag, though 8 now stands, that the release is to
  be 0.9.3 when it is named; nor a restart of Warden.
- **Release 0.9.3, and a restart of Warden after it** (2026-12-04). Put after the commit
  of the build's first tokens (`2edf51a`): the release (the release commit, the annotated
  tag and telling both project sessions), and apart from it a restart of Warden, since
  Warden's code changed. The owner: "Commit and tag. Then ask the other sessions to
  cleanly finish their current jobs and have them inform you so that you can restart
  Warden." Read as: release 0.9.3 with the tag `spec-0.9.3`; then both project sessions
  are asked to let their running jobs finish, start no new one and say so; and when both
  have said so and `status` shows no job, Warden is restarted the usual way from this
  checkout and both are told it is up. The settings file is not touched. Not pushed.
  Done: the full runs on the release's tree (Python 168 passed, one skipped; the
  simulator 31; node 7), the commit `e83f550` and the tag `spec-0.9.3`. **The Python run
  gave four `ResourceWarning`s** ("subprocess ... is still running"), and the commit and
  the tag were made before the session read their count, which was the session's
  mistake: the rule is that a full run gives none. The run of the same code before the
  release's edits gave none. What a second, traced run showed is in `cdr-summary.md` if
  it showed anything.
  Asked to let their jobs finish, start none and say so, each by a message that stands on
  its own: `<session>` and `<session>`. Of `<session>`, also listed, the owner
  was asked: "No, only 20". Both said they held with no job under Warden, and both said
  their pin is at `spec-0.9.1`. `status` showed no job; `bin\warden.cmd --stop` (process
  31484 stopped), then `--background` from this checkout: process 36764, budget 12, and
  `status` says "Warden is release 0.9.3, of version 0.9 of the specification". Both
  sessions were told it is up. Not pushed.
- **A run alone: ninja is started after its tokens are put** (2026-12-04). After release
  0.9.3, `test_drover.Ninja.test_a_real_ninja` failed once in a traced full run: alone,
  Drover started ninja at 0.03 s and put two tokens at 0.04 s, and ninja ran one edge
  alone for 3.5 s. Put: fix it now by starting ninja's process only after its tokens are
  put (recommended); or keep the process suspended until then; or let it wait, `--alone`
  being for special circumstances. The owner: "Yes, fix it". Read as: the recommended
  way, in Drover only; not a commit, a release or a tag.
  Built the same day, in the working tree, not committed: a run alone marks a ninja
  build as started in `_start_plain` and makes its process in `_bear`, at the end of the
  same `_dispatch` pass, after `_share` has put the tokens. The session's choices, not
  approved: that the unit's clock starts when its process is made; that a build whose
  process cannot be made is an error as before, with its lanes and tokens given back;
  and the new test in `test_drover`, which delays the first put of a token by 1 s. That
  test fails on the code before (one edge alone for 1.5 s, then three) and passes now.
  The session's first form of the test delayed a put of no token and passed on the code
  before; it was corrected. Run: Python 169 passed, one skipped, traced and verbose, with
  two `ResourceWarning`s, both in class `Services` and both for the process of a
  service's stop command (`CLAUDE.md`, the open list); the simulator 31; node 7.
  Put with the report: commit with no release (recommended, since a project sees the
  change only in a run alone), or commit and tag 0.9.4. The owner: "Commit, no release".
  Read as: one commit of the fix, its test and the records; no tag, and the projects get
  it when they next move their pin. Not read as approval of the three choices above.
- **The `ResourceWarning`: only Warden's serving thread ends the services** (2026-12-04).
  Put with the cause as read (a test's `tearDown` calls `Server.stop()` from its own
  thread, which ended the services while the serving thread could be starting a service's
  stop command; `CLAUDE.md`, the open list): fix it so that only the serving thread ends
  the services, end a stop command that outlives its 5 s, and show the race with a forced
  test; or leave it recorded. The owner: "Yes, fix it". Read as: those three, in Warden
  and its tests; not a commit, a release or a restart.
  Built the same day, in the working tree, not committed: `Server.stop()` ends the
  services only from the serving thread or when none serves, and `serve` ends them as it
  leaves, whatever ends it; `_gone` ends a stop command that outlives its 5 s; and the
  test `Services.test_a_stop_command_started_as_warden_stops_is_waited_for`, which slows
  the start of the stop command by 0.5 s and stops Warden meanwhile. It fails on the code
  before (the stop command was never waited for) and passes now. The session's choices,
  not approved: that `serve` ends the services also when it leaves by a fault; and that a
  stop command gets 5 s more after it is ended. Run: Python 170 passed, one skipped,
  traced and verbose, no warning (the count read before this was written); the simulator
  31; node 7. One clean run does not show the warning gone.
  Put with the report: commit with no release, or not yet. The owner: "Commit, no
  release". Read as: one commit of the fix, its test and the records; no tag and no
  restart. Not read as approval of the two choices above.
- **The five choices in the two unreleased fixes are approved** (2026-12-04). Put at the
  start of the next session, as the first of four open questions, the five as they stand
  in the two entries above: in the run-alone fix (`af8622c`), that the unit's clock
  starts when its process is made, that a build whose process cannot be made is an error
  as before, and the form of its test (the first put of a token delayed by 1 s); in the
  services fix (`e50db71`), that `serve` ends the services also when it leaves by a
  fault, and that a stop command gets 5 s more after it is ended. Recommended: approve
  all, with the fourth named as the only one a user could see. The owner: "Approve all
  five". Read as: the five; not a release, a tag or a restart of Warden, and not what
  `topics/ninja-build-flake.md` says or how the `Builds` tests were changed, which is
  the second question and still proposed.
- **Of the two wsl-project sessions, `<session>` is the one to tell** (2026-12-04).
  Listed that day: `<session>` and `<session>`. Put as the fourth of the four
  open questions, to matter when there is next something to tell them. The owner: "Re
  Q3: Only `<session>`." Read as: the answer to the fourth question, though it
  names the third (what comes next), which stays open; `<session>` is not written
  to. As before, the numbers change, and the question is put again when they do.
- **An agent checks what `topics/ninja-build-flake.md` says, and reports** (2026-12-04).
  Put as the second question: an agent reads the write-up and the changed `Builds` tests
  against the code and the history, and the session reports which claims hold, which are
  inferred and which could not be checked (recommended); or the owner reads it; or it
  stays proposed. The owner: "Re Q2: Use an agent to check the claims and report to me."
  Read as: the first option, by reading only, with no suite run; not approval of the
  write-up or of the tests' changes, which wait for the report.
- **Next: a first real service, the LLVM cache server** (2026-12-04). Put as the third
  question, what comes next: a first real service, the LLVM cache server (recommended,
  since the docs repo cannot be ported without services); which Warden a machine gets
  after a restart; the wait clock under a busy holder; or nothing until vitest-project reports.
  Said with the first: that it means running something from the docs repo, which needs
  the owner's word. The owner: "First real service". Read as: the order to work on it,
  starting with what is known and a plan; not yet as the word to run anything in the
  docs repo, which is asked for apart, naming what would be run.
- **The `Builds` tests' changes are approved, on the report of a check by reading** (the
  night of 2026-12-04 to 2026-12-05). The agent's report, with the main session's own
  reading of its chief findings, was put: what `topics/ninja-build-flake.md` says of the
  code and of the tests' changes (`f48b4e5`) holds, and no assertion was removed or
  loosened; none of its runs could be checked, their output not having been kept; which
  test failed the first time stays inferred; "without changing what they assert" is true
  of the text only, since `before == 4` is now met by how the tests are built and only
  the test of release 0.9.3, on the fake build, catches a build that starts narrow; four
  passages were stale; and `test_drover.Ninja` was not made sound. Recommended: approve
  the tests' changes as they stand, the session correcting the stale passages as text.
  The owner: "Approve, correct them". Read as: the tests' changes stand, and the four
  passages are corrected; the runs' figures stay that session's account, not checked;
  not a commit, and not the word to change `test_drover.Ninja`, which is asked apart.
  Done, in the working tree: the write-up's head, its "In short" bullet and its section
  on Drover put in the past with what answered them; the docstring of
  `beside_another_job` in `test_warden.py`; the entry in `cdr-summary.md`. **The
  session's own, not asked first:** a note at the write-up's head of what the check
  could and could not confirm, and two bullets in its last section with the check's two
  findings. With this nothing is marked proposed.
- **`test_drover.Ninja` is made sound the way `Builds` was** (2026-12-05). Put with the
  report above: make `build_beside_units` wait as the `Builds` tests do (recommended), or
  leave it recorded until it fails. The owner: "Yes, make it sound". Read as: the change
  of the tests and its runs; not a commit.
  Done, in the working tree, in the tests only: `delay` is `fixtures/unit.py`, which
  holds its lane until the edges' notes show three at once and then sleeps its 1.2 s;
  each `timed` unit of `fixtures/runfx.py` holds its lane until the units' notes show
  three at once, 30 s at most, and then sleeps its 0.4 s. No assertion changed. **The
  session's choices, for the owner to read:** that `delay` keeps its 1.2 s after the
  wait; that it watches every edge, not those named `e...` (the first form did, left out
  the real build's long edge, waited 3.6 s and failed both real-ninja tests with
  `after == 3`: the session's mistake, seen in the class's first run and corrected);
  that `delay`'s own notes go to a folder apart; and that `after == 4` is left to depend
  on the build having edges left when the units end, as in `Builds`. Not done: the old
  form was not shown to fail under a forced load. Run, each with its output kept: the
  class, 7 tests, OK; the suite, 170 tests, OK, one skipped, no `ResourceWarning`, with
  a job of vitest-project's on the machine's lanes for part of it.
  Put with the report: commit what is in the working tree, with no release. The owner:
  "Commit, no release". Read as: one commit of the tests, the corrected texts and the
  records of this session, the inventory's section 8a among them; no tag, no restart,
  and not approval of the four choices above or of the trial of the cache server, whose
  first step is put apart.
- **The cache server's trial, step 1: run it** (2026-12-05). Put: BETA 1052's
  `bin\twinBASIC_win64.exe --threads=1 --keepalive=1 --cache=1`, from the install on the
  Desktop, started as a service by a trial Warden on a pipe of its own outside the app,
  with one unit of ours that registers on the v6 pipe and reads the server's pid; no
  compile, no IDE, nothing from the docs repo or wsl-project; written, only a scratch
  job file and logs in `%TEMP%`. Said with it: that for about two minutes a real server
  is on the machine-wide pipe, so that another session's LLVM build begun then would
  use it and fail when the trial ends it. Options: run it now after a check that no
  server and no twinBASIC process runs; first ask `<session>` and `<session>` to
  hold LLVM builds; or BETA 1033 instead. The owner: "Yes, run step 1". Read as: the
  first option, with 1052, after the check; the other sessions are not written to; not
  a real compile (step 2), and not a service on the machine's own Warden.
  Done the same night: the check was clean; the trial Warden started the server, ready
  in 0.3 s; the client registered and was answered with the server's pid; the server
  outlived its client by the whole hold-on time of 25 s and was ended by Warden then;
  nothing was left, and the trial Warden was stopped. The account is in
  `topics/llvm-cache.md`, section 8b. The session's choices in it: one thread, a
  hold-on time of 25 s, `version` "v6", no stop command, the client's own pid as the
  one registered.
- **Step 2 is to be a real LLVM build with tblaunch; `<session>` is asked first**
  (2026-12-05). Put with step 1's report: a real build through the server with
  wsl-project's `tblaunch build --llvm` (recommended; the session would first ask
  `<session>` for the exact command and the rules that bind it, and bring both
  back before running anything), or the probe of a second server on the taken pipe.
  The owner: "Yes, ask <session>". Read as: the question to that session; not yet
  the word to run tblaunch or anything else of wsl-project's.
  `<session>` answered that tblaunch is not its own (the branch `tbLaunch`, the
  worktree `.claude\wsl-project-tbLaunch`) and that it has never run it, so it gave no
  command; an agent then read tblaunch's contract and notes there, reading only.
- **Step 2: one LLVM build with tblaunch, on BETA 1052 only** (2026-12-05). Put, from
  the agent's reading: `tblaunch.exe build <worktree>\projects\llvmbuild\src --llvm
  --arch win32 --ide <install>\twinBASIC.exe --out <job temp>\llvm-out --json`, with
  tblaunch 17.0 from the worktree's `out\launcher`, a private `TEMP`, under a trial
  Warden as in step 1. Said with it: tblaunch was never checked on 1052 and its LLVM
  builds only up to 1010; it needs a Professional or Ultimate licence, else exit 2; its
  worktree's rule that `--llvm` needs a quiet machine; that tblaunch would start a
  server of its own through WMI, minimized on the desktop, if it did not find Warden's;
  and that the newer tblaunch 20.0 in wsl-project's main checkout would not be used.
  Options: a run on 1010 and then one on 1052 (recommended, since a failure on 1052
  alone could not be told from a fault of the service), or only 1052. The owner, against
  the recommendation: "Only 1052". Read as: one build, server and compiler both from
  BETA 1052, with the rest as proposed; not a run on 1010, and nothing else of
  wsl-project's.
  Done: the machine was quiet (no job, no twinBASIC process, no cache pipe); the build
  passed in 2.7 s; tblaunch reported the server as `found` and started none; one server
  throughout, Warden's, ended at its hold-on time; nothing left, the worktree unchanged.
  The account is in `topics/llvm-cache.md`, section 8c. The session's choices: one
  thread for the server, the win32 target, a wall limit of 120 s on the job.
  Put with the report: commit the records of both steps, with no release. The owner
  (2026-12-06): "Commit, no release". Read as: one commit of the records; no tag, and
  not the word for the probe of a second server, which is asked apart.
- **The probe of a second server waits for the owner's word** (2026-12-06). Put after
  the commit `7556f1e`: under a trial Warden as in step 1, BETA 1052's server as the
  service, then a unit of ours that starts a second `twinBASIC_win64.exe --threads=1
  --keepalive=0 --cache=1` with no window inside the job, and a client that registers
  five times and notes which pid answers; no compile; the same risk as step 1 for about
  a minute. Recommended: run it. The owner: "Not yet. I'll let you know when." Read as:
  it is not run, and not asked for again; the session waits for the owner to name the
  time. Nothing else of the service is ordered meanwhile.
  Later the same day the owner: "Commit the edits , and continue." Read as: the commit
  of the two records above, with no tag; and, since the probe was the one thing waiting
  and nothing else is ordered, the word to run it now as it was put. The reading was
  said to the owner as the run began.
  **The probe was not run, and that reading does not stand.** The job file and the unit
  were written (`%TEMP%\lanes-llvm-trial\step3.json`, `second.py`), the machine was
  checked and found quiet, and a trial Warden was started; the app's permission check
  then refused the run itself, before anything of it started. No second server and no
  service was started. The trial Warden was stopped. Half a minute after the check a
  job of wsl-project's (`wsl-project:all`) had filled the machine's 12 lanes with
  twinBASIC compilers of its own, so the machine was no longer quiet in any case. Read
  now: "continue" is not taken as the word for the probe; the owner is asked what it
  meant, and the probe waits as before.
  Asked what "continue" had meant, with the account above and that the machine has to
  be quiet, the owner: "Run the probe". Read as: the word for the probe as it was put,
  once the machine is quiet. The owner then, while two jobs ran: "The machine is not
  quiet." Read as: a caution not to start; the session waited, by a watcher that only
  reads, until no job ran under the machine's Warden and no twinBASIC process was left.
  Done at 00:31 on an idle machine: the second server stayed and served beside Warden's,
  and ten registrations were answered five by each, in turn; ended, it left Warden's
  serving. Nothing was left; the trial Warden was stopped. The account is in
  `topics/llvm-cache.md`, section 8d. The session's choices: `--keepalive=0` for the
  second, ten registrations 0.2 s apart, the connections kept open, a hold of 20 s.
- **A server that may be there already: the service is a lease holder** (2026-12-06).
  Put with step 3's report: Warden starts a service whenever it has not started one of
  that name and does not look for a server of someone else's; two servers on one pipe
  split the clients; a server may be there first (the docs harness's lease, tblaunch,
  an IDE); the library and tblaunch take a start lock that Warden's start is outside.
  Options: (1) the job file's service is the lease library's "acquire and hold", which
  takes the start lock, uses a server that is there or starts one and keeps it alive,
  with no change in Warden or Drover, at the cost that a found server's threads and
  lifetime are its starter's (recommended); (2) Warden looks first and does not start a
  service whose `ready.pipe` exists, a new rule in Warden and the spec, the race at the
  start remaining; (3) Warden waits until the other server is gone. The owner: "Lease
  holder". Read as: the first; Warden and Drover are not changed for it. Not read as:
  the wording of a paragraph in the spec, or the word to run the lease library in a
  trial, both of which are put apart.
- **Warden keeps a service's standard input open, and closes it to ask the service to
  leave** (2026-12-06). **This takes back "Warden and Drover are not changed for it" of
  the entry above,** which was the session's claim and was wrong in one point, found by
  reading the lease holder after the decision: wsl-project's `linux/accept/llvm_lease.mjs`
  holds its lease while its standard input stays open and releases when it ends, and
  Warden starts a service with none, so it would leave at once. Put: (1) a holder that
  runs until it is ended, about ten lines in the library's source, wsl-project's
  `tools/llvm-cache`, with Warden untouched (recommended); (2) Warden keeps a service's
  standard input open and closes it to ask the service to leave, so that
  `llvm_lease.mjs` works as it is, a new behaviour in Warden and the spec, with a
  release and a restart. The owner, against the recommendation: "Warden keeps stdin
  open". Read as: the second, to be built here; not the word for a commit, a release
  number, a tag or a restart, and not approval of the choices inside it, which are put.
- **Every service is stopped by closing its standard input** (2026-12-06). Put, with
  what is built (a service has no standard input; with a `stop` command it gets 10 s,
  with none its tree is ended at once): (1) every service gets a standard input that
  stays open, and to stop one Warden closes it, runs the `stop` command too if there is
  one, waits up to the same 10 s and then ends the tree; no new field; a service that
  ignores its input lingers 10 s after its hold-on time (recommended); (2) only a
  service that asks, by a new value such as `"stop": "stdin"`, which would be version
  0.10 of the text. Said with both: when Warden itself goes every tree is ended at once
  as before, and a run with `--alone` does the same as Warden. The owner: "Every
  service". Read as: the first. **It changes the approved wording of `spec/job-file.md`
  section 6b** ("With none ... the service's whole tree is ended"), for a service with
  no `stop` command.
  Built the same day, in the working tree, not committed: `python/warden/services.py`
  and `python/drover/services.py`, three tests in `Services`, the texts of
  `spec/job-file.md` section 6b, `topics/services.md` and `topics/design-server.md`.
  **The session's choices, for the owner to read, none approved:**
  1. The input is closed first and the `stop` command, if there is one, is run as well;
     neither replaces the other.
  2. One time for both: the 10 s that a `stop` command had (`STOP_WITHIN`).
  3. A `stop` command that cannot be started no longer ends the service at once: its
     input is closed and it has its 10 s.
  4. Warden writes nothing to the input, and a `stop` command has none, as before.
  5. A service that did not start, or was not ready in time, is not asked: its tree is
     ended as before.
  6. A run alone does the same as Warden.
  7. What Warden says: every service "is asked to stop", then "has stopped" or "did not
     stop within 10 s and is ended"; "is ended" alone only for one found gone already.
  8. The spec's wording: the `stop` row, a paragraph on the standard input, and a
     paragraph on a server that something else may start too (the lease holder's case,
     with no name of twinBASIC in it). It says "not yet in a release". No field is new,
     so the text's version stays 0.9; the release's number is the owner's.
  9. Not touched: the table "What works" and the release numbers, which go with a
     release; what makes two declarations the same service.
  Run, each with its output kept: the three new tests on a scratch copy of the code
  before, where all three fail (the run-alone one only in its second form; the first
  passed there and was corrected), and on the new code, where they pass; the suite, 173
  tests, OK, one skipped, no `ResourceWarning`. The simulator and the node tests were
  not run: nothing they cover changed. The Warden on this machine is not restarted and
  runs the code of release 0.9.3.
  Put with the report: commit with no release and try the real lease holder before a
  release is named (recommended), or commit and tag. The owner: "Commit, no release".
  Read as: one commit of the change, its tests, the texts and the records; no tag and
  no restart. Not read as approval of the nine choices, nor as the word to run the
  lease holder, which is asked apart with what would be run.
- **The lease holder as the service: try it** (2026-12-06). Put after the commit
  `692e4e4`: under a trial Warden from this checkout, the service `node
  <wsl-project>\linux\accept\llvm_lease.mjs <BETA 1052's folder> 1`, as it is, ready at
  its JSON line, with no `stop` command, and the unit the `tblaunch build --llvm` of
  step 2; two cases, with no server there, and with one there first that the session
  starts itself and ends by its pid; nothing written into either tree; the machine
  checked for quiet before each case. The owner: "Yes, try it". Read as: both cases as
  put; not a release, and not the machine's own Warden.
  A measuring job of vitest-project's held four lanes; the session waited and said so, and the
  owner: "Go ahead, run besize vitest-project's job please." Read as: run now, beside that job.
  Done: in both cases the build passed and found one server; with none there the holder
  started one and Warden's closed input made it leave in the same second, the server
  going with it; with one there first the holder used it, left as quickly, and the
  first server stayed until the session ended it by its pid. Nothing was left. The
  account is in `topics/llvm-cache.md`, section 8e. The session's choices: one thread
  for a server the holder starts, four for the one that was there first, a hold of
  15 s, readiness by the holder's JSON line, `version` "lease-v6".
- **The nine choices in the standard-input change are approved** (2026-12-06). Put with
  step 4's report: the nine as listed in the entry "Every service is stopped by closing
  its standard input", with the note that the trial exercised the first, second, fourth
  and seventh, and that the third (a `stop` command that cannot be started) and the
  sixth (a run alone) are covered by the tests only. The owner: "I approve all nine
  choices." Read as: the nine, the spec's wording of section 6b among them (the
  eighth); not a release number, a tag or a restart. With it nothing of this change is
  marked proposed.
- **Release 0.9.4: a service's standard input, and the two fixes after 0.9.3**
  (2026-12-06). Put: the three commits after `spec-0.9.3` (`af8622c`, a run alone makes
  a ninja build's process after its first tokens are put; `e50db71`, only Warden's
  serving thread ends the services; `692e4e4`, a service's standard input); that no
  field is new, so it is a patch and the text stays version 0.9; that the release word
  covers the commit, the tag and telling both project sessions, and not a restart of
  Warden, which this release needs before a project can use it. Options: commit and tag
  0.9.4 (recommended), or commit the records with no release. The owner: "Commit and
  tag 0.9.4". Read as: the release commit, the annotated tag `spec-0.9.4`, and telling
  `<session>` and `<session>`; not a restart of Warden, which is asked apart.
  Done: the release's edits (the numbers; in `spec/README.md` the status, "This
  release", and in "What works" a row for a service's standard input, a row for a
  ninja build's first tokens in a run alone, and the `services` row; `spec/job-file.md`
  section 6b, "since release 0.9.4"); the full runs on the release's tree, each with
  its output kept and its count read before the commit (Python 173, OK, one skipped, no
  `ResourceWarning`; the simulator 31; node 7); the commit and the tag. The session's
  wordings in it, for the owner to read: the two new rows of "What works", among them
  the sentence on what changes for a job file written before, and the paragraph "This
  release". The Warden on this machine is not restarted: it is release 0.9.3, and a
  service under it has no standard input until it is. Not pushed.
- **Warden is to be restarted as release 0.9.4, when it is safe** (2026-12-06). While
  the release was being made the owner, unasked: "Restart when safe to do so." Read as:
  the usual way, and only then: both project sessions are asked to let their jobs
  finish, start none and say so; `status` shows no job; `bin\warden.cmd --stop` and
  `--background` from this checkout; `status` shows the release; both are told it is
  up. The settings file is not touched.
  Asked, each by a message that stands on its own and also tells of release 0.9.4:
  `<session>` and `<session>`, the only two sessions listed.
  Done: both said they held with no job under Warden, and both said their pin stays at
  `spec-0.9.3` (their account). `status` showed no job; `bin\warden.cmd --stop` at
  02:00:27 (process 36764 stopped), then `--background` from this checkout at
  `spec-0.9.4`: process 14732, budget 12, and `status` says "Warden is release 0.9.4,
  of version 0.9 of the specification". The settings file is as it was. Both sessions
  were told it is up. Not pushed.
  Put with the report: commit the records of the restart, with no release. The owner:
  "Commit, no release". Read as: one commit of the two record files; no tag.
- **`CLAUDE.md` is cleaned of history and brought up to date** (2026-12-06). The owner:
  "Clean CLAUDE.md from historical cruft (history is git's), and update it so we can
  resume this work in a new session." Read as: a rewrite of that file to say how things
  are and what is open, with what led there left to `git log` and to this file; not a
  commit. Done, in the working tree. **Cut from it:** what each release from 0.9.1 to
  0.9.3 was; the lists of what the owner approved and when, with their quotes; the
  step-by-step account of the cache server's trials (kept in `topics/llvm-cache.md`,
  sections 8a to 8e); the commits made between releases; how the `ResourceWarning` and
  the ninja tests were chased. **Added:** the service's standard input and the cache
  server's declaration in "The system in one page" and a section of their own; how a
  trial with a Warden of its own is run; the order of a release's steps; four traps of
  this session. While it was being written the owner: "Other sessions have moved their
  pins to 0.9.4", read that day in both main checkouts (`modules/Warden` at `294e1b2`)
  and written into the file. Put with the report, which said that the file grew from
  453 lines to 495: commit it, with no release. The owner: "Commit, no release". Read
  as: one commit of the file and this record; no tag.
- **The session's own that was left unread stands** (2026-12-06, a new session). Asked
  what to pick up, with four options (the untried cases of a following width,
  recommended; which Warden a machine gets; the cache server's threads against the
  lanes; reading the three unread items), the owner chose: "Read my three unread
  items". Put one at a time, each with what it says:
  1. The wording of release 0.9.4 in `spec/README.md`: the two new rows of "What works"
     and the paragraph "This release". Said with it: the row names twinBASIC's LLVM
     cache server as what it was tried on, while section 6b names no product. Options:
     they stand (recommended); stand without the product's name; the full text first.
     The owner: "They stand". Read as: all three as written, the name included.
  2. The four choices in making `test_drover.Ninja` sound (the entry of 2026-12-05).
     Said with them: the old form was never shown to fail under a forced load. Options:
     they stand (recommended); stand, and `after == 4` is made independent of timing;
     stand, and the old form is shown failing. The owner: "They stand". Read as: the
     four as built; neither further piece of work is ordered.
  3. The session's notes in `topics/ninja-build-flake.md`: the note at its head and the
     two bullets of the check in its last section. Said with them: the second bullet,
     that `test_drover.Ninja` was not made sound, was out of date since 2026-12-05 and
     had not been corrected, an omission of the session's. Options: stand, and the
     bullet is corrected (recommended); stand as they are. The owner: "Stand, correct
     (c)". Read as: the notes stand, and that bullet is put in the past with what
     answered it; not a commit.
  Done, in the working tree: the bullet, which now names the commit `1fb31cc` and what
  it changed; `CLAUDE.md`, where the list of what the owner has not read is replaced by
  a line that nothing is marked proposed. No code changed and nothing was run. With
  this nothing of what was built is marked proposed.
  Put with the report: commit the three record files, with no release. The owner:
  "Commit, no release". Read as: one commit (`d7eb39d`); no tag. This word was written
  here only with the next entry, after that commit.
- **The untried cases of a following width are tried** (2026-12-06). After that commit
  the owner: "Go with following width trials." Read as: the first option put before, as
  it was put: two processes that follow in one job, and one beside a ninja build, in
  this repository only, on a trial Warden of its own; nothing run in a project, no
  change of code, no commit.
  Done: seven runs of the tests' stand-in (`fixtures/follow.py`) and a real ninja on a
  toy build, alone at width 8 and under a trial Warden of budget 8, each once, each
  with its output kept in `%TEMP%\lanes-follow-trial`; the trial Warden stopped, and no
  process or pipe of the trial left. A job of vitest-project's ran on the machine meanwhile; the
  stand-ins only sleep. **The session's choices, not asked first:** the widths (`[1,
  8]` and `[1, 6]`), the lengths, a build of 120 edges, and a fourth case added after
  the first results (an idle process first, a greedy one second).
  Found: nothing fails; the first of two to speak is told every lane and the other
  stays at its least width until the first ends, also when the first holds one lane
  and the second would use them; a ninja build that runs beside such a process has
  every token and the process its least width until the build ends. The reasons are
  by reading the code. The account is `topics/following-width.md`, section 12; it and
  `CLAUDE.md` (the open point, the folders left) are changed in the working tree, not
  committed. Whether the share is to be evened is put to the owner.
- **An evening of the share is drafted** (2026-12-06). Put with the trials' report:
  leave it recorded as a known limit until a project has such a job (recommended, since
  an evening under Warden was thought to need `dispatch.py`), or draft an evening. The
  owner: "Draft an evening". Read as: a design on paper; not the word to build it, and
  not a commit. **The recommendation's reason was wrong, and the session says so:** on
  reading the code, the evening can be Drover's alone, with no change of Warden.
  Done, in the working tree: `topics/following-width.md`, section 13, proposed and not
  built. **All of it is the session's.** Its four open points are put to the owner one
  at a time: where it is done (Drover only, recommended); what is evened (whole lanes,
  recommended); whether a ninja build takes part as an equal (recommended); the figures
  (a difference of two, one token at a time, `QUIET` as the wait).
- **The evening's four open points are answered** (2026-12-06). Put one at a time, each
  with its options and the recommended one first:
  1. Where: Drover only, or Warden's levels. The owner: "Drover only".
  2. What is evened: whole lanes (the unit's part and the tokens together), or tokens
     alone. The owner: "Whole lanes".
  3. A ninja build: as an equal, or it keeps what it has and gives only what it passes
     over. The owner: "As an equal".
  4. The figures (a difference of two; one token at a time; 0.5 s, `QUIET`, before a
     sibling is asked): they stand; or half the difference at once in place of one
     token; or they stand and the draft is built. The owner: "They stand". Read as: the
     three figures as the draft's, named as guesses; **not the word to build**, which
     was the third option and was not chosen.
  Read together as: section 13 of `topics/following-width.md` is the design the owner
  chose, on paper. Its other wordings (what "hungry" is, rules 1 to 5, what it costs,
  what would be built) were in the report and were not asked about one by one; they
  stay the session's until built and read. Done, in the working tree: section 13.7 and
  `CLAUDE.md`. Nothing is built.
  Put with the report: commit the trial's write-up, the draft and the records, with no
  release; or commit and then build. The owner: "Commit, no release". Read as: one
  commit of the three text files; no tag, and not the word to build.
- **The evening is to be built** (2026-12-06). Put after the commit `c39b34c`, with what
  it means: a change in `python/drover/run.py` only, in the working tree, with no
  restart of Warden; new tests in `Follows` and `Following`, each shown to fail on the
  code before, on a copy; the trial's seven runs again and the full suite, with their
  output kept; a report before any commit, and no release until one is named. The
  owner: "Build it". Read as: that, and no more.
  Done, in the working tree, not committed: `python/drover/run.py` (`_even` and what it
  needs; Warden unchanged); five tests, three in `test_drover.Follows` and two in
  `test_warden.Following`; a delay before its first word in `fixtures/follow.py`; the
  text of `spec/job-file.md` section 6c, which says "not yet in a release";
  `topics/following-width.md`, section 14; `CLAUDE.md`.
  **Where what was built differs from the draft the owner chose, all of it the
  session's and proposed until read** (section 14 has each with its reason):
  1. One unused lane is left with its build, where rule 1 had it give all it does not
     use: without it a lane goes to and fro for ever between a build that holds all of
     its one lane and a sibling.
  2. With two builds or more, a free lane goes first to one that has not shown it can
     use no more.
  3. A lane that came back for a hungry build starts the half second anew for every
     hungry build.
  4. Under Warden a hungry process that follows keeps one offer standing.
  5. A run alone with two builds or more looks at them every half second, not every
     second.
  6. A run alone dates a ninja build's tokens, as a run under Warden did.
  7. The trace still says "to the build" of a process that follows, against the draft:
     two tests read those words. And a run alone now says "1 token(s) back from the
     build" where it said "1 token back from the build".
  8. What "hungry" is in code, for each kind of build.
  9. The spec's wording in section 6c.
  Run, each with its output kept in the session's scratchpad: the five new tests on a
  copy of the code before (`git archive HEAD`, the two test files and the fixture
  copied over), where all five fail by their assertions, and on the new code, where
  they pass; the trial's cases again, three alone and four under a trial Warden, which
  was stopped; the Python suite, 178 tests, OK, one skipped, no `ResourceWarning`; the
  simulator, 31; node, 7. **After the suite ran, one assertion in each of two new
  tests was reworded** (so that it fails on the code before by its assertion and not
  by an `IndexError`); the two classes were then run again, 17 tests, OK, and the full
  suite was not. The session's first form of one test was wrong (it took a width told
  after the other process had ended for one told before) and was corrected.
  Not tried: three builds or more; two ninja builds; a second job arriving meanwhile; a
  ninja build in one long edge beside a process that follows; a real tool; WSL.
- **The nine choices in the evening as built stand** (2026-12-06). Put with the report:
  whether it stands that each build keeps one lane it does not use (the first of the
  nine), with the answers "It stands" and "All nine stand". The owner: "All nine
  stand". Read as: the nine of the entry above, the spec's wording of section 6c among
  them; not a commit, a release number or a tag. With it nothing of the evening is
  marked proposed.
  Put next: commit with no release (recommended), or release 0.9.5, which would run
  all three suites again on its tree. Said with it: the full Python suite ran before
  two assertions were reworded, and a plain commit rests on the runs as they are. The
  owner: "Commit, no release". Read as: one commit of the code, the tests, the spec's
  text and the records; no tag, no word to the project sessions, no restart.
- **The evening's untried cases are to be tried** (2026-12-06). After the commit
  `3fd390f` the owner: "Let's cover the cases of the evening that were not tried thus
  far." Read as: the cases section 14 lists as not tried (three builds or more; two
  ninja builds in one job; a second job arriving meanwhile; a ninja build in one long
  edge beside a process that follows; a real tool; inside WSL), in this repository,
  `%TEMP%` and WSL only, on a trial Warden of its own; nothing run in a project, so
  the real tool is one of this repository's own (`node/drover.mjs`, `follow()`), not
  vitest-project's vitest. Not read as the word to change code: what is found is reported.
  Done: eleven runs, each once, output kept in `%TEMP%\lanes-even-trial`; the trial
  Warden stopped. **The session's choices, not asked first:** the cases' widths and
  lengths; a build of one long edge and one of a long edge with thirty short ones; the
  second job as eight units of 2 s arriving at 6 s. The session's first start of the
  two-job case failed on its own quoting and was run again.
  Found (`topics/following-width.md`, section 15): three builds, two ninja builds, WSL
  and a second job arriving all work. **A defect of the session's in what it built:**
  under Warden the larger build can take its lane back once at the last step, seen in
  one run of six. A ninja build in a long edge keeps lanes it does not use, as
  designed. Two things in Warden that were there before, by the runs and by reading:
  a job with two builds falls below its share when another job arrives, and a lane
  freed for a sibling is granted a pass late.
  **Held by the session:** the real tool, which burns eight processors for some ten
  seconds outside the machine Warden's count, while jobs of vitest-project and wsl-project ran.
  Put to the owner. The write-up, `CLAUDE.md` and this record are changed in the
  working tree, not committed.
- **The take-back defect is to be mended** (2026-12-06). Put with the trials' report:
  mend it in `run.py` now, or record it only. The owner: "Mend it". Read as: that
  defect, in `run.py`, with a test shown to fail on the code before; not the ninja
  build's idle lanes, not Warden, not the real tool's run, and not a commit.
  Done, in the working tree: `run.py`, `_yields`, asked by the three places that make
  a token offer (a build makes none while a build of its job with fewer lanes goes
  without); one test in `test_warden.Following`, which watches the offers Drover
  makes, since whether Warden granted the lane back was a race. **The session's
  choices:** that the rule holds for any difference, not only at the last step; that
  the test watches the offers and not the widths. Run, each with its output kept: the
  test on a copy of the code before (`git archive HEAD`, the test file copied over),
  where it fails, and on the mended code, where it passes; then, on the final tree,
  the Python suite, 179 tests, OK, one skipped, no `ResourceWarning`; the simulator,
  31; node, 7. Not done: the trial's runs under Warden were not run again, so that the
  lane is no longer taken back rests on the test and on reading.
  Put with the report: commit the trials' write-up and the mending, with no release.
  The owner: "Commit, no release". Read as: one commit of the code, the test, the
  write-up and the records; no tag, no word to the project sessions. The two choices
  above were in the report and were not asked about apart; they stay the session's
  until the owner has read them.
- **The two choices in the mending stand** (2026-12-06). Put after the commit
  `30b4cb3`, each in a sentence: that a build makes no offer whenever one of its job
  with fewer lanes goes without, at any difference; that the test watches the offers
  Drover makes and not the widths. The owner: "They stand". With it nothing that was
  built is marked proposed. This entry was committed with release 0.9.5.
- **Release 0.9.5: an even share between a job's builds** (2026-12-06). Put after the
  mending's choices, as one of four things that could come next: the ninja build's idle
  lanes (recommended, so that one release would carry both); release 0.9.5; the real
  tool's run; the two findings in Warden. The owner: "Release 0.9.5". Read as: the
  release commit, the annotated tag `spec-0.9.5`, and telling `<session>` and
  `<session>`; not a restart of Warden, and not approval of the release's wordings.
  It carries the commits `3fd390f` (the evening) and `30b4cb3` (a build makes no offer
  while one of its job with fewer lanes goes without). No field is new, so it is a
  patch and the text stays version 0.9.
  Done: the release's edits (the numbers; in `spec/README.md` the status, "This
  release", and in "What works" a row for the even share; `spec/job-file.md` section
  6c, "since release 0.9.5"; a bullet in `topics/design-server.md` section 4.5; the
  root `README.md`, `python/README.md`, `CLAUDE.md`); then the full runs on the
  release's tree, each with its output kept and its count read before the commit
  (Python 179, OK, one skipped, no `ResourceWarning`; the simulator 31; node 7); then
  the commit and the tag. **The session's wordings in it, for the owner to read:** the
  new row of "What works", among them its sentence on what changes for a job file
  written before and its sentence on a ninja build in one long edge; the paragraph
  "This release"; the bullet in the design. **Warden's code did not change, and the
  Warden on this machine is not restarted:** it is release 0.9.4, so a Drover of
  release 0.9.5 under it says that its Warden is older, and lacks nothing by it.
  Whether to restart it is put to the owner apart. Not pushed.
  After the tag (`1140e9c`): `<session>` and `<session>`, the only two sessions
  listed, were each told by a message that stands on its own; both reached the
  sessions' inboxes, and neither had answered when this was written. This paragraph
  is in the working tree, not in the release's commit.
- **2026-12-06, the machine's Warden restarted as release 0.9.5: "Restart when safe".**
  Put as "Restart the machine's Warden as release 0.9.5, when it is safe?", with "Not
  needed" (recommended: Warden's code did not change, a restart only ends the warning)
  and "Restart when safe". The owner chose the restart, against the recommendation.
  Read as: the restart by the procedure in `CLAUDE.md` (both sessions asked to let
  their jobs finish and start none, zero jobs in `status`, then `--stop` and
  `--background` from this checkout, the release checked, both sessions told), and
  "when safe" as: no job is ended for it and none is hurried; the session waits.
- **2026-12-06, the restart without wsl-project's answer: "Restart now".** vitest-project had
  said it holds (and had ended its own hung job J-45), `status` showed zero jobs, and
  `<session>` had not read the request. Put as "Restart now without
  wsl-project's answer, or wait for it?", with "Wait for it" (recommended) and
  "Restart now"; the owner chose the restart, against the recommendation. Read as:
  this one step of the procedure is let go this once, the rest of it stands.
  Done: process 14732 stopped with zero jobs, process 41044 started from this
  checkout, `status` says release 0.9.5, budget 12; both sessions told.
- **2026-12-06, the session's wordings in release 0.9.5: "They stand".** Put as "Do my
  wordings in release 0.9.5 stand?", with "They stand" and "Show them first". They
  are: the row "An even share between a job's builds" of "What works" (with what
  changes for a job file written before, and the sentence on a ninja build in one
  long edge), the paragraph "This release" in `spec/README.md`, and the bullet in
  `design-server.md` section 4.5. Nothing is marked proposed.
- **2026-12-06: "Commit, no release"**, for the record of the restart and of the
  words above, and the line in `CLAUDE.md` that the machine's Warden is 0.9.5.
- **2026-12-06, what comes next: "Real-tool trial".** Put with four of the open
  points: the real-tool trial of the even share (recommended), a ninja build's idle
  lanes, Warden's two findings, and which Warden a machine gets. Read as: the two job
  files in `%TEMP%\lanes-even-trial` are run, alone and under a trial Warden of its
  own, after a check that the machine is quiet; nothing is built.
- **2026-12-06, the trial and a busy machine: "Keep waiting".** For nine minutes the
  machine was not quiet (wsl-project's and vitest-project's jobs on all 12 lanes). Put as "Keep
  waiting for a quiet machine, or run the trial beside the projects' jobs?", with
  "Keep waiting" (recommended) and "Run beside them". Read as: a script watches for
  zero jobs under Warden and a low load and runs the trial then, and it is not run
  beside a project's job.
- **2026-12-06, reversed while the script waited: "Run the trial. Quiet machine is not
  gonna happen today I'm afraid."** Read as the owner's word to run the real-tool
  trial beside the projects' jobs, both runs (alone, and under a trial Warden of its
  own), once each; what the machine was doing at the time is written beside the result.
- **2026-12-06, a real tool's dips: "Mend in Drover".** The trial found that a real
  tool does not come to an even share (`following-width.md` section 16). Three ways
  were put: in Drover (recommended), in `follow()` of `node/drover.mjs`, in the
  spec's text only. Read as: Drover is changed so that a short dip of `held` neither
  ends a build's going without nor takes back what was asked of the larger; with
  tests shown to fail on the code before; no release and no commit by this word. The
  figure for "short" and the rest of the how are the session's, to be listed.
- **2026-12-06, the real tool on the mend: "Run it now".** Put as "Run the real-tool
  trial on the mend now, beside the projects' jobs?", with "Run it now" and "Not
  now". Read as: the same two runs as before, once each, beside whatever runs.
- **2026-12-06, the session's five choices in the mend of the dips: "They stand".**
  They are in `following-width.md` section 17: the figure 0.25 s; a dip has no depth;
  one mechanism for both faults; a build that goes without is counted as having no
  unused lane; the spec's text unchanged. Nothing is marked proposed. The mend is
  in the working tree, in no release and not committed.
- **2026-12-06: "Release 0.9.6"**, chosen over "Commit, no release" (recommended). It
  covers the commit, the tag `spec-0.9.6` and telling both project sessions; not a
  restart of Warden, whose code does not change. A patch: no new field, the text
  stays at version 0.9.
- **2026-12-06, the spec's text on a dip: "One sentence in 6c"**, chosen over "Table
  and notes only". Section 6c says that a process which goes without and for under a
  quarter of a second holds less than it was told still goes without. The figure is
  then part of the text.
- **2026-12-06, a lone process that follows, and the release: "Mend it first, then
  0.9.6"**, chosen over "Release 0.9.6 now, as ordered". While the release was being
  made, vitest-project reported (its phase 405, its account) that a lone process that follows,
  once narrowed to one lane, is never offered a lane again under Warden; the session
  read `run.py` and found it so, and had not run it. Read as: the mend in Drover, a
  test shown to fail on the code before, the session's choices listed, and then both
  mends released as 0.9.6. Nothing is committed or tagged before.
- **2026-12-06, release 0.9.6 made.** On the release's tree: Python 182 tests, OK, one
  skipped, no `ResourceWarning`; the simulator 31; node 7. Each of the three new
  tests fails on a copy of the code before. The session's, not yet read by the owner:
  its four choices in the mend of the lone process (`following-width.md` section 18)
  and its wordings in the release (the two additions to rows of "What works", the
  paragraph "This release", the sentence in `job-file.md` section 6c, the two new
  bullets of the system page in `CLAUDE.md`). Warden on the machine stays as it is,
  release 0.9.5; not pushed.
  After the tag (`006c982`): `<session>` and `<session>` were each told by a
  message that stands on its own; both reached the sessions' inboxes. The tool noted
  that each name now belongs to a session it had not written to before. This
  paragraph is in the working tree, not in the release's commit.
- **2026-12-06, the session's choices and wordings in release 0.9.6: "They stand".**
  Put as "Do my four choices and the wordings in release 0.9.6 stand?", with "They
  stand" and "Show them first". The four choices are in `following-width.md`
  section 18; the wordings are those listed in the entry before. Nothing is marked
  proposed.
- **2026-12-06, what comes next: "Ninja's idle lanes".** Put with four of the open
  points: a ninja build's idle lanes (recommended), Warden's two findings, which
  Warden a machine gets, and believing a process that follows. Read as: in Drover
  only, a ninja build that has printed no status line for a while has its semaphore
  looked into also when a build of its job goes without, and the tokens it passed
  over go to that build; with a test shown to fail on the code before; no release
  and no commit by this word. The how is the session's, to be listed.
- **2026-12-07, the look tried on two ninja builds: "Try two ninja builds in the
  scenario you have not tried."** Said after the report of the look, in which "two
  ninja builds of which one is in long edges" stood as not tried. Read as: a trial
  on the real ninja of two ninja builds in one job, one of them in a long edge,
  alone and under a trial Warden of its own, beside the same on release 0.9.6; no
  change of code, no commit and no release by this word, and no word yet on the
  eight proposed choices. Tried so, and with a second case of the session's own
  (short edges first, then the long one): `following-width.md` section 19, its last
  part.
- **2026-12-07, the eight choices in the look: "I approve the 8 choices. Please try
  with real cmake now please."** Put after the two-ninja trial as "Do the eight
  choices in the look stand, or do you want any of them changed first?". Read as:
  the eight choices of `following-width.md` section 19 stand, and nothing of the
  look is marked proposed; and a trial of the look on a build that CMake made, the
  case that brings its manifest up to date first included (choice 3's cost, until
  now by reasoning). No commit and no release by this word.
  Tried on the same day, on a project CMake made for ninja and MSVC:
  `following-width.md` section 19, its last part. Choice 3's cost is measured there.
- **2026-12-07, release 0.9.7: "Commit with a release please."** Put after the CMake
  trial as "Do you want this committed, and if so with a release (0.9.7) or
  without?". Read as: the look into a quiet ninja build's semaphore is committed and
  tagged `spec-0.9.7`, and both project sessions are told; no restart of Warden, whose
  code did not change. A new patch, because no field is new. The session's wordings in
  the release, proposed until the owner has read them: one sentence in
  `spec/job-file.md` section 6c ("A ninja build that has printed no status line for
  half a second, as one in long edges has not, counts as not using the tokens that
  lie untaken in its semaphore, and as going without only if none lies there"); the
  addition to the row "An even share between a job's builds" of "What works", which
  also names the cost for a build that runs CMake again first; the status and "This
  release" in `spec/README.md`; and the root `README.md`. The sentence in 6c was
  added without asking, after the owner's "One sentence in 6c" for release 0.9.6.
  After the tag (`87bf842`, `spec-0.9.7`): the three suites passed on the release's
  tree with no `ResourceWarning`; `<session>` and `<session>` were each sent the
  release note. This paragraph and the entry below are in the working tree, not in
  the release's commit.
- **2026-12-07, the wordings of release 0.9.7: "They stand".** Put as "Do the
  wordings of release 0.9.7 stand?", with "They stand" and "Show them first", after
  the report had quoted the sentence in 6c and named the others. Nothing is marked
  proposed.
- **2026-12-07, what comes next: "Cache server's threads".** Put with four of the
  open points, after the session said that no project yet runs two builds in one job
  and that it would turn to something a project feels: the cache server's threads
  against the lanes (recommended), the slow start of the even share under Warden,
  Warden's two findings, and which Warden a machine gets. Read as: measure what the
  LLVM cache server's own threads cost on an LLVM build of real size. This word
  starts the reading and the plan; what is run, on which project and beside what,
  is put to the owner before anything is run.
- **2026-12-07, the cache server's threads measured: "Run it".** Put as "Run the
  cache server measurement as proposed?", with "Run it" (recommended) and "One
  build only". What was put: `tblaunch.exe build <project> --llvm --arch win32 --ide
  <BETA 1052> --out %TEMP%\lanes-llvm-trial\... --json` from the worktree
  `wsl-project-tbLaunch`, on its generated projects `big-30x40`, `big-100x100` and
  `big-300x30`; the lease holder as a service under a trial Warden, with 1 and with 4
  threads, fresh for each run; each project alone (case A) and the two large ones at
  once (case B); about ten builds. It writes `%TEMP%` only. The risk put: the trial's
  server is on the machine-wide pipe, so another session's LLVM build would use it
  and would fail if the server ended under it; the machine is checked just before
  each case. Read as the word for exactly that, beside whatever a project starts
  meanwhile.
  Run so on the same day: ten builds, all passed. `llvm-cache.md` section 8f has the
  figures. The load was not low before three of the runs (59, 40 and 29 %), from
  something outside Warden.
- **2026-12-07, how the lanes count the cache server: "A service holds lanes".** Put
  after the measurement (`llvm-cache.md` section 8f) with four options: a service
  holds lanes, by a new field that Warden counts against the budget while any job
  holds the service (recommended, "I would draft it for you first, not build it");
  each LLVM build takes a width of 4; leave the server uncounted at 4 threads, in the
  four processors the budget leaves free; keep 1 thread. Read as: the direction is
  chosen, and a draft is written and put to the owner. Nothing is built, and no
  field is added to the text, by this word.
- **2026-12-07, when a service's lanes count: "While a unit uses it".** The draft's
  first open point (`services.md`, "A service that holds lanes"), put with three
  options: while a unit that names the service runs, by a field `uses` on a unit
  (recommended); while a job holds the service, its whole run; by the service's
  measured CPU time. Read as: the lanes count from the start of the first unit that
  names the service to the end of the last, and a unit gets a field for it. The
  field's name and where it may stand are the session's, proposed. Nothing is built.
- **2026-12-07, a service's lanes that are not free: "Let the service definition
  specify which of the two behaviors (wait vs start at once with overshoot) should be
  used for the service. For the LLVM cache, select start at once."** The draft's
  second open point, put with two options: the unit waits until its own lane and the
  service's are free (recommended), or it starts at once and the lanes in use stand
  above the budget until running units end. The owner took neither as the rule and
  made it the declaration's to say; this goes against the recommendation for the
  cache server. Read as: a service's declaration says which of the two holds for it,
  and the cache server's says start at once. Not said, and the session's, proposed:
  the field's name and values (`"busy": "start"` or `"wait"`), and which holds
  when the declaration says neither (`wait`, since it never exceeds the budget).
  Nothing is built.
- **2026-12-07, the draft's remaining proposals: "They stand, build".** Put as "Do the
  draft's remaining proposals stand, so that I can build it?", with "They stand,
  build" and "One at a time", after the report had listed ten: the names `lanes`,
  `busy` (`start` or `wait`) and `uses`; `wait` when a declaration says neither; the
  service's lanes off the top, charged to no job; the unit's own lane stays; two jobs
  that say different `lanes`; a server that was there first; a run alone; an older
  Warden, for which Drover warns; a count above the budget refused; `status`. Read
  as: those ten stand, and the draft is built, with tests and simulator scenarios
  shown to fail on the code before. Not covered by this word: a commit, a release, a
  restart of the machine's Warden. What the building decides beyond the ten is the
  session's, to be listed.
  Built so on the same day, in the working tree: `services.md`, "As built", which
  lists ten things the building decided beyond the owner's ten, proposed. The text
  is version 0.10, not yet in a release.
- **2026-12-07, what the building of a service's lanes decided: "They stand".** Put
  as "Do the ten things the building decided stand?", with "They stand" and "One at
  a time", after the report had listed the ten of `services.md`, "As built". Read
  as: those ten stand. Not covered: the wording of the text in `spec/`, which the
  report did not quote and which stays proposed; a commit; a release; a restart of
  the machine's Warden; a trial on a real build. Said with it: two full runs of the
  Python suite each had one failure, a different test each time, with the machine at
  93 % load, and both tests pass alone; no full run has passed on this tree yet.
- **2026-12-07, the wording of version 0.10's text: "The wording is approved."** Said
  after the session had named where the text is (`spec/job-file.md` section 6b, "A
  service that holds lanes", the rows for `lanes`, `busy` and `uses`, and the
  paragraph under "Versions" in `spec/README.md`) and that it stayed proposed. Read
  as: that wording stands, and nothing is marked proposed. Not covered: a commit, a
  release, a restart of the machine's Warden, a trial on a real build.
  After it: a third full run of the Python suite passed whole (193 tests, one
  skipped, no `ResourceWarning`), with three projects' jobs on all twelve lanes and
  the load at 82 %; the machine did not come quiet in the forty minutes waited.
- **2026-12-07, a service that holds lanes: "Commit w/o release, then try on a real
  build if you can."** Put as "Commit a service that holds lanes, with or without a
  release?", with "Commit, no release" (recommended) and "Release 0.10.0"; the
  report had said that a trial on a real build needs its own word. Read as: the
  seventeen files are committed with no tag, and the trial the session had described
  is run: `tblaunch build --llvm` of wsl-project's generated `big-100x100`, from the
  worktree `wsl-project-tbLaunch`, through the lease holder as a service with
  `"lanes": 4` and `"busy": "start"` beside filler units, under a trial Warden,
  writing `%TEMP%` only, beside whatever the projects run. "If you can" is read as:
  not if a twinBASIC process or a cache pipe of another session's is there.
  Committed as `5792ce1`, and tried on the same day: `services.md`, "Tried on the real
  cache server". It counts as built, and it found a fault of the session's in the
  checker (a process with `uses` took its service's name), mended after the commit.
- **2026-12-07, a service's lanes, the rest: "Try everything you listead as still not
  tried."** Said after the report had listed four things: Drover's message under an
  older Warden; two jobs that say different `lanes` for one `version`; a job of fixed
  width; a service's lanes beside a ninja build or a process that follows. Read as:
  each is tried, as a test with a stand-in service where a test can show it, and
  under a Warden of release 0.9.7 from a copy for the first; nothing is run in a
  project. A fault that a trial finds is mended and said. No commit and no release
  by this word.
  Tried so on the same day: six tests more in `ServiceLanes`, and a run under a real
  Warden of release 0.9.7. Nothing was at fault; `services.md`, "The rest, tried".
- **2026-12-07: "Commit, no release. Then try what's still not tried."** Said after
  the report of the six further tests, which listed as still not tried: a service that
  says `wait` on the real cache server, three or more jobs on one service, and a
  service's lanes beside the real ninja. Read as: the tests and the records are
  committed with no tag, and those three are tried, the first by one more `tblaunch
  build --llvm` under a trial Warden as before, the others as tests. Before the
  commit: the full run that was under way had one failure, in the session's own test
  of a service that says `wait`, which went by a time and met a service that started
  slowly on a busy machine; it and its twin now go by which units had ended, and the
  next full run passed (199 tests, one skipped, no `ResourceWarning`).
  Tried so on the same day, with nothing at fault: `services.md`, "The last three,
  tried".
- **2026-12-07, release 0.10.0: "Release 0.10.0".** Put as "Commit the three tests
  and the records, with no release?", with "Commit, no release" and "Release
  0.10.0", after the last three cases had been tried and all three suites had passed.
  Read as: a service that holds lanes is committed and tagged `spec-0.10.0`, a new
  minor because the text has new fields, and both project sessions are told. Not
  covered: the restart of the machine's Warden, without which no job's service has
  its lanes counted; it is put to the owner. The session's wordings in the release,
  proposed until the owner has read them: the root `README.md`; and in
  `spec/README.md` the status, the addition to the row `services` of "What works",
  and "This release".
  After the tag (`75d8479`, `spec-0.10.0`). The suites on the release's tree: the
  first run of the Python suite had one error, in
  `test_drover.Follows.test_one_that_uses_one_lane_gives_the_rest_to_one_that_would_use_them`
  (the first process was never told seven lanes), a test of release 0.9.5's even
  share that the release does not touch; it then passed five times of five alone,
  and the second full run passed whole (202 tests, one skipped, no
  `ResourceWarning`; 36 scenarios; 7 Node tests). The first run's kept output was
  overwritten by the second, a slip of the session's: one file for each run is the
  rule. `<session>` and `<session>` were each sent the release note; the second
  is a new session under that name. A session `<session>` is listed too and was not
  told: the word covers the two project sessions. This paragraph is in the working
  tree, not in the release's commit.
- **2026-12-07, the machine's Warden as release 0.10.0: "Restart when safe".** Put
  as "Restart the machine's Warden as release 0.10.0 when its jobs have finished?",
  with "Restart when safe" (recommended) and "Not yet". Read as: the restart is done
  as `CLAUDE.md` has it: both project sessions are asked to let their jobs finish,
  to start none and to say so; `status` is checked for zero jobs; then
  `bin\warden.cmd --stop` and `--background` from this checkout; and both are told
  it is up. "When safe" is read as: not before both have said they hold and `status`
  shows no job.
  Done so on the same day. `<session>` and `<session>` each answered that they
  hold (their account); `status` showed no job; process 8172 (release 0.9.5) stopped
  at 18:34:52 with no job under it, and process 40772 started at 18:34:53 from this
  checkout and says release 0.10.0, of version 0.10, budget 12, the settings as they
  were. Both were told it is up. Said by them and not read here: vitest-project's pin is at
  `spec-0.9.7`; wsl-project has a leftover folder `.claude/wsl-project-r2f3` to
  delete.
- **2026-12-07, the wordings of release 0.10.0: "They stand, commit".** Put as "Do
  the wordings of release 0.10.0 stand, and may I commit the records with no
  release?", with "They stand, commit" and "Show them first". The wordings are those
  listed in the release's entry. Read as: they stand, nothing is marked proposed,
  and the records of what followed the tag and of the restart are committed with no
  tag. Not answered, and left: whether the session `<session>` is told of the
  release.
- **2026-12-07, the docs session: "<session> is not using Warden/Drover yet. I'll let
  you know when it will."** Said to the open question whether that session is told
  of release 0.10.0. Read as: it is not told of releases and not asked to hold for
  a restart, until the owner says that it uses Lanes. A held step: a later general
  word does not let it go.
- **2026-12-07, what comes next: "Which warden a machine gets. Also make sure that the
  running warden is 0.10.0, otherwise coordinate to restart the new version."** Put as
  "Which open point should we take up next?", with "Which Warden a machine gets"
  (recommended), "The even-share test that failed once", "Two builds in one job, in
  Warden" and "A service that dies while held". Read as: the open point "Which Warden
  a machine gets" is taken up, beginning with its design question put to the owner;
  and the running Warden is checked, with a restart by the procedure in `CLAUDE.md`
  ordered only if it is not release 0.10.0. Checked at once: process 40772 says
  release 0.10.0, of version 0.10, no job under it. No restart was needed and none
  was done.
- **2026-12-07, which Warden a machine gets: "Both (Recommended)".** Put as "How
  should a machine get the right Warden: a start at logon from this checkout, a newer
  run replacing an idle older Warden, both, or neither?", with "Both" (recommended),
  "Start at logon only", "Replace when idle only" and "Leave it as it is". Read as:
  an entry that starts Warden at logon from this checkout, and a Drover that finds an
  older Warden with no job and no service under it has it stop and starts its own;
  the logon entry first, then the replacement. Not yet said, and to be asked: how the
  logon entry is made (it is a setting outside this repository, the owner's), and the
  replacement's rules.
- **2026-12-07, the logon entry: "Startup file, I write it (Recommended)".** Put as
  "How should the logon entry that starts Warden (bin\warden.cmd --background from
  <checkout>) be made?", with "Startup file, I write it"
  (recommended), "Startup file, you make it", "A Run key value" and "A scheduled
  task". Shown with it: the file `lanes-warden.cmd` in the owner's Startup folder,
  beside the owner's own `subst-auto.bat`, with the one line `call
  <checkout>\bin\warden.cmd --background`, written through a
  process started outside the app and read back. Read as: the session writes that
  one file and nothing else outside the repository.
  Done so on the same day, at 18:51: the file is `%APPDATA%\Microsoft\Windows\Start
  Menu\Programs\Startup\lanes-warden.cmd`, 60 bytes, its one line `@call
  <checkout>\bin\warden.cmd --background` (the `@` is the session's
  own, so that the line is not echoed). Run once through a process outside the app,
  its output kept in `%TEMP%\lanes-logon-try.txt`: it found Python and the running
  Warden (process 40772, release 0.10.0) and started nothing. Not tried: a logon
  itself. To know: it starts what this checkout holds at that moment, a tree with
  work in progress included.
- **2026-12-07, a newer run replaces an idle older Warden: "They stand, build
  (Recommended)".** Put as "Do the eight proposed rules for a newer run replacing an
  idle older Warden stand, so that I build it?", with "They stand, build"
  (recommended), "Also on named pipes" and "Change something else". The eight rules,
  the session's own until this word: (1) a `run`, never `status`, that finds a
  Warden of a release older than its own Drover with no job under it, no service
  running and no stop asked; (2) Drover says one line, asks it to stop, waits for it
  to go and starts one from its own checkout, by the path a run takes for a Warden
  that is stopping (owner, 2026-12-04); (3) never a Warden of the same or a newer
  release; (4) a service still running keeps the Warden, and the run goes under it
  with the warning; (5) a Warden too old to know the stop request is left; (6) a job
  that arrives between the look and the stop is let finish, and the replacing run
  waits for it; (7) only on the machine's usual pipe, never on one named by
  `WARDEN_PIPE` or `--pipe`; (8) no new field and no new message, so a patch release
  if it is released. Read as: the rules stand and it is built, with no commit and no
  release until the owner's word.
- **2026-12-07, release 0.10.1: "Release 0.10.1".** Said to the report of what was
  built, whose question was "Commit what was built, with or without a release?", with
  "Commit, no release" and "Release 0.10.1". Read as: the commit, the tag
  `spec-0.10.1` and telling both project sessions (`<session>`, `<session>`; not
  `<session>`, which is held). Not read as: a restart of the machine's Warden, which
  stays release 0.10.0 and whose code did not change; nor approval of the session's
  own choices, which stay proposed: (1) `run()` has an argument `replace`, for the
  tests, and the command line has no option; (2) a run asks once; (3) the line a run
  says when it replaces a Warden; (4) the new end of the warning under an older
  Warden; (5) the `@` in the Startup file; (6) the wordings in `spec/README.md`,
  `python/README.md`, `topics/which-warden.md` and `CLAUDE.md`. Told with the report
  and to know: a run of release 0.10.1 on the usual pipe that finds the machine's
  Warden of release 0.10.0 idle replaces it, from that run's checkout.
  Done so on the same day: the three suites on the release's tree (Python 206 passed,
  one skipped, no `ResourceWarning`, 419 s; the simulator 36; Node 7; each output
  kept), then the commit `7f0590e` and the annotated tag `spec-0.10.1`. `<session>`
  was told (a new session under that name, the tool says). Two sessions carry
  wsl-project's name, `<session>` and `<session>`, so neither was told and
  the owner was asked which is the one to tell.
- **2026-12-07, which wsl-project session is told: "<session>. The other session
  (21) works on the launcher itself and doesn't use Warden yet."** Put as "Which is
  told of release 0.10.1?", with "Both" (recommended), "<session>" and
  "<session>". Against the recommendation. Read as: `<session>` is the one
  told of releases and asked to hold for a restart; `<session>` is neither, as
  `<session>` is not, until the owner says it uses Lanes. `<session>` was told
  of release 0.10.1 at once.
- **2026-12-07, the choices of release 0.10.1: "They stand, commit".** Put as "Do the
  six choices stand, and may I commit the records with no release?", with "They
  stand, commit" and "Show them first". The six are those listed in the release's
  entry. Read as: they stand, nothing is marked proposed, and the records of who was
  told are committed with no tag.
- **2026-12-07, what comes next: "Try the replacement for real (Recommended)".** Put
  as "Which open point should we take up next?", with "Try the replacement for real"
  (recommended), "The even-share test that failed once", "Two builds in one job, in
  Warden" and "A service that dies while held". Shown with it: a one-unit job run
  from this checkout on the usual pipe while the machine's Warden of release 0.10.0
  is idle, which should be replaced by one of release 0.10.1; it touches the
  machine's Warden, and only when no job is under it. Read as: the word for that run
  and no more.
  Not run, because it had happened by itself: Warden's log shows that at 19:33:33,
  five seconds after the last job under it had ended, the Warden of release 0.10.0
  (process 40772) was asked to stop with no job under it and stopped, and at 19:33:34
  one of release 0.10.1 (process 20472) was listening, with the settings file; its
  first job, in the same second, was `vitest-project:test`, and vitest-project's pin was then at
  `7f0590e`, the tag `spec-0.10.1`. Jobs of wsl-project ran under the new Warden
  from 19:33:52. Read here and not seen: the line vitest-project's Drover said, and from which
  checkout the new Warden was started (by the code, that run's own). The one-unit
  job file written for the run is left in `%TEMP%\lanes-replace-trial`, unused.
- **2026-12-07, tblaunch's port: "FYI, `tblauncher` is now being ported to
  Drover+Warden by the `<session>` session."** Said unasked. Read as: a fact for
  this session to know; tblaunch (the worktree `.claude\wsl-project-tbLaunch`) is
  being ported in that session, which this session neither starts nor coordinates.
  Not read as the word that lets go the held step for `<session>` ("doesn't use
  Warden yet"): whether it is now told of releases and asked to hold for a restart
  was asked of the owner.
- **2026-12-07, `<session>` is told from the next release: "Yes, from the next
  release".** Put as "Now that it is porting tblaunch, is it told of releases and
  asked to hold for a restart from now on?", with "Yes, and tell it now"
  (recommended), "Yes, from the next release" and "Not yet". Against the
  recommendation in the timing. Read as: the held step for `<session>` is let
  go; it is told of the next release and asked to hold for the next restart, with
  `<session>` and `<session>`; nothing is sent to it before that. `<session>`
  stays held.
- **2026-12-07, one definition of a shared service for every project: "I'm concerned
  that the various sessions that use tbbroker and the LLVM cache server - `<session>`
  and `<session>[01]`,will have mismatched or differently-named service entries
  in their jobfiles. We'd need to give all those sessions a common definition to go
  with, perhaps make it a part of the spec, or have a separate shared service spec we
  keep?"** Said unasked. Read as: a concern and a question of form, not yet an order
  to build; the session answers with what is built, what weighs and the forms it
  could take, and asks.
  Put to the owner: four forms, (1) a machine catalogue that Warden owns, beside the
  settings, named by job files; (2) a catalogue in this repository, shipped with the
  submodule; (3) text only, a page in `spec/` with the JSON to copy; (4) text and a
  guard in Warden; with (1) recommended and (3) as a stopgap. The owner, in place of
  an answer: "Let's remember that Warden+Drover will have to be used by anyone who
  builds our repositories. I.e. eventually it'll have to make its way into tbdocs,
  once that gets ported over. I might end up making the repo public at that point.
  But still, #1 works perfectly for an isolated user on one machine. For different
  users, or for one user on different machines, they'd need to seed the file. And
  that's basically what #3 does, except there's no seeding, just reading. What do
  you think?" Read as: a new weight, that a clone on another machine or by another
  user must work with nothing seeded, and a question; no form is chosen yet. The
  session's recommendation of (1) is withdrawn on that weight.
- **2026-12-07, shared services are defined in this repository: "Yes, draft it. Note:
  I still want individual job files to be able to declare their unique servers. But
  server configurations we clearly use across the repositories will come from this
  repo."** Put as "Shall the definitions live in this repository, named by job
  files, with a page to copy from first?", with "Yes, draft it" and "Text only",
  after the session's account: one file per shared service here, as part of the
  spec; a job file names the service and Drover expands the name from its own
  checkout, so that Warden does not change and nothing is seeded; until Drover can,
  the same files are the text to copy; a changed definition changes its `version`;
  machine facts are found or defaulted, with an override that is no seed; the
  holder program may have to move here. Read as: a draft is ordered, not a build;
  a job file keeps the full declaration of section 6b for a service of its own, and
  naming one from this repository is added beside it, not in its place; which
  services are "clearly used across the repositories" is the owner's to say, the
  LLVM cache server and tbbroker being the two named so far. First, reading only:
  what the projects declare today and how each finds the twinBASIC install.
  A reading agent's report on vitest-project (its account, by search of the checkout; not
  checked here): no job file declares a service or says `uses`, and the project uses
  neither tbbroker nor the LLVM cache server today. Told to the owner as differing
  from "the various sessions that use tbbroker and the LLVM cache server". The owner:
  "vitest-project doesn't use them yet, but it will at some point, especially the broker for
  private-desktop testing." Read as: vitest-project is a coming user of both, tbbroker first,
  so the definitions are drafted for a project that has nothing of twinBASIC in it.
  Drafted on the same day as `topics/shared-services.md`, after three reading agents
  had gone through wsl-project and its worktrees, vitest-project and the docs repository
  (nothing run, nothing edited there). Checked here by reading: tbLaunch's
  `jobs/landing.job.json` and its two holder programs, and `llvm_lease.mjs`. The rest
  of what the draft says of the projects is the agents' account. Nine choices in the
  draft's section 4 are the session's own and were put to the owner.
- **2026-12-07, the draft of shared services: "Everything stands. However, we'll need
  to make some more decisions. `tbdocs` (`<project>`) has the
  broker as an executable. We'll need to import that executable, and our service
  definition will point to our own copy. It is my job to keep the broker up-to-date
  here, so no worries there. As for the cache server, an exe that can find the
  latest tB install on the machine and launch its compiler in cache server mode
  would be desirable. I will be working to implement it in another session, and
  would let you know when it's ready. What do you think?"** Put as "Do the nine
  choices in the draft stand, so that I build stage 1?", with "They stand, build"
  and "Change something". Read as: the nine choices of
  `topics/shared-services.md` section 4 stand, with two of them changed by what
  follows: the broker's program is the docs repository's built executable, imported
  here and kept current by the owner, and the definition runs this repository's
  copy (choice 4 said: installed only if none is there); the cache server's program
  will be an executable the owner writes in another session, which finds the newest
  install and starts its compiler as the cache server (choice 3 said: Node.js,
  copied). A held step: nothing of the cache server's definition is built until the
  owner says the executable is ready. Not read as the word to build the broker's
  part yet: the owner asked what the session thinks, and it answers first.
- **2026-12-07, the broker's holder: "A python holder is a fine temporary workaround.
  Go for it."** Put as "Will tbbroker.exe get a \"hold\" verb, or do I write a small
  Python holder around it?", with "Python holder" (recommended) and "A hold verb",
  after the session's account: an executable is a service as it is if it looks
  before it starts, prints one line when ready, stays while its standard input is
  open, exits non-zero if the server goes away and needs nothing beside itself; the
  broker should not run from inside a project's checkout, where a running executable
  would block the pin from moving, so the holder runs a copy in a folder of
  Warden's. Read as: the word to build stage 1 for tbbroker: the docs repository's
  built executable imported here, a holder in Python, the definition and the page;
  the holder is temporary, until the executable can hold by itself. The cache
  server's part stays held.
  Built on the same day, not committed: `services/tbbroker/` (the executable copied
  from the docs repository's `scripts/broker/Build/tbbroker_win32.exe`, SHA-256
  `f955c7f6...38d3`; `hold.py`; `service.json`; `VENDORED.md`), `services/hashes.json`,
  `spec/shared-services.md`, six tests. A trial under a Warden of its own, on pipes
  of its own, settled the draft's open point: a broker the service started still
  served after the service and that Warden had gone. The session's seven choices in
  what was built are in `topics/shared-services.md` section 6 and were put to the
  owner.
- **2026-12-07, release 0.10.2: "Stand; commit and release 0.10.2."** Put as "Do the
  seven choices stand, and how should this be committed?", with "commit, no release"
  and "release 0.10.2". Read as: the session's seven choices in
  `topics/shared-services.md` section 6 stand; the commit, the tag `spec-0.10.2` and
  telling the project sessions that use Lanes, now three: `<session>`, `wsl-project
  20` and, from this release on as the owner said, `<session>`; not
  `<session>`. Not read as a restart: neither program changed, and the machine's
  Warden of release 0.10.1 lacks nothing. To know: a run of release 0.10.2 on the
  usual pipe that finds that Warden idle replaces it, by release 0.10.1's rule.
  Done so on the same day. The suites on the release's tree, each output kept: the
  first Python run failed in one test, `test_drover.Run.
  test_a_limit_ends_one_unit_and_the_others_are_run_again` (exit code 2 where 1 was
  expected), while three project jobs filled the machine's twelve lanes; it is a
  test that has failed under load before, passed three times of three alone, and no
  program changed in this release. Nothing was committed on that run. The second
  full run: 212 passed, one skipped, no `ResourceWarning`, 447 s. The simulator 36,
  Node 7. Then the commit and the annotated tag `spec-0.10.2`, and the three
  sessions were told.
- **2026-12-08, how a session makes load: "40 busy processes? We can't have that many,
  this system has only 16 cores. I hope those processes run under Warden", and then
  "This system gets busy all by itself plenty of times. If you want to ensure all CPUs
  are in use, run lots of CPU-spinning units, say 10s long, under Warden."** Not put as
  a question: the owner's word on what the session had done. Looking into a test that
  failed twice in full runs (`test_drover.Run.
  test_a_limit_ends_one_unit_and_the_others_are_run_again`), the session had started 40
  busy Python processes at normal priority for about seven minutes, and then 24 below
  normal priority for about 80 s, all outside Warden and without asking, while a
  wsl-project job ran. Read as a rule: a session starts no bare process to load the
  machine. Load, when a trial needs it, is a job of many units that each spin a
  processor for about ten seconds, run under Warden, so that the lanes count it and
  the other jobs keep their share. Not read as an order to run such a job now: the
  fault was found without load, by one unit's timing (a `done` that arrives after its
  process was ended for another unit's limit is taken as a protocol error; exit code
  2). To settle when it is first needed, and the session's own reading until then:
  under the machine's Warden or a trial one, and at what width.
- **2026-12-08, the late `done`: "Look into it please." and then "Yes, mend it".** The
  first on the test that failed in the first full run before releases 0.10.0 and
  0.10.2 (`test_drover.Run.test_a_limit_ends_one_unit_and_the_others_are_run_again`,
  exit code 2 where 1 was expected); the session had called it a timing test that
  fails under load, which was an inference, and had said "several full runs" where the
  kept outputs show two. Found: a fault in Drover. When a unit reaches its limit Drover
  ends the whole process and runs its other units in flight again; a `done` one of
  them wrote before the end and Drover read after it was taken as a protocol fault
  ("`done` for 'beside', which is not running there"), and the job ended as `BROKEN`,
  exit code 2, with every unit judged rightly. Shown with no load: with `beside`
  sleeping 1.00 to 1.02 s beside the limit of 1 s, 7 runs of 9 ended so, and none of 30
  below 1.00 s. The second was put as "Mend this in Drover, with a test that forces
  it?", with "Record only". Read as: the mend and its test, no commit and no release.
  Built: in `run.py`, `_on_line`, a `done` for a unit not in flight is ignored when
  Drover has ended that copy (`copy.gone`), and is an error otherwise; the try does not
  count, as before. One test, `test_a_done_read_after_its_process_was_ended_for_a_
  limit_is_no_fault`, holds the end for a second so that the line is written first;
  it fails on a copy of the code before with that error line, and passes after. The
  session's choices, proposed: the late line is dropped and not taken as the unit's
  result (the unit is run again, as it was); nothing is said or logged of it.
- **2026-12-08, system load as a resource, proposed by the owner:** "This points to a
  new feature that would be of use in Warden itself: system load. It could be a
  system-wide resource that any job can claim. When claimed, Warden ensures that any
  unassigned CPU lanes are doing busywork in rougly 250s blocks (units). This is best
  done on the Warden side. It never adds load to a fully busy system, i.e. all lanes
  in use means no busywork. This feature would allow load-sensitive bugs to be
  reproducible without slowing down other jobs Warden may be handling. What do you
  think?" The session answered: worth building; that the busywork could be ended at
  the moment a lane is granted instead of in blocks; and that load up to a budget of
  12 on 16 logical processors is mild (24 spinners below normal priority had not
  reproduced the late `done` in 40 runs), so it would not give an overloaded machine.
  It asked whether the blocks were of 250 ms or 250 s.
  **The owner's answer: "Blocks of 250ms. When system-load resource is in use, Warden
  should temporarily boost its lane count to the number of logical CPUs+2. This
  doesn't imply the extra lanes will be taken up by busywork, they are simply made
  available to get the system fully load. If useful work is available, it shall fill
  those lanes, using normal rules. When the system-load resource is released, the
  dynamic lane count goes back to the default setting. Since units are meant to be
  "short", the system will quickly ramp down to 12 lanes of load in our case, as the
  existing 18 parallel-running units gets wrapped up."** Read as: blocks of 250 ms,
  and so not the session's ending at once; while any job holds the resource the lanes
  to share are the machine's logical processors and two more (18 here) for every job,
  by the usual order; real work comes first and busywork fills only what is left; at
  the release the count is the settings' budget again, nothing is ended, and the
  running units end by themselves, as after a budget lowered by `reload`. So other
  jobs do run on a machine above its usual budget while the resource is held: the
  owner's choice, and it answers the session's point that load up to the budget is
  mild. Not read as an order to build: the session drafts it in
  `topics/system-load.md` and puts its own choices there to the owner.
- **2026-12-08, system load, the busywork ends at once: "Re the system load draft:
  please switch to end at once, it makes more sense."** This reverses the owner's
  "Blocks of 250ms" of the same day, after the draft (`topics/system-load.md`) had put
  both ways. Read as: there are no blocks. A lane in busywork counts as free; the
  busywork on it is ended at the moment Warden grants the lane, and begins again when
  a lane falls free; no unit waits for busywork and none runs beside it but for the
  time the word takes to reach the spinner. The session's reading, proposed: with the
  blocks goes the quarter-second clock, and Warden sets the number of spinners after
  each dispatch. The draft was changed so; nothing is built.
- **2026-12-08, the mend committed and system load ordered: "Commit the mend. The
  choices stand, build. I presume that will be release 0.11.0?"** Put as "How should
  the mend be committed?" ("Commit, no release", "Release 0.10.3") and "Do the draft's
  other ten choices stand?" ("They stand, build", "They stand, wait"). Read as: the
  mend of the late `done` is committed with no release, and its two choices stand (the
  late line is dropped, and nothing is said of it); the eleven choices of
  `topics/system-load.md` section 3 stand, the reading that the quarter-second clock
  goes with the blocks among them; and system load is built. The last sentence is read
  as a question and not as the naming of a release: the session's answer is yes, a
  name with a meaning is version 0.11 of the text and so release 0.11.0, and the commit
  and the tag of that release wait for the owner's word once it is built and tried.
  To know: stage 2 of the shared services was pencilled as version 0.11 and is now a
  later one.
  Built on the same day, not committed: the raised count in `dispatch.py` (`load`,
  `loaded`, `budget`), the resource, the `budget` messages and `_spin` in `server.py`,
  the spinners in `warden/load.py` and `spin.py`, the name in Drover's checker, runner
  and `status`, `spec/job-file.md` section 6d; nine tests and two scenarios, all
  failing on a copy of the code before. The session's eight choices in what was built
  are in `topics/system-load.md` section 4 and are put to the owner. Not run under the
  machine's Warden, which has none of it before a restart, and not tried on the late
  `done`.
- **2026-12-08, system load: "Commit, restart, try".** Put as "Try system load on the
  machine's Warden before it is released?", with "Release 0.11.0 first"; the session
  had recommended this order. Read as: the build is committed with no release and no
  tag; the machine's Warden is stopped and started from this checkout, by the usual
  steps (the three project sessions asked to let their jobs finish and start none,
  `status` at zero jobs, `--stop`, `--background`, the sessions told); and the test
  that failed release 0.10.2's first run is run on a copy of the code before the mend,
  as a job under the machine's Warden that holds `system-load`, some tens of times.
  Not read as approving the session's eight choices in what was built
  (`topics/system-load.md` section 4), which stay proposed, nor as the release.
  Done so on the same day. The commit is `ad11703`. `<session>`, `<session>` and
  `<session>` were asked to hold; `status` showed no job; the Warden of release
  0.10.2 (process 31372) was stopped and one started from this checkout (process
  34336, which still says 0.10.2), and the three were told, with a word on the trial.
  None had answered when this was written. The trial: 30 runs one after another, in a
  job that held `system-load`, 77 s. Warden showed 18 lanes, one in use and 17 in
  busywork throughout, and 12 with nothing spinning before and after; no spinner was
  left. **The fault was not reproduced: 30 of 30 passed,** each in 2.2 to 3.2 s
  against 2.0 s on a quiet machine. The session's reading: processor load alone is
  not what failed the two full runs. `topics/system-load.md` section 6.
- **2026-12-08, release 0.11.0: "Release 0.11.0".** Put as "What should be done with
  system load now?", with "Commit, hold release"; the session had recommended holding
  the release, because the trial had not reproduced the fault the feature was built
  after and its worth for that is unproven. The owner released it. Read as: the commit,
  the tag `spec-0.11.0` and telling the three project sessions that use Lanes
  (`<session>`, `<session>`, `<session>`; not `<session>`). With it is released
  the mend of the late `done`. Not read as a restart: the machine's Warden (process
  34336) was started from this checkout on the same day and has the code of this
  release, though it says 0.10.2; a run of release 0.11.0 that finds it idle replaces
  it, by release 0.10.1's rule. Not read as approving the session's eight choices in
  what was built (`topics/system-load.md` section 4): a release does not, and they
  stay proposed.
  Done so on the same day. The suites on the release's tree, each output kept: Python
  222 passed, one skipped, no `ResourceWarning`, 428 s; the simulator 38; Node 7. Then
  the commit and the annotated tag `spec-0.11.0`, and the three sessions were told.
- **2026-12-08, system load, the eight choices: "They stand".** Put as "Do the eight
  choices in what was built of system load stand?", with "Let's go through them". Read
  as: the session's eight choices in `topics/system-load.md` section 4 stand (spinners
  started as lanes first fall free; Drover declares the name in every `hello`; the
  warning under an older Warden for the header's `needs` only; `--load N` for a trial
  Warden; a block wider than the settings' budget still refused; a run alone ignores
  the name but for a line; the job file's `version` not checked for it; two lines in
  Warden's log). Not read as a word to commit this record.
- **2026-12-08, the projects' own broker declarations: "Let the relevant session(s)
  know to not re-declare their own broker please."** After a reading of every job
  file of the six projects (848) had shown four that declare a service, all
  wsl-project's: `jobs\landing.job.json` and `jobs\beta-recheck.job.json`, each in the
  main checkout and in the worktree `wsl-project-tbLaunch`, each with `tbbroker` at
  `broker-hold-1` run by the project's own `node tools/broker-hold.mjs`. Read as: tell
  the sessions whose job files these are, `<session>` and `<session>`, to
  take the shared declaration of `spec/shared-services.md` in place of their own. Both
  were sent the declaration to copy and what to know; the `llvm-cache` declaration was
  said to stay theirs. Not told: `<session>`, which declares no service, and
  `<session>`. Neither had answered when this was written; whether the files are
  changed is theirs and is not checked yet.
  `<session>` answered within minutes, by its account and not checked here: the
  two job files are not its own but the parent project's (tblaunch), also in the main
  checkout, so `<session>` makes the change in both copies; its own job files are
  `linux\batch\all.job.json`, `k32-only.job.json` and `r2l116.job.json`, none of which
  declares a service (this agrees with the reading); its Windows tests that need a
  desktop lease one through a Python client of the broker's pipe, outside any job
  file; it edits nothing under `jobs\`. `<session>` had not answered.
  `<session>` answered the same day: done, at its owner's word there ("Remove our
  holder please."). Checked here by reading: in the worktree `wsl-project-tbLaunch`
  both job files run `python modules/Warden/services/tbbroker/hold.py` with the name,
  scope, version and hold unchanged; `tools/broker-hold.mjs` is gone; the commit is
  `978dc473`; and the worktree's Lanes pin is `spec-0.11.0` (`41f384b`), which this
  session had not found because a worktree keeps it elsewhere. Its account, not
  checked: both files pass `drover check`, the landing job's quick set passed under
  Warden, and the holder found a broker already running and started none. The main
  checkout's two copies still run the old holder, as read here; by its account they
  change when `tbLaunch` lands there, at the owner's word.
- **2026-12-08, release 0.11.0 at work, as `<session>` reported and as checked
  here.** No word of the owner's; recorded because it changes what is known.
  (1) At 19:28:40 a tblaunch run on a pin of `spec-0.11.0` found the machine's Warden
  (process 34336, saying 0.10.2) idle and replaced it, by release 0.10.1's rule: the
  Warden is now release 0.11.0, process 38832, and by that session's account it runs
  from the worktree's `modules\Warden`, not from this checkout. `status` and Warden's
  log here agree on the release, the process and the time. A restart from this
  checkout is the owner's word here and was put to the owner.
  (2) From 19:28:41 to 19:33:49 a tblaunch job held `system-load` beside its landing
  job, which passed, 17 of 17 by its account: the first use beside a real job, which
  this session had listed as not tried. `status` showed "the most so far: 20" against
  the raised 18. The session's reading, told to `<session>`: as built and no
  overdraft. The cache server says `"busy": "start"`, so its four lanes stand above the
  lanes to share while a unit uses it (job-file.md section 6b): one lane of the hold,
  fifteen units and the build's own lane were within the 18, and the service's four on
  top. Not decided, and put to the owner: whether a service that says `start` should
  be let above the raised count.
- **2026-12-08, the Warden started from tblaunch's worktree: "Leave it".** Put as
  "Restart the machine's Warden from this checkout?", with "Restart when safe"; the
  session had recommended the restart. Read as: the Warden of release 0.11.0 (process
  38832) stays as it is, started from `wsl-project-tbLaunch\modules\Warden`; no session
  is asked to hold. Not read as an answer to the other point put with it, whether a
  service that says `start` should be let above the raised count, which stays open.
- **2026-12-08, what comes next: "Even share in Warden (Recommended)".** Put as "Which
  open item do I pick up?", with four: the even share between a job's builds in Warden
  (recommended), the tests that depend on timing, system load that bites, and the
  decision whether a service that says `start` stands above the raised lanes. Read as
  the order to mend, in `dispatch.py`, the two faults of `topics/following-width.md`
  section 15: a job with two builds falls below its share when another job arrives,
  and a lane freed for a sibling is granted a pass late; each shown in the simulator
  to fail on the dispatcher before. Not read as a word for a commit, a release or a
  restart of Warden.
- **2026-12-08, the even share in Warden: "Commit and tag 0.11.1".** Said after the
  report of what was built (`following-width.md` section 20), which listed four
  choices of the session's as proposed and asked "Do you want this committed with no
  release, or released as 0.11.1?". Read as: release 0.11.1, a patch, since the text
  gains no field and no sentence; the commit, the annotated tag `spec-0.11.1`, and word
  to the project sessions that use Lanes. Read also as leaving the four choices to
  stand, since the release was ordered with them listed: a count for the whole job
  (`Job.cap`), so that no token brings a job above its share; only a rise of a level
  is said before a pass's grants, and `spare` after them; the scenario
  `test_a_builds_first_tokens_are_granted_with_its_unit` changed, which had the late
  pass written into it; the new scenarios drive the dispatcher itself. If that reading
  is wrong the owner says so. Not read as a word for a restart of the machine's
  Warden, which stays as it is ("Leave it", above) and so does not have the mend, nor
  for a trial on real programs.
- **2026-12-08, the mend tried on real programs: "Commit CLAUDE.md. Then try the mend on
  real programs.", and then "Run it now".** The first was read as the word for a trial
  under trial Wardens of this session's making, and run on the tests' stand-in, which
  sleeps; the real tool, which burns up to eight processors that the machine's Warden
  does not count, was held and put to the owner because four jobs of vitest-project and
  wsl-project had the machine's lanes full, with "Wait for quiet" and "Run it now".
  "Run it now" was read as: one run on each release beside those jobs, and no more.
  What it showed is in `following-width.md` section 20. Not read as a word to mend what
  the trial found in Drover (a pool told one lane fewer and the same lane again at every
  worker's end), which is put to the owner.
- **2026-12-08, the pool told a lane fewer at each worker's end: "Mend the churn in
  Drover".** Said after the report of the trial with the real tool, which had put it as
  "yours to order". Read as the order to mend it in `run.py`, with a test that fails on
  the code before, and no more: not a commit, not a release. The session's account of
  it in that report was wrong in one thing, found when the mend was begun: with the
  real tool no token went back to Warden; with a pool that keeps to its width one does
  (`following-width.md` section 21). The session's choices in the mend, proposed: the
  quarter second of release 0.9.6 (`DIP`) is the time a lane may go unheld before it is
  asked back under `spare`; it is counted without a break, and from anew when the width
  changes; the offers withdrawn at each worker's end of a lone process are left as they
  are.
- **2026-12-08, the pool's dip: "Run it now", and then "Release 0.11.2".** "Run it now"
  answered "Run the real tool once more on the mended tree, beside the jobs now
  running?" and was read as one run, which found the machine without a job
  (`following-width.md` section 21). "Release 0.11.2" answered "Commit the Drover mend
  with no release, or release it as 0.11.2?". Read as: release 0.11.2, a patch, Drover
  only, nothing added to the text; the commit, the annotated tag `spec-0.11.2`, and word
  to the project sessions that use Lanes. Read also as leaving the three choices of the
  entry above to stand, since the release was ordered with them listed. If that reading
  is wrong the owner says so. Not read as a word for a restart of Warden: its code did
  not change.
- **2026-12-08, the tests that failed once: "Yes, the tests", "Yes, commit".** "Yes, the
  tests" answered "Shall I look into the two tests that each failed once in a full run?",
  the first of six things put as open. Read as: find why each failed, and mend the tests.
  "Yes, commit" answered "Commit the test mends, with CLAUDE.md brought up to date?"
  (`d1e21ec`). The session's choices, listed in that report and proposed: `FOLLOW_AFTER`
  in the tests' stand-in; 24 units in the `SystemLoad` test, which goes by its last four;
  what two `ServiceLanes` assertions say when they fail. The session's own fault, said
  there: it ran one test many times beside a full run of the suite, and two other tests
  failed in that run (`cdr-summary.md`, "Found by repeated runs (2026-12-08)").
- **2026-12-08, the lane lost between two units: "Yes, look into it", "Yes, apply and
  run", "Commit and tag 0.11.3".** "Yes, look into it" answered "Shall I look into the
  lane a job loses between units that follow one another?", put with: a test shown to fail
  first, then the change in Drover put to the owner before it is kept. "Yes, apply and
  run" answered "Apply the mend and its test to the checkout and run the three suites
  there?", after the mend was shown on a copy. "Commit and tag 0.11.3" answered "Commit
  and tag this as release 0.11.3?", beside "Commit, no release". Read as: release 0.11.3,
  a patch, Drover only, nothing added to the text; the commit, the annotated tag
  `spec-0.11.3`, and word to the project sessions that use Lanes. Read also as leaving
  the session's choices to stand, since the release was ordered with them listed: the
  `done` is held back, rather than the offers sent sooner; the names `Chain`, `_say_done`
  and `dones`; the test's figures. If that reading is wrong the owner says so. Not read
  as a word for a restart of Warden, whose code did not change, nor for a mend of what is
  left: a job that arrives finds the lanes taken that were free at its `hello`.
- **2026-12-09, the job that arrives with nothing on offer: "Look into the job that
  arrives with nothing on offer", "Yes, apply and run", "Commit and tag 0.11.4".** The
  first was said after the report of release 0.11.3, which had listed it as open, in
  Warden, with no mend looked into. Read as: find when a job loses lanes so, show it, and
  put a mend; nothing kept before the owner had seen it. "Yes, apply and run" answered
  "Apply the Warden mend with its scenario and test to the checkout and run the three
  suites?", beside "Leave it as it is"; the report had said that the gain is one unit's
  wait, once for a job, and only for system load, and had recommended it all the same.
  "Commit and tag 0.11.4" answered "Commit and tag this as release 0.11.4?", beside
  "Commit, no release". Read as: release 0.11.4, a patch, Warden only, nothing added to
  the text but a sentence in job-file.md section 6d; the commit, the annotated tag
  `spec-0.11.4`, and word to the project sessions that use Lanes. Read also as leaving
  the session's choices to stand, since the release was ordered with them listed
  (`system-load.md` section 8). If that reading is wrong the owner says so. Not read as a
  word for a restart of Warden: the report said that none would be asked for it.
- **2026-12-09, the two `ServiceLanes` tests that failed once: "Let's consider the two
  ServiceLanes tests as good enough for now. If we run into another failure, that will
  perhaps be a signal to investigate."** Said after the report of release 0.11.4, which
  listed them as not explained: they failed once, in a full run that the session's own
  repeated runs had overloaded, and passed in every full run made alone since. Read as:
  they are not looked into now and stand as they are; a failure of either again, in a run
  with nothing beside it, is to be told to the owner as a reason to look, with its kept
  output. Not read as a word that they are timing tests.
- **2026-12-09, the cache server's shared definition: "First, let's look at the LLVM cache
  server's shared definition. It needs to point to the newest tB available on the system,
  and that would be on the user's desktop for us. We'll deal with the wait clock and a
  busy holder next."**, then **"Python holder here"**. The first was said after the
  session's list of what could be picked up, which had named this step as held and not
  on offer. Read as: the step is let go by a word that names it; the definition's
  program starts the server of the newest twinBASIC install, which on this machine is
  found on the Desktop; the wait clock and a busy holder (vitest-project's candidate) is the
  next order, after this one. Not read as the word that the owner's executable is
  ready, so the session asked what program the definition runs, with three options: a
  holder in Python here, standard library only and temporary as the broker's is
  (recommended); Node.js on a copy of `llvm-cache.mjs`; the owner's executable, if it is
  ready. "Python holder here" answered that. Read as: `services/llvm-cache/hold.py`,
  written here, which finds the install, takes the starters' lock, uses the server that
  is there or starts one, registers and holds while its standard input is open; the
  name and the version stay tblaunch's (`llvm-cache`, `lease-v6-t4`) and a trial on the
  real server waits for the owner's word, both as the session had said it would do
  "unless you say otherwise". This changes the reading of 2026-12-07 ("nothing of the
  cache server's definition is built until the owner says the executable is ready"):
  the holder stands in until that executable holds by itself.
- **2026-12-09, the holder's trial on a real server: "The machine generally isn't quiet
  I'm afraid.", then "Yes, run it on 997".** The first answered "May I try the holder on
  the real cache server, under a trial Warden, once the machine is quiet?", whose trial
  was on BETA 1052's server and so on the pipe v6 that every session's compilers use.
  The session then put another trial: the shared declaration with `--install` naming
  BETA 997, whose pipe is v5 and which no tool on this machine uses, under a trial
  Warden, with a unit that only waits; a second run with a 997 server started first by
  the session and ended by its pid; writing `%TEMP%` only; showing no real build. Read
  as: the word for that trial and no more, beside whatever jobs run. Not read as a word
  for a commit or a release.
- **2026-12-09, the cache server's definition: "Commit, no release".** Answered "How
  should the llvm-cache definition be committed?", with "Commit, no release" and
  "Release 0.11.5", after the report of the trial on BETA 997 and of the fault it found
  in Warden (a service run as `python` is not in Warden's job object). Read as: commit
  `services/llvm-cache/`, its tests, the pages and the trial's account, with no release
  and no tag, after a full run of the Python suite with its output kept; the projects
  get the definition when a later release carries it. Not read as a word for the mend
  in Warden, which was recommended and not ordered, nor as leaving the session's eight
  choices to stand: they were put and not answered.
- **2026-12-09, a service outside Warden's job: "Mend Warden to start a service
  suspended."** Said while the full run before the commit of the cache server's
  definition ran, after the report that a service run as `python` here is not in
  Warden's job object (the install manager's launcher makes the interpreter before
  Warden puts the launcher in its job; `topics/llvm-cache.md` section 8g), with the
  session's recommendation to order this mend. Read as: Warden starts a service's own
  command suspended, puts it in its job object, and only then lets it run, as Drover
  does with its units; with a test shown to fail on the code before, and the three
  suites. Not read as a word for a release, a commit or a restart of Warden; the commit
  of the definition, ordered before, was made first.
- **2026-12-09, the mend's commit: "Release 0.11.5".** Answered "How should the mend be
  committed?", with "Release 0.11.5" (recommended) and "Commit, no release", after the
  report that Warden starts a service suspended and that all three suites pass. Read as:
  release 0.11.5, a patch, Warden only, nothing added to the text; the release's edits,
  the three suites with their output kept, the warnings counted, then the commit, the
  annotated tag `spec-0.11.5`, and word to the project sessions that use Lanes
  (`<session>`, `<session>`, `<session>`; not `<session>`). Read also as: the
  release carries what `main` holds, so the cache server's definition, committed with no
  release (`b065924`), is in it and is named in its notes as the second shared service.
  Not read as a word for a restart of Warden, nor as approving the eight choices of the
  holder (`topics/shared-services.md` section 7), which stay proposed.
- **2026-12-09, the server that still outlived the service: "Holder jobs the
  server".** `<session>` reported that under Warden 0.11.5 the shared llvm-cache
  service's server still outlived the service. The session checked Warden's log and
  probed under a trial Warden: the Python install manager's `python` puts the
  interpreter in a job of its own with `SILENT_BREAKAWAY_OK`, so what the interpreter
  starts leaves every job; the cause the session had given for release 0.11.5 (a
  moment between the start and the job) was wrong for this case. The options put: the
  holder puts the server it starts in a job of its own, a new version (recommended);
  the declaration names the interpreter by its path; leave it (15 s of linger). Read
  as: the first, in `hold.py`, with a new `version` (`lease-v6-t4-2`, the name the
  session's), a test shown to fail on the version before, the release notes of 0.11.5
  corrected where they gave the wrong cause, and the suites. Not read as a word for a
  commit, a release, or telling tblaunch to copy the new declaration.
- **2026-12-09, the holder's commit: "Release 0.11.6".** Answered "How should the holder's
  change be committed?", with "Release 0.11.6" (recommended) and "Commit, no release",
  after the report of `lease-v6-t4-2` and the suites. Read as: release 0.11.6, a patch
  that changes neither Drover's code nor Warden's (comments only in `services.py` and
  `test_warden.py`) and adds nothing to the text, carrying the holder's new version; the
  release's edits, the three suites with their output kept, the warnings counted, then
  the commit, the annotated tag `spec-0.11.6`, and word to the project sessions that use
  Lanes (`<session>`, `<session>`, `<session>`; not `<session>`). Not read as a
  word for a restart of Warden, for tblaunch to copy the new declaration (the owner's
  word in that session), nor as approving the holder's choices, the version's name and
  running the server when no job object can be made among them, which stay proposed.
