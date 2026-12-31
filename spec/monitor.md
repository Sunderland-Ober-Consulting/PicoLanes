# The monitor's messages

Which version and release each part came with is in [CHANGES.md](CHANGES.md).

A **monitor** is a program that shows what Warden is doing: which jobs it has, what runs on
which lane, what waits. This file is what a monitor is written against. `python -m drover
status --watch` is one, in a terminal; Lookout, the window (`../lookout/`), is another.

A monitor tracks nothing itself. It asks Warden once, holds the **state** Warden answers
with, and changes it by the **events** Warden then sends. This file says what the state has
and what each event changes in it. A monitor that applies every event has, after each batch,
the state Warden would answer with at that moment.

## 1. What a monitor is to Warden

- **It is local.** A monitor is a process of the same user on the same Windows machine. There
  is no login and no network listener, and none inside WSL.
- **It is no job.** It holds no lane and no resource. It does not keep an older Warden from
  being replaced, and it does not keep a Warden that was asked to stop from stopping.
- **It starts no Warden.** With none listening it says so and tries again.
- **It gives no orders.** There is no message by which a monitor changes anything.

## 2. The connection

- Warden listens on the named pipe `\\.\pipe\warden.<user>`, where `<user>` is the name of
  the account Warden runs under, as Windows' `GetUserNameW` gives it, whatever `LOGNAME`, `USER`, `LNAME` or `USERNAME`
  say (up to release 0.34.3 the first of these that was set). If the variable `WARDEN_PIPE` is set, it names the pipe instead.
- The pipe is in message mode. **One message of the pipe is one JSON object,** in UTF-8, in
  either direction. A monitor opens the pipe for reading and writing and sets it to read
  messages (`PIPE_READMODE_MESSAGE`).
- Every message has a member `t`, which says what it is.
- **A receiver ignores what it does not know:** a member of a message, a member of the
  state, a kind of event. A later version of this text adds such things and takes none away.
- A monitor sends nothing but `watch`, `history` (section 8) and `ping`.
- **`{"t": "ping", "key": ...}` is answered `{"t": "pong", "key": ...}`,** with the key it
  was sent, by every Warden this text describes; it changes nothing. Batches come only when
  something changes, so a monitor that wants to tell a quiet Warden from one that hangs with
  its pipe open pings, every few seconds, and counts the time since it last heard anything.
  Lookout pings every 5 s and says that Warden has not answered after 10 s.

## 3. Asking

```json
{"t": "watch", "v": "0.12", "every": 0.25}
```

| Member | What it is |
|---|---|
| `v` | The version of this text the monitor was written for, as `major.minor`. With it the watch stays open |
| `every` | The least seconds between two batches for this monitor. A quarter of a second if it is left out or is no number; never under a tenth, never over 60 |

Warden answers with one `state` message (section 4) and from then on sends `events` messages
(section 5).

- **A version Warden does not speak is refused,** and nothing is opened:
  `{"t": "no", "why": "...", "speaks": ["0.12", ...]}`. `speaks` lists the versions it would take.
  A Warden says the same
  state and events to each: a monitor ignores what it does not know.
- **A monitor may ask again** on the same connection at any time. It is sent the state as it
  then is, and the events that follow begin from that state.
- **Asked once:** `{"t": "watch", "once": true}` is answered by one `state` message and
  nothing more, by every Warden since the first. It is how `python -m drover status` asks.
  That state has no `seq` and no `every`.

## 4. The state

```json
{"t": "state", "seq": 1, "every": 0.25, "at": 1765303200.113,
 "release": "0.12.0", "spec": "0.12", "pid": 4711,
 "budget": 12, "used": 3, "peak": 12,
 "load": {"lanes": 18, "usual": 12, "held": false, "holders": [], "spinning": 0},
 "brake": {"at": 14, "below": 13, "after": 2, "on": false, "held": 0},
 "draining": false, "folder": "...", "log": "...", "settings": "...",
 "jobs": [ ... ], "services": [ ... ]}
```

| Member | What it is |
|---|---|
| `seq` | The number of this message on this connection (section 5) |
| `every` | The seconds between batches that Warden will keep to for this monitor |
| `at` | When the state was as it says: seconds since 1970, by the machine's clock |
| `release`, `spec` | Warden's release, and the version of the text it was written for (README.md, "Which Warden is running") |
| `pid` | Warden's process |
| `budget` | The lanes to share now |
| `used` | The lanes in use now. It may be above `budget` |
| `peak` | The most lanes in use at once since Warden started |
| `timing` | The lanes for work of priority `timing` (job-file.md section 6f): `lanes`, how many there are for all jobs, and `used`, how many are in use |
| `load` | System load (job-file.md section 6d): `lanes`, the count while it is held; `usual`, the count otherwise; `held`; `holders`, the names of the jobs that hold it; `spinning`, the lanes in Warden's busywork now |
| `machine` | The machine's load, or `null` for a Warden that does not measure it (one started with options, on a pipe of its own) or before its first sample: `processors`, the logical processors; `busy`, how many of them were busy on the average over the 10 s before `at` or slightly more, PicoLanes' work and every other. A Warden of release 0.24.2 or before does not say it |
| `brake` | The brake, or `null` for a Warden that has none: while the whole machine has had `at` logical processors or more busy, on the average over the last `after` seconds, nothing new is granted, until fewer than `below` are. `on`, whether it holds grants back now; `held`, the lanes it holds back, every free one while it is on, else 0. A Warden of release 0.24.2 or before does not say it |
| `draining` | Warden was asked to stop: its jobs finish, and it takes no new one |
| `store` | The history Warden keeps on disk (section 8d), or `null` if it keeps none: `path`, its file; `days`, how long a record is kept there; `why`, what keeps Warden from writing it, in words, or `null` while it can; and `left_out`, how many entries were left out of it for a fault since this Warden started, 0 while all is well. A Warden of release 0.21.9 or before does not say `left_out` |
| `folder` | The folder Warden's own program runs from: an installed release's, or a checkout's. A Warden of release 0.20.3 or before does not say it |
| `log`, `settings` | The paths of Warden's log and of its settings file; `null` for a Warden that has none |
| `jobs` | The jobs, the oldest first (section 4a) |
| `services` | The services Warden runs (section 4b) |

### 4a. A job

| Member | What it is |
|---|---|
| `id` | Warden's name for the job, such as `J-11`. No two jobs of one Warden have the same |
| `name` | The job file's `project` and `job`, as `project:job` |
| `label` | What the run said of itself; may be empty |
| `pid` | The job's Drover |
| `welcomed` | `false` while the job waits to begin: for a service, or for what it holds for its whole run |
| `connected` | `false` when the job's connection has gone and its process still runs |
| `width` | Since version 0.22: the most lanes the job may hold at once (`--width N`), or `null` |
| `block`, `has_block`, `block_rows` | Always `null`, `false` and `[]`: of the block of exactly N lanes that `--width N` was before version 0.22 |
| `lanes` | The lanes the job uses now |
| `holds` | The names of what the job holds for its whole run |
| `builds` | For each build of the job that has lanes above its first, or asks for them: `out`, how many it has, and `most`, how many it may have |
| `grants` | What runs, in the order in which it began (below) |
| `running` | The names of the units that run, sorted. It follows from `grants` |
| `done` | Units that are over. For a job that names its units, each unit once, however often it was tried |
| `total` | The units the job has in all, or `null` while that is not known |
| `offered` | How many units Warden could start now if lanes and resources allowed |
| `units` | What the job has to run, by name (below); `null` for a job whose Drover names none |
| `expected` | When the job is expected to end (section 4d); `null` for a job whose Drover names no units |
| `cpu` | The CPU seconds the job's units have used: those that ended, as they said then, and since release 0.34.2 those that run, as the job's Drover last said, every 5 s. A unit that runs inside WSL counts once it has ended. It falls when a unit's run is not to count. `null` if none has said |
| `wait` | What the job waits for with nothing of its own running, or `null`: `for`, a resource's name, `lanes` or `timing lanes`; `holder`, the name of the job that holds it, or `null`; and, for a service, `why` |
| `stuck` | The job's Drover says that nothing of the job can go on but by a grant |
| `stopping` | Since version 0.20: `graceful` when the job's Drover stops on request and lets what runs finish, `at once` when it ends the job at once (job-file.md section 10); else `null`. Whichever way the stop was asked, on Drover's standard input or by `drover stop` |
| `for` | Seconds since the job arrived |
| `not_reading` | Seconds the job has not read what Warden sends it, once that is long enough to show; else `null` |
| `silent` | Seconds the job's Drover has sent nothing, once that is long enough to show; else `null` |
| `ends_in` | Seconds until Warden ends the job's process, when it is going to; else `null` |

**A grant** is one thing that runs and holds lanes.

| Member | What it is |
|---|---|
| `k` | The grant's number within its job |
| `unit` | The unit's name; or |
| `token` | the name of the build that has one more lane by this grant |
| `rows` | The numbers of the lanes it is drawn on, from 1. A grant keeps them from its beginning to its end |
| `backstop` | How many of its lanes it claims and leaves idle (job-file.md section 6e). They are the last of `rows`. Not there for a grant that has none |
| `priority` | `timing` for a unit of that priority; else not there |
| `for` | Seconds since it began |

A lane's number is for drawing only. It binds no process to a processor. Numbers above
`budget` are in use while more lanes are in use than the budget has.

**`units`** has what the job's Drover named to Warden.

| Member | What it is |
|---|---|
| `listed` | How many units the job's processes have listed so far |
| `final` | Every process has listed: `listed` is the job's total |
| `done`, `dropped` | How many of them are over, and how many will never run |
| `offered` | The names of the units that could start now, in the order Drover offered them |
| `held` | The names of the units that wait behind something, in the order they were listed |
| `unlisted` | The names of the processes that have not listed yet |
| `times` | The expected time of each unit that waits or runs, by its name (section 4d) |

A unit that is listed is over, runs, is in `offered` or is in `held`.

### 4b. A service

| Member | What it is |
|---|---|
| `key` | Warden's name for the service. No two services of one Warden have the same. Its form is not specified |
| `name`, `version` | As the job file declares them |
| `state` | `starting`, `ready` or `stopping` |
| `pid` | Its process |
| `users` | The ids of the jobs that hold it or wait for it |
| `lanes`, `busy` | As declared (job-file.md section 6b) |
| `counting` | Its lanes count now: a unit that uses it runs |
| `rows` | The numbers of its lanes while they count; else empty |
| `log` | The path of its output |
| `for` | Seconds since it was started |
| `ends_in` | Seconds until Warden stops it, when no job holds it; else `null` |

### 4c. Not part of the contract

The state has a few members more, which a monitor ignores: `v`, `temp`, `leaving` and `left`,
and a job's `temp`. They are Warden's own, and may change or go in any release.

### 4d. Expected times

Warden keeps, for each unit's name, the wall times of its last ten runs that passed, from
what ran since Warden started and from its history on disk (section 8d). **They are shown, and they
order a job's own units** (longest chain first, job-file.md section 4); how lanes are shared
between jobs does not depend on them. A run that the machine slept through is not among them, but
stays in the history.

```json
"units": {"...": "...", "times": {"petest/ca-afd-gcc": [38.2, 51.0], "petest/ca-new": [40, null]}},
"expected": {"at": 1765303440.0, "left": 412.5, "unknown": 3}
```

- **A unit's expected time** is the middle one of those wall times; of an even count, the
  mean of the two in the middle. `times` has, for a unit's name, a list of two: the expected
  seconds, and the longest of the runs they are from.
- **A unit with no passing run on record** has the seconds its list expected (`expect`), and
  `null` for the longest. A unit with neither is not in `times`: its time is not known.
- `times` has the units that wait or run. A unit that is over is not in it.
- **A unit is known by its job's `name`, the parameters the run was given, and its own
  name.** Two runs of one job file with different parameters keep their times apart; two
  checkouts of one project do not.
- A wall time is as long as the machine was busy, and a build's is as long as what had
  changed. The figure says what a unit took, not what it will take.

**A job's `expected`** says when the job is expected to end:

| Member | What it is |
|---|---|
| `at` | When, in seconds since 1970, to a whole second; or `null` when there is none to say |
| `left` | The expected lane-seconds of the units that wait: each one's expected seconds times its lanes |
| `unknown` | How many of the units that wait or run have no expected time. They are not counted in `at` or `left` |

- **`at` is a simple figure:** the lane-seconds left, of the units that wait and of what is
  left of those that run, over the lanes the job has now; and no sooner than the longest
  unit left would take. It does not know what other jobs will do to the job's lanes.
- **A unit that has run longer than expected** is reckoned in `at` by
  the longest of its runs (the second figure in `times`), so `at` moves later at that moment. One that has run
  longer than that too, or has no run on record, has nothing left, and `at` moves on with
  the clock if nothing else of the job is left. `times` itself does not change.
- **A build that runs** has its time left counted on every lane it
  holds now, its tokens among them. One that waits counts with its unit's lanes alone, since how many more it will
  get is not known.
- `at` is `null` while a process of the job has not listed, while the job has no lane, and
  when no unit's time is known.
- `at` is a moment and no clock (section 6): a monitor shows it as it is, or counts down to
  it. Warden says it anew when it has moved by a second or more, so a job that goes as
  expected says it once.

## 5. Events

```json
{"t": "events", "seq": 4712, "at": 1765303200.25, "events": [
  {"e": "go", "job": "J-11", "k": 41, "unit": "petest/ca-afd-gcc", "w": 1, "rows": [3], "at": 1765303200.11},
  {"e": "done", "job": "J-11", "k": 37, "unit": "petest/ca-base", "result": "pass", "wall": 38.2, "cpu": 31.0, "at": 1765303200.12},
  {"e": "queue", "job": "J-11", "done": 20, "offered": 2, "units": {"done": 20, "offered": ["petest/ca-x", "petest/ca-y"], "out": ["petest/ca-x"]}, "at": 1765303200.25},
  {"e": "lanes", "used": 12, "at": 1765303200.25}]}
```

- **A batch** is one `events` message. Warden sends a monitor at most one in `every`
  seconds, and none while nothing changed.
- **`seq`** numbers the messages of one connection, the `state` messages among them, each
  one more than the last. **A monitor that reads an `events` message whose `seq` is not one
  more than the last message's holds a state that is not Warden's,** and asks again (section
  3). A `state` message is taken as it is, whatever its `seq`.
- **The events of a batch are in order,** and are applied in order. Each has `e`, its kind,
  and `at`, when it happened, on the clock of the state's `at`.
- **Warden may leave out what cancels out** inside one batch: a member said twice is said
  once, with its last value; a build's lane that was granted and given back is not said. A
  unit's `go` and its `done` are always said, also when both fall into one batch.
- **Between two batches the state a monitor holds is behind by what the next batch says.**
  Inside a batch it is whole only at the end: a `go` may come before the `job` event that
  says the job's new count of lanes.

In the tables below, "the members" are every member of the event but `e`, `at`, and the
member that says whom the event is about.

| Event | About | What a monitor does |
|---|---|---|
| `lanes` | | Each of the members replaces the state's member of that name. They are among `budget`, `used`, `peak`, `load`, `brake`, `machine` |
| `warden` | | The same, for the state's other members; `draining` is one. **`exiting`, when `true`, says that Warden is about to exit:** the connection ends after this batch, and the monitor connects again when a Warden listens |
| `service` | `key` | With `gone`: the service of that `key` is no longer there. Otherwise each member replaces that service's member; if the state has no service of that `key`, the members are the whole new entry |
| `job` | `job` | With `gone`: the job of that id is no longer there, and its grants with it (below). Otherwise each member replaces that job's member; if the state has no job of that id and the event has `id`, the members are the whole new entry, put after the others |
| `wait` | `job` | The members, `wait` and `stuck`, replace the job's |
| `queue` | `job` | The members `done`, `total`, `offered` and `cpu` replace the job's. `units` is below |
| `go` | `job` | A unit began. A grant is added at the end of the job's `grants`: `k`, `unit` and `rows` as the event has them, begun at the event's `at`. The event also says `w`, the lanes it holds, and `expect`, the seconds its list expected, if it said. `backstop` and `priority`, if the event has them, are the grant's too |
| `token` | `job` | With `on` `true`: a build has one more lane. A grant is added at the end: `k`, `rows`, and `token`, which is the event's `build`. With `on` `false`: the grant of that `k` is no longer there |
| `done` | `job` | A unit ended. The grant of that `k` is no longer there. The event also says `unit`, its `result` as Drover said it, `wall`, the seconds it ran, and `cpu`, the CPU seconds it used; either may be `null` |
| `void` | `job` | A grant was not used: the grant of that `k` is no longer there. The unit did not run by it |

- After `go`, `token`, `done` and `void`, the job's `running` is the names of its grants
  that have a `unit`, sorted.
- **An event about a job or a service the state does not have** changes nothing, unless it
  is the whole new entry.
- **`units` in a `queue` event:**
  - `null`: the job's `units` is `null`.
  - If the job's `units` is `null`, the event's `units` is the whole of it.
  - Otherwise each of its members replaces the member of that name in the job's `units`, but
    for two, which change `held`: **`out`** is a list of names that leave `held`; **`in`**,
    applied after `out`, is a list of runs, each `{"before": name, "units": [names]}`: the
    names of the run are put into `held`, in their order, before the name `before`, or at
    the end if `before` is `null`. So a name is sent once when it is listed, and once more
    for each time it leaves or comes back.
  - **`times`** is a third: each of its members replaces the member of
    that name in the job's `times`, and a member that is `null` takes that name out of it.
- **A job's `expected`** comes in a `job` event, whole.
- **A job's going** says `gone`, how: `over`, the job said it was done; `exited`, its
  connection went and then its process; `refused`, Warden did not take it. It also says
  `done`, the grants of the job that ended as done, and `for`, the seconds the job was
  there. Whether the job passed is not Warden's to know.

## 6. Clocks

Some members count seconds and so change without any event: `for`, wherever it stands,
`silent` and `not_reading`, which run up, and `ends_in`, which runs down to 0.

- In a `state` message each is as of that message's `at`.
- In an event each is as of the event's `at`. A grant added by `go` or `token` began at the
  event's `at`.
- Warden says such a member in an event only when it appears, goes (`null`), is part of a
  whole new entry, or is more than a second from where counting would have brought it: it
  ended and began again between two looks (since release 0.20.1). In between, the monitor
  counts by itself, and takes a value an event gives.

A monitor and Warden are on one machine and read one clock.

## 7. A monitor that falls behind, and a Warden that goes

- **A monitor that reads too slowly** is not left with a growing queue. When more than a few
  messages stand unwritten for it, Warden drops them and sends one `state` in their place,
  from which the events go on. The monitor sees a `state` it did not ask for, and takes it.
- **A monitor that reads nothing at all** for two minutes has its connection closed, as any
  client has.
- **When Warden stops,** each monitor is sent what it has not been sent yet, ending with the
  `warden` event that says `exiting`, and the pipe ends. A Warden that is ended at once
  (`--abort`, or a fault) says nothing: the pipe ends.
- **When the pipe ends,** the monitor holds no state. It tries to connect again; the next
  Warden's state is a new beginning, and its jobs' ids begin again too.

## 8. The past

Warden keeps a **record** of everything that held lanes: each unit that ran, each further
lane of a build, and each service's lanes while they counted. It keeps it in memory, whether a monitor watches or not, for two hours after a
thing's end; a Warden that starts fills it from its store with the earlier Wardens' last two
hours (section 8c). What is older is on disk (section 8d). A monitor asks for a stretch of it:

```json
{"t": "history", "key": "h1", "what": "units", "from": 1765302600, "to": 1765303200}
{"t": "history", "key": "h2", "what": "lanes", "from": 1765299600, "to": 1765303200, "step": 10}
```

| Member | What it is |
|---|---|
| `key` | Whatever the monitor chooses. The answer carries it |
| `what` | `units`, each record of the stretch; `lanes`, the lanes in use over it, in steps; or `causes`, what kept the machine busy while the brake was on (section 8e) |
| `from`, `to` | The stretch, in seconds since 1970. Left out, `from` is the record's beginning and `to` is now. A `to` after now is taken as now |
| `earlier` | `true` asks for what is on disk as well (section 8d) |
| `step` | For `lanes`: the seconds of one step. Left out, a 120th of the stretch, and no less than a second |

- **Any connection may ask,** with a watch open or without one, and as often as it wants.
- **The answer is a `history` message** with the request's `key` and `what`, the `from` and
  `to` it is for, and **`since`: the time from which Warden has the record whole.** A
  stretch before `since` is answered with nothing in it. `since` is Warden's start, or two
  hours ago, or later if more ran than Warden keeps (below).
- **A request Warden does not understand** is answered `{"t": "no", "key": ..., "why": ...}`.
- **The answers are not on the watch's count:** a `history` message has no `seq`, and comes
  between the `events` messages wherever it falls. It is not dropped when a monitor falls
  behind (section 7).

### 8a. `units`: the records

```json
{"t": "history", "key": "h1", "what": "units", "from": 1765302600, "to": 1765303200.5,
 "since": 1765296000.25, "more": true, "units": [
  {"job": "J-11", "name": "demo:all", "k": 37, "unit": "petest/ca-base", "w": 1, "rows": [3],
   "from": 1765302961.92, "to": 1765303000.12, "end": "done", "result": "pass", "wall": 38.2, "cpu": 31.0},
  {"job": "J-12", "name": "app:build", "k": 9, "token": "build", "w": 1, "rows": [5],
   "from": 1765303100.4, "to": null, "end": null}]}
```

- **A long answer comes in parts,** each a `history` message with the same `key`. Every part
  but the last says `"more": true`. Warden sends a part when the one before is written, so
  events and other answers may come between two parts.
- **`units` has every record of something that held lanes at any time in the stretch.** A
  record that began before `from` or ended after `to` is given whole, with its own times.
  Those that have ended come first, in the order of their ends; those that still run come
  last.

| Member of a record | What it is |
|---|---|
| `job`, `name` | The job's id and its name, as in the state (section 4a). Not in a service's record |
| `k` | The grant's number within its job, as in the state and in the events. Not in a block's or a service's record |
| `unit` | The unit's name; or |
| `token` | the name of the build that had one more lane; or |
| `block` | `true`: the record is a job's block of lanes, from a Warden before version 0.22; or |
| `service`, `key` | a service's name and Warden's name for it (section 4b): the record is its lanes, while they counted |
| `w` | The lanes it held |
| `rows` | The numbers of those lanes, as in the state |
| `backstop` | How many of its lanes, the last of `rows`, it claimed and left idle. Not there if none |
| `inside` | `true` if it ran within its job's block: its lanes are among the block's, and whoever adds lanes up leaves it out |
| `from` | When it began |
| `to` | When it ended, or `null` while it runs |
| `end` | `null` while it runs. `done` or `void`, as in the event that ended it. `gone`: its job went while it ran; a block always ends so. `over`: a service's lanes count no more |
| `result`, `wall`, `cpu` | For a unit that ended `done`: what its `done` event said |
| `expect` | For a unit: the seconds its list expected, if it said |

- **The first part also says what the records are in** (since version 0.21), so that a view of
  the past draws the budget and names the jobs as they were then:

  ```json
  {"t": "history", "key": "h1", "what": "units", ...,
   "levels": [[1765302000.5, 12], [1765302900.0, 18], [1765303050.2, 12]],
   "jobs": [{"job": "J-11", "name": "demo:all", "label": "", "came": 1765302500.1, "went": null},
            {"job": "J-7", "warden": 3, "name": "web:test", "label": "perf", "came": 1765301000.0,
             "went": 1765302950.4}],
   "units": [...]}
  ```

  | Member | What it is |
  |---|---|
  | `levels` | The budget over the stretch: `[when, lanes]` for the level in force at `from`, if any, and for each change before `to`, as the state's `budget` was then. `null` lanes from where no Warden ran (section 8d) |
  | `brakes` | The brake over the stretch: `[when, on, held]` for the one in force at `from` and each change before `to`, as the state's `brake` said `on` and `held` then; both `null` where the Warden had no brake or none ran. A Warden of release 0.24.2 or before sends none |
  | `busy` | The machine's load over the stretch: `[when, busy]` for each sample that covers some of it, `busy` the processors busy on the average over the time since the sample before, 10 s and up to some 0.25 s more, as the state's `machine` said it. **A sample whose predecessor ended up to 11 s before `when` covers all from there;** any other covers the 10 s before `when`. A Warden of release 0.24.2 or before sends none |
  | `jobs` | For each job that a record names, its own row: `job` and `name` as in the records, `label` as in the state (section 4a), when it `came` and `went`, `went` `null` while it is there; with `warden` for an earlier Warden's job, as its records have. A job whose row is not known is not there |

  A later part has neither. An older Warden sends neither, and a monitor then has only the
  budget of now.
- **A record and the events say one thing.** A grant's `from` is the `at` of its `go` or
  `token` event, and its `to` the `at` of the event that ended it. A monitor that asks for
  the past and then applies events knows a grant it has twice by its `job` and `k`.
- A job's id is one Warden's: the record never has two jobs of one id, and never a job of
  another Warden.

### 8b. `lanes`: the lanes in use, in steps

```json
{"t": "history", "key": "h2", "what": "lanes", "from": 1765299600, "to": 1765303200,
 "since": 1765296000.25, "step": 10.0, "steps": 360,
 "budget": [12, 12, 12, ...],
 "jobs": [{"job": "J-11", "name": "demo:all", "first": 311, "lanes": [0.4, 3.0, 2.85, ...]}],
 "services": [{"key": "...", "name": "llvm-cache", "first": 320, "lanes": [4.0, 4.0, 1.2]}]}
```

- The stretch is cut into `steps` steps of `step` seconds from `from`; the last may be
  shorter. **Warden may answer with a longer `step` than was asked:** no step is under a
  tenth of a second, and no answer has more than 2000.
- **`lanes` of a job is, for each step, the mean of the lanes the job held over that step:**
  its lane-seconds in the step over the step's length, to two places. It begins at the step numbered `first`, from 0, and ends at the last step
  in which the job held anything; in every other step the job held none.
- `services` has the same for each service whose lanes counted. They are no job's.
- `budget` has, for each step, the lanes that were to share at its beginning; `null` for a
  step before the record begins.
- `held` has, for each step, the mean of the lanes the brake held back over it, 0 while it
  was off; `null` for a step where the Warden had no brake or none ran. `busy` has the mean of
  the machine's busy processors over the part of the step that samples cover; `null` for a
  step none covers. A Warden of release 0.24.2 or before sends neither.
- The answer is one message. It is worked out beside Warden's own work, so the answers to
  two requests may come in either order.

### 8c. How much Warden keeps

- A record is kept for two hours after its end, and one of something that still runs is
  always there.
- Warden keeps 50,000 ended records at most. With more, the oldest go before their two
  hours, and `since` says from when the record is whole.
- A Warden that keeps no history starts with an empty record in memory, and `since` is its
  start. **One that keeps a history** (section 8d) **starts with what its file has of the
  two hours before**: the records of earlier Wardens that ended in them,
  each with its `warden`, their snapshots of section 8e in the same way, and the budget's levels, with nothing between two Wardens. They are
  given to every monitor, whether it says `earlier` or not. `since` is then two hours before
  the start, or when the file begins, if that is later. A file that cannot be read leaves the
  record empty, as before.

### 8d. On disk

Warden also writes its record to a file, its **history**, and keeps it there for as many
days as its settings say, 30 if they say nothing. The state's `store` says where. A request
with `"earlier": true` is answered from memory and the file together:

```json
{"t": "history", "key": "h3", "what": "units", "from": 1765216200, "to": 1765223400, "earlier": true}
```

- **A record of an earlier Warden has one member more, `warden`:** that Warden's number in
  the file. **A job's id is one Warden's:** a monitor knows a job of the past by `warden` and
  `job` together. Records without `warden` are of the Warden that answers. In a `lanes`
  answer, a job's entry has `warden` in the same way.
- **A Warden with a history carries on the job numbers** of its file:
  after `J-61` of the one before comes `J-62`, not `J-1`. A file begun before release 0.18.1 has
  Wardens in it that each began at `J-1`. A Warden that cannot open its file as it starts begins
  at `J-1`, and goes on from the file's numbers, with its times and its last two hours, once it
  can; one of release 0.21.9 or before does not.
- **Only who says `earlier` is given what is older than the memory holds.** An earlier
  Warden's last two hours are in memory, and go to every monitor (section 8c).
- **`from` is to be given** with `earlier`. `since` is the time from which the file has
  anything: the first Warden that wrote it, or as many days ago as it is kept.
- **`end` has one value more, `lost`:** the thing ran when its Warden was ended at once. Its
  `to` is when that Warden last wrote to the file, up to ten seconds before its end.
- **Between two Wardens there is nothing,** and the `budget` of a `lanes` answer is `null`
  there.
- **An answer with `units` has 50,000 records at most;** a stretch that has more is refused, with a
  `why` that says so. Ask for a shorter one. A `lanes` answer is added up from any number of them,
  so it may be for days.
- A Warden that keeps no history answers as if `earlier` were not said, and so does one that
  cannot read its file.
- The file itself is Warden's own. Its layout is not specified, and a release may begin it
  again.

### 8e. `causes`: what kept the machine busy while the brake was on

Since version 0.32. The brake (section 4) goes by the whole machine's load,
which may be none of PicoLanes' work. While it holds lanes back, Warden takes **snapshots** of the
processes that use the processors: one as it engages, unless the last is less than 5 s old, and one
each 10 s while it stays on.

```json
{"t": "history", "key": "h4", "what": "causes", "from": 1765302600, "to": 1765302630, "earlier": true}
{"t": "history", "key": "h4", "what": "causes", "from": 1765302600, "to": 1765302630, "since": 1765296000.25,
 "causes": [{"at": 1765302611.4, "secs": 2.0, "processors": 16, "busy": 14.9, "others": 0.4, "interrupts": 0.4, "unseen": 1.7,
  "processes": [
   {"name": "python.exe", "n": 2, "pid": 71292, "busy": 7.6, "session": "web-3"},
   {"name": "node.exe", "n": 5, "pid": 4852, "busy": 4.8, "job": "J-11", "job_name": "demo:all", "session": "demo-1"}]}]}
```

| Member of a snapshot | What it is |
|---|---|
| `at`, `secs` | When it was taken, and the seconds up to then that it is over |
| `processors`, `busy` | The logical processors, and how many of them were busy on the average |
| `processes` | The processes that used most, the most first: one entry for those of one name and one owner, 24 at most |
| `others` | The processors used by processes that are not in `processes` |
| `interrupts` | The processors used by the system's interrupts, which belong to no process. Not there where Windows does not say, and from a Warden of release 0.35.0 or before, whose `unseen` has them |
| `unseen` | The processors in use that nothing there accounts for: those of processes that began and ended between two of Warden's readings, a second apart, or the last of one that ended. Up to release 0.35.0 also those of every process that had ended by `at` |
| `warden` | An earlier Warden's number, as in a record (section 8d) |

| Member of an entry | What it is |
|---|---|
| `name`, `n` | The program's name, and how many processes the entry is, those that ended within the `secs` among them |
| `pid` | The one of them that used most |
| `busy` | The processors they used, on the average |
| `job`, `job_name` | The job whose Drover started them, or an ancestor of theirs; not there for none |
| `service` | The name of the service they belong to; not there for none |
| `session` | The name of the Claude session they were started from, where that can be told; not there for none |

- **The answer is one message,** with the snapshots in order, the last 200 of the stretch.
- A Warden that measures no load (section 4, `machine`) takes none, and answers with an empty list. An
  older Warden refuses the request.
- An owner is found by the processes' parents. One whose parent had gone may have none, and work inside
  WSL has none. A job's processes have the session its Drover said it was started from, if it said one
  and their parents lead to none.

## 9. Not in this version

- **Any use of the expected times** but showing, the order within a job, and who is let through on a lane
  kept for a wide unit, where the unit's list expects nothing. `expect`
  in `go` and in a record is still what the unit's own list said, if it said.
- **A request for the times by name.** A monitor has those of the units that wait or run,
  in the state.
- **What a unit that waits is behind.** `held` says that it waits, not for what.
- **Orders.** No pause, no change of the budget, no stop from a monitor.
