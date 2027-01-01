# The `drover` module for Node.js

The process side of Droverish, for a Node.js program that wants to list its units and run the ones
Drover names. No dependencies; Node.js 18 or later; tested under 24 on Windows.

Drover itself, and the checker, are Python: see [../python/](../python/README.md). This module is
only what a program needs in order to take part. The contract is
[../spec/droverish.md](../spec/droverish.md).

```js
import { serve, Skip } from '../modules/PicoLanes/node/drover.mjs';

if (process.argv.includes('--drover')) {
  process.exitCode = await serve(Object.keys(TESTS), (name, unit) => TESTS[name](unit));
}
```

- A unit in the list is a name, or an object with `name` and attributes such as `needs` or `wall`.
- `run(name, unit)` may be async. It returns nothing or `true` to pass and `false` to fail. It may
  return a result (`'skip'`) or `[result, message]`, throw `Skip`, or throw anything else: an
  assertion error is a failure, any other error an `error`, both with the message and the place.
- `unit.temp` is the unit's temporary directory; `unit.case(name, result, { wall })` reports a test
  case inside the unit.
- A unit listed with `after: 'all'` runs last, whatever the others' results, and finds them in
  `unit.results`, an object of name to result.
- A unit that needs TCP ports asks with `await unit.ports(n)`, which gives an array of `n`, its own until it is
  done or, with `{ keep: true }`, the process's until it ends; it rejects with a `NoPorts` that says why
  there are none ([../spec/droverish.md](../spec/droverish.md) section 4d).
- A unit that cannot be made small says how far it is with `unit.progress(done, of, text)`. Call
  it as often as is handy: at most a few lines a second are sent.
- Do not start a child with `stdio: 'inherit'`: standard input carries the protocol. The default,
  a pipe, gives the child an empty one.
- Set `process.exitCode` from the result; do not call `process.exit()`, which can cut off output
  still on its way.
- Drover sets `DROVER_SPEC` in every process it starts, to the version of the specification it
  speaks; a process started otherwise has none. A program may tell by it that it runs under
  Drover, though a `--drover` flag says so more plainly.

## Several units at once

Since release 0.18.4 (droverish.md section 4a). A program whose units are mostly waiting, on a
child process or a window, runs several in its one process:

```js
process.exitCode = await serve(names, run, { slots: 6 });
```

- `slots` is a ceiling: Drover names a unit only when its lanes are free, so from none up to
  `slots` run at once. Each unit named is started at once, and each is reported with its own
  `done` as it ends. A unit listed with `exclusive` is named only when nothing else runs.
- **A unit's output is its own.** What the unit's own async code prints, with `console.log` or on
  `process.stdout` or `process.stderr`, is sent to Drover at once as that unit's `log` lines; so
  is `unit.log(text)`, the way for output that does not come from the unit's own code. Its async
  context says whose it is (`AsyncLocalStorage`): what a callback the unit set up prints is the
  unit's, and what something set up outside any unit prints, such as a timer started before
  `serve`, stays the process's output. A line with no end is sent with one when the unit ends.
- **A unit's CPU time** is the unit's to give, as `unit.cpu`: a number of seconds, or a function
  that returns one. It is read about once a second while the unit runs and sent to Drover, which
  applies the unit's `cpu` limit to it, and once more in `done`; a figure lower than the last one
  sent is not sent. The module cannot measure it: the units share one thread. A unit that gives
  none sends none, and its `cpu` limit then holds only through its wall limit and the job's.
- `unit.progress(done, of, text)` works as with one unit at a time, for each unit apart.
- **When standard input closes,** `serve` waits for the units still running and then resolves.
  Work after the last unit, such as putting back what the run changed, goes after `await serve`.
- **Standard input closes while units run only when Drover ends the process,** which it does
  for a process whose job file gives it `leave` (job-file.md section 6h, version 0.19): the
  seconds it has before its tree is ended. Each running unit's `unit.signal`, an AbortSignal,
  is then aborted; a unit that heeds it stops at once, so that the work after `await serve`
  runs in that time. This holds with slots and without.
- Without `slots` the module runs one unit at a time, as before, and `unit.log` prints its text.

## A width that follows the lanes

A tool that is one plain process and can change its width while it runs (job-file.md section
6c: `"width": [least, most]` and `"follows": true`) calls `follow()`. Since release
0.9.0, version 0.9.

```js
import { follow } from '../modules/PicoLanes/node/drover.mjs';

const lanes = follow({ width: (n) => pool.resize(n) });   // called with each width Drover tells
pool.resize(lanes.width ?? defaultWidth);                 // the first width, from DROVER_WIDTH
pool.onChange(() => lanes.held(pool.busy));               // say what is held whenever it changes
```

- `follow()` says the first `held` itself, answers every `width` line before it calls `width(n)`,
  and writes each line whole, with a line end before it.
- `lanes.held(n)` is the number of lanes the tool has given to its work, counted from the moment
  it gives them. A line is sent only when the number changes.
- The rules are the tool's to keep: take a lane only within `lanes.width`, and after a narrower
  width start nothing new until what it holds is within it. Saying a `held` above the width that
  is also above the one said before ends the process, as a fault of the job.
- Standard input is read and never closed, and reading it does not keep the process alive.
  Whatever starts the tool must hand it Drover's standard input and standard output.
- Outside Drover (no `DROVER_WIDTH`) nothing is read or written, and `lanes.width` is `null`.

To check a program that uses it:

```
python -m drover try -- node mytests.mjs --drover
```

Its own tests: `bin\tests.cmd --node` from the repository's root, a job of its own (`node.job.json`). The Python package's tests also run this module's
fixture under the checker, so the two sides are tested against each other.

`SPEC`, exported by the module, is the version of the specification it speaks; `serve` puts it in
the `listed` line by itself. The rules are in [../spec/README.md](../spec/README.md).
