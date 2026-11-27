# Inventory synthesis: what the seven projects do today

Written 2026-11-27 from the per-project inventories in this folder. It compares the projects, records the
owner's decisions made while the inventory ran, and lists what is still open. It proposes no design; that is
phase 2.

**How far to trust it.** Each inventory was written by an agent that read the project without running
anything, and tags every claim as stated, read or inferred. Figures here are the agents' unless marked
**[checked]**, which means the orchestrating session read the cited source itself. Each inventory lists its
own least-sure claims at the end of the agent's work; the ones that matter are repeated in section 9.

## 1. The owner's decisions (2026-11-27)

1. **Scope.** Builds count as much as tests. `<project>` and `<project>` are in scope. Four to six
   sessions typically build or test at the same time.
2. **Phase 1 is a static inventory.** No sampler, no suite runs.
3. **Runners work in small units.** "A runner should have work chopped up in reasonably small units, and
   distribute it among the lanes in real time - basically first available lane takes the next work chunk."
   This replaces "lanes balanced by recorded durations" in `CLAUDE.md`'s plan. The two complaints it answers:
   "runaway resource use, or - just as often - [...] long serial test suites".
4. **There will be a central server.** The decision of 2026-09-16 against one (vitest-project
   `docs/job-slots-spec.md` section 8) "is likely wrong". The server:
   - sees the progress of every job submitted (a job is, for example, one project's test suite run), and
     shows all of them in one small stay-on-top window;
   - hands a build system such as ninja a number of logical processors chosen from what else is running;
   - keeps a history of jobs, to predict what a job needs next time, for example how much CPU time.
5. **When the server is down, a run waits.** It finishes the units that are running, keeps its queues,
   assumes every server-issued resource has been taken away, and waits for the server to come back.
   Meanwhile it "can keep one unit going, just to make some progress without a server. It becomes serial
   work then, and that's fine." Left for the design: a unit that needs a named lock cannot be that one unit,
   since no server is there to grant the lock.
6. **A switch for running with no server** (standalone, at a given width) may exist: "we expect not to use
   it. Can't hurt I guess."
7. **The server's language is not decided.** The approach must stay flexible and reusable for future
   projects.

## 2. Width: who takes how many processors

The machine has 8 cores and 16 logical processors **[checked]**. WSL has no processor cap (`.wslconfig` holds
only `memory=8GB` **[checked]**), and wsl-project's log shows `nproc` = 16 there.

| Project, entry point | Default width | How it is chosen | Cap from outside today |
|---|---|---|---|
| ide-project, build | about 18 | ninja with no `-j` **[checked]** | `dev.bat -j N` by hand |
| ide-project, tests | 15, plus nested pools of 7, 10 and 16 | `os.cpu_count() - 1` **[checked]** | none |
| win32-project, build | about 18, three configurations in turn | `cmake --build` with no `-j` **[checked]** | none (cached environment drops variables) |
| win32-project, tests | 8 processes, about 2 busy threads each | `os.cpu_count() // 2` **[checked]** | `--jobs N` |
| vitest-project, vitest | 8 per run; two runs take 16 | `floor(availableParallelism() / 2)` **[checked]** | `Z80JS_JOBS=n` |
| page, vitest | 15 processes | vitest's default; nothing configured **[checked]** | `VITEST_MAX_WORKERS` |
| docs repo, build | 16 lanes plus the main thread | `os.availableParallelism()` **[checked]** | none but process affinity |
| docs repo, `test.bat` | serial, with two bursts of 16 or more | `os.cpus().length`, `availableParallelism()` | none |
| docs repo, IDE lanes | 2 to 6 IDEs, about 13 processes and 1 GB each | fixed `--jobs` defaults **[checked for the lane runner]** | `--jobs` |
| wsl-project, `check-all.sh` | 16 across two compiler lanes | `nproc` divided by lanes **[checked]** | `JOBS` |
| wsl-project, rest of the batch | 1 | serial steps | not needed |
| LLVM cache server | 1 or 4 threads | whoever starts it first | none; it sits outside every suite's process tree |

Three kinds of behaviour, then:
- **All processors by default:** ide-project, both ninja builds, the docs build, page, wsl-project's check-all.
- **Half the machine by design:** vitest-project and win32-project's tests. Each is polite alone, and two of them
  together fill the machine.
- **Serial for a long time:** most of wsl-project's batch (about 58 min), docs `test.bat`, `book.bat`,
  `package-tests`, vitest-project lockstep `--fixpoint` (about 80 min) and `perf ab`.

**How often.** ide-project runs build plus full tests at every lifecycle point: 9 to 63 committed full runs a day.
vitest-project: about 5 full fast-tier runs and about 50 targeted runs a day. The docs build runs after every batch of
edits and in every new worktree. page is in maintenance.

## 3. How units are handed out today

| Project | Unit | Hand-out | Width can change mid-run |
|---|---|---|---|
| ide-project tests | 172 tasks, median 0.3 to 0.4 s | queue, long tasks first by a hand-kept list | no |
| win32-project tests | about 310 runs in chains, median 0.8 s | queue, longest chains first by recorded time | no (a semaphore fixed at start) |
| vitest-project vitest | 349 files, median 0.05 s | queue, longest first from vitest's cache | forks no; slots per file yes |
| vitest-project inner pools | tasks | first free worker, grows on a grant | grows; shrinks only by draining |
| page vitest | 29 files, 1.5 s in all | queue | no |
| docs build | tasks under a few seconds | shared scheduler | no |
| docs IDE lane runner | 42 lanes, median about 30 s | queue in list order | could: it re-reads the count each pass **[checked]** |
| docs `shoot_docs` | 74 jobs, median 40 s | queue, longest first by a hand-kept table | no |
| wsl-project check-all | components | static split by compiler, same order in both lanes | no |
| wsl-project batch, docs `test.bat`, `package-tests` | steps | fixed sequence | no |

Most runners already pull small units from a queue. What is missing everywhere is a width that follows a
grant while the run is under way; vitest-project's inner pools are the one partial exception.

**Units that set a run's length** (each over about 30 s):
- ide-project: `lifecycle.py self-test` (about 49 s, equal to the whole task phase; 263 self-tests sharing
  in-process state), two `test_cli.exe` shards, `orchestrator_test.py`, `test_coff.exe`, two scenario chunks.
- win32-project: 27 runs are 71 % of the time, nearly all `compare.py` at 30 to 86 s; `reindex --check` 74 s.
- vitest-project: four fast-tier files of 36 to 83 s; slow-tier single emulations with no checkpoint; eight lockstep
  corpora of 6 to 12 min each.
- wsl-project: k32state 325 s and oleaut 268 s are 71 % of each check-all lane; one selftest,
  `the_end_of_the_process_is_bounded`, takes 76 to 77 s and runs five times per batch; oleaut passes only on
  the totals of one whole run.
- docs repo: four IDE lanes of 183 to 373 s are 54 % of an `ide-test` run; `book.bat` is one unit of 51 s.

**Units wider than one lane:** ninja; ide-project's nested pools and each `ide-project.exe` (up to 4 threads);
win32-project's app processes (about 2 threads) and numpy; vitest-project's `host-cpu-stress` (one file fills 8 slots);
an IDE lane (about 13 processes).

**A floor on splitting:** ide-project's C test executables run about 0.3 s, mostly process start; page's whole
suite is 1.5 s of tests behind 15 process starts; an IDE start costs 6 to 8 s; each wsl-project Linux step
costs a `wsl.exe` launch.

## 4. Exclusive and shared resources

| Resource | Project | Guard today |
|---|---|---|
| Afd device | wsl-project | `flock` on a file inside the checkout **[checked]**, so two worktrees do not exclude each other; held for the whole 325 s check though the Afd units take about 55 to 60 s; several steps that run the Afd groups do not take it |
| Private desktop | docs repo, ide-project, wsl-project (user32) | tbbroker slot |
| LLVM cache server | docs repo, wsl-project | a lease that keeps it alive; limits nothing |
| The checkout's build tree | every project | ide-project: a lock that refuses a second run; the others: convention |
| Fixed folders in `%TEMP%` | win32-project (`shimtest`, `crttest`), docs (`tb-twinserv`) | none; shared by every checkout and worktree |
| Fixed folders in the tree | wsl-project (`work/projects`, `work\k32state`, `work\peload`), vitest-project (`.lockstep/trees`, `latest.json`), page (`dist/`) | none |
| Fixed ports | docs 4000 and 4180, page 8080 | none |
| Registry | docs add-in settings keys | lanes sharing a key are kept apart inside one run only |
| Sound device | win32-project real-time runs, `shimtest` | none |
| Clipboard, GPU | ide-project | none |
| An idle machine | vitest-project `perf ab` | it measures outside load and re-runs spoiled rounds |

Worktrees multiply all of this: ide-project has six besides the main checkout, vitest-project a second (`vitest-project-8051`),
wsl-project an `r2e` worktree, win32-project one.

## 5. Sensitivity to load

Every project but page records failures caused by a busy machine:
- ide-project: a 30 s watchdog raised from 10 s and 20 s; a run failed with about 13.5 processors of other load.
- docs repo: 10 s limits on each IDE phase, outrun "under four lanes"; `shoot_docs` retries once.
- wsl-project: 10 s compiler phase limits, 3 s and 500 ms cross-process waits, Afd timing margins, a
  one-retry policy.
- vitest-project: about 74 per-test timeouts of 10 to 120 s; its history records red runs from contention.
- win32-project: `shimtest` times real intervals to within 2 to 20 %; a starved machine failed it once.

So a core budget is also a correctness matter here, and time a unit spends waiting for a grant must not count
against its timeout. vitest-project already excludes its broker waits from test timers.

## 6. Progress and history today

| Project | Live progress | Per-unit record | CPU time | Run identity |
|---|---|---|---|---|
| ide-project | none per task; the log is written at the end | wall and CPU per task, logs committed | per task and per run, by job object | log name; commit by which commit holds the log |
| win32-project | regular prose, start and end per run, total known first | latest wall seconds per name | no | none |
| vitest-project | prose; the perf kit writes JSON lines | none for a green run; one line per run in `runs.jsonl` | perf kit only | run id, commit, arguments, environment |
| page | minimal under Claude Code | vitest's cache only | no | none |
| docs repo | prose; JSON lines from `TB_TIMINGS` and `shoot_docs --events` | scattered | no | none |
| wsl-project | prose on `main`; step and unit notes on the unlanded r2e branch | wall time in prose | no | batch name and compiler |

Unit names are stable enough to match history to the next run, with churn to handle: renamed suites, split
tasks, counters used as names (docs `check_examples` batches), and files that no longer exist (67 of 416
entries in vitest-project's vitest cache).

## 7. What the projects already built that a common design can reuse

- **A written design for a machine-wide budget:** vitest-project `docs/job-slots-spec.md` **[checked, read in full]**.
  Serverless; slots are named pipes; one unit may always run without a slot; the budget defaults to half the
  logical processors. None of the three projects it names as implementers (vitest-project, ide-project, page) implements
  it **[checked for ide-project and vitest-project]**. Its rules on batching, on holding only what the remaining work
  needs, and on never blocking while holding a slot still apply to a server design.
- **A grant protocol in daily use:** vitest-project's per-run broker. Line-delimited JSON; the client sends
  `want{n}`, the server answers `grant{n}`. A run joins whatever address `Z80JS_JOBSERVER` names
  **[checked]**, so a machine-wide server speaking it could stand in for vitest-project without a code change
  (inferred by the agent, not tried).
- **A lease that ends with its holder:** tbbroker. Connection plus held process handles, a FIFO wait, used
  from Node.js, Python and twinBASIC by three projects, one of them (ide-project) not a twinBASIC project. It
  knows nothing of cores or named locks, its parser cannot take a list field, building it needs the
  twinBASIC IDE, and three vendored copies follow every change. In two weeks of logs no lease ever waited.
- **CPU accounting per unit:** ide-project puts each task, and ninja, in a job object and logs wall and CPU time.
- **Machine-readable progress:** wsl-project's `progress.log` on the r2e branch; docs `TB_TIMINGS` and
  `shoot_docs --events`; vitest-project's perf records and its broker's `stat` reply.
- **Ordering by history:** win32-project and vitest order longest first from recorded times; ide-project and docs
  `shoot_docs` do it from hand-kept tables.
- **Other locks worth a look:** wsl-project's reader/writer `MUTRUN_GATE` and its network namespace per
  slot; ide-project's per-checkout lock.

## 8. Traps in this machine's environment

- **`%LOCALAPPDATA%` is redirected inside the Claude desktop app** to
  `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local`. The listing a session sees at
  `%LOCALAPPDATA%\tbbroker` is that package folder **[checked]**. The agent reports the real folder holds
  only logs. Any server, pipe or settings file must be found the same way from inside and outside the app.
- **A process started from inside the app may die with it.** ide-project's notes say app processes sit in a job
  that forbids breakaway, and ide-project starts tbbroker through WMI for that reason.
- **WSL.** tbbroker cannot be reached from WSL (inferred). wsl-project already uses 127.0.0.1 forwarding
  between WSL and Windows for the compiler handshake.
- **Hyper-threading.** Sixteen logical processors are eight cores; vitest-project and the job-slots spec budget eight
  for that reason.
- **Process starts are not free.** ide-project records an AMD display driver leaking kernel pool on every process
  start, which matters to any suite that starts thousands of processes.
- **Drive D: filled up on 2026-11-27** and two agents' writes failed for lack of space; the owner freed space
  the same day. win32-project's `build/tools-out` held about 39 GB and a full run there writes about 3.2 GB.
  Disk is a shared resource too.

## 9. What the inventory does not establish

- **Real concurrent load.** Everything above is what each suite asks for, read from code and from the
  projects' own logs. Nothing measured several suites running together.
- **ninja.** The installed version was not found (ninja is not on the default PATH), so its default width of
  18 and what it supports for a jobserver on Windows are unverified.
- **Tool defaults read from minified or binary code:** vitest's worker defaults, Biome's and `tsc`'s thread
  counts, MSVC's link-time code generation threads.
- **Whether capping variables work as assumed:** `PYTHON_CPU_COUNT` for ide-project's pool; affinity for the docs
  build.
- **Durations taken from file times** and not from a timer: wsl-project's check-all (about 19 min) and whole
  batch (about 58 min), vitest-project's lockstep and perf timings, docs `package-tests` (27 min).
- **Missing timings:** docs `addin-test` and `ide-test` totals, per-package times in `package-tests`,
  vitest-project slow-tier solo times since phase 318, page's wall time for anything.
- **Not inventoried:** worktrees and sibling checkouts (`vitest-project-8051`, `ide-project-*`, wsl-project's `r2e`),
  and any project outside the seven.

## 10. Corrections to `CLAUDE.md` found on the way

- tbbroker is built by the docs repo's `tbbuild.mjs`, which drives the IDE; tblaunch only compiles the same
  modules into itself.
- The Node.js client is `scripts/lib/tb-broker.mjs`; `tb-ide.mjs` wraps it. ide-project has its own Python client.
- The LLVM cache library is vendored at `scripts/lib/llvm-cache/` (docs repo) and `linux/vendor/llvm-cache/`
  (wsl-project), not `tools/llvm-cache/`.
- wsl-project's `check-all.sh` takes about 19 min, not about 11, and the batch about 58 min.
- ide-project is a native Windows IDE and compiler in C (MSVC, ninja, Python test runner). page is a small
  vitest project in maintenance.
