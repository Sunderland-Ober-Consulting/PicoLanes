# What Warden says to a monitor

**Built: step 1, the work that waits (section 6e), in release 0.11.8; and step 2, the
lanes by number (section 5), in release 0.11.9.** The rest is not built. Written at the owner's word of
2026-12-09: "we'll need to look at specifying some monitor-targeted API in warden". It is
the design as the owner decided it that day, by answers to single questions and, for the
rest, by letting the session's proposals stand ("They stand"). What is open is in section
8. The window is in `lookout.md`; what Warden keeps is in
`history-store.md`.

## 1. What there is

- A connection that sends `{"t":"watch","once":true}` is answered by one `state` message and
  nothing more (`design-protocol.md` section 4). `drover status --watch` asks again each
  second.
- The state has the budget, the lanes in use, each job with its lanes, running units by
  name, count of offers, units done, builds and what it holds and waits for, and each
  service.
- A `watch` that stays open was in the design from the start and was never built.
- Each of Warden's connections has a queue and a thread that writes it; a client that does
  not read for 60 s is shown, and closed after 60 s more.

## 2. The owner's requirements

- The monitor obtains data from Warden when it needs it.
- Ongoing changes are pushed, in batches.
- The monitor tracks nothing itself.

## 3. A watch that stays open

```json
{"t":"watch","v":"mon-1","every":0.25}
```

- Warden answers with `state`, as now, and with a number `seq` in it.
- From then on Warden sends `events` messages, each a batch of what changed since the last:

```json
{"t":"events","seq":4712,"at":1765303200.25,"events":[
  {"e":"go","job":"J-11","k":41,"unit":"ca-afd-gcc","w":1,"rows":[3],"expect":40.0,"at":1765303200.11},
  {"e":"done","job":"J-11","k":37,"result":"pass","wall":38.2,"at":1765303200.11},
  {"e":"queue","job":"J-11","waiting":19},
  {"e":"lanes","used":12,"budget":12}]}
```

- **Batching:** Warden gathers events and sends them at most once in `every` seconds
  (decided as a starting setting: a quarter of a second, longer if the monitor asks, no
  shorter than a tenth), and sends nothing while nothing
  changed. A batch may squeeze what cancels out: a token granted and given back inside one
  batch need not be said; a count is said once, with its last value.
- **Each event has its own time,** Warden's clock, so a batch that comes late draws right.
- **`seq`** counts batches for this connection. A monitor that sees a gap asks for the
  state again.
- **The events,** each named for what the dispatcher already does:

| Event | Says |
|---|---|
| `job` | a job arrived (project, job, folder, process, what it holds), was welcomed, or has gone, and how |
| `units`, `drop` | what a job's process has to run, and what will not run (section 6) |
| `queue` | the units of a job that wait, when that changes |
| `go` | a unit started: the job, the unit, its width, its rows, its expected time |
| `done`, `void` | a unit ended, with its result and its time; or its grant was not used |
| `token` | a build's lane granted or given back, and its row |
| `wait` | what a job waits for and who holds it; `stuck` and `unstuck` |
| `service` | a service's state: starting, ready, leaving, gone; who uses it; its lanes counting |
| `lanes` | the lanes in use, the budget, the raised count of system load, the spinners |
| `warden` | draining; settings read again; about to exit |

- **A monitor that falls behind:** its queue is not left to grow. When more than a few
  batches stand unwritten, Warden drops them and puts one fresh `state` in their place. The
  rule for a client that does not read at all stays as it is.
- **A monitor is no job.** It holds nothing, does not keep an older Warden from being
  replaced, and does not keep a draining Warden alive. Warden says `warden` with "about to
  exit" and closes; the monitor connects again when a Warden listens.
- **Cost to dispatch:** events are put on a list inside the pass and written by the
  connection's own thread, so a monitor adds no wait to a `go`. To be measured, with ten
  monitors and a job of a thousand short units.

## 4. Asking for the past

```json
{"t":"history","key":"h1","from":1765302600,"to":1765303200,"what":"units"}
{"t":"history","key":"h2","from":1765299600,"to":1765303200,"what":"lanes","step":10}
```

- `units`: every unit, token and service lane that ran in the stretch, each with its job,
  name, rows, start, end and result. For the lane strips.
- `lanes`: the lanes in use by job, in steps of `step` seconds. For the stacked view and the
  compact strip, which do not need each unit.
- The answer carries the `key`, and comes in parts when it is long, so that it does not
  hold up the events behind it.
- Warden answers from memory for the recent past and from the store for the rest
  (`history-store.md` section 3). A stretch older than the store keeps is answered empty,
  with the time from which there is something.
- A monitor that opens sends `watch`, then `history` for the time on screen, and has the
  whole picture; a view that is scrolled back asks for the stretch it now shows.

## 5. Rows

Warden counts lanes; it does not number them. The lane strips need a row for each block,
and the same row in every monitor and after a restart of the monitor.

- **Decided: Warden numbers the lanes.** Its rule: each grant gets the lowest
  free numbers at its `go`, and they are kept in the history. A unit of width 3 has three
  rows; a token has one; a service's lanes have theirs while they count.
- A row is for drawing only. It binds no process to a processor and takes no part in
  dispatch.
- Rows above the budget exist while lanes are in use above it.
- **As built (step 2, release 0.11.9;** `server.py`, `_number`; the tests are `Rows`
  and `BlockRows` in `test_warden.py`, and one each in `Following` and `ServiceLanes`):
  - the numbers are given after each pass of the dispatcher, and looked over again when
    the state is asked for: what has ended gives its numbers back, and each new grant
    gets the lowest that are free, the oldest grant first;
  - **a job of fixed width has its block's numbers** while it has the block, and its
    units are numbered within them. A lane of the block that no unit uses is the block's
    and nobody else's;
  - in the state, a job has `grants`, one entry for each thing of it that runs (`k`,
    `unit` or `token`, `rows`, and `for`, the seconds since its `go`), and `block_rows`;
    a service has `rows`, empty while its lanes do not count;
  - `drover status` says the lanes of each running unit, of a build's tokens, of a block
    and of a service;
  - `dispatch.py` and the simulator know nothing of it.

## 6. The work that waits

**Before step 1, Warden did not know a job's whole queue,** and under a Drover from before
it still does not:

- Drover offers only the units that could start now, and of those without a named resource
  no more than twice the job's width (`run.py`, where offers are made). The `offered` count
  in the state is that, not the work left.
- Units behind an `after`, and units of a process that has not yet started and listed, are
  known to Drover alone, or to nobody yet.
- A job's `total` is always `null`.

**Decided:** picturing the queue is simple in Drover, and the working out is Warden's, "to
the extent it makes sense".

### 6a. How Drover and Warden converse today

Read from `python/drover/run.py`:

- Drover's main loop takes one event at a time from one queue: a line of a process, a
  message of Warden's, a token back from ninja, the clock. A thread reads Warden's pipe and
  puts each message there.
- So Drover is not the master of the conversation. Warden speaks when it has cause, and
  Drover acts on it in `_on_warden`: `go` and `no` for an offer; `level`, a build's tokens
  raised or cut; `block`; `waiting`; `budget`, the lanes changed; `service`, a service died.
- Drover sends when something happens on its side: `offer`, `withdraw`, `done`, `void`,
  `stuck`, `unstuck`, `ping`, `bye`. After `hello` it waits for `welcome`; from then on only
  `ping` has an answer it waits for, and any message counts as that answer.
- So a new notice from Warden is one more case in `_on_warden`. What it must not do is make
  Drover wait: every wait of Drover's has a clock.

### 6b. Decided: Drover says what it was told, once

Drover does no reckoning for the picture. It passes on what its processes list, as they
list it, and says the one thing Warden cannot see.

```json
{"t":"hello", "...":"...", "processes":[{"name":"build","plain":true},{"name":"petest","after":["build"]}]}
{"t":"units","process":"petest","units":[
  {"unit":"petest/ca-afd-gcc","w":1,"expect":40,"needs":[["afd","x"]],"after":["ca-base"]}]}
{"t":"drop","units":["petest/ca-old"],"why":"its process failed"}
```

- **`processes` in `hello`:** the processes the run selected, in the job file's words. A
  plain process is one unit, known at once.
- **`units`,** once for a process, when it has listed: the units the run selected, with the
  attributes as listed. Drover has them in hand at that moment and sends them on.
- **`drop`:** units that will never be offered: skipped, or behind something that failed.
  Without it Warden would show them waiting until the job ends.
- **Nothing else is new.** `offer`, `go`, `done` and `void` are sent already, and carry the
  unit's name or the grant's number.

### 6c. What Warden works out

- A unit **waits** when it is listed and neither done nor dropped. A unit offered again
  after its `done` (a retry) waits again.
- Of those, a unit **on offer** is ready, and Warden knows what it waits for: a lane, or a
  resource and its holder. The dispatcher's own order says which is likely next.
- The rest are **held back**: by a unit or a process named in `after` that is not done, or
  by a copy of their process that is busy. Warden shows the first and need not know the
  second.
- A process in `hello` with no `units` yet is **not listed**: its work is unknown, and the
  job's total and expected end say so.
- A job's **total** is the units listed, and is final when every process has listed.
- None of it enters dispatch.

### 6d. What this leaves

- A Drover that does not send these (an older pin) leaves its job with a count of offers
  and no names, as today, and a monitor shows such a job so.
- Size: wsl-project's batch has dozens of units, and vitest-project lists thousands of cases as few
  units. A list of some thousands of names would be some hundreds of kilobytes, once. To be
  measured before it is believed.
- **Decided: Drover always sends them,** whether or not a monitor watches, so the history
  has every job's units.
- The order in which held-back units will start is Drover's choice among those ready, and
  Warden would be guessing it. **Decided:** they are shown in listed order and not ranked.

### 6e. As built (step 1, release 0.11.8)

Built as 6b and 6c say, with these particulars (`run.py`, `_say_units`; `server.py`,
`_units`, `_dropped`, `Job.picture`; the tests are `Units` in `test_warden.py`):

- **An older Warden ignores a message it does not know;** it does not fault (read in
  `server.py`, `_on`). Drover still sends `units` and `drop` only after a `welcome` that
  says `"units": true`.
- **`units` names the units still to run.** One that is over when its process lists (not
  selected, or skipped by its list) is not named and not dropped.
- **A long list comes in parts** of at most 500 units, all but the last with `more`.
- **`drop` also names processes** that will never list, so that the job's total can close.
- **In the state,** each job has `units` (`listed`, `final`, `done`, `dropped`, `offered`,
  `held`, `unlisted`) and `cpu`. For a job that names its units, `done` counts units and
  not tries, and `total` is the count listed once every process has listed. A unit offered
  again after its `done` (a retry) is not over.
- **`drover status`** prints a line of the counts, the processes not listed, and the first
  four names that wait.
- **Size, worked out and not measured on a real job:** with names of some forty
  characters, 50 units are 5 kB, 1000 are 100 kB in two messages, 5000 are 510 kB in ten.
- **Not done:** Warden does not say what holds a held-back unit (its `after` is kept and
  not shown); the names in the state are all sent on every `watch`, which the open watch
  of step 3 replaces.

## 7. Where this is specified

- The messages between Drover and Warden are not part of `spec/`: both come from one
  checkout. `units` and `drop` are the same.
- Lookout would be built from this repository too, but a monitor of an older build can meet
  a newer Warden. So `watch` carries a version (`mon-1`), and Warden answers one it does not
  speak with a refusal that says what it does speak.
- `drover status --json` is specified (`spec/README.md`). New members of the state are
  additions.
- **Decided: the monitor's messages are specified in `spec/`,** "so that another monitor
  can be written against them."
- What follows, and stands:
  - a file `spec/monitor.md` with `watch`, `state`, `events`, `history` and each event; it
    is a new version of the text, 0.12, and from its first release every change to it is
    under the versioning rules;
  - the state's members become part of the contract with it. Today only `release` and
    `spec` are;
  - `units` and `drop`, between Drover and Warden, stay out of `spec/`;
  - **decided:** the file is written with the first build, and until then this topic is
    the draft. The version in `watch` is then the version of the text, not a name of its own.

## 7a. The terminal as a second monitor

- **Decided: `drover status --watch` moves to the open watch.** It is a monitor in Python
  on the same messages as Lookout, so the interface has two clients from the start, and
  Warden's pushes are tested in `python/tests` with no window.
- Under a Warden that has no open watch it asks for the state each second, as it does
  today.
- `drover status` and `status --json`, the single answers, do not change.

## 7b. Where a monitor runs

- **Decided: local only.** A monitor is a process of the same user on the same Windows
  machine, on Warden's named pipe. The pipe's access rights say who may look; there is no
  login, no network listener, and no monitor inside WSL.
- The history, with its project paths and unit names, stays on the machine.

## 8. Open

1. The size of a big job's list on a real job: worked out in 6e, not measured.
2. The cost of a monitor to dispatch, to be measured (section 3).

## 9. What step 3 starts from

Step 3 is the open watch: batched events, `drover status --watch` as the first monitor,
and `spec/monitor.md` as version 0.12 of the text. Sections 3, 7, 7a and 7b are its design.
This section is what the code and the first two steps leave for it. Read from the code on
2026-12-09; none of it is tried.

### 9a. Where things are

- **A message arrives** in `server.py`, `_on`. `watch` is answered there with `state()` and
  nothing more; the connection is no job (`by_conn` has no entry for it).
- **The loop** is `_serve`: it handles every message that has arrived, or waits `TICK`, a
  quarter of a second, and then runs `_tick`, which is where a dispatcher pass is made, its
  `go` and `level` messages are sent, and `_number` gives the lanes their numbers. `_tick`
  so runs after each burst of messages and at least every quarter second. A batch of events
  can be closed at its end, if it looks at when the last batch went: on a busy machine
  `_tick` runs far more often than a batch may be sent.
- **Each connection has an `Outbox`** and a thread that writes it (`_send`). `Outbox.stuck`
  says how long a write has stood; the 60 s rule for a client that does not read is there.
- **The state** is built whole in `state()` for each request. It already has what a monitor
  draws now: `grants` with lane numbers, `block_rows`, a service's `rows`, and `units`
  (section 6e).
- **The terminal's watch** is `drover/__main__.py`, `watch`: it asks with `link.ask` each
  second and prints `link.status_text(state)`.
- **Where each event comes from:** a job in `_hello`, `_admit`, `_lost` and `_end`; `units`
  and `drop` in `_units` and `_dropped`; the queue in `_offer` and the `withdraw` branch of
  `_on`; `go` and a token in the loop over `msgs` in `_tick`, after which `_number` has the
  lanes; `done` and `void` in `_end_grant`; a service in `services.tick`; the lanes in
  `_budget`; Warden's own in the `drain` and `reload` branches.

### 9b. To settle while building

- **A `go` event needs its lane numbers,** and they are known only after `_number`, at the
  pass's end. A unit granted and ended inside one batch still has to be said, with the
  numbers it had: the history of step 4 is made of these events.
- **The state on a real job is large.** On 2026-12-09 `wsl-project:all` under a Warden of
  0.11.8 had 1611 units listed with two processes still to list, and 894 held back; every
  `status` request carried all those names. An open watch sends the names once, in
  `units`, and afterwards only what changed: a `queue` event should not repeat the list.
- **A monitor must not keep a Warden from being replaced or from stopping:**
  `link.replaceable` reads `jobs` and `services` from the state, so a watcher that is no
  job does not count; check that a draining Warden closes its watchers and exits.
- **A watcher that reads slowly** gets one fresh state in place of its unwritten batches
  (decided). The `Outbox` has to be able to drop what it has not written.
- **The version.** `watch` carries the version of the text. `drover/__init__.py` and
  `warden/__init__.py` get `SPEC = "0.12"`, and `SPEAKS` gains it. The tests that name the
  version are in `test_drover.py`: the `listed` line, `test_versions`, and the version
  refused as too new, there and in `test_mistakes`. No job file has to say `"0.12"`: the
  job file gains no field.
- **`spec/monitor.md`** makes the state's members part of the contract. Before it is
  written, go through the state for members that are there by accident (`key` of a
  service, `temp`, `pid`) and decide for each whether it is promised.
- **To measure:** what ten monitors cost a job of a thousand short units; the size of the
  first state and of a batch on a job like wsl-project's.

### 9c. What the first two steps left

- Warden keeps a held-back unit's `after` and does not show it.
- A real ninja build's tokens are not tested for their lane numbers; a process that
  follows is.
- The lane numbers are settled at each pass's end and when the state is asked for, not at
  the instant of each `go`.
- The test helpers are `Units.watch`, and `watched` and `lanes_of` at module level, in
  `test_warden.py`.
