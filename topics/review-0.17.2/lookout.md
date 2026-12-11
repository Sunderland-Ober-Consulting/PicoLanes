# Lookout: review report (lens `lookout`, findings LO)

Tree: release 0.17.2, 687c6ee. Probes are in this folder: `probe.c` (fuzz, differential, cases, bench), `gen.py`
(random evolutions through `watch.diff`/`squeeze`), `pipeprobe.c`, `nan/probe.py`, `build1.log` (/analyze).

## Verdict
The C is good: small modules, clean ownership, no memory fault found. Weak are recovery when an answer does
not come or cannot be read, what the window says about trouble, and testing of pipe and window. The worst finding is in
Warden and was met from here: one unit's non-finite `expect` ends Warden while a monitor watches.

## Findings

### LO-1 high (rare input, total loss), CONFIRMED (Warden's side): a non-finite `expect` crashes Warden while anyone watches
`python/warden/server.py:1736` `float(round(at))`, in `_expected`, from `_entry`, `state`, `_levels`, `_batches`.
A process lists `{"name":"a","expect":Infinity}` (Python's json writes and reads `Infinity`, `NaN`; `1e999` reads as inf).
`drive._check_unit`, `run.py` `number()` and `times.number` test only the type. With a monitor open, or at any
`drover status`, `round(inf)` raises OverflowError, `round(nan)` ValueError; Warden logs CRASHED, exits; every job on
the machine ends with code 3. Reproduced on a trial Warden, both values (NaN has to be on a unit that waits).
Without a watch or a `status` nothing calls `state()`, so an open Lookout makes it certain.
Fix: refuse non-finite numbers at Drover's and Warden's readers (`parse_constant`, `math.isfinite`), write with
`allow_nan=False`, and let a failure in working out a monitor's state cost the watch, not Warden (the decision
"nothing in dispatch reads them" is otherwise not true of failures).

### LO-2 high, CONFIRMED: an unreadable or lost `state` leaves the window blank for good
`session.c:57-64, 255-258`. `session_tick` asks again only if `s->state && !s->waiting`; an unparseable message is passed over in silence.
So after one state the reader refuses (NaN or Infinity in `go`'s `expect` or in `times`, seen on the wire from a real
Warden; a number over 63 characters; more than 64 deep) `waiting` stays true, `state` NULL, and the window says
"No Warden is listening" until the connection ends. Probe: 1 request in 3600 ticks. Likewise an unreadable batch: the gap
leads to a new state, which has the same value. `past.waiting` and `coming.waiting` have no limit either ("asking Warden
for this time" for ever).
Fix: a deadline (say 10 s) on each question; say "Warden's answer could not be read" apart from "no Warden".

### LO-3 medium, CONFIRMED: a refusal of the past sticks, also when the user does what it asks
`session.c:188-201` (`take_no`) and `:151` (`session_view`). For a far stretch the refused range is recorded as held (`coming.whole`, `until`).
Warden says "more than 50000 records: ask for a shorter one"; the user zooms from two hours to ten minutes inside it; no
request goes out and the refusal stays. Probe: 0 requests. For the near past one refusal, also a passing one
("it could not be worked out: ...", "16 answers are not yet sent"), sets `since = whole` for the rest of the connection, and the plot then
says "before Warden's record", which is untrue.
Fix: keep a refusal apart from coverage: the refused span and time; ask again when the view is shorter, or after some seconds.

### LO-4 medium, CONFIRMED by reading: the window hides the troubles a monitor is for
Warden says `silent`, `not_reading`, `connected: false`, `ends_in`, `stuck`, `store.why` and `exiting`. `state.c` rebases the
clocks, `session.exiting` is set and tested, and no view reads any of them (grep). CLAUDE.md has several limits that last
"until someone looks at `status`"; the window that is always open says nothing about them. Also a Warden that hangs
with its pipe open looks the same as a quiet one, and units go on "running for" with the clock: there is no heartbeat in
`spec/monitor.md`, and Lookout sends nothing. Drover got a silence rule; a monitor did not.
Fix: a warning mark on the job's line and a line in its tip; a notice for the store. For liveness: Warden already answers
`ping` from any connection (server.py:794), so allow it to a monitor in the text and show "Warden has not answered for N s".

### LO-5 medium: the pipe and the window have no tests; the build has no second check
`lookout_core` is well tested (450 checks), but `pipe.c` (an overlapped state machine, the riskiest code) has none, and no
test runs under ASan or `/analyze`. `pipe.c` needs only an HWND, so a message-only window will do. My probe (four connections,
messages from 2 bytes to 5 MB, across the 64 KB steps) passed at once. State equality with Python rests on one hand-written
file of a few messages, though the rules are written three times (`watch.diff`, `monitor.apply`, `state.c`).
Fix: ASan build of the tests as a second target of the job; the pipe test; a generator like `gen.py` as a differential test.
Cost: some 200 lines and a few seconds per build.

### LO-6 medium (factoring): one fact decoded in many places
- "the backstop is the last of its rows": `past.c:97` and `strip.c:67`. 0.16.0 touched eleven source files of Lookout, its drawing included.
- "what is expected of a unit" (`units.times[name][0]`): `strip.c:105`, `lanes.c:142`, `lanes.c:277`.
- waiting count and note (`draining`, `load.held`) of the head: `strip.c:246-260`, `plot.c:188-197`. Wait and end in words:
  `strip.c:174-202` beside `plot.c` `job_ends`, `job_waits`. `scaled`, `most` twice.
- `strip_wants` and `plot_wants` have nine members in common.
- Job lookup by id: `state.c` `entry_of`, `past.c` `state_job`, `lanes.c:276`.
- `colours` (which job has which place) lies in `picture.h`, so `session.h` and the protocol include the drawing header, and `past_job.place` holds a colour in the record.
- Which view is shown is asked by `if` in some eight places of `window.c`, though a table `VIEW[]` is there.
Cut: `model.c/h` (read-only questions to the state: job_by_id, job_waiting, job_wait_text, job_expected, unit_expected,
grant_rows with idle ones, warden_note), used by all views; `colours.c/h` out of `picture`; one `look` struct (state, now, size,
dpi, theme, measure, colours) within both `wants`; `layout`, `tip`, `has_time` as members of `VIEW[]`.

### LO-7 low, CONFIRMED by tracing: the wheel over the strip starts the record and asks for the past
`window.c:469`: `scale_time` calls `plot_wanted` before it looks whether the view is the strip. That calls `session_view`,
which sets `past.on` and sends a `history` request. The wheel over the strip (Windows 10 sends it to a window without the focus) or
`+`/`-` is enough; the two hours' record is then kept in the strip's view until the view is changed, against
"Kept only while a larger view is shown". Fix: the test first. The deeper cause: a function named for what it returns sends
requests, from `paint` and from the tip; the request belongs where the stretch changes and in the tick.

### LO-8 low, CONFIRMED: clocks can differ from Warden's, against the promise in section 5
`watch.py:54` says a clock only when it appears or goes between two looks. One that ends and begins again between two looks
(a service released, taken and released within a quarter of a second) is not said, so `ends_in` runs down from the old moment.
In random runs this was the only difference (109 of 6400 comparisons); Lookout does not show it, `status --watch` does.
Fix: compare clocks as moments, with a second's slack; or say so in section 6.

### LO-9 low
- `session.c:215-219`: a Warden that refuses `once` too is asked again at once, without a pause: a loop at the pipe's speed
  (probe: 1000 refusals, 1000 requests). `monitor.py:_on` does the same. No Warden there is does this.
- `window.c:647`: the place and "on top" are written at WM_DESTROY and at a change of view; WM_ENDSESSION is not handled, so a
  window open at logoff loses them (PLAUSIBLE, not tried). After WM_DPICHANGED the tip keeps its old greatest width (372).
- `past.c:211`: a service's lanes that ended during a hole are not marked `guessed`, so the answer does not correct their end, though `past.h:67` says it does.
- `json_room` aborts with a word on stderr, which a GUI program does not have.
- Outside the lens: `spec/monitor.md:7` says version 0.17 of the text is of "release 0.17.2"; it was 0.17.0. The release script moves it each time (0.17.1 had 0.17.1).

## Checked and good
- ASan: the tests, 700 whole rounds of mutated messages (about 16,000 read, with all three layouts and tips), and a further 110 s: no report. /analyze: eight warnings, none a fault that I could follow.
- C against Python after random batches: 6400 states, none different.
- Reassembly, reconnection, stop (16 ms), handles constant.
- Layout of two hours with 8,700 records: chart 0.9 ms, lanes 1.6 ms; 50,000 records: 1.4 and 10.6 ms. A shape is 448 bytes, so the
  lanes' picture is 4 MB; no matter now.
- GDI by reading: every object made is deselected and deleted; nothing leaks at a DPI change.

## Keep
The split in pure layout and thin painting; `send` as a callback; a whole tree that carries unknown members; the sequence number and the
whole-state recovery; `past_again` and its holes; connection numbers on queued messages; SECURITY_IDENTIFICATION; layout compared as text.

## Not looked at
The window itself (not opened), painting by eye, DPI change live, accessibility, `start.py` beyond reading, SQLite.
