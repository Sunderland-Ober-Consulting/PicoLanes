# The monitor's messages

Since version 0.12 of the text, release 0.12.0.

A **monitor** is a program that shows what Warden is doing: which jobs it has, what runs on
which lane, what waits. This file is what a monitor is written against. `python -m drover
status --watch` is one, in a terminal; Lookout, the window, is to be another.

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
- **It gives no orders.** Version 0.12 has no message by which a monitor changes anything.

## 2. The connection

- Warden listens on the named pipe `\\.\pipe\warden.<user>`, where `<user>` is the name of
  the user Warden runs as. If the variable `WARDEN_PIPE` is set, it names the pipe instead.
- The pipe is in message mode. **One message of the pipe is one JSON object,** in UTF-8, in
  either direction. A monitor opens the pipe for reading and writing and sets it to read
  messages (`PIPE_READMODE_MESSAGE`).
- Every message has a member `t`, which says what it is.
- **A receiver ignores what it does not know:** a member of a message, a member of the
  state, a kind of event. A later version of this text adds such things and takes none away.
- A monitor sends nothing but `watch`.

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
  `{"t": "no", "why": "...", "speaks": ["0.12"]}`. `speaks` lists the versions it would take.
- **A monitor may ask again** on the same connection at any time. It is sent the state as it
  then is, and the events that follow begin from that state.
- **Asked once:** `{"t": "watch", "once": true}` is answered by one `state` message and
  nothing more, by every Warden since the first. It is how `python -m drover status` asks.
  That state has no `seq` and no `every`.
- **A Warden from before version 0.12** answers the request above as if it were asked once.
  A monitor knows it by the state that has no `seq`, and asks again as often as it wants to
  look.

## 4. The state

```json
{"t": "state", "seq": 1, "every": 0.25, "at": 1765303200.113,
 "release": "0.12.0", "spec": "0.12", "pid": 4711,
 "budget": 12, "used": 3, "peak": 12,
 "load": {"lanes": 18, "usual": 12, "held": false, "holders": [], "spinning": 0},
 "draining": false, "log": "...", "settings": "...",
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
| `load` | System load (job-file.md section 6d): `lanes`, the count while it is held; `usual`, the count otherwise; `held`; `holders`, the names of the jobs that hold it; `spinning`, the lanes in Warden's busywork now |
| `draining` | Warden was asked to stop: its jobs finish, and it takes no new one |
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
| `block` | The lanes of a job of fixed width, or `null` |
| `has_block` | The job has its block now |
| `block_rows` | The numbers of the block's lanes |
| `lanes` | The lanes the job uses now |
| `holds` | The names of what the job holds for its whole run |
| `builds` | For each build of the job that has lanes above its first, or asks for them: `out`, how many it has, and `most`, how many it may have |
| `grants` | What runs, in the order in which it began (below) |
| `running` | The names of the units that run, sorted. It follows from `grants` |
| `done` | Units that are over. For a job that names its units, each unit once, however often it was tried |
| `total` | The units the job has in all, or `null` while that is not known |
| `offered` | How many units Warden could start now if lanes and resources allowed |
| `units` | What the job has to run, by name (below); `null` for a job whose Drover names none |
| `cpu` | The CPU seconds the job's units have used, as they said when they ended; `null` if none has said |
| `wait` | What the job waits for with nothing of its own running, or `null`: `for`, a resource's name or `lanes`; `holder`, the name of the job that holds it, or `null`; and, for a service, `why` |
| `stuck` | The job's Drover says that nothing of the job can go on but by a grant |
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
| `lanes` | | Each of the members replaces the state's member of that name. They are among `budget`, `used`, `peak`, `load` |
| `warden` | | The same, for the state's other members; `draining` is one. **`exiting`, when `true`, says that Warden is about to exit:** the connection ends after this batch, and the monitor connects again when a Warden listens |
| `service` | `key` | With `gone`: the service of that `key` is no longer there. Otherwise each member replaces that service's member; if the state has no service of that `key`, the members are the whole new entry |
| `job` | `job` | With `gone`: the job of that id is no longer there, and its grants with it (below). Otherwise each member replaces that job's member; if the state has no job of that id and the event has `id`, the members are the whole new entry, put after the others |
| `wait` | `job` | The members, `wait` and `stuck`, replace the job's |
| `queue` | `job` | The members `done`, `total`, `offered` and `cpu` replace the job's. `units` is below |
| `go` | `job` | A unit began. A grant is added at the end of the job's `grants`: `k`, `unit` and `rows` as the event has them, begun at the event's `at`. The event also says `w`, the lanes it holds, and `expect`, the seconds its list expected, if it said |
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
- Warden says such a member in an event only when it appears, goes (`null`), or is part of
  a whole new entry. In between, the monitor counts by itself.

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

## 8. Not in this version

- **The past.** A monitor learns what happens from the moment it asks. A request for what
  ran before is to come in a later version.
- **Expected times.** `expect` in `go` is what the unit's own list said, if it said; Warden
  works out none.
- **What a unit that waits is behind.** `held` says that it waits, not for what.
- **Orders.** No pause, no change of the budget, no stop from a monitor.
