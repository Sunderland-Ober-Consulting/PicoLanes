# Design: the protocol between Drover and Warden

**Draft 5, 2026-11-29. Not approved.** The model it serves is in [design-server.md](design-server.md); read
that first. The client is Drover, the shared runner ([design-runner.md](design-runner.md)). Draft 3 replaced
draft 2's lane counts with one decision per unit; draft 4 added process starts and limits; draft 5 follows
the decisions made since. The interface between Drover and the processes it runs is not here: it is
Droverish, specified in [../spec/droverish.md](../spec/droverish.md). Section 8 lists what changed.

This protocol has no implementation. Nothing in `python/` speaks it yet.

## 1. Shape

- **Who speaks it:** Drover, once per job, and Lookout, the window. Nothing else: a tool with a runner of
  its own (vitest) is a process under Drover and never reaches Warden itself (owner, 2026-11-28).
- **Transport:** the Windows named pipe `\\.\pipe\warden.<user>`.
- **Lines of JSON**, UTF-8, one object per line, ended by a newline. Every object has a field `t` naming the
  message. A receiver ignores fields it does not know.
- **Three verbs carry the work:** Drover **offers** units that are ready, Warden says **go** for one, Drover
  reports it **done**.
- **Every request that can fail has a refusal**: `{"t":"no","key":...,"why":...}`.
- **Times** are seconds as decimal numbers, measured by the sender as durations. Instants are ISO 8601 in
  UTC and are for display only.
- **A unit's name** here is its full name, `namespace/name`: unique within its job and stable from run
  to run. The namespace is by default the name of the unit's process.

## 2. Drover to Warden

### Opening

```json
{"t":"hello","v":4,"job":{"project":"ide-project","job":"tests","select":"","params":{},
 "checkout":"<project>","branch":"task-97.2","commit":"a1b2c3d",
 "pid":12345,"units":172,"expect":70,"limits":{"cpu":6000,"wall":1800}},
 "needs":[{"tree":{"vol":"7A3F-11C2","id":"0x000500000001A2B3"},"label":"<project>","wait":false},
          {"service":"llvm-cache"}],
 "resources":[{"name":"afd","count":1,"scope":"machine"}]}
```
- `project` and `job` key the units' history; with `select` and `params` they key the job's.
- `units` is the total when known, and may grow as processes list theirs. `expect` is the job file's own
  estimate in seconds, used when there is no history. `limits` are the job's CPU-time and wall-time totals,
  for the record and the window; Drover enforces them.
- `resources` are the job file's declarations, each with its count and its reach: `job`, `project` or
  `machine`. Warden refuses the job if a name it already knows at that reach has another count.
- `needs` are the job's own resources and services, held to its end. `wait: false` asks for a refusal at
  once if one is taken. A tree is named by volume serial and file identity; `label` is for display.

### Offering units

```json
{"t":"offer","units":[
  {"unit":"test_cli --shard 2","expect":38.6},
  {"unit":"afd_self","needs":[{"name":"afd"}],"sensitive":true,"expect":44},
  {"unit":"build","w":[4,12],"expect":8},
  {"start":"ide-forms","copy":2,"desktop":true,"holds":[{"name":"ide"}],"expect":7},
  {"unit":"forms/grid","on":"ide-forms","expect":40},
  {"token":"build","n":3,"for":5}]}
{"t":"withdraw","units":["test_cli --shard 2"]}
```
- An offer lists units that are ready to start now, in the order Drover would like them. Later offers add
  to the end. Drover keeps a window on offer, not its whole queue.
- `w` is the weight in lanes: a number, or a least and a most for a tool that takes a width. Default 1.
- `needs` are the unit's resources: `name`, and `mode` if `shared`.
- `sensitive` marks a timing-sensitive unit: it is always counted as at least one lane.
- **`start`** offers the start of a process, or of a further copy of one: loading it is work, so it waits
  for `go` like a unit. What the process `holds`, and its `desktop` and `port`, are granted with that `go`
  and kept until Drover reports the process gone (`{"t":"gone","start":"ide-forms","copy":2}`).
- `on` names the process a unit will run in, where that matters to what it needs (a unit run inside an IDE
  session uses that session's desktop).
- **`token`** offers one more lane for a ninja build that is running (design-server 4.3): `n` tells the
  tokens of one build apart, and `for` is how many seconds Drover will keep it. Its `go` lets Drover put
  one token into the build's jobserver; Drover reports it `done` when it has taken the token back. A
  proposal of this draft, untried.
- A process with slots (design-runner 5.2) needs nothing here: each of its units is offered and started
  like any other, with `on` naming the process.
- `withdraw` takes units back (a dependency failed, the run was cancelled).

### Done

```json
{"t":"done","unit":"test_cli --shard 2","result":"pass","wall":38.1,"cpu":36.9,"run":1,"of":1}
{"t":"cases","unit":"src/cpu/alu.test.ts","cases":[
  {"name":"adc sets carry","result":"pass","wall":0.004},
  {"name":"daa after sub","result":"fail","wall":0.011,"msg":"expected 0x99, got 0x9f","at":"alu.test.ts:212"}]}
{"t":"progress","unit":"scenarios/chunk 2","done":5,"of":17,"text":"tour-open-file"}
{"t":"bye","result":"pass"}
```
- `done` frees the unit's lanes, resources and temporary directory. `result` is `pass`, `fail`, `skip`,
  `error`, `timeout-cpu` or `timeout-wall`. A unit that is to run several times is offered and reported once
  per run (`run` of `of`); Warden's account sets the runs side by side, and mixed results show as flaky.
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
  come, Drover ends the process.

### Questions and liveness

```json
{"t":"predict","key":"p1"}
{"t":"ping","key":"k9"}
```
- `predict` returns, in one answer, the recorded time and weight of every unit Warden knows for this
  project and plan. Asked once, at the start of a job.
- `ping` is answered by `pong`. Drover sends one every 2 s while it has units on offer and none started, and
  treats 4 s without an answer as a lost Warden.

## 3. Warden to Drover

```json
{"t":"welcome","v":4,"id":"J-20261128-0042","budget":12,
 "temp":"%USERPROFILE%/AppData/Local/Temp/lanes/J-20261128-0042",
 "services":{"llvm-cache":"start"}}
{"t":"go","unit":"test_cli --shard 2"}
{"t":"go","unit":"build","w":6}
{"t":"go","start":"ide-forms","copy":2,"desktop":{"slot":41,"name":"warden-41"},"port":51734}
{"t":"took","service":"llvm-cache"}
{"t":"no","why":"busy","holder":"ide-project:tests","since":"2026-11-28T14:02:11Z"}
{"t":"waiting","unit":"afd_self","for":"afd","holder":"wsl-project:batch"}
{"t":"paused","on":true}
{"t":"predict","key":"p1","units":{"settle-sites":{"wall":82.7,"w":1.0,"runs":14}}}
{"t":"pong","key":"k9"}
```
- `welcome` comes once the job's own resources are granted, which may be later for a waiting request. It
  gives the job's temporary directory, and for each service `start` (Drover is to start it and hand it
  over) or `use` (another job's is running). A refused `hello` gets `no` in its place.
- **`go` is the whole grant for a unit**: its lanes, its named resources, and its desktop and port if it
  asked. For a tool offered with a least and most width, `w` is the width to use.
- `waiting` and `paused` are for Drover's console; they change nothing in what Drover does.
- **Version.** Warden answers a `hello` whose `v` it does not speak with `no` and the versions it does
  speak; Drover exits as it would with Warden absent, and says why.
- **Draining.** A `hello` to a draining Warden is answered `no` with `why: "draining"`.

## 4. Lookout

```json
{"t":"watch"}
{"t":"pause","id":"J-20261128-0042"}
{"t":"unpause","id":"J-20261128-0042"}
{"t":"budget","n":8}
{"t":"drain"}
```
`watch` is answered by the whole state now and on every change, at most a few times a second:

```json
{"t":"state","budget":12,"used":9,"draining":false,"reclaiming_mb":0,
 "jobs":[{"id":"J-20261128-0042","name":"ide-project:tests","lanes":4,"offered":20,"done":120,"total":172,
 "paused":false,"wait":null,"since":"2026-11-28T14:02:11Z","eta":38}]}
```
A watcher that falls behind is sent the latest state only, and is dropped if its output backs up.

## 5. Rules Drover follows

1. **Start a unit only on `go`.** There is no lane a Drover may use on its own.
2. **Start it at once.** A `go` is not to be saved up; the lanes are counted from the moment it is sent.
3. **Report `done` at once**, with the unit's cases sent before or with it.
4. **Keep a window on offer**, in the order wanted, of units that could start this instant. Do not offer a
   unit whose dependencies have not ended.
5. **Group small work.** A unit is expected to run for at least two clock ticks (design-server 4.4).
6. **Time spent waiting for `go` is not the unit's time.** A unit's timeout clock starts when it runs.
7. **Say when you wait**, on the console: after 60 s with units on offer and none started, and every few
   minutes after, with what Warden's `waiting` says.
8. **If Warden is not there at the start:** say so at once, wait the set time, exit with the code for
   "no Warden".
9. **If Warden is lost during the run** (the pipe closes, or `pong` does not come): end the units, exit
   with that same code. Do not reconnect and resume.

## 6. The other interfaces, owned by Drover

- **Drover and every process it runs**: Droverish, lines with the prefix `@drover ` on the process's
  standard output and input, specified in [../spec/droverish.md](../spec/droverish.md). It is the one
  contract a project meets, with the job file.
- **A Windows Drover and a Linux Drover inside WSL** (a `wsl.exe` channel): the Windows one passes processes
  to start and units to release; the Linux one reports back, and ends everything it started when the
  channel closes.

## 7. Open in this draft

- **The relay** for a job started inside WSL (design-runner 7a) is designed and its whole chain is
  untested.
- **Control messages are open to any process of the user** (design-server 8.3).
- **The size of the offer window**, and whether Warden should ask for more when it has lanes and no
  startable offer.
- **Tokens for a ninja build** are a proposal, untried.
- **Units run again after their process was ended** for another unit's limit (design-runner 5.2): whether
  Drover reports the first, cut-short run to Warden at all, and as what, is not said.

## 8. What changed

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
