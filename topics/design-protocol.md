# Design: the job server's protocol

**Draft 1, 2026-11-27. Not approved.** The model it serves is in [design-server.md](design-server.md); read
that first. The transport is a Windows named pipe; the messages do not depend on it. The client is the
shared runner of [design-runner.md](design-runner.md).

## 1. Shape

- **One connection per job**, held for the job's life. A member process of a job holds its own connection.
- **Lines of JSON**, UTF-8, one object per line, ended by a newline. Every object has a field `t` naming the
  message. A receiver ignores fields and messages it does not know, and ignores a line that is not JSON.
- **No request ids.** Standing values are absolute and the last one wins (`want`, `grant`, `held`); events
  need no answer; the few requests that are answered (`need`, `predict`, `stat`) carry a `key` the answer
  repeats.
- **The base is vitest-project's protocol as it runs today**: `hello`, `want`, `stat` from the client, `grant` and
  `stat` from the server, with the same field names (`t`, `n`, `name`). A vitest-project run pointed at the server
  through `Z80JS_JOBSERVER` should work unchanged, as an anonymous member with lanes and no progress. This
  is to be proven by the prototype.

## 2. Client to server

### Identity

```json
{"t":"hello","v":1,"name":"ide-project:dev","job":{"project":"ide-project","entry":"dev.bat",
 "checkout":"<project>","branch":"task-97.2","commit":"a1b2c3d","args":[],
 "pid":12345,"host":"windows","units":172}}
```
- `name` alone (vitest-project's form) makes an anonymous job.
- `job` describes the run. `project` and `entry` are the history key. `units` is the total when known.
- `pid` is the process whose exit ends the job if the connection drops (design-server 8.3).
- `host` is `windows` or `wsl`.

```json
{"t":"hello","v":1,"name":"vitest:fork:3","member":"J-20261127-0042"}
```
- A member names its job by the id the server gave in `welcome`, which the job's root passes down in the
  environment.

```json
{"t":"resume","id":"J-20261127-0042","running":[{"unit":"test_cli --shard 2","w":1}],
 "held":2,"have":["afd"]}
```
- After a reconnect: the job's old id, what is still running and which named resources those units hold.

### Lanes

```json
{"t":"want","n":7}
{"t":"held","n":3}
```
- `want`: lanes the job could use now, absolute. Sent whenever it changes. `0` gives everything back.
- `held`: sent after a `grant` went down, each time a unit ends, until `held` is no more than the grant.
  Weights of running units, not counting the free unit.

### Named resources

```json
{"t":"need","key":"u17","res":[{"name":"afd"},{"name":"tree:<project>","mode":"shared"}]}
{"t":"free","key":"u17"}
```
- `need` asks for all of the listed resources at once. The server answers `have` with the same `key` when
  all are granted, which may be much later. `mode` is `exclusive` (default) or `shared`.
- `free` gives them back. So does the end of the lease.
- To give up waiting, the client sends `free` for the key.

### Progress

```json
{"t":"unit","ev":"start","unit":"lifecycle.py self-test","w":3}
{"t":"unit","ev":"end","unit":"lifecycle.py self-test","result":"pass","wall":49.4,"cpu":141.0}
{"t":"units","done":120,"failed":0,"total":349}
{"t":"note","text":"waiting for IDE to start"}
{"t":"bye","result":"pass"}
```
- `unit` events are one line per unit. `w` is the weight if not 1. `result` is `pass`, `fail`, `skip` or
  `error`. Times are seconds; `cpu` is left out when unknown.
- `units` is the cheap form for runners with very many small units: counts only, sent at most a few times a
  second. Both forms may be mixed (counts for the mass, `unit` lines for the long ones).
- `bye` ends the job in good order. A connection that closes without it is a job that died.

### Questions

```json
{"t":"predict","key":"p1","units":["settle-sites","host-guard-sites"]}
{"t":"stat"}
```
- `predict` asks for recorded durations and weights, to order a queue longest first. With no `units` it
  returns all the server has for this project and entry point.
- `stat` asks for the server's state once. `{"t":"watch"}` asks for it on every change; this is what the
  window uses.

### Control (from the window)

```json
{"t":"pause","id":"J-20261127-0042"}
{"t":"resume-job","id":"J-20261127-0042"}
{"t":"budget","n":8}
```

## 3. Server to client

```json
{"t":"welcome","v":1,"id":"J-20261127-0042","budget":12}
{"t":"grant","n":4}
{"t":"hold","on":true}
{"t":"have","key":"u17"}
{"t":"predict","key":"p1","units":{"settle-sites":{"wall":82.7,"w":1.0,"runs":14}}}
{"t":"stat","budget":12,"used":9,"jobs":[{"id":"J-20261127-0042","name":"ide-project:dev","want":7,"grant":4,
 "held":4,"done":120,"total":172,"state":"running","since":"2026-11-27T14:02:11Z","eta":38}]}
```
- `grant` is absolute and may arrive at any time, unasked.
- `hold` on means paused: start nothing, the free unit included. `hold` off resumes.
- A job that has had no `grant` yet holds no lanes and runs on the free unit.

## 4. Rules a client must follow

1. **One free unit.** With no lanes, or no server, run one unit at a time.
2. **Never wait for a lane while holding a named resource, and never wait for a named resource while
   counting a lane as in use.** Ask for the resource first, then start the unit when a lane is free.
3. **Follow a lower `grant` at the next unit boundary**, and report `held` until it is met.
4. **Derive `want` from remaining work**, never from the number of workers that happen to exist.
5. **Time spent waiting is not the unit's time.** Do not start a unit's timeout clock until it runs.
6. **Say when you wait.** After 60 s without the lane or resource a unit needs, and every few minutes
   after, print one line saying what is awaited and since when.
7. **On a lost connection:** design-server 8.1. Reconnect with a delay that grows from 0.5 s to 5 s.
8. **Never fail the run because of the server.** A malformed answer, a refused connection or a timeout is
   "the server is down", nothing more.

## 5. Who speaks this protocol

The shared runner ([design-runner.md](design-runner.md)) is the client, once, for every project. A project
does not speak it. Two other parties do:

- **the window**, with `watch` and the control messages;
- **an elastic tool inside a unit** (vitest's gate, a nested runner), which speaks only `hello`, `want` and
  `grant`, and speaks them to the runner at an address the runner puts in its environment. The runner
  answers from the job's own lanes. These are vitest-project's messages as they are today.

## 6. The two smaller protocols, owned by the runner

Both are lines of JSON on standard input and output, defined with the runner:

- **runner and worker:** the runner sends the name of a unit; the worker answers with its result (and may
  send progress and more units in between).
- **runner and its WSL helper:** the runner sends units to start inside WSL; the helper reports their end
  with wall and CPU time.

## 7. Open in this draft

- **The pipe** is `\\.\pipe\warden.<user>` (names: design-runner section 13).
- **The relay for WSL** is designed but its whole chain is untested: a Linux client starts the Windows
  client program through interop and exchanges the same JSON lines over standard input and output.
- **Event format.** TeamCity-style service messages are the nearest existing line-per-event format
  ([prior-art.md](prior-art.md)); this draft keeps JSON lines because vitest-project's protocol already uses them.
- **Whether `unit` lines should be acknowledged in batches**, so a client can tell a slow server from a dead
  one sooner than the connection does.
- **Versioning:** `v` is in `hello` and `welcome`; the rule for a mismatch is not written.
- **Whether control messages need any guard** beyond being the same user.
