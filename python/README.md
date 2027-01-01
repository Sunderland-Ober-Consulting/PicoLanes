# The `drover` package

Python, standard library only, 3.12 or later. Tested on Windows under 3.13, 3.14 and free-threaded
3.14, and on Linux under 3.12 by the release check's Linux step; the runner's WSL path
is run inside WSL.

It needs `lanebase`, the folder beside it, which Warden imports too (the owner, 2026-12-12): job
objects, a process started suspended, process handles, the pipe's name, `remove_tree`, the release
number and the protocol's. A project puts this `python/` folder on its path, and so has both.

It holds Drover: what a project needs to write a job file, to make a test program speak
Droverish, and to run a job, under Warden or, as an exception, alone. The contract is in
[../spec/](../spec/README.md), with a table of what works at this version.

| Module | What it is |
|---|---|
| `drover.process` | The process side of Droverish: `serve(units, run)` for a program's `--drover` flag |
| `drover.jobfile` | Reads a job file and checks it: a `Job` of `Process`es and `Service`s; `Process.command(n)` and `environment(n)` are what is started; `SINCE`, what came with which version |
| `drover.droverish` | Reads what a process says: `parse(line)`; `read(msg)`, a record of each kind of line with its problems, for `try` and `run`; `UnitSpec.read`, one reader of a unit's attributes for `check`, `try` and `run`; `judge_after`, the rule for a name in `after` |
| `drover.drive` | Starts one process, reads its list, runs its units (several at once if the process has slots), checks every line |
| `drover.run` | Runs a whole job file: under Warden, or with `--alone` with no Warden, within a width |
| `python -m drover` | `check`, `try`, `run` and `status` |

## Using it from a project

Take this repository as a submodule at `modules/PicoLanes` (the README's "Getting it") and put
its `python` folder on the path:

```python
sys.path.insert(0, os.path.join(HERE, "..", "modules", "PicoLanes", "python"))
```

## Giving a test program the flag

A program with its own table of tests keeps working as before, and under a flag calls `serve`:

```python
from drover.process import serve, Skip

if args.drover:
    table = dict(TESTS)
    sys.exit(serve([name for name, _ in TESTS], lambda name, unit: table[name]()))
```

- A unit in the list is a name, or a dict with `name` and attributes such as `needs` or `wall`.
- `run(name, unit)` returns nothing or `True` to pass and `False` to fail. It may return a result
  (`"skip"`) or a result and a message, raise `Skip`, or raise anything else: an `AssertionError`
  is a failure, any other exception an error, both with the message and the place.
- `unit.temp` is the unit's temporary directory; `unit.case(name, result, wall=...)` reports a test
  case inside the unit.
- While it serves, the program's standard input is replaced by an empty one, so children cannot
  read the protocol. Anything the program or its children print is the unit's log.
- A unit listed with `"after": "all"` runs last, whatever the others' results, and finds them in
  `unit.results`, a dict of name to result. That is the place for closing work.
- A unit that cannot be made small says how far it is with `unit.progress(done, of, text)`. Call
  it as often as is handy: at most a few lines a second are sent.
- A unit that needs TCP ports asks with `unit.ports(n)`, which returns a list of `n`, its own until it is done
  or, with `keep=True`, the process's until it ends; `NoPorts` says why there are none
  ([../spec/droverish.md](../spec/droverish.md) section 4d).
- `serve(units, run, slots=10)` runs up to ten units at once, each on its own thread, as Drover
  names them. What a unit's thread prints, to standard output or standard error, is then kept and
  sent with its result. The output of a child process, or of another thread the unit starts,
  must be read by the unit and handed to `unit.log(text)`; printed straight to the process's
  standard output it belongs to no unit, and `try` warns of it. `unit.cpu` may be set to the CPU
  seconds the unit used, children included.
- With `slots` above 1, `serve` tells Drover each running unit's CPU time about once a second
  (since release 0.4.0), so that the unit's `cpu` limit can end it, and puts it in `done`. It is
  the CPU time of the unit's thread; other threads the unit starts are not in it.
- **A unit's children, with `slots` above 1,** on Windows (since release 0.4.1), and inside WSL in a
  process that Drover runs there as root:
  - `unit.popen(...)` takes what `subprocess.Popen` takes and starts the child inside a job
    object of the unit's own, or a cgroup inside WSL, so its CPU time, and that of everything it starts, is counted
    and reported as the unit's.
  - `serve(units, run, slots=10, children=True)` does the same for every child started
    through the `subprocess` module on a unit's thread (`run`, `check_output`, `Popen`), with
    no change to the test program: `subprocess.Popen` is replaced while `serve` runs. It does
    not see `os.system`, `multiprocessing`, a child started on another thread, or a name bound
    before `serve` began (`from subprocess import Popen`).
  - A unit that measures its work itself keeps `unit.cpu` up to date as it runs, and that is
    sent instead of all this.
  - With one unit at a time none of it is needed: Drover measures the whole tree from outside.
- **When Drover ends the process** and its job file gives it `leave` (spec/job-file.md section
  6h, version 0.19), standard input closes while units run. Each running unit's `unit.leaving`,
  a threading.Event, is then set; a unit that heeds it stops at once, and `serve` returns once
  every unit has, so that what the program does after it runs within that time. With slots and
  without: standard input is read on a thread of its own.

## The commands

```
python -m drover run all.job.json
python -m drover check all.job.json --param cc=gcc --show
python -m drover try -- python petest.py --drover
python -m drover try --job all.job.json --process petest --order shuffle
```

- **`run`** runs a whole job file: under Warden, which it starts if none is listening (since
  release 0.2.0), or with `--alone` by itself, as described here. It starts the processes in the order the file gives, names units to the ones that speak
  Droverish, and keeps what runs at once within the width. The width is `--width`, or the
  variable `DROVER_STANDALONE`, or three quarters of the logical processors it may use. It prints a line per
  failure and a summary, writes one log per process copy and a `result.json`, and exits 0 if
  everything passed, 1 if not, 2 if the job file or a process was at fault. `--only` and
  `--exclude` select by full unit name; `--verbose` prints a line per unit.
- **`check`** reports every mistake in a job file and starts nothing. `--show` prints each
  process's command with placeholders filled in.
- **`try`** runs one process over the pipe. It reports each failing unit, then one summary line and
  whether the process conforms. `--list` stops after the list; `--only PATTERN` and `--limit N`
  run part of it; `--verbose` prints a line per unit and `--output` the process's own output.
  It follows `after` as `run` does: a unit that follows one that did not pass is not run, and
  a unit left out by `--only` counts as passed.
- **`--order reverse` and `--order shuffle`** name the units in another order. Drover's order is
  its own and changes from run to run, so a program whose tests lean on the order they are listed
  in should fail here first.
- **Exit codes:** 0 all good; 1 a unit failed; 2 the job file or the process broke the
  specification; 3 Warden was lost, or none could be started; 4 the job was ended at its wait
  limit (since release 0.7.0); 5 the job was stopped on request (version 0.19).
- **A stop on request:** a line `stop` on Drover's own standard input stops the job: nothing more
  is started, and what runs is let finish; a second `stop` ends it at once. Exit code 5
  (spec/job-file.md section 10). Typed in the console Drover runs in, or written by the program
  that started it, and by nothing else: it is given to no other program, and nothing that Drover starts gets it
  (`process.take_stdin`). **From any terminal** (version 0.20): `python -m drover stop J-215`, or the
  job's name if one job has it, has Warden pass the stop to that job's Drover; a second, or
  `--now`, ends the job at once.
- **`--echo`** says every line of the processes' output as it comes, tagged `[unit]`;
  `--echo json` says all of the run as JSON objects, one per line, for a program that reads it
  (spec/job-file.md section 11). Each line Drover prints goes out at once, also to a pipe (since
  release 0.19.1; up to 0.19.0 Python buffered it, and a program that read it had it late).
- **A process that exits by itself** with code 0 after a `done` is within the specification. `run`
  starts a fresh copy for the units left, and runs again, uncounted, a unit it had named as the
  copy left. `try` drives one copy only: it reports the units left as not run, with a warning and
  no error.

- **A ninja build** (`"tool": "ninja"`; on Windows, and on Linux since release 0.34.3) is one unit holding one lane, and `run` is
  its jobserver: each further lane that no unit wants is a token the build may take, and tokens
  are taken back when units wait. The width changes only when an edge ends. A plain process
  with a `width` and `"follows": true` (since release 0.9.0, version 0.9) is given and
  told its lanes the same way, by `width` lines, and frees one only by a `held` line of its
  own (spec/job-file.md section 6c). A ninja build needs ninja 1.13;
  a build whose ninja ignores the jobserver (an older one, or one given `-j`) is ended, with
  exit code 2, as soon as it runs two edges at once without having said that it found the
  jobserver. See [../topics/ninja-toy.md](../topics/ninja-toy.md).
- **`lanes.log`**, written beside `result.json`, has a line for each unit's start and end and
  each movement of a build's tokens, with the time and the lanes in use.

- **CPU time** (since release 0.4.0, on Windows): each copy of a process is started in a job
  object of its own, and `run` reads the CPU time of its whole tree from it. `result.json` has
  `cpu` for each unit, in seconds over all its tries, and `cpu` for the job. A unit's `cpu`
  limit and the job's `limits.cpu` are enforced; a unit over its limit is an `error`, whether
  `run` ended it or it ended by itself. Windows counts in ticks of 15.6 ms for each thread, so
  a figure under about half a second says little. Inside WSL it is read from the copy's cgroup, for a
  user who is root (`drover/wslcpu.py`).

What `run` does not do yet: `runs` and `--rerun`, and `--list` for a process
inside WSL; a ninja build inside WSL, desktops, ports, `holds` on a process that
speaks Droverish, `on_timeout`, `artefacts`, `scratch` and `secret_env` (each of these in a job
file gets a warning). In a run alone a resource whose scope is `project` or `machine` is a
named mutex of Windows, so it shuts out another run of Drover on this machine, with a count of 1
and no shared holders across jobs. Every process is ended when the run ends, also if Drover
itself is killed, by a job object. Processes whose host is `wsl` are started through
`wsl.exe`, each with its own `wsl.exe`; this is tried with plain and Droverish
processes, slots included (`tests/jobs/wsl.json`; the test for it starts WSL and so runs only
with `DROVER_TEST_WSL=1`). A WSL process's temporary directory, and a WSL unit's, is on the Linux
side, under `/tmp/drover/J-...`, with `TMPDIR`, `TEMP` and `TMP` pointing at it. A unit's directory
there costs one start of `wsl.exe` to make, and what a unit leaves in it is removed without the
warning a Windows unit gets. `/tmp/drover` belongs to the user who first made it, so jobs of two
WSL users on one distribution would collide. **A Linux process that left its session survives
the end of its `wsl.exe`:** when a unit is ended at its wall limit, its ordinary children die and a child
started with `setsid` lives on. Nothing here ends such a process yet.

What `try` is not: it asks no Warden, runs one copy, enforces no CPU limit, and does not start
WSL. It runs one unit at a time unless the process has slots; then it runs as many at once as
the process allows, or as `--slots N` says. A process whose host is `wsl` is tried by giving `wsl.exe ...` as the
command.

## Under Warden

`python -m warden` is Warden, the machine-wide server (`../topics/design-server.md`). When one
is listening, `run` takes its lanes and its named resources from it and does not use `--width`;
`--alone`, or the variable `DROVER_STANDALONE`, makes it never look. **Both options are for
special circumstances only; no routine build or test uses them.** Under Warden,
`--width N` means at most N lanes: the job never holds more at once, and otherwise gets its
lanes in its turn like any job (`../topics/width-cap.md`). `python -m drover status`
prints what Warden knows of every job. A job that loses its Warden ends, with exit code 3.
Warden also ends a Drover whose connection is gone and that has not exited within `grace`
seconds (30), and the job's folder (`{jobdir}`, and every `TEMP` below it) lies under a root that
Warden owns: Warden removes it when the job's process has gone, however the job ended.

A ninja build under Warden holds one lane, and
each further lane is a token that Warden grants and may ask back. Units of the build's own job
come first, as in a run alone. The build's first tokens are granted with its own `go` and lie
in the semaphore before ninja starts (since release 0.9.3); a job with a ninja
build is refused under a Warden from before that.

A run puts itself in a job object of Windows, with or without Warden: every process it
started, and what those started, ends when Drover ends, however it ends.

## Services

Since release 0.2.0. A job file's `services` (`spec/job-file.md` section 6b) are processes that
Warden starts for the job, keeps while any job holds them and for their `hold` time after, and
ends; none outlives its Warden. `status` lists them. A service's output is in
`%LOCALAPPDATA%\Lanes\services\<name>.log`; a second instance of one name, running at the same time, writes `<name>.2.log`, and so on (since release 0.17.4). With `--alone`, Drover starts them itself and ends
them with the run; their output is then `service-<name>.log` among the job's logs
([../topics/services.md](../topics/services.md)). A service may hold lanes
(`spec/job-file.md` section 6b); one that several repositories use is defined in
`services/` (`spec/shared-services.md`).

## Warden day to day

```
python -m drover run JOBFILE      a routine run: under Warden, which it starts if none listens
bin\drover.cmd status             what every job is doing; Warden's process, log and settings;
                                  each running unit's lanes by number, and the units that wait;
                                  since release 0.14.0 each one's expected time and the
                                  job's expected end, from what ran under this Warden
                                  and, since release 0.15.0, under those before it
bin\drover.cmd status --watch     the same, in place, as Warden pushes what changes: a monitor
                                  (spec/monitor.md; since release 0.12.0). Under a Warden
                                  that pushes nothing it asks again each second. It asks
                                  for version 0.17, and for an older one of a Warden that
                                  speaks only that (since release 0.13.1)
bin\drover.cmd status --past [MIN]  what ran in the last ten minutes, or so many, from the
                                  record Warden keeps in memory for two hours (spec/monitor.md
                                  section 8; since release 0.13.0) and, since release 0.15.0,
                                  from its history on disk; with --json, its answer
bin\drover.cmd status --json      one JSON object: which release Warden and this Drover are
                                  (specified: spec/README.md, "Which Warden is running")
bin\warden.cmd --reload           have Warden read its settings file again
bin\warden.cmd --stop             have it stop: its jobs finish, no new job is taken; waits
bin\warden.cmd --abort            end it at once, and every job under it
bin\warden.cmd --background       start Warden with no window, and return
bin\warden.cmd --install X.Y.Z    install that release of Warden, out of its tag; the last three are kept
bin\warden.cmd --uninstall X.Y.Z  remove it, unless it runs
bin\warden.cmd --installed        list the installed releases, and which one runs
```

- **A routine run starts Warden if none is listening,** in the background, and runs under it. If
  that fails nothing is run, and the exit code is 3. Only `--alone` runs with no Warden. On the usual
  pipe what is started is the newest installed release, or with none installed the one beside the
  run's Drover (`lanebase/installed.py`; `topics/installed-warden.md`).
- **A routine run replaces an older Warden that is idle** (since release 0.10.1): one
  of an older release than the newest installed (with none installed, than the run's Drover), with
  no job and no service under it, is asked to stop, and the run starts that one. Only on the usual pipe, never on one
  named by `WARDEN_PIPE` (`drover/run.py`, `run`; `drover/link.py`, `replaceable`;
  `topics/which-warden.md`).
- **Warden is not started at logon by anything in this repository.** A file in the user's
  Startup folder that runs `bin\warden.cmd --background` does it; with one listening
  already that command starts nothing.
- **The settings** are in `%LOCALAPPDATA%\Lanes\warden.json`:

  ```json
  { "budget": 12, "grace": 30, "silence": 300, "temp": null,
    "history": 30, "wall": 7200, "order": "even", "boost": 0 }
  ```

  `budget` is the lanes to share, three quarters of the logical processors Warden may use if the
  file does not say (12 of 16), `grace` the seconds a Drover whose connection is gone has to
  exit, `temp` the root of temporary directories (`null`: `%TEMP%\lanes\warden.<user>`).
  `silence` (since release 0.7.4) is the seconds a Drover that has pinged may send nothing,
  its connection whole, before Warden ends its process: 30 or more, or `null` for never; a
  file without it means 300.
  `history` (since release 0.15.0) is the days for which Warden keeps what ran in `history.db`
  beside the settings file, 30 if the file does not say, or `null` for no history. A
  file that is not there is every default, and is not written: the defaults that follow the
  machine are worked out at each start. Warden reads it when it starts and
  when asked with `--reload`, never by itself. The budget, the grace, the silence and the days of the history change at once on a
  reload; a lower budget cuts nothing off, it only starts nothing until enough has ended. Every
  job under Warden is told of a changed budget, and a unit above a budget lowered while its job
  ran waits for it.
  `brake` (release 0.24.3 and later) holds back new grants while the machine is busy
  (`topics/brake.md`): `{"at": 14, "below": 13, "after": 2}` on this machine's 16 processors
  if the file does not say: at the budget and the overdraft, one above the budget at least, let
  go one below that; `null` for none. Only a Warden that reads its settings, the usual pipe's,
  has a brake, whether the file is there or not. It changes at once on a reload.
  `wall` (since release 0.33.0) is the seconds after which a unit is ended that names no wall limit, in a
  job whose `limits` name none: 7200 if the file does not say, `null` for no such limit. A Warden
  started with options has the 7200 too, since release 0.34.0. A job is told as it begins, so a reload changes it for the jobs that begin after.
  `order` (since release 0.38.0) says whose units come first when a lane is free: `"even"`, the job with the fewest lanes, if the file
  does not say, or `"least"`, the job with the least left to do by the times Warden knows, which was the default of releases 0.38.0 to 0.41.0.
  **Under `"least"` a long job gets nothing for as long as short ones keep coming** (`topics/long-jobs.md` section 6). It changes at once on a reload. A Warden started with options goes evenly.
  `boost` (since release 0.42.0) is the lane-seconds for which a job that comes is served before the others, up to an even
  share of the lanes: 0, for none, if the file does not say. It was 30 and no setting before. Above 0 a long job can get nothing for as
  long as jobs smaller than that keep coming (`topics/long-jobs.md` section 6). It changes at once on a reload.
  `temp` changes at the next start, and so does whether there is a history. A file that cannot be used starts no Warden, and on a
  reload changes nothing; either way the reason is said.
- **The log** is `warden.log` in the same folder: every line Warden says, with the date, and the
  traceback of any exception. A Warden that ends says so and why, a logoff or a shutdown
  of Windows too; where one could not, the next one's first lines say that it "ended without a word".
  Look for `CRASHED` (Warden ended, exit code 1, and its jobs with
  it) and `FAULT` (one job's connection was ended and Warden went on). A log over 4 MB is set
  aside as `.old` at the next start.
- **Inside a Claude session that folder is the app's own copy for whatever is written there.**
  Reading the settings and the log from a session works; a file written there from a session
  is not the one Warden reads. Change the settings from outside the app.
- **Warden runs outside the app,** started through WMI, and stays up when the app closes. With
  none listening, the first routine run starts it.
- **`--stop` lets the jobs under Warden finish** and takes no new one; **`--abort` ends every
  job under it,** each with exit code 3 (since release 0.3.2).
- **For a trial,** a Warden on a pipe of its own (`--pipe NAME`, or `WARDEN_PIPE`) uses no
  settings file unless `--settings FILE` names one, and takes `--budget N`, `--grace SECONDS`,
  `--silence SECONDS` (0 for never), `--temp FOLDER` and `--history FILE` (without it, none is
  kept); its log is beside its temporary root.
  So does one started in the foreground from inside a session. On the usual pipe those five
  options are refused.
- **A Drover that hangs** (since release 0.7.4). A step of ending a job
  that takes more than 15 s has Drover's own watchdog end the process, with a line on standard
  error; and Warden ends a Drover that has pinged and then sent nothing for `silence` seconds,
  showing it in `status` after 60 s. Either way the job's units end with it, by its job
  object. Warden's half needs a Warden of release 0.7.4.
- If a Warden is already listening, a second start says what that one is doing and starts
  nothing. Both scripts use `python` from `PATH`, or what `WARDEN_PYTHON` names.

## Its own tests

```
bin\tests.cmd            each test a unit, under the Drover of python/tests/bootstrap.txt
bin\tests.cmd --plain    every test in one process, as by hand, run alone
bin/tests                on Linux: the same, under the Drover of bootstrap.txt's linux line
```

Every run of a test goes through a job file (`topics/bootstrap.md`).

One test starts WSL and runs only with `DROVER_TEST_WSL=1`. Those that run a real ninja run if
Visual Studio 18's ninja is at its usual path or `DROVER_TEST_NINJA` names one of 1.13 or later.

## Versions

`drover.VERSION` is this release, by semantic versioning (`0.42.0`). `drover.SPEC` is the version
of the specification this package writes (`0.42`), and `drover.SPEAKS` the versions it reads. `serve` puts `"v"` in the `listed` line by itself, the lowest version that has what it sends. A job file names its version
in `"version"`, as a string. The rules are in [../spec/README.md](../spec/README.md).
