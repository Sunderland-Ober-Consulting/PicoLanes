# A width that follows the lanes, for a process that is not ninja

**Proposed, not built.** A draft of 2026-12-04 for version 0.9 of the specification. The owner
chose the shape ("Following width"), the channel ("Lines") and what becomes of a breach ("Ended
as a fault"); `owner-decisions.md` has the three entries. Everything else here is the session's
and stands only when the owner has read it. Nothing in `spec/` or `python/` has changed for it.

## 1. What it is for

A plain process with a `width` has it chosen once, when it starts. vitest-project runs vitest that way
(`jobs/test.job.json`, `"width": [1, 8]`): a run that starts while one lane is free has one lane
to its end, however many come free. A ninja build does not have this trouble, because Drover is
its jobserver. This gives the same to any tool that can change its width while it runs.

## 2. The job file

One new field of a process, beside `width`:

| Field | Meaning |
|---|---|
| `follows` | `true`: the process's width follows the lanes while it runs (below). Only for a plain process that has a `width` and no `tool` |

```json
{ "name": "vitest", "plain": true, "width": [1, 8], "follows": true,
  "run": ["node", "scripts/args-entry.mjs", "vitest"] }
```

- A job file that uses it says `"version": "0.9"`.
- The process starts as one with a `width` does today: when `least` lanes are free, at a width
  from `least` to `most`, which it finds in `{n}` and in `DROVER_WIDTH`. That is its **first
  width**.
- The width stays between `least` and `most` for the whole run. The process holds `least` lanes
  from its start to its exit, whatever it says.
- The checker refuses `follows` without `width`, beside `tool`, and on a process that is not
  plain.

## 3. The lines

The framing is Droverish's: the prefix `@drover `, one JSON object, a newline. Every other line
is ordinary output, as for any plain process.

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
| `held` | from the process | The lanes the process is using now. `width` beside it is the width the process last read, its first width if it has read none |

**Rules for the process:**

1. **Say `held` once at the start,** naming the first width. Until it has, Drover does not
   change its width: a process that never speaks keeps its first width to its end, and the job
   gets a warning that says so. A tool that ignores the lines therefore runs as one with a fixed
   width does today.
2. **Answer every `width` line at once** with a `held` line that names that width, whether or
   not what it holds has changed.
3. **Say `held` again whenever what it holds changes.**
4. **Use a lane only within the width last read.** After a wider `width` it may take the new
   lanes at once. After a narrower one it starts nothing new until it is within the width, and
   lets what is running end: a long piece of work keeps its lane.
5. **A breach.** A `held` above the width the same line names is allowed only while the process
   narrows, so it must not be above the `held` of the line before. One that is, or a `held`
   line that names a width Drover never told, is a fault of the job: the process is ended, its
   unit's result is `error`, and the job's exit code is 2.
6. Standard input stays open while the process runs. Its closing means nothing and is no
   request to leave.

**Why `held` names the width.** The two directions cross. A process told `5`, then `3`, may
have taken its fifth lane before it read the `3`. Its line `{"held":5,"width":5}` is true and
no breach, and it does not free anything; only a line that names `3` answers the `3`.

## 4. What Drover does

- **Widening.** Drover asks Warden for a lane as it does for a ninja build's token, and tells
  the process the wider width when the lane is granted. The lane counts as the process's from
  that moment, used or not.
- **Narrowing.** When lanes are wanted elsewhere, by Warden's word or for the job's own units,
  Drover tells a narrower width. A lane is given back when a `held` line that names that width,
  or one told after it, shows the process within it. Lanes the process was told and is not
  using come back with its answer, at once.
- **Lanes that lie unused.** When Warden says lanes are wanted, Drover narrows the process to
  what it holds; otherwise the process keeps its width.
- **The lines are kept out of the log,** as every protocol line is.
- **With no Warden** (`--alone`) the same holds within the runner's own width.
- **A process started again** (a `retry` of its unit) starts at a first width chosen then.
- Limits, containment, the temporary directory and the measurement of CPU time are as for any
  plain process.

## 5. What Warden does

Nothing new is meant. The process is offered to Warden as a ninja build is: one unit of `least`
lanes, and each further lane a token (`dispatch.py`, the `token` offers; design-server 4.5).
So it shares the lanes as a build does, by the one order in `dispatch.py`. **To check when it is
built:** that no message changes, and so whether the running Warden needs a restart; and what a
Warden of release 0.8.0 says to a Drover that speaks 0.9.

## 6. What it does not do

- **It does not see a lane.** Drover believes what the process says. A process that uses more
  than it says is not caught; measuring the tree's CPU use against its width was put to the
  owner as an option and is not built.
- **It is not the vitest gate.** Warden sees one process that holds some lanes, not a file per
  unit. Results, CPU time and limits stay those of the whole process. The gate stays vitest-project's
  phase 405.
- **It does not settle the owner's rule for short units,** which is about units released one by
  one.
- **Inside WSL** the lines pass through `wsl.exe` as Droverish's do; that is to be tried, not
  assumed.
- **A wrapper has to pass the two streams through.** A batch file or a script that gives its
  tool another standard input loses the lines, and the process then keeps its first width.

## 7. What vitest-project would change (theirs, not checked)

Its allocator (`src/testing/jobs/server.ts`) has a fixed number of slots and a count of those
held. It would read `width` lines on vitest's standard input and make them the number of slots,
and write a `held` line when the count held changes. vitest's own `maxWorkers` is read once
(the review's finding Z7, not checked again), so it would be set to `most`, with the allocator
deciding how many forks run a file. Whether that fits is for the vitest-project session to say.

## 8. Open in this draft

- **The names** `follows`, `width` and `held`.
- **A helper in `node/drover.mjs`** and in the Python module, for a tool that would rather call
  a function than read lines. Not in this draft; vitest-project could say whether it wants one.
- **Whether a process may ask for less** than its width for a while (a `want`). Left out: the
  lanes it does not hold come back when they are wanted, which is what a ninja build has.
