# Design: the protocol between Drover and Warden

**Draft 6, revised after two reviews and the simulator, 2026-11-29. Not approved.** The model it serves is in [design-server.md](design-server.md); read
that first. The client is Drover, the shared runner ([design-runner.md](design-runner.md)). Draft 3 replaced
draft 2's lane counts with one decision per unit; draft 4 added process starts and limits; draft 5 followed
the decisions made since. Draft 6 closes the account of lanes: every grant now has an end that Drover can
say. The interface between Drover and the processes it runs is not here: it is Droverish, specified in
[../spec/droverish.md](../spec/droverish.md). Section 8 lists what changed.

A part of this protocol is implemented since 2026-11-30, in the first slice of the prototype
([warden-slice.md](warden-slice.md)): `hello`, `welcome`, `no`, `offer`, `withdraw`, `go`, `done`,
`void`, `bye`, `watch` with `once`, and `waiting` for a `hello`; and since 2026-12-01 `token`
offers, `done` and `void` for a token, `level`, and `temp` in `welcome` (with a `temp` in `hello`
that the design does not have: Drover names the folder). The rest has been sent by nothing.

## 1. Shape

- **Who speaks it:** Drover, once per job, and the watchers: Lookout, the window, and the two commands a
  session uses to ask (`drover status`, `drover wait`). Nothing else: a tool with a runner of its own
  (vitest) is a process under Drover and never reaches Warden itself (owner, 2026-11-28).
- **Transport:** the Windows named pipe `\\.\pipe\warden.<user>`.
- **Lines of JSON**, UTF-8, one object per line, ended by a newline. Every object has a field `t` naming the
  message. A receiver ignores fields it does not know.
- **Three verbs carry the work:** Drover **offers** what is ready, Warden says **go** for one, and Drover
  ends the grant: **done**, or **void** if nothing ran.
- **Every request that can fail has a refusal**: `{"t":"no","key":...,"why":...}`.
- **Times** are seconds as decimal numbers, measured by the sender as durations. Instants are ISO 8601 in
  UTC and are for display only.
- **A unit's name** here is its full name, `namespace/name`: unique within its job and stable from run
  to run. The namespace is by default the name of the unit's process.

## 2. Drover to Warden

### Opening

```json
{"t":"hello","v":5,"wsl":false,"job":{"project":"ide-project","job":"tests","select":"","params":{},
 "checkout":{"vol":"7A3F-11C2","id":"0x000500000001A2B3","label":"<project>"},
 "branch":"task-97.2","commit":"a1b2c3d",
 "pid":12345,"units":172,"expect":70,"limits":{"cpu":6000,"wall":1800,"wait":600}},
 "needs":[{"tree":{"vol":"7A3F-11C2","id":"0x000500000001A2B3"},"label":"<project>","wait":false},
          {"service":"llvm-cache"}],
 "resources":[{"name":"afd","count":1,"scope":"machine"}]}
```
- `project` and `job` key the units' history; with `select` and `params` they key the job's.
- `checkout` names the working tree by volume serial and file identity, since one tree has several
  spellings. It is for the record and the window; lanes are shared among jobs. `label` is for display.
- `units` is the total when known, and may grow as processes list theirs. `expect` is the job file's own
  estimate in seconds, used when there is no history. `limits` are the job's CPU-time and wall-time totals,
  for the record and the window, and its wait limit (design-server 4.7); Drover enforces all three.
- `resources` are the job file's declarations, each with its count and its reach: `job`, `project` or
  `machine`.
- `wsl` says that the job runs processes inside WSL. Warden keeps such a job's exclusive resources for a
  time after its Drover has gone (design-server 8.2), and remembers the fact across its own restart.
- `needs` are the job's own resources and services, held to its end, and granted all or none. `wait: false`
  asks for a refusal at once if one is taken.

### Offering

```json
{"t":"offer","units":[
  {"k":101,"unit":"test_cli --shard 2","expect":38.6},
  {"k":102,"unit":"afd_self","needs":[{"name":"afd"}],"sensitive":true,"expect":44},
  {"k":103,"unit":"build","w":[4,12],"expect":8},
  {"k":104,"start":"ide-forms","copy":2,"desktop":true,"holds":[{"name":"ide"}],"expect":7},
  {"k":105,"unit":"forms/grid","on":"ide-forms","expect":40},
  {"k":106,"token":"build"}]}
{"t":"withdraw","k":[101]}
```
- An offer lists what could start this instant, in the order Drover would like. Later offers add to the
  end.
- **`k` numbers the offer**, and is never used twice in a job. `go`, `done`, `void` and `withdraw` name
  an offer by it. A unit offered again (a retry, a second run, an offer withdrawn and made again) has
  a new number, so a `go` that crossed a `withdraw` cannot be taken for the answer to the new offer.
- `w` is the weight in lanes: a number, or a least and a most for a tool that takes a width. Default 1.
  An offer that can never fit the budget is answered `no`.
- `needs` are the unit's resources: `name`, and `mode` if `shared`.
- `sensitive` marks a timing-sensitive unit: it is always counted as at least one lane, and no lane is
  granted over budget while it runs.
- **`start`** offers the start of a process, or of a further copy of one: loading it is work, so it waits
  for `go` like a unit. What the process `holds`, and its `desktop` and `port`, are granted with that `go`.
- `on` names the process a unit will run in, where that matters to what it needs (a unit run inside an IDE
  session uses that session's desktop).
- **`token`** offers one more lane for a ninja build that is running (design-server 4.5). Its `go` lets
  Drover put one token into the build's semaphore.
- `withdraw` takes offers back (a dependency failed, the run was cancelled). It has no answer. A `go` that
  crossed it is voided.

### The end of a grant

```json
{"t":"done","k":101,"result":"pass","wall":38.1,"cpu":36.9,"run":1,"of":1}
{"t":"done","k":106}
{"t":"void","k":105,"why":"its process has gone"}
{"t":"void","k":104,"why":"cannot start tbide.exe: file in use"}
{"t":"void","k":107,"why":"cut short","ran":3.2}
{"t":"void","k":108,"why":"the build has ended"}
{"t":"up","k":104}
{"t":"gone","start":"ide-forms","copy":2}
{"t":"stuck","start":"ide-forms","for":"sound"}
{"t":"unstuck","start":"ide-forms"}
```
- **`done`** frees the unit's lanes, resources and temporary directory, and enters the unit in the
  account. `result` is `pass`, `fail`, `skip` or `error`, as in the spec; a unit ended at a limit is an `error`
  whose `limit` field says `cpu` or `wall`. A unit that is to
  run several times is offered and reported once per run (`run` of `of`). For a token it says that Drover
  has the token back.
- **`void`** frees what `done` frees and enters nothing in the history: the unit did not run, or what ran
  does not count; a `go` for a token whose build has ended is voided too. It undoes the `go`: the charge to the allowance, the job's turn for a resource and its
  place in the order are as they were, and the wait clock is not set back. With `ran`, for a unit that
  was cut short, the job is charged for that time. Its uses: a `go` for a unit that was withdrawn; a `go` for a unit whose copy has died; a
  start that failed, which also gives back the desktop and port; and each unit that was cut short because
  its process was ended for another unit's limit, which Drover then offers again.
- **`up`** says a started process has listed its units. The lane of its start is free from then; what the
  process holds stays.
- **`stuck`** says that everything left for a process (or, with no `start`, for the job) waits on a
  resource; **`unstuck`** that it no longer does. Warden cannot tell this from offers, and its search
  for a cycle goes by these lines alone (design-server section 5).
- **`gone`** says the process has exited. What it held is free, and a grant of its start that is still
  open (it exited, or was ended at its limit, before it listed) ends with it.

### The account

```json
{"t":"cases","unit":"src/cpu/alu.test.ts","cases":[
  {"name":"adc sets carry","result":"pass","wall":0.004},
  {"name":"daa after sub","result":"fail","wall":0.011,"msg":"expected 0x99, got 0x9f","at":"alu.test.ts:212"}]}
{"t":"progress","unit":"scenarios/chunk 2","n":5,"of":17,"text":"tour-open-file"}
{"t":"bye","result":"pass"}
```
- `cases` carries the account of test cases (design-server section 6), in batches of any size, before or
  with the unit's `done`. A case has a name and a result, and when known a wall time, a CPU time, a failure
  message and place, and a count of tries.
- `progress` passes on the latest a unit said about itself, or what Drover read from a ninja build: work
  items done, out of a total if known. At most a few a second for a job. It is for the window only.
- A unit's log is not sent: Drover keeps logs. For a unit of a process with slots, `cpu` is what the
  process reported.
- `bye` ends the job in good order. A connection that closes without it is a job that died.

### Services

```json
{"t":"hand","service":"llvm-cache","pid":23456,"stop":["tbtools","cache","stop"]}
```
- Sent after `welcome` told Drover to start a service: the process, still suspended, and how to ask it to
  stop. Warden takes hold of it and answers `took`; only then does Drover let it run. If `took` does not
  come, Drover ends the process. Whether this hand-over can work from inside the app is not settled
  (design-server 12b).

### Questions and liveness

```json
{"t":"predict","key":"p1"}
{"t":"ping","key":"k9"}
```
- `predict` returns, in one answer, the recorded time and weight of every unit Warden knows for this
  project and job. Asked once, at the start of a job.
- `ping` is answered by `pong`. Every Drover sends one every 5 s for as long as it is connected, with
  units running or not. What it does about silence is rule 9 below.

## 3. Warden to Drover

```json
{"t":"welcome","v":5,"id":"J-20261128-0042","budget":12,
 "temp":"%USERPROFILE%/AppData/Local/Temp/lanes/J-20261128-0042",
 "services":{"llvm-cache":"start"}}
{"t":"go","k":101}
{"t":"go","k":103,"w":6}
{"t":"go","k":104,"desktop":{"slot":41,"name":"warden-7f3a-41"},"port":51734}
{"t":"go","k":106}
{"t":"level","token":"build","most":5,"spare":true}
{"t":"budget","n":8}
{"t":"wanted","name":"ide","by":"docs:ide-lanes"}
{"t":"unwanted","name":"ide","by":"docs:ide-lanes"}
{"t":"idle","why":"paused"}
{"t":"took","service":"llvm-cache"}
{"t":"no","why":"busy","holder":"ide-project:tests","since":"2026-11-28T14:02:11Z"}
{"t":"no","k":109,"why":"weight 14 is above the budget of 12"}
{"t":"no","k":110,"why":"cycle","cycle":["docs:ide-lanes ide-forms holds ide, waits for sound",
                                        "docs:audio player holds sound, waits for ide"]}
{"t":"waiting","k":102,"for":"afd","holder":"wsl-project:batch"}
{"t":"waiting","k":111,"for":"lanes","kept":7,"of":10}
{"t":"waiting","k":112,"for":"budget","n":8}
{"t":"waiting","for":"peload-tests","holder":"wsl-project:batch"}
{"t":"paused","on":true}
{"t":"predict","key":"p1","units":{"settle-sites":{"wall":82.7,"w":1.0,"runs":14}}}
{"t":"pong","key":"k9"}
```
- `welcome` comes once the job's own resources are granted, which may be later for a waiting request. It
  gives the job's temporary directory, and for each service `start` (Drover is to start it and hand it
  over) or `use` (another job's is running). A refused `hello` gets `no` in its place.
- **`go` is the whole grant**: its lanes, its named resources, and its desktop and port if it asked. For
  a tool offered with a least and most width, `w` is the width to use. A desktop's name carries a mark of
  the Warden that made it.
- **`level`** tells Drover two things about a build's tokens, and is sent when either changes; a later
  one replaces an earlier. `most` is the most tokens the build may have out: Drover takes back without
  waiting what lies in the semaphore above it, waits on the semaphore for the rest, and says `done`
  for each. `spare` says that lanes are wanted: while it is true Drover gives back every token that
  ninja has passed over at an edge's end. When `spare` goes from false to true, Warden drops every
  token offer of that build that it has not granted. What sets both is in design-server 4.5. An
  earlier form had two orders, `spare` and `yield` with a count; a count sent on a condition that
  lasts has no memory and no cancel (T4).
- **`budget`** tells Drover of a changed budget: its window of offers and the number of tokens it may
  offer go by it.
- **`wanted`** tells a job that another waits for a resource one of its processes holds. It is sent
  once for each waiter. Drover closes a copy of that process only if no unit is left that it could
  run, or if it has been without a unit for 30 s (design-server section 5).
- **`idle`** tells Drover to close every copy that has no unit: its job has been paused for longer than
  the setting.
- **`unwanted`** takes a `wanted` back: the waiter is gone.
- `wanted`, `unwanted`, `idle`, `level` and `budget` have no answer. Warden waits for none: what they bring about
  shows as `gone` or `done`.
- **`no` for an offer** refuses it for good: its weight is above the budget as the offer arrives, or
  granting it would close a cycle of holders that cannot go on. The unit is then not run, with that
  reason; it is not a failed test.
- **`waiting`** is sent once for an offer, the first time it is passed over for something other than a
  lane: a resource, or a budget lowered below its weight. While lanes are kept for a wide unit it is
  sent for that unit alone, with the count kept; sent for every offer passed over then, it would take
  each out of the window and bring every job's whole queue on offer (T14). With no `k` it answers a
  `hello` that has to wait for the job's own resources, so that Drover can say what it waits for. It stands until that offer's
  `go`. It is for Drover's console, and for one thing more: an offer reported as `waiting` does not
  count against Drover's window of offers (rule 4). `paused` is for the console.
- **Version.** Warden answers a `hello` whose `v` it does not speak with `no` and the versions it does
  speak; Drover exits as it would with Warden absent, and says why.
- **Draining.** A `hello` to a draining Warden is answered `no` with `why: "draining"`; so is one that
  was waiting for its `welcome` when the drain began.

## 4. Watchers

```json
{"t":"watch"}
{"t":"watch","once":true}
{"t":"pause","id":"J-20261128-0042"}
{"t":"unpause","id":"J-20261128-0042"}
{"t":"budget","n":8}
{"t":"drain"}
{"t":"end","id":"J-20261128-0042"}
```
`watch` is answered by the whole state now and on every change, at most a few times a second; with
`once` by the state now and nothing more:

```json
{"t":"state","budget":12,"used":9,"over":0,"draining":false,"reclaiming_mb":0,
 "kept":{"for":"ide-project:tests lifecycle","lanes":7,"of":10},
 "jobs":[{"id":"J-20261128-0042","name":"ide-project:tests","checkout":"<project>","lanes":4,
 "offered":20,"done":120,"total":172,"paused":false,"connected":true,"pid":12345,
 "wait":{"for":"afd","holder":"wsl-project:batch"},"since":"2026-11-28T14:02:11Z","eta":38}]}
```
- A watcher that falls behind is sent the latest state only, and is dropped if its output backs up.
- `end` is for a job whose connection is gone and whose Drover has not exited: Warden ends that process
  (design-server 8.2). For a connected job it is refused.
- `python -m drover status` sends `watch` with `once` and prints the state as text. `python -m drover
  wait ID` watches until that job is gone.

## 5. Rules Drover follows

1. **Start a unit only on `go`.** There is no lane a Drover may use on its own.
2. **Start it at once, or void it at once.** A `go` is not to be saved up; the lanes are counted from the
   moment it is sent, until `done` or `void`.
3. **Report `done` at once**, with the unit's cases sent before or with it. Report `up` when a started
   process has listed, and `gone` when a process has exited.
4. **Keep a window on offer**, in the order wanted, of what could start this instant: at least as many
   as the budget, not counting offers Warden has reported as `waiting`. Do not offer a unit whose
   dependencies have not ended, and never have more units of one process on offer than its copies
   have room for.
5. **Group small work.** A unit is expected to run for at least two clock ticks (design-server 4.6).
6. **Time spent waiting for `go` is not the unit's time.** A unit's timeout clock starts when it runs. The
   job's wait clock runs while the job has no grant open, and stands still while the job is paused or
   Warden is silent (design-server 4.7).
7. **Say when you wait**, on the console: after 60 s with units on offer and none started, and every few
   minutes after, with what Warden's `waiting` says.
8. **If Warden is not there at the start:** say so at once, wait the set time, exit with the code for
   "no Warden".
9. **If the pipe closes during the run:** end the units, exit with that same code. Do not reconnect and
   resume. **If Warden is silent and the pipe is whole** (no `pong` for 10 s, measured after reading
   everything that waits in the pipe): say so, let running units run, and end the job only when the pipe
   closes or the silence has lasted the set time, 5 minutes by default (design-server 8.1).
10. **Keep a build's tokens to its `level`**, and while `spare` is true give back each token that ninja
    has passed over. Offer tokens by the build's use: the budget less one at its start; at a status
    line, as many again as are in use, and one, if every token out is in use; and if one lies unused,
    withdraw the token offers that stand (design-server 4.5).
12. **Say when you are stuck.** When everything left for a process, or for the job, waits on a
    resource, say `stuck`; when that is over, `unstuck`. A unit that waits for a resource does not
    take up its copy's room: offer the units behind it.
11. **Never block.** What Drover sends is queued in its own memory and sent by a thread of its own, so
    a Warden that does not read holds nothing up. Every wait has a limit, a start that has not listed
    within its limit is ended, and a watchdog ends the process if ending the job takes more than a few
    seconds.

## 6. The other interfaces, owned by Drover

- **Drover and every process it runs**: Droverish, lines with the prefix `@drover ` on the process's
  standard output and input, specified in [../spec/droverish.md](../spec/droverish.md). It is the one
  contract a project meets, with the job file.
- **A Windows Drover and a Linux Drover inside WSL** (a `wsl.exe` channel): the Windows one passes processes
  to start and units to release; the Linux one reports back. Ending what runs inside WSL cannot be left
  to the Linux Drover (design-server 8.2).

## 7. Open in this draft

- **The token messages were sent across a pipe on 2026-12-01**, by the prototype's second cut
  ([warden-slice.md](warden-slice.md)), with a stand-in ninja and with ninja 1.13.2. Rule 10's
  "passed over" is reckoned there from two status lines, since Drover cannot see into the
  semaphore.
- **The relay** for a job started inside WSL (design-runner 7a) is designed and its whole chain is
  untested.
- **Control messages are open to any process of the user** (design-server 8.3). `end` makes that weigh
  more than it did.
- **A cancel for one unit**, which the design survey found in Bazel's protocol, is not here.
- **What Drover selected** is never told to a process (V4, Z1): a matter for Droverish, not for this
  protocol.

## 8. What changed

**Draft 6, after its second review and the simulator** ([cdr6-review-2.md](cdr6-review-2.md),
[dispatch-sim.md](dispatch-sim.md)): `level` replaces `spare` and `yield` (T3, T4), and rule 10 with
it; `stuck` and `unstuck`, and rule 12 (T8); `unwanted` (T8); `waiting` with no `k` for a `hello`, and
for kept lanes only for the wide unit (T14); the results are the spec's four, with `limit` (T15).

**Draft 6, revised** (after its own review, [cdr6-review.md](cdr6-review.md)): every offer has a number
`k`, which `go`, `done`, `void`, `up`, `no`, `waiting` and `withdraw` use in place of a name (R10);
`void` says what it undoes, and has `ran` (R10); `void` for a token, `spare` drops token offers, and
the rule for offering tokens again (R5); `wsl` in `hello` and the `budget` notice (R11); when `waiting`
is sent, and that a lowered budget makes an offer wait (R11); `gone` ends an open start (R10); Drover's
sending never blocks (R12).

**Draft 6** (after the critical design review; the findings are in [cdr-summary.md](cdr-summary.md)):
- `void`, for a grant that was not used (F1, A10). `up`, which ends the lane of a process start (F1, A5).
- `done` for a token, and `spare` and `yield` from Warden, in place of a token that runs out after a few
  seconds (A6, P2, and the trial of 2026-11-29). The `for` field of a token offer is gone.
- `no` for an offer: what can never fit, and a cycle (A1, A4). `wanted` and `idle` (A4, A12).
- `ping` from every Drover, every 5 s; silence no longer ends a job by itself (F4).
- `checkout` in `hello` is an identity, not a path. `limits.wait` (A4).
- `watch` with `once`, and `end` (S6, F5). `state` shows lanes kept, lanes over budget, and whether a
  job is connected.
- The count in `progress` is `n`, as in Droverish.
- The version in `hello` is 5.

**Draft 5:** only Drover and Lookout speak it; unit names carry a namespace; `plan` is `job`; the job
file's resource declarations travel in `hello` with their reach; `progress`; `token` offers for a ninja
build; a case's wall time is optional; the process interface is specified in `spec/` and no longer here.
The version in `hello` is 4.

**Draft 4:**
- `start` offers and `gone`: starting a process, or a copy, is gated like a unit, and a process may hold
  resources and a desktop for its life.
- `limits` in `hello`; `timeout-cpu` and `timeout-wall` as results; `run` and `of` in `done` in place of
  `tries`.
- The tool address `DROVER_LANES` and the worker protocol are gone: one process interface, in design-runner
  section 5.

**From draft 2 to draft 3:**
- `want`, `grant`, `held`, `reserve`, `reserved`, `unreserve`, `need`, `have`, `free`, `hold`: gone. `offer`,
  `go` and `done` do their work.
- `resume`, `settling` and the journal: gone. A job does not outlive Warden.
- `unit` start events and `units` counts: gone. `go` and `done` are the events.
- The free lane is gone, and with it every rule about what a Drover may do unasked.
- `ping` is quicker, since Warden is now in the path of every start.
- Added: `drain`; `waiting` and `paused` as notices; the job's own needs in `hello`; desktops, ports and
  tool widths in `go`; `cases`; services by `hand` and `took`.

**From draft 1 to draft 2**, still standing: the refusal `no`; trees named by file identity; a version rule;
only Drover and Lookout connect.
