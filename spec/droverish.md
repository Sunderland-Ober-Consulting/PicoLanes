# Droverish: the process interface

**Version 0.41.** See [README.md](README.md) for status, for what works, and for open points.

This is what a process does to take part in a job as more than one unit. A process that does not
speak it is a plain process and needs none of this ([job-file.md](job-file.md), section 2).

## 1. The exchange

1. Drover starts the process, with the command the job file gives.
2. The process prints the list of its units on standard output.
3. Drover writes the name of a unit on the process's standard input.
4. The process runs that unit and reports it done on standard output.
5. Steps 3 and 4 repeat until Drover closes the process's standard input. The process then exits.

Drover may start several copies of the process. Each prints the same list, and Drover gives each
unit to one of them.

## 2. The lines

A protocol line is the prefix `@drover `, then one JSON object, then a newline. It is UTF-8.

**Every other line the process or its children print is ordinary output.** Drover takes it as the
log of the unit then running. A stray print cannot upset the exchange.

From the process:

```
@drover {"units":[{"name":"lasterror"},{"name":"afd_self","needs":["afd"],"sensitive":true,"wall":120}]}
@drover {"listed":true,"v":"0.1"}
@drover {"done":"lasterror","result":"pass","cases":[{"name":"per thread","result":"pass","wall":0.02}]}
@drover {"done":"afd_self","result":"fail","msg":"poll took 3.2 s","at":"afdtest.py:812"}
```

To the process:

```
@drover {"run":"lasterror","try":1,"temp":"C:/.../J-0042/u17"}
```

| Line | Direction | Meaning |
|---|---|---|
| `units` | from the process | Some of its units. It may be sent several times |
| `listed` | from the process | The list is complete. `v` is the version of this specification the process speaks, a string; it is required (README.md, "Versions") |
| `width`, `held` | to and from a plain process | Not Droverish proper: the two lines of a plain process whose width follows the lanes (job-file.md section 6c). A process that speaks Droverish neither gets the one nor sends the other |
| `ready` | from the process | **Reserved, not to be used.** Kept for a tool that hands out its own work in its own order, such as vitest. Its rules are not written; everything listed is ready |
| `run` | to the process | Run this unit now. `try` counts the attempts from 1. `temp` is the unit's temporary directory, a fresh one for each try, which Drover removes once it has read the unit's `done`: the unit may look at it before it says `done`. Of a failed try, the files its process's `artefacts` names are kept (job-file.md section 2). `results`, for a unit that follows others, holds their results by name |
| `done` | from the process | The unit named has ended: `result`, and for a failure `msg` and `at`; `cases` if it has test cases; `out` and `cpu` as section 4a says |
| `progress` | from the process | How far the unit named is: `n` work items done, out of `of` (section 4c). It may carry `cpu`, the CPU seconds the unit has used so far (section 4a) |
| `log` | from the process | Output of the unit named, in `text`, sent while the unit runs (section 4a) |
| `ports` | from the process, and back | How many TCP ports it asks for, and the answer: those it has (section 4d). Since version 0.41 |

- **A line's kind is the one of these keys it holds:** `units`, `listed`, `run`, `done`, `progress`,
  `log`, `ports`. No line holds two of them, and no key means two things.
- **Each protocol line is written whole, in one write, and flushed at once.** A process that writes
  from several threads writes its protocol lines one at a time. A line left in a buffer looks to
  Drover like a unit that hangs.
- Names in `run` and `done` are the names the process listed, with no namespace. The namespace
  belongs to the job file.
- `result` is `pass`, `fail`, `skip` or `error`. A limit Drover enforces is Drover's to report. A
  time limit the process keeps for itself is an ordinary `fail` with its `msg`; a process that
  wants its own to act first, to take a dump for instance, lists the unit's `wall` a little above
  it.
- A case has a `name` and a `result`, and may have `wall` and `cpu` times in seconds, `msg` and
  `at`. A case with no `wall` has no time in the account.
- A receiver ignores fields it does not know.
- **A line that breaks these rules** is reported. In a `units` or `done` line it is an error of
  the job (exit code 2). A `log` line with no `text` or for a unit that is not running, a
  `progress` line whose `n`, `of` or `cpu` is not a number, 0 or more, a `ports` line that section 4d
  does not allow, a line of no kind named here, and a `units` or `listed` line after `listed` decide no result: a run warns of each,
  once for each process and kind, and takes nothing from it. `try` reports each of them
  (section 6).
- A process given a name it did not list answers `done` for that name with the result `error`.
- A protocol line must begin a line; otherwise it is taken as ordinary output and lost. A child
  may print without ending its line where the process cannot see it, so after `listed` a process
  may send a line end before any protocol line, and our modules always do. **The receiver drops
  an empty line that comes directly before a protocol line.**
- Standard error is ordinary output too. Protocol lines go to standard output only. What a
  process wrote to standard error before a `done` is read before that `done` is taken in, so it
  belongs to the unit (Drover waits up to a second for it); a line of standard error that does not
  end is taken with the next line end, or at the pipe's end.
- Ordinary output is read as UTF-8, whatever the console's code page; a byte that is not UTF-8 is
  shown as a replacement character.

## 3. What a unit says about itself

Only `name` is required.

| Attribute | Default | Meaning |
|---|---|---|
| `name` | | Unique within the process's list, stable from run to run. Any text without control characters: spaces, colons and slashes are fine |
| `runs` | 1 | **Reserved, not to be used.** How many times it is to run, for hunting a flaky test |
| `cpu`, `wall` | What the job has left | Its CPU-time and wall-time limits, in seconds |
| `w` | 1 | Lanes it occupies: a whole number, 1 or more |
| `backstop` | 0 | Since version 0.23. Lanes it claims beside `w` and leaves idle, so that less runs beside it (job-file.md section 6e): a whole number, 0 or more |
| `needs` | none | Named resources, each exclusive or shared |
| `expect` | From history | Expected seconds, used until history exists |
| `after` | none | Units of its own namespace it must follow (section 4b): a list, or `"all"`. An entry is a name, which must have passed, or `{"name": "x", "ended": true}`, which need only have ended |
| `retry` | 0 | How many more times it is run after a `fail` or an `error`: a whole number. The `run` line's `try` counts the attempts. A unit ended at a limit is not run again |
| `sensitive` | no | Timing-sensitive. **Not yet acted on for priority:** a unit runs at its process's priority; under Warden no lanes over the budget are lent while it runs |
| `priority` | Its process's | Since version 0.17. `batch` or `timing` (job-file.md section 6f) |
| `fresh` | no | **Reserved, not to be used.** It needs a copy of the process to itself, started for it and closed after |
| `exclusive` | no | It gets its copy to itself while it runs, for a process with several slots |
| `group` | none | **Reserved, not to be used.** Units of one group are kept on one copy where possible |
| `measure` | no | **Reserved, not to be used.** A performance measurement |
| `skip` | no | A declared skip: a string, its reason. The unit is not run and its result is `skip` |

A unit with all defaults runs once, on one lane, with no named resources, limited only by what the
job has left.

A reserved attribute or line has a name and no rules yet, as `judge` and `cases` have in the job
file. A process does not send one, and a receiver that meets one ignores it.

**What following means.** The same in a unit's `after` and in a process's (job-file.md section 4):

- **Passed** means the result is `pass` or `skip`. A unit that was not selected for this run counts
  as passed.
- A unit whose `after` names one that did not pass is **not run**. It has no result; the summary
  and the record say what it waited on.
- A name in a unit's `after` that no process of its namespace listed is a mistake, and the unit is
  not run. That is judged once every process of the namespace has said `listed`: until then the
  unit waits, as the name may come in a later line of a list.
- A unit that passed after a `retry` has passed. The record marks it flaky.

## 4. Rules for the process

- **List before anything else,** and do no test work while listing. Loading what the units will
  need is fine: an idle copy uses no lane.
- **A list made from what a process it follows makes** (a test binary's own list, after the
  build) is had in a run, after that process. `drover run --list` runs nothing, so it cannot
  have such a list: before a build the process does not list, and `--list` says that it does
  not run what the process follows; after an old build the list is the old one (running.md
  section 1).
- **Run only what is named,** one unit at a time, in the order the names arrive. That order is
  Drover's and may differ from run to run and from copy to copy.
- **A process may run several units at once** if its list says so (section 4a).
- **Report every unit named,** with exactly one `done`.
- **Exit when standard input closes,** with exit code 0 whatever the units' results were. A process
  may also exit by itself after a `done`, with exit code 0; Drover starts another copy if units
  remain. Any other code, with no unit in flight, is an error, and the run is BROKEN.
- **Standard input closes while units run only when Drover ends the process,** which it does
  so only for a process whose job file gives it `leave` (job-file.md section 6h, since version
  0.19); any other is ended at once. Such a process ends its running units as soon as it can,
  undoes what it must, and exits within that time. What it reports after the close is not taken.
- **Do not let a child read standard input.** It carries the protocol. The one exception is a
  program that starts a copy of itself to do the serving, on another desktop for instance: that
  copy gets standard input, and the first one then leaves it alone.
- **Keep units small but not tiny.** A unit should run for at least two Windows clock ticks, about
  31 ms; list smaller cases together as one unit and report each as a case. A unit over about 30 s is
  worth splitting.
- **Print the list the same way every time.** Names are the key to the history: the same name is the same work, in every
  run, and other work has another name (job-file.md section 1a).

## 4a. Several units at once

A process that can run several units at once says how many, with `slots` in a `units` line:

```
@drover {"units":[{"name":"a"},{"name":"b"}],"slots":10}
```

- `slots` is a ceiling, not a claim. Drover names a unit only when Warden allows that unit, so the
  number running in the process follows the lanes on offer, from none up to `slots`. A process
  with units waiting and none running uses no lane.
- Drover sends a `run` line while others are still running. The process starts each at once and
  reports each with its own `done`, in whatever order they end.
- A unit with `exclusive`, or of priority `timing` (its own or its process's, job-file.md section
  6f), is named only when nothing else runs in the process, and nothing else is named until it is
  done. `python -m drover try` does the same, the process's priority known with `--job`, since
  release 0.29.4.
- **Output.** The process has one standard output, so an ordinary line no longer says whose it is.
  The process hands each unit's output over in one of two ways, or both:
  - in the `done` line, as `out`: the unit's whole output, one string;
  - as `log` lines while the unit runs: `{"log":"a","text":"..."}`, where `text` is one or more
    whole lines.

  An ordinary line printed while several units run is kept as the process's output and belongs to
  no unit. A process without `slots` may use `out` and `log` too.
- **CPU time.** Drover cannot tell the units of one process apart by CPU time. The process reports
  each unit's CPU seconds as `cpu` in `done`, its children's included, where it can measure them.
- **CPU time while a unit runs.** A unit that runs away never sends `done`, so
  the process also says how much CPU time each running unit has used so far, about once a second:

  ```
  @drover {"progress":"a","cpu":12.5}
  ```

  - `cpu` is in seconds, counted from the unit's `run` line, and does not go down. Such a line
    may leave `n` out; it then says nothing about how far the unit is.
  - Drover applies the unit's `cpu` limit to the latest figure, and to the one in `done`.
  - A process that says `"v": "0.4"` and has `slots` above 1 sends these lines. Our Python module
    sends them by itself, with the CPU time of the unit's thread; that leaves out any other
    thread the unit starts. It adds, on Windows and inside WSL for a user who is root, the CPU time of the
    children a unit starts with `unit.popen(...)`, and of what those start; with
    `serve(..., children=True)` also of every child started through Python's `subprocess` on
    the unit's thread. A child started another way is left out. A unit that measures its work itself
    keeps the figure (`unit.cpu`), and that is sent instead. Our Node.js module (since release 0.18.4) cannot measure a unit, whose async work
    shares one thread with the others: it sends the figure the unit gives in `unit.cpu`, and
    nothing for a unit that gives none.
  - For a process with `slots` that says an earlier version, the `cpu` limits of its units are
    not enforced, and Drover says so. Nothing tells Drover that a process which says 0.4 is in
    fact silent; its runaway unit is left to its wall limit and to the job's limits.
  - A process that runs one unit at a time need not send them: Drover measures it from outside.
- **Limits.** A unit that reaches a limit costs the process, and with it every unit then running.
  Drover runs those again on a fresh copy; they are not counted as failed. Output sent in `done`
  is lost for all of them; output sent as `log` lines is not.

## 4b. A last unit

Work that belongs after the other units of its namespace, such as a record of what passed or a
summary, is a unit too. It is listed with `"after": "all"`:

```
@drover {"units":[{"name":"a"},{"name":"b"},{"name":"record","after":"all"}]}
@drover {"run":"record","try":1,"temp":"...","results":{"a":"pass","b":"fail"}}
```

- It follows every unit of its namespace that does not itself say `"all"`, whichever process of
  the namespace listed it, and it runs whatever their results were. Several such units do not
  wait for each other. Up to release 0.26.2 this text said "every unit of the process's list",
  where Drover followed the namespace, as it does in every release a project pins.
- Its `run` line carries `results`: the result of each unit it follows that ran in this job. A
  unit that was not run, because it was not selected or was a declared skip, is not there. A unit
  Drover ended at a limit is there as `error`.
- The process may keep fuller results in memory and use those. `results` is what it can rely on
  when its copy was started afresh after the others ran.
- Any unit that follows others by name gets their results the same way.

There is no step after standard input closes. A process that has closing work makes it a last unit.

## 4c. Progress inside a unit

A unit that cannot be made small may say how far it is:

```
@drover {"progress":"scenarios","n":0,"of":17}
@drover {"progress":"scenarios","n":5,"of":17,"text":"tour-open-file"}
```

- `n` counts work items finished. `of` is their total; it may be left out, and it may change
  as the unit learns more. `text` says what the unit is on now.
- The first line, usually with `n` at 0, is how a unit announces its total.
- It is advice for the person watching, never a result and never a limit. A unit that says 17 of
  17 and then fails has failed; a unit that says nothing is fine; a unit that stops saying
  anything is not thereby hung.
- Drover keeps the latest line only. A few lines a second are plenty.
- A new attempt starts again from nothing.
- This is no reason for long units. A unit over about 30 s is still worth splitting (section 4).

## 4d. Ports asked for while it runs

A process may ask for TCP ports on 127.0.0.1 whenever it needs them, as many as it needs (since version
0.41). It is for a program that starts servers as it goes, several ports for each; a process that wants
one port for its whole run has it with no asking by `"port": true` (job-file.md section 6g).

```
@drover {"ports":6,"id":"c1","unit":"build a"}
@drover {"ports":[7712,7713,7714,7715,7716,7717],"id":"c1"}
@drover {"ports":null,"id":"c1","why":"6 port(s) were asked for, and fewer are free in 7700-7999"}
```

- **The first line is the process's. Drover answers on its standard input** with one of the other two.
  `ports` is a whole number from 1 to 1000. `id`, a string or a whole number, comes back as it was sent,
  and tells the answers of several requests apart: an answer may come between `run` lines, and after
  that of a later request. So a process that waits for one goes on reading its standard input.
- **All or none,** and at once: nothing waits for a port to come free. They need not be consecutive.
- **With `unit`, a unit that runs in the process, they are its own until its `done`.** Without it, they
  are the process's until it has ended, and so are a unit's that Drover cuts short.
- **No two processes under one Warden have the same port at once,** whichever job they are of, and none is
  one that a `"port": true` has given. As there, a port is free when it is given, and nothing keeps a program
  outside PicoLanes from taking it first. A run alone picks them by itself, and knows nothing of other
  runs.
- **`null` has a `why`:** too few are free, the line is not as this section says, the unit does not run
  there, the process is inside WSL, or Warden is older than release 0.41.0.
- **An older Drover does not answer.** It warns of a line it does not know. A process therefore looks at
  `DROVER_SPEC` before it asks (README.md, "Versions"). Our modules do, and have a call for it: `unit.ports(n)`
  raises, or in Node.js rejects with, `NoPorts` where there are none.

## 5. What Drover does

- It starts a copy, and each unit, only when Warden allows it.
- It measures each unit's wall and CPU time itself, from the copy's process tree: for a copy that
  runs one unit at a time, the unit's CPU time is what the whole tree used between `run` and
  `done`, children included, whatever the process says in `done`. For a copy that runs several
  units at once it measures wall time, and takes CPU time from the process (section 4a).
  **Inside WSL** it does so for a user who is root (job-file.md section 5); for another it measures
  no CPU time, records what `done` says, and enforces no `cpu` limit. Windows counts CPU time
  in clock ticks of 15.6 ms for each thread, and Linux reads it every half second, so a
  figure below about half a second says little.
- **It enforces the limits.** A unit that reaches its limit is final: its result is `error`, with
  a message naming the limit, and it is not run again whatever its `retry`. Its copy is ended,
  given its process's `leave` first (job-file.md section 6h). The other units then running in
  that copy are run again and this attempt of theirs is not counted.
  **A unit that ends having used more CPU time than its `cpu` limit is `error` too,** though
  Drover had not yet seen it pass the limit: the result depends on the time used, not on when
  Drover looked.
- **A copy that dies with one unit running** gives that unit `error`; `retry` applies. With several
  running Drover cannot tell which one did it, so all are run again; a unit that has been running
  in two copies that died is `error`.
- **A copy that exits with code 0 has left by itself** (section 4). A unit Drover named to it as
  it left never ran: it is run again in a fresh copy, and that attempt is not counted. A unit this
  happens to twice is `error`. The copy has 10 s to exit once it has closed its standard input,
  and the fresh one starts after that; up to release 0.21.10 it had 2 s, and the unit was `error`
  if it took longer.
- Drover starts a fresh copy for the units that remain.
- A result is always one of the four of section 2. `results` in a `run` line carries nothing else.
- It gives a copy's next unit to that same copy when it can.
- It never runs one unit twice at the same moment in one job, whatever `runs` or a repeat asks
  for. A unit may write to a path of its own that is fixed.
- **A copy that exits before `listed`,** or has not said it within 120 s, fails the job. If it is
  the process's first, none of the process's units run, and Drover does not try a second copy. If
  it was started beside copies that have listed, those go on and run the units, and no further
  copy is started beside them. If no copy is left and units remain, Drover starts one; if that
  one fails so too, the units that remain are not run. From release 0.21.2 to 0.21.11 any such
  copy ended its process, with the copies that had listed. A unit that another running process
  of the namespace has listed too, or lists yet, is run by that one; up to release 0.21.12 it
  was not run if the process that failed had listed it first.

## 6. Adding the interface to an existing program

A program that has its own table of tests needs a flag, for example `--drover`, under which it:

1. prints its table as `units` lines and then `listed`;
2. reads `run` lines from standard input until it closes;
3. runs the named test and prints `done` with its result.

Without the flag the program is unchanged. For a Python program the three steps are
`drover.process.serve` in this repository's `python` folder ([../python/README.md](../python/README.md)),
and `python -m drover try` there runs the program over the pipe and checks every line it prints.
