# The owner's decisions

Everything the owner decided while the inventory and the design were made, on 2026-11-27 and 2026-11-28, in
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
| Desktops stay with tbbroker (the designer's draft), then: Drover creates them (2026-11-28) | Warden brokers desktops; Drover asks on a process's behalf; tbbroker stays for people without Drover (2026-11-28) |
| Resources have two lifetimes, the unit's and the job's (2026-11-28) | Three: the unit's, the process's and the job's (2026-11-28) |
| Lanes are handed out as counts that a runner follows (drafts 1 and 2) | Warden says `go` for each unit; the runner offers what is ready (2026-11-28) |
| A project supplies a plan of units, of three kinds, with a plan API per language (drafts 1 to 3) | A job file lists processes; each process lists its units and runs the one it is told to (2026-11-28) |
| A pytest adapter (the designer's draft) | Dropped: no project in scope uses pytest (2026-11-27) |
| Drover on Linux for machines without Warden, such as CI (the designer's reading) | Drover on Linux is for WSL, so that the one Warden counts the virtual machine too; CI uses neither (2026-11-28) |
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
