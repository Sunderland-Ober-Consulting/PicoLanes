# Review: the contract and the documentation (SP), release 0.17.2

Probes are in this folder: `probe1.py` (every position of a full job file replaced by 15 wrong values),
`probe2.py` (about 50 small job files), `runp.py`, `runp2.py`, `runp3.py`, `runp4.py` (real runs with
`--alone`), `r/t.mjs` and `r/t.py` (Node against Python), `docs.py` (dead links and names). All ran on a
copy of HEAD.

## Verdict
The contract is thorough and its ideas are sound: one unit, one namespace, two kinds of process, unknown
fields refused in the file and ignored on the wire. The checking behind it is uneven: structure is checked
well; unit attributes are not checked at all where they count, and there are several silent green runs.
The text has grown by accretion (17 versions in 13 days) into four documents that each tell the story of
the releases, and CLAUDE.md is the largest of them.

## Findings

### SP-1 high, CONFIRMED (runp4.py): a relative `.exe` is resolved in Drover's folder, not the process's
jobfile.py:613-616 and launch.py:33-47 look for `run[0]` in the process's `cwd`. launch.py:75-76 then
returns `cmd` unchanged unless it is a batch file, and run.py:889 gives it to CreateProcess, which resolves
a relative program against the *parent's* current folder. So `["build\\tests.exe"]`, which `check` calls good:
- fails with "cannot find the file" when Drover is started from anywhere but the process's cwd;
- **runs another checkout's build\tests.exe and reports PASS** when Drover is started from a second worktree.
  Reproduced: the job folder's `sub\mytool.exe` was whoami; started from a folder with another
  `sub\mytool.exe`, that one ran, PASS.
A bare name found only in `cwd` (launch.py:47) fails the same way. Services are right: the checker makes
their program absolute. Fix: `launch.args` puts the found absolute path in `cmd[0]` for every program.

### SP-2 high, CONFIRMED: a selection that matches nothing is PASS, exit code 0
run.py:2889-2893, `code if ran or code else 0`. `--only zzz`, and `--set q` whose pattern `c/renamed` no
longer matches a unit, print "0 pass ... PASS" and exit 0. An `--exclude` that matches nothing says nothing.
After a test is renamed, a set in a job file is green for ever. Also: patterns are `fnmatch`, so `[` is a
wildcard the text (job-file.md section 9) does not mention: `--only "c/t[1]"` ran `t1` and not `t[1]`, the usual
shape of a parametrised test's name. Fix: exit 2 when an `--only` or `only` pattern matched no unit once all
processes have listed; a warning for `--exclude`; a matcher of `*` and `?` only.

### SP-3 high, CONFIRMED: unit attributes are never checked where a job runs
Checker: jobfile.py:631-633 checks names in `defaults`, not values. Runner: run.py:1193-1204 takes a process's
list as it is. Only `drover try` (drive.py:_check_unit) checks types, and it too passes `w: 0.5`, `wall: -1`,
`priority: "fast"` as conforming. Observed in `run`:
- `"wall": "1"` in `defaults`: check good, **no limit in force**, a 3 s unit passed;
- `"needs": "afd"` (a string): iterated by letter, the unit holds `a`, `f`, `d` and not `afd`; PASS;
- `"needs": ["zzz"]` undeclared, alone: private to the job, no word (under Warden refused, server.py:1296);
- `"after": "x"` (a string): no order at all, `y` ran after `x` failed;
- `"retry": "2"` with a failing unit, or `"needs": 5`: **Drover itself dies with a traceback**, no result.json;
- a unit listed twice, or with the empty name, is taken.
Droverish says these are the rules, and a third-language author sees nothing. Fix: one `unit_problems(attrs)` used by
the checker (defaults), `try` and `run`; in `run` a bad attribute blocks the process as a bad version does.

### SP-4 high, CONFIRMED: a request for a lock the text does not allow there is dropped in silence
- `{"tree": "."}` in a process's `holds` or a unit's `needs` passes the check (`_needs`, jobfile.py:171, has no
  notion of where it is), and `_requests` (run.py:690-698) skips it. The author believes the checkout is held.
- **"Warden's own list of the machine's resources" does not exist** (design-server.md:557 says "Not built"), but
  job-file.md section 6 offers it twice, python/README names it, and the checker's error for an undeclared name
  advises `--known NAME`. Following that advice in the header's `needs`: scope falls back to `job`
  (run.py:703) and both `_take_job_needs` and `_greet` skip the request. The "machine" lock is not taken, PASS.
- `"wait": false` is accepted on a unit's or process's request and ignored; `"wait": "no"` or `0` means wait.
Fix: pass the position to `_needs`; remove `--known` and the two sentences until the list exists.

### SP-5 medium, CONFIRMED: with `slots`, a result that JSON cannot carry hangs the unit
process.py `finish`: `_done()` is inside the `try`, `emit(done)`, where `json.dumps` is, outside it. The comment
above says the unit is always reported. `return ("fail", exc)` with an exception, Path or numpy value as
message: with slots the thread pool swallows the TypeError and no `done` is ever sent (the run stood until
killed); without slots the process dies and the fault is called "its process exited". Node sends
`"msg":{}` for an Error, and dies for a BigInt. Fix: `str()` the message in both, and put `emit` in the `try`.

### SP-6 medium, CONFIRMED: `check` says good of files that `run` refuses or does not honour
`Problem` has the level "warning" and `_Check.warn` exists, and nothing calls it. So `check` is silent on: a
ninja build with `host: wsl` (run exits 2); `holds` on a Droverish process, `desktop`, `port`, `artefacts`,
`scratch`, `secret_env`, `on_timeout` (ignored by run); a `wrapper` that does not exist
(jobfile.py:615 skips the check); `["ninja", "-j 8"]` and `--parallel 8` on a ninja build; a duplicate JSON key (the last
wins, so an `after` can vanish); NaN as a limit; a process's `after` that names a unit nobody lists
(`c/nosuch`: the follower **runs**, where the same mistake inside a process is "not run", run.py:`_refs`).
`wrapper`'s placeholders are checked (jobfile.py:612,622) and never expanded: the raw text goes to the program
(jobfile.py:664, run.py:834), so `{root}\w.exe` fails at start though checked.
`{"tool":"ninja","run":5}` is a traceback (jobfile.py:568), the only crash the wrong-type sweep found.
The checker also refuses `{n}` in `cwd`, which section 2a allows.

### SP-7 medium, CONFIRMED: the version gates are wrong in both directions and buy nothing
- `system-load` in a file that says "0.1" is accepted, against job-file.md section 1 and README ("says 0.11").
  `node/drover.mjs` says "0.3" whatever its list holds, so a `priority` (0.17) is acted on from a 0.3 process.
- `"backstop": 0` at 0.1 is refused, `"follows": false` at 0.1 is not.
- Nine gates are hand-written in four styles (jobfile.py:212, 283, 350, 392, 468, 529, 541, 558, 719);
  `SINCE_02`, `SINCE_03` in `__init__.py` are dead.
- A gate protects nobody: the Drover that reads the file knows the field, and one that does not refuses it as
  unknown. All it does is make an author edit a number.
- **One number covers four contracts.** Seven of the seventeen versions (0.4, 0.5, 0.8, 0.12 to 0.15)
  gave the job file no field. `drover.process` stamps `"v": SPEC`, so a change of the
  monitor's messages makes every Python test program refuse to run under yesterday's Drover, though it says
  nothing new. `DROVER_SPEC` exists to avoid that and neither module reads it.
- README "Versions" says stay below 1.0 "until a prototype has run a real batch". wsl-project runs daily.
Alternative: `jobfile`, `droverish` and `monitor` each have their own number; the checker *derives* the least version
from one table `{path: since}` and warns, not refuses; a process module sends the version its list
needs. Cost: one release of work and a sentence to the projects; old files stay valid. (Against an owner's
decision in part: "a new field of the job file is a new version of the text", 2026-12-03. The proposal keeps
that and stops the other three contracts from moving it.)

### SP-8 medium, CONFIRMED: what a third-language author or a CI script needs is not in spec/
- **Exit codes** 0 to 4: stated whole only in the root README and python/README; in spec they are scattered
  in a dozen table cells, and README "Versions" says the command line is not covered at all, though job-file.md
  section 9 specifies `--only`, `--exclude`, `--set`.
- **`result.json`:** the main output, named five times, described nowhere; its members are only in
  run.py:2838-2858 (`not_run` is `result: null` plus `why`; `flaky`; `stopped`). No version in it.
- **The environment** a process gets: scattered over 2a, 2b, 6a, 7 and README. That Drover overrides a job
  file's own `TEMP`, and that the checker looks for programs on Drover's PATH, not on the `env` one, is said nowhere.
- 10 s to exit after standard input closes (run.py:48); no limit on listing but the 30-minute wait; a
  relative `logs` gets a subfolder for each run.
- The header table omits `processes` and `sets`; both files are headed "Version 0.11"; the `version` row stops at 0.11.
- Unbuilt things are in the normative voice: `--list`, `--repeat`, `--rerun` (section 9), files kept from
  `artefacts` (7), CPU limits from history and Warden's default limits (5). The truth is in another file's table. The owner's
  "Mark them" (2026-12-04) is kept in README and not where the reader is.
Fix: `spec/running.md` (commands, exit codes, result.json, environment); a mark "not built" in the row itself.

### SP-9 medium, design: the language has several ways to say one thing
- Exclusive use has three places and three words: `needs` (header, unit), `holds` (process), `defaults.needs`; for a plain
  process `holds` and `defaults.needs` are the same thing, and only one of them works for Droverish.
- A unit's attributes of a plain process hide in `defaults` (`wall`, `cpu`, `retry`, `expect`, `w`): `"wall": 10`
  on a process is "unknown field", with no hint of `defaults`. The text never says so plainly, and it is the
  first thing an outsider wants.
- Width has `w`, `width`, `follows`, `tool`, `backstop`, `lanes`, `copies`, `slots`, each with a list of what
  it excludes. A single `lanes` object (`{"least":1,"most":8,"how":"follows","idle":3}`) would have made
  the exclusions structural. Not worth a break now; worth it at 1.0.
- `sensitive`, `priority`, `backstop` and `system-load` overlap. CLAUDE.md says `sensitive` "quiets nothing". With
  `priority` a value `normal` would replace it.
- Six fields (and `holds` on a Droverish process) accepted and not acted on. Refuse them as `judge` is refused, until built.
None of it is broken. The order I would do it: hint for `wall`; refuse the unbuilt; `normal`; the rest at 1.0.

### SP-10 medium, CONFIRMED: Python and Node modules differ
| | Python | Node |
|---|---|---|
| control character in a name | refused | sent |
| `progress(i, None/null)` | throttled, no `of` | `of:null`, and **no throttle**: every call is a line |
| `case(..., wall: null, msg: null)` | left out | `"wall":0`, `"msg":"null"` |
| `unit.log`, `unit.cpu`, `popen`, slots | yes | no |
| child inherits standard input | gets an empty one | gets the protocol |
| width that follows | none | `follow()` |
`follow()` writes protocol lines in any plain process, since `DROVER_WIDTH` is set there too, not only beside `follows`.
There is no shared conformance suite. Fix: one table of cases (input lines, expected lines) in `spec/`, run
against both modules, the checker, and any third one.

### SP-11 medium, design: the documentation as a system
Measured: CLAUDE.md 742 lines, 9,200 words (56 KB) in every session; touched by 161 of 175 commits, 4,339 lines added and
3,597 removed in two weeks. 2,260 words of it ("The system in one page", 168 lines) restate spec/ and design.
spec/README.md is 7,800 words, of which the one table "What works" is 4,800, two of its cells over 1,500
characters each; "Versions" is written twice there (by version, then by field), and a third time in `job-file.md`, a fourth in
CLAUDE.md and a fifth in `__init__.py`. "Since release/version" stands 65 times in spec/README and 31 times in
job-file.md. All projects move together, so nobody needs which of 53 releases brought a behaviour.
Stale or contradictory, found by reading and by script:
- CLAUDE.md:207 "No work is in hand"; :401 "Lookout and the history store ... are the work in hand, above".
- CLAUDE.md:610 and owner-decisions "not chosen: Warden's ... history store". It is built, in SQLite.
- spec/monitor.md:7 says `timing` and `priority` came with release 0.17.2. They came with 0.17.0; the release
  script has rewritten that line twice (607e2ca, 687c6ee), the very error CLAUDE.md's release notes warn of.
- `drover/__main__.py` in `cmd_status` says `state` "is not" specified (it is since 0.12); `--past` help says two hours (30 days since 0.15).
- spec: "Version 0.11" at the head of two files (SP-8); `Warden's own list` (SP-4).
Sound, and checked: all internal file links resolve; every code name CLAUDE.md cites still exists; the test counts (325, 48, 7) are right.

**Target** (each fact one home):
| File | Holds | Size |
|---|---|---|
| CLAUDE.md | what this is, the rules of this repo, how the owner works, where to look, traps that bite any session | 150 lines |
| STATUS.md | in hand, waits for the owner, to watch, pins, open work. The only file a handover edits | 120 lines |
| topics/operating-warden.md | running Warden, restart, trial, settings, WMI | 90 |
| topics/releasing.md | the release steps, mostly replaced by a script in `tools/release.py` with a test | 40 |
| topics/testing.md | tests, the traps of tests | 80 |
| spec/README.md | terms, version rules, open points | 100 |
| spec/job-file.md, droverish.md | present tense only, no "since"; one generated field table each | 550, 230 |
| spec/running.md | commands, exit codes, result.json, environment | 120 |
| spec/CHANGES.md | one table: version, what it added, needs which Warden. The only place for "since" | 80 |
| spec/limits.md | known limits and what is not built | 80 |
| topics/design-*.md | reasons only; the "system in one page" goes to the head of design-server.md | as now |
| topics/archive/ | cdr-*, cdr6-*, design-review, fit-* but fit-ide-project-flag, plan-/jobfile-wsl-project, warden-slice, design-survey, prior-art: about 7,900 lines | not indexed file by file |
cdr-summary.md stays, cut to what is open.

**Checked by a test:** the release number in every file that names it; head versions of the spec files; every field in
`HEADER`, `PROCESS`, `SERVICE`, `UNIT` has a row in the spec and the reverse; each JSON example in spec/ passes the
checker; shared-services.md's JSON equals `service.json`; links. **Generated:** the field tables and the `since`
table from one Python table, which also drives the checker (SP-7).

### SP-12 low, CONFIRMED
- Two processes whose names differ only in case, or in a character that is replaced (`a:b`, `a_b`), write one log:
  one is lost (run.py `_open_log`). Seen with `a` and `A`.
- A BOM is refused as "decode using utf-8-sig". PowerShell 5.1 writes one by default; read with `utf-8-sig`.
- "a version this Drover no longer speaks" is said of `"x"` and `"0.017"`; a missing `version` gets a list of 17 and not the one to write.
- Droverish lines from a process marked `plain` are swallowed without a word (run.py `_on_line`): a test program
  given `--drover` and `plain` by mistake lists its units, gets end of input, exits 0, PASS with nothing run.
  (This one is worse than low for who hits it; a one-line warning mends it.)

## Keep
- Refusing unknown fields in the file and ignoring them on the wire, and saying why.
- One prefix, all else is log; the empty-line rule; `held` naming its width, with the reason given.
- The checker's shape: every mistake in one go, by name, with what to write. No crash in 1,680 mutations but one.
- `Set` heads checked; "passed / ended"; `"after":"all"` with `results`.
- The hash test on shared services: the model for the rest of the documentation.
- owner-decisions.md: decisions apart from status, dated, replaced and not appended.
- The root README as an outsider's path.

## Not looked at
monitor.md against server.py and Lookout; the holders' code; project topics for truth; behaviour under a Warden (the
Warden sides of SP-3 and SP-4 were read, not run); WSL; the ninja and `follows` runtime.
