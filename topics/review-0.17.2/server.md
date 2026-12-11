# SE: Warden as a long-running server (release 0.17.2)

Probes: `p1.py` to `p9.py` in this folder, each against a Warden run from a scratch copy on a pipe of its own.

## Verdict
The concurrency model is right and holds: one loop owns all state, readers and writers are threads that touch queues
only. No deadlock, handle leak or thread leak was found (450 jobs, 450 rude monitors: 111 handles before and after).
What is wrong is the blast radius. Warden validates almost nothing as it comes in, contains faults only while it handles
a message, and ends every job on the machine for anything raised elsewhere, in display and logging code too.

## Findings

SE1 HIGH CONFIRMED (p2, end to end with a real Drover). server.py 1736 (`_expected`), run from `_batches`/`_levels` in
`_tick`. A test process lists a unit with `"expect": Infinity` (what Python's json.dumps writes for float('inf')).
Drover passes it on (run.py 159, `Unit.number`, tests the type only; 1989 and 2075 send it). With any open monitor,
Lookout included, `round(inf)` raises OverflowError in the tick: CRASHED, exit 1, and a bystander job lost its Warden.
Needs: no passing time on record, all processes listed, the job holds a lane. Fix: finite and >= 0 in Drover and at
Warden's boundary.

SE2 HIGH CONFIRMED (p1, p5). The containment of faults covers the wrong span. `_serve` (619-627) pins an exception on a
client only while `_on` runs, but `_on` stores unchecked values that are used in `_tick`. Each of these ended Warden and
all jobs:
 - `w` 1.5 or -5 in an offer (islice in `_number`, 1694); `expect` "x" (dispatch.py 557);
 - 200 kB of `[`: RecursionError in `_read` (520-526 catch EOFError, OSError, ValueError only);
 - a service with an environment name holding `=` (the job file's check lets it by, jobfile.py 358), when it is started
   from the tick, i.e. after a wait: ValueError out of `Services.want`, which catches OSError only (services.py 165-169).
   From `hello` the same is a FAULT of that job alone;
 - `os.makedirs(job.temp)` (1250) failing for a job admitted from the tick.
Today's Drover sends a sane `w`, so the first ones need a bug in Drover or another version of it; Wardens and Drovers of
different releases do meet here. Fix: (a) one function that turns each message into checked values before anything is
stored; (b) in `_tick`, wrap what belongs to one job (`_admit`, a service's start) and fault that job.

SE3 HIGH CONFIRMED (p5, with an injected ENOSPC on the log's file). `Log.say` (282-285) lets OSError out, and it is called
in the tick, in `_fault` itself and in threads. With the log's disk full the next line said ends Warden; every job with
it. The log, `C:\lt` (the jobs' TEMP, "10s of gigabytes") and the history are on one drive, so a job that fills it does
this to all the others. `store.py` goes on in the same case. Fix: say must never raise; count what was lost and say so later.

SE4 MEDIUM-HIGH, design; argues in part against an owner's decision ("a fault that cannot be pinned on one job ends
Warden"). The rule was made on 2026-12-02/04, before monitors, history, numbering and expected times were on the loop.
`_tick` (1515-1600) now does all of them in the same uncontained pass as the grants. server.py grew from 1467 lines
(0.11.0) to 2100 (0.17.2) while dispatch.py went from 712 to 816. A display bug must not cost the owner's jobs. Keep the
rule for dispatch; for the monitor, history and expected-time part, on an exception log once, drop the watchers or switch
the feature off, go on. Cost: degraded monitors nobody notices unless `status` says it.

SE5 MEDIUM CONFIRMED (p3, p4, p6). services.py 202: the output file is named by the service's name only, though `job` is
the default scope and `project` exists. Two concurrent instances of `server` share `server.log`:
 - `ready: {"line"}` reads the shared file from its own offset (`_output`, 250-264), so one is taken as ready by the
   other's line: an instance that listens after 4 s was `ready` at 0.5 s, and its job begins against nothing;
 - the header Warden writes holds the command line, so a ready text that occurs in the other's command matches too;
 - the children write at their own file positions, not appending, so they overwrite each other (seen), and can erase the
   ready line.
Fix: a file per key and start (or a pipe read by a thread); never match Warden's own header.

SE6 MEDIUM CONFIRMED (p3: one tick of 5.0 s; by reading up to 10 s). services.py 277-289 (`_gone`) waits on the loop, 5 s
for the process, 5 s for the stop command, 5 s again after the kill. The common case: the service goes at once as its
input closes, and its stop command lingers. Nobody on the machine is granted a lane meanwhile. The stop command is also
in no job object, so its children outlive it and Warden (against the module's own "none outlives its Warden").
Fix: a state `ending` polled by `tick`; put the stopper in the service's job object.

SE7 MEDIUM CONFIRMED (p9). `_empty_root` (494-504) removes everything below `temp` with no sign that the folder is
Warden's. A `temp` of an existing folder (`D:\work`, or `C:\`; read_settings 1869 asks only for a full path) has its
contents renamed and deleted at start. Fix: a marker file written when Warden makes the root; refuse a non-empty root
without it. Small, the same code: a plain file in the root is renamed and never removed (`remove_tree` on a file), at
every start.

SE8 MEDIUM, PLAUSIBLE. `_accept` (506-511) returns on any OSError. A passing failure of CreateNamedPipe or
ConnectNamedPipe (out of resources) leaves Warden deaf with its pipe there and nothing in the log: new runs connect to an
instance nobody reads, and Drover starts no other. This is what the module's docstring says cannot happen. Fix: return
only if `_stop`; else log, wait a little, try again, and end after some tries.

SE9 MEDIUM-LOW, traced. A run reads Warden's state, checks its job file, and then sends `hello` (run.py 2983-3010, 3028).
A drain in between (another run replacing an old Warden; a restart by hand) gives exit 2 ("refused") or, if Warden has
gone, exit 3 ("lost before the job began"), where the same run a moment later would have waited and started the next.
The exit 2 is written in design-protocol section 2; the exit 3 is not. Most likely just after a release, when several
pins move. Fix: before `welcome` nothing has run, so both answers go back to the connect loop.

SE10 LOW, CONFIRMED (p5). A second `hello` on one connection overwrites `by_conn` (1155); the first job stays, connected,
with what it holds, until Warden ends, and a drain never finishes. Refuse it.

SE11 LOW, traced. `--stop` (1963-1976) never compares the pid: it waits for a successor that a waiting run started, and
takes a Warden that is busy for 5 s (`ask_state` gives False) for one that has stopped.

SE12 LOW, traced. `d.svc` keeps one entry for each job-scoped service with lanes, for ever; services' logs are never
rotated; warden.log only at a start. Small for weeks, unbounded for months.

SE13 LOW, accepted risk, underrated only in one point: the pipe has the default descriptor (others may read, not write,
and remote clients are not rejected), and `hello`'s `pid` is believed: Warden opens it and may end it. Use
GetNamedPipeClientProcessId to check it.

## Factoring: `Server`
Five machines share one class. Evidence, attribute by method:
 - transport: `_out, _out_lock, _conns, _listener, q, _stop` in `_accept, _read, _send, _drop, _not_reading, stop`;
 - monitors: `watchers, events, base, said, t_said, gone` used by eight methods, plus two leaks: `_hello` 1159-1163 edits
   `said["jobs"]` and `_forget` 1410 fills `gone`;
 - answers about the past: `asked, finding, _sums` in `_history, _find, _earlier, _parts, _on, _patience`;
 - temporary root: `root, leaving, left, _rm, _aside_n` in `_remover, _aside, _empty_root, _remove_folders`;
 - numbering and record: `rows, past, times, peak` in `_number, _record, _expected, _end_grant`.
What they share is little: `jobs` and `d`, and `past`, which the fifth writes and the third reads.
The cuts, in this order:
 1. `warden/messages.py`: `read(msg) -> checked message or Refusal` for hello, offer, units, done. Fixes SE1, SE2.
 2. `watch.Monitors` and `past.Answers`, fed by `job_came, job_went, granted, ended, tick(state)`, called inside one guard
    (SE4).
 3. `temproot.TempRoot` (with the marker, SE7) and `pipe.Pipe` (accept, read, outboxes, not-reading), each testable alone.
 4. `main`, `background`, `ask`, `read_settings` (270 lines) into `warden/cli.py` and `settings.py`.
What stays, some 800 lines: jobs, resources by scope, admission, the clocks, and a `_tick` that reads as a list of steps.
Do not split the loop into several threads, and do not move `_admit` into `dispatch.py`.

## Keep
 - One loop, one queue, state touched by one thread; the writer thread per connection; `_silence`'s clock gap.
 - Freeing nothing until the Drover's process is seen to have exited, by a handle taken at `hello`.
 - The first-instance flag as the one arbiter of two Wardens, with the root and the history touched only after it.
 - Rename aside, then delete in a thread. Junctions inside a job's folder are not followed (tried).
 - Suspended start of a service in its job object; spinners that end with their input.
 - `store.py`'s attitude to failure: say it once, go on, try again. The rest of Warden should copy it.

## Not looked at
Dispatch's decisions, store.py below its interface, Drover's run loop but for its connection, Lookout, WSL, behaviour over
a real sleep, the real machine's log and Warden. A race in `multiprocessing.connection` between `close` on the loop and a
send or read in a thread (a handle of None gives TypeError, which ends Warden) is possible by reading and was not forced.
