# Design: the protocol between Drover and Warden

**Approved by the owner.** The model it serves is in
[design-server.md](design-server.md); read that first. The client is Drover, the shared runner
([design-runner.md](design-runner.md)). The interface between Drover and the processes it runs is
not here: it is Droverish, specified in [../spec/droverish.md](../spec/droverish.md).

**This protocol is not part of the specification.** No project writes against it; only Drover,
Warden and the commands in this repository speak it, and it changes with the code. Its version is
the string `proto-1`.

**How to read it.** Every message below is marked:

- **Built**: the code sends and handles it as written here.
- **Built otherwise**: it exists, and this text says what the code does.
- **Not built**: the design. Nothing sends it.

Where this text and the code differ, the code is what was tried: `python/warden/server.py` and
`dispatch.py` for Warden, `python/drover/link.py` and `run.py` for Drover.

| Section | State |
|---|---|
| 1. Shape | Built otherwise: whole messages, not lines; no `drover wait`, no Lookout |
| 2. Drover to Warden | Built: `hello`, `offer` (units, tools with a width, tokens, a build's first tokens `with` its unit), `withdraw`, `done`, `void`, `bye`, `stuck`, `unstuck`, `ping`, `units`, `drop`, `sated` (since release 0.20.1). Not built: `start` offers, `on`, `up`, `gone`, `cases`, `progress`, `predict`. Dropped: `hand` |
| 3. Warden to Drover | Built: `welcome`, `go`, `level`, `service`, `no`, `waiting`, `pong`, `budget`. Not built: `wanted`, `unwanted`, `idle`, `paused`, `waiting` for an offer, the answer to `predict`. Dropped: `took` |
| 4. Watchers and commands | Built: `watch` (one answer, and one that stays open, which is specified in `spec/monitor.md`), `drain`, `reload`, the state. Not built: `pause`, `unpause`, `budget`, `end`, `drover wait` |
| 5. Rules Drover follows | Rules 1, 2, 8, 9 and 10 are followed; 3, 4, 6, 11 and 12 in part; 5 and 7 are not |
| 6. The other interfaces | Droverish is built and specified. There is no Linux Drover |

## 1. Shape

- **Who speaks it:** Drover, once per job; `python -m drover status`; and `python -m warden` with
  `--stop`, `--reload`, `--abort` and `--background`, which ask a listening Warden for its state
  or give it an order. Lookout, the window, speaks it, as a monitor (`spec/monitor.md`). Nothing else does: a
  tool with a runner of its own (vitest) is a process under Drover and never reaches Warden
  itself.
- **Transport:** the Windows named pipe `\\.\pipe\warden.<user>`, or the name in the variable
  `WARDEN_PIPE`; `python -m warden --pipe NAME` names another. Tests and trials use a pipe of
  their own. `python -m drover` has no option for it and goes by the variable.
- **Whole messages, not lines** (built otherwise). Each message is one JSON object in UTF-8, sent
  whole as one message of Python's `multiprocessing.connection` over the pipe, with no newline and
  no key. The design is lines of JSON ended by a newline, which a Warden in another language
  would want (section 7). Every object has a field `t` naming the message. A receiver ignores
  fields it does not know.
- **Three verbs carry the work:** Drover **offers** what is ready, Warden says **go** for one, and
  Drover ends the grant: **done**, or **void** if nothing ran.
- **A refusal is `no`** with a `why`, a sentence for the console. A refused offer's `no` carries
  the offer's `k`. A refused `reload` is `reloaded` with `ok` false. The field `key` is in `ping`
  and `pong` only.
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
  under `FAULT`, and that connection is closed: the job is then a job that lost its connection.
  A fault that cannot be pinned on one connection ends Warden, under `CRASHED`, and every Drover
  sees its pipe break.

### How it changes

Pins move by project, and one Warden serves them all, so the two programs are seldom of one release.

- **`proto-1` is never changed.** Warden refuses a `hello` with any other `v`, so a new one would stop
  every project whose pin has not moved. The protocol grows by members and messages, which a receiver
  that does not know them passes over. One that has to know whether the other side does is told by a
  member: `sated` in `welcome`, `stop` in `hello`.
- **Warden carries the past, and Drover little of it.** The newest Warden installed serves every pin,
  so Warden reads and answers every Drover from the floor in `python/tests/skew.txt` on. Drover
  provides for no Warden before release 0.20 (the owner, 2026-12-18).
- **Nothing a job file can say needs a Warden newer than that** (looked at 2026-12-19, at release
  0.22.0): the newest field that is Warden's work is `port`, of 0.18. Of what came since 0.20.0,
  Drover goes by two things in what Warden says, and each has its older way: without `sated` it
  sends none, and without `width` a job with `--width N` has a block, as it then says. So a run under
  an older Warden is warned and not refused (`spec/README.md`, "Which Warden is running"). A field
  that does need a newer one says in `spec/CHANGES.md` what a run does without it.
- **What only an old Drover reads goes when the floor has passed it.** The floor is raised at the
  owner's word ([releasing.md](releasing.md), "The check"), and is no newer than the release in
  `python/tests/bootstrap.txt`, whose Drover runs this repository's own tests under the machine's
  Warden. It is at 0.21.13 (the owner, 2026-12-19, "Raise the floor"), and five members of `welcome`
  went with it: `first_tokens`, `service_lanes`, `units`, `system_load` and `timing`, which Drovers up
  to 0.21.0 read. Under a Warden without them such a Drover refuses a job with a ninja build.
  **Next to go,** once the floor is at 0.22.0: `budget` in `welcome` as the job's width, which Drovers
  up to 0.21.15 go by.

`--skew` runs one small job both ways for each release from the floor on (`python/tests/skew.py`). It
shows that the two understand each other, and not that each feature works between them.

## 2. Drover to Warden

### Before `hello`

**Built.** A run first sends `watch` on the connection it will use, and reads two things from the
state: `draining`, and `temp`, Warden's root of temporary folders.

- If there is no Warden, Drover starts one (`python -m warden --background`) and connects to that.
  If the start fails the run exits with code 3.
- If Warden is draining, Drover closes the connection, waits until the pipe has gone, starts the
  next Warden and begins again. A drain that begins between this `watch` and the `hello` refuses
  the run, which exits with code 2.
- Drover names its job's folder under the root, `J-` and a stamp, and fills in `{jobdir}` with
  it, since the job file is read before `hello`.

### Opening

```json
{"t":"hello","v":"proto-1",
 "job":{"project":"app","job":"tests","pid":12345,"label":"C:/src/app"},
 "needs":[{"tree":"C:\\src\\app","wait":false,"mode":"exclusive"},
          {"name":"afd","wait":true,"mode":"shared"}],
 "resources":[{"name":"afd","count":1,"scope":"machine"}],
 "temp":"J-20261204-101502-4f2a","width":null,
 "services":[{"name":"llvm-cache","run":["node","D:/x/server.mjs"],"scope":"machine",
              "version":"3","ready":{"pipe":"\\\\.\\pipe\\llvm-cache"},"hold":60}]}
```
**Built otherwise.** It sends what Warden acts on.

- `v` is the protocol's version, the string `proto-1`.
- `job`: `project` and `job` name the job (`project:job` in the state); `pid` is Drover's process, which has to be the one at the
  pipe's other end (since release 0.35.0: any other is answered `no`),
  which Warden opens at once so that it can wait for it and, if need be, end it; `label` is the
  job file's root folder, for display; `session`, if there is one, is the id of the Claude session the
  run was started from, by `CLAUDE_CODE_SESSION_ID` in Drover's own environment, for
  the snapshots of what kept the machine busy (`brake.md` section 9).
- `needs` are what the job holds for its whole run, granted all or none before `welcome`: its
  `tree`, as a real path that Warden compares without regard to case, and each project-wide or
  machine-wide name in the header's `needs`. Each has `mode`, `exclusive` or `shared`, and Warden
  holds it so; a need with no `mode` is exclusive. A name of the job's own scope is not sent: the
  job's units pass through it freely. `wait: false` on any one of them asks for a refusal at once
  if one is taken.
- `resources` are the job file's declarations, each with its count and its reach: `job`, `project`
  or `machine`. A name that `needs` or an offer uses and no declaration covers is refused.
- `temp` is the name Drover chose for the job's folder. Warden takes it only if it is a plain
  name beginning `J-` that does not exist yet.
- `width` is the N of `--width N`: the job is to have at most N lanes at once. Otherwise null.
- `services` are the header's declarations in full, with the program and the folder made into
  full paths by Drover ([services.md](services.md)). Warden starts those that are not running and
  sends `welcome` when all are ready. One that Warden cannot read as a declaration refuses the
  job.
- `launchers`, `true`, asks Warden to look for the Python install manager's launchers and to tell of
  each (`launcher`, section 3), so that Drover need not (`llvm-cache.md` section 8h).
- `ports` (since release 0.18.0) is how many ports the job wants for its run: one for each copy
  of each process that says `"port": true` ([ports.md](ports.md)).

**What the job has to run** (built; `session.py`, `say_units`;
`server.py`, `_units`, `_dropped`, `Job.picture`; [monitor-api.md](monitor-api.md) section 6).
It is for Warden's picture of the queue and no part of dispatch.

```json
{"t":"hello", "processes":[{"name":"build","plain":true,"after":[]},{"name":"petest","plain":false,"after":["build"]}]}
{"t":"units","process":"petest","units":[{"unit":"petest/ca-afd-gcc","w":1,"expect":40,"needs":[["afd","place"]],"after":["ca-base"]}]}
{"t":"drop","units":["petest/ca-old"],"why":"it follows petest/ca-base, which did not pass"}
{"t":"drop","processes":["scenarios"],"why":"it follows build, which did not pass"}
```
- `processes` in `hello` are the processes the run selected. A Drover that sends none is one
  from before this, and Warden works out nothing for its job.
- `units` is sent once for a process, when it has listed (a plain process at once): its
  selected units that are still to run, as listed. A long list comes in several messages of at
  most 500 units, all but the last with `"more": true`.
- `drop` names units that will never be offered, and processes that will never list.
- Drover sends `units` and `drop` to every Warden: none before 0.20 is provided for (owner,
  2026-12-18).
- `sated` (`token`, `uses`) says that a build holds lanes it does not use and uses `uses`
  tokens; with `uses` null, that it uses more than that again. Warden then counts the job for
  what it uses and not for an even share ([build-wants.md](build-wants.md)). Drover sends it
  only to a Warden whose `welcome` says `"sated": true`. It holds until the build's unit is offered
  again: a retry is a new build, and is told its level anew.
- `ports` (`a`, `n`) asks for `n` ports while the job runs, and `ports_back` (`ports`) returns some (since release 0.41.0;
  [ports.md](ports.md) section 1a). The answer is `ports`, with the same `a` and a list, or null and `why`. Drover sends neither to
  a Warden whose `welcome` does not say `"more_ports": true`.
- `done` carries `cpu`, the CPU seconds of the try that ended, where Drover measured them
  (Windows only).

**Not built, and still the intention where a record or the window needs it:** `select` and
`params` (keys of the job's history); `checkout` as a volume serial and a file identity, and the
tree named the same way (the real path that is sent does fold `S:`, a `subst`, onto `C:\src`; a
file identity would also see through a junction or a hard-linked folder); `branch` and `commit`;
`units` as a count in `hello` (the total comes another way, below); `expect`, the job file's own estimate; `limits`; `wsl`, which was to make
Warden keep a job's exclusive resources for a time after its Drover had gone.

**From one Warden to another** (since release 0.22.1; [replace-under-jobs.md](replace-under-jobs.md)):

```json
{"t":"hello","moves":true}
{"t":"hello","moves":true,"age":812.4,"resume":{"id":"J-42","since":811.9,"ports":[],"done":120,"cpu":340.1,
 "grants":[{"k":101,"unit":"cli/shard 2","w":1,"got":1,"ran":12.3},
           {"k":109,"token":"build","got":1,"ran":80.0,"with":107}]}}
```
- `moves` says that the Drover can go to another Warden. One that does not say it keeps its Warden from
  being replaced under it.
- `age` is the seconds since the job's first `hello`. `resume` is of a job that had begun: its `id`, the
  seconds since its `welcome`, its ports, and its `grants`, each as its offer said it with the lanes it
  `got` and the seconds it `ran`. The answer is a `welcome`, at once. Then come `units` of every process,
  those that are over with `over` (their result, or `dropped`), and the offers that stood.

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
  process that takes a width once. A least, or a weight, above the budget as the offer arrives
  is answered `no`.
- `needs` are the unit's resources, as pairs of a name and `place` or `shared`. Names the job
  itself holds are left out. An undeclared name is answered `no`.
- `expect` is the unit's expected time, when it has one: the allowance is charged by it, and a
  unit let through on a kept lane must have one.
- `sensitive` marks a timing-sensitive unit: no lane is granted over budget while it runs. It
  does nothing else.
- **`token`** offers one more lane for a ninja build that is running (design-server 4.5), named
  by the build's process. Its `go` lets Drover put one token into the build's semaphore.
- **`with`** on a token names the `k` of the build's own unit, offered in the same message: the
  build's first tokens, the budget less one of them. Such a token is no offer of a running build
  while its unit waits: it is not granted, counts for no share and gets no `level`. Those Warden
  grants in the pass that grants the unit are named in the unit's `go`; the others stand on
  offer and are granted like any token. They end with the unit: a `withdraw`, a `done` or a
  `void` of the unit takes its tokens with it, on offer or granted. One whose unit is not on
  offer is answered `no`. This is so that the tokens lie in the semaphore before ninja starts,
  which looks there as it starts and then not until an edge ends (`ninja-build-flake.md`).
- `withdraw` takes offers back (a dependency failed, the build has enough). It has no answer. An
  offer already granted is left as it is; a `go` that crossed the `withdraw` is voided by Drover.
- **Not built: `start`**, with `copy`, `desktop` and `holds` (a port is held for the job's run
  instead, given in `welcome`: [ports.md](ports.md)): the start of a process, or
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
  limit, which Drover then offers again.
- **`bye`** (built otherwise), `{"t":"bye"}`, ends the job in good order; it carries no result. A
  connection that closes without it is a job that died: Warden keeps what the job held until
  its process has exited, and ends that process after the grace (design-server 8.2).
- **Not built: `up`** (a started process has listed: the lane of its start is free) and
  **`gone`** (a process has exited: what it held is free). Both belong to `start` offers.
- **`stuck`** and **`unstuck`** (built), `{"t":"stuck"}` and `{"t":"unstuck"}`, by which
  Warden's search for a cycle goes (design-server section 5). They name the job, never a
  process: `stuck` says that for a second nothing of the job has run and nothing of it can start
  but by the grant of a unit on offer; `unstuck` that this is over. They have no answer.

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

**Dropped: `hand` and `took`.** Warden starts services, from the declarations in `hello`. Drover
cannot start one and hand it over: a process never leaves the job object it was created in
(measured).

### Questions and liveness

- **`ping`** with a `key` is answered by `pong` with that `key`, on any connection (built).
  Every Drover pings every 5 s, with the keys `p1`, `p2` and so on, and waits out a silent
  Warden (rule 9). Drover takes any message of Warden's as its answer.
  **Drover's `ping` has `cpu`** where something runs whose time it knows (the owner, 2026-12-30): a list of
  [`k`, CPU seconds of the present try]. Warden counts it in the job's `cpu` until that `k` ends or the next
  ping says otherwise, and `done` then says the whole. It costs no wake more, and an earlier Warden ignores it.
  Units inside WSL are not in it: their time is read only for a limit's sake, and at their end.
- **Not built: `predict`**, which was to return the recorded time and weight of every unit Warden
  knows for this project and job. The times are in `welcome` (`times`); no weight is recorded.

## 3. Warden to Drover

```json
{"t":"welcome","v":"proto-1","id":"J-42","budget":12,"width":null,"lanes":12,
 "temp":"C:\\lt\\J-20261204-101502-4f2a",
 "services":[{"name":"llvm-cache","differs":["cwd"],"env":{}}]}
{"t":"waiting","for":"afd","holder":"demo:all"}
{"t":"waiting","for":"service llvm-cache","why":"starting"}
{"t":"go","k":101,"w":1}
{"t":"go","k":103,"w":6}
{"t":"go","k":107,"w":1,"tokens":[108,109]}
{"t":"level","token":"build","most":5,"spare":true}
{"t":"budget","n":8}
{"t":"service","name":"llvm-cache","gone":true,"why":"it ended by itself with code 1"}
{"t":"no","why":"busy","for":"C:\\src\\app","holder":"app:tests"}
{"t":"no","k":109,"why":"weight 14 is above the budget of 12"}
{"t":"no","k":110,"why":"cycle","cycle":["site:ide-lanes ide-forms holds ide, waits for sound",
                                        "site:audio player holds sound, waits for ide"]}
{"t":"pong","key":"k9"}
```
- **`welcome`** (built otherwise) comes once the job's services are ready and its own resources
  are granted, which may be later. `id` is `J-` and a count that begins anew with each Warden.
  `lanes` is the budget and `width` the job's own, or null; Drover sets its window of offers and
  its count of tokens by the lesser. `budget` is the job's width, else the budget: a Drover before
  0.22 goes by it alone. A `welcome` without `width` is from a Warden before 0.22, which gives a
  job with a width a block of exactly N lanes and says `block` when it is granted. `temp` is the full path of the job's folder, or null
  if Warden did not take the name; when it is the folder Drover named, Warden removes it after
  the job and Drover does not. `services` lists each shared service that was started from a
  declaration differing from this job's: its name, the fields that differ, and the `env` it
  started with. Drover keeps the list and does not use it yet. `ports` (since release 0.18.0) lists the ports
  the job asked for in `hello`, held for its run; an empty list if it asked for none
  ([ports.md](ports.md)). `times` (since release 0.18.1) has the expected seconds of each of
  the job's units with a passing run on record, by name, for the order of its offers
  ([chain-order.md](chain-order.md)).
- **`launcher`** (since release 0.34.1), `{"t":"launcher","pid":1234,"parent":987}`: Warden saw a launcher of the
  install manager's for the first time. It goes to every welcomed job whose `hello` asked for it, whoever
  started the launcher; Drover sees by the two numbers whether it is its own, and if so looks for itself
  until it has gone. `welcome` says `"launchers": true` where Warden does this. Without that, and
  from `moving` until the next `welcome`, Drover looks by itself all the time.
- **`waiting`** says what the job waits for before its `welcome`: a resource and its holder, or a
  service and why. It is sent again when that changes. It is for Drover's console. It is sent to
  a welcomed job too, with no `k`: when the job has units on offer and none running,
  `{"t":"waiting","for":NAME,"holder":JOB}`, where `for` is a resource's name or `lanes`, sent
  when that changes. Drover says it about a minute into a wait and at the job's wait limit.
  Where lanes are free and the brake holds them back (`brake.md`), it is `lanes` with a `why`
  that names the brake (since release 0.29.4), so a Drover of any release leaves the wait out
  of its default limit; a Drover of 0.29.4 or later says the `why`, and `drover status` of any.
- **`lacks`** (built): `{"t":"lacks","lanes":n}`, the lanes that the job's units of priority `timing`
  wait for and nothing else, sent when that changes. Such a unit may also wait for the limit on
  `timing` lanes or for system load, which only Warden knows; for these n lanes Drover asks the job's
  own builds, as it does for its other units. A Drover from before it passes it over.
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
- **`budget`** (built) tells Drover of a changed budget. The budget changes by `reload` only;
  Warden's dispatch goes by the new figure at once, and every welcomed job is sent this message.
  Drover's window of offers and its count of
  tokens go by it from then on.
- **`service`** (built) tells each job that uses a service that it has ended by itself. Drover
  warns and goes on; the service is not started again for those jobs.
- **`no` for a `hello`** (built): Warden is stopping; it speaks another version (with `speaks`,
  the versions it does speak); a need is not declared; a service
  is not a declaration Warden can read, or did not start, or was not ready in time; a resource is
  taken and the job would not wait (`why` is `busy`, with `for` and `holder`). Drover exits with
  code 2.
- **`no` for an offer** (built in part) refuses it for good: its weight is above the largest
  budget in force since the job's `welcome`, or above its job's own width; it
  names a resource that is not declared; or its job closed a cycle of holders (`why` is `cycle`,
  with `cycle`, as in the example). The unit is then not run, with that reason; it is not a
  failed test. A `no` for a token drops that offer.
- `budget`, `service` and `level` have no answer.
- **`moving`** (since release 0.22.1), `{"t":"moving"}`, is the last thing a Warden says to a job when
  another takes over. Drover says what waits to be said, closes the connection, and connects to whoever
  listens on the pipe.
- **Draining** (built otherwise). A `hello` to a Warden that is stopping is answered `no`. A job
  that was waiting for its `welcome` when the stop began is not refused: it is let in and seen
  out. Drover asks first and waits for the next Warden ("Before `hello`"), so the refusal is met
  only in the instant between.

**Not built:**

```json
{"t":"wanted","name":"ide","by":"site:ide-lanes"}
{"t":"unwanted","name":"ide","by":"site:ide-lanes"}
{"t":"idle","why":"paused"}
{"t":"paused","on":true}
{"t":"go","k":104,"desktop":{"slot":41,"name":"warden-7f3a-41"},"port":51734}
{"t":"waiting","k":102,"for":"afd","holder":"demo:batch"}
{"t":"waiting","k":111,"for":"lanes","kept":7,"of":10}
{"t":"waiting","k":112,"for":"budget","n":8}
{"t":"predict","key":"p1","units":{"settle-sites":{"wall":82.7,"w":1.0,"runs":14}}}
```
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
- **`watch`** (built) with `once`, or with no version, is answered by the state now, and
  nothing more. `python -m drover status` prints that state as text. A `watch` that names a
  version of `spec/monitor.md` stays open: Warden answers with the state and then sends what
  changes, in batches. `status --watch` is such a monitor, and Lookout is to be another.
  That file is the contract; `monitor-api.md` has how it is built.
- **`drain`** (built) is what `python -m warden --stop` sends. Warden answers
  `{"t":"draining","jobs":N,"pid":P}`, takes no new job, lets those it has finish, and exits when
  the last has gone; its services end with it. The command waits for that. It cannot be taken
  back.
- **`reload`** (built) is what `python -m warden --reload` sends. Warden reads its settings file
  again and answers `{"t":"reloaded","ok":true,"settings":PATH,
  "changes":[...],"notes":[...],"budget":N,"grace":S}`, or `ok` false and a `why` when it has no
  settings file or cannot use it. The budget and the grace change at once; a changed `temp` is
  noted and waits for the next start.
- **`python -m warden --abort`** sends no order: it reads Warden's process from the state and
  ends it, and every job with it.

- **`replace`** (since release 0.22.1) is what a Warden says that is to take over, and with
  `"ask":true` the command `--replace`, which is answered `can` or `no` with a `why` and changes nothing.
  Without it the answer is `given`: the jobs that have begun, the services with their handles, the last
  job number and the Warden's options. It says `taken`, or `no`; and is told `gone`.

- **`lease`, `hold`, `release` and `leases`** (built, in no release yet) are passed on to the broker of desktops, slots and ports: `spec/broker.md` section 8 is
  the contract, `warden/brokerage.py` the code. Anyone may say them, with no `hello`; the answers are `leased`, `held`, `released`, `leases` and `no`, and `unleased` comes unasked.

```json
{"t":"state","v":"proto-1","budget":12,"used":9,"peak":12,"draining":false,
 "temp":"C:\\lt","pid":74536,"log":"...\\Lanes\\warden.log","settings":"...\\Lanes\\warden.json",
 "jobs":[{"id":"J-42","name":"app:tests","label":"C:/src/app","pid":12345,
   "temp":"C:\\lt\\J-...","connected":true,"welcomed":true,"ends_in":null,
   "width":null,"lanes":4,"offered":20,"running":["cli/shard 2"],
   "done":120,"total":null,"wait":{"for":"afd","holder":"demo:all"},
   "builds":{"build":{"out":3,"most":5}},"holds":["C:\\src\\app"],"for":61.3}],
 "services":[{"name":"llvm-cache","key":"m|llvm-cache","state":"up","pid":2345,"version":"3",
   "users":["J-42"],"ends_in":null,"log":"...","for":300.1}],
 "leaving":[],"left":[]}
```
- **The state also has `release` and `spec`**, Warden's release and the version of the
  specification it was written for (not in the example above). They are the one part of this
  protocol that a project can reach, through `python -m drover status --json`, which is
  specified (`spec/README.md`, "Which Warden is running").
- **The state** (built otherwise). At the top: the budget, the lanes in use and the most so far,
  whether Warden is stopping, its root of temporary folders, its process, its log and its
  settings file, the services, and the folders it is removing (`leaving`) or could not remove
  (`left`).
- For a job: `connected` and `welcomed`; `ends_in`, the seconds until a Drover whose connection
  is gone is ended; `width`, the most lanes it may hold; the lanes in use, the offers that stand,
  the units running by name; `wait`, what it waits for and who holds it (`lanes` when it is a
  lane); each build's tokens out and its level; what it holds for its run; and `for`, the
  seconds since its `hello`.
- For a job whose Drover names its units: `units`, with
  `listed`, the count of units named; `final`, whether every process has listed or been
  dropped; `done` and `dropped`, counts; `offered`, the names on offer; `held`, the names
  held back, in listed order; `unlisted`, the processes that have not listed. For such a job
  `done` counts units and not tries, and `total` is the count listed once it is final. `cpu`
  is the CPU seconds its units said. Under a Drover that names none, `units` is null and the
  rest is as before.
- The lanes by number (for drawing only): a job's `grants`,
  one entry for each unit or token of it that runs, with `k`, `unit` or `token`, `rows`,
  the numbers of its lanes, and `for`, the seconds since its `go`;
  and a service's `rows`, the numbers of its lanes while
  they count.
- Not in it, and in the design: lanes over the budget, megabytes being reclaimed, the lanes kept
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
   every few minutes after, with what Warden's `waiting` says. *Not built as written: Drover
   prints what a `hello` waits for, and a welcomed job's `waiting` about a minute into a wait
   and at its wait limit.*
8. **If Warden is not there at the start, start one**, and wait out one that is stopping. Exit
   with code 3 only if none can be started. *Followed.*
9. **If the pipe closes during the run:** end the units, exit with code 3. Do not reconnect and
   resume, but after `moving` (section 3). *Followed.* **If Warden is silent and the pipe is whole** (no `pong` for 10 s,
   measured after reading everything that waits in the pipe): say so, let running units run, and
   end the job only when the pipe closes or the silence has lasted the set time, 5 minutes by
   default (design-server 8.1). *Followed; the exit code is 3.*
10. **Keep a build's tokens to its `level`**, and while `spare` is true give back each token
    that ninja has passed over. Offer tokens by the build's use: the budget less one at its
    start; at a status line, as many again as are in use, and one, if every token out is in use;
    and if one lies unused, withdraw the token offers that stand (design-server 4.5).
    *Followed, with three things the rule does not have: "passed over" is reckoned from two
    status lines, since Drover cannot see into the semaphore; a build that has printed nothing
    for half a second while lanes are wanted has its unused tokens taken out and counted; and a
    job's own waiting units come before its build's tokens.*
11. **Never block.** What Drover sends is queued in its own memory and sent by a thread of its
    own, so a Warden that does not read holds nothing up. Every wait has a limit, a start that
    has not listed within its limit is ended, and a watchdog ends the process if ending the job
    takes more than a few seconds. *Followed for the wait for `welcome` and the sends; each step
    of ending a job has 15 s under the watchdog (design-server 8.2). There are no start offers,
    so no start limit. A Drover whose main loop hangs is ended by Warden: once its connection is
    gone, or after 5 minutes without a word from a Drover that has pinged.*
12. **Say when you are stuck.** When everything left for a process, or for the job, waits on a
    resource, say `stuck`; when that is over, `unstuck`. A unit that waits for a resource does
    not take up its copy's room: offer the units behind it. *`stuck` and `unstuck` are built
    for the job; Drover leaves it to Warden to know what its units wait for. Not built: for a
    process; and a unit on offer that waits for a resource does take up its copy's room.*

## 6. The other interfaces, owned by Drover

- **Drover and every process it runs**: Droverish, lines with the prefix `@drover ` on the
  process's standard output and input, specified in [../spec/droverish.md](../spec/droverish.md).
  It is the one contract a project meets, with the job file.
- **A Windows Drover and a Linux Drover inside WSL** (a `wsl.exe` channel): **not built.** The
  runner starts each process that has `"host": "wsl"` through a `wsl.exe` of its own, and no
  Drover runs on the Linux side of a job started on Windows (design-runner section 7).

## 7. Open points

- **Lines or whole messages.** The framing is Python's. A Warden in another language, or a
  Lookout that is not Python, needs lines of JSON or this framing written down byte for byte.
  Not chosen, with Warden's language.
- **A second `hello` on one connection** makes a second job. Not tried.
- **A job started inside WSL** runs alone: a Linux process cannot open the pipe, and the relay of
  design-runner 7a is not built.
- **Orders are open to any process of the user** (design-server 8.3): today `drain` and
  `reload`, and through `hello` the start of a service outside the app
  ([services.md](services.md), "Known and accepted").
- **A cancel for one unit**, as Bazel's protocol has, is not here.
- **What Drover selected** is never told to a process: a matter for Droverish, not for this
  protocol.

## 8. What changed

Nothing is kept here: the history of the text is in `git log`, and what the reviews found is in
[cdr-summary.md](cdr-summary.md).
