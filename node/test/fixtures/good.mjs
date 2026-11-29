// A small test program with a --drover flag, as spec/droverish.md section 6 describes.

import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { serve, Skip } from '../../drover.mjs';

const TESTS = {
  pass: (unit) => { console.log('working on', unit.name); },
  fail: () => { assert.equal(1 + 1, 3, 'arithmetic is off'); },
  skip: () => { throw new Skip('not on this machine'); },
  error: () => { throw new TypeError('boom'); },
  midline: () => { process.stdout.write('no newline here'); },
  async: async (unit) => {
    for (let i = 0; i <= 50; i++) unit.progress(i, 50);
    await new Promise((r) => setTimeout(r, 20));
    return true;
  },
  'child-stdin': () => {
    // A child with the default stdio must see an empty standard input, not the protocol's.
    const r = spawnSync(process.execPath, ['-e', 'let n=0;process.stdin.on("data",d=>n+=d.length).on("end",()=>console.log(n))'],
      { encoding: 'utf8', timeout: 20000 });
    assert.equal(r.stdout.trim(), '0');
  },
  cases: (unit) => {
    unit.case('first', 'pass', { wall: 0.01 });
    unit.case('second', 'fail', { wall: 0.02, msg: 'nope', at: 'x.mjs:3' });
    return ['fail', 'one case failed'];
  },
  leftover: (unit) => { writeFileSync(join(unit.temp, 'left.txt'), 'x'); },
  'unicode-ż': () => { console.log('zażółć'); },
};

if (process.argv.includes('--drover')) {
  const units = Object.keys(TESTS).map((n) => (n === 'child-stdin' ? { name: n, wall: 30 } : n));
  units.push({ name: 'declared-skip', skip: 'needs a device' });
  process.exitCode = await serve(units, (name, unit) => TESTS[name](unit));
} else {
  console.log(`the old way: ${Object.keys(TESTS).length} tests`);
}
