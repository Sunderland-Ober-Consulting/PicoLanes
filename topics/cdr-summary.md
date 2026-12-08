# Critical design review of draft 5: summary

**2026-11-29.** Eight reviewers read draft 5 independently, each through one lens, and each wrote one
file. This file merges them: what they agree on, what the session checked itself, and what needs the
owner's decision. The findings themselves, with their scenarios, are in the eight files; ids such as A1
or C47 point into them.

| File | Lens | Model | Findings | Blockers it names |
|---|---|---|---|---|
| [cdr-allocation.md](cdr-allocation.md) | Lanes and named resources | Fable | A1 to A13 | A1 |
| [cdr-failures.md](cdr-failures.md) | Every party dying, stalling or lying | Fable | F1 to F20 | F1 |
| [cdr-simplicity.md](cdr-simplicity.md) | Cost, and the owner's experience | Fable | S1 to S12 | none |
| [cdr-platform.md](cdr-platform.md) | Windows and WSL mechanisms, with probes | Opus | P1 to P18 | none |
| [cdr-spec-code.md](cdr-spec-code.md) | `spec/` as a contract, and the code against it | Opus | C1 to C51 | C1, C2, C3, C10, C47 |
| [cdr-fit-docs.md](cdr-fit-docs.md) | The docs repository | Opus | D1 to D20 | D1 |
| [cdr-fit-vitest-project-page.md](cdr-fit-vitest-project-page.md) | vitest-project and page | Opus | Z1 to Z17 | Z1 |
| [cdr-fit-win32-project.md](cdr-fit-win32-project.md) | win32-project | Opus | V1 to V20 | V1 |

## Verdict

**Draft 5 is not ready to approve, and `spec/` is not ready to tag.** No reviewer found the idea
unworkable. What they found falls into three kinds: the part that exists holds up and has defects that
can be fixed; the part that is only designed (Warden and its protocol) has holes that only show when two
rules meet; and several things added late, the ninja field above all, do not survive contact with the
projects.

What holds up, by the reviewers' own accounts: the core of Droverish (`units`, `listed`, `run`, `done`)
can be built from the spec; the job file fits wsl-project, win32-project's tests, the docs repo's gates
and page; every Windows call Drover needs works from Python through `ctypes`, measured from inside the
app; the checker reports malformed job files cleanly.

## What the session checked itself

| Finding | How | Result |
|---|---|---|
| C47: a unit that prints non-ASCII text under `serve` is reported as an error | Ran a throwaway fixture through `python -m drover try` | Confirmed: `UnicodeEncodeError` at `cp1252.py:19` |
| C49 and F7: a child's output with no final newline swallows the unit's `done` | The same fixture | Confirmed: the `done` line arrived glued to the child's text, and the unit was reported as hung |
| C1: `services` has no fields | Read `spec/job-file.md` | Confirmed: one table row |
| C2: `done` is a name in one line and a count in another | It is the session's own change of 2026-11-29 | Confirmed |
| A1: two rules for a wide unit | Read design-server 4.3 | Both sentences are there, with no test between them |
| F1: no answer to an unused `go` | Read design-protocol | Confirmed: no such message |
| V1: nothing Drover sets reaches ninja in win32-project | Read `tools/build.py:31-68` in the project | Confirmed: every step runs with a cached environment, not the caller's |
| D1: the IDE runs share a record under `%TEMP%` | Read `scripts/lib/tb-registry.mjs:66`, `:486-497`, `:703` in the project | Confirmed |
| P4: Python prefers `TMPDIR` to `TEMP` | Known behaviour of `tempfile` | Consistent; the reviewer measured it |

Everything else is the reviewers' and is not checked again. P2, P3, P1 and the other platform findings
were measured by that reviewer with probes it describes.

**Two reviewers broke a rule and said so.** The docs and vitest-project reviewers each ran one read-only listing
through the shell in a project, where the brief allowed only the reading tools. Nothing was run, changed
or started in any project, and no reviewer started WSL.

## The findings, merged

### 1. Warden's account of lanes does not close (design only; nothing is built)

- **A `go` that is not used has no answer** (F1): a `withdraw` that crosses a `go`, a copy that died a
  moment before, units cut short for a neighbour's limit. The lane stays counted.
- **The lane granted for starting a process has no end** (F1, A5, reached independently).
- **The budget counts declared weights** (A5): vitest's forks load outside the gate (also Z7); a
  `wsl.exe` wrapper learns a weight near zero; the over-budget start has no cap; a ninja 1.12.1 build
  counted as one lane uses 18.
- **A restarted Warden assumes no job is alive, and nothing ensures it** (F3).
- **The 4-second ping** ends healthy queued jobs on a loaded machine, after sleep, or under a debugger
  (F4); a Drover that hangs after its connection closed keeps everything for ever (F5).

### 2. The sharing rules contradict or leave gaps when they meet

- **Two rules for a wide unit** (A1): one can deadlock two jobs at 6 and 6 lanes held; the other puts 20
  lanes on a budget of 12.
- **Lanes and named resources are ordered by different rules** with no precedence (A2).
- **The 30 lane-second allowance has no cap on lanes** (A3): a newcomer can take all 12 at once.
- **Resources held for a process or a job are held across waits; nobody looks for a cycle** (A4).
- **Share and allowance are per job**, so splitting work into several jobs multiplies both (A7; the
  survey names this as the known weakness of the scheme).

### 3. The spec is not yet a contract

- **Undefined:** `services` (C1, D3); `retry`, `runs`, `fresh`, `group`, `measure`, `skip`, `w` (C10);
  `ready` (C10, Z4).
- **Ambiguous:** how a receiver tells kinds of line apart (C2); that a protocol line must be flushed
  (C3: a hand-written process hung three times of three); what happens to a unit that reaches a limit
  (C11).
- **Missing:** a unit's `after` cannot say "ended" (V3, C4), which forces 37 processes on win32-project;
  a process is never told what Drover selected (V4, Z1), which deadlocks the vitest gate and fails
  win32-project's suite checks; the slot number and the port never reach a process (D5); one desktop per
  process where the docs tools hold several (D2); a per-unit cancel, which the survey found in Bazel's
  protocol; `sensitive` on one unit of a process with slots cannot be honoured (V5).

### 4. Defects in the code that exists

Confirmed by the session: C47, C49/F7. Reported with inputs: an exception while building `done` is
swallowed with slots (C48); the checker hangs without limit when a grandchild holds the output pipe or a
process closes its output and stays alive (F8); the checker refuses a process that exits by itself after
`done`, which the spec allows (C23); `{jobdir}` in `cwd` is always refused (C25); the header's `env`
gives WSL processes Windows paths (C24); a process named `""` is dropped silently (C28).

### 5. The ninja field does not work as written

- **Every project builds with ninja 1.12.1**, which ignores the jobserver (measured twice now).
- **"The command does not change" is false** for win32-project (V1): the build runs in a cached
  environment and logs ninja's output to a file.
- **Ninja looks at the semaphore only when an edge finishes** (P2, measured): width changes at edge
  ends only, in both directions.
- **Through a wrapper, Drover cannot tell which ninja it got** (P3).
- **The token proposal of draft 5 re-grants idle tokens to a build stuck in a link** (A6).
- **`mspdbsrv.exe`, shared between builds, dies with the job that started it** (P5).
  **Probed and answered, 2026-12-04** (`mspdbsrv.md`): shown on a toy MSVC build, and
  narrower than P5 says, since only a compile with `/FS` or `/MP` uses the server. Since
  release 0.9.2 Drover gives every job an endpoint of its own, which is what P5 proposed;
  `mspdbsrv` as a Warden service was tried too and works as built.

### 6. The platform

- **A service handed to Warden cannot leave the session's job** as designed (P1, measured). The way out
  the reviewer proposes makes Warden the service's parent, which is a deliberate escape from the app's
  job and so the owner's decision.
- **Python units ignore `TEMP` when `TMPDIR` is set**, and the sessions' shell sets it (P4, measured):
  files escape Warden's root.
- **`subprocess` is not enough**; a raw `CreateProcessW` does all three things Drover needs (P6,
  measured). This settles one item of design-runner section 12.
- **A scheduled task's defaults** stop Warden after 72 hours and run it below normal (P7).
- **Inside WSL:** `nice` does not reach the Windows scheduler (P8); killing `wsl.exe` kills the Linux
  Drover before it can end its processes (F2); the virtual machine has 8 GB against a planned peak of
  about 30 units (S5, F11).

### 7. The projects

| Project | Fits today | Does not fit |
|---|---|---|
| wsl-project | The whole batch, as plain processes and programs given the flag (earlier trial) | `retry` has no syntax (C10) |
| ide-project | One process with slots (earlier study) | Gains nothing alone and is slower when sharing (S2) |
| win32-project | The tests, as one process with slots, after two spec changes (V3, V4) | The build (V1, V2) |
| docs repo | The gates and package tests as plain processes: about 68 s to 30 or 40 s, estimated | Everything that starts a twinBASIC IDE (D1, D2, D4) |
| vitest-project | Nothing yet | The vitest gate deadlocks under selection (Z1); pools inside a file cannot get lanes (Z2); the plug-in is unwritten (Z3) |
| page | As a plain process with a width | |

### 8. Whether it is the right thing to build first (the simplicity reviewer)

- **Relief for runaway resource use comes last** (S1): the planned order moves the mostly serial project
  first, and it then takes 12 lanes beside three unconstrained ones.
- **What shortens wsl-project's batch is the job file, not Warden** (S2): 58 minutes to about 11 comes
  from running existing commands side by side with one lock.
- **Every job depends on one program with many duties** (S3).
- **12 lanes and below-normal priority do not protect interactive work** (S5): 12 logical processors is
  all 8 cores; disk and memory are not budgeted.
- **Sessions have ways round Lanes and lack what they need to stay in it** (S4, S6): no text status or
  wait command, no bound on waiting.
- It proposes a smallest useful version in three steps: Drover alone running wsl-project's job file;
  then a Warden that only counts lanes and holds named locks, with every project wrapped whole; then
  units where they pay.

## Findings that argue against a decision of the owner's

Each is labelled so in its file. They are listed here so that none is acted on by accident.

| Finding | The decision it argues against |
|---|---|
| S3: let running units finish when Warden is lost | "A job needs Warden"; a lost Warden ends the units |
| S7: grow the smallest version in place, and sample real load first | A throwaway prototype after approval |
| D1: a folder that outlives a job and is shared across jobs | "No temp dir will outlive its job" |
| D4: Warden takes desktops from tbbroker's pool, and does not end tbbroker | Warden brokers desktops |
| Z5: a bounded "quiet" grant for `perf ab` | No job pauses the whole machine |
| Z6: 453 of 509 recorded vitest runs in vitest-project were started by hand | vitest counts only under Drover |
| P1: start a service with Warden as its parent | Warden starts nothing |

## What has been acted on (2026-11-29)

The owner set the order: the spec blockers that touch wsl-project and the confirmed defects first,
then the runner without Warden, then draft 6.

| Finding | What was done |
|---|---|
| C47 | `serve` makes the process's own output UTF-8 |
| C49, F7 | After `listed`, a protocol line is sent with a line end before it, and a receiver drops the empty line that makes; in the spec, both modules and both receivers |
| C48 | A `done` that cannot be built is reported as an `error` |
| F8 | The checker no longer waits without limit on a process that stays, or on a pipe a grandchild holds |
| C2 | The count in a `progress` line is `n`; a line's kind is the one key it holds |
| C3 | The spec says a protocol line is written whole and flushed |
| C4, C5, V3 | A unit's `after` takes the job file's two forms; "passed" is defined once for both files |
| C6 | `"after": "all"` for processes is defined, and the checker refuses a process that follows one |
| C7 | Selection is spelt out |
| C9 (a) and (d) | Places and shared holders are defined; a waiting request for a place stops new shared grants (wsl-project trial, finding 10) |
| C10 | `retry`, `w` and `skip` have a form; `runs`, `fresh`, `group`, `measure` and the `ready` line are reserved |
| C11, C12 | One rule for a unit that reaches a limit; limits with slots and with no `limits` |
| C1 | `services` is reserved and refused until it has a form (open point 9) |
| C25, C28 | `{jobdir}` in `cwd` is allowed; an empty process name is an error |
| P4 | The runner sets `TMPDIR` beside `TEMP` and `TMP` |
| C13 | Versions, at the owner's word: a job file's `version` and a process's `v` in `listed` name the spec version as a string; Drover refuses what it does not speak and says which side to update; `DROVER_SPEC` tells a process what its Drover writes (spec/README.md) |

| C23 (2026-11-30) | A copy that exits with code 0 has left by itself: the runner runs again, uncounted, a unit named to it as it left (twice is `error`); `try` reports the units left as not run, with no error; droverish.md sections 4 and 5 say so |
| C24 (2026-11-30) | The header's `env` is filled in for each process's own host |

The owner approved the spec's wording on 2026-11-30 ("I approve all wording"), the ninja section
provisionally. The wording of the two rows dated 2026-11-30 came after that word. Not acted on:
everything about Warden and its protocol (themes 1 and 2), and all of themes 5 to 8.

**Measured afterwards, with the owner's leave to start WSL** (2026-11-29): the runner's WSL path
works for plain and Droverish processes, slots and per-unit temporary directories included. One
probe bears on F2 and P9: a WSL process `sh -c "sleep 311 & setsid sleep 312 & sleep 313"` was
ended at a wall limit of 2 s by ending its `wsl.exe`; the two ordinary `sleep`s died with it and
the `setsid` one was still running afterwards. So ending `wsl.exe` contains a process's session and
nothing that has left it. The probe's leftover was removed.

**The runner** is `python -m drover run` (`python/drover/run.py`), with eight tests. What it does
not do is listed in `python/README.md`.

**Draft 6** (2026-11-29) answers themes 1 and 2 on paper: `design-server.md` sections 4, 5 and 8 and
`design-protocol.md`. Its section 13 maps each finding to what was done, and its section 12a lists the
six questions it raises for the owner. Theme 5 is answered by the ninja trial ([ninja-toy.md](ninja-toy.md)).
Themes 3, 6, 7 and 8 stand as they were. The staging of theme 8 was put to the owner as question Q6 and
not taken: "Full prototype" (2026-11-29).

## What comes next

The first decision was the scope of the first version, because it settles which of these findings must
be answered now and which can wait. The owner made it on 2026-11-29: the full prototype, as planned.
So none of the findings can wait for a later version; those draft 6 does not answer fall to the
prototype.

## Found by a port (2026-12-01)

- **C25: a WSL process's temporary directory was on the Windows side.** Reported by wsl-project's
  porting session, asked at the owner's word. The runner gave a WSL process `TMPDIR` under
  `/mnt/c` (and a WSL unit the same as its `temp`), where `spec/job-file.md` 2b says the Linux
  side, with `TEMP` and `TMP` too. wsl-project's k32state self-tests and advapi store test failed
  on it every time: drvfs has no case in names, no file modes and no FIFOs. Fixed in the runner
  on 2026-12-01: `/tmp/drover/<the job's folder name>/...`, made by the shell that starts the
  process or by one `wsl.exe` for a unit, and removed at their end and again at the job's. The
  spec's text was right and is unchanged. In release 0.1.1 the defect stands; the port works
  round it in its wrapper.
- **C27: a ninja that first regenerates its manifest was ended as ignoring the jobserver**
  (2026-12-03, reported by wsl-project's porting session once its builds ran as `"tool":
  "ninja"`; the owner had it discuss its findings here). With CMake's `CONFIGURE_DEPENDS`, or
  whenever `build.ninja` is out of date, ninja 1.13.2 first runs a pass that brings the manifest
  up to date and prints that pass's status lines before `ninja: Jobserver mode detected`; the
  runner ended a build at its first status line without that announcement. Reproduced here
  with Visual Studio 18's ninja 1.13.2 and a manifest with a generator rule, and fixed the same
  day (owner: "Yes, go ahead please"): the build is ended only when a status line shows two or
  more edges running with no announcement. One edge at a time is inside the build's one lane
  either way; such a build that never announces the jobserver is let run with a warning. It
  stands in release 0.1.2, where the way round is no `CONFIGURE_DEPENDS` and a configure before
  every build.
- **Also from that session, not acted on, each the owner's to decide:** a ninja jobserver inside
  WSL (a FIFO on the Linux side, fed by a helper inside WSL; needs ninja 1.13 there); a variable
  with the granted width for every plain process (today only `{n}`); named subsets of a job file
  (`"sets"`, `--set NAME`; `--only` already pulls in what a process is `after`, in the must-pass
  form); a shorter temporary path (about 87 characters under Warden before a test adds its own,
  and one of wsl-project's tests has a limit of 99). Its figures, not checked here: 346 edges in
  about 6 s at width 10; the whole job of 37 processes in 566 s, alone at width 10. **Decided on 2026-12-03:** the shorter path, by Warden's root set to `C:\lt` on this machine (first `D:\lt`, moved the same day); and the variable, `DROVER_WIDTH`, built. The named subsets, `sets` and `--set NAME`, built the same day as version 0.3 of the text, not released. The jobserver inside WSL: an option for the future, not scheduled (owner, 2026-12-03), after the measurement below.
- **The WSL builds, measured for the jobserver question** (2026-12-03, by wsl-project's session
  at the owner's word, "Measure CMake builds"; its figures from its own logs, not checked here).
  Routine runs under Warden with Drover of `spec-0.3.1`; each `lin-build-<cc>` has `"width":
  [1, 8]` and runs two CMake and ninja builds in a row, 242 edges.

  | Run | gcc | clang |
  |---|---|---|
  | Clean, both at once | 7 lanes, 33.3 s | 4 lanes, 37.5 s |
  | Clean, each alone | 8 lanes, 33.0 s | 8 lanes, 30.1 s |
  | Straight after (its `gen` step rewrites sources, so 31 edges rebuild) | 8.3 s | 9.0 s |
  | Up to date, `gen` excluded | 1.0 s | 1.0 s |

  Memory inside WSL, both clean builds at once: `MemAvailable` fell from 7,322 to 7,040 MiB of
  7,942. Its reading: the builds are bound by their serial parts and by sources on `/mnt/d`,
  not by `-j`; a jobserver would save no time, and no memory is at risk. These runs are also
  the first real use of two things of 0.3.x: `{n}` reaching a WSL process as the chosen width,
  and `--exclude` with followers that run. Five runs, no fault.
- **CPU limits in first use: a unit of several threads is ended late** (2026-12-04, from vitest-project's
  phase 402, pinned at `spec-0.4.0`, sent at the owner's word; its figures, not checked here).
  With a `cpu` limit of 1 s on 33 plain `node` units, 18 ended as `error` with the right
  messages and Drover exited 1; with `limits.cpu` of 1 the job ended as specified, exit 2, at
  1.047 s. But units ended "at" the limit had used 2.906, 2.641 and 1.938 s. The cause, read in
  `python/drover/run.py` (`_next_deadline`) the same day: Drover wakes when the unit could
  first reach its limit "if it keeps to its lanes", that is after what is left divided by the
  unit's weight, and never later than a second; a unit of weight 1 whose tree runs on three
  processors has used three times what was left by then. The limit holds; the stop is not
  prompt, and the message reads as if it were. Fixed the same day (owner: "Yes, fix it"):
  Drover now wakes after what is left divided by the machine's logical processors, with the
  same floor of 50 ms, and does the same for the job's CPU limit, which had the same fault.
  A unit of four busy children with a limit of 2 s was ended at 3.6 s before and is ended
  under 3 s now; two tests. It stands in releases 0.4.0 and 0.4.1.
- **Two wishes from the same message, neither asked for now:** a CPU limit set by the caller
  for one run (`--param` reaching `limits`, or `drover run --cpu N`), since vitest-project's lockstep,
  perf, bench and profile jobs do work that grows with their arguments and so carry no limit;
  and a process whose standard output is its product (perf, bench, profile), which vitest-project now
  tees to a file and prints after Drover exits, where an option could have Drover echo a
  passing process's output. vitest-project's limits now: `limits.cpu` 38000 for its tests, 300 for
  regen with 24 for each unit.
- **A resource of one checkout, with shared and exclusive holders** (2026-12-04, asked by
  vitest-project's phase 403 as a design request; its ledger item Z10, `cdr-fit-vitest-project-page.md`). Several
  vitest-project jobs run at once from one checkout: most only read the tree (test, lockstep, perf,
  bench, profile), and three rewrite it in place (regen, mutate, lockstep-clean). A reader
  beside a writer imports a torn set of generated files; two worktrees must not block each
  other. Its three reasons why the spec at 0.4.2 cannot say it, each checked in the code here
  the same day:
  1. scope `project` goes by the header's `project`, so every worktree shares the resource;
  2. `{"tree": "."}` is one checkout's, but the checker refuses `mode` on it and Warden holds
     it as a place, so two test jobs would shut each other out;
  3. **a defect:** `{"name": ..., "mode": "shared"}` in the header's `needs` passes the checker
     and the text allows it (job-file.md section 6), but Drover sends only the name and Warden
     holds a place. The shared mode is dropped in silence. Not fixed yet.

  What it asks, either of: `mode` on a tree need, honoured for the job's life; or a declared
  resource of scope "tree", one for each checkout, with the header's `mode` honoured. With
  waiting as today, and a waiting exclusive request stopping new shared grants, as for a
  unit's. Not decided: the owner's.
- **A wish beside it** (Z14): the lanes in use on the machine when a unit was released, in a
  variable or in the `run` line, for vitest-project's postmortems. Recorded, not decided.
- **C26: a temporary directory with read-only files in it was not removed** (2026-12-02, from
  Warden's log after wsl-project's job J-17). `shutil.rmtree(..., ignore_errors=True)` leaves
  every read-only file on Windows and says nothing; wsl-project's tests make such files. Warden's
  remover had it, and so had the runner for a unit's, a process's and a job's folder. Fixed the
  same day in both (`drover/clean.py`, and a copy in `warden/server.py`, since neither package
  imports the other); it stands in release 0.1.2.
- **Not Drover's, noted by the same session:** inside the Claude app `cmd /c build.cmd` fails with
  "not recognized", since `NoDefaultCurrentDirectoryInExePath` is set there; `.\build.cmd` works.
- **The same defect made those runs slow, and the width did not** (as that session reported
  them; its logs were not read here). Both runs at width 10, with no Warden:

  | Process | Temporary files on `/mnt/c` | On the Linux side | Alone, 2026-11-27 |
  |---|---|---|---|
  | `ca-oleaut-gcc` | 1980.5 s | 319.5 s | about 277 s |
  | `ca-oleaut-clang` | 1939.6 s | 360.5 s | about 277 s |
  | `k32-check-gcc` | 1302.3 s | 313.2 s | about 330 s |
  | `k32-check-clang` | 1303.1 s | 311.7 s | about 330 s |

  The whole job of 40 processes took 661.9 s in the second run, about 11 minutes, against about
  58 for the serial batch; 38 passed. The two that failed were a test of wsl-project's own, which
  counted listeners in the machine-wide `/proc/net/unix` and so counted a second run beside it:
  a test that was only ever run alone, found by running two at once.

- **A long exclusive holder and the wait limit** (2026-12-04, from vitest-project, "for the ledger", as
  release 0.7.0 was being built). vitest-project's `mutate` holds its checkout exclusively for hours;
  a reader started meanwhile would be ended by the default wait limit of 30 minutes though
  nothing is wrong, and a `mutate` behind a slow-tier run of 15 minutes or more is near it.
  Its three questions: whether ending a job that waits behind a holder that is visibly
  working is intended, or such a wait should count differently from one on a stuck holder;
  whether a value means "no wait limit"; whether a long exclusive holder is what the design
  wants to discourage, so that `mutate` should hold the tree for one mutant at a time. The
  design's own words (4.7): "A third batch behind two would still be ended; it is a
  setting." Not decided: the owner's.
  **Settled for now** (owner, 2026-12-04: "With null"): `"wait": null` is no limit, in
  release 0.7.0. vitest-project's preferred treatment stays a candidate: the wait clock stands
  still while what the job waits for is held by a job whose running units use CPU (any in
  the last few minutes), so that a deadlocked holder still lets the waiter's clock run. It
  needs Warden to know of a holder's CPU use, which only Drover measures. vitest-project also
  pointed at the commoner direction: a short writer behind a long reader, and the readers
  queued behind that writer.
- **Seen in use (2026-12-04): a job that only waited for lanes was ended at its wait
  limit.** By wsl-project's account, with the first half seen here in `status`: its job
  `wsl-project:all` (J-32, Drover of release 0.7.1, no `limits.wait`) had 9 units on offer
  and no lane for its whole life, behind `vitest-project:flake-batch` (one unit on 8 lanes) and
  `vitest-project:test` (one unit on 4), which together held the budget of 12 for over 30 minutes.
  At 1800 s it exited with code 4, "waiting for Warden's go"; the Warden was release 0.6.0,
  which does not say what a welcomed job waits for. The vitest-project jobs passed. Nothing was
  deadlocked: it is the known limit that the even share does nothing against long wide
  units, met by the default wait limit. It is the case of vitest-project's candidate above, and it
  argues against 30 minutes as the default for a wait for lanes. **Decided 2026-12-04:
  "Let's go for option 1"**: the default leaves out a wait that is only for lanes
  (`owner-decisions.md`). Built in Drover; vitest-project's candidate stays open for a resource held
  by a busy job.
- **Fixed in release 0.9.1 (2026-12-04, from vitest-project): a unit that waits for a resource kept
  the idle copy from the units behind it.** By vitest-project's account: its job has a resource
  `long-unit` of count 8 and a Droverish process with `copies` 16, one unit to a copy; 370
  units that need the resource are listed ahead of 349 that need nothing. Once 8 long units
  ran, the job stood at 8 of 12 lanes with 9 copies for 11 minutes, and no short unit
  started until the long ones ran out. Checked here in `_dispatch_warden`
  (`python/drover/run.py`) and shown by a test: the first unit that waited for the resource
  took the room of the one idle copy, and every unit after it found a copy that fits with
  no room left, so it was neither offered nor given a further copy. Starting a further copy
  for it, as vitest-project read the remedy, would not have been enough: the next unit waiting for
  the resource would take that copy too. Built instead: a copy's free places are counted
  once for the units that need a resource Warden grants and once for the others, so both
  kinds are on offer for one place; of two that are released for it the second gives its
  grant back and is offered again when a copy has room. This departs from R10 of the
  review of draft 6 (never more units on offer than the copies have room for). vitest-project's own
  job was not run here. **Seen in use the same night,** by vitest-project's account: under 0.9.1
  the same job ran its short units beside the 8 long ones on all 12 lanes, never more
  than 8 long units at once, 720 units passing in 949 s where 0.9.0 took 1100 s, with
  no warning. Checked here: vitest-project records `9c1bb41` for `modules/Warden`.

## Found by repeated runs (2026-12-04)

The two failures seen once each under load were chased: the full suite six times, and the
classes `Builds` and `Services` of `test_warden.py` thirty times beside it, each run's
output kept, at first under a `wsl-project:all` job that held all 12 lanes.

- **`test_an_idle_service_is_ended_early_for_a_job_that_declares_it_differently`: explained,
  a race in the test's stand-in service, not in Warden.** It failed 3 times in 36 runs of
  its class or the suite, each time with "Warden refused the job: service svc did not
  start: it exited with code 0 before it was ready. Its last output: the stand-in is
  listening", for the job `b` or the job `c`. The stand-in ends when it sees `svc.stop`
  and removes it; the stop command creates that file. A stand-in that sees the file while
  the stop command still has it open is refused the removal by Windows (checked:
  `PermissionError`, "being used by another process") and dies, the file stays, and the
  next stand-in finds it, removes it and exits before Warden has seen it ready. Shown by
  forcing it: with a stop command that keeps the file open for 0.3 s the old stand-in fails
  every time with that message, and one that tries the removal again passes. The stand-in
  now tries again (`SERVICE` in `test_warden.py`). Run alone, the test passed 60 times of
  60, so the race needs the other tests' load. What the first stand-in printed as it died
  was not seen by this session: the tests remove their folders.
  **Seen by the forked session, which chased the same test in the same checkout:** a loop
  of 150 runs of the one test, which on a failure printed Warden's words and the service's
  log before the folder went, failed 4 times, and each time the service's log has the
  stand-in's traceback, `PermissionError: [WinError 32] The process cannot access the file
  because it is being used by another process`, on `svc.stop`. A stress of the stand-in and
  its stop command outside Warden, 300 times, never showed it. With the stand-in that
  tries again the same loop passed 300 runs of 300. It was the fork that changed the
  stand-in (`owner-decisions.md`).
- **The ninja build test: not seen again in these runs.** The 30 runs of `Builds` and the 6
  of the suite passed it. **Chased since by a session of its own** (`ninja-build-flake.md`,
  its account; checked since by reading, which bore out what it says of the code and of
  the tests' changes and could check none of its runs, whose output was not kept): under heavier load,
  beside 12 CPU spinners, the class failed in 5 of 7 runs, each time by an assumption of
  the tests about timing and never by a fault of Drover or Warden; the tests were made
  sound without changing what they assert and then passed 28 runs of 28. Whether the
  failure first seen was one of these is inferred. Its finding about Drover: ninja was
  started before its tokens were asked for, so under load a real build ran its first edge
  narrower than it was granted. The tests' changes are in release 0.9.2; the finding is
  answered under Warden in release 0.9.3 and for a run alone after it.
- **A `ResourceWarning`, seen once and not explained.** A full run on `main` at `9afbe3a`,
  with other sessions' work on the machine, passed with one warning, "subprocess 36376 is
  still running", printed during `test_a_service_is_ready_when_its_pipe_is_there`. Eight
  other full runs of the night gave none, the run on the release's tree among them. A
  guess, not shown: that test ends at once after its job, so Warden is stopped while the
  service's stop command is starting, and `_gone` in `services.py` waits 5 s for that
  command and then lets it go.

### The `ResourceWarning` of the `Services` tests (2026-12-04, later)

"subprocess ... is still running", with `-W always::ResourceWarning`, in three full runs
of one day and none in the runs between them.

- **Seen:** once during `test_a_service_is_ready_when_its_pipe_is_there`; four in the run
  release 0.9.3 was tagged on, from about the 131st test to the 142nd of 168, tests not
  known, since the run was not verbose; two in a run with `-v` and `-X tracemalloc=12`,
  during `test_a_job_that_declares_it_differently_waits_and_then_gets_its_own` and
  `test_with_no_version_everything_is_compared`. All these tests passed.
- **Traced:** in both of the last, the process was a service's stop command, made in
  `services.py`, `_stop`, from Warden's `_tick`. That the first five were the same is
  likely and not shown.
- **The cause, read and then forced:** a test's `tearDown` calls `Server.stop()` from the
  test's thread, and `stop()` ended the services there, while the serving thread could be
  in `_stop`, between seeing the service alive and keeping the new stop command. `_gone`
  then found no stop command to wait for, and the one made a moment later was dropped
  while it ran. The tests' services have no hold-on time, so they are stopped just as a
  test ends. The Warden that runs for the projects calls `stop()` only from its serving
  thread and never had the race.
- **Done** (`e50db71`, the owner: "Yes, fix it"): `stop()` ends the services only from the
  serving thread or when none serves, and `serve` ends them as it leaves; `_gone` ends a
  stop command that outlives its 5 s.
  `Services.test_a_stop_command_started_as_warden_stops_is_waited_for` slows the start of
  the stop command by 0.5 s and stops Warden meanwhile; it fails on the code before.
- **Not shown:** that the warning is gone. One traced full run since gave none.

## Found by repeated runs (2026-12-08)

Two tests had each failed once in a full run and were listed as not looked into. The owner:
"Yes, the tests". Each run's output was kept.

- **`test_drover.Follows.test_one_that_uses_one_lane_gives_the_rest_to_one_that_would_use_them`:
  explained, the test's own.** `b` was to speak 0.3 s after `a`, and each counted its delay
  from its own start: when `a` started more than 0.3 s the later, `b` was told the seven
  lanes and `a` never. Shown on a copy of the commit before: with `a` made to speak 0.6 s
  late the test fails as it had (`7` is not in the list). Mended in the test: `follow.py`
  takes `FOLLOW_AFTER`, and `b` waits until `a` has been told a width; the three tests of
  that shape use it. With `a` forced late the mended test passes.
- **`test_warden.SystemLoad.test_the_jobs_are_told_the_lanes_and_come_down_by_themselves`:
  explained, and it showed a fault in Drover.** With the timeline in its message it failed 3
  times of 15, run beside a full run of the suite. Each time the loaded job was a second
  late twice. First, `other`, there before it, took all four raised lanes as the loaded job
  said `hello`, before that job had a unit on offer: `wait` began when a unit of `other`
  ended. Then the lane `wait` gave back went to `other` before `long` was on offer, and
  `long` began at the next end of a unit of `other`. Mended in the test: `other` has 24
  units and the test goes by its last four in order of beginning, not by a time. A first
  mend, which allowed a fixed second after the loaded job's end, failed once of twelve:
  a unit granted on the raised lanes began 1.4 s after its grant.
- **The fault: a job whose units follow one another lost its lane at each step.** Drover
  said `done` as a unit ended (`run.py`, `_finish`, `_grant_over`) and offered what that end
  made ready in its next pass. Warden shares a freed lane when it reads `done`: nothing of
  the job was on offer, and the lane went to another job that had units on offer, though it
  was above its share. The simulator did not show it and could not: its Drover offers in
  the same instant (`sim/world.py`, `unit_done`), so the real Drover differed from what was
  tried there.
- **Mended in Drover, release 0.11.3** (the owner: "Yes, look into it", "Yes, apply and
  run", "Commit and tag 0.11.3"). A `done` is kept (`dones`) until the pass has made its
  offers and is said then (`_say_done`, at the end of `_dispatch_warden` and as the loop
  ends). Warden is unchanged. `test_warden.Chain`: three lanes, a job of `first` and then
  `next`, and a job that would use every lane; `next` is to begin before the other job's
  third unit. On the code before it failed three times of three (`next` began 0.6 s after
  `first` ended, when a unit of the other job did); mended, it passed three of three, and
  in the full runs.
- **A job that arrives has nothing on offer at its `hello`: mended in Warden, release
  0.11.4** (the owner, 2026-12-09: "Look into the job that arrives with nothing on offer").
  Lanes that are free when a job arrives were wanted by no job, so nothing is lost there.
  The lanes its own `system-load` raises were: raised at its `hello`, they went to the jobs
  already there. `system-load.md` section 8 has the account.
- **Two other tests failed once, and are not explained:**
  `ServiceLanes.test_three_jobs_use_one_service_and_its_lanes_count_once` (peak 5, not 4)
  and `ServiceLanes.test_two_jobs_that_say_different_lanes_for_one_version_keep_the_first_ones`
  (1 at once, not 2), in a full run that the session's own repeated runs beside it had
  overloaded. Both passed in the three full runs made alone since. A guess for the first:
  the overdraft lane after a wait of 5 s, granted just as a unit's process was ending.
  Their assertions now say the timeline and Warden's log. Nothing is run beside a full run.
