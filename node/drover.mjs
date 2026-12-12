// The process side of Droverish (spec/droverish.md), for Node.js.
//
// A test program that has its own table of tests adds a flag and, under it, calls:
//
//     import { serve } from '.../node/drover.mjs';
//     process.exitCode = await serve(names, run);
//
// `names` is the list of units: each a name, or an object with `name` and any attributes of
// spec/droverish.md section 3. `run(name, unit)` runs one unit, may be async, and says how it went:
//
//     return undefined or true     pass
//     return false                 fail
//     return 'skip'                or any of pass, fail, skip, error
//     return ['fail', 'why']       a result and a message
//     throw new Skip('why')        skip
//     throw an AssertionError      fail, with the message and the place
//     throw anything else          error, with the message and the place
//
// `unit` carries `name`, `attempt` (from 1), `temp` (the unit's temporary directory, or null) and
// `case(name, result, { wall, cpu, msg, at })` to report a test case inside the unit.
//
// serve() resolves to 0 when Drover closes standard input. Do not hand standard input to a child
// (`stdio: 'inherit'`): it carries the protocol. The default, a pipe, is fine.
//
// A tool whose width follows the lanes (spec/job-file.md section 6c: a plain process with
// `"follows": true` beside its `width`) calls follow() instead:
//
//     import { follow } from '.../node/drover.mjs';
//     const lanes = follow({ width: (n) => pool.resize(n) });
//     pool.resize(lanes.width);            // the first width, from DROVER_WIDTH
//     pool.onChange(() => lanes.held(pool.busy));
//
// No dependencies. Node.js 18 or later.

import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { basename } from 'node:path';

export const PREFIX = '@drover ';
// The version of the specification this module was written for (spec/README.md, "Versions").
export const SPEC = '0.3';
// The version that added follow(): the lines `width` and `held`.
export const FOLLOWS = '0.9';
export const RESULTS = ['pass', 'fail', 'skip', 'error'];
const CHUNK = 200;
const HERE = fileURLToPath(import.meta.url);

export class Skip extends Error {}

class Unit {
  constructor(name, attempt, temp, results) {
    this.results = results && typeof results === 'object' ? results : {};
    this.name = name;
    this.attempt = attempt;
    this.temp = temp;
    this.cases = [];
    this.emit = null;
    this.told = null;
  }

  // Say how far the unit is: `done` work items, out of `of` if the total is known. At most a few
  // lines a second are sent, and always the first and the one where `done` reaches `of`.
  progress(done, of, text) {
    const now = Date.now();
    const last = of !== undefined && done >= of;
    if (!this.emit || (this.told !== null && !last && now - this.told < 250)) return;
    this.told = now;
    const msg = { progress: this.name, n: done };
    if (of !== undefined) msg.of = of;
    if (text !== undefined) msg.text = String(text);
    this.emit(msg);
  }

  case(name, result = 'pass', { wall, cpu, msg, at } = {}) {
    if (!RESULTS.includes(result)) throw new RangeError(`case result must be one of ${RESULTS.join(', ')}`);
    const c = { name: String(name), result };
    if (wall !== undefined) c.wall = Number(wall);
    if (cpu !== undefined) c.cpu = Number(cpu);
    if (msg !== undefined) c.msg = String(msg);
    if (at !== undefined) c.at = String(at);
    this.cases.push(c);
  }
}

function normalise(units) {
  const out = [];
  const names = new Set();
  for (let u of units) {
    u = typeof u === 'string' ? { name: u } : { ...u };
    if (typeof u.name !== 'string' || !u.name) throw new TypeError(`a unit needs a name: ${JSON.stringify(u)}`);
    if (names.has(u.name)) throw new Error(`unit listed twice: ${u.name}`);
    names.add(u.name);
    out.push(u);
  }
  return [out, names];
}

// The first place in a stack that is not this file or Node.js itself, as file:line.
function place(err) {
  for (const line of String(err?.stack ?? '').split('\n').slice(1)) {
    const m = /\(?((?:file:\/\/\/?|[A-Za-z]:[\\/]|\/)[^()]*?):(\d+):\d+\)?\s*$/.exec(line);
    if (!m) continue;
    let file = m[1];
    try { if (file.startsWith('file:')) file = fileURLToPath(file); } catch { /* keep it */ }
    if (file === HERE) continue;
    return `${basename(file)}:${m[2]}`;
  }
  return undefined;
}

async function call(run, unit) {
  let r;
  try {
    r = await run(unit.name, unit);
  } catch (e) {
    if (e instanceof Skip) return ['skip', e.message || undefined, undefined];
    if (e?.code === 'ERR_ASSERTION' || e?.name === 'AssertionError') {
      return ['fail', e.message || 'assertion failed', place(e)];
    }
    const text = e instanceof Error ? `${e.name}: ${e.message}` : `thrown: ${String(e)}`;
    return ['error', text, place(e)];
  }
  let msg;
  if (Array.isArray(r) && r.length === 2) [r, msg] = r;
  if (r === undefined || r === null || r === true) return ['pass', msg, undefined];
  if (r === false) return ['fail', msg, undefined];
  if (RESULTS.includes(r)) return [r, msg, undefined];
  return ['error', `the unit returned ${JSON.stringify(r)}, which is not a result`, undefined];
}

// Escape everything outside ASCII, so the line survives any console encoding.
const ascii = (s) => s.replace(/[\u0080-￿]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`);

export async function serve(units, run, { input = process.stdin, output = process.stdout } = {}) {
  const [list, names] = normalise(units);

  // Know whether the last thing printed ended its line: a protocol line must begin one.
  let midline = false;
  const write = output.write;
  const tracked = output === process.stdout;
  if (tracked) {
    output.write = function (chunk, ...rest) {
      const s = typeof chunk === 'string' ? chunk : Buffer.from(chunk).toString('latin1');
      if (s.length) midline = !s.endsWith('\n');
      return write.call(this, chunk, ...rest);
    };
  }
  // After the list every protocol line is sent with a line end before it: a child may have printed
  // without ending its line, which this process cannot see. The receiver drops the empty line.
  let apart = false;
  const emit = (obj) => {
    write.call(output, (midline || apart ? '\n' : '') + PREFIX + ascii(JSON.stringify(obj)) + '\n');
    midline = false;
  };

  try {
    for (let i = 0; i < list.length; i += CHUNK) emit({ units: list.slice(i, i + CHUNK) });
    emit({ listed: true, v: SPEC });
    apart = true;
    const lines = createInterface({ input, crlfDelay: Infinity });
    for await (const line of lines) {
      if (!line.startsWith(PREFIX)) continue;
      let msg;
      try { msg = JSON.parse(line.slice(PREFIX.length)); } catch { continue; }
      const name = msg?.run;
      if (typeof name !== 'string') continue;
      if (!names.has(name)) {
        emit({ done: name, result: 'error', msg: 'not a unit of this process' });
        continue;
      }
      const unit = new Unit(name, msg.try ?? 1, msg.temp ?? null, msg.results);
      unit.emit = emit;
      const [result, text, at] = await call(run, unit);
      const done = { done: name, result };
      // An Error as the message is its text, not `{}` (review of 0.17.2, SP-5).
      if (text !== undefined) done.msg = typeof text === 'string' ? text : String(text);
      if (at !== undefined) done.at = at;
      if (unit.cases.length) done.cases = unit.cases;
      try {
        emit(done);          // JSON.stringify throws on a BigInt before anything is written
      } catch (e) {
        emit({ done: name, result: 'error', msg: `its result could not be reported: ${e}` });
      }
    }
  } finally {
    if (tracked) output.write = write;
  }
  return 0;
}

// The process side of a width that follows the lanes (spec/job-file.md section 6c).
//
// `width(n)` is called with each width Drover tells; the answer to Drover is sent before it.
// Returns `{ width, held(n), stop() }`:
//
//     width     the width in force: the first one, from DROVER_WIDTH, until Drover tells another
//     held(n)   say how many lanes the tool has given to its work. Call it whenever that changes;
//               a line is sent only when the number differs from the last one said
//     stop()    stop reading standard input. It is not closed
//
// The rules are the tool's to keep: take a lane only within `width`, and after a narrower width
// start nothing new until `held` is within it. A `held` above the width that is also above the
// one said before ends the process, as a fault of the job.
//
// Outside Drover (no DROVER_WIDTH and no `first`) nothing is read or written: `width` is null,
// and held() does nothing. Standard input is not kept open by this: the process exits when its
// own work is over.
export function follow({ width, first, input = process.stdin, output = process.stdout } = {}) {
  const start = first ?? (/^[1-9]\d*$/.test(process.env.DROVER_WIDTH ?? '') ? Number(process.env.DROVER_WIDTH) : null);
  if (start === null) return { width: null, held() {}, stop() {} };
  const state = { width: start, held: 0, said: null };
  // A line end first: a child may have printed without ending its line. The receiver drops the
  // empty line. One write, so that nothing of the tool's own output can come between.
  const say = () => {
    state.said = state.held;
    output.write(`\n${PREFIX}${ascii(JSON.stringify({ held: state.held, width: state.width }))}\n`);
  };
  say();
  const lines = createInterface({ input, crlfDelay: Infinity });
  lines.on('line', (line) => {
    if (!line.startsWith(PREFIX)) return;
    let msg;
    try { msg = JSON.parse(line.slice(PREFIX.length)); } catch { return; }
    const n = msg?.width;
    if (!Number.isInteger(n) || n < 1) return;
    state.width = n;
    say();                                 // the answer, at once, before the tool hears of it
    width?.(n);
  });
  input.unref?.();                         // reading must not keep the process alive
  return {
    get width() { return state.width; },
    held(n) {
      if (!Number.isInteger(n) || n < 0) throw new RangeError('held(n) takes a whole number, 0 or more');
      state.held = n;
      if (n !== state.said) say();
    },
    stop() { lines.close(); },
  };
}
