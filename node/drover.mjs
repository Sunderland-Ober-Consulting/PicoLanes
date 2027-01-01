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
// `unit` carries `name`, `attempt` (from 1), `temp` (the unit's temporary directory, or null),
// `results` (for a unit that follows others), `case(name, result, { wall, cpu, msg, at })` to
// report a test case inside the unit, `progress(done, of, text)`, `log(text)`, and `cpu`, which
// the unit may set to its CPU seconds so far: a number, or a function that returns one.
//
// `await unit.ports(n)` asks Drover for `n` TCP ports on 127.0.0.1 and resolves to them, an array:
// no other process under the same Warden is given them until the unit is done or, with
// `{ keep: true }`, until the process has ended. It rejects with a NoPorts if there are not that
// many, or if Drover is older than version 0.41 of the specification (spec/droverish.md section 4d).
//
// serve() resolves to 0 when Drover closes standard input, once the units then running have
// ended. Do not hand standard input to a child (`stdio: 'inherit'`): it carries the protocol.
// The default, a pipe, is fine.
//
// Several units at once (spec/droverish.md section 4a): `serve(names, run, { slots: 6 })`. Each
// unit named is started at once and reported with its own `done`. What a unit's own async code
// prints, on the console or on standard output or error, is sent as that unit's `log` lines; so
// is `unit.log(text)`. What is printed outside any unit stays the process's. A unit's CPU time,
// if it sets `unit.cpu`, is sent about once a second, for its `cpu` limit.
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

import { AsyncLocalStorage } from 'node:async_hooks';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { basename } from 'node:path';

export const PREFIX = '@drover ';
// The version of the specification this module was written for (spec/README.md, "Versions").
// 0.4: a process with slots says each running unit's CPU time (droverish.md section 4a).
export const SPEC = '0.4';
const REPORT = 1000;       // milliseconds between the reports of a running unit's CPU time
// The version that added follow(): the lines `width` and `held`.
export const FOLLOWS = '0.9';
export const RESULTS = ['pass', 'fail', 'skip', 'error'];
const CHUNK = 200;
const HERE = fileURLToPath(import.meta.url);

export class Skip extends Error {}
// `unit.ports` has none to give: its message says why.
export class NoPorts extends Error {}

const given = (value) => value !== undefined && value !== null;

class Unit {
  constructor(name, attempt, temp, results) {
    this.results = results && typeof results === 'object' ? results : {};
    this.name = name;
    this.attempt = attempt;
    this.temp = temp;
    this.cases = [];
    this.cpu = undefined;    // CPU seconds so far, or a function that returns them: the unit's to set
    this.emit = null;
    this.told = null;
    this.logs = false;       // with slots: its output goes in `log` lines
    this.part = '';          // with slots: the end of its output that is no whole line yet
    this.control = new AbortController();
    this.asks = null;        // the requests for ports of its process
  }

  // `n` TCP ports on 127.0.0.1 that no other process under the same Warden is given until this unit
  // is done or, with `keep`, until the process has ended.
  async ports(n, { keep = false } = {}) {
    if (!this.asks) throw new NoPorts('the unit does not run under Drover');
    return this.asks.ask(n, keep ? undefined : this.name);
  }

  // Aborted when standard input closes while the unit runs: Drover is ending the process, and a
  // unit that heeds it stops early (spec/job-file.md section 6h, `leave`).
  get signal() { return this.control.signal; }

  leave() {
    if (!this.control.signal.aborted) this.control.abort(new Error('Drover is ending the process'));
  }

  // Add to the unit's output. With slots it is sent at once as a `log` line; otherwise it is the
  // process's ordinary output, which Drover takes as the unit's.
  log(text) {
    text = String(text);
    if (!text) return;
    if (!text.endsWith('\n')) text += '\n';
    if (this.logs) this.write(text);
    else process.stdout.write(text);
  }

  // With slots: what the unit printed. Whole lines go out at once; the rest waits for its line end.
  write(text) {
    text = this.part + text;
    const end = text.lastIndexOf('\n') + 1;
    this.part = text.slice(end);
    if (end) this.emit({ log: this.name, text: text.slice(0, end) });
  }

  // With slots: the unit has ended; a last line with no end is sent with one.
  flush() {
    if (this.part) { const rest = this.part; this.part = ''; this.write(`${rest}\n`); }
  }

  // The unit's CPU seconds so far, or undefined.
  cpuNow() {
    let s = this.cpu;
    try { if (typeof s === 'function') s = s(); } catch { return undefined; }
    if (s === undefined || s === null) return undefined;
    s = Number(s);
    return s >= 0 && Number.isFinite(s) ? s : undefined;
  }

  // Say how far the unit is: `done` work items, out of `of` if the total is known. At most a few
  // lines a second are sent, and always the first and the one where `done` reaches `of`. Here and in
  // `case`, null is as good as leaving a value out, as None is in the Python module.
  progress(done, of, text) {
    const now = Date.now();
    const last = given(of) && done >= of;
    if (!this.emit || (this.told !== null && !last && now - this.told < 250)) return;
    this.told = now;
    const msg = { progress: this.name, n: done };
    if (given(of)) msg.of = of;
    if (given(text)) msg.text = String(text);
    this.emit(msg);
  }

  case(name, result = 'pass', { wall, cpu, msg, at } = {}) {
    if (!RESULTS.includes(result)) throw new RangeError(`case result must be one of ${RESULTS.join(', ')}`);
    const c = { name: String(name), result };
    if (given(wall)) c.wall = Number(wall);
    if (given(cpu)) c.cpu = Number(cpu);
    if (given(msg)) c.msg = String(msg);
    if (given(at)) c.at = String(at);
    this.cases.push(c);
  }
}

// The ports that units ask Drover for, and its answers. They are taken as they are read: with one
// unit at a time serve() reads no further `run` line while that unit runs.
class Ports {
  constructor(emit) {
    this.emit = emit;
    this.last = 0;
    this.waiting = new Map();   // a request's id: the two ends of its promise
    this.closed = false;
  }

  ask(n, unit) {
    const said = process.env.DROVER_SPEC ?? '';
    const [major, minor] = said.split('.').map(Number);
    if (!(major > 0 || minor >= 41)) {
      throw new NoPorts(`ports are given from version 0.41 of the specification on, and this Drover ${said ? `writes ${said}` : 'does not say its own'}`);
    }
    if (this.closed) throw new NoPorts('Drover is ending the process');
    const id = `p${++this.last}`;
    return new Promise((resolve, reject) => {
      this.waiting.set(id, { resolve, reject });
      this.emit(unit === undefined ? { ports: n, id } : { ports: n, id, unit });
    });
  }

  // A line of standard input, which may be an answer.
  take(line) {
    if (!line.startsWith(PREFIX) || !line.includes('"ports"')) return;
    let msg;
    try { msg = JSON.parse(line.slice(PREFIX.length)); } catch { return; }
    if (!msg || msg.ports === undefined || msg.run !== undefined) return;
    const asked = this.waiting.get(msg.id);
    if (!asked) return;
    this.waiting.delete(msg.id);
    if (Array.isArray(msg.ports) && msg.ports.length) asked.resolve(msg.ports);
    else asked.reject(new NoPorts(msg.why ?? 'Drover gives none'));
  }

  close() {
    this.closed = true;
    for (const { reject } of this.waiting.values()) reject(new NoPorts('Drover is ending the process'));
    this.waiting.clear();
  }
}

function normalise(units) {
  const out = [];
  const names = new Set();
  for (let u of units) {
    u = typeof u === 'string' ? { name: u } : { ...u };
    if (typeof u.name !== 'string' || !u.name) throw new TypeError(`a unit needs a name: ${JSON.stringify(u)}`);
    // As the Python module does; Drover refuses such a unit too, but only once the list is sent.
    if (/[\u0000-\u001f\u007f]/.test(u.name)) throw new RangeError(`a unit's name may not hold control characters: ${JSON.stringify(u.name)}`);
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

const asText = (chunk, enc) => (typeof chunk === 'string' ? chunk : Buffer.from(chunk).toString(enc ?? 'utf8'));

export async function serve(units, run, { input = process.stdin, output = process.stdout, slots = 1 } = {}) {
  const [list, names] = normalise(units);
  if (!Number.isInteger(slots) || slots < 1) throw new RangeError('slots must be a whole number, 1 or more');
  const several = slots > 1;

  // Know whether the last thing printed ended its line: a protocol line must begin one.
  let midline = false;
  const write = output.write;
  const tracked = output === process.stdout;
  // With slots, what a running unit's own async code writes is that unit's output: its async
  // context says whose it is. A unit that has ended owns nothing more.
  const store = several ? new AsyncLocalStorage() : null;
  const running = new Set();
  const patched = [];
  const patch = (stream, track) => {
    const own = stream.write;
    patched.push([stream, own]);
    stream.write = function (chunk, ...rest) {
      const unit = store?.getStore();
      if (unit && running.has(unit)) {
        unit.write(asText(chunk, typeof rest[0] === 'string' ? rest[0] : undefined));
        const done = rest.find((r) => typeof r === 'function');
        if (done) queueMicrotask(done);
        return true;
      }
      if (track) {
        const s = asText(chunk, 'latin1');
        if (s.length) midline = !s.endsWith('\n');
      }
      return own.call(this, chunk, ...rest);
    };
  };
  // After the list every protocol line is sent with a line end before it: a child may have printed
  // without ending its line, which this process cannot see. The receiver drops the empty line.
  let apart = false;
  const emit = (obj) => {
    write.call(output, (midline || apart ? '\n' : '') + PREFIX + ascii(JSON.stringify(obj)) + '\n');
    midline = false;
  };

  const finish = (unit, [result, msg, at]) => {
    const done = { done: unit.name, result };
    // An Error as the message is its text, not `{}` (review of 0.17.2, SP-5).
    if (given(msg)) done.msg = typeof msg === 'string' ? msg : String(msg);
    if (at !== undefined) done.at = at;
    const cpu = unit.cpuNow();
    if (cpu !== undefined) done.cpu = Math.round(Math.max(cpu, unit.sent ?? 0) * 1e6) / 1e6;
    if (unit.cases.length) done.cases = unit.cases;
    try {
      emit(done);          // JSON.stringify throws on a BigInt before anything is written
    } catch (e) {
      emit({ done: unit.name, result: 'error', msg: `its result could not be reported: ${e}` });
    }
  };
  // One unit, from its `run` line to its `done`. It never rejects: a unit with no `done` looks
  // like a hang.
  const go = async (unit) => {
    running.add(unit);
    let out;
    try {
      out = await (store ? store.run(unit, () => call(run, unit)) : call(run, unit));
    } catch (e) {
      out = ['error', `the unit could not be run: ${e}`, undefined];
    }
    running.delete(unit);  // no `log` or `progress` follows its `done`
    try {
      unit.flush();
      finish(unit, out);
    } catch (e) {
      try { emit({ done: unit.name, result: 'error', msg: `its result could not be reported: ${e}` }); } catch { /* the output is gone */ }
    }
  };
  // With slots Drover cannot tell the units apart by CPU time: each running unit's, as it says it
  // in `unit.cpu`, is sent about once a second, and never goes down (droverish.md section 4a).
  const report = () => {
    for (const unit of running) {
      let cpu = unit.cpuNow();
      if (cpu === undefined) continue;
      cpu = Math.max(cpu, unit.sent ?? 0);
      unit.sent = cpu;
      try { emit({ progress: unit.name, cpu: Math.round(cpu * 1000) / 1000 }); } catch { /* next time */ }
    }
  };

  let timer = null;
  const pending = new Set();
  try {
    if (tracked || several) patch(process.stdout, tracked);
    if (several) patch(process.stderr, false);
    for (let i = 0; i < list.length; i += CHUNK) {
      const chunk = { units: list.slice(i, i + CHUNK) };
      if (several && i === 0) chunk.slots = slots;
      emit(chunk);
    }
    emit({ listed: true, v: SPEC });
    apart = true;
    if (several) {
      timer = setInterval(report, REPORT);
      timer.unref();
    }
    const lines = createInterface({ input, crlfDelay: Infinity });
    // Standard input closes while units run only when Drover ends the process: each is told.
    let closed = false;
    const asks = new Ports(emit);
    lines.on('line', (line) => asks.take(line));
    lines.on('close', () => {
      closed = true;
      asks.close();
      for (const unit of running) unit.leave();
    });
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
      unit.asks = asks;
      unit.logs = several;
      if (closed) unit.leave();
      if (several) {
        const p = go(unit);          // started at once; the next `run` line is read meanwhile
        pending.add(p);
        p.then(() => pending.delete(p));
      } else {
        await go(unit);
      }
    }
    // Standard input has closed: the units still running end before serve() resolves.
    await Promise.all(pending);
  } finally {
    if (timer) clearInterval(timer);
    for (const [stream, own] of patched.reverse()) stream.write = own;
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
