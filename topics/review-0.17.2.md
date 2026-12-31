# Critical review of the design and the implementation, release 0.17.2

**2026-12-11.** Nine reviewers read the repository at `45b28c0` independently, each through one
lens. This file merges them: the verdict, the findings by cause, what the session checked itself,
where the reviewers disagree, and an order of work. The reviewers' own reports, with every scenario and the smaller findings, are in
[review-0.17.2/](review-0.17.2/); ids point into them. Line numbers are those of 0.17.2.

**What is mended.** Release 0.17.4 (`spec-0.17.4`) has sections 1 and 3; release 0.17.5
(`spec-0.17.5`) has the other mends of the table below ("in 0.17.5"). Each mend has a test that fails on the code before. The owner's
order: section 1, then section 3, then section 2, then section 5. **Section 5 is done** (its
last stage, 6, in release 0.18.4). Section 7, put before section 6 (the owner, 2026-12-14:
"Section 7 first"), is done, and section 6 is settled: of it only AR-9 was to be built (the last row below).

| Finding | Mended | How it stands |
|---|---|---|
| RU2, SP-2 | yes | No `--only` pattern that fits a unit, or no unit run: BROKEN. One pattern of several that fits nothing is a warning (a project's `--suite` sends two). `*` and `?` only (`drover/match.py`) |
| RU3 | yes | A process's `after` that names a unit nobody listed: not started |
| RU1 | yes | The loop reads for 50 ms at most before it looks at limits; a unit keeps its output's end. Not done: a check of `wall` in `_finish`, a bounded reader beyond the queue's 20,000 lines |
| SP-1, PL-6 (Drover) | yes | A program named with a folder is started from the process's `cwd` |
| RU4, RU5 (a unit's own `python`) | yes | A bare name is found through the job's `PATH`; the install manager's alias is started as its interpreter (`launch.interpreter`). A batch file's `python`: the row RU5 below |
| SP-3, FA-1 | yes | `droverish.unit_problems` is one check for `check`, `try` and `run`; a unit listed twice is an error |
| SP-4 | yes | A tree or `wait` outside the header is refused; `--known` and Warden's list are gone; an undeclared name in a unit's `needs` is an error in a run |
| FA-4 | yes | A fault in Drover is exit 2, with `drover-fault.txt` (the reviewers differed; the session chose 2) |
| PL-7 | yes | A name in `env` is matched without regard to case on Windows, in Drover and in Warden's services |
| SE1, SE2, LO-1 | yes | `warden/messages.py` reads each message off the loop, refuses `NaN`, `Infinity`, a number too large for a float and nesting past 64, and checks it by its kind before anything is stored. What is wrong ends that connection alone (`FAULT: ... is refused`); a bad `hello` is answered `no`. A job's admission in the tick is guarded as its message is. A service's `env` name with `=`, or a NUL in its texts, is refused at `hello` |
| SE3, PL-1 | yes | `Log.say` never raises; what was lost is counted and said with the next line that can be written |
| SE7 | yes | Only a root with `.lanes-warden-root`, or one with nothing but `J-...` and `.gone-...` (then marked), is emptied; a file in it is removed too |
| SE5 | yes | A second instance of a name at once has the first free `<name>.2.log`, ... |
| SE6, PL-9 | yes | The stop command is started suspended in the service's job object; nothing is waited for on the loop, `tick` reaps |
| PL-2 | yes | Both holders open with `CreateFile` and wait with `WaitNamedPipe`; versions `lease-v6-t4-3`, `broker-hold-2` |
| PL-3, PL-4 | yes | Damage is known by the error alone (plain `DatabaseError`); the prune is a step after the batch |
| PL-5 | yes | `_number` says `token` off or `void` for a grant that ended with no word of its own |
| SE4, AR-4 | yes | The owner, 2026-12-11: "Yes, guard them". The tick, the numbering and the record, the answers about the past and the monitors' batches run under `_shown`: a fault is logged once (`FAULT in ...`, then counted), the monitors and pending answers are dropped, and Warden goes on. In `state()` a fault in the numbering or the expected times leaves that figure out. Not guarded: what a job's own message does for the monitors (`_end_grant`, `_hello`), which a fault pins on that job |
| RU13, SE11, and of SP-6 and SP-12 the parts named here | in 0.35.0 | The owner, 2026-12-31: "Mend those five". A unit ended with a neighbour that reached its limit is charged with no death. `warden --stop` waits for the process it asked: one too busy to answer has not stopped, and its successor is not waited for. The checker refuses a ninja build whose `run` is no list, where it failed, and warns of a key given twice in one object and of a `wrapper` that is not found (warnings, since such a file may have run so for long; the key is an error after 0.35.0, the owner, 2026-12-31, "Make it an error"). A `plain` process that lists units is warned of. Two processes whose names differ only in case or in a replaced character have a log each. Tests in `test_drover_clock.Mistaken`, `test_warden.StopWaits` and `test_drover.JobFile`, which fail on the code before |
| PL-10 | in 0.35.0 | The owner, 2026-12-31: "Mend it". The usual pipe is named after the account (`lanebase.user`, by `GetUserNameW`; `pipe_usual_name` in Lookout), where a shell with a `LOGNAME`, `USER` or `LNAME` of its own started a second Warden with its own budget. The tests of a made-up user's usual pipe go by LANES_TEST_USER. Tests in `test_installed.Listed` and `lookout/tests/pipes.c`, which fail on the code before. A Drover of an older pin keeps the old rule: the same name where none of the three is set, as on this machine |
| SE13 | in 0.35.0 | The owner, 2026-12-31: "Mend it". A `hello` whose `pid` is not the process at the pipe's other end (`GetNamedPipeClientProcessId`, asked as the connection is taken) is answered `no`; where Windows does not say, it is believed as before, and after 0.35.0 the log has it. Test: `test_warden.Hung.test_a_job_that_names_another_process_as_its_own_is_refused`, which fails on the code before; every release of the skew test gives its own. Who may open the pipe stays as accepted (WP-1) |
| SE10 | in 0.35.0 | The owner, 2026-12-31: "Mend it". A second `hello` on a connection that has a job is a fault, which ends the connection, and its job goes the way of any that lost it; the first job stood as connected until Warden ended. Test: `test_warden_clock.SecondHello`, which fails on the code before |
| PL-11 | in 0.35.0 | The owner, 2026-12-31: "Mend both, please." A history that is set aside has the date in its name and is not written over, and its `-wal` goes with it; a clock more than a week past the last entry lets go of nothing older for a week, or until it is set back (`topics/history-store.md` section 8). Its first part, names kept for good, was mended before (`NAMED`). Tests in `test_warden.Stored`, which fail on the code before |
| FA-11 | in 0.35.0 | The owner, 2026-12-31: "Mend it". A run alone makes one lock for each resource, where it made one, and left its handle open, at every take. Test: `test_drover_clock.Mistaken.test_a_run_alone_makes_one_lock_for_a_resource`, which fails on the code before |
| SP-10 | in 0.35.0 | The owner, 2026-12-31: "Mend the three". In the Node module a null in `progress` and `case` is a value not given, and a name with a control character is refused as it is listed. Node has had `log`, `cpu` and slots since the review. Not taken up: a `follow` for Python, a way to start a child with no standard input from Node, one table of cases for both modules. Two tests in `node/test`, which fail on the code before |
| Mended with others, and never said here | closed | The owner, 2026-12-31: "Discard the mends that other mends have taken care of". Nothing is left to do for them: SE8 (with WP-7), SE9 (DS-1), RU10 (DV-5), RU11 (SP-3), RU12 (DR-5), RU16 (DV-3), PL-13 (FA-8), TE5 (FA-4), TE10 (TE6); AR-2, by a trial on the dispatcher; FA-7, since the simulator drives Drover's own `Builds` and `Jobserver` (section 5, stage 4); AR-12, since Warden goes by its history |
| Dropped | no | The owner, 2026-12-31, one by one. PL-12, the cache's holder waits 60 s for its lock and Warden 30 s for the holder ("Drop it"): none of 117 starts since 2026-12-26 failed, and a mend is a new `version` for every project. SE12, `d.svc` keeps a job's own service with lanes, and logs only grow while Warden runs ("Drop it"): some 100 bytes an entry, 330 KB of service logs, 1 MB of `warden.log` a day, which is read |
| RU14 | in 0.35.0 | The owner, 2026-12-31: "Mend it". Lanes granted to a process that `follows` and has closed its standard input are taken back at the next pass, and none is on offer for it (`Follower.untold`, `Builds.take_untold`), alone and under Warden, where they lay idle until it spoke again or ended. Not seen: one that closes it with a `width` line not answered, which it is taken to be about to answer. Tests in `test_drover.Follows` and `test_warden.Following`, which fail on the code before (a unit that needed the lanes began at 60 s, as the process ended). With it none of the small findings stands |
| SP-9 | its hint, in 0.35.0 | The owner, 2026-12-31: "Only the hint". `wall`, `cpu`, `retry`, `expect`, `w` or `needs` written on a process is refused with the words that it goes into `defaults`, and how. The rest, one way for each thing, is dropped. Test: `test_drover.JobFile.test_mistakes`, which fails on the code before |
| Design | done | AR-8 is built, in 0.35.0 (the owner, 2026-12-31, "Plan it", "The whole one"): [alone-dispatch.md](alone-dispatch.md). AR-11: the owner, 2026-12-31, "Correct those": the statements of `design-server.md` that the code contradicts are corrected, and the text is neither shortened nor split. With them every finding of this review is mended, dropped or decided |
| RU6, PL-8 | in 0.17.5 | A copy's end is known from its handle and its output both (`_ended`, a waiter thread). After its exit, its output may stay open `HELD_OPEN` (1 s) while its reader waits on the pipe; then its tree is ended, with a warning (`_overdue`). A plain process that closes its output and works on is left to its limits; a Droverish one is ended `EXIT_WALL` after, with a warning. No wait on the loop |
| RU7 | in 0.17.5 | A unit's `after` waits while a process of its namespace is pending or has not said `listed`; `"all"` too. RU12's list of the namespace is made only for `"all"` |
| FA-3 | in 0.17.5 | `_end` (job object first) is used in `_copy_died` for a copy still running, the refused version, the ninja build that takes no jobserver, and the copy that does not exit after its input closed. The job's end ends every copy not over, also one ended for a limit |
| SP-5 | in 0.17.5 | `msg` is made text in `_done` and in Node's `serve`; the line is sent inside the `try`, with an `error` if it cannot be |
| RU8 | in 0.17.5 | The owner, 2026-12-12: "For RU8, I'd go with an error." A Droverish copy that exits with a code other than 0, with no unit in flight and not ended by Drover (`Copy.ended`), is an error: BROKEN, exit 2 |
| RU9 | in 0.17.5 | What a unit wrote to standard error before its `done` is read first and is its own (section 5, stage 5, step 2). A plain process is judged once both outputs have ended. `spec/droverish.md` section 2 and `job-file.md` section 7 say so |
| RU5 (a batch file's `python`) | in 0.17.5 | The owner, 2026-12-12: "A: interpreter on PATH". Where the first `python` on a Windows process's `PATH` is the install manager's alias, Drover puts the interpreter's folder in front of it, in that process's `PATH` only (`launch.python_first`). Not covered: the alias by its full path, `py`, a service Warden starts. A venv a batch file activates comes first still, and is no alias |
| RU17 | in 0.17.5 | `spec/job-file.md` section 7 says what ends with a process |
| DI-1, AR-1 (TE1) | in 0.17.5 | `timing` work and system load shut each other out by two predicates (`_there`, `load_taken`), not as places in the load resource; no stop is made on the load |
| DI-2 | in 0.17.5 | A tool's weight is cut to the budget less the lanes of a service it waits for |
| DI-3, DI-9 | in 0.17.5 | A lapsed tool takes what is free while the bar lasts, and is kept for again after it; the bar is `keep_for` at most |
| DI-4 | in 0.17.5 | The owner: "A: keep for both". `timing` lanes are kept for a wide `timing` unit (`_timing_keeping`); a wide unit held up by resources whose turn is its job's has lanes kept and its resources kept with them (`_held_for`, stops of kind `keep`) |
| DI-5 | in 0.17.5 | `cycle(now)` counts what a stop's own unit waits for, a `timing` unit's wait for the load, and a request for the load that `timing` work keeps out |
| DI-6 | in 0.17.5 | Step 2 gives a resource that came free to a held-up shared request too |
| DI-7 | in 0.17.5 | The owner: "A: in the dispatcher". A header's hold is an `Admission` (`want`, `admit`), stopping and stopped as a unit's request; `_free_for` is gone |
| DI-8a, AR-3 | in 0.17.5 | The owner: "A: void the block". A waiting block above the settings' budget is out of `_block_waits`; the server refuses its offers (`_void_blocks`); its job ends with exit code 1 |
| DI-8b | bounded | No `several` stop while all of a unit's needs are there; `held_up` is kept, as step 2 reads it. A granted block that waits for a job's hold for its run, while that job waits for the block's lanes, is ended by the default wait limit: a job that has its block has every wait counted (Drover, `has_block`; the owner, 2026-12-12: "Go for B"). **For the future (the owner: "Note A"):** the cycle check counting a block's lanes, so that the pair is found at once. The random test leaves that mix out |
| DI-10 | in 0.17.5 | The owner: "A: settings', own load". `Job.most` is the settings' largest budget; the raised count only for a job that asks for the load |
| DI-12, DI-13 | in 0.17.5 | `bye` drops lent lanes; a `k` on offer or granted is refused, in the server and the dispatcher |
| TE2 | in 0.17.5 | A granted block's units are barred by no other job's stop, nor by "timing goes first" |
| TE3 | in 0.17.5 | `sim/test_random.py`, after `probes/fuzz.py`: 540 schedules in nine mixes, about 10 s |
| DI-11 | in 0.20.1 | The owner, 2026-12-13: "A: Drover's word". Drover says `sated` when a build holds lanes it does not use, and Warden counts its job for what it uses ([build-wants.md](build-wants.md), which says where it differs from the design chosen). Two scenarios and four tests failing on the code before. The first try, below, was taken out. Confirmed in the simulator: a build of two long edges beside another job's build held 6 lanes and used 2, and the other was held to 6. The reviewer's fix, wanting only with a token on offer, mends that, but a process that `follows` at its own greatest width also offers none and uses all it holds: it was cut to width 1 beside another job (`test_warden.Following`, two tests). Warden cannot tell the two apart; only Drover knows which build uses its tokens, so a mend needs a word from Drover (a protocol change). The reviewer's second half, `spare` from a build's offers, changed nothing in the scenario |
| DI-14 | in 0.20.1 | A job's services are all or none (`Services.want_all`): while one runs as another job declared it, or is stopping, the job uses none of the others and none is started for it. A test failing on the code before (two earlier jobs hold the services so that the crossing is certain) |
| LO-2 | in 0.17.5 | Every question has `SESSION_ANSWER` (10 s), or 10 s from its answer's last part, and is then asked again; the window says "Waiting for Warden's answer" or "Warden's answer could not be read" apart from "No Warden is listening" (`session_absent`) |
| LO-3 | in 0.17.5 | A refusal is kept apart from what is held (`refused`, `refused_span`): a refused far stretch is asked for again in a view under three quarters of the refused one's span, or after `SESSION_RETRY` (30 s); a refused near one is no longer taken for "nothing before", and is asked again after 30 s; the day view likewise |
| LO-4 | in 0.17.5 | A job in trouble (`connected` false, `not_reading`, `silent`, `stuck`, `ends_in`; `state_trouble`) is marked `!` in the strip's line and the chart's table, with a line each in its tip; the history's `why` is said in both heads. The owner, 2026-12-12: "Yes, add it": a monitor may `ping` (`spec/monitor.md` section 2); Lookout pings a live watch every 5 s and says "no word from Warden for N s" after 10 s |
| LO-5 | in 0.17.5 | `tests/pipes.c` (34 checks); `lookout_tests_asan`, the tests under the address sanitizer; `tests/generate.py`, 1,600 batches compared with the Python monitor, each a step of Lookout's job |
| LO-6 | in 0.18.1 | `state_backstop` (the last `backstop` of a grant's or record's `rows`, as listed) and `state_expected` (a unit's expected time from a job's `units`) in `state.c`, used by `past.c`, `strip.c` and `lanes.c`. Rows out of order: `past.c` took the highest lanes before, now the last listed, as `strip.c` and the spec; Warden sends them in order. The rest of the reviewer's cut (`model.c`, `colours.c`, one `look`, `VIEW[]` members) not done |
| LO-7 | in 0.17.5 | The wheel and `+`/`-` over the strip ask for nothing: the view is looked at first |
| LO-8 | in 0.20.1 | A clock is said also when it is more than a second (`SLACK`) from where counting since the last look brings it (`watch._moved`); `spec/monitor.md` section 6 says so. A test failing on the code before |
| FA-8 (section 5, stage 1) | in 0.17.5 | The owner, 2026-12-12: "Yes, add it". `python/lanebase/`, imported by both: `win.py` (`JobObject`, `resume`, process handles, `pipe_there`), `files.py` (`remove_tree`), and in `__init__.py` `VERSION`, `SPEC`, `PROTOCOL`, `LOAD`, `pipe_name`. The old names stay (`drover.cpu.Meter`, `drover.clean`, `drover.VERSION`). Behaviour unchanged. What it left, in 0.18.1 (the owner, 2026-12-13): `drover/launch.py` is `lanebase/command.py` (the old name re-exports it), and Warden's services are started through it, so a batch file there is quoted as Drover quotes one; a service or stop command that cannot be put in its job object is said (`Services._contain`); one `lanebase.ask`, under Warden's `ask` and `ask_state`; `lanebase.TIMING`, `LANES`, `TIMING_LANES` used by both. Two tests, failing on the code before. `Link.ask` stays: it asks on a job's own connection |
| FA-2, FA-9 (section 5, stage 2) | in 0.17.5 | One reader of units: `drover/droverish.py`, `UnitSpec.read(entry, defaults)` and `parse(line)`, for `check`, `try` and `run`; a run's unit holds a `UnitSpec`. A typed job: `jobfile.Job`, `Process`, `Service`, frozen; `Process.command(n)` and `environment(n)` replace `run`/`raw_run`/`env`/`raw_env`/`values`/`wrapper`, and a wrapper's placeholders are replaced (FA-2). `check` is six functions; `SINCE` is the table of what came with which version, with the rule that was missing: `system-load` came with 0.11 (FA-9). `try --job` starts a process with its wrapper and merges its environment as a run does. The problems and commands of the 135 job files on the machine are the same before and after. Not done: a run warns of no unknown attribute of a unit, as `try` does |
| LO-9 | in 0.17.5 | A Warden that refuses `once` too is asked again after 10 s, not at once; the place is kept at `WM_ENDSESSION`; the tip's width follows the DPI; a service's lanes that ended in a hole are `guessed`; `json_no_memory` says it in a box before Lookout ends |
| TE6, TE7 | in 0.20.2 | The owner, 2026-12-14: "Section 7 first", "A: release check". The release number's home is `lanebase` (`VERSION`, `SPEC`); `test_release` holds every other place to it; `bin\release-bump.cmd`, `release-check.cmd` (every gate in turn on a committed tree, the WSL test run, only the alias test may skip, a record by tree hash) and `release-tag.cmd` (a tag only for a checked tree, the summary in its message): [releasing.md](releasing.md). Its first trial found a fault the skipped WSL test had hidden: Drover's removals of a WSL unit's folder were never waited for (`ResourceWarning`), mended by `Launcher.wsl_reap`. TE6's lint is committed, in no release (the owner, 2026-12-15: "I want style to be normalized as well. Choose the most suited tool"): ruff 0.15.17, its formatter and its linter, held by `test_style.py` in every run of the tests, and `bin\style.cmd`; the formatting changed no syntax tree, and the linter found no fault. Not done: a flake history from the runs (TE11) |
| SP-8 | in 0.20.3 | The owner, 2026-12-14: "SP-8: result.json", "A: spec/running.md", "No version member". [../spec/running.md](../spec/running.md): the commands and options, every exit code, where the logs go, `result.json` member by member, a test that holds the members to it. The heads of job-file.md, droverish.md and running.md at 0.20, held to `lanebase` by `test_release`; the header table has `processes` and `sets`, the `version` row runs to 0.19; "not built" in the rows of `on_timeout`, `secret_env`, `artefacts`, `scratch`, the limits from history and Warden's defaults, `--list`, `--repeat`, `--rerun`; the checker's `PATH` said. Already so before: the exit codes in one list (section 10), the environment and Drover's `TEMP` (section 7) |
| TE9 | in 0.20.4 | The owner, 2026-12-14: "Go for the rest of section 7, in the suggested order". `WardenCase.tearDown` holds every Warden test to: its loop ends; no job, no admission, no place or share of a resource and no lane left; at most the budget and the overdraft in use at once; no FAULT or CRASHED the test did not provoke (`self.faults = True`). A job whose Drover is the test's own process is taken as exited, since Warden would end that process after its grace; a test that stopped Warden itself has only its log and its peak looked at. `together` fails if a job is still running after 120 s. Nothing in Warden was found at fault. Shown by a seeded fault (an admission that outlives its job): every old test passes, four fail on "admissions left". Not done: a resource nobody declares is swept even while held, so a leaked hold of one vanishes before the check sees it |
| TE8 | in 0.20.4 | The owner, 2026-12-14: "Every tag from a floor". `python/tests/skew.py` (`bin\tests.cmd --skew`, a step of the release check): every tag from the floor in `skew.txt` (`spec-0.17.3`), both ways with the tree, each pair under a Warden of its own: a small job under Warden (a resource, Droverish units, `after`), `status --json` naming that Warden's release, no FAULT or CRASHED. 28 pairs in about 42 s, all passing. Shown by a seeded fault (Warden reading `ports` of 0.18 as if every Drover sent it): the three Drovers of 0.17 fail, every older Warden passes; the Warden tests do not see it. Not done: a monitor of each release against each Warden beyond `status --json`; old against old |
| TE4 | in 0.20.4 | The owner, 2026-12-14: "A: Warden first". Every clock Warden decides by is one `Clock` (`warden/clock.py`): `Server.now()`, the monitors' batches, a client that does not read, the record's moments, the expected end; a job's process goes through `warden/procs.py`. `tests/virtual.py` drives Warden's own server on a `SetClock` with fake clients and processes; `test_warden_clock.py` has 23 tests of the grace, silence, not reading, the cycle check, the monitors' batches, the record and expected times, each well under a second. Eight real tests that only timed these are gone, and five are cut to what processes show (Hung, NotReading, Silent, Expected, Stored). Five seeded faults (the grace, the clock gap, silence shown at half, not reading closed early, a monitor's last batch) each fail their test. Not done: the services' hold times, which need real programs, and `Following`'s expected end. Stage 2 (the owner, 2026-12-14: "Go on with TE4's second stage, Drover's clock"): every clock the runner decides by is `Runner.time` (`drover/clock.py`), 38 reads in `run.py`, `session.py`, `alone.py`, `builds.py` and `start.py`, and the loop's waits on its queue go through it (`get`, `sleep`). `tests/drover_virtual.py` runs Drover's own runner on a `SetClock` that moves only when the loop would wait with nothing to read, against a scripted Warden and plain processes that run by a plan; `test_drover_clock.py` has 22 tests of the pings, Warden's silence and Drover's own stand-still, a lost Warden, the wait limit and what the default leaves out, a wait to begin, `stuck`, and a stop on request, each well under a second, at Drover's own constants (300 s, 1800 s). Four real `test_warden.Silence` tests that only timed these are gone; the pings over a real pipe, the refusal of an old Warden and a send to one that does not read stay. The `Resources` wait tests stay: they hold Warden's word for what a job waits for. Six seeded faults (the clock gap, the default's spared waits, the silence held out of the wait, `unstuck`, the early line at half its time, a first stop taken as a second) each fail their tests. Not done: Droverish processes, ninja and `follows` on the set clock (dips and the even share are plain calls to `Builds` already), a copy that leaves, the CPU limits; the watchdog and the services of a run alone keep real time |
| SP-11 | in 0.20.4 | The owner, 2026-12-15: "Yes, stage 1". `WIP.md` keeps the rules and an index (142 lines of 613); `STATUS.md` has what is in hand and open, `topics/operating-warden.md` and `topics/testing.md` the running Warden and the tests, `spec/limits.md` what is not built and the known limits. Stage 2 ("Yes, up to 0.18.1"): `spec/CHANGES.md`, the one home of the version history, held to the release by `release.PLACES`; `spec/README.md` 191 lines of 359; what only its table said is in `job-file.md` and `running.md` section 5. Stage 3 ("Build stage 3 on `markdown-it-py`"): `python/tests/test_docs.py`, on `mdread.py`: every link, the field tables of the header, a process, a service and a unit, the version each field needs (now a table in job-file.md section 1), the whole job files shown as examples, the shared services' declarations, and this release's row in `CHANGES.md`; ten seeded faults each fail a test. It found the first example of job-file.md naming two processes it did not have. Not taken from the proposal: an archive folder (the old reviews are in git history) and field tables generated from code |
| TE11 | in 0.20.4 | The owner, 2026-12-15: "Yes, TE11". `bootstrap.txt` has the release's tag and its commit, and a tag that moved is refused; a file in the exported folder that is not the release's is removed; every run leaves a line in `bootstrap/history.jsonl` with each test that did not pass: [bootstrap.md](bootstrap.md) |
| Section 6 | settled | AR-5's measure of how usable the machine stays is not built (the owner, 2026-12-15: "let me be the usability probe"), and its affinity trial is dropped ("Drop it"); projects not under PicoLanes are ported by the owner. AR-9: "B: install by release", in 0.20.4 ([installed-warden.md](installed-warden.md)). AR-10's floor for memory and disk is not built (the owner, 2026-12-15: "No, don't build"). AR-7's even share stays, frozen (the owner, the same day: "Keep, frozen"). AR-6's `quiet` is not built (the same day: "Keep the three"). Sections 5 and 7 are done (above); section 4 (Lookout's) is the LO rows above |

| Report | Lens | Ids |
|---|---|---|
| [arch.md](review-0.17.2/arch.md) | The design as a whole | AR |
| [dispatch.md](review-0.17.2/dispatch.md) | `dispatch.py` and the simulator | DI |
| [server.md](review-0.17.2/server.md) | Warden as a long-running server | SE |
| [runner.md](review-0.17.2/runner.md) | Drover's behaviour | RU |
| [factoring.md](review-0.17.2/factoring.md) | Factoring and practice, Python | FA |
| [platform.md](review-0.17.2/platform.md) | Windows calls, history, service holders | PL |
| [spec.md](review-0.17.2/spec.md) | The contract, the checker, Node.js, the documents | SP |
| [tests.md](review-0.17.2/tests.md) | Tests and releases | TE |
| [lookout.md](review-0.17.2/lookout.md) | Lookout | LO |

**How far each claim is checked.** "Reproduced" means that the session ran a probe of its own.
"Read" means that it followed the claim in the code. "Reviewer" means that the reviewer says it
confirmed the claim, and the session did not check it.

## Verdict

**The architecture is right, and nothing needs a rewrite.** One server that says `go`, one runner
for each job, one thread that owns the state in each, and a dispatcher with no clock and no input
or output that the simulator runs too. Lane arithmetic, tokens and the ending of a job came through
random tests and close reading with small faults only. Lookout's C had no memory fault.

**Four things are not right, and the first two make a green run or a waiting job untrustworthy:**

1. **Drover can say PASS when it should not** (section 1).
2. **The waiting rules can stop work for ever with lanes free** (section 2). Every one is two
   features meeting; the scenarios try features mostly one at a time.
3. **One fault anywhere in Warden ends every job on the machine** (section 3), and much of what now
   runs in its loop is display and history, written after the rule that allowed this.
4. **The same rule is written in several places**, and the copies differ (section 5). This is the
   factoring problem; file and class size are its symptom. It caused a good part of 1 to 3.

## 1. A false PASS

| | What happens | Checked |
|---|---|---|
| RU1 | **A `wall` limit is not kept while a unit prints.** The loop empties its queue before it looks at limits, and `unit.out += text` is quadratic. With a limit of 2 s and 50,000 lines, the unit ran for 39 s and is PASS. Under Warden no ping goes out meanwhile | Reproduced |
| SP-1, PL-6, RU4 | **The program that is checked is not always the one that is run.** `launch.args` uses the path it found only for a batch file; Windows then looks in Drover's own folder and current folder. A job file in folder A, run from folder B, ran **B's** `bin\t.exe` and said PASS. By the same route `python` is always Drover's own interpreter, whatever `PATH` says | Reproduced; the `python` case read |
| RU2, SP-2 | **A run that ran nothing is PASS:** a misspelt `--only`, or a `set` whose unit was renamed | Reproduced |
| RU3 | **A process whose `after` names a unit nobody lists starts at once.** Renaming a unit drops the order without a word. A unit's own `after` is refused in the same case | Reproduced |
| SP-4 | `{"tree": "."}` in a process's `holds` or a unit's `needs` is "good" to the checker, and the runner drops it: no lock is taken | Reproduced |
| SP-3, FA-1, RU11 | A wrong type in `defaults` or in a list entry is dropped (`"wall": "1"` is no limit) or read wrongly (`"needs": "afd"` asks for `a`, `f` and `d`). `"retry": "2"` ends Drover with a traceback | Reproduced for `defaults`; the rest read |
| FA-4, TE5 | A fault inside Drover exits with code 1, which means "a unit failed", and writes no `result.json` | Read |
| RU8 | A Droverish process that exits with code 3 after its last `done` is PASS, with no warning | Reviewer |

**The reverse, good work that fails or hangs:**

- **RU6, PL-8.** Drover knows that a process has ended by the end of its output pipe. A process
  that exits at once and leaves a child with the pipe keeps its lane as long as the child lives
  (reproduced: 12 s). With no `wall` limit that can be for ever. the review of draft 5 gave the
  cure; only the checker has it.
- **RU7.** A unit whose `after` names one listed later is "not run" if the later line has not come
  yet. The project's own modules send 200 units a line. Reproduced: 4 of 6 runs of 400 units
  failed, 2 passed.
- **RU5.** This answers WIP.md's "not checked": children of a `python` that was reached through
  the WindowsApps alias **do** leave the copy's job object. Their CPU time is not counted (3 s
  measured as about 0.1 s), and they outlive a limit. Reviewer.
- **FA-3.** `_copy_died` and three other places end a copy with `taskkill` and not by its job
  object, though `_end` exists and its comment says why. A child can be left. Read.

## 2. Work that waits for ever

All in `python/warden/dispatch.py` unless named. The default wait limit leaves out a wait for lanes
and for system load, so in most of these nothing ends the wait. **All but the last row stand in the
0.17.3 work too** (its `dispatch.py` was tried on 2026-12-11).

| | What happens | Checked |
|---|---|---|
| DI-1, TE1 | A unit that needs `system-load` and another resource stops `system-load` after 10 s, which bars `timing` units; "timing goes first" then bars that unit. 0 lanes in use, for ever; the cycle check sees nothing | Reproduced |
| AR-1 | A `timing` unit that also needs a resource bars **another job's** `timing` unit that needs nothing: 600 s with 11 lanes free | Reproduced |
| AR-3, DI-8 | The budget is lowered below a `--width` block that waits: no job gets a lane again | Reproduced |
| TE2 | A block that has been granted, and another job's stop on what its units need: 12 lanes held, none at work | Reproduced |
| DI-2 | A tool with a `width` that uses a service with lanes (`"busy": "wait"`, the default) never starts on an empty machine, if its most is above the budget less the service's lanes | Reproduced |
| DI-3 | A tool whose lane keeping ran out switches keeping off for the whole machine: another job's 5-lane unit started after 13 s without the tool, and never with it | Reproduced |
| DI-4 | A 3-lane `timing` unit beside a stream of 1-lane ones never starts, with 8 lanes free | Reproduced |
| DI-5 to DI-7, DI-10 | The cycle check misses a deadlock made through a stop; a shared request waits out a whole chain of exclusive ones; a header's exclusive hold waits out another job's shared units; whether a too-wide unit is refused depends on another job's system load | Reviewer |

The reviewers found no project's job that asks for `timing` or `system-load` yet, so the first two
will not have been met.

**The cause.** Six functions each decide what a request waits for (`_there`, `_barred`,
`_timing_first`, `timing_bars`, `_against`, and the server's `_free_for`), and the faults are
where they differ. `timing` and system load were built as places in a made-up resource, and so get
the rules for stops, which were not meant for them.

**The gap that let them through** (TE3): no test makes schedules at random, though `dispatch.py` is
ideal for it. Two reviewers each wrote such a test, and both found DI-1. They are kept in [review-0.17.2/probes/](review-0.17.2/probes/). Trial mends of about 15
lines (`trial-fixes.diff`, DI-1, 2, 5 and 12) passed 3,300 random cases without blocks and the 48
scenarios, by the reviewer's account.

### What is left of section 2

Every other finding of the section is mended (the table at the head of this file). The random
test is in the suite (`sim/test_random.py`).

- **DI-8b's first half** is bounded, not mended: a granted block that waits for a job's hold for
  its run, while that job waits for the block's lanes, is ended only by the wait limit. The
  owner's "Note A": the cycle check counting a block's lanes, for the future.
DI-11 and DI-14 are mended in 0.20.1 (the table).

## 3. One fault ends every job

| | What happens | Checked |
|---|---|---|
| SE1, LO-1 | **A unit listed with `"expect": Infinity` ends Warden and every job,** whenever a monitor watches. Python's JSON writes and reads it, and nobody checks it. Two reviewers reproduced it on their own Wardens | Read |
| SE3, PL-1 | **A full disk ends Warden:** `Log.say` raises, and the loop calls it everywhere. The log, the history and the jobs' `C:\lt` are on one drive, so one job can do it | Read |
| SE2 | Other unchecked values do it too: `w` of 1.5, 200 kB of `[`, a service's variable with `=` in its name | Read in part |
| SE4, AR-4 | Lane numbers, the record, the monitors' batches and expected times run in `_tick` with no guard beside the grants. **In part against the owner's decision** (2026-12-04) that a fault that cannot be pinned on one job ends Warden; that decision is older than all of these | Read |
| SE7 | A starting Warden deletes what is in the folder that `temp` names, with no check that it is its own. One mistyped setting empties a working folder | Read |
| SE6, PL-9 | A service's stop command that lingers stops all dispatch for 5 to 10 s | Read |
| SE5 | Two services with one name in two jobs share a log file, and one counts as ready by the other's line | Read in part |
| PL-2 | Both service holders' wait for a busy pipe never runs: they test `winerror`, which `open` leaves empty for it. The service fails at the first busy moment | Reproduced |
| PL-3, PL-4 | A damaged history file is never set aside, though `history-store.md` says so; a batch is written twice if the prune after it fails | Read |
| PL-5 | When a build's unit ends, the end of its first tokens is said to no monitor, so Lookout shows lanes that are gone | Reviewer |

## 4. Lookout

Good code: small modules, clean ownership, no difference from the Python monitor in 6,400 random
states, no report from the address sanitizer (the reviewer's runs). What is weak:

- **LO-2.** An answer that is lost or cannot be read leaves "No Warden is listening" until the
  connection ends. `session_tick` asks again only when it has a state. Read.
- **LO-3.** A refused stretch of the past counts as held and is not asked for again. Read.
- **LO-4.** The window does not draw `silent`, `not_reading`, `stuck`, `exiting` or trouble with the
  history. The known limits that last "until someone looks at `status`" are thus not shown by the
  window that is always open. Read.
- **LO-5, LO-6.** `pipe.c` has no test; no sanitizer in the build; "the backstop is the last of its
  rows" and a unit's expected time are each worked out in several drawing files.

## 5. Factoring

**Where the stages stand** (the plan is section 3 of [review-0.17.2/factoring.md](review-0.17.2/factoring.md);
each stage keeps behaviour but where said, and is its own commit at the owner's word):

| Stage | State |
|---|---|
| 0, the faults (FA-1 to FA-4) | mended with section 1 |
| 1, `python/lanebase/` | committed, in 0.17.5 (owner: "Yes, add it", a third package both import) |
| 2, `drover/droverish.py`, the typed job, `SINCE` | committed, in 0.17.5; FA-2 and FA-9 mended with it |
| 7a, admission in `dispatch.py` | done as DI-7 (section 2) |
| 3, the ledger and the clocks | committed, in 0.17.5. `Runner.used` is a property over `Runner.flight` (the units that hold their lanes) and the builds' `out`; the count kept by hand (`_ledger`) and its check are gone, after several releases with no difference found. `drover/waits.py`: `WaitClock`, `Silence`, `Stuck`, tried by plain calls in `tests/test_waits.py` |
| 4, `drover/builds.py` | done, four commits, in 0.17.5. Step 1 committed, in 0.17.5: `Jobserver`, `Follower`, the build constants and 22 of `Runner`'s build methods moved unchanged into `builds.py`, the methods as `BuildPolicy`, which `Runner` inherits (an offer that is not a build is a `Unit`). Step 2 committed, in 0.17.5: a `Build` base class, and the policy asks each build (`is_hungry`, `idle_lanes`, `dips`, `look`, `lend`, `settle`, `spare`, `keep_offers`, `due`, `granted`) instead of its class; Left for stage 5: 12 checks in `run.py` (ten for starting a process, reading its lines and its record; two that tell a unit's offer from a build's). Step 3a committed, in 0.17.5: `Builds` holds the policy and its state, takes `now` and reaches the runner through a port (the runner's `warden`, `width`, `used`, `offer_tokens`, `withdraw_tokens`, `drop_offers`, `token_done`, `ledger`, `trace`); `WinSemaphore` holds the Windows semaphore and its thread (`release`, `try_take`, `want`, `still`, `wanted`, `read`, `came`, `close`), and `Jobserver` the counting, with a semaphore of its own if given one. Step 3b: `sim/world.py` drives `Builds` and a `Jobserver` with a semaphore made of numbers (`_Semaphore`, `_Port`); its `_Build` is ninja alone, which handles ended edges one at a time and looks at the semaphore `LOOK` after each, while Drover reads its thread's tokens and the status lines `READ` later. Every scenario passes unchanged; the build scenarios' figures are the same but for a build that ends up to 1 s later (R5: 35.3 s, was 34.3). The 0.17.2 fault is a scenario (`test_a_build_whose_edges_end_together_gives_back_no_token_too_many`), which fails with the mend taken out of `take` and `reclaim` (the build at 3 lanes, not 6). TE3's FA-7 half is so mended. Not done: a ninja that follows (`Follower`) in the simulator |
| 5, `drover/start.py` and `Child` | done. Step 1, committed, in 0.17.5: `drover/start.py` holds `Copy` (the `Child`: its process, job object, readers, exit waiter and log) with the one way each thing is done to a copy, `end`, `shut`, `write`, `raise_to`, `poll`, `wait`, `watch`, and `Launcher` with the environment, the command, WSL's hand-over (`wsl_run`, `wsl_used`, `wsl_root`) and `start`. `run.py`'s `_end`, `_shut`, `_spawn`, `_pump`, `_open_log` and its writes to a copy's input are gone, the builds' too; `Runner.logdir` is the launcher's. Tests lower `drover.start._kill`. Behaviour unchanged. Step 2, RU9, committed, in 0.17.5 (the owner: "A: exact wait"): a copy's standard error is a `ReadPipe` (`lanebase/win.py`), a named pipe read with overlapped I/O, since a `PeekNamedPipe` beside a waiting synchronous read waits for it; its reader waits by a read of no bytes and cuts lines itself. A `done` is taken in only when that reader waits on an empty pipe and every line it posted has been handled (`Copy.err_drained`, `err_posted`, `err_handled`); else it and the copy's later lines are held (`Copy.held`) and released by a message to the loop, at most `ERR_WAIT` (1 s) later. A copy is over when it has exited and both outputs have ended; `HELD_OPEN` covers standard error too. Two tests, failing on the code before (7 of 40 reasons lost; the late line lost). Step 3, RU5, in 0.17.5: a batch file's `python` (the table at the head of this file). Step 4, in 0.18.0: the runner asks a build and not its class. `Build` has `made_late`, `environment` (what goes in before the job file's `env` and after it), `born`, `took_line`, `took_held`, `ended` (the warnings at its unit's end) and `record` (its part of `result.json`); no `isinstance` of `Jobserver` or `Follower` is left in `run.py` or `start.py`. The three of `Unit` stay: they tell a unit's offer from a build's. Behaviour unchanged |
| 6, `Alone` and `Session` | done (the owner, 2026-12-13: "A, Alone first": three steps, each its own commit, behaviour unchanged). Step 1: `drover/alone.py` holds `Lock` and `Alone`, with the run alone's resources (`holders`, `locks`, `job_locks`, `taken`), the builds waiting for their process (`unborn`), its services, `begin` (the header's `needs`, the ports, the services' lanes off the width, the services started), `dispatch`, `bear`, `timing_bars`, `would_start`, `waits_for`; it reaches the runner through `run`. `drover.run.Lock` stays, for the tests; `TIMING` is `drover.alone.TIMING`. Checked by 16 jobs run `--alone --width 4` on the code before and after, twice each: the same exit codes, and differences only where two runs of the old code differ too. Step 2 (the owner: "Go on with step 2"): `drover/session.py` holds `Session`, with the connection (`link`), the job's number, the fixed width, the offers and their numbers, the `done`s that wait for the pass's offers, what the job holds for its run, what `welcome` said, Warden's silence and the cycle check's word; `greet`, `dispatch`, `say_units`, `offer`, `own_units_first`, `on_message`, `grant_over`, `say_done`, `say_stuck`, `heard`, `pulse`, `waits_now`, and the port of `Builds` for tokens (`BuildPolicy` calls it). `Runner.link` reads the session's; its `Silence` and `Stuck` are made in `run.py`, whose figures the tests lower. What stands on offer is told from a build by `BUILDS`, not `Unit`. Checked as step 1, and 14 of the jobs under a trial Warden of budget 4, twice each on the code before and after: the same exit codes, and differences only of the kinds two runs of the old code show (a ninja build's lines and tokens, which build or unit starts first). Step 3 (the owner: "Go on with step 3"): one interface for both, and `Runner.way` is the session if the job runs under Warden, else the run alone; `Runner.link` is gone, and no method of `Runner` or `BuildPolicy` asks which it is. The interface: `warden`, `bears_late` (a build's process starts at the pass's end), `temp_warden`, `begin` (alone: the needs, ports and services; under Warden: `hello`, `welcome` and what the job is told), `dispatch`, `over(unit, how, result)` (alone: its resources given; under Warden: the grant over), `build_started`, `waits_for` (None for the runner's own default), `next_ping`, `say_stuck`, `pulse`, `wind_up` (under Warden: `units` and `done` at the job's end), `end` (alone: the locks and services; under Warden: `bye`), `refused`. Warden's messages and a build's tokens still go to `Runner.session`. Two small changes of order: a run alone no longer sets the watchdog's step "taking leave of Warden"; a refused job under Warden closes its connection before it says why, not after. Checked as step 2: the same exit codes, and differences only of the kinds two runs of the old code show (a second copy of a process when two grants come together, a build's lines and tokens). `Runner` is 1,273 lines |
| 7b to 7d, Warden's folders, connections, monitors, answers, rows | in 0.18.1 (the owner, 2026-12-13: "now is our chance"). `warden/folders.py` (`Folders`: `start`, `later`, `look`, `aside`), `connections.py` (`Connections`, `Outbox`, `Kept`; `send`, `drop`, `waiting`, `clear`, `stuck`, `look`, `close`), `monitors.py` (`Monitors`), `answers.py` (`Answers`, `Found`), `rows.py` (`wants`, `assign`, pure); `clock` in `past.py`. `Server` calls them; its `_send`, `_emit`, `_watch`, `_levels` stay as one-line calls. Behaviour unchanged but one thing: `state()` only reads, and the numbers and the record are made in the tick alone (`_number` after the dispatch), so a state asked between two ticks shows the numbers of the last tick. The order of `_tick` is written at its head. Tests that patched `Server._send` or `_levels` for the monitors patch `conns.send` and `monitors.levels`; `RowsAlone` tries `assign` alone. |
| LO-6 | in 0.18.1: "the backstop is the last of its rows" and a unit's expected time, once each in Lookout's `state.c` |
| Left from stage 1 | in 0.18.1 (the FA-8 row of the table at the head) |

**How a stage is checked** (stages 2 and 3 were; the reviewer asks it of stages 3 to 6):
- A record of what the old code does, made on a copy from `git archive HEAD python`, the same
  with the new code, compared. For stage 2, `check` on every job file on the machine. For
  stage 3, twelve small jobs run `--alone --width 4` (`after` chains, slots, widths, `follows`,
  a fake ninja build, retry, backstop, `timing`, wall limits, resource counts), their
  `lanes.log` and `result.json` compared by eye and against a second run of the old code, which
  differs in the same places. The jobs and their script were in the session's scratchpad and
  are not kept: write them anew from the fixtures.
- A new test for each fault, shown to fail on the copy; then `bin\tests.cmd`.
- **Watch for:** a test that builds a `Runner` with `Runner.__new__` and sets its fields by
  hand (`test_drover.Ninja`, the token test); the order of the loop's steps in `run`; a test
  that depends on timing is looked into before it is called one.

**The shape to aim at is there already:** `dispatch.py`, `times.py`, `past.py`, `watch.py` decide
and do nothing else. `Runner` (2,315 lines, 95 methods, 61 fields, 40 of those used by three methods
or fewer) and `Server` (1,434 lines, 58 methods) are event loops that also carry policies needing
little of the loop. The cuts, by what they would have prevented:

| Cut | What it ends | Findings behind it |
|---|---|---|
| **`Locks` in `dispatch.py`:** places, shared holders, turns, stops and holds for life, with one `blockers(request)` that gives typed reasons. `ready`, the wait message, the cycle check and the server's admission all read it | Six answers to one question | DI-1, 5, 6, 7, AR-1, 2, FA-6 |
| **One reader of Droverish and of unit attributes** (`UnitSpec`), used by `check`, `try` and `run`; a typed job after checking; one table of versions | Three checks, of which the one that counts is the weakest | SP-3, SP-6, SP-7, FA-1, 2, 9, RU11 |
| **`Child`, one object that supervises a copy:** process handle, job object, readers, exit, log, bounded tail | Supervision by pipe, four ways to end a copy | RU1, 6, 9, FA-3 |
| **Checked messages at Warden's door, and one guard round monitors and history** | Faults that surface far from their cause | SE1, 2, 4 |
| **A small package under both** (`win.py`, `command.py`, `files.py`, `proto.py`) | Job objects, process start, the `env` merge and tree removal written two or three times, with one bug in three places (PL-7) | PL-6, 7, 13, FA-8 |
| **`builds.py`** out of `Runner`, driven by the simulator as well | Two models of Drover's token rules | FA-5, 7, TE3 |

**Not worth doing,** by the factoring reviewer, and the session agrees: asyncio, a schema library,
classes for a unit's or a job's life, sharing code with the service holders, shorter files for
their own sake.

## 6. The design

- **AR-5. Features have run ahead of use.** From 0.11.7 to 0.17.2 no further project came in.
  Nothing measures whether the machine stays usable, which is the purpose.
- **An idea worth a trial** (AR-5; the reviewer tried it on one Node.js process): a processor
  affinity on the job object around a whole command. An unmodified tool then sees, and is held
  to, the processors it was given. It could bring in a project whole, with no port.
- **AR-6.** `sensitive`, `backstop` and `timing` are three partial answers to "measure this
  undisturbed". One request, `quiet`, could take their place.
- **AR-7.** The even share between one job's builds has no user: no job file the reviewer found
  has two builds. It is about 150 lines of the hardest code. Removing it is **against the owner's
  decisions** of 2026-12-06 and 2026-12-08.
- **AR-9.** Warden runs from whichever checkout started it, so a moved pin changes files under a
  live server. Installed by release under `%LOCALAPPDATA%\Lanes`, it would not.
- **AR-10.** Nothing holds grants back when memory or disk run out. A floor for each is a day's work.

## 7. Tests, releases, documents

- **TE4.** Most tests go by real time. `Server.now()` can be overridden today: an hour of Warden's
  time ran in 2.2 s (`probes/virt.py`). `run.py` reads the clock in some 30 places and has no such seam.
- **TE6, TE7.** The gate leaves no record tied to the tag, a skipped test counts as good, and the
  release number is edited by hand in about a dozen files.
- **TE8, TE9.** No test runs two releases against each other, though pins make that normal (12 pairs
  were tried, and all passed). `WardenCase.tearDown` could check for every test that no `FAULT` was
  said and that no lane or hold is left.
- **SP-8.** `spec/` has no description of `result.json`, of the exit codes or of the environment a
  process gets.
- **SP-11.** WIP.md is 742 lines, read by every session, and a quarter of it restates `spec/` and the
  design. The version history is told in five places. Proposed: WIP.md of about 150 lines, a
  `STATUS.md`, `spec/CHANGES.md` as the one home of "since release", and an archive for the reviews and early fits.

## Where the reviewers disagree

| Question | For | Against | The session's view |
|---|---|---|---|
| Run `--alone` through `dispatch.py`, not a second dispatcher in Drover | AR-8 | FA | Not now. `--alone` is for special cases; think again once `Locks` exists |
| Cut up `dispatch.py` | DI (`Locks`, `Keeping`) | FA (the order is the design) | Cut `Locks`, where the faults are. Leave the order in `_step` as it stands |
| Whether a fault in Drover exits 2 or a code of its own | FA, RU: 2 | TE: its own | Its own. Code 2 says that the job file or a process is at fault |

## Proposed order

Sizes are the reviewers' guesses, put together by the session.

1. **Mend the false PASS** (RU1, RU2, RU3, SP-1, SP-3, SP-4, FA-4), each with a test that fails
   on the code before. 2 to 3 days. Job files that passed by accident will be refused: read the projects' files first.
2. **Mend the stalls** (section 2) together with the random test in the suite. 2 days.
3. **Contain Warden's faults** (SE1 to SE4, SE7, PL-2 to PL-4). 1 to 2 days. SE4 needs the owner's word.
4. **`Child`, `Locks`, `UnitSpec`, the small package.** 1 to 2 weeks, in steps that each stand alone, with no new
   feature meanwhile. RU5, RU6 and RU9 are mended by `Child`.
5. **`builds.py` and a clock in `Runner`**, then the timing tests move to it. 1 week.
6. **The documents** and the release check. 2 days.
7. **Then reach, not features:** the affinity trial, a measure of how usable the machine stays, and a heavy project whole.

## Not looked at

No suite was run whole. No real ninja build, WSL, full disk or sleep of the machine was
tried. Lookout's window was not opened. Test coverage was not measured. The uncommitted work of
2026-12-11 in the main checkout (0.17.3) was not reviewed.
