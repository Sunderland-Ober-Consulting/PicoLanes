# Running a job

**Version 0.44.** See [README.md](README.md) for status, for what works, and for open points.

This file is for whoever starts Drover, by hand or from a script: the commands, their exit
codes, where a run leaves its logs, and `result.json` member by member. What a job file says is
in [job-file.md](job-file.md), and what a process exchanges with Drover in
[droverish.md](droverish.md).

A version of the text covers the command line only where this file says so: the two members of
`status --json` that README.md, "Which Warden is running", names, and `result.json` (section 4).
The rest of the command line may change between releases, and a release that changes it says so.

## 1. The commands

`python -m drover` (`bin\drover.cmd` in this repository) takes one of these:

| Command | What it does |
|---|---|
| `run JOBFILE` | Runs the job: under Warden, which a run that finds none starts (README.md, "Which Warden is running"), or alone (below) |
| `check JOBFILE` | The checks of job-file.md section 8, and nothing started. `--show` prints each process's command as it would be started |
| `status` | What Warden knows of every job. `--json` gives one JSON object; `--watch [SECONDS]` prints it in place as it changes; `--past [MINUTES]` what ran in the last so many minutes, from Warden's record in memory and its history on disk |
| `stop JOB` | Has Warden pass a stop to that job's Drover; `--now` ends the job at once (job-file.md section 10) |
| `try COMMAND...` | Runs one Droverish process over the pipe, with no job and no Warden, and checks what it says (droverish.md). For the author of such a process |

`run` takes:

| Option | Meaning |
|---|---|
| `--param NAME=VALUE` | A parameter of the header's `params`, once for each. `check` takes it too |
| `--only PATTERN`, `--exclude PATTERN` | Selection, once for each pattern (job-file.md section 9) |
| `--set NAME` | A subset the job file names; not with `--only` |
| `--repeat N` | Each selected unit runs N times (below). Since version 0.26 |
| `--list` | Says the full name of each unit the run would run, and runs nothing (below). Since version 0.26 |
| `--logs DIR` | Where the logs and `result.json` go (section 3) |
| `--verbose` | A line for each unit as it ends |
| `--progress SECONDS` | Every SECONDS, a line of how far the run is (below). Since version 0.31 |
| `--echo`, `--echo json` | The processes' output as it comes, or all of the run as JSON lines (job-file.md section 11) |
| `--alone` | No Warden: Drover runs the job within its own width. **For special circumstances only** |
| `--width N` | Under Warden, at most N lanes for the job at any moment, which it gets in its turn like any job; alone, the width. **For special circumstances only** |

**`--progress SECONDS`, for a run that is watched from a log** (since version 0.31), such as
one on a CI runner, where a run with nothing failing says nothing for as long as it takes.
From SECONDS after the run's loop begins, and every SECONDS after, alone and under Warden alike:

```
progress: 312 s; 640 of 1102 done (598 pass, 3 fail, 0 error, 39 skip); 4/4 lanes; longest running: lin/oatest/x (95 s)
```

- The seconds since Drover began; the units done of those picked and listed so far, a number
  that grows as each Droverish process lists its units; the counts by result; the lanes in
  use of the job's width; and the unit that has run longest, with how long, or `nothing
  running`. The last tells a unit that hangs from a run that is slow.
- A plain line, with no carriage return and no colour, so that a log of a pipe keeps it. Under
  `--echo json` it is a `progress` object in its place (job-file.md section 11). The wording
  of the line is not specified; the object's members are.
- With no `--progress` and no `DROVER_PROGRESS` (below), no such line is said.

**`--repeat N`, for hunting a flaky test.** Each unit the selection picks runs N times, and
`--repeat 1` is a run without it. With no `--only` and no `--set`, every unit is picked.

- **Its tries never run at the same moment,** so a unit that writes a fixed path of its own may be
  repeated. They run beside other units and their tries, as the lanes allow: the run is not N
  whole passes one after another.
- **What is only brought runs once:** a build that the selected tests follow with `after`.
- **A unit that follows a repeated one waits for all its tries,** as for one; an `"all"` unit runs
  once, after everything.
- **Every try counts as it comes.** A failed try does not end the run, and a unit's `retry` is
  ignored, with a warning. A stop on request starts no further try.
- **A unit's `result` is its worst try's**, of `error`, `fail`, `skip` and `pass`, with that try's
  `msg`, `at` and `out`: so the exit code is 1 when any try failed. `repeat` counts its tries by
  result and `first_out` keeps the end of the first failing try's output (section 4). A unit that
  ends before its N tries, refused by Warden, left by its lost process or by a stop, has its worst
  failing try's result if one failed, and else none: it is not run, and the exit code is not 0.
- **A try is found in the logs:** a Droverish process's log marks it `@ run NAME (try 3 of 10)`,
  and a plain process writes a log for each try (section 3).
- At the end the run says `repeat: NAME failed F of N` for each unit with a failed try, and
  `repeat: NAME ran T of N` for each that ended before its tries; or, with neither,
  `repeat: N tries each, no failures`.

**`--list`** takes the same selection, `--only`, `--exclude` and `--set`, and runs nothing.
It starts each Droverish process the selection may need, one at a time, below normal priority,
reads its list, and ends it once it has said `listed`. **Warden is not asked,** so no service is
started: a process lists without one. It says one full name to a line, a plain process by its
name, and marks `(brought)` what the selection only brings. Exit code 0, or 2 for a mistake in
the job file, a process that does not list, with the last lines it wrote and, for one that
follows another, that `--list` runs nothing it follows (droverish.md section 4), or a selection that
fits no unit, judged as a run judges it (job-file.md section 9; since release 0.29.4). A process inside
WSL is not started, and makes the exit code 2.

**`--rerun` is not built** (job-file.md section 9 names it).

Drover reads three variables of its own environment:

- `WARDEN_PIPE`: the pipe of the Warden to use or start, in place of `\\.\pipe\warden.<user>`.
  A trial Warden is reached so.
- `DROVER_STANDALONE`: any value runs alone, as `--alone` does; a number there is the width.
- `DROVER_PROGRESS`: a number of seconds, as `--progress` gives (since version 0.31), so that
  a script sets it without changing the command; `--progress` wins over it. A value that is no
  number of seconds above 0 is said, and the run goes on without the lines.

**Drover reads its own standard input** for `stop` lines (job-file.md section 10). Whatever
starts it with a pipe there writes nothing else it means as a stop, and gives that pipe to no other
program: a Drover's standard input ends in that Drover (the same section, which says what goes wrong).

## 2. Exit codes

| Command | Code | Meaning |
|---|---|---|
| `run` | 0 | Every selected unit passed or was skipped |
| | 1 | A unit failed, ended in `error` or was not run, or a process was not started |
| | 2 | The job did not run as its file says: a mistake in the file or in the command line, a process at fault, or the job stopped otherwise than on request (a limit, an interrupt) |
| | 3 | Warden was lost, or none could be started |
| | 4 | The job was ended at its wait limit (job-file.md section 5) |
| | 5 | The job was stopped on request, whatever the units that ran did (job-file.md section 10) |
| `check` | 0, 2 | The file has no mistakes; it has (warnings leave 0) |
| `status` | 0, 3 | Warden answered; no Warden listens, it gave no answer within 10 s, or it refuses what `--past` asks for |
| `stop` | 0, 1, 3 | The stop was passed; Warden passed none, and says why; no Warden listens |
| `try` | 0, 1, 2 | The process spoke as it should and every unit it ran passed; it spoke as it should and a unit did not pass; it did not speak as it should, or the job file has mistakes |

The codes of `run` are its last line too: `PASS`, `FAIL`, `BROKEN`, `WAITED` or `STOPPED`.
A script judges by the code; the line is for a reader.

## 3. Where a run leaves its logs

The folder of a run is:

- `--logs DIR`, if given: that folder, as it is, the same for every run that names it;
- else the header's `logs`, relative to the job file's folder: a new folder in it for each run,
  named by the time and Drover's process (`20261214-153012-4242-9f1c`);
- else `%TEMP%\drover\logs\<project>-<job>-<time>`; on Linux `<temp>/drover-<uid>/logs/<project>-<job>-<time>`.

Drover says the folder in its first lines, and `result.json`'s path in one of its last
(`result: ...`; with `--echo json`, in the `end` line).

In it:

| File | What it holds |
|---|---|
| `result.json` | The record of the run (section 4) |
| `lanes.log` | A line for each unit's start and end and each movement of a build's tokens, with the time and the lanes in use |
| `<process>.log` | A plain process's output, both streams. Under `retry`, each later try's is put after the tries before, under a line `@ try <try> of <most> (the try before: <result>)`, since release 0.29.4. Under `--repeat`, each try's is `<process>.<try>.log` |
| `<process>.<n>.log` | The output of copy `n` of a Droverish process, its lines to Drover included |
| `artefacts/<unit>/try-<k>/` | A failed try's files that its process's `artefacts` names (job-file.md section 2), kept as the try ended. Since version 0.27 |

A process's name is put in a file's name with every character but letters, digits, `-`, `_` and
`.` made `_`. **Where two names differ only so, or only in case, the second to
start has `~2` after its name in the file's, the next `~3`;** `lanes.log` is Drover's own, so that a plain process named
`lanes` has `lanes~2.log`. A service's output is not here, but in Warden's (README.md).

**A failed try's files** (since version 0.27): where a unit's try ends in `fail` or `error`, a
unit ended at a limit included, the files of its temporary directory that a pattern of its
process's `artefacts` names are copied to `artefacts/<unit>/try-<k>/`, at their paths in the
directory. `<unit>` is its full name, made safe as a process's name is above; `<k>` is the `try`
of its `run` line, which counts on across `retry` and `--repeat` and never starts again at 1.
They are copied once Drover has read the unit's `done`, before the directory is removed, and
before any unit that follows it is given its `run` line, an `"after": "all"` unit included; for a
unit cut short, as Drover ends it, so what its process writes after that is not kept. At most
100 MB a try, by the order of their paths: what is past it is not copied, and a warning in
`result.json` says how many files and bytes. **At the start of a run, `artefacts/` in the folder
is removed,** as its logs are replaced. Every process has the folder's full path in
`DROVER_LOGS` (job-file.md section 7). Inside WSL nothing is kept, with a warning.

**A run refused before it begins writes no `result.json`:** a mistake in the job file or the
command line, or no Warden that could be started. Its exit code and its lines say why.

## 4. `result.json`

One JSON object, written once, as the run ends. **A release adds members and takes none away
and changes no member's meaning:** a reader ignores a member it does not know. There is no
version in the file, and none is needed. Times are seconds, rounded to milliseconds. A
member that has no value is `null`.

### The job

| Member | Meaning |
|---|---|
| `project`, `job` | As in the header |
| `params` | Each parameter's value for this run, as the command line set it or the header gave it |
| `width` | Lanes: alone, the width it ran at; under Warden, Warden's budget as last told, or N for `--width N` if that is less |
| `wall` | The run's wall time, without the time the machine slept |
| `cpu` | The CPU time of all its processes' trees; `null` where not measured (inside WSL for a user who is not root, off Windows and Linux) |
| `stopped` | Why the job ended before its end, as text (a limit, an interrupt, "stopped on request"); `null` if it did not |
| `counts` | An object: how many units ended `pass`, `fail`, `error` and `skip` |
| `errors` | What made the job at fault, as lines of text; any one makes the exit code 2 |
| `warnings` | What Drover warned of, as lines of text: they change no exit code. Since release 0.39.0 also of a unit that used far more processors than its lanes (below) |
| `not_started` | The processes that never started, each `{"process": name, "why": text}`: one whose `after` was not met, for one |
| `units` | Every unit of the job, below, in the processes' order and each process's own |

### A unit

| Member | Meaning |
|---|---|
| `name` | Its full name: the namespace, `/`, the name its process listed (job-file.md section 3) |
| `result` | `pass`, `fail`, `error` or `skip`; **`null` for a unit that was not run** |
| `why` | Why it was not run, when `result` is `null`: "not selected", what it waited on, why the job ended first. Beside the result of a failed try: why it was not run again. A unit not selected counts for nothing |
| `wall` | Its wall time, over all its tries |
| `tries` | How many times it was started: 0 for a unit never started, more than 1 with `retry` or `--repeat` |
| `flaky` | `true` for a unit that passed on a later try; under `--repeat`, for one whose tries both passed and failed or ended in `error` |
| `repeat` | Under `--repeat N`, for a unit the selection picked: `{"of": N, "pass": .., "fail": .., "error": .., "skip": ..}`, its tries by result. Else `null`. Since version 0.26 |
| `cpu` | Its CPU time over all its tries, or `null` where not measured (job-file.md section 7) |
| `peak_process`, `peak_tree` | For a plain process, the most memory it had committed, in bytes: its largest single process, and all its processes together (below). Else `null`. Since release 0.40.0 |
| `msg`, `at` | For a failure, what its process said in `done`: the message and where (droverish.md section 2). For a declared skip, `msg` is the reason |
| `cases` | The test cases its process reported in `done`, as it reported them; `[]` for none |
| `left` | The names of what it left in its temporary directory, which Drover removed, with a warning; `[]` for nothing |
| `artefacts` | The paths of its failed tries' files that were kept, relative to the log folder with `/`, in the order kept (section 3); `[]` for none. Since version 0.27 |
| `follows` | For a process that follows the lanes (job-file.md section 6c): `least`, `most`, `widest` (the most it held at once) and `spoke` (whether it ever said its width). Else `null` |
| `build` | For a ninja build (job-file.md section 6a): `edges` run, `of` how many ninja counted, `widest` the most at once. Else `null` |
| `out` | For a `fail` or an `error`, the last 4000 characters of its output; else `""`. The whole is in its log |
| `first_out` | Under `--repeat`, the last 4000 characters of the output of its first try that failed or ended in `error`; else `""`. Since version 0.26 |

**A unit that used far more processors than its lanes is warned of,** since release 0.39.0: one of
whose tries used 5 s of CPU time or more, and at least 1.5 times as much as the lanes it held for
as long as it ran. Its threads and all that it starts count, and so do the lanes a build was lent
and those of a `backstop`. There is one warning for each process, which says how many of its units
did so and names the one that went furthest beyond. Nothing else changes: the unit's result and the
exit code are as they were. Warden makes room for the lanes that are claimed and no more, so such a
unit slows every job beside it. Claim what it uses, by `width` for a plain process
(job-file.md section 2) or `w` for a listed unit (droverish.md section 3), or bound its threads and
what it starts. A process whose CPU time is not measured is not warned of, nor is what one does
before it has listed its units and between two of them.

**The peaks of a unit's memory are of what its processes committed,** since release 0.40.0: what
Windows had promised them, in memory or in the page file, which can be well above the memory in
use that the Task Manager shows. Windows keeps both for the process's whole tree, of processes that
have ended too, and Drover reads them as a try ends, so nothing is missed between two looks. Of
several tries each is the largest, and the two need not be of one moment or one try. They are
`null` for a unit that a process lists, since such a process's peaks belong to all the units it
ran; for one that was not run; and on Linux and inside WSL. No limit and no warning goes by them.

A plain process is one unit, named by the process alone. A selected unit whose `result` is
`null`, and a process in `not_started`, each make the exit code 1, as a `fail` does.

## 5. Warden and the job, when something goes wrong

- **No Warden listens:** a run starts one in the background; if that fails nothing is run, exit code
  3, and the run says why and then what the start did, a line for each step with the seconds since
  it began (since release 0.24.2), which the log of the Warden it started has too. A run that finds
  a Warden that is stopping waits until it has gone, and starts a new one. That wait counts toward
  the job's wait limit, exit code 4, and a `stop` on Drover's standard input ends it, exit code 5
  (since release 0.21.15); before that release nothing but an interrupt did.
- **Warden is silent, its pipe whole:** Drover asks it for a sign of life every 5 s. After 10 s
  without a word Drover says so in one line; the units that run go on, and nothing new starts. When
  Warden answers again Drover says that too. After 5 minutes the job is ended with exit code 3, as
  when Warden is lost. The wait limit does not count the time Warden was silent. Warden's first
  answer, before the job begins, is waited for in the same way, and a `stop` ends that wait (since
  release 0.21.15); before that release the run went on after 5 s without what Warden says of
  itself, and the job's folder was then not under Warden's root.
- **The job does not read what Warden sends it:** the other jobs are served as before. After 60 s
  `status` shows it as not reading; after 60 s more Warden closes its connection, and the job ends
  with exit code 3.
- **Drover hangs while it ends its job:** each step of the ending has 15 s. A step that takes longer
  has Drover's own watchdog print a line on standard error and end the process, with exit code 3 if
  Warden was lost, 4 at the wait limit, otherwise 2, and no result written. The job's folder is
  removed after the result is written; a removal of more than 60 s ends the process with the job's
  own exit code and leaves the folder.
- **Drover hangs while the job runs:** one that has sent Warden nothing for 60 s, its connection
  whole, is shown in `status`, and after 5 minutes (`silence` in Warden's settings; `null` for never)
  Warden ends its process with exit code 3. What the job started ends with it. **So is a Drover
  stopped in a debugger for that long, and one whose own output nobody reads.**
- **A fault inside Warden:** one that can be pinned on a job's message ends that job only, as one
  that lost its Warden. So does a message that cannot be read or says what Warden cannot use; a
  `hello` so made is answered `no`. A fault in what Warden only shows or records ends no job:
  Warden logs it and drops the monitors, which start afresh. A full disk under its log ends
  nothing. Any other ends
  Warden, and every job under it with exit code 3. Warden keeps a log.
- **Warden is stopped:** `warden --stop` lets the jobs under it finish and takes no new job, and the
  command waits until Warden has gone; `warden --abort` ends it at once, and every job under it
  with exit code 3.
- **The budget is changed** (`warden --reload`): every job is told, and Drover says so in one line.
  Nothing is started over the new budget, and a ninja build gets tokens up to it.
- **A unit that can never fit,** whose weight or least width is above the largest budget in force
  since the job began, is not run; one above a budget that was lowered while its job ran waits. The
  lanes that system load raises count only for a job that asks for the load itself. A unit wider than
  the lanes of a job run with `--width N` is not run either. **In a run alone** a unit wider than the width runs by itself,
  on fewer lanes than it was written for, and since release 0.36.0 a warning says so, for the first of each process.
