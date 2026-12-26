# The design, where it changed since 0.21.2: PicoLanes at 6ba7445 (after release 0.29.0)

Reviewer DE. Lens: the design since the review of 0.21.2, and whether it still serves "runaway
resource use ... long serial test suites" now that PicoLanes is public and Drover runs alone on
Linux. Read: `WIP.md`, `STATUS.md`, `owner-decisions.md`, `README.md`, `AGENTS.md`, every file of
`spec/` but `monitor.md` and `shared-services.md`, `topics/` `linux.md`, `which-warden.md`,
`installed-warden.md`, `releasing.md`, `operating-warden.md`, `brake.md`, `replace-under-jobs.md`,
`design-server.md` sections 4.8, 8.5, 11, 12, `review-0.21.2/design.md`, `cdr-summary.md`; in the
code `warden/brake.py`, `warden/outside.py`, `warden/waits.py`, `server.py` (`main`,
`read_settings`, `background`, `replace`), parts of `dispatch.py`, `lanebase/__init__.py`,
`lanebase/posix.py` (`lock_folder`), `lanebase/command.py`, `drover/run.py` (`_look_and_run`,
`_cpu_total`), `drover/listing.py`, `drover/jobfile.py` (process fields, params), `drover/process.py`.
One probe, pure (`probes/DE/brake_small.py`, run with `python -I`; output in `brake_small.out`):
the real `warden.dispatch.Warden` and `warden.brake.Brake` with a made-up meter. Nothing else run.

## 1. Verdict

The core holds: one dispatcher with no I/O, a contract in `spec/` held to the code, and the
mechanisms added since 0.21.2 (the swap, `--repeat`/`--list`, `artefacts`, waits in the history)
are each sound on their own. What does not yet hold is the step from one owner's 16-processor
Windows machine to other people's machines. Three defaults were tuned for that one machine and
were not re-derived when the budget began to follow the machine in 0.28.0: **the brake's
thresholds (DE-1, probed: on a 4-processor machine with one processor of desktop work it stops
every grant without end)**, the processor count that ignores affinity and quotas (DE-3), and lane
counts in job files that are absolute (DE-9). On Linux the user's locks are not one place for one
user (DE-2). On Windows a stranger, and a stranger's CI, get a persistent Warden run from a
project's submodule with none of the protections AR-9 and the swap built (DE-4). `spec/` is still
written for Windows in a dozen places that are "right" by the repository's own rule (DE-6). The
biggest risks are DE-1 and DE-2: a quiet stall, and two holders of an exclusive resource.

## 2. Findings

### DE-1. The default brake, made for 16 processors and a budget of 12, stalls or throttles smaller machines — major

- **Where:** `python/warden/brake.py:18-24` (`at` P−2, `below` P−3, `after` 2 s, none below 4);
  `python/lanebase/__init__.py:44-54` (budget ¾ P, overdraft half the rest); `python/warden/server.py:2317-2325`,
  `:2338-2340`, `:2522` (a Warden on the usual pipe with **no** settings file gets `DEFAULTS`, the brake with them);
  `python/warden/dispatch.py:1112-1115` (braked: nothing granted); `:916-926` (`in_the_way` has no brake: the job is
  told it waits for lanes).
- **Scenario (probed).** A stranger's laptop of 4 logical processors, no settings file: budget 3,
  overdraft 0, brake at 2 and let go below 1. One job of CPU-bound 5 s units. With no desktop
  load the brake engages as soon as two of the job's own three lanes run, and holds until the
  2 s average falls under 1: 138 units in 300 s against 177 without it (78 %). **With an IDE and a
  browser using one processor, the average never falls below 1: 3 units in 300 s, the brake on for
  298 s.** On 8 processors (budget 6, brake at 6/5) the job's own full budget engages it: 85 to 92 %
  of the throughput, lanes idle. On 12 it costs 3 to 8 % with one processor of desktop load; on 16,
  nothing (`probes/DE/brake_small.out`). The waiting job is told it waits for lanes, which the
  default wait limit leaves out, so it waits without end while `status` shows the lanes free;
  only `status` names the brake. A Windows CI VM of 4 vCPUs is the same case.
- **Why:** "14 of 16, 2s" (2026-12-20) was set beside a budget of 12 and an overdraft of 2, so it
  engages only at PicoLanes' own full use plus the overdraft. The decision of 2026-12-26 ("Warden's
  defaults should indeed be worked out from the machine's own core count") moved the budget and the
  overdraft and kept the brake at P−2, which on P ≤ 8 is at or below the budget itself. That is the
  measured load holding back the lanes it was meant to protect, which the decision "Lanes, load as a
  brake" ("may only hold grants back, never allow more") did not mean to make a second budget.
- **Also:** `STATUS.md:79`, `spec/CHANGES.md:121`, `topics/brake.md:48-49` and `python/README.md:264-265`
  say that only a Warden with a settings file has a brake; since 0.28.0 every Warden on the usual
  pipe has it, file or none. And `warden/waits.py:30-60`, `:124` reckon "lanes free while a unit that
  would fit waited for lanes alone" from the budget only, so lanes the brake held count as the
  scheduler's waste.
- **Confidence:** confirmed by probe (the dispatcher and the brake are the real ones; the load model is
  one processor per running unit plus a constant).
- **Mend:** derive the brake from the budget: engage at no less than budget + overdraft + 1, capped at
  P, let go one below, and none where that leaves no headroom; 16 keeps 14/13 only if the owner wants
  that kept. Tell a braked job "held back by the brake" (a wait reason beside `lanes`), and take
  brake-held lanes out of `waits.free_lanes`. **Test that fails before:** for P = 4 and 8,
  `brake.default` with the default budget does not engage under a job that uses exactly its budget
  with one processor of outside load (the probe, as a test on a set meter).

### DE-2. On Linux the user's locks are in a folder chosen by an environment variable, so two runs of one user need not see each other — major (argues against a decision, marked)

- **Where:** `python/lanebase/posix.py:39-47` (`lock_folder`: `$XDG_RUNTIME_DIR/drover` if that is set and a folder,
  else `/tmp/drover-<uid>`).
- **The decision:** "A lock of scope `project` or `machine` is the user's ... a file in
  `$XDG_RUNTIME_DIR/drover`, else `/tmp/drover-<uid>`" (2026-12-26, "Per user").
- **Scenario.** One user's interactive run (a desktop or SSH login under `pam_systemd`, so
  `XDG_RUNTIME_DIR=/run/user/1000`) holds `{"tree": "."}` or a `machine` resource. A second run of
  the same user from cron, a CI runner installed as a systemd service, `env -i`, `sudo -u`, or a
  container exec has no `XDG_RUNTIME_DIR`, so it locks `/tmp/drover-1000/drover-<hash>.lock`, a
  different file: both take the exclusive resource and run together, which the job file declared
  must not happen. A service unit with `PrivateTmp=yes` splits `/tmp` itself. "Two runs of one user
  exclude each other" (`linux.md` section 2) holds only when both have the same environment.
- **Confidence:** confirmed by reading; not run (Windows here, and the trials ran as root in WSL,
  where `XDG_RUNTIME_DIR` is set the same way for both runs).
- **Mend:** a place from the uid alone, never the environment: Linux abstract-namespace Unix
  sockets (`\0drover-<uid>-<hash>`, one name per place) behave as the Windows named mutex does, are
  released by the kernel at death and are untouched by `PrivateTmp`; or always `/tmp/drover-<uid>`
  and say that `PrivateTmp` splits it. **Test:** two runs on one `machine` resource, one with
  `XDG_RUNTIME_DIR` set and one with it removed: the second waits (fails today).

### DE-3. The budget and a run alone's width count the machine's processors, not the ones the process may use — major

- **Where:** `python/lanebase/__init__.py:39-47` (`os.cpu_count()`), used by `warden/dispatch.py:31`,
  `drover/run.py:2800`, `warden/brake.py:15`, `warden/load.py:26`.
- **Scenario.** Linux CI is now a stated target ("CI and the projects' tools call the same
  command on both systems", 2026-12-26). A job in a container limited to 2 CPUs (`docker --cpus 2`,
  a Kubernetes CPU limit, a GitLab runner) on a 64-thread host: `os.cpu_count()` is 64, so the run
  goes 48 wide on two processors' worth of quota, the runaway use PicoLanes exists to stop, and
  timing-sensitive tests fail by load. `taskset -c 0-3` and a cpuset (`--cpuset-cpus`) are the same;
  on Windows a job object with an affinity or a CPU rate limit, as CI agents and sandboxes use.
- **Confidence:** confirmed by reading.
- **Mend:** on Linux `len(os.sched_getaffinity(0))`, lowered by the cgroup's `cpu.max` quota where
  there is one; `os.process_cpu_count()` on 3.13; on Windows the process's affinity. One function in
  `lanebase` serves all five places. **Test:** with `sched_getaffinity` patched to two processors,
  `lanebase.budget()` is 1 (fails today).

### DE-4. A stranger's Warden, and a stranger's CI's, is the first run's submodule, outside every protection built for the owner's — design (argues against two decisions, marked)

- **Where:** `python/drover/run.py:2751-2755` (a run on Windows that finds none starts one);
  `python/warden/server.py:326-332` and `python/warden/outside.py:20-46` (started through WMI, "the user's environment and
  not this process's"); `server.py:362-373` (`--replace` refused on the usual pipe with none installed);
  `README.md:43-53` (nothing about `--install`, or that a server stays up).
- **The decisions:** "A routine run that finds no Warden starts one in the background" (2026-12-02);
  "A step at the release installs it ... a project's run installs nothing. Chosen over each run
  installing its own release when that is missing" (2026-12-15).
- **Scenario.** A stranger follows the README: `git submodule add ...`, `bin\drover.cmd run`. A
  Warden starts from `modules\PicoLanes\python`, stays up after the run, keeps a 30-day history in
  `%LOCALAPPDATA%\Lanes`, and has that folder as its current folder, so Windows refuses to remove
  or move the project's checkout or worktree (`installed-warden.md` section 1, item 1, the
  repository's own record), a moved pin changes its files under it, and `--replace` is refused.
  Every protection of AR-9 and of the swap needs `--install`, which only this repository's
  release step does. In CI on Windows the same command (the README's for both systems) starts a
  Warden through WMI, outside the runner's process tracking: on a self-hosted runner it outlives the
  job and holds the next job's workspace, and every later job runs under the first one's code.
  `design-server.md:1133` and `owner-decisions.md:155-156` still say CI uses no Drover.
- **Confidence:** the folder and the refusal are confirmed by reading and by the repository's
  record; what a CI runner does with a WMI-started process is suspected (settle with one
  self-hosted run).
- **Mend:** a run that starts a Warden with none installed first installs its own release into
  `%LOCALAPPDATA%\Lanes\warden\<release>` from its own files (no git needed: the files beside it),
  and starts that; and a run goes alone where `CI` is set, or the README says `DROVER_STANDALONE=1`
  for CI. The README says that a Warden stays up, where it writes, and `bin\warden.cmd --stop`.
  **Test:** `test_installed` with no installed release: a run's start leaves an installed copy and a
  Warden whose `folder` is not the checkout.

### DE-5. On Linux, nothing holds several runs to one budget, which is the owner's whole complaint — design

- **Where:** `README.md:35` ("each run keeps to its own width"), `AGENTS.md:15` ("two runs of
  `--width 12` on 16 logical processors are 24"), `drover/run.py:2800`.
- **Scenario.** The case PicoLanes was made for, four to six sessions running suites at once,
  on Linux: each run takes ¾ of the processors, so four runs ask three times the machine. The
  named locks are shared between runs; the lanes are not.
- **Not against a decision:** "Drover will never find a working Warden on linux" stands; this needs
  no server. The user's lock folder (after DE-2) can hold a pool: N slot locks, N the budget, a unit
  of weight w taking w of them, all or none, before it starts, and the kernel freeing them when a
  run dies. The same pool on Windows (a named semaphore) would make two `--alone` runs share too.
  What it lacks beside Warden: fairness between jobs, keeping for wide units, the history.
- **Mend:** as above, for `--alone` on both systems. **Test:** two runs alone of 8 units of weight 1
  on a budget of 4: never more than 4 at once across both.

### DE-6. `spec/` says Windows where it now means "the machine", and is "right" where it is stale — minor

`spec/` is right where it and the rest differ (`WIP.md`), so a stranger on Linux is told wrong things:

- `spec/job-file.md:331-333`: run alone, a `project` or `machine` resource "is a named mutex of Windows";
  `:860-861` a temporary directory "under `/tmp/drover`"; `:891-893` CPU time "on Windows"; `:76` `host` is
  `windows` by default, which on Linux means Linux.
- `spec/running.md:104`: logs under `%TEMP%\drover\logs` (on Linux `<temp>/drover-<uid>/logs`,
  `run.py:2690-2695`, `:2814`); `:154` result.json's `cpu` is `null` "off Windows", but 0.29 measures it
  there (`run.py:786-794`, `posix.ProcMeter`).
- `spec/README.md:65`, `:71`, `:79`, `:80`: CPU limits, `priority`, `artefacts`, `--repeat`/`--list` "on
  Windows and inside WSL", while the Linux row (`:81`) says otherwise; `spec/droverish.md:242-244` and
  `:136` the same.
- `README.md:11-12` and `spec/README.md:152-153`: a file for an earlier version "runs unchanged",
  but `spec/CHANGES.md:42` says a file below 0.25 whose parameter holds a brace is now refused, and
  so is a caller's `--param pattern=\d{3}` at any version (`jobfile.py:624-629`).
- `spec/README.md:180-182`: "The projects on this machine are few and move together, so a Drover is
  expected to drop an old version soon": the policy of one owner, now in a public contract.
- `python/drover/process.py:468` writes `v` = the release's version, so a program that imports it
  needs a Drover at least as new as the module even when Droverish did not change; the Node module
  writes 0.4 for the same reason the other way.

**Confidence:** confirmed by reading. **Mend:** one pass over `spec/` with Linux beside Windows, a
`host` named `native` (with `windows` kept as its alias), and `process.py` writing the lowest
version whose lines it uses. `test_docs` could hold the "What works" rows to `linux.md`.

### DE-7. The README's first run fails on a stock Ubuntu, and a job file cannot name an interpreter portably — minor

- **Where:** `README.md:60-71` (`"run": ["python", "-c", ...]`, then `bin/drover run first.job.json`
  on Linux); `python/lanebase/command.py:33-46` (found as written, through `PATH`); `bin/drover:10`
  (`python3`).
- **Scenario.** Ubuntu 24.04 has no `python` unless `python-is-python3` is installed. `bin/drover`
  starts Drover under `python3`, and the checker then refuses each process: its program does not
  exist. The Linux trials ran inside a venv, which has a `python`, and so did not meet it. More
  broadly, the decision that CI "calls the same command on both systems" meets a job file that has
  no per-platform command and no name for Drover's own interpreter: a parameter with a default and
  `--param python=python3` on one system is the only way.
- **Confidence:** confirmed by reading.
- **Mend:** a placeholder `{python}`, Drover's own `sys.executable`, in a new version of the text (it
  also keeps a test program in the job's venv); the README's example uses it. **Test:** `check` of the
  README's example with a `PATH` that has `python3` and no `python` passes.

### DE-8. `--list` starts a Droverish process whatever its `after` says — minor

- **Where:** `python/drover/listing.py:50-85` (every selected Droverish process is driven to `listed`; no
  `after` is looked at); `spec/running.md:60-66`; `spec/droverish.md:120-121` (no rule that a list may not depend
  on what came before).
- **Scenario.** The spec's own example: `petest` follows `win-build` (`spec/job-file.md:21`). On a clean
  checkout `--list` starts `petest.py --drover` before anything is built: a program that lists its
  tests from what the build makes (a test binary's own `--list`, a generated table) fails, and
  `--list` exits 2; on a stale build it prints the stale list. The project that asked for `--list`
  has its build and tests in one job.
- **Confidence:** confirmed by reading.
- **Mend:** say in `droverish.md` section 4 that a list must not depend on a process it follows, or
  have `--list` name such a process `(follows a build: not listed)` instead of starting it. **Test:**
  a job whose Droverish process runs a file its plain `after` process writes: `--list` does not exit 2.

### DE-9. Lane counts in a job file are absolute, and the budget no longer is — minor

- **Where:** `spec/job-file.md:709-711` (a backstop over the budget: "the process is not run, and the job
  fails"; alone "runs by itself"); `:523-525` (a service's `lanes`); `:739-741` (`timing`); this
  repository's `python/tests/plain.job.json:5` (`"backstop": 4`).
- **Scenario.** With the budget at ¾ of the processors, a job file written on 16 processors meets
  budgets of 3 to 6 elsewhere. The repository's own plain run (1 lane and a backstop of 4) is refused
  under any Warden whose budget is below 5, every machine of 6 processors or fewer, so a contributor
  there cannot run `bin\tests.cmd --plain` or the release check; run alone the same process runs by
  itself. The same file thus fails under Warden and passes alone.
- **Confidence:** confirmed by reading the spec and the job file; the refusal in code not traced.
- **Mend:** under Warden, as alone: a backstop is cut to what the budget leaves, with a warning, and
  the process runs by itself. **Test:** a Warden of budget 4 and `plain.job.json`: it runs, warned.

### DE-10. Nothing measures whether the machine stays usable, and the owner is no longer its only user — design (argues against a decision, marked)

- **The decision:** "I am instantly aware when something goes awry with responsiveness/usability ...
  So let me be the usability probe" (2026-12-15, AR-5).
- **What is new.** PicoLanes is public, and its defaults now follow other machines that the owner
  does not sit at; DE-1 is a default that starves a stranger's work and that no record would show as
  such (the waits read it as idle lanes). The history keeps the machine's busy processors every
  10 s already (`past.SAMPLE`); what it lacks is a sign of the person's experience.
- **Mend, cheap:** beside each 10 s sample of `busy`, Warden keeps how late a thread of normal
  priority woke from a short sleep (the scheduling delay that a person feels as lag), and
  `warden.waits` reports its median and worst. Changes no grant. Settle by reading a day of it on
  this machine against what the owner felt.

### DE-11. What carries weight, and what could go — design

- **Fields accepted and not acted on, and reserved names, in a public contract:** `desktop`,
  `on_timeout`, `scratch`, `secret_env` (warned of, 28 versions), and `judge`, `cases`, `runs`,
  `fresh`, `group`, `measure`, `ready` (`spec/limits.md:24-25`). A stranger reads eleven names of
  features that do not exist; `secret_env` in particular promises something. Cut them from `spec/`
  until built; refuse them in a new version.
- **Two Linux containments:** inside WSL, cgroups for root only (`drover/wslcpu.py`); native Linux,
  sessions and `/proc` for any user (`lanebase/posix.py`, 0.29). WSL's gap for a user who is not
  root (`spec/limits.md:8-11`) is what the native path closes; a WSL process run by a Drover inside
  WSL would retire `wslcpu.py` (it needs a Python inside the distribution, which is its cost).
- **The even share between builds,** frozen since 2026-12-15 with no job that runs two builds at
  once, is still in `drover/builds.py` (1,133 lines) and in Warden. If no project has one by now,
  removing Drover's part is the cut AR-7 offered.
- **What carries weight, by the record:** Droverish with slots, plain processes with `after`,
  named resources, the swap (used under running jobs eight times, by `STATUS.md`), `--repeat`/`--list` and `artefacts` (asked
  for by a project), the backstop, services with lanes. `timing` and system load: left as decided
  (DS-8, closed), nothing new found.

## 3. Looked at and found sound

- `read_settings`: a missing file gives every default and writes nothing; a file that cannot be used
  starts no Warden; unknown keys are noted (`server.py:2333-2386`). The overdraft's cap from the
  machine's default budget (`dispatch.py:50-58`), as decided.
- The brake's own logic: an average over a whole window before engaging, reset under system load,
  a meter that cannot be read lets it go (`brake.py:122-149`); at 16 processors it costs nothing in
  the probe.
- The swap's design (`replace-under-jobs.md`): refused under system load, a lost connection and a
  Drover that cannot move; W2 listens beside W1; no state of `dispatch.py` crosses releases.
- `_look_and_run`'s order on Windows: a stopping Warden waited out within the wait limit, the start
  through WMI, the refusal with the start's steps (DS-1, DS-4, DS-5 of 0.21.2 mended as written).
- Linux: alone by itself with one line; the per-user folder made 0700 and refused when another's;
  logs and job folder under it (`run.py:2689-2699`, `posix.py:19-36`).
- `--repeat` and `artefacts` in `spec/running.md` section 1 and 3: tries never at once, `try-<k>`
  counted across `retry` and `--repeat`, copied before a follower's `run` line; consistent with each
  other and with `after`.
- `warden.waits`: read only, sleeps left out, the steps before a job's first unit (DS-9's mend),
  but for DE-1's point on brake-held lanes.
