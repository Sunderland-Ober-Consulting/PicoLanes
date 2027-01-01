// Tests of the Node.js drover module. Run from the node/ folder:  npm test

import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { PassThrough } from 'node:stream';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { follow, NoPorts, PREFIX, serve, Skip, SPEC } from '../drover.mjs';

// serve() against in-memory pipes; returns the protocol objects it printed.
async function talk(units, run, names, options = {}) {
  const input = new PassThrough();
  const output = new PassThrough();
  const chunks = [];
  output.on('data', (d) => chunks.push(d));
  input.end(names.map((n) => `${PREFIX}${JSON.stringify({ run: n, try: 1 })}\n`).join(''));
  assert.equal(await serve(units, run, { input, output, ...options }), 0);
  return Buffer.concat(chunks).toString().split('\n').filter(Boolean)
    .map((l) => JSON.parse(l.slice(PREFIX.length)));
}

test('the list, then a result for each unit named', async () => {
  const got = await talk(['a', { name: 'b', wall: 5 }, 'c', 'd', 'e'], async (name) => {
    if (name === 'b') throw new Skip('later');
    if (name === 'c') return false;
    if (name === 'd') throw new RangeError('bad');
    if (name === 'e') assert.ok(false, 'no');
    return undefined;
  }, ['a', 'b', 'c', 'd', 'e']);
  assert.deepEqual(got[0], { units: [{ name: 'a' }, { name: 'b', wall: 5 }, { name: 'c' }, { name: 'd' }, { name: 'e' }] });
  assert.deepEqual(got[1], { listed: true, v: SPEC });
  assert.deepEqual(got.slice(2).map((g) => g.result), ['pass', 'skip', 'fail', 'error', 'fail']);
  assert.equal(got[3].msg, 'later');
  assert.equal(got[5].msg, 'RangeError: bad');
  assert.match(got[5].at, /^drover\.test\.mjs:\d+$/);
  assert.match(got[6].at, /^drover\.test\.mjs:\d+$/);
});

test('a message that is not text is reported as its text', async () => {
  // An Error was sent as `{}`, and a BigInt ended the process (the review of 0.17.2, SP-5).
  const msgs = { err: new Error('boom'), big: 10n, num: 3 };
  const got = await talk(Object.keys(msgs), (name) => ['fail', msgs[name]], Object.keys(msgs));
  assert.deepEqual(got.slice(2).map((g) => [g.done, g.result, g.msg]),
    [['err', 'fail', 'Error: boom'], ['big', 'fail', '10'], ['num', 'fail', '3']]);
});

test('a name not listed is an error, and other lines are ignored', async () => {
  const input = new PassThrough();
  const output = new PassThrough();
  const chunks = [];
  output.on('data', (d) => chunks.push(d));
  input.end(`hello\n@drover nope\n${PREFIX}{"run":"zzz"}\n${PREFIX}{"run":"a"}\n`);
  await serve(['a'], () => {}, { input, output });
  const got = Buffer.concat(chunks).toString().split('\n').filter(Boolean).map((l) => JSON.parse(l.slice(PREFIX.length)));
  assert.equal(got.length, 4);
  assert.equal(got[2].result, 'error');
  assert.deepEqual(got[3], { done: 'a', result: 'pass' });
});

test('a name listed twice is refused, and a large list comes in several lines', async () => {
  await assert.rejects(talk(['a', 'a'], () => {}, []), /listed twice/);
  const got = await talk(Array.from({ length: 450 }, (_, i) => `u${i}`), () => {}, []);
  assert.deepEqual(got.slice(0, -1).map((g) => g.units.length), [200, 200, 50]);
});

test('null is a value that is not given, as None is in the Python module', async () => {
  // The review of 0.17.2, SP-10: a total of null sent a line for every call, and a case's null time
  // and message were kept as 0 and "null".
  const got = await talk(['a'], (name, unit) => {
    for (let i = 0; i < 50; i++) unit.progress(i, null, null);
    unit.case('x', 'pass', { wall: null, cpu: null, msg: null, at: null });
    unit.case('y', 'pass', { wall: 0, msg: '' });
    return ['pass', null];
  }, ['a']);
  const progress = got.filter((g) => g.progress !== undefined);
  assert.deepEqual(progress[0], { progress: 'a', n: 0 });
  assert.ok(progress.length < 10, `${progress.length} lines`);
  assert.equal('msg' in got.at(-1), false);
  assert.deepEqual(got.at(-1).cases, [{ name: 'x', result: 'pass' }, { name: 'y', result: 'pass', wall: 0, msg: '' }]);
});

test('a name with a control character is refused, as by the Python module', async () => {
  for (const name of ['a\nb', 'bell\u0007', 'del\u007f']) {
    await assert.rejects(talk([name], () => {}, []), /control characters/);
  }
  await talk(['é ü', 'a b'], () => {}, []);
});

test('a real process over real pipes', async () => {
  const fixture = fileURLToPath(new URL('./fixtures/good.mjs', import.meta.url));
  const temp = mkdtempSync(join(tmpdir(), 'drover-node-test-'));
  let child;
  try {
    child = spawn(process.execPath, [fixture, '--drover'], { stdio: ['pipe', 'pipe', 'inherit'] });
    let buffer = '';
    const waiting = [];
    const lines = [];
    child.stdout.setEncoding('utf8').on('data', (d) => {
      buffer += d;
      let i;
      while ((i = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, i).replace(/\r$/, '');
        buffer = buffer.slice(i + 1);
        if (waiting.length) waiting.shift()(line); else lines.push(line);
      }
    });
    const next = () => (lines.length ? Promise.resolve(lines.shift()) : new Promise((r) => waiting.push(r)));
    const message = async (log) => {
      for (;;) {
        const line = await next();
        if (line === '') continue;  // the line end sent before a protocol line
        if (!line.startsWith(PREFIX)) { log?.push(line); continue; }
        const m = JSON.parse(line.slice(PREFIX.length));
        if (m.progress === undefined) return m;
        progress.push(m);
      }
    };
    const progress = [];

    const units = [];
    for (let m = await message(); !m.listed; m = await message()) units.push(...m.units);
    assert.equal(units.length, 11);

    const results = {};
    const logs = {};
    for (const u of units) {
      if (u.skip) continue;
      logs[u.name] = [];
      child.stdin.write(`${PREFIX}${JSON.stringify({ run: u.name, try: 1, temp })}\n`);
      const done = await message(logs[u.name]);
      assert.equal(done.done, u.name);
      results[u.name] = done.result;
    }
    assert.deepEqual(results, {
      pass: 'pass', fail: 'fail', skip: 'skip', error: 'error', midline: 'pass', async: 'pass',
      'child-stdin': 'pass', cases: 'fail', leftover: 'pass', 'unicode-ż': 'pass',
    });
    // Fifty-one calls in a tight loop send the first and the last.
    assert.deepEqual(progress, [{ progress: 'async', n: 0, of: 50 }, { progress: 'async', n: 50, of: 50 }]);
    assert.deepEqual(logs.pass, ['working on pass']);
    assert.deepEqual(logs.midline, ['no newline here']);

    child.stdin.end();
    const code = await new Promise((r) => child.on('close', r));
    assert.equal(code, 0);
  } finally {
    child?.kill();  // a failed assertion must not leave the child holding the test run open
    rmSync(temp, { recursive: true, force: true });
  }
});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// The Python that runs Drover: WARDEN_PYTHON, as bin/ has it; else `python`, which Linux has none of.
const PYTHON = process.env.WARDEN_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');

test('slots: each unit named starts at once, is reported as it ends, and serve() waits for them', async () => {
  // Standard input is closed straight after the `run` lines: serve() resolves only once all are done.
  let now = 0;
  let most = 0;
  const waits = { a: 120, b: 10, c: 60 };
  const got = await talk(['a', 'b', 'c'], async (name) => {
    most = Math.max(most, ++now);
    await sleep(waits[name]);
    now--;
  }, ['a', 'b', 'c'], { slots: 3 });
  assert.deepEqual(got[0], { units: [{ name: 'a' }, { name: 'b' }, { name: 'c' }], slots: 3 });
  assert.deepEqual(got[1], { listed: true, v: SPEC });
  assert.deepEqual(got.slice(2), [{ done: 'b', result: 'pass' }, { done: 'c', result: 'pass' }, { done: 'a', result: 'pass' }]);
  assert.equal(most, 3);
});

// Runs `go` with DROVER_SPEC as given.
async function speaking(version, go) {
  const was = process.env.DROVER_SPEC;
  process.env.DROVER_SPEC = version;
  try { return await go(); } finally {
    if (was === undefined) delete process.env.DROVER_SPEC; else process.env.DROVER_SPEC = was;
  }
}

test('ports: a unit asks, and is answered while it runs, with one unit at a time and with several', async () => {
  for (const slots of [1, 2]) {
    await speaking('0.41', async () => {
      const input = new PassThrough();
      const output = new PassThrough();
      const asked = [];
      const done = [];
      let next = 7700;
      createInterface({ input: output }).on('line', (line) => {
        if (!line.startsWith(PREFIX)) return;
        const m = JSON.parse(line.slice(PREFIX.length));
        if (m.done) { done.push(m); if (done.length === 2) input.end(); }
        if (m.ports === undefined) return;
        asked.push(m);
        const answer = m.ports > 9 ? { ports: null, id: m.id, why: 'too many' }
          : { ports: Array.from({ length: m.ports }, () => next++), id: m.id };
        input.write(`${PREFIX}${JSON.stringify(answer)}\n`);
      });
      input.write(['a', 'b'].map((n) => `${PREFIX}${JSON.stringify({ run: n, try: 1 })}\n`).join(''));
      const got = {};
      await serve(['a', 'b'], async (name, unit) => {
        got[name] = [await unit.ports(3), await unit.ports(1, { keep: true })];
        await assert.rejects(unit.ports(10), (e) => e instanceof NoPorts && e.message === 'too many');
      }, { input, output, slots });
      assert.deepEqual(done.map((m) => m.result), ['pass', 'pass']);
      const all = [...got.a.flat(), ...got.b.flat()];
      assert.deepEqual([...all].sort(), [7700, 7701, 7702, 7703, 7704, 7705, 7706, 7707]);
      assert.deepEqual(asked.filter((m) => m.ports === 3).map((m) => m.unit).sort(), ['a', 'b']);
      assert.ok(asked.filter((m) => m.ports === 1).every((m) => !('unit' in m)));
    });
  }
});

test('ports: none from an older Drover, nor once standard input has closed', async () => {
  const ask = async (name, unit) => { await unit.ports(2); };
  for (const [version, why] of [['0.40', /this Drover writes 0\.40/], ['0.41', /Drover is ending the process/]]) {
    for (const slots of [1, 2]) {
      const got = await speaking(version, () => talk(['a'], ask, ['a'], { slots }));
      const last = got.at(-1);
      assert.equal(last.result, 'error');
      assert.match(last.msg, why);
    }
  }
});

test('slots: a whole number, 1 or more', async () => {
  for (const slots of [0, 1.5, '2']) await assert.rejects(talk(['a'], () => {}, [], { slots }), RangeError);
});

test('slots: a unit\'s CPU time is said about once a second, never less than before, and in its done', async () => {
  const got = await talk(['up', 'down', 'none'], async (name, unit) => {
    if (name === 'up') { let c = 0; unit.cpu = () => (c += 0.5); }  // more each time it is read
    if (name === 'down') { unit.cpu = 3; setTimeout(() => { unit.cpu = 1; }, 1500); }
    await sleep(2600);
  }, ['up', 'down', 'none'], { slots: 3 });
  const said = (name) => got.filter((g) => g.progress === name).map((g) => g.cpu);
  const done = (name) => got.find((g) => g.done === name);
  assert.ok(said('up').length >= 1 && said('up').length <= 3, JSON.stringify(said('up')));
  assert.deepEqual(said('up'), [...said('up')].sort((x, y) => x - y));
  assert.ok(done('up').cpu > said('up').at(-1));
  assert.ok(said('down').length >= 1);
  assert.ok(said('down').every((c) => c === 3), JSON.stringify(said('down')));
  assert.equal(done('down').cpu, 3);
  assert.deepEqual([said('none'), done('none')], [[], { done: 'none', result: 'pass' }]);
  assert.ok(got.every((g) => g.progress === undefined || g.n === undefined));
});

test('a unit is told by unit.signal when standard input closes while it runs, and serve() waits for it', async () => {
  // Drover closes it with a unit running only when it ends the process (`leave`, job-file.md
  // section 6h). A unit that ended before was not told.
  for (const slots of [1, 2]) {
    const input = new PassThrough();
    const output = new PassThrough();
    output.resume();
    const told = {};
    const serving = serve(['a', 'b'], async (name, unit) => {
      if (name === 'a') {
        told.a = unit.signal.aborted;
        input.write(`${PREFIX}${JSON.stringify({ run: 'b', try: 1 })}\n`);
        return;
      }
      setTimeout(() => input.end(), 50);   // as Drover does when it ends the process
      told.b = await new Promise((r) => {
        const t = setTimeout(() => r(false), 5000);
        unit.signal.addEventListener('abort', () => { clearTimeout(t); r(true); });
      });
      told.after = true;
    }, { input, output, slots });
    input.write(`${PREFIX}${JSON.stringify({ run: 'a', try: 1 })}\n`);
    assert.equal(await serving, 0);
    assert.deepEqual(told, { a: false, b: true, after: true }, `slots ${slots}`);
  }
});

// The lines a child prints, read one at a time.
function reader(stream) {
  let buffer = '';
  const waiting = [];
  const lines = [];
  stream.setEncoding('utf8').on('data', (d) => {
    buffer += d;
    let i;
    while ((i = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, i).replace(/\r$/, '');
      buffer = buffer.slice(i + 1);
      if (waiting.length) waiting.shift()(line); else lines.push(line);
    }
  });
  stream.on('end', () => { while (waiting.length) waiting.shift()(null); });
  return () => (lines.length ? Promise.resolve(lines.shift()) : new Promise((r) => waiting.push(r)));
}

test('slots: what a unit prints is its own, in log lines; what is printed outside any unit is not', async () => {
  const fixture = fileURLToPath(new URL('./fixtures/slots.mjs', import.meta.url));
  const child = spawn(process.execPath, [fixture], { env: { ...process.env, UNITS: 'slow,quick' }, stdio: ['pipe', 'pipe', 'pipe'] });
  try {
    let err = '';
    child.stderr.on('data', (d) => { err += d; });
    const next = reader(child.stdout);
    const said = [];
    const plain = [];
    while (!said.at(-1)?.listed) {
      const line = await next();
      if (line.startsWith(PREFIX)) said.push(JSON.parse(line.slice(PREFIX.length))); else if (line) plain.push(line);
    }
    child.stdin.end(['slow', 'quick'].map((n) => `${PREFIX}${JSON.stringify({ run: n, try: 1 })}\n`).join(''));
    for (let line = await next(); line !== null; line = await next()) {
      if (line.startsWith(PREFIX)) said.push(JSON.parse(line.slice(PREFIX.length))); else if (line) plain.push(line);
    }
    const code = await new Promise((r) => (child.exitCode !== null ? r(child.exitCode) : child.on('close', r)));
    assert.equal(code, 0);
    assert.equal(err, '');
    const after = said.slice(said.findIndex((m) => m.listed) + 1);
    assert.deepEqual(after.filter((m) => m.log === 'slow'), [{ log: 'slow', text: 'slow begins\n' }, { log: 'slow', text: 'slow ends\n' }]);
    assert.deepEqual(after.filter((m) => m.log === 'quick'), [{ log: 'quick', text: 'quick on stderr\n' }, { log: 'quick', text: 'quick via log\n' }]);
    assert.deepEqual(after.filter((m) => m.done).map((m) => m.done), ['quick', 'slow']);
    // A unit's last log line comes before its done.
    assert.ok(after.findIndex((m) => m.log === 'slow' && m.text === 'slow ends\n') < after.findIndex((m) => m.done === 'slow'));
    assert.deepEqual(plain, ['outside any unit'], JSON.stringify({ said, plain }));
  } finally {
    child.kill();
  }
});

test('slots: under Drover, a unit\'s output and its CPU time are its own, and its CPU limit holds', async () => {
  const fixture = fileURLToPath(new URL('./fixtures/slots.mjs', import.meta.url));
  const python = fileURLToPath(new URL('../../python', import.meta.url));
  const temp = mkdtempSync(join(tmpdir(), 'drover-node-slots-'));
  try {
    const job = join(temp, 'job.json');
    writeFileSync(job, JSON.stringify({
      project: 't', job: 'slots', version: '0.4',
      processes: [
        { name: 'work', run: [process.execPath, fixture], env: { UNITS: 'slow,quick,cpu' } },
        { name: 'away', run: [process.execPath, fixture], env: { UNITS: 'runaway', SLOTS: '2' } },
      ],
    }));
    const child = spawn(PYTHON, ['-m', 'drover', 'run', job, '--alone', '--width', '4', '--logs', join(temp, 'logs')],
      { env: { ...process.env, PYTHONPATH: python }, stdio: ['ignore', 'pipe', 'pipe'] });
    let said = '';
    child.stdout.on('data', (d) => { said += d; });
    child.stderr.on('data', (d) => { said += d; });
    const code = await new Promise((r) => child.on('close', r));
    assert.equal(code, 1, said);                 // quick fails and runaway is ended, as they should
    const record = JSON.parse(readFileSync(join(temp, 'logs', 'result.json'), 'utf8'));
    const units = Object.fromEntries(record.units.map((u) => [u.name, u]));
    assert.deepEqual(Object.fromEntries(Object.entries(units).map(([k, u]) => [k, u.result])),
      { 'work/slow': 'pass', 'work/quick': 'fail', 'work/cpu': 'pass', 'away/runaway': 'error' }, said);
    assert.match(units['work/quick'].out, /quick on stderr\n(.*\n)*.*quick via log/);
    assert.doesNotMatch(units['work/quick'].out, /slow|outside/);
    assert.ok(units['work/cpu'].cpu > 0, JSON.stringify(units['work/cpu']));
    assert.match(units['away/runaway'].msg, /CPU limit/);
    assert.deepEqual(record.warnings, [], said);
  } finally {
    rmSync(temp, { recursive: true, force: true });
  }
});

// What follow() printed, as objects; every protocol line has an empty line before it.
function heldLines(chunks) {
  const text = Buffer.concat(chunks).toString();
  for (const part of text.split(PREFIX).slice(0, -1)) assert.ok(part.endsWith('\n'), 'a protocol line begins a line');
  return text.split('\n').filter(Boolean).map((l) => JSON.parse(l.slice(PREFIX.length)));
}
const tick = () => new Promise((r) => setImmediate(r));

test('follow: the first held, an answer to every width, and held only when it changes', async () => {
  const input = new PassThrough();
  const output = new PassThrough();
  const chunks = [];
  output.on('data', (d) => chunks.push(d));
  const told = [];
  let lanes;
  lanes = follow({ first: 2, input, output, width: (n) => told.push([n, lanes.width]) });
  assert.equal(lanes.width, 2);
  lanes.held(2);
  lanes.held(2);                           // the same again: no line
  input.write(`some output\n${PREFIX}{"width":5}\n${PREFIX}not json\n${PREFIX}{"width":0}\n`);
  await tick(); await tick();
  lanes.held(5);
  input.write(`${PREFIX}{"width":3}\n`);
  await tick(); await tick();
  lanes.held(4);
  lanes.held(3);
  assert.throws(() => lanes.held(-1), RangeError);
  lanes.stop();
  assert.deepEqual(told, [[5, 5], [3, 3]]);
  assert.deepEqual(heldLines(chunks), [
    { held: 0, width: 2 }, { held: 2, width: 2 },
    { held: 2, width: 5 }, { held: 5, width: 5 },
    { held: 5, width: 3 }, { held: 4, width: 3 }, { held: 3, width: 3 },
  ]);
});

test('follow: outside Drover it reads and writes nothing', () => {
  const saved = process.env.DROVER_WIDTH;
  delete process.env.DROVER_WIDTH;
  try {
    const output = new PassThrough();
    const chunks = [];
    output.on('data', (d) => chunks.push(d));
    const lanes = follow({ output, width: () => assert.fail('never told') });
    lanes.held(3);
    lanes.stop();
    assert.equal(lanes.width, null);
    assert.equal(chunks.length, 0);
  } finally {
    if (saved !== undefined) process.env.DROVER_WIDTH = saved;
  }
});

test('follow: a real process is told its widths by Drover and exits by itself', async () => {
  const fixture = fileURLToPath(new URL('./fixtures/follow.mjs', import.meta.url));
  const python = fileURLToPath(new URL('../../python', import.meta.url));
  const temp = mkdtempSync(join(tmpdir(), 'drover-node-follow-'));
  try {
    const job = join(temp, 'job.json');
    const seen = join(temp, 'seen.txt');
    writeFileSync(job, JSON.stringify({
      project: 't', job: 'follow', version: '0.9',
      processes: [{ name: 'tool', plain: true, width: [1, 3], follows: true, env: { FOLLOW_SEEN: seen, FOLLOW_UNTIL: '3' },
        run: [process.execPath, fixture] }],
    }));
    const child = spawn(PYTHON, ['-m', 'drover', 'run', job, '--alone', '--width', '4', '--logs', join(temp, 'logs')],
      { env: { ...process.env, PYTHONPATH: python }, stdio: ['ignore', 'pipe', 'pipe'] });
    let said = '';
    child.stdout.on('data', (d) => { said += d; });
    child.stderr.on('data', (d) => { said += d; });
    const code = await new Promise((r) => child.on('close', r));
    assert.equal(code, 0, said);
    const record = JSON.parse(readFileSync(join(temp, 'logs', 'result.json'), 'utf8'));
    assert.deepEqual(record.units[0].follows, { least: 1, most: 3, widest: 3, spoke: true });
    assert.deepEqual([record.errors, record.warnings], [[], []]);
    assert.deepEqual(readFileSync(seen, 'utf8').trim().split('\n'), ['first 1', 'width 2', 'width 3']);
  } finally {
    rmSync(temp, { recursive: true, force: true });
  }
});
