// Tests of the Node.js drover module. Run from the node/ folder:  npm test

import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { PassThrough } from 'node:stream';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { follow, PREFIX, serve, Skip, SPEC } from '../drover.mjs';

// serve() against in-memory pipes; returns the protocol objects it printed.
async function talk(units, run, names) {
  const input = new PassThrough();
  const output = new PassThrough();
  const chunks = [];
  output.on('data', (d) => chunks.push(d));
  input.end(names.map((n) => `${PREFIX}${JSON.stringify({ run: n, try: 1 })}\n`).join(''));
  assert.equal(await serve(units, run, { input, output }), 0);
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
    const child = spawn('python', ['-m', 'drover', 'run', job, '--alone', '--width', '4', '--logs', join(temp, 'logs')],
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
