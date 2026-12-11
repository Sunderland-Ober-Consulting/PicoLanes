// A tool whose width follows the lanes: it takes every lane it is told, and works for a second;
// with FOLLOW_UNTIL, until it has been told that width too (20 s at most), since a full machine
// may take longer than the second to tell it.
// It never touches standard input but through follow(), and ends when its work does.
import { appendFileSync } from 'node:fs';
import { follow } from '../../drover.mjs';

const note = (text) => appendFileSync(process.env.FOLLOW_SEEN, `${text}\n`);
const lanes = follow({ width: (n) => { note(`width ${n}`); lanes.held(n); } });
note(`first ${lanes.width}`);
lanes.held(lanes.width);
console.log('working');
const until = Number(process.env.FOLLOW_UNTIL ?? 0);
const began = Date.now();
const work = setInterval(() => {
  const worked = Date.now() - began;
  if ((worked >= 1000 && lanes.width >= until) || worked >= 20000) clearInterval(work);
}, 50);
