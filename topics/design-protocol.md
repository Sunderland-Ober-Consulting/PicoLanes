# Design: the protocol between Drover and Warden

**Draft 7, 2026-12-04: draft 6 brought up to the code.
Approved by the owner on 2026-12-04 ("The draft is approved").** The model it serves is in
[design-server.md](design-server.md); read that first. The client is Drover, the shared runner
([design-runner.md](design-runner.md)). The interface between Drover and the processes it runs is
not here: it is Droverish, specified in [../spec/droverish.md](../spec/droverish.md). Section 8
lists what changed.

**This protocol is not part of the specification.** No project writes against it; only Drover,
Warden and the commands in this repository speak it, and it changes with the code. Its version is
the string `proto-1`.

**How to read it.** Draft 6 was written before any Warden existed. A prototype has since been
built in cuts ([warden-slice.md](warden-slice.md), [services.md](services.md)), and it took some
things another way. Every message below is marked:

- **Built**: the code sends and handles it as written here.
- **Built otherwise**: it exists, and this text now says what the code does; what draft 6 had is
  noted where it is still the intention.
- **Not built**: the design as draft 6 had it. Nothing sends it.

Where this text and the code differ, the code is what was tried: `python/warden/server.py` and
`dispatch.py` for Warden, `python/drover/link.py` and `run.py` for Drover.

| Section | State |
|---|---|
| 1. Shape | Built otherwise: whole messages, not lines; no `drover wait`, no Lookout |
| 2. Drover to Warden | Built: `hello`, `offer` (units, tools with a width, tokens; since release 0.9.3 a build's first tokens `with` its unit), `withdraw`, `done`, `void`, `bye`. Built since release 0.8.0: `stuck`, `unstuck`. Not built: `start` offers, `on`, `up`, `gone`, `cases`, `progress`, `predict`. `ping` is sent by Drover since 2026-12-04. Dropped: `hand` |
| 3. Warden to Drover | Built: `welcome`, `go`, `level`, `block`, `service`, `no`, `waiting` for a `hello`, `pong`, `budget` (since release 0.5.1). Not built: `wanted`, `unwanted`, `idle`, `paused`, `waiting` for an offer, the answer to `predict`. Dropped: `took` |
| 4. Watchers and commands | Built: `watch` (one answer), `drain`, `reload`, the state. Not built: a `watch` that stays open, `pause`, `unpause`, `budget`, `end`, `drover wait` |
| 5. Rules Drover follows | Rules 1, 2, 9 (the broken pipe) and 10 are followed; 3, 4 and 6 in part; 5, 7, 11, 12 and the silent half of 9 are not; 8 was reversed by the owner |
| 6. The other interfaces | Droverish is built and specified. There is no Linux Drover |

## 1. Shape

- **Who speaks it:** Drover, once per job; `python -m drover status`; and `python -m warden` with
  `--stop`, `--reload`, `--abort` and `--background`, which ask a listening Warden for its state
  or give it an order. Lookout, the window, is to speak it and is not built. Nothing else does: a
  tool with a runner of its own (vitest) is a process under Drover and never reaches Warden itself
  (owner, 2026-11-28).
- **Transport:** the Windows named pipe `\\.\pipe\warden.<user>`, or the name in the variable
  `WARDEN_PIPE`; `python -m warden --pipe NAME` names another. Tests and trials use a pipe of
  their own. `python -m drover` has no option for it and goes by the variable.
- **Whole messages, not lines** (built otherwise). Each message is one JSON object in UTF-8, sent
  whole as one message of Python's `multiprocessing.connection` over the pipe, with no newline and
  no key. Draft 6 had lines of JSON ended by a newline, which a Warden in another language would
  want; the prototype took what the standard library gives for nothing. Every object has a field
  `t` naming the message. A receiver ignores fields it does not know.
- **Three verbs carry the work:** Drover **offers** what is ready, Warden says **go** for one, and
  Drover ends the grant: **done**, or **void** if nothing ran.
- **A refusal is `no`** with a `why`, a sentence for the console. A refused offer's `no` carries
  the offer's `k`. A refused `reload` is `reloaded` with `ok` false. Draft 6's `key` field is in
  `ping` and `pong` only.
- **Times** are seconds as decimal numbers, measured by the sender as durations.
- **A unit's name** here is its full name, `namespace/name`: unique within its job and stable from
  run to run. The namespace is by default the name of the unit's process. A plain process is one
  unit, named by the process's name alone.
- **What is not a message is passed over.** Bytes that are not JSON, and JSON that is not an
  object, are dropped in silence by both sides. Warden answers a message from a connection that
  has said no `hello` with `no` ("say `hello` first"), unless it is `hello`, `watch`, `reload`,
  `drain` or `ping`; an unknown `t` from a job's connection is ignored, and so is one from Warden
  at Drover.
- **A fault** (an exception while Warden handles one connection's message) is written to the log
  under `FAULT`, and that connection is closed: the job is then a job that lost its connection
  (owner, 2026-12-02). A fault that cannot be pinned on one connection ends Warden, under
  `CRASHED`, and every Drover sees its pipe break.

## 2. Drover to Warden

### Before `hello`

**Built; not in draft 6.** A run first sends `watch` on the connection it will use, and reads two
things from the state: `draining`, and `temp`, Warden's root of temporary folders.

- If there is no Warden, Drover starts one (`python -m warden --background`) and connects to that
  (owner, 2026-12-02). If the start fails the run exits with code 3.
- If Warden is draining, Drover closes the connection, waits until the pipe has gone, starts the
  next Warden and begins again (owner, 2026-12-04). A drain that begins between this `watch` and
  the `hello` refuses the run, which exits with code 2.
- Drover names its job's folder under the root, `J-` and a stamp, and fills in `{jobdir}` with
  it, since the job file is read before `hello`.

### Opening

```json
{"t":"hello","v":"proto-1",
 "job":{"project":"ide-project","job":"tests","pid":12345,"label":"<project>"},
 "needs":[{"tree":"<project>","wait":false,"mode":"exclusive"},
          {"name":"afd","wait":true,"mode":"shared"}],
 "resources":[{"name":"afd","count":1,"scope":"machine"}],
 "temp":"J-20261204-101502-4f2a","width":null,
 "services":[{"name":"llvm-cache","run":["node","D:/x/server.mjs"],"scope":"machine",
              "version":"3","ready":{"pipe":"\\\\.\\pipe\\llvm-cache"},"hold":60}]}
```
**Built otherwise.** Draft 6's `hello` carried more for the record and the window; the prototype
sends what Warden acts on.

- `v` is the protocol's version, the string `proto-1`. Draft 6 had the number 5.
- `needs`: what the job holds for its whole run. Since release 0.6.0 each has `mode`,
  `exclusive` or `shared`, and Warden holds it so; a Warden before it ignores `mode` and holds a
  place, and one of 0.6.0 reads a need with no `mode` as exclusive.
- `job`: `project` and `job` name the job (`project:job` in the state); `pid` is Drover's process,
  which Warden opens at once so that it can wait for it and, if need be, end it; `label` is the
  job file's root folder, for display.
- `needs` are what the job holds for its whole run, granted all or none before `welcome`: its
  `tree`, as a real path that Warden compares without regard to case, and each project-wide or
  machine-wide name in the header's `needs`. A name of the job's own scope is not sent: the job's
  units pass through it freely. `wait: false` on any one of them asks for a refusal at once if one
  is taken.
- `resources` are the job file's declarations, each with its count and its reach: `job`, `project`
  or `machine`. A name that `needs` or an offer uses and no declaration covers is refused.
- `temp` is the name Drover chose for the job's folder. Warden takes it only if it is a plain
  name beginning `J-` that does not exist yet.
- `width` is the N of `--width N`: the job asks for a block of N lanes (section 3, `block`). Over
  the budget it is refused. Otherwise null.
- `services` are the header's declarations in full, with the program and the folder made into
  full paths by Drover ([services.md](services.md)). Warden starts those that are not running and
  sends `welcome` when all are ready. One that Warden cannot read as a declaration refuses the
  job.

**Not built, and still the intention where a record or the window needs it:** `select` and
`params` (keys of the job's history); `checkout` as a volume serial and a file identity, and the
tree named the same way (the real path that is sent does fold `O:`, a `subst`, onto `D:\OCP`:
checked on 2026-12-04; a file identity would also see through a junction or a hard-linked
folder); `branch` and `commit`; `units`, the total when known (Warden
reads it, and Drover does not send it, so the state's `total` is null); `expect`, the job file's
own estimate; `limits`; `wsl`, which was to make Warden keep a job's exclusive resources for a
time after its Drover had gone.

### Offering

```json
{"t":"offer","units":[
  {"k":101,"unit":"cli/shard 2","w":1,"expect":38.6},
  {"k":102,"unit":"afd/self","w":1,"needs":[["afd","place"]],"sensitive":true,"expect":44},
  {"k":103,"unit":"lint","width":[4,12],"expect":8},
  {"k":106,"token":"build"},
  {"k":107,"unit":"build","w":1},
  {"k":108,"token":"build","with":107},
  {"k":109,"token":"build","with":107}]}
{"t":"withdraw","k":[101]}
```
**Built**, but for process starts.

- An offer lists what could start this instant, in the order Drover would like. Later offers add
  to the end. One made before `welcome` is ignored.
- **`k` numbers the offer**, and is never used twice in a job. `go`, `done`, `void`, `no` and
  `withdraw` name an offer by it. A unit offered again (a retry, an offer withdrawn and made
  again) has a new number, so a `go` that crossed a `withdraw` cannot be taken for the answer to
  the new offer.
- `w` is the weight in lanes, a whole number. **`width`** is a least and a most, for a plain
  process that takes a width once (built otherwise: draft 6 put both in `w`). A least, or a
  weight, above the budget as the offer arrives is answered `no`.
- `needs` are the unit's resources, as pairs of a name and `place` or `shared` (built otherwise:
  draft 6 had objects, with `mode` only when shared). Names the job itself holds are left out. An
  undeclared name is answered `no`.
- `expect` is the unit's expected time, when it has one: the allowance is charged by it, and a
  unit let through on a kept lane must have one.
- `sensitive` marks a timing-sensitive unit: no lane is granted over budget while it runs. It
  does nothing else.
- **`token`** offers one more lane for a ninja build that is running (design-server 4.5), named
  by the build's process. Its `go` lets Drover put one token into the build's semaphore.
- **`with`** on a token (since release 0.9.3; the owner's choice of 2026-12-04) names
  the `k` of the build's own unit, offered in the same message: the build's first tokens,
  the budget less one of them. Such a token is no offer of a running build while its unit
  waits: it is not granted, counts for no share and gets no `level`. Those Warden grants in
  the pass that grants the unit are named in the unit's `go`; the others stand on offer and
  are granted like any token. They end with the unit: a `withdraw`, a `done` or a `void` of
  the unit takes its tokens with it, on offer or granted. One whose unit is not on offer is
  answered `no`. This is so that the tokens lie in the semaphore before ninja starts, which
  looks there as it starts and then not until an edge ends (`ninja-build-flake.md`).
- `withdraw` takes offers back (a dependency failed, the build has enough). It has no answer. An
  offer already granted is left as it is; a `go` that crossed the `withdraw` is voided by Drover.
- **Not built: `start`**, with `copy`, `desktop`, `port` and `holds`: the start of a process, or
  of a further copy, offered and granted like a unit, since loading it is work. Today a copy
  starts unasked and its loading is not counted. What a plain process `holds` is sent among its
  unit's needs; on a Droverish process `holds` is not honoured, with a warning.
- **Not built: `on`**, the process a unit will run in.

### The end of a grant

```json
{"t":"done","k":101,"result":"pass","wall":38.1}
{"t":"done","k":106}
{"t":"void","k":105,"ran":null}
{"t":"void","k":107,"ran":3.2}
{"t":"void","k":108}
```
- **`done`** (built otherwise) frees the unit's lanes and resources. `result` is `pass`, `fail`,
  `skip` or `error`, as in the spec, and Warden does not read it; `wall` corrects what the `go`
  charged to the allowance. For a token it says that Drover has the token back, and has `k`
  alone. Not sent, and wanted once there is an account: `cpu`, which limit ended a unit
  (`limit`), and which try it was.
- **`void`** (built) frees what `done` frees: the unit did not run, or what ran does not count.
  It undoes the `go`: the charge to the allowance is given back, and the job's turn for a
  resource and its place in the order are as they were. With a `ran` that is not null, for a
  unit that was cut short, the job is charged for that time and nothing is put back. Its uses: a
  `go` for a unit that was withdrawn or is no longer waiting; a `go` for a unit whose copy has
  died or is full; a plain process that could not be started; a `go` for a token whose build has
  ended; and each unit that was cut short because its process was ended for another unit's
  limit, which Drover then offers again. Draft 6's `why` is not sent.
- **`bye`** (built otherwise), `{"t":"bye"}`, ends the job in good order; it carries no result. A
  connection that closes without it is a job that died: Warden keeps what the job held until
  its process has exited, and ends that process after the grace (design-server 8.2).
- **Not built: `up`** (a started process has listed: the lane of its start is free) and
  **`gone`** (a process has exited: what it held is free). Both belong to `start` offers.
- **`stuck`** and **`unstuck`** (built since release 0.8.0),
  `{"t":"stuck"}` and `{"t":"unstuck"}`, by which Warden's search for a cycle goes
  (design-server section 5). They name the job, never a process: `stuck` says that for a
  second nothing of the job has run and nothing of it can start but by the grant of a unit on
  offer; `unstuck` that this is over. They have no answer.

### The account

**Not built.** Nothing of the account reaches Warden: test cases and CPU time are in the run's
`result.json`, and progress is on Drover's console and in the log. As designed:

```json
{"t":"cases","unit":"src/cpu/alu.test.ts","cases":[
  {"name":"adc sets carry","result":"pass","wall":0.004},
  {"name":"daa after sub","result":"fail","wall":0.011,"msg":"expected 0x99, got 0x9f","at":"alu.test.ts:212"}]}
{"t":"progress","unit":"scenarios/chunk 2","n":5,"of":17,"text":"tour-open-file"}
```
- `cases` carries the account of test cases (design-server section 6), in batches of any size,
  before or with the unit's `done`.
- `progress` passes on the latest a unit said about itself, or what Drover read from a ninja
  build. At most a few a second for a job. It is for the window only.
- A unit's log is not sent: Drover keeps logs.

### Services

**Dropped: `hand` and `took`.** Draft 6 had Drover start a service suspended and hand it to
Warden. A process never leaves the job object it was created in (`cdr-platform.md`, P1,
measured), and the owner reversed the decision on 2026-12-02: Warden starts services, from the
declarations in `hello`.

### Questions and liveness

- **`ping`** with a `key` is answered by `pong` with that `key`, on any connection (built in
  Warden). Every Drover pings every 5 s, with the keys `p1`, `p2` and so on, and waits out a
  silent Warden (rule 9; built 2026-12-04). Drover takes any message of Warden's as its
  answer.
- **Not built: `predict`**, which was to return the recorded time and weight of every unit Warden
  knows for this project and job. There is no history.

## 3. Warden to Drover

```json
{"t":"welcome","v":"proto-1","id":"J-42","budget":12,"block":null,
 "temp":"C:\\lt\\J-20261204-101502-4f2a",
 "services":[{"name":"llvm-cache","differs":["cwd"],"env":{}}]}
{"t":"waiting","for":"afd","holder":"wsl-project:all"}
{"t":"waiting","for":"service llvm-cache","why":"starting"}
{"t":"go","k":101,"w":1}
{"t":"go","k":103,"w":6}
{"t":"go","k":107,"w":1,"tokens":[108,109]}
{"t":"level","token":"build","most":5,"spare":true}
{"t":"block","lanes":10}
{"t":"service","name":"llvm-cache","gone":true,"why":"it ended by itself with code 1"}
{"t":"no","why":"busy","for":"<project>","holder":"ide-project:tests"}
{"t":"no","k":109,"why":"weight 14 is above the budget of 12"}
{"t":"pong","key":"k9"}
```
- **`welcome`** (built otherwise) comes once the job's services are ready and its own resources
  are granted, which may be later. `id` is `J-` and a count that begins anew with each Warden.
  `budget` is the budget, or the block's lanes for a job of fixed width; Drover sets its window
  of offers and its count of tokens by it. `temp` is the full path of the job's folder, or null
  if Warden did not take the name; when it is the folder Drover named, Warden removes it after
  the job and Drover does not. `services` lists each shared service that was started from a
  declaration differing from this job's: its name, the fields that differ, and the `env` it
  started with (owner, 2026-12-04). Drover keeps the list and does not use it yet. Draft 6 had a
  map saying `start` or `use` for each service. `first_tokens` is true from a Warden that
  takes tokens offered `with` a unit; under one that does not say it, Drover refuses a job
  that has a ninja build, with exit code 2, and runs any other.
- **`waiting`** says what the job waits for before its `welcome`: a
  resource and its holder, or a service and why. It is sent again when that changes. It is for
  Drover's console. **Since release 0.7.0 it is sent to a welcomed job too,** with no `k`: when
  the job has units on offer and none running, `{"t":"waiting","for":NAME,"holder":JOB}`, where
  `for` is a resource's name or `lanes`, sent when that changes. Drover says it about a minute
  into a wait and at the job's wait limit. An older Drover ignores it.
- **`go` is the whole grant** (built): `w` lanes, always given, and the named resources that
  were asked for. For a plain process offered with a `width`, `w` is the width to use. Not built:
  a desktop and a port in it. For a ninja build's unit, `tokens` lists the tokens offered
  `with` it that were granted in the same pass; none has a `go` of its own.
- **`level`** (built) tells Drover two things about a build's tokens, and is sent when either
  changes; a later one replaces an earlier. `most` is the most tokens the build may have out:
  Drover takes back without waiting what lies in the semaphore above it, waits on the semaphore
  for the rest, and says `done` for each. `spare` says that lanes are wanted: while it is true
  Drover gives back every token that ninja has passed over at an edge's end. When `spare` goes
  from false to true, Warden drops every token offer of that build that it has not granted, and
  Drover forgets them. What sets both is in design-server 4.5.
- **`block`** (built; not in draft 6) tells a job of fixed width that its block of lanes is
  granted, whole. It is sent once. The job's units start on `go` as always, inside the block.
- **`service`** (built; not in draft 6) tells each job that uses a service that it has ended by
  itself. Drover warns and goes on; the service is not started again for those jobs.
- **`no` for a `hello`** (built): Warden is stopping; it speaks another version (with `speaks`,
  the versions it does speak); the width is over the budget; a need is not declared; a service
  is not a declaration Warden can read, or did not start, or was not ready in time; a resource is
  taken and the job would not wait (`why` is `busy`, with `for` and `holder`). Drover exits with
  code 2, also for the version, where draft 6 had it exit as with Warden absent.
- **`no` for an offer** (built in part) refuses it for good: its weight is above the budget as
  the offer arrives (since release 0.5.1: above the largest budget in force since the job's
  `welcome`, or above the block of a job of fixed width), or it names a resource that is not declared. The unit is then not run, with
  that reason; it is not a failed test. A `no` for a token drops that offer. Built since
  release 0.8.0: the refusal of the offers of a job that closed a cycle
  of holders, `{"t":"no","k":110,"why":"cycle","cycle":[...]}`, as in the example below.
- `block`, `service` and `level` have no answer.
- **Draining** (built otherwise). A `hello` to a Warden that is stopping is answered `no`. A job
  that was waiting for its `welcome` when the stop began is not refused: it is let in and seen
  out. Drover asks first and waits for the next Warden ("Before `hello`"), so the refusal is met
  only in the instant between.

**Not built:**

```json
{"t":"wanted","name":"ide","by":"docs:ide-lanes"}
{"t":"unwanted","name":"ide","by":"docs:ide-lanes"}
{"t":"idle","why":"paused"}
{"t":"paused","on":true}
{"t":"go","k":104,"desktop":{"slot":41,"name":"warden-7f3a-41"},"port":51734}
{"t":"no","k":110,"why":"cycle","cycle":["docs:ide-lanes ide-forms holds ide, waits for sound",
                                        "docs:audio player holds sound, waits for ide"]}
{"t":"waiting","k":102,"for":"afd","holder":"wsl-project:batch"}
{"t":"waiting","k":111,"for":"lanes","kept":7,"of":10}
{"t":"waiting","k":112,"for":"budget","n":8}
{"t":"predict","key":"p1","units":{"settle-sites":{"wall":82.7,"w":1.0,"runs":14}}}
```
- **`budget`** (built in release 0.5.1; owner, 2026-12-04: "Yes, tell them") tells Drover of
  a changed budget: `{"t":"budget","n":8}`. The budget changes by `reload` only; Warden's
  dispatch goes by the new figure at once, and every welcomed job is sent this message, but
  a job of fixed width, which keeps its block. Drover's window of offers and its count of
  tokens go by it from then on. A Drover of an earlier release ignores the message.
- **`wanted`** and **`unwanted`** tell a job that another waits for a resource one of its
  processes holds, and take that back; **`idle`** tells Drover to close every copy that has no
  unit, when its job has been paused for longer than the setting; **`paused`** is for the
  console. There is no pause.
- **`waiting` for an offer** was to be sent once, the first time the offer is passed over for
  something other than a lane, and to take the offer out of Drover's window (rule 4). What a
  job's units wait for is in the state, and `status` prints it; Drover's console does not.

## 4. Watchers and commands

```json
{"t":"watch","once":true}
{"t":"drain"}
{"t":"reload"}
```
- **`watch`** (built otherwise) is answered by the state now, and nothing more; `once` is sent
  and not read. `python -m drover status` prints the state as text, and `status --watch` asks
  again each second. Draft 6 had a `watch` without `once` answered on every change; that is for
  Lookout and is not built.
- **`drain`** (built) is what `python -m warden --stop` sends (owner, 2026-12-04: `--stop` winds
  down). Warden answers `{"t":"draining","jobs":N,"pid":P}`, takes no new job, lets those it has
  finish, and exits when the last has gone; its services end with it. The command waits for
  that. It cannot be taken back.
- **`reload`** (built; not in draft 6) is what `python -m warden --reload` sends. Warden reads
  its settings file again and answers `{"t":"reloaded","ok":true,"settings":PATH,
  "changes":[...],"notes":[...],"budget":N,"grace":S}`, or `ok` false and a `why` when it has no
  settings file or cannot use it. The budget and the grace change at once; a changed `temp` is
  noted and waits for the next start.
- **`python -m warden --abort`** sends no order: it reads Warden's process from the state and
  ends it, and every job with it.

```json
{"t":"state","v":"proto-1","budget":12,"used":9,"peak":12,"draining":false,
 "temp":"C:\\lt","pid":74536,"log":"...\\Lanes\\warden.log","settings":"...\\Lanes\\warden.json",
 "jobs":[{"id":"J-42","name":"ide-project:tests","label":"<project>","pid":12345,
   "temp":"C:\\lt\\J-...","connected":true,"welcomed":true,"ends_in":null,
   "block":null,"has_block":false,"lanes":4,"offered":20,"running":["cli/shard 2"],
   "done":120,"total":null,"wait":{"for":"afd","holder":"wsl-project:all"},
   "builds":{"build":{"out":3,"most":5}},"holds":["<project>"],"for":61.3}],
 "services":[{"name":"llvm-cache","key":"m|llvm-cache","state":"up","pid":2345,"version":"3",
   "users":["J-42"],"ends_in":null,"log":"...","for":300.1}],
 "leaving":[],"left":[]}
```
- **Since release 0.5.0 the state also has `release` and `spec`**, Warden's release and the
  version of the specification it was written for (not in the example above). They are the
  one part of this protocol that a project can reach, through `python -m drover status
  --json`, which is specified (`spec/README.md`, "Which Warden is running"). An older Warden
  has neither.
- **The state** (built otherwise). At the top: the budget, the lanes in use and the most so far,
  whether Warden is stopping, its root of temporary folders, its process, its log and its
  settings file, the services, and the folders it is removing (`leaving`) or could not remove
  (`left`).
- For a job: `connected` and `welcomed`; `ends_in`, the seconds until a Drover whose connection
  is gone is ended; `block` and whether it is granted; the lanes in use, the offers that stand,
  the units running by name; `wait`, what it waits for and who holds it (`lanes` when it is a
  lane); each build's tokens out and its level; what it holds for its run; and `for`, the
  seconds since its `hello`.
- Not in it, and in draft 6: lanes over the budget, megabytes being reclaimed, the lanes kept
  for a wide unit and for whom, a job's checkout, whether it is paused, and its expected end.

**Not built:**

```json
{"t":"pause","id":"J-42"}
{"t":"unpause","id":"J-42"}
{"t":"budget","n":8}
{"t":"end","id":"J-42"}
```
- `pause` and `unpause`: the dispatch rules have a pause, and nothing reaches it.
- `budget` as an order: the budget is the owner's setting, changed in the file and by `reload`.
- `end`, for a job whose connection is gone and whose Drover has not exited: Warden ends such a
  process by itself after the grace, and nothing asks for it earlier.
- `python -m drover wait ID`, which was to watch until a job is gone.
- A watcher that falls behind: there is nothing to fall behind.

## 5. Rules Drover follows

Each as designed, with what the runner does.

1. **Start a unit only on `go`.** There is no lane a Drover may use on its own. *Followed for
   units and tokens. A copy of a process starts unasked.*
2. **Start it at once, or void it at once.** A `go` is not to be saved up; the lanes are counted
   from the moment it is sent, until `done` or `void`. *Followed.*
3. **Report `done` at once**, with the unit's cases sent before or with it. Report `up` when a
   started process has listed, and `gone` when a process has exited. *`done` is sent at once;
   the rest is not built.*
4. **Keep a window on offer**, in the order wanted, of what could start this instant: at least
   as many as the budget, not counting offers Warden has reported as `waiting`. Do not offer a
   unit whose dependencies have not ended, and never have more units of one process on offer
   than its copies have room for. *Built otherwise: the window is twice the budget and counts
   only units that need no resource; units that need one are all on offer. Dependencies and a
   copy's room are respected.*
5. **Group small work.** A unit is expected to run for at least two clock ticks (design-server
   4.6). *Not done by the runner; `python -m drover try` notes a unit shorter than that.*
6. **Time spent waiting for `go` is not the unit's time.** A unit's timeout clock starts when it
   runs. The job's wait clock runs while the job has no grant open, and stands still while the
   job is paused or Warden is silent (design-server 4.7). *Followed, but for the pause, which
   is not built.*
7. **Say when you wait**, on the console: after 60 s with units on offer and none started, and
   every few minutes after, with what Warden's `waiting` says. *Not built. Only what a `hello`
   waits for is printed.*
8. **If Warden is not there at the start, start one** (owner, 2026-12-02: "Option 2, with the
   settings file"), and wait out one that is stopping (owner, 2026-12-04). Exit with code 3 only
   if none can be started. *Followed. Draft 6 had: say so, wait the set time, exit.*
9. **If the pipe closes during the run:** end the units, exit with code 3. Do not reconnect and
   resume. *Followed.* **If Warden is silent and the pipe is whole** (no `pong` for 10 s,
   measured after reading everything that waits in the pipe): say so, let running units run, and
   end the job only when the pipe closes or the silence has lasted the set time, 5 minutes by
   default (design-server 8.1; owner, 2026-11-29). *Followed; the exit code is 3.*
10. **Keep a build's tokens to its `level`**, and while `spare` is true give back each token
    that ninja has passed over. Offer tokens by the build's use: the budget less one at its
    start; at a status line, as many again as are in use, and one, if every token out is in use;
    and if one lies unused, withdraw the token offers that stand (design-server 4.5).
    *Followed, with three things the rule does not have (warden-slice, the second cut): "passed
    over" is reckoned from two status lines; a build that has printed nothing for half a second
    while lanes are wanted has its unused tokens taken out and counted; and a job's own waiting
    units come before its build's tokens.*
11. **Never block.** What Drover sends is queued in its own memory and sent by a thread of its
    own, so a Warden that does not read holds nothing up. Every wait has a limit, a start that
    has not listed within its limit is ended, and a watchdog ends the process if ending the job
    takes more than a few seconds. *Followed since releases 0.7.0 and 0.7.1 for the wait for
    `welcome` and the sends. The watchdog is built since release 0.7.4:
    each step of ending a job has 15 s (design-server 8.2). A Drover whose main loop hangs is
    ended by Warden: once its connection is gone, or after 5 minutes without a word from a
    Drover that has pinged.*
12. **Say when you are stuck.** When everything left for a process, or for the job, waits on a
    resource, say `stuck`; when that is over, `unstuck`. A unit that waits for a resource does
    not take up its copy's room: offer the units behind it. *`stuck` and `unstuck` are built
    for the job, since release 0.8.0; Drover leaves it to Warden to know what
    its units wait for. Not built: for a process; and a unit on offer that waits for a
    resource does take up its copy's room.*

## 6. The other interfaces, owned by Drover

- **Drover and every process it runs**: Droverish, lines with the prefix `@drover ` on the
  process's standard output and input, specified in [../spec/droverish.md](../spec/droverish.md).
  It is the one contract a project meets, with the job file.
- **A Windows Drover and a Linux Drover inside WSL** (a `wsl.exe` channel): **not built.** The
  runner starts each process that has `"host": "wsl"` through a `wsl.exe` of its own, and no
  Drover runs on the Linux side of a job started on Windows (design-runner section 7).

## 7. Open in this draft

- **Lines or whole messages.** The prototype's framing is Python's. A Warden in another
  language, or a Lookout that is not Python, needs the lines of draft 6 or this framing written
  down byte for byte. Not chosen, with Warden's language.
- **The budget is not told.** Settled in release 0.5.1: the `budget` message of section 3.
- **A block and a wide unit.** An offer is refused when its weight is above the budget. In a job
  of fixed width, a unit wider than the block and within the budget is neither refused nor ever
  granted. Read in the code on 2026-12-04, not tried. Settled in release 0.5.1: it is
  refused at the offer.
- **A second `hello` on one connection** makes a second job. Not tried.
- **The token messages were sent across a pipe on 2026-12-01**, by the prototype's second cut
  ([warden-slice.md](warden-slice.md)), with a stand-in ninja and with ninja 1.13.2. Rule 10's
  "passed over" is reckoned there from two status lines, since Drover cannot see into the
  semaphore.
- **A job started inside WSL** runs alone: a Linux process cannot open the pipe, and the relay of
  design-runner 7a is not built.
- **Orders are open to any process of the user** (design-server 8.3): today `drain` and
  `reload`, and through `hello` the start of a service outside the app
  ([services.md](services.md), "Known and accepted").
- **A cancel for one unit**, which the design survey found in Bazel's protocol, is not here.
- **What Drover selected** is never told to a process (V4, Z1): a matter for Droverish, not for
  this protocol.

## 8. What changed

**Draft 7** (2026-12-04): the text brought up to the prototype, with no new design. Every message
is marked built, built otherwise or not built. Changed to what the code does: whole messages in
place of lines; the version `proto-1`; `hello` (what `job` carries, `needs` by path and by name,
`temp`, `width`, `services`); `width` beside `w` in an offer, and `needs` as pairs; `done`,
`void` and `bye` with fewer fields; `welcome` (`block`, `services` as a list of differences, the
`id`); `watch` answered once; the state. Added: the `watch` before `hello`, `block`, `service`,
`reload` and `reloaded`, the answer to `drain`, what happens to a message that is not one, and a
fault. Dropped: `hand` and `took`. Rule 8 is the owner's reversal of 2026-12-02. Section 7 has
four points that the comparison with the code turned up.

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
