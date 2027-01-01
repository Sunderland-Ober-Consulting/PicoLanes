# What is still open from the review of draft 5, and what the ports and runs found

The review of draft 5 (2026-11-29) was made by eight reviewers, each through one lens. Its
findings are answered by the design (`design-server.md`, `design-runner.md`,
`design-protocol.md`) and by what is built. This file keeps what is still a fact to know, what is
open, and the findings that argue against a decision of the owner's.

## Platform facts the review measured

- **`subprocess` is not enough;** a raw `CreateProcessW` does all three things Drover needs (P6).
- **Python units ignore `TEMP` when `TMPDIR` is set** (P4); the runner sets `TMPDIR` beside
  `TEMP` and `TMP`.
- **Ninja looks at the semaphore only when an edge finishes** (P2): a build's width changes at
  edge ends only, in both directions. Through a wrapper, Drover cannot tell which ninja it got
  (P3).
- **Ending `wsl.exe` contains a process's session and nothing that has left it:** in a probe,
  `sh -c "sleep 311 & setsid sleep 312 & sleep 313"` ended at a wall limit lost its two ordinary
  `sleep`s and kept the `setsid` one. Killing `wsl.exe` kills the Linux Drover before it can end its
  processes (F2). `nice` inside WSL does not reach the Windows scheduler (P8).
- **A scheduled task's defaults** stop a program after 72 hours and run it below normal (P7).
- **12 lanes and below-normal priority do not protect interactive work** (S5): 12 logical
  processors is all 8 cores; disk and memory are not budgeted. WSL's virtual machine has 8 GB.

## Findings that argue against a decision of the owner's

Each is labelled so in its review. They are listed here so that none is acted on by accident.

| Finding | The decision it argues against |
|---|---|
| S3: let running units finish when Warden is lost | "A job needs Warden"; a lost Warden ends the units |
| S7: grow the smallest version in place, and sample real load first | A throwaway prototype after approval |
| D1: a folder that outlives a job and is shared across jobs | "No temp dir will outlive its job" |
| D4: Warden takes desktops from tbbroker's pool, and does not end tbbroker (so decided since, 2027-01-01: `broker.md`) | Warden brokers desktops |
| Z5: a bounded "quiet" grant for `perf ab` | No job pauses the whole machine |
| Z6: most recorded vitest runs of a project were started by hand | vitest counts only under Drover |
| P1: start a service with Warden as its parent | Warden starts nothing |

## Found by a port

What the projects' ports found, as it stands.

- **C25: a WSL process's temporary directory is on the Linux side:**
  `/tmp/drover/<the job's folder name>/...`, made by the shell that starts the process or by
  one `wsl.exe` for a unit, and removed at their end and again at the job's.
- **C27: a ninja that first brings its manifest up to date** (CMake's `CONFIGURE_DEPENDS`, or
  an out-of-date `build.ninja`) prints that pass's status lines before `ninja: Jobserver mode
  detected`. So a build is ended only when a status line shows two or more edges running with
  no announcement; one that never announces the jobserver is let run with a warning.
- **A ninja jobserver inside WSL** (a FIFO on the Linux side, fed by a helper inside WSL; needs
  ninja 1.13 there): an option for the future, not scheduled. The measurement of a project of
  long Python units under WSL (its account): its WSL builds are bound by their serial parts and
  by sources on `/mnt/d`, not by `-j`, so a jobserver would save them no time.
- **CPU limits:** Drover wakes to check a unit's CPU limit after what is left divided by the
  machine's logical processors, with a floor of 50 ms, and the same for the job's limit, so a
  unit of several threads is ended promptly.
- **Two wishes of a vitest suite of thousands of short tests, recorded only:** a CPU limit set
  by the caller for one run (`--param` reaching `limits`, or `drover run --cpu N`), for jobs
  whose work grows with their arguments; and an option for Drover to echo a passing process's
  output, for a process whose standard output is its product.
- **A wish beside them** (Z14): the lanes in use on the machine when a unit was released, in a
  variable or in the `run` line, for that suite's postmortems. Recorded, not decided.
- **A resource of one checkout, with shared and exclusive holders** (Z10): answered by `mode`
  on a tree request and on a named resource in the header's `needs`.
- **C26: a folder with read-only files in it** is removed by both Drover (`drover/clean.py`)
  and Warden (a copy in `warden/server.py`, since neither package imports the other).
- **Not Drover's:** inside the Claude app `cmd /c build.cmd` fails with "not recognized",
  since `NoDefaultCurrentDirectoryInExePath` is set there; `.\build.cmd` works.
- **A long exclusive holder and the wait limit.** `"wait": null` is no limit, and the default
  30 minutes leave out a wait that is only for lanes. **Open, a candidate from the vitest
  suite:** the wait clock stands still while what the job waits for is held by a job whose
  running units use CPU, so that a deadlocked holder still lets the waiter's clock run. It needs
  Warden to know a holder's CPU use, which only Drover measures. It also pointed at the commoner
  direction: a short writer behind a long reader, and the readers queued behind that writer.
- **A unit that waits for a resource does not keep the idle copy from the units behind it**
  (`Session.dispatch` in `python/drover/session.py`). A copy's free places are counted once for the
  units that need a resource Warden grants and once for the others, so both kinds are on offer for
  one place; of two that are released for it the second gives its grant back and is offered
  again when a copy has room. This departs from R10 of the review of draft 6 (never more units on
  offer than the copies have room for).

## Found by repeated runs

- **The tests' stand-in service retries the removal of `svc.stop`** (`SERVICE` in
  `test_warden.py`): Windows refuses the removal while the stop command still has the file open.
- **The ninja build tests:** `ninja-build-flake.md`.
- **A `ResourceWarning` in the `Services` tests:** `Server.stop()` ends the services only from
  the serving thread or when none serves, and `_gone` in `services.py` ends a stop command that
  outlives its 5 s; `Services.test_a_stop_command_started_as_warden_stops_is_waited_for` covers
  it. If the warning comes back, run the suite with `-v` and `-X tracemalloc=12` to name the test
  and the place the process was made.

## Found by repeated runs (2026-12-08)

- **A unit's `done` is said after the pass's offers** (`session.py`, `dones`, `say_done`), so that a
  job whose units follow one another keeps the lane the first gives back when the order makes it
  the job's. `test_warden.Chain` covers it.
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
