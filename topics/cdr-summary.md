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

What the projects' ports found, as it stands; what was fixed is said in one line, and git
history has the accounts.

- **C25: a WSL process's temporary directory is on the Linux side:**
  `/tmp/drover/<the job's folder name>/...`, made by the shell that starts the process or by
  one `wsl.exe` for a unit, and removed at their end and again at the job's.
- **C27: a ninja that first brings its manifest up to date** (CMake's `CONFIGURE_DEPENDS`, or
  an out-of-date `build.ninja`) prints that pass's status lines before `ninja: Jobserver mode
  detected`. So a build is ended only when a status line shows two or more edges running with
  no announcement; one that never announces the jobserver is let run with a warning.
- **A ninja jobserver inside WSL** (a FIFO on the Linux side, fed by a helper inside WSL; needs
  ninja 1.13 there): an option for the future, not scheduled. wsl-project's measurement (its
  account): its WSL builds are bound by their serial parts and by sources on `/mnt/d`, not by
  `-j`, so a jobserver would save them no time.
- **CPU limits:** Drover wakes to check a unit's CPU limit after what is left divided by the
  machine's logical processors, with a floor of 50 ms, and the same for the job's limit, so a
  unit of several threads is ended promptly.
- **Two wishes of vitest-project, recorded only:** a CPU limit set by the caller for one run (`--param`
  reaching `limits`, or `drover run --cpu N`), for jobs whose work grows with their arguments;
  and an option for Drover to echo a passing process's output, for a process whose standard
  output is its product.
- **A resource of one checkout, with shared and exclusive holders** (Z10): answered by `mode`
  on a tree request and on a named resource in the header's `needs`, since release 0.6.0.
- **A wish beside it** (Z14): the lanes in use on the machine when a unit was released, in a
  variable or in the `run` line, for vitest-project's postmortems. Recorded, not decided.
- **C26: a folder with read-only files in it** is removed by both Drover (`drover/clean.py`)
  and Warden (a copy in `warden/server.py`, since neither package imports the other).
- **Not Drover's:** inside the Claude app `cmd /c build.cmd` fails with "not recognized",
  since `NoDefaultCurrentDirectoryInExePath` is set there; `.\build.cmd` works.
- **A long exclusive holder and the wait limit.** `"wait": null` is no limit (release 0.7.0),
  and the default 30 minutes leave out a wait that is only for lanes. **Open, a candidate from
  vitest-project:** the wait clock stands still while what the job waits for is held by a job whose
  running units use CPU, so that a deadlocked holder still lets the waiter's clock run. It
  needs Warden to know a holder's CPU use, which only Drover measures. vitest-project also pointed at
  the commoner direction: a short writer behind a long reader, and the readers queued behind
  that writer.
- **A unit that waits for a resource does not keep the idle copy from the units behind it**
  (release 0.9.1; `_dispatch_warden` in `python/drover/run.py`). A copy's free places are
  counted once for the units that need a resource Warden grants and once for the others, so
  both kinds are on offer for one place; of two that are released for it the second gives its
  grant back and is offered again when a copy has room. This departs from R10 of the review of
  draft 6 (never more units on offer than the copies have room for).

## Found by repeated runs (2026-12-04)

- **The tests' stand-in service retries the removal of `svc.stop`** (`SERVICE` in
  `test_warden.py`). Windows refuses the removal while the stop command still has the file
  open; a stand-in that died of it left the file for the next one, which then exited before it
  was ready.
- **The ninja build tests:** `ninja-build-flake.md`.

### The `ResourceWarning` of the `Services` tests (2026-12-04, later)

- **The race, mended:** `Server.stop()` ends the services only from the serving thread or when
  none serves, and `serve` ends them as it leaves; `_gone` in `services.py` ends a stop command
  that outlives its 5 s. Before, a test's `tearDown` could end the services while the serving
  thread was making a stop command, which then ran unwaited ("subprocess ... is still
  running"). `Services.test_a_stop_command_started_as_warden_stops_is_waited_for` covers it.
- **If the warning comes back,** run the suite with `-v` and `-X tracemalloc=12` to name the
  test and the place the process was made.

## Found by repeated runs (2026-12-08)

- **Two tests that depended on timing were mended, the tests only.** In
  `test_drover.Follows`, a process that was to speak second counted its delay from its own
  start; it now waits until the other has been told a width (`FOLLOW_AFTER` in
  `fixtures/follow.py`). In
  `test_warden.SystemLoad.test_the_jobs_are_told_the_lanes_and_come_down_by_themselves`,
  `other` has 24 units and the test goes by its last four in order of beginning, not by a time.
- **A unit's `done` is said after the pass's offers** (release 0.11.3; `run.py`, `dones`,
  `_say_done`), so that a job whose units follow one another keeps the lane the first gives
  back when the order makes it the job's. Before, Warden shared the freed lane before the next
  unit was on offer. `test_warden.Chain` covers it.
- **The simulator's Drover is quicker than the real one.** It offers in the same instant as it
  says `done` or `hello` (`sim/world.py`, `unit_done`, `_arrive`); the real one sends two
  messages, and Warden makes a pass between them. Two faults lay in that gap: the one above,
  and a job's own `system-load` raised at its `hello` (`system-load.md` section 8). No other
  place has been looked for.
- **Two tests failed once, and are not explained:**
  `ServiceLanes.test_three_jobs_use_one_service_and_its_lanes_count_once` (peak 5, not 4) and
  `ServiceLanes.test_two_jobs_that_say_different_lanes_for_one_version_keep_the_first_ones`
  (1 at once, not 2), in a full run that other runs beside it had overloaded; they have passed
  in every full run alone since. A guess for the first: the overdraft lane after a wait of
  5 s, granted just as a unit's process was ending. Their assertions say the timeline and
  Warden's log. The owner's rule: another failure of either is the signal to look
  (`owner-decisions.md`). Nothing is run beside a full run of the tests.
