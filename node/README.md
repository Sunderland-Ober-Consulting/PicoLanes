# The `drover` module for Node.js

The process side of Droverish, for a Node.js program that wants to list its units and run the ones
Drover names. No dependencies; Node.js 18 or later; tested under 24 on Windows.

Drover itself, and the checker, are Python: see [../python/](../python/README.md). This module is
only what a program needs in order to take part. The contract is
[../spec/droverish.md](../spec/droverish.md).

```js
import { serve, Skip } from '../vendor/lanes/node/drover.mjs';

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
- A unit that cannot be made small says how far it is with `unit.progress(done, of, text)`. Call
  it as often as is handy: at most a few lines a second are sent.
- Do not start a child with `stdio: 'inherit'`: standard input carries the protocol. The default,
  a pipe, gives the child an empty one.
- Set `process.exitCode` from the result; do not call `process.exit()`, which can cut off output
  still on its way.

This module runs one unit at a time. Several at once (`slots`, droverish.md section 4a) exist only
in the Python module so far.

To check a program that uses it:

```
python -m drover try -- node mytests.mjs --drover
```

Its own tests, from this folder: `npm test`. The Python package's tests also run this module's
fixture under the checker, so the two sides are tested against each other.

`SPEC`, exported by the module, is the version of the specification it speaks; `serve` puts it in
the `listed` line by itself. The rules are in [../spec/README.md](../spec/README.md).
