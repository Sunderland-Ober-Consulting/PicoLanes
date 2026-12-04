// A tool whose width follows the lanes: it takes every lane it is told, and works for a second.
// It never touches standard input but through follow(), and ends when its work does.
import { appendFileSync } from 'node:fs';
import { follow } from '../../drover.mjs';

const note = (text) => appendFileSync(process.env.FOLLOW_SEEN, `${text}\n`);
const lanes = follow({ width: (n) => { note(`width ${n}`); lanes.held(n); } });
note(`first ${lanes.width}`);
lanes.held(lanes.width);
console.log('working');
setTimeout(() => {}, 1000);
