# The job file

**Version 0.44.** See [README.md](README.md) for status, for what works, and for open points.

A job file is short, static JSON: a header and a list of processes. It also replaces a chained
command line: a session that needs three commands run one after another writes three plain
processes with `after`. A key given twice in one object is a mistake, and the job is not run (since release 0.36.0).

```json
{ "project": "demo", "job": "batch", "version": "0.1",
  "limits": { "cpu": 6000, "wall": 1800 },
  "needs": [ { "tree": "." } ],
  "processes": [
    { "name": "gen",       "run": ["python", "gen.py"], "plain": true },
    { "name": "win-build", "run": ["cmd", "/c", "build.cmd"], "plain": true,
      "after": ["gen"] },
    { "name": "lin-build-gcc",   "host": "wsl", "run": ["make", "CC=gcc"],   "plain": true,
      "after": ["gen"] },
    { "name": "lin-build-clang", "host": "wsl", "run": ["make", "CC=clang"], "plain": true,
      "after": ["gen"] },
    { "name": "petest",    "run": ["python", "petest.py", "--drover"], "after": ["win-build"] },
    { "name": "linuxtest-gcc",   "host": "wsl", "after": ["lin-build-gcc"],
      "run": ["python3", "linuxtest.py", "--drover", "--cc", "gcc"] },
    { "name": "linuxtest-clang", "host": "wsl", "after": ["lin-build-clang"],
      "run": ["python3", "linuxtest.py", "--drover", "--cc", "clang"] } ] }
```

Here `linuxtest-gcc` and `linuxtest-clang` list the same test names. They are different units,
because each process has its own namespace (section 3).

## 1. The header

| Field | Meaning |
|---|---|
| `project`, `job` | Identity. Together they key the history of the job and of its units: **the same name is the same work** (section 1a) |
| `version` | The version of this specification the file was written for, a string such as `"0.20"`. A file that uses a field or name says at least the version that added it (the table below). Required. Drover refuses a file written for a version it does not speak (README.md, "Versions") |
| `limits` | The job's total CPU time and wall time, and the longest it may wait, in seconds (section 5) |
| `params` | Named parameters a caller may set (`tier=slow`): an object of names and default values, `null` for a parameter the caller must give. Part of the job's history key. A command reads one through a placeholder (section 2a) |
| `env` | Environment for every process: an object of names and values. A value of `null` removes the variable. Placeholders in it are filled in for each process's own host (section 2a) |
| `needs` | Resources held by the whole job, such as its checkout tree; each waits or is refused at once if taken |
| `resources` | Declarations of resources: each a name, a count and a scope (section 6) |
| `services` | Processes the job relies on that must outlive any one of its own, such as a cache server (section 6b) |
| `wsl` | The WSL distribution and user for the job's `wsl` processes (section 2b) |
| `logs` | Where logs and the result record go ([running.md](running.md) section 3) |
| `priority` | `batch` (the default) or `timing`: what every process of the job has that does not say its own (section 6f) |
| `sets` | Named subsets of the job's units, for `--set NAME` (section 9) |
| `processes` | The processes, a list (section 2). Required |

**The version a file has to say,** by what it uses; the highest counts, and a file that uses none of
these may say `"0.1"`. The checker refuses a lower one.

| It uses | It says at least |
|---|---|
| `services` | 0.2 |
| `sets` | 0.3 |
| `mode` on a tree request | 0.6 |
| `limits.wait` | 0.7 |
| `follows` | 0.9 |
| `lanes` and `busy` | 0.10 |
| `uses` | 0.10 |
| `system-load` | 0.11 |
| `backstop` | 0.16 |
| `priority` | 0.17 |
| `port` | 0.18 |
| `leave` | 0.19 |
| `backstop` in `defaults` | 0.23 |
| `{root}` or `{jobdir}` in a parameter's value | 0.25 |
| `{python}` | 0.30 |
| `null` for `limits.wall` | 0.33 |
| `lock` on a tree request | 0.34 |
| what `desktop` does | 0.43 |

## 1a. The same name is the same work

Warden knows how long a unit takes by what it took before, and finds that by four things: the project, the
job, the values of its `params`, and the unit's full name. A job's expected end, the order of its units and, since release
0.38.0, its turn among the other jobs go by those times. So:

- **Different work has a different name.** A job named `one`, `run` or `tmp` that runs whatever command it is
  given is one unit to Warden, of 3 s today and of 90 s tomorrow: every time on record is then wrong for the next run.
- **A job file for any command takes the command as a parameter,** and each command has a history of its own under the one
  job's name:

  ```json
  { "project": "demo", "job": "script", "version": "0.7", "params": { "args": "" },
    "processes": [ { "name": "script", "plain": true, "env": { "DEMO_ARGS": "{args}" },
                     "run": ["python", "run_args.py"] } ] }
  ```

  A command that comes by the caller's environment, by a file that is written anew, or by a job file that is written
  over under the same names, is not seen, and its runs are mixed.
- **A job written for one occasion has a name that says what it does:** `probe-font-cache`, not `probe`. So does its process, and so do its units.
- **Work that is done again keeps its name.** A date, a number that counts up, a commit or a folder made for the run, in a name or
  in a parameter, makes every run new work with no time on record. What differs from run to run and does not change the work goes
  by the environment (section 7).
- **The same work at another size is other work:** the whole suite and ten tests of it are one job whose units each have their own name; a plain process
  that does one or the other takes which as a parameter.

A name with no run on record does no harm: its time is not known, and Warden goes without it. A name used for
unlike things does, since its time is believed.

## 2. A process

| Field | Meaning |
|---|---|
| `name` | Names the process. Unique within the job. For a plain process it is also the name of its one unit |
| `run` | The command, as a list of arguments. On Windows its program is found as a shell finds it, through `PATHEXT`, so `npx` is `npx.cmd`. A batch file (`.cmd`, `.bat`) is started through `cmd.exe`, and its arguments may not have a `%`, a `"` or a line break in them; the checker refuses those. A `wrapper` and a service's command are started the same way |
| `cwd`, `env` | Where it runs and with what. A relative `cwd` starts from the folder that holds the job file, which is also the default |
| `host` | `wsl`: the process runs inside WSL (section 2b). Left out, it runs where Drover runs, on Windows or on Linux; `windows` is an older name for leaving it out, on either |
| `plain` | The process does not speak Droverish: it is one unit, judged by its exit code |
| `namespace` | The namespace of the process's unit names. Default: the process's own name (section 3) |
| `after` | What must have ended before this process is started (section 4) |
| `copies` | The most copies Drover may run at once. Default 1 |
| `width` | For a plain tool that takes a width once: `[least, most]`. The width chosen replaces `{n}` in `run` or `env` (`"-j{n}"`), and is in the environment variable `DROVER_WIDTH` (below) |
| `follows` | `true`: the width follows the lanes while the process runs, by lines the process reads and writes (section 6c). Only beside `width` |
| `uses` | A list of names of the job's services (section 6b): the services whose own work the units of this process cause. The lanes of each count while a unit of the process runs |
| `backstop` | For a plain process: a number of lanes it claims beside its own and leaves idle, so that less runs beside it (section 6e) |
| `priority` | `batch` or `timing`: how the process's units stand to everything else on the machine (section 6f). Default: the header's |
| `tool` | For a plain process that is a build by a tool Drover knows. The only one is `"ninja"` (section 6a) |
| `holds` | Resources the process holds from its start to its exit |
| `port` | `true`: each copy of the process has a TCP port of its own on 127.0.0.1, in `DROVER_PORT` and as `{port}` (section 6g) |
| `leave` | For a process that speaks Droverish: the seconds, 1 to 60, it is given to leave when Drover ends it. Its standard input is closed first, and its tree is ended only once they have passed (section 6h) |
| `desktop` | `true`: each copy of the process runs on a private desktop of its own, whose name it finds in `DROVER_DESKTOP` and as `{desktop}`, so it makes none itself (section 6i). In a job file that says a version before 0.43 it does nothing, with a warning |
| `defaults` | Attributes for the process's units, where a unit does not say otherwise |
| `judge`, `cases` | **Reserved, not to be used.** The names are kept for a plain process that needs more than its exit code: a way to decide its result, and a way to read its test cases from its output. Neither is specified, and a job file that has either is refused. They may be specified later. Until then such a program speaks Droverish and judges itself |
| `on_timeout` | A command to run before a timed-out process's tree is ended. **Not built:** Drover warns, and runs none |
| `sensitive` | Timing-sensitive: normal priority, and a whole lane however little CPU it uses |
| `secret_env`, `wrapper` | Environment values that are never logged (**not built:** Drover warns); a command to run the process under |
| `artefacts` | Since release 0.27.0, version 0.27 of the text, which a file need not say to name it: under an older Drover it is warned of and nothing is kept. Patterns, as `--only`'s (section 9), of the files to keep from a failed try: each is matched against a file's path relative to the unit's temporary directory, with `/` between parts, so `["*"]` keeps every file and `["*.dmp", "repo/*"]` dumps and one folder. A listed unit's directory is the `temp` of its `run` line (droverish.md section 2), a fresh one for each try; a plain process's is its `TEMP`. What a listed unit writes to its copy's `TEMP` and not to `temp` is not its own and is not kept. They are copied to the log folder (running.md section 3). Inside WSL nothing is kept, with a warning |
| `scratch` | Other directories the process writes to, which go with the job. **Not built:** Drover warns, and removes nothing |

A field this specification does not name is a mistake, in the header and in a process, so that a
misspelt field is found and not ignored. A process's name may not contain `/` and may not be `all`.

There are two kinds of process and no third:

- **A plain process** is any command. It is one unit. Its standard input is empty.
- **A process that speaks the interface** lists its units and runs the ones Drover names
  ([droverish.md](droverish.md)). An existing test program becomes one by accepting
  a flag of its own choosing (`--drover` in the example) and is otherwise unchanged.

Drover has no adapter for a program's own `--list` and `--only` switches.

## 2a. Placeholders

A placeholder is a name in braces. Drover replaces it in every string of `run`, `cwd` and `env`, in
the header, in processes and in services, and of a process's `wrapper`.

| Placeholder | Replaced by |
|---|---|
| `{root}` | The folder that holds the job file, as an absolute path |
| `{jobdir}` | The job's own folder: it exists from the job's start, every process of the job can read and write it, and it is removed when the job is over |
| `{python}` | The Python that Drover runs under, as a full path (since version 0.30): so one job file runs a Python program on Windows and Linux alike, also where no `python` is on the `PATH`, as on a stock Ubuntu |
| `{name}` | The value of the parameter `name` from `params` |

- For a process whose `host` is `wsl`, `{root}` and `{jobdir}` are replaced by the path as Linux
  sees it (section 2b). That holds for the header's `env` too: a WSL process sees the Linux path
  there and a Windows process the Windows one.
- **A process inside WSL cannot be given `{python}`,** in its own strings or in the header's
  `env`: it is a Windows program there. Such a process names the Python it has, such as
  `python3`. That is a mistake in the job file, found by the checks of section 8.
- `{{` and `}}` stand for a literal brace.
- A placeholder that names nothing is a mistake in the job file, found by the checks of section 8.
- **A parameter's value may hold `{root}` and `{jobdir}`,** its default and a value the caller
  gives alike: they are replaced in it as in a command, for the host of the process that uses
  it. So a default of `"{jobdir}\\build"` is the job's own build unless the caller names another.
  No other placeholder is replaced there, another parameter's neither: one is a mistake, found by
  the checks of section 8, and `{{` and `}}` are a literal brace there too. The job's history is
  kept under the value as written.
- `root`, `jobdir`, `n` and `port` cannot be parameter names, nor `python` in a job file of
  version 0.30 or later; in an older one a parameter of that name is still its own, and
  `{python}` is its value. `{n}` is the width of a process that
  has a `width`; `{port}` the port of a copy of a process that says `"port": true` (section 6g);
  `{desktop}` and `{slot}` those of a copy of one that says `"desktop": true` (section 6i).
- **Every plain process finds its width in the environment variable `DROVER_WIDTH`**:
  the width chosen for a process that has a
  `width`, and `1` for one that has none, since such a process holds one lane. Drover sets it
  over whatever the job file's `env` says. So a `width` needs no `{n}`, and a script shared by
  several processes can read the variable. A ninja build (`"tool": "ninja"`) gets none: its
  width changes as it runs. A process that `follows` (section 6c) finds its least width there,
  and is told the others as it runs. A process that speaks Droverish gets none either.
- A shell's own braces must be doubled: `${{HOME}}` reaches the shell as `${HOME}`.

```json
{ "name": "k32-gcc", "host": "wsl", "cwd": "loader/k32state",
  "run": ["python3", "test/k32stest.py", "--drover", "--cc", "{cc}", "--out", "{jobdir}/k32/{cc}"] }
```

## 2b. WSL

```json
{ "project": "demo", "job": "batch", "version": "0.1",
  "wsl": { "distro": "Ubuntu-24.04", "user": "root" },
  "processes": [ { "name": "lin-build-gcc", "host": "wsl", "plain": true, "run": ["make", "CC=gcc"] } ] }
```

- A process with `"host": "wsl"` runs inside WSL. It says nothing more about where. Drover starts
  it from Windows only: on Linux, inside WSL too, a job file that has one is refused.
- The header's `wsl` names the distribution and the user for all of them. Both are optional; left
  out, the machine's default distribution and that distribution's default user apply.
- A job uses one distribution and one user.
- **Paths.** Drover first resolves a `subst` drive to the path behind it, then maps `D:\x` to
  `/mnt/d/x`. This applies to `{root}`, `{jobdir}` and `cwd`. Other strings are passed as written.
- **`{jobdir}` inside WSL is the same folder Windows processes see,** reached through `/mnt`, so
  that a file written on one host can be read on the other. It is slower than a Linux folder. A
  unit's own temporary directory inside WSL is on the Linux side, and `TMPDIR` points at it as well
  as `TEMP` and `TMP`.
- Droverish is the same on both hosts.

## 3. Unit names and namespaces

- A unit's name is the name its process lists, within a **namespace**.
- By default each process has a namespace of its own, named after the process. Two processes that
  list the same name then have two different units.
- Copies of one process always share its namespace: a unit listed by every copy is one unit, and
  Drover gives it to any one of them.
- Two different processes share units only when the job file gives both the same `namespace`. A
  name listed by both is then one unit, run by whichever Drover picks. The two may differ in
  `host`: a unit's temporary directory, and whether its CPU time is measured, go by the process
  that runs it. (Up to release 0.21.12 they went by the process that had listed it first.)
- A unit's **full name** is `namespace/name`. It is unique within the job and stable from run to
  run; the history, the logs, the result record and selection use it. A plain process's unit has the
  process's name alone.

## 4. Order

`after` lists what must have ended before a process is started.

- An entry is a unit's full name, or a process's name, which means every unit of that process.
- An entry written as a string must have **passed**. Written as `{"name": "petest", "ended": true}`
  it need only have **ended**, however it went. "Passed" is defined in droverish.md section 3: `pass`
  or `skip`, and a unit not selected counts as passed.
- A process whose `after` names something that did not pass is **not started**, and none of its
  units run. A process that follows it by name with "passed" is not started either; one that
  follows it with "ended" is.
- `"after": "all"` starts the process last, whatever happened before it: after every process that
  does not itself say `"all"`. Several such processes do not wait for each other, and no process
  may name one of them in its own `after`.
- Processes with no `after` between them may run at the same time.
- **What is ready starts longest chain first** (`../topics/chain-order.md`). A
  unit's chain is its own expected time and the longest chain of what waits for it, through a
  unit's `after` and a process's. Its expected time is the middle of its last ten passing runs,
  as Warden has them, or else its `expect`; a unit with neither counts as the middle of the
  job's known times, and with none known as 0. Plain processes and units are in one order;
  among equal chains, the order listed. Run alone,
  only the listed `expect` is known. The order is the runner's: a job may not rely on it, only
  on `after`.
- **What a unit's end makes ready is offered before its end is said,** so beside other jobs the
  job has the lane the unit gives back, when the usual order makes it the job's.
- **A unit that waits for a resource does not hold up those listed after it:** under Warden they
  run on that copy, and on further copies up to `copies`. For each free place one unit of each kind
  may be on offer; if both are granted, the second goes back and is offered again.

## 5. Limits

- There are two limits, kept apart: CPU time and wall time, in seconds.
- The job's CPU total covers everything its processes use, start-up and children included.
- The job's wall clock runs only while at least one of its units is running. Time spent waiting to
  be allowed to start is not counted, for the job or for a unit.
- **No time counts a sleep or a hibernation of the machine** (since release 0.18.2): a gap of
  more than 10 s in which Drover did not run is left out of every wall time, wall limit and
  wait, and of the time a process has to list its units; Warden leaves it out of the times it
  records. A shorter gap counts, and so does a standby in which the processes still run every few
  seconds.
- A unit that names no limit may use whatever the job has left of each.
- When a unit reaches its own limit, its process is ended (after `on_timeout`; given its
  `leave`, section 6h) and the unit's result is `error`, with a message naming the limit; the
  record says which limit. The other units carry on, in a fresh copy if need be (droverish.md
  section 5).
- **Under Warden a unit that names no wall limit is ended after 2 hours,** in a job whose `limits` name no
  `wall` either (since version 0.33): its result is `error`, as at a limit of its
  own. The 2 hours are Warden's setting `wall` (`../python/README.md`). A `wall` in the job's `limits`,
  whatever it is, stands in its place, and **`"wall": null` there is no limit.** It holds whatever version a job
  file says. A run without Warden applies none.
- **A third limit is on waiting: `limits.wait`, in seconds.** A job waits when
  nothing of its own runs: before it begins, for what its header needs or for Warden; and
  later, while none of its units is running, for lanes or for a resource. The wait clock
  starts with the job and runs only then; a unit that starts sets it back to zero. A job that
  has waited longer than its limit is ended: Drover says what it was waiting for and, where
  it is known, who held it (alone: "another job"), and exits with code 4, which means nothing else. **A job file
  that names no `limits.wait` has 30 minutes**, with Warden and without. **Those 30 minutes
  leave out the time the job waits for lanes alone:** lanes come free when the units that
  hold them end, however long those are, so a job that names no limit is not ended for
  queueing behind them (under Warden only, which says what the job waits for). **They also leave out a wait between `timing` work
  and system load** (section 6f), whichever of the two waits. A limit the job file names covers every wait, these
  too. **`"wait": null` is no
  limit:** the job waits as long as it must, for a job that queues behind others whose length
  it cannot know. It still says what it waits for. About a minute into
  a wait Drover says once what the job waits for. A job that would sooner be refused at once
  than wait for what its header needs says `"wait": false` there (section 6).
- In a process that runs several units at once, a unit's wall limit is its own, and its CPU
  limit is applied to the CPU time the process reports for it as it runs (droverish.md section
  4a).
- A unit that ends having used more CPU time than its limit is `error`, as if it had been ended
  at the limit. So is a job: one that ends over its CPU limit has not run as its file says.
- When the job reaches its limit, every process is ended, each given its `leave` (section 6h),
  and the job fails.
- **CPU time inside WSL is measured for a user who is root** (the header's `wsl`), from a cgroup for each
  copy of a process, and the limits go by it as on Windows. For another user it is not: the units'
  `cpu` limits are not enforced and the job's does not count the process, each with a warning.
  So it is on Windows for a process that could not be put in a job object (up to release 0.31.0
  the job's limit left the process out without a word).
- Services are outside the job's CPU time.
- **Not built:** a unit with a recorded history may be ended when it has used many times its
  usual CPU time. A limit the unit states for itself always wins.

## 6. Resources

A named resource is held for one of three lifetimes:

| Lifetime | Where it is asked for |
|---|---|
| A unit | The unit's `needs`, in its list entry or in the process's `defaults` |
| A process | `holds`, `desktop` (section 6i), and its ports (section 6g) |
| The job | The header's `needs` and `services` |

A request is a name (`"afd"`), which asks for the resource exclusively, or
`{"name": "petest-apart", "mode": "shared"}`. A checkout tree is asked for as `{"tree": "."}`, with
the path taken from the job file's folder, in the header's `needs` only. It is one resource for
each checkout, so two worktrees do not meet in it. **A tree request takes
`mode` too:** `{"tree": ".", "mode": "shared"}` is for a job that only reads its checkout, and
any number of such jobs run together; a job that rewrites the checkout asks for it exclusively,
which is what a request with no `mode` does. In the header's `needs`, `"wait": false` asks to be
refused at once if the resource is taken.

**A tree request may name a lock file** (since version 0.34), for a checkout that programs outside PicoLanes use too, such as
a build started by hand: `{"tree": ".", "wait": false, "lock": "build/checkout.lock"}`. Another job is kept
out by the tree; such a program, by the lock, if it tests it.

- `lock` is a path from the tree's root, with `/`, to a file inside the tree. The file and its folder are
  made if they are not there, and the file is not removed. Not together with `"mode": "shared"`.
- **What is locked is one byte, at offset 1073741824** (1 << 30), exclusively: as Python's `msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)`
  locks it after a seek to there. A program that locks the same byte shuts jobs out, and one that cannot lock it knows
  that a job runs.
- **The file's start says who has it,** and can be read meanwhile: a JSON object with `pid`, Drover's, `who`, the job as
  `project:job`, and `since`, a local time. It is written as the lock is taken and stays when it is given back, so it
  holds only while the byte is locked.
- **Drover takes it once the job has its tree, before the first process,** and gives it back once the last one has ended,
  whatever ended the job. If another program has it for more than a second, **the job is refused, whatever `wait` says,** with exit code 2 and
  the holder's name if the file has one: `wait` is for the tree.
- **It does not cover the job's services under Warden,** which starts them before the job has its tree and stops them after the
  job; in a run alone it does. If Drover is killed, Windows frees the lock and ends the job's processes at the same moment,
  in no promised order.
- On Windows only: elsewhere the job is refused.

**Declaring a resource.** A name must be declared before it is used, in the header's `resources`.
A name it does not declare is a mistake in the job file, found by the checks of section 8, or, in a
unit's `needs` from a process's list, when the process lists it: the unit is not run. `system-load` alone
is declared by no job file (section 6d). There is no list of the machine's resources in Warden.

```json
"resources": [
  { "name": "linuxtest-one", "count": 1 },
  { "name": "peload-tests",  "count": 1, "scope": "project" },
  { "name": "afd",           "count": 1, "scope": "machine" } ]
```

| `scope` | Who shares the resource |
|---|---|
| `job` (the default) | The units and processes of this job only. Another job's resource of the same name is a different one |
| `project` | Every job whose header names the same `project`, from any checkout or worktree |
| `machine` | Every job on the machine |

- `count` is how many **places** the resource has. Default 1. An ordinary request takes one place,
  so with a count of 1 it is exclusive.
- A `shared` request takes no place. Any number of shared holders hold a resource together, but
  never beside a holder of a place: shared holders wait while a place is taken, and a request for
  a place waits while there are shared holders.
- **A request waiting for a place stops new shared grants** of that resource, so that a stream of
  shared holders cannot keep it out for ever.
- **A request in the header's `needs` is held as it is asked for,** exclusively or shared, for
  the job's whole run, and the rules above hold between jobs as between units: a job that asks
  for a place waits for the shared holders, and while it waits a later job's shared request
  waits behind it. In a run with no Warden a shared
  request in the header is held exclusively, and Drover says so.
- **A unit that waited first goes before a later job's exclusive hold** (since release 0.21.4,
  under a Warden of it): if units of another job have waited for the resource since before the job asked to hold it, one unit of each such job
  has it first. It counts only while nothing but the resource and lanes keeps it from starting. A
  job whose request says `"wait": false` is refused then, as if the resource were taken.
- **Jobs take turns for a resource,** whatever each has waiting: it goes to the job that had it
  longest ago, shared or not, and a job that never had it counts from when it started. (Under a Warden
  of release 0.22.1 or later; before, a job that never had it always went first, and a shared hold did
  not count as a turn.)
- **What the job holds shared, nothing in the job asks for exclusively:** a unit's `needs` or a
  process's `holds` that asks for a place in such a name is a mistake in the job file. A shared
  request for it passes freely.
- A resource in the header's `needs` is held by the job. If its scope is `job`, the job's own units
  that ask for it pass freely; it is asked for there only to say so. If its scope is `project` or
  `machine`, it shuts other jobs out for the whole run, and the job's own units pass freely.
- Several jobs may declare the same `project` or `machine` name, and their counts may differ. The
  smallest count declared by the jobs that
  are connected to Warden, started or still waiting to start, is in force, and a job waits under it like any other; no job is refused for the
  difference, and Warden shows both declarations.
- A declaration lasts while a job that made it is connected to Warden.
- A unit that waits for several resources, one of them held by another job for its whole run, does
  not keep the others shut against the jobs behind it meanwhile.
- **Run alone,** a resource of scope `project` or `machine` is a named mutex of Windows, or on Linux a lock file of the user's in `/tmp/drover-<uid>`: it shuts
  out other runs alone on this machine, with a count of 1 whatever is declared, and a `shared`
  request shuts them out too. A run alone and a run under Warden do not see each other's.

**Jobs that each hold what another waits for.** What the header's `needs` ask
for is held for the job's whole run, also while its units wait for something else. So two
jobs, or more, can each hold what another's units wait for, and none of them can go on. Under
Warden this is found, about a second after the last of them has come to a stand: nothing of it
running, and nothing able to start. The job that closed the cycle, which is the last to have
come to a stand, has its waiting units refused:

- each such unit is **not run**, and its reason names the jobs of the cycle, what each holds
  and what each waits for. It is not a failed test;
- that job then goes on with whatever else it has, and ends with exit code 1, as with any unit
  that was not run. What it held is free, and the other jobs go on;
- a job that only waits for one of them, and holds nothing they wait for, is left to wait.

To keep a job out of this, ask in the header for everything its units will need from other
jobs: a header's `needs` are taken all or none, and such a job waits before it begins,
holding nothing. In a run with no Warden such jobs wait until their wait limits (section 5).

## 6a. A ninja build

A plain process cannot speak Droverish, and a ninja build is often the longest single thing in a
job. Drover therefore knows ninja itself:

```json
{ "name": "build", "run": ["cmd", "/c", "build.cmd"], "plain": true, "tool": "ninja" }
```

- **The command does not change.** Everything Drover does goes through the environment, which
  passes through a wrapper such as a batch file or `cmake --build`. The command need not be ninja
  itself.
- **Progress.** Drover sets `NINJA_STATUS`, so that every status line ninja prints starts with a
  marker of Drover's and carries the edges finished, the total and the number running. Drover
  reads these as the unit's progress and keeps them out of the log. A process that sets
  `NINJA_STATUS` itself, in `env` or inside its wrapper, loses this.
- **Width.** Drover is the build's jobserver: it sets `MAKEFLAGS` to name one, and ninja starts a
  command only when it holds a token. Drover adds a token for each lane Warden grants the build
  and takes tokens back when lanes are wanted elsewhere, so the build widens and narrows as it
  runs. This needs ninja 1.13 or later.
- **No `-j`, and no `width`.** Ninja ignores the jobserver when it is given `-j`; a wrapper that
  passes one has to stop. The checker refuses `-j` in `run` and `width` beside `tool`.
- The result is the exit code, as for any plain process.

**OPEN 8:** built into the runner, and tried on a toy build on Windows with ninja 1.13.2
(`../topics/ninja-toy.md`; `../topics/environment-probes.md`, section 5). How ninja behaves
under it:

- The build is one unit holding one lane, the slot ninja always has. Each further lane is a token.
- Ninja looks for tokens only when an edge ends. The build's width therefore changes only then, in
  both directions, and a long edge keeps its lane.
- A token that ninja has not taken is taken back at once when a unit wants its lane. One that ninja
  holds comes back when its edge ends.
- Under `NINJA_STATUS` ninja prints one line for each finished edge and none at an edge's start.
- The tokens granted with the build's own lane are in the semaphore before ninja is started, so its
  first edges run no narrower than it was granted.
- A killed ninja does not return its tokens, so Drover makes a fresh semaphore for each build.
- On Linux, since release 0.34.3, the semaphore is a fifo in `/tmp/drover-<uid>`, which goes with the
  build: `MAKEFLAGS` names it as `--jobserver-auth=fifo:PATH`.

Drover ends a build that ignores the jobserver, as a fault of the job. Ninja 1.12.1 ignores
the jobserver and runs 18 wide, as does a newer one that a wrapper gives `-j`. A build is
ended when a status line shows two or more edges running and ninja has not yet printed `ninja:
Jobserver mode detected`. So a ninja that first brings its own manifest
up to date, as a CMake build does with `CONFIGURE_DEPENDS` or after a change to
`CMakeLists.txt`, and prints that pass's status lines before the announcement, is not ended. A
build that never announces the jobserver and runs one edge at a time is let run, with a
warning: it keeps to its one lane.

What the runner does besides (approved provisionally):

- Drover removes `CMAKE_BUILD_PARALLEL_LEVEL` from the build's environment and sets `MAKEFLAGS`
  whatever `env` says. A wrapper that restores a saved environment loses both this and the progress.
- A build by an older ninja is a plain process with a `width` and no `tool`.

To settle: a ninja run inside WSL from Windows, whose fifo a Drover on Windows cannot hold.

A unit of a Droverish process that starts ninja itself, such as a smoke test that builds
something, is not covered: it lists `w` for the width it uses.

## 6b. Services

The reasons are in `../topics/services.md`.

A service is a process the job relies on that must outlive any one of the job's own processes
and may be shared with other jobs: a cache server, a broker. The header lists the job's services:

```json
"services": [
  { "name": "llvm-cache",
    "run": ["node", "scripts/lib/llvm-cache/server.mjs"],
    "scope": "machine",
    "version": "3",
    "ready": { "pipe": "\\\\.\\pipe\\llvm-cache" },
    "stop": ["node", "scripts/lib/llvm-cache/stop.mjs"],
    "hold": 60 }
]
```

| Field | Meaning |
|---|---|
| `name` | Names the service. Unique within the job |
| `run`, `cwd`, `env` | As for a process, on Windows. The header's `env` applies too. The program and the folder are made full paths before the service is asked for, so a service does not depend on who asked first. Windows deletes no folder that a process works in: a service that other jobs may hold on to is best given a `cwd` outside the checkout, such as `/`, the root of the job file's drive, with its paths through `{root}` |
| `scope` | `job` (the default), `project` or `machine`, as for a resource (section 6): who shares one instance of the service |
| `version` | What the job file says the service is. Two declarations with the same name, scope and `version` are the same service, wherever their files lie. Where either has no `version`, they are the same only if `run`, `cwd`, `env`, `ready` and `stop` are all the same |
| `ready` | How to tell that the service is up. One of `{"pipe": NAME}` (a named pipe of that name exists; on Windows only), `{"line": TEXT}` (its output has that text) or `{"seconds": N}`. `within` beside it is the limit in seconds, 30 by default. With no `ready` the service is ready as soon as it is started |
| `stop` | A command that asks the service to leave, run with the service's `cwd` and `env`. It is run when the service's standard input is closed (below), and is not needed by a service that leaves at that. With or without it, a service that has not gone 10 seconds after it was asked has its whole tree ended |
| `hold` | Seconds the service is kept after the last job holding it is over, so that the next job finds it warm. Default 0 |
| `lanes` | The lanes the service's own work takes, a whole number, 0 by default (below, "A service that holds lanes") |
| `busy` | `"wait"` (the default) or `"start"`: what the first unit that uses the service does when the service's lanes are not free. Only beside `lanes` |

**What happens.**

- **The job holds its services for its whole run.** Every service is up and ready before the
  job's first process is started, and is the job's until the job is over.
- **Warden starts a service,** not Drover, so that the service belongs to no run and outlives
  the one that first asked for it. Its output is kept in a file of Warden's.
- **Jobs that declare the same service share one instance.** A job that declares the name
  differently waits until the running service is gone, which is when the last job holding it is
  over, and then gets its own. The running service's `hold` is cut short for it.
- **A job's services are all or none** (since release 0.20.1, under a Warden of it): while one of
  them runs as another job declared it, the job uses none of the others, so two jobs that each
  want both of two services do not wait for each other.
- **A service's standard input stays open for as long as it is wanted, and is closed to ask it
  to leave.** Nothing is ever written to it. So
  a program that holds something for as long as its standard input stays open, and lets go
  when it ends, is a service as it is: a holder of a lease, for one. A service that does not
  read its standard input is not harmed by this: it is ended when its 10 seconds are over, or
  leaves at its `stop` command. When Warden itself ends, no service is asked: every service's
  tree is ended at once.
- **A server that something else may start too** is declared through a program that looks
  before it starts one. Warden starts a service's command whenever it has not itself started
  that service, and does not look for a server of the same kind that another program started.
  Where two such servers must not run together, the service is a program that takes the lock
  the server's other starters take, uses the server that is there or starts one, and holds on
  until it is asked to leave. A server it found is not Warden's: its settings and its end are
  its starter's.
- **A service that does not start, or is not ready in time, refuses the job:** nothing is run,
  the last lines of the service's output are said, and Drover exits with code 2.
- **A service that ends by itself while a job holds it** is said to that job, as a warning in
  its result record. The job goes on; what needs the service fails by itself. The service is
  started again for the next job that asks, not for this one.
- **No service outlives its Warden.** A service is in a job object of Warden's before it runs, so
  what it starts ends with it. **The Python install manager's `python` is started as the
  interpreter it stands for,** by its name or by its full path, in a service as in a process, so
  what it starts is in the job (by its full path since release 0.24.4). Where the program
  starts it, that launcher and its interpreter are outside the job: what the interpreter starts
  is put back in the job within moments, and the launcher and the interpreter are ended when
  the process is ended, their own CPU time not counted (since release 0.24.4; before, all of it
  left every job). A service whose program starts something that must end with it at once puts that in a
  job of its own, as the LLVM cache server's holder does
  ([shared-services.md](shared-services.md); `../topics/llvm-cache.md`, section 8h).
- **With `--alone`** Drover starts the job's services itself, inside the run, and ends them with
  the run. Nothing is shared.

**A service that holds lanes** (`../topics/services.md`, "A service that holds lanes"). Some services do the work of the
units that use them: a compiler's cache server compiles on threads of its own, in a process
that is in no job. A service says how many lanes that work takes, and a process says which
services its units use:

```json
"services": [
  { "name": "llvm-cache", "run": ["node", "lease.mjs", "C:\\tb", "4"],
    "scope": "machine", "version": "lease-v6-t4", "hold": 15,
    "lanes": 4, "busy": "start" } ],
"processes": [
  { "name": "build", "plain": true, "run": ["build.cmd", "src", "--llvm"],
    "uses": ["llvm-cache"] } ]
```

- **The service's lanes count against the budget while a unit that uses it runs:** from the
  start of the first such unit to the end of the last, of whatever job. They count once,
  however many units and jobs use the service at the same time. While no such unit runs
  they do not count, also while jobs hold the service.
- **They are charged to no job.** The jobs share evenly what the services leave.
- **The unit holds its own lanes as well.** A build that waits for a server that works on
  four threads is five lanes while it runs alone.
- **`busy` says what the first unit that uses the service does when the service's lanes are
  not free.** With `"wait"`, the unit starts when its own lanes and the service's are free,
  as a unit of that many lanes would, and the lanes in use never exceed the budget for it.
  With `"start"`, it starts when its own lanes are free: the service's lanes count from
  then, the lanes in use stand above the budget until running units end, and until they
  have come down no other unit is started and a ninja build is asked for its tokens. A
  later unit that uses a service whose lanes already count needs its own lanes only.
- **Nothing ties `lanes` to what the service does.** The job file writes the service's
  command, with its thread count, and `lanes` to match. A service that is a holder for a
  server that something else started (above) counts what the job file says, whatever
  that server runs with.
- **Two jobs that share a service** (the same name, scope and `version`) and say different
  `lanes` or `busy`: the declaration the service was started from stands, and the other
  job is told in `welcome` that its own differs. Where either has no `version`, `lanes`
  and `busy` are compared with the rest, and the later job waits for a service of its
  own. So a job file that changes a service's thread count changes its `version` too.
- **A service that says more lanes than the budget has** refuses the job, exit code 2. A
  unit whose own lanes and those of a service that waits are more than the budget is
  not run.
- **In a job run with `--width N`** a service's lanes are not among the N: they count as in any
  job.
- **With `--alone`** they count in the same way within the run's width, while a unit that uses the service runs (since release 0.35.0;
  they came off the width for the whole run). A width that leaves no lane beside a service that is waited for is refused.

## 6c. A width that follows the lanes

The reasons are in `../topics/following-width.md`. A plain process with a `width` has it chosen once, when it starts. A tool that can change its
width while it runs says so with `follows`, and its width then follows the lanes:

```json
{ "name": "vitest", "plain": true, "width": [1, 8], "follows": true,
  "run": ["node", "scripts/args-entry.mjs", "vitest"] }
```

- **It starts at its least width,** which it finds in `{n}` and in `DROVER_WIDTH`, as soon as
  that many lanes are free. It holds those lanes from its start to its exit, whatever it says.
- **Its width stays between `least` and `most`.** Each lane above `least` is given and taken
  back while it runs, as a ninja build's is (section 6a): under Warden each is Warden's to
  grant, by the one order every lane goes by.
- The checker refuses `follows` without `width`, beside `tool`, and on a process that is not
  plain.

**The lines.** The framing is Droverish's (droverish.md section 2): the prefix `@drover `, one
JSON object, a newline. Every other line is ordinary output, as for any plain process.

To the process, on its standard input:

```
@drover {"width":5}
```

From the process, on its standard output:

```
@drover {"held":3,"width":5}
```

| Line | Direction | Meaning |
|---|---|---|
| `width` | to the process | The process's width from now on: the most lanes it may use |
| `held` | from the process | The lanes the process has given to its work, from the moment it gives them, whether or not that work is yet using a processor. `width` beside it is the width the process last read: its least width, if it has read none |

**Rules for the process:**

1. **Say `held` once at the start,** naming its least width. Until it has, Drover does not
   change its width. A process that never speaks keeps its least width to its end, and the job
   gets a warning that says so.
2. **Answer every `width` line** with a `held` line that names that width, as soon as it reads
   the line, whether or not what it holds has changed. There is no limit on how soon: a process
   that is slow to answer a narrower width keeps its lanes meanwhile.
3. **Say `held` again whenever what it holds changes.**
4. **Take a lane only within the width last read.** After a wider `width` it may take the new
   lanes at once. After a narrower one it starts nothing new until it is within the width, and
   lets what is running end: a long piece of work keeps its lane.
5. **A breach.** A `held` above the width the same line names is allowed only while the process
   narrows, so it must not be above the `held` of the line before. One that is, a `held` line
   that names a width Drover never told, or one whose `held` and `width` are not whole numbers,
   is a fault of the job: the process is ended, its unit's result is `error`, it is not tried
   again, and the job's exit code is 2.
6. **Standard input stays open while the process runs.** Its closing means nothing and is no
   request to leave. A process that closes it is told no further width.

**Why `held` names the width.** The two directions cross. A process told `5`, then `3`, may
have taken its fifth lane before it read the `3`. Its line `{"held":5,"width":5}` is true and
no breach, and it frees nothing; only a line that names `3` answers the `3`. Drover sends a
new `width` only when the last one is answered.

**What Drover does:**

- **Wider.** A lane counts as the process's from the moment Drover tells it the wider width,
  used or not.
- **Narrower.** When lanes are wanted, by this job's own units or by Warden's word, Drover
  tells a narrower width. A lane is free only when a `held` line that names that width shows
  the process within it.
- **Lanes it was told and does not hold** stay its own until lanes are wanted elsewhere, and
  come back then, once they have gone unheld for a quarter of a second. A process told a narrower width for
  its own job's units is offered lanes again when none of them waits.
- The lines are kept out of the log. Limits, containment, the temporary directory and the
  measurement of CPU time are as for any plain process. A process that is tried again starts
  at its least width again.
- With no Warden (`--alone`) the same holds within the runner's own width.

**Beside another build of the same job** (`../topics/following-width.md` sections 12 to 14). "Build" here is a process that follows or a
ninja build (section 6a). Two that run at the same time in one job are kept to an even share,
counted in whole lanes, the unit's own and those above them:

- A build that uses every lane it has and could be given another, and has gone without for
  half a second, is given first what the others have and do not use, but for one lane that
  each keeps above what it uses. A process that follows and for under a quarter of a
  second holds less than it was told, as a pool of workers does between one worker's end
  and the next one's start, still counts as using every lane it has: it may say `held` at every such change. A ninja build that has printed no
  status line for half a second, as one in long edges has not, counts as not using the
  tokens that lie untaken in its semaphore, and as going without only if none lies
  there. A build that first brings its own manifest up to date is quiet in the same way,
  and gives its lanes but two to a build that goes without.
- Then the largest build is asked for one lane at a time, for as long as it has two lanes or
  more above the one that goes without, and is given no further lane meanwhile. A difference
  of one lane is left.
- A lane moves only when its holder lets it go: a process that follows at its own word, ninja
  at an edge's end. Under Warden a lane that came back is Warden's to grant, and may go to
  another job.
- The job's own units still come first, and a job with one build is not concerned. Since release 0.37.0 a unit too
  wide to start beside the lanes that the job's builds keep to their end, one for ninja and the least width of a process that follows,
  takes none from them: it waits until enough of them have ended, and is not on offer meanwhile.
- **Between jobs,** what a job's builds may have out is counted once for the job, and what is above it is asked of the largest. Since release
  0.20.1, under a Drover and a Warden both of it, a build that holds lanes it does not use is
  counted for what it uses, so that it keeps no other job's build from lanes that lie idle
  (`../topics/build-wants.md`).

**What it does not do.** Drover believes what the process says: a process that uses more than
it says is not caught. Warden sees one process that holds some lanes, so results, CPU time and
limits are those of the whole process. A wrapper that gives its tool another standard input,
or keeps its standard output, loses the lines, and the tool then keeps its least width. Inside
WSL it is not tried.

For Node.js, `follow()` in `node/drover.mjs` keeps rules 1 to 3 and the framing.

## 6d. System load

For a fault that shows only on a
busy machine: a job asks Warden to make the machine busy while it runs.

```json
"needs": [ { "tree": "." }, "system-load" ]
```

`system-load` is a resource of Warden's own. It is declared by no job file (declaring it is a
mistake, found by the checks of section 8), and it is asked for like any named resource: in
the header's `needs`, held for the job's whole run; in a process's `holds`; or in a unit's
`needs`. Every job that asks for it holds it together with the others: a request for it is
always shared, and `"mode": "exclusive"` on it is a mistake.

While anything holds it, a job for its run or a unit that is running:

- **The lanes to share are the logical processors Warden may use and two more,** in place of the
  budget in Warden's settings (18 for 12 on a machine of 16). They are for every job under
  Warden, by the usual order, not for the holder alone. Each job is told the new count, and
  Drover's width follows it. A job run with `--width N` keeps to N.
- **Warden keeps every lane that nothing uses in busywork:** a process of its own that spins
  one processor, at the priority Drover gives a job's processes. A lane in busywork is free:
  it is granted like any free lane, and its busywork is ended in the same pass, before the
  unit starts. With every lane in use there is no busywork.
- **Warden lends no lane above the raised count** (the overdraft for a new small job).

When the last holder lets go, the lanes to share are the settings' budget again. Nothing is
ended: no unit starts until the lanes in use have come below the budget, as after `reload`
with a lower budget.

To know:

- **Every job runs on a machine above its usual budget while one job holds it,** and may show
  faults of its own that need a busy machine. `status` says who holds it.
- A unit that waits for `system-load` raises nothing; only one that runs does.
- A job that asks for it in its header raises the lanes when it first has a unit on
  offer, a moment after its start, so that its first unit has its part of them.
- **Work of priority `timing` (section 6f) and system load do not run together,** and the
  `timing` work goes first.
- Only processors are loaded, not the disk.
- **In a run with no Warden nothing is raised and no load is made,** and Drover says so.

## 6e. A backstop

The reasons are in `../topics/backstop.md`. For a process whose result suffers from what runs beside it, such as a benchmark: it claims
some lanes and leaves them idle.

```json
{ "name": "perf", "plain": true, "sensitive": true, "backstop": 4, "run": ["node", "perf.mjs"] }
```

- **The process holds its own lanes and as many more as `backstop` says,** from its start to
  its exit: here five. They are granted together, and count together in every way: against the
  budget, and as lanes the job has when lanes are shared.
- **The process is told its own lanes only.** `DROVER_WIDTH` and `{n}` leave the backstop out.
  With a `width`, the backstop comes on top of the width that is chosen.
- **It waits as a unit of that many lanes does.** Warden keeps lanes for it for half a minute
  at a time, so beside units that run for minutes it may wait long; `limits.wait` (section 5)
  leaves out a wait for lanes alone unless the file names it.
- **It starts once all its lanes are free,** since release 0.21.8 of Warden. Any other unit of several
  lanes may start on up to two lanes above the budget; before that release this one could too, with
  as much more beside it until running units ended.
- **It does not quiet the machine.** It holds back what runs under Warden, and nothing else.
  While a job holds `system-load` (section 6d) the lanes to share are more, and so is what runs
  beside the process, unless its priority is `timing` (section 6f), which waits for the load to end; no busywork is put on the backstop's lanes. A service whose `busy` is
  `"start"` may still bring its lanes above the budget.
- **More lanes than the budget has** in all: the process is not run, and the job fails.
- **With `--alone`** the lanes come off the run's width. A process that wants more than the whole
  width runs by itself, and lanes are kept for it once it has waited 5 s, as for any wide unit under Warden (since release
  0.35.0: it began when nothing else happened to run). So does any unit, and a warning says so (running.md).
- **A unit that a process lists says its own,** since version 0.23 (droverish.md section 3), or the
  process says it for all of them in `defaults`: `"defaults": { "backstop": 2 }`. `w` is then the lanes
  the unit works on, and the rest is as above. An older Drover refuses it in `defaults`, and in a list
  it ignores it without a word: the unit then runs with nothing held idle.
- The checker refuses it as a field of a process that is not plain, on a ninja build and beside
  `follows`.

## 6f. Priority

The reasons are in `../topics/priority.md`.

| `priority` | For | What the work gets |
|---|---|---|
| `batch` | Everything, unless it says otherwise | Below normal priority |
| `timing` | Work whose result is a time: an A/B comparison, a test that a short wait can fail | Above normal priority, on a limited number of lanes |

```json
{ "project": "demo", "job": "perf", "version": "0.17", "priority": "timing",
  "processes": [ { "name": "bundle", "plain": true, "priority": "batch", "run": ["node", "bundle.mjs"] },
                 { "name": "ab", "plain": true, "after": ["bundle"], "run": ["node", "ab.mjs"] } ] }
```

- **The nearest word counts:** the unit's own `priority` (droverish.md section 4, or the process's
  `defaults`), then the process's, then the header's.
- **The whole tree of the process has it,** what it starts included, and cannot change it while
  the unit runs.
- **All jobs together have a quarter of the logical processors Warden may use for it** (4 of 16), counted in
  lanes by Warden. A `timing` unit waits while they are in use, whatever other lanes are free;
  units behind it in its job go on. A backstop's lanes are idle and are not among them. A unit
  that wants more than that by itself is not run, and a `width` is cut to what is left. A unit
  of two or more such lanes that has waited for them a while has them kept for it as they come
  free, as lanes are kept for a wide unit, so that narrower ones do not take each in turn.
- **A job's own `timing` units run beside each other** as far as those lanes go, and then disturb
  each other's times. A job that wants its measurements one at a time says so: with `after`, or by
  listing them in one process that runs one unit at a time.
- **It needs its lanes as any other unit does,** by the usual order. Priority decides who has a
  processor, not who has a lane. The job's own builds (a ninja build, a process that follows) give
  lanes back for it as they do for any unit of the job, when it waits for lanes and nothing else.
- **It and system load (section 6d) shut each other out.** A `timing` unit waits until no job
  and no unit holds `system-load`, and while it runs nothing is given it. **Of the two, `timing`
  goes first:** while a `timing` unit waits for lanes or for the load to end, nothing more takes
  `system-load`, however long it has waited. (One that waits for another resource as well does
  not keep load out: whoever holds that may be waiting for the load.) It is the unit that counts:
  between two `timing` units of a job, with other work in between, load may begin. The default wait
  limit leaves out a wait of one for the other (section 5), unless the job waits for another
  resource as well. Work that asks for both is refused.
- **It includes what `sensitive` does under Warden:** no lane above the budget is lent while it
  runs. `sensitive` stays as it was, at normal priority.
- **A unit of a process that lists several** raises its process while it runs and no longer. If the
  process runs several units at once, a `timing` unit has it to itself, as an `exclusive` one
  does, and so starts when the process has nothing else running.
- **What `timing` is not:** a quiet machine. It is not preempted by ordinary work, and it still
  shares caches, cores and clock speed with it; a backstop (section 6e) is for that. The programs
  a person uses run at normal priority, and `timing` work comes before them too.
- The checker refuses it on a ninja build and beside `follows`, whose lanes come and go. In a job
  whose header says `timing`, such a process says `"priority": "batch"`.
- **Inside WSL** (since version 0.23) it goes before other work inside WSL, by the weight of the
  process's cgroup, and not before Windows' work of normal priority. That needs a Linux user who is
  root: for another the process runs as any does, with a warning, and its lanes are counted.
- **The Python install manager's `python`,** when the process's own program starts it, is a
  launcher and an interpreter outside the job, without the priority; what that starts has it once it is put back
  in the job (section 6b). Named in the job file, it is started as its interpreter, which has it.
- **With `--alone`** the limit is kept within the run. A unit that wants more than that by itself runs beside no other
  `timing` unit, and a warning says so.

## 6g. A port

A process that says `"port": true` has a TCP port on 127.0.0.1 for each of its copies, which no
other process under the same Warden has while the job runs. A program that
listens, or that drives another over a port of its own, uses it in place of a fixed one, so that
copies and jobs run side by side.

```json
{ "name": "capture", "copies": 8, "port": true,
  "run": ["node", "capture.mjs", "--serve"],
  "env": { "VICE_PORT": "{port}" } }
```

- **The port is in the environment variable `DROVER_PORT`,** and `{port}` stands for it in the
  process's `run`, `wrapper` and `env` (section 2a). Not in the header's `env` or a `cwd`.
- **Held for the job's run:** Drover asks Warden for the job's ports when the job begins, a port
  for each copy of each such process, and Warden gives them with the job's start. They are free
  again when the job is over. A copy that takes the place of one that ended takes its port; two
  copies running at once never have the same one.
- **A port is given only if it can be bound then,** on 127.0.0.1 and on every address, of IPv4
  and IPv6. It is free, not kept: whatever the process starts may bind it, and nothing stops a
  program outside PicoLanes from taking it first.
- **Warden gives them from a range of its own,** the setting `ports`, by default 7700 to 7999:
  below the ports Windows lends to outgoing connections. A job that wants more than are free
  there is refused, and ends BROKEN with the reason.
- **Run alone,** Drover picks them from the default range itself, with the same check.
- **Not for a WSL process:** the checker refuses it there.
- A plain process takes one too: it is one copy.
- **More than one, or only for a while:** a process that speaks Droverish asks for as many as it needs while
  it runs (droverish.md section 4d, since version 0.41).

## 6h. Leaving

A process that has work to undo when it is cut short, such as a setting it changed for its run,
says how long it needs with `leave` (since version 0.19):

```json
{ "name": "shots", "run": ["node", "shoot.mjs", "--drover"], "leave": 20 }
```

- **Whenever Drover ends the process,** for a unit's wall or CPU limit, for the job's limits or
  its wait limit, for a lost Warden, for an interrupt, or for a fault in what it says, it
  closes the process's standard input first and ends its tree only once `leave` seconds have
  passed, or at once if the process exits sooner. A process that has not left by then is ended
  as any other, and Drover says so among the warnings.
- **Standard input closes while units run only so.** On a normal end Drover closes it when no
  unit of the process runs and none is to come (droverish.md section 4). A process that sees it
  close with units running ends them as soon as it can, does its undoing, and exits. What it
  reports meanwhile is not taken: the units' results are already decided, and those that were
  only cut short are run again in a fresh copy. **What it prints meanwhile is kept** in its log
  and echoed (section 11), tagged with its process, also when the job itself is ending (since
  release 0.20.0; before, what a process printed while it left at the job's end was lost).
- **What the process's units held stays held until it has left:** their lanes, and their
  named resources, are counted (under Warden, still granted) until it exits or its time is up.
  A unit run again waits for them as for any lanes. Their temporary folders stay until then too;
  up to release 0.21.10 they were removed at once.
- `leave` is a whole number of seconds from 1 to 60. **It applies to a process that speaks
  Droverish only:** a plain process is given no standard input to close.
- A process that does not say `leave` is ended at once, as before this version.
- Our modules tell a unit that runs when standard input closes: in Python `unit.leaving` is set,
  a threading.Event; in Node.js `unit.signal`, an AbortSignal, is aborted. `serve` returns once
  the units have ended, so that what the program does after it runs in its time.

## 6i. A desktop

A process that opens windows, such as one that starts an IDE, says `"desktop": true` (since version 0.43). Each of its copies then runs on a private desktop,
out of the user's sight, which no other job or tool has meanwhile.

```json
{ "name": "ui", "copies": 4, "desktop": true,
  "run": ["node", "ui.mjs", "--drover", "--profile", "{root}/build/profile-{slot}"] }
```

- **The process is started on it,** and what it starts is on it too unless it says otherwise. The desktop's name is in the environment
  variable `DROVER_DESKTOP` and stands for `{desktop}` in the process's `run`, `wrapper` and `env`.
- **With it comes a slot,** a small number that no other lease has at the time, in `DROVER_SLOT` and as `{slot}`: for naming folders and profiles. It is used again
  later, so a process empties what it names by it first. It has nothing to do with the `slots` of a list (droverish.md), which are the units a copy
  can run at once.
- **It is a lease of the broker's** ([broker.md](broker.md)), one for each copy. Drover asks for it before the copy's units are offered, so that
  **no lane waits for a desktop,** and gives it back as the copy ends. With none free the job waits, and that wait counts toward its wait limit.
- **A process that leaves something running on the desktop** keeps nobody waiting but the next lease of that slot: it is given out again once its windows have gone.
- **If none can be had** the process is not started: a plain process's unit is an `error`, and a process that lists ends the job as BROKEN, each with the reason. That is so
  under a Warden before release 0.43, and under one of 0.43 while another program's broker serves the pipe, such as `tblaunch`'s or `tbbroker.exe`. A later Warden uses any.
- **Run alone,** Drover asks the broker itself, and starts one if none runs.
- **On Windows only.** On Linux the job is refused, and for a WSL process the checker refuses it.

## 7. What Drover gives every process

Where its output is kept, and what the run leaves: [running.md](running.md) section 3.

- **Its environment:**
  - **A Windows process has Drover's own environment,** with the header's `env` applied over
    it and then the process's own. A value of `null` removes a variable. Names are matched
    without regard to case, as Windows does: `"Path"` sets and removes `PATH`. So a
    value that differs from run to run, such as where a report goes, can be given to Drover's
    own environment by whoever starts it: as a parameter it would make every run's units new
    names to Warden's history.
  - **Drover then sets its own,** over whatever the job file says: `TEMP`, `TMP` and `TMPDIR`
    (below), `DROVER_SPEC`, `DROVER_LOGS` (the log folder's full path, where a failed try's
    files are kept: running.md section 3; since version 0.27), `DROVER_WIDTH` for a plain
    process that is no ninja build
    (section 2a), and for a ninja build `MAKEFLAGS` and `NINJA_STATUS` (section 6a). It sets
    `_MSPDBSRV_ENDPOINT_` too, unless the job file names it (below).
  - **A process inside WSL has none of Drover's environment:** it has what WSL gives a command
    there, with the header's `env`, the process's own, and Drover's variables above handed
    over on its command line. A `null` removes nothing there.
  - **A service has the environment of the one that starts it:** under Warden, Warden's own,
    and not that of the job that asked for it; in a run alone, Drover's. Over it the header's
    `env` and the service's own, as for a process (section 6b).
- A private temporary directory, with `TEMP` and `TMP` pointing at it, removed when its owner is
  done. On Linux it is under `<temp>/drover-<uid>`; inside WSL on the Linux side, under `/tmp/drover`. Under Warden the job's folder lies
  under a root that Warden owns and empties: one with the file `.lanes-warden-root`, or one that
  holds nothing but its jobs' folders. Of any other folder named in its settings nothing is removed. Files of a failed try that `artefacts` names are kept in the log folder (section 2; since version 0.27).
- **An `mspdbsrv.exe` of the job's own,** for MSVC builds. Drover sets the environment variable
  `_MSPDBSRV_ENDPOINT_` of every Windows process to a name that is the same for all processes
  of one run and differs for every run: the last part of `{jobdir}`, which has no backslash.
  A compile with `/FS` (or `/MP`, or under CMake's ninja generator) then starts its server
  inside the job, shares it with nobody outside, and loses it only when the job ends
  (`../topics/mspdbsrv.md`).
  - **A job file that names the variable in `env`, the header's or the process's, keeps its
    own value,** and a `null` there leaves the process with none, which is the endpoint all
    builds of one toolset share. A job that declares `mspdbsrv` as a service names it so.
  - A process inside WSL gets none, and a service gets none: a service has the header's `env`
    and nothing of Drover's.
  - **A wrapper or build script that restores a saved environment loses it,** as it loses
    `MAKEFLAGS` (section 6a); the build then shares the default server again, with no error.
  - A job that builds with two versions of the MSVC toolset has to name an endpoint for each:
    a newer `cl` on an older toolset's server fails with C1902.
- **Windows' error dialogs turned off,** whoever starts the run: a program that Windows cannot start
  fails at once, and one that crashes ends, where either could wait in a dialog box, holding its lanes, until
  somebody closed it. What a process starts inherits it, and a program may turn them on for itself. Windows
  may then keep no crash report either. Not for a service, which Warden starts.
- Below-normal priority, unless its priority is `timing` (section 6f) or the process or unit is
  `sensitive`. **Not yet for a unit:** a
  `sensitive` process runs at normal priority, and a `sensitive` unit of another process
  runs at its process's (README.md, "What works").
- Containment: every process's tree ends with Drover. A process is over when it has exited and
  its standard output and standard error have ended: what it started and that still holds
  either of them a second after the exit is ended then, with a warning. What it started that does not hold it lives on
  until the job ends (an `mspdbsrv.exe` relies on that). A process Drover ends, for a limit or
  for its job's end, is ended with its whole tree. A Droverish process that closes
  its standard output and has not exited 10 s later is ended, with a warning. Inside WSL this holds for
  a Linux user who is root, since version 0.23; for another, a process that has left its session is
  not ended.
- Measurement of wall and CPU time per unit, with no help from the process: the CPU time of the
  process's whole tree, on Windows and on Linux (section 5). A process that runs
  several units at once reports its units' CPU time itself.

## 8. Checks before anything starts

Drover checks the whole job file first: that it parses, that every command exists, that every
placeholder names something, that every `after` names something real and there is no cycle, and
that every resource is declared. A mistake in the last process is reported in the first second. `python -m drover check` does only this.
A program is looked for on Drover's own `PATH`, and then in the process's folder: a `PATH`
that the job file's `env` sets is not searched.

## 9. Selection

Selection is Drover's and is the same in every project: `--only` and `--exclude` by full unit name
or pattern. `--repeat N` runs each selected unit N times, and `--list` says the units a run
would run, running nothing (running.md section 1, since version 0.26). **Not built:** `--rerun`
for the units that failed or were not run last time.

- A pattern is matched against the full name; `*` and `?` are wildcards.
- **A selected process brings the processes it follows with "passed"**, whole, and those bring
  theirs. Whole though the selection picks some of their units too: those run as picked, under
  `--repeat` N times, and the rest as brought, once (since release 0.29.4). It does not bring
  what it follows with "ended", nor what an `"all"` process follows.
- Inside a process, a unit that is not selected is not run and counts as passed for the units that
  follow it. Selecting a last unit alone runs it alone, with empty `results`.
- `--exclude` wins over `--only`, and over being brought. A process left out by it counts as passed for
  the processes that follow it, as an unselected unit does inside a process: `--exclude "build-*"`
  runs the tests on what is already built.
- **A selection that fits no unit is a mistake,** not a run that passed: where no pattern of
  `--only` fits a unit, the run is BROKEN, and `--list` exits 2 (since release 0.29.4). One
  pattern of several that fits nothing, and a pattern of `--exclude` that fits nothing, are
  warned of. A pattern that may fit a unit of a process that has not listed is not judged.
- **A job file may name subsets** in the header's `sets`: an
  object of names, each with `only`, `exclude` or both, lists of patterns as the options take
  them.

  ```json
  "sets": { "quick": { "only": ["build-*", "k32-*"], "exclude": ["k32-check-*/slow*"] },
            "no-afd": { "exclude": ["afd-*"] } }
  ```

  `--set NAME` runs one: it is what `--only` and `--exclude` with those patterns would be, so a
  selected process brings what it follows. `--exclude` on the command line adds to the set's;
  `--only` with `--set` is refused, and so is a name the file does not have. A set's name is
  letters, digits, `.`, `_` and `-`. The checks of section 8 refuse a pattern whose part before
  the first `/` matches no plain process and no namespace of the job; whether it matches a
  unit is known only when the processes have listed theirs.

## 10. Stopping a job

Whoever started a run may stop it (since version 0.19). Drover reads its own standard input,
and a line `stop` there asks for a stop:

- **The first `stop` stops the job gracefully:** nothing more is started, under Warden nothing
  more is offered, and the units running are let finish, with no further try for one that
  fails. Each process is then closed as on a normal end. A unit that never started is not run,
  "the job was stopped".
- **A second `stop` ends the job at once,** as Ctrl+C does, each process given its `leave`
  (section 6h).
- **A job stopped on request exits with code 5,** whatever the units that ran did, and its
  record's `stopped` says "stopped on request". The codes of `python -m drover run`: 0 every
  unit passed; 1 a unit failed or was not run; 2 the job or a process was at fault, or the job
  was stopped otherwise (a limit, an interrupt); 3 Warden was lost; 4 the job was ended at its
  wait limit; 5 stopped on request. All of them, and those of the other commands, are in
  [running.md](running.md) section 2.
- **A `stop` while the job waits to begin,** for what its header needs or for Warden, ends it
  there: nothing is started, and the exit code is 5 (since release 0.21.15; before it, the line
  was read only once the job had begun).
- Other lines on Drover's standard input are ignored, and so is its end: a run started with an
  empty or closed input runs as before.
- **A Drover's standard input ends in that Drover:** whoever starts a run gives it a standard
  input of its own, or an empty one, and gives the same one to nothing else, neither to a second
  Drover nor to any other program. A program inherits its parent's standard input unless told
  otherwise, so a script that starts a run beside other programs says so for the run: `stdin=subprocess.DEVNULL`
  in Python, `stdio: ["ignore", ...]` in Node.js, `< NUL` in a batch file, `< /dev/null` in a shell,
  `$null | python -m drover run ...` in PowerShell. A run typed at a terminal is as it should be: the
  shell waits for it, and reads nothing meanwhile. Of
  two Drovers on one input, a `stop` reaches whichever reads it first. And on Windows, while a
  Drover waits for a `stop` on a pipe, some programs started with that pipe as their standard input,
  Python and git among them, stand still before their first line until that Drover has ended.
- **From any terminal, through Warden** (since version 0.20): `python -m drover stop JOB` has
  Warden pass a stop to that job's Drover, which takes it as a `stop` line: the first stops the
  job gracefully, a second of either kind ends it at once, and `--now` ends it at once in one
  go. `JOB` is the job's number, as `status` shows it (`J-215`, or `215`), or its name
  (`project:job`) if exactly one job under Warden has that name; a name that two jobs have is
  refused, with their numbers. A job stopped before it began (while it waits to hold what it
  holds for its run) starts nothing and exits with code 5. The command exits with 0 when the
  stop was passed, 1 when Warden passes none (no such job, a name two jobs have, a job whose
  connection is lost, a Drover or a Warden of a release before it), and 3 when no Warden
  listens. Whichever way the stop came, Drover tells Warden, and `status` shows the job as
  stopping (monitor.md section 4a, `stopping`). Run alone, a job has no Warden to pass a stop
  to: its standard input is the only way.

## 11. What a run says as it goes

Drover says a line for each unit that fails, and its summary; a process's ordinary output goes
to the logs. `--echo` asks for more (since version 0.19):

- **`python -m drover run JOB --echo`** also says every line of the processes' ordinary output
  as it comes, as `[unit] text`: the unit's full name, or the process's name where no single
  unit owns the line (several running at once in one copy, or before the first). Drover's own
  lines come between them as before.
- **`--echo json`** says everything as JSON, one object to a line, and nothing else on
  standard output. Each object has `t`, its kind:

  | `t` | Members | When |
  |---|---|---|
  | `say` | `text` | Each of Drover's own lines, as it would print it. The wording is not specified |
  | `start` | `unit`, `try` | A unit's try starts; `try` counts from 1 |
  | `out` | `unit` or `process`, `text` | A line of ordinary output, as with `--echo` |
  | `done` | `unit`, `try`, `result`, `wall`, `again`, and `msg` if there is one | A unit's try has ended. `again` is true when the unit is tried again |
  | `again` | `unit`, `try` | A try that was cut short when its copy was ended for another unit's sake: it is run again, and the try is not counted |
  | `progress` | `elapsed`, `done`, `listed`, `counts`, `lanes`, `width`, `longest` | Under `--progress` (running.md section 1; since version 0.31): the seconds since Drover began, the units done of those picked and listed so far, the counts by result as in `result.json`, the lanes in use of the width, and the unit that has run longest as `{"unit", "for"}`, or null with none running |
  | `end` | `code`, `result` | Last: the exit code (section 10) and the path of `result.json`, or null if none was written |

  A reader ignores a kind and a member it does not know. A unit that is not run has no
  `start`; `result.json` says why. A bare `--echo` goes after the job file: before
  it, the job file's name would be taken for its value.
- Neither changes the logs or `result.json`.
- Each line goes out as it is said, also to a pipe (since release 0.19.1).
