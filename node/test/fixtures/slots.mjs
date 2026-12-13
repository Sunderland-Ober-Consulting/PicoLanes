// A test program that runs several units at once (spec/droverish.md section 4a), for the tests of
// serve({ slots }). SLOTS sets the slots, 3 if not given; UNITS names the units it lists, all if
// not given.

import { serve } from '../../drover.mjs';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const TESTS = {
  // Its output, from the console and from a write with no line end, is its own.
  slow: async () => {
    console.log('slow begins');
    await sleep(400);
    process.stdout.write('slow ends');
  },
  // Standard error and unit.log are its own too; it fails, so that Drover keeps its output.
  quick: async (unit) => {
    process.stderr.write('quick on stderr\n');
    await sleep(50);
    unit.log('quick via log');
    return ['fail', 'on purpose'];
  },
  // It says its CPU time; Drover is told it as it runs and in `done`.
  cpu: async (unit) => {
    let c = 0;
    unit.cpu = () => (c += 0.25);
    await sleep(1600);
  },
  // It says ever more CPU time, and its limit ends it.
  runaway: async (unit) => {
    let c = 0;
    unit.cpu = () => (c += 1);
    await sleep(20000);
  },
};

// Printed outside any unit while units run: the process's own output.
setTimeout(() => console.log('outside any unit'), 200).unref();

const only = process.env.UNITS ? process.env.UNITS.split(',') : Object.keys(TESTS);
const units = only.map((name) => (name === 'runaway' ? { name, cpu: 2, wall: 30 } : name));
process.exitCode = await serve(units, (name, unit) => TESTS[name](unit), { slots: Number(process.env.SLOTS ?? 3) });
