# Runner review (RU): python/drover/run.py and its helpers at 0.17.2

Probes: `p/` beside this file (gen.py makes the job files, w.py plain programs, dr.py Droverish
ones, go.sh runs one with `--alone --width 4` from a scratch copy of HEAD). Other sessions were
loading the machine, so times are indicative; the growth and the outcomes are not in doubt.
No run was made under a Warden; what is said of Warden is traced.

## Verdict
Order, ending and the token accounting are careful. The weak part is the supervision of the
processes: one thread does all output, all limits and all file work, and knows a process by its
pipe instead of its handle. That gives wall limits that are not kept, false greens, and units
that hang or are failed though healthy. Selection and `after` also let a misspelt name pass.

## Findings

RU1 high CONFIRMED. run.py:2730-2750, 1156, 2425, 1007. Output starves the supervision.
 `_work` drains the queue until it is EMPTY before `_pulse`, `_limits`, `_dispatch`. Readers have
 no bound. `unit.out += text` copies the whole string per line (quadratic).
 - `big`: 10k lines 1.0 s, 20k 3.8 s, 40k (3.2 MB) 22 s; with a list append 40k 0.4 s, 200k 2.3 s.
 - `burst`: wall limit 2 s, 50k lines then 2.5 s asleep: result PASS, recorded wall 43.6 s.
 - `flood` with the copy mended: wall limit 2 s, prints for 15 s: PASS. So the starvation is a
   fault by itself.
 - `_finish` re-checks `cpu` (1017) and never `wall`.
 - Under Warden (traced): pings come from `_pulse` only, so after 300 s Warden ends this Drover
   (server.py:1482) and the whole job with it. Endless output grows memory without bound.
 Fix: drain at most N messages or 50 ms per pass; a tail plus the log file instead of `out`;
 a bounded queue; check wall in `_finish`.

RU2 high CONFIRMED. run.py:2609-2647, 2836-2894. Nothing ran = PASS, exit 0.
 `--only 't/zz'`, `--only '*x'` (matches the full name t/x, but line 667 matches the head `*x`
 against the namespace alone, so the process is never started), and a process that lists no unit.
 Line 2894 `return code if ran or code else 0` is equal to `return code`: the case was thought of.
 Fix: exit 2 for a pattern that matched nothing and for zero units run; keep a process when its
 namespace can match the pattern, `*` crossing `/`.

RU3 high CONFIRMED. run.py:942-963, 978-987. `"after": ["t/renamed"]` where t lists no `renamed`:
 `_refs` gives no units, `all([])` is true, the follower starts at once and the job is green.
 The order is lost as soon as a unit is renamed. The checker checks the namespace only. A unit's
 own `after` does it right (not run). Fix: an empty pick from listed processes is "names a unit no
 process listed": not run.

RU4 high CONFIRMED. run.py:884, launch.py `args`. A bare program name is not found through PATH.
 `launch.find` finds the PATH one (and the checker checks that), but `args` uses it for batch files
 only and hands `cmd` back as it was. CreateProcess then looks first in the folder of Drover's own
 python.exe. `"run": ["python", ...]` with Python313 first on PATH, and with it first in the
 process's own `env` PATH, ran pythoncore-3.14 both times; `cmd /c python` ran 3.13. A venv or a
 free-threaded Python chosen by PATH is silently not used. job-file.md section 2 says "as a shell
 finds it". Fix: give Popen the found path. But see RU5: the found path here is the install
 manager's alias, so the two need mending together.

RU5 high CONFIRMED; settles CLAUDE.md's "Not checked: whether units run as `python` ...".
 run.py:88-94, drive.py `_kill`, cpu.py.
 - Through the WindowsApps alias by path: a child that burned CPU for 3 s: 0.11 s measured,
   against 2.4 s through the real interpreter. `cmd /c python w.py burn`: 0.05 s. Any build.cmd or
   test.bat that calls `python` is so. `limits.cpu` and a unit's `cpu` are then silently not kept.
 - At the wall limit the child survives: `_end` ends the job object, which kills the root, and
   `_kill` then returns because the root has exited, so `taskkill /T` is never tried. `esc2`: wall
   limit 6 s, the child was alive at 10 s, held the pipe, and the job ended at 25.5 s when the child
   did. A child that never ends holds the job to its wait limit.
 - It does end with Drover (its own job object holds it).
 A plain `["python", ...]` escapes this only by RU4's accident.
 Fix: list the tree before ending it; better, a completion port on Drover's own job object, which
 names each new process, and put one with an ancestor in a copy into that copy's job.

RU6 high CONFIRMED. run.py:901-916, 1351-1386, 2407. A process's end is known from its stdout
 pipe, not its handle.
 (a) the root exits 0 while a child holds stdout: the unit runs until the child ends (12.5 s; for
     ever with no wall limit, and no wait clock runs since its lane is in use).
 (b) Droverish, every unit passed, a child of a unit holds stdout: every 10 s "was ended" (nothing
     is ended, the root having gone), then exit 4 at the wait limit.
 (c) a healthy process that closes stdout and works on for 8 s: killed after 5 s and reported
     `fail`, "exit code None"; the whole loop stands still for those 5 s.
 topics/cdr-failures.md:295-312 prescribed the cure for this very thing in Drover ("must be known
 from its process handle, not from its pipe ... end the copy's job object first"); `try` got it,
 the runner did not.
 Fix: a waiter thread per copy posts `exit`; then `meter.end()`, a short drain, and judge.

RU7 medium CONFIRMED. run.py:989-996, 2363-2372. A unit's `after` is judged before the list is whole.
 `_candidates` looks at units as each `units` line arrives; one that follows a name in a later line
 is made "not run" for good. Our own `serve` (and node's) sends 200 units a line: 250 units with u0
 after u249 gave 1 not run, FAIL (all 7 runs with 250 to 1000 units on the code as it is). The same for two processes in one namespace
 where one lists a second later. Fix: judge only when every live process of the namespace has listed.

RU8 medium CONFIRMED. run.py:1381. A Droverish process's exit code is never looked at when nothing is in
 flight. Exit 3 after the last `done`: PASS, no warning. A crash at shutdown or a leak checker's exit
 code is lost, as is a crash between units. `try` warns of it. droverish.md section 4 says exit 0.
 Fix: an error, or at the least a warning in the record.

RU9 medium CONFIRMED. run.py:1129-1147, 901-916. stderr and stdout are read by two threads with no order
 between them. A unit that writes its reason to stderr and then says `done` fail: in two runs of 150
 units, 20 and 4 had none of it in the failure or the record. For a plain process the log is closed
 at stdout's end; 280 tries lost nothing, so that half is PLAUSIBLE. Fix: judge a plain process
 after both ends; for Droverish one pipe for both, or let the failure's report wait for stderr to rest.

RU10 medium CONFIRMED. run.py:1047-1056, 918-922, 2855. The first failure of a plain unit that passes on
 retry is gone: the log is opened with "w" under the same name and `out` is recorded only for a
 final failure. The record says flaky and nothing says why. Fix: a log per try, a record of tries.

RU11 medium CONFIRMED. run.py:1190-1205, 1048-1051, 690-698. Unit attributes are not checked by `run` (by `try`
 they are). `"retry": "2"` raised TypeError: the whole job ended with a traceback, no result.json and
 exit code 1, "a unit failed". Any fault inside Drover gives 1 too. A `wall` that is a string is no
 limit, without a word. `"needs": "afd"` becomes the resources a, f, d; and alone an undeclared name
 is taken as a new resource of the job and the run is green, where Warden refuses the unit
 (server.py:1296). Fix: `_check_unit` in both; main turns an unexpected exception into exit code 2.

RU12 medium CONFIRMED. run.py:989-991, 2356. `_unit_after` builds a list of every unit of the namespace for
 every waiting unit in every pass; only `"after": "all"` needs it. 900 units: 24.5 s of a 31.7 s run,
 `_dispatch` 26.8 s; 300 units: 1.4 of 5.8 s. 2000 trivial units did not end in 60 s. This is at
 least part of CLAUDE.md's "Seen, not looked into: units of 10 ms go at 70 a second". With the list
 made only for "all", _dispatch fell out of the first four items. Fix: that line, then an index
 of units by namespace and a count of unmet `after`.

RU13 low CONFIRMED. run.py:1135-1147. A copy Drover itself ended for a neighbour's limit counts as a death of
 the innocent unit. Later one real crash of a copy with several units makes it `error`, "for the
 second time", on its first. droverish.md section 5 says that attempt is not counted. Fix: raise
 `deaths` only with no culprit.

RU14 low CONFIRMED on the class. run.py:416, 449-468, 2286. A process that follows and closes its stdin (allowed,
 job-file.md 6c rule 6) with offers standing is given the lanes when Warden grants them; it cannot be told,
 and `reclaim` returns at once as it is deaf: the lanes are idle until it ends. Alone one such lane was
 seen. Fix: void the grant when `send` fails, withdraw the offers; a token never told comes back at once.

RU15 low CONFIRMED by trace. run.py:1412-1422. Alone, `_lanes` takes tokens back without removing them from
 `js.tokens`, so `_passed_over` counts them for ever and the ninja build is taken to have idle lanes when
 free ones are shared between builds. `_home` is the right call. Two dispatch paths keep one ledger by
 different code, which is how it came about.

RU16 low CONFIRMED. run.py:657-686 against job-file.md section 9. A process that is both named (`--only t/x`) and
 followed by a chosen one is not brought whole: t/y was not run and `dep` ran as if t had passed.

RU17 low CONFIRMED. job-file.md section 7 "every process's tree ends with the process" is not so: a child that
 does not hold the pipe lives on, on no lane, until Drover ends (seen by the next unit). `mspdbsrv` relies on that. Say
 in the spec what is meant, or end the tree unless the process says otherwise.

Minor: line 721 makes a new mutex handle for every `_take`; line 2417 drops the problem when a fresh
copy cannot start and tries again every pass; `remove_tree`, `wait` and `taskkill` (no time limit)
run on the loop's thread.

## Where the structure caused it
RU1, RU6 and RU9 are one thing: there is no object that supervises a copy. Cut: a `Child` class that owns the Popen,
the meter, both readers, the exit waiter, the log and a bounded tail, with one sequence of events
(line, exit). run.py then keeps the job's state only. RU11 and RU8 come of `try` and `run` each having its own
reading of Droverish lines: one parser and one check for both.

## Keep
One thread owns all state, readers only post; the job object made before the process runs; `done` after the offers;
the reason for each unit not run; the watchdog; `Jobserver._still`/`came` (traced for leaks and for tokens given twice,
none found under Warden); `heard` naming the width; Link's sender thread; exit 3 and 4 kept apart from 1;
CPU over-limit judged by use and not by when it was seen.

## Not looked at
Runs under a Warden, real ninja builds, WSL, Ctrl+C by trial (read: a Ctrl+C in the loop is handled, before the loop
it is a traceback and the job object cleans up), services beyond reading, the Node module but for its list.
