# The owner's decisions

The owner's decisions about PicoLanes that stand, grouped by subject, each with its date
(YYYY-MM-DD), paraphrased where that is clearer and with the owner's own words in quotes
where the wording carries the meaning. Within a subject the newest comes last. The full log,
with the options that were put, how each answer was read and what was built after it, is in
`git log` (this file before 2026-12-09).

To add one: the date, the decision, and the owner's words where they matter. A decision that
reverses or replaces another takes its place here; where the old idea could come back by
accident, add one line "replaces the choice of DATE to ...".

## How to work and communicate

- **The primary concern** is "to make each process's jobs make good use of the machine while
  not destroying my UX." Builds count as much as tests. The approach stays flexible and
  reusable for future projects.
- **Nothing measures whether the machine stays usable: the owner says so** (2026-12-15, the
  review of 0.17.2, AR-5): "I am instantly aware when something goes awry with
  responsiveness/usability ... So let me be the usability probe." Chosen over a probe of its own
  and over a measure inside Warden.
- **No processor affinity around an unported command** (2026-12-15, the review of 0.17.2, AR-5:
  "Drop it"). A docs site's Node.js build would follow it and is short; a native C IDE's Python
  test runner sizes its pool by `os.cpu_count()`, which by the review does not follow it, and
  would crowd onto fewer processors; the script runner of a Win32 C project built with CMake and
  ninja takes `--jobs N`, which a `width` can give.
- **No floor for memory or disk** (2026-12-15, the review of 0.17.2, AR-10: "No, don't build"):
  Warden holds no grant back when either runs low, and does not warn of it. A counted resource in
  a job file stands in where a project needs one. Chosen over a warning in `status` and the log,
  and over a floor below which no unit starts.
- **The design comes first, then a prototype** (2026-11-28). The first version is the full
  prototype, "Full prototype" (2026-11-29); Warden's first slice is its first cut, not a
  different plan (2026-11-30, confirmed the same day).
- **The console is quiet by default:** "Verbose console output is good for debugging but
  shouldn't be the default."
- **The spec's wording is approved as written, and changes as needed** (2026-11-30): "We will
  make tweaks later if needed - that's the case with this entire project, since I own all the
  projects it'll be used in."
- **The spec has a single point of entry** (2026-11-30), the root `README.md`, for other
  sessions to find the rest.
- **Draft 7 of the design is approved** (2026-12-04): "The draft is approved", as a true
  account of what is decided and built.
- **The session's own choices are put to the owner** and stay proposed until the owner says
  they stand; a release, a commit or a build order does not approve them (practice since
  2026-11-30; "They stand" is the usual answer).
- **A held step is let go only by a word that names it** (2026-12-06): after "Not yet. I'll
  let you know when.", a later "continue" did not release the step.
- **WSL may be started by work done here** (2026-11-29): "You may start WSL BTW." Running a
  project's suite, in WSL or on Windows, still needs the owner's word.
- **This session may write `%LOCALAPPDATA%\Lanes`** (2026-12-03), through a process started
  outside the app, besides the repository and `%TEMP%`.
- **Remotes, submodules and pushes are the owner's** (2026-11-30): "I manage remotes,
  submodule settings, etc." The session pushes nothing and sets up no submodule.
- **Every run of the tests keeps its full output** (2026-12-04): "Let's ensure we won't run
  builds without keeping the full output. It can waste quite a bit of time." Both streams to
  a file, one file for each run.
- **A session starts no bare process to load the machine** (2026-12-08), and loads it by system load
  (2026-12-20): "For loading the machine, use system load in a jobfile." *Replaces the many
  CPU-spinning units of ten seconds of 2026-12-08.*
- **A trial that runs beside the projects' jobs** needs the owner's word; the owner has given
  it when the machine would not come quiet ("Quiet machine is not gonna happen today I'm
  afraid", 2026-12-06; "The machine generally isn't quiet I'm afraid", 2026-12-09).
- **The files read repeatedly hold how things are, not progress notes** (2026-12-09):
  "Please remove historical cruft from all `.md` files that we use repeatedly ... git is an
  ample source of historical context. We should not be keeping progress notes when the work
  they describe is completed." For this file: "Everything, but keep the decisions that stand
  dated. Feel free to paraphrase them as well." Research records (inventories, reviews,
  surveys) are not covered. Earlier: history is left to git
  (2026-12-04, 2026-12-06). **`WIP.md` is split** (2026-12-15, "Yes, stage 1", the review's
  SP-11): it keeps the rules and an index; `STATUS.md` says how things stand and what is open;
  `topics/operating-warden.md`, `topics/testing.md` and `spec/limits.md` have the rest; committed
  with no release (2026-12-15, "Commit, no release"). **The version
  history has one home, `spec/CHANGES.md`** (2026-12-15, "Yes, up to 0.18.1"): the other files of
  `spec/` say "since release" only for what came after the oldest pin, 0.18.1 at that time; committed
  with no release (2026-12-15, "Commit, no release"). **The
  documents are held to the code by a test that reads them with `markdown-it-py`**, and no test
  parses Markdown by hand (2026-12-15, "I don't want an ad-hoc markdown parser"; "Build stage 3 on
  `markdown-it-py`. Also, switch to it from our ad-hoc parser"): the tests' first package from
  outside the standard library, pinned in `python/tests/requirements.txt`; what projects run needs
  none. Committed with no release (2026-12-15, "Commit, no release").
  **The Python has one style, normalized by a tool that also catches mistakes** (2026-12-15, "I want
  style to be normalized as well. Choose the most suited tool to catch mistakes and normalize the
  style"): ruff, the session's choice, in `ruff.toml`; the rules and the 100 columns are the
  session's too. Committed with no release (2026-12-15, "Commit, no release").
  **TE11 comes after it** (2026-12-15, "Yes, TE11"): the bootstrap pinned by its commit, its files
  compared with git's, and a line kept of every run. Committed with no release (2026-12-15, "Commit,
  no release").

## The system and its parts

- **Names** (2026-11-28, the designer's at the owner's invitation): the system is Lanes (PicoLanes
  since 2026-12-26, "Making PicoLanes public"), the server Warden, the shared runner Drover, the window Lookout. The process interface is
  "Droverish please" (2026-11-28).
- **There is a central server** (2026-11-28; the decision of 2026-09-16 against one "is likely
  wrong"). It sees every job's progress, shows them in one small stay-on-top window, hands a
  build system its processors, and keeps a history of jobs.
- **There is a shared runner** every project uses, so that the job-side work is not
  "repeated, each copy half-baked in its own way" (2026-11-28). "We are not married to
  anything."
- **Drover is a Python package** (2026-11-28): "How about we write it in Python, and make
  Drover a Python package instead?" *Replaces the choice of the same day that Drover is a
  Node.js module.*
- **A Node.js `drover` module** gives the process side of Droverish only (2026-11-28): "just
  to make life easier." The Node.js test library sits "on the built-in runner at file grain"
  (2026-11-28). Minimal test runners for Python and Node.js, of one architecture; no pytest:
  "we don't use it".
- **The prototype Warden is in Python** (2026-11-30): "Yes, Python". The language of a Warden
  that is kept is not chosen.
- **A job needs Warden** (2026-11-28): "We write Warden, we use Warden, if it stalls we debug
  it and fix it." No failover to a single lane. A routine run that finds no Warden starts one
  in the background, with the owner's settings, and runs under it; with none started it exits
  (2026-12-02, "Option 2, with the settings file"). *Replaces the choice of 2026-11-27 that a
  run without the server carries on one unit at a time.*
- **`--width N` and `--alone` are for special circumstances only** (2026-12-02): "No routine
  tests/builds shall use them." What `--width N` is under a listening Warden was
  decided anew on 2026-12-19 (below, "at most N lanes"). `--alone` and `DROVER_STANDALONE` stand as spelled (2026-12-04).
  This and the choice above hold on Windows; on Linux a run goes alone by itself (2026-12-26,
  "Making PicoLanes public").
- **Warden decides each unit's start** (2026-11-28). A job keeps its own queue and offers the
  units that are ready; Warden "lets it know when each unit can go". A worker lives "long
  enough to be able to do a reasonable amount of work to justify the overhead of its
  starting".
- **Units are small:** a runner chops work into "reasonably small units" that the first free
  lane takes; "a unit should not take less than say 1-2 Windows ticks" (2026-11-28); very
  small cases are grouped into one unit.
- **One interface between Drover and what it runs** (2026-11-28): a process lists its units on
  standard output, runs the one Drover names on standard input and answers when it is done;
  protocol lines carry a prefix; plain commands need not speak it. Each unit runs a fixed
  number of times, by default one.
- **No adapter in Drover; programs learn the interface** (2026-11-28): "I would make the
  existing [project's] process accept a flag that makes it speak Drover's language via the
  pipe." A process speaks Droverish or is a plain command of one unit.
- **The checker's syntax stands** (2026-11-28): "The syntax choices are fine." (`after` forms,
  resource requests, `width` as `[least, most]`, `env` `null` removes, an unknown field is a
  mistake, a process exits 0 when standard input closes.)
- **Unit names are scoped to a namespace, by default the process's own** (2026-11-28):
  "Namespaces are optional, by default each process gets a unique namespace."
- **Placeholders in a job file** (2026-11-28): "Yes add placeholders" (`{name}`, `{root}`,
  `{jobdir}` in `run`, `cwd` and `env`).
  **A parameter's value may hold `{root}` and `{jobdir}`, a default and one the caller gives
  alike** (2026-12-21: "I want to expand the placeholder in parameters, not only parameter
  defaults"): they are replaced in it as in a command, for each process's
  host, so that `"{jobdir}\\build\\launcher"` means the job's own build unless the caller names
  another. *Replaces the same day's "Expand in defaults", under which a caller's value was taken
  as written.* As proposed with that one and not reversed: no other placeholder, another
  parameter's included, is expanded in a value; the history key keeps the value as written.
  **Any other placeholder in a value, the caller's too, is a mistake reported before anything
  runs, and `{{` and `}}` are literal braces there as in a command** (the same day, "Report a
  mistake, double braces as escapes"). Chosen over keeping a caller's other braces as written.
  Chosen over refusing every placeholder in a parameter's value. **It comes with version 0.25 of
  the text** (the same day, "Yes, version 0.25"): a job file whose parameter's value holds
  `{root}` or `{jobdir}` says at least 0.25, so that an older Drover refuses it and does not pass
  the value on literally. Chosen over a patch release with no version check. In release 0.25.0.
- **WSL's distribution and user are named once, in the header** (2026-11-28): "Yes, in the
  header". There is one Warden, on Windows, and it counts WSL's work too; Drover on Linux is
  for WSL, not for CI.
- **vitest takes part only as a process under Drover** (2026-11-28): "Yes, under Drover only -
  why not." A `vitest` started by hand is not counted.
- **A native C IDE's Python test runner takes full part in the dynamic allocation** (2026-11-29):
  "I don't want for [the project] to just take a few lanes available on start and keep using
  them." It runs as one process with many units in flight ("Yes, one process").
- **A unit's output from a process that runs several at once**: in the `done` line, or as
  tagged lines, both in the spec; the `done` line is built first (2026-11-29).
- **Work after a process's last unit is a last unit** (2026-11-29): "A last unit."
- **A Droverish process that exits with a code other than 0 when no unit of it is in flight is
  an error** (2026-12-12, the review of 0.17.2, RU8: "For RU8, I'd go with an error."): the run is
  BROKEN, exit code 2, as it breaks `droverish.md` section 4. Chosen over a warning, so that a
  leak checker's or a crash's exit code at shutdown is never lost in a PASS.
- **What a unit writes to standard error before its `done` is the unit's** (2026-12-12, the
  review of 0.17.2, RU9: "A: exact wait"): Drover handles a `done` only once the copy's
  standard error has been read to the end of what is in its pipe, and holds that copy's later
  lines meanwhile. Chosen over one pipe for both (a line of standard error could land inside a
  `done` line) and a fixed wait (a guess). A plain process is judged once both its outputs
  have ended.
- **A batch file's `python` is kept in the job by the PATH** (2026-12-12, the review of
  0.17.2, RU5: "A: interpreter on PATH"): where the first `python` on a Windows process's
  `PATH` is the install manager's alias, Drover puts the interpreter's folder in front of it,
  in that process's `PATH` only. Chosen over ending the escapees by their parent chain (B) and
  leaving it a known limit (C).
- **No process escapes a job through the install manager's alias** (2026-12-20, "Both: resolve
  and recapture", on the owner's "Tackle the python install manager so that the processes won't
  be escaping the job objects"): the alias by its full path is started as its interpreter too, in
  Drover's commands and in the services Warden starts; and what one of the alias's launchers
  that a unit's or a service's job started starts outside the job is put back into it.
  Chosen over each of the two alone. `py` was found not to escape (a trial of the same day).
  **The session's choices in it stand** (2026-12-21, "The choices are good"): the launcher and
  interpreter that cannot be put back are ended when the job is ended, not when it is closed;
  a Droverish process's own job for a unit is not watched; it comes in release 0.24.4.
  **Warden looks for the launchers, and tells the Drovers that ask** (2026-12-30, the owner's idea:
  "would a Warden doing it and sending it to Drovers (when they "subscribe" to these reports) help?";
  "Build it" on the messages as proposed). What looks is one module for both, `lanebase/launchers.py` ("The process looking could
  hopefully be a Python module shared between Drover and Warden"). `--alone` keeps its own look: it is mostly used by itself on
  CI, where the cost does not add up. The oldest Warden provided for stays 0.20, though the owner offered to
  raise it: Drover keeps its own look anyway. **The session's choices in it stand** (2026-12-31, "They stand"): Warden sends each new launcher to every job
  that asks, and not only to the one it belongs to; `moving` stays the last word; a 32-bit Python no longer
  looks at all.
- **Seven small points of the spec** from a project's study (2026-11-29): "Yes, all seven".
- **Progress inside a long unit** is a `progress` line with a total and updates (2026-11-29);
  it is "no excuse for long units".
- **`judge` and `cases` are reserved placeholders** (2026-11-29): "not to be used now,
  possibly to be specified later." The checker refuses them.
- **A job file replaces a chained command** (2026-11-28): "if you need to run things one
  after another, just write a jobfile, not play with fancy command line pipe chains."
- **Named subsets of a job file: `sets` and `--set NAME`** (2026-12-03): "Yes, add sets". The
  followers of an excluded process run, the excluded one counting as passed for them
  (2026-12-03).
- **`DROVER_WIDTH` for every plain process** (2026-12-03): "Yes, DROVER_WIDTH"; Drover's value
  wins over the job file's `env` (2026-12-04).
- **A batch file (`npx`, `npm`) is started by Drover** through `cmd.exe` with Drover's quoting,
  and the checker refuses an argument that cannot be quoted safely (2026-12-04, "Option 1").
- **Unit processes run below normal priority by default**, with an opt-out per unit
  (2026-11-28).
- **Accounting is unified, per test case** (2026-11-28): "I want Warden to [...] collect
  detailed feedback from everything that runs on its lanes." Measurement goes through the
  server and runner the same way for every project; no job pauses the whole machine.
- **A command says which Warden is running** (2026-12-04): "A command (Recommended)" —
  `status` and `status --json` give the release and the version of the text.
- **The factoring of the review of 0.17.2 stops before its stage 6** (2026-12-13): "Stop before
  stage 6". `Runner` keeps a run alone and a run under Warden (no `Alone` and `Session`); the
  order within a job by chain length is to show whether the split is wanted.
- **What stage 1 left and stages 7b to 7d are done before chain order** (2026-12-13): "Let's do
  stage-1 leftovers, then 7b-7d. The Warden's code has been touched recently and not released
  yet, so now is our chance." They go out with the release that restarts Warden anyway.
- **A third package that Drover and Warden both import** (2026-12-12, the review of 0.17.2,
  section 5, FA-8: "Yes, add it"): `python/lanebase/` holds what both wrote twice or more (job
  objects, process start, removing a tree, the pipe's name, the protocol and release
  constants). *Replaces the session's rule that neither package imports anything shared;*
  Warden still does not reach into Drover's logic, nor Drover into Warden's.
- **Drover need not work under an older Warden** (2026-12-04): "We have full control over who
  runs what. If we want to restart Warden, we tell other sessions to stop their Drovers, then
  we restart, tell other sessions about a new tag to use, and all is good." Again
  (2026-12-18, on Drover taking a Warden that did not answer for one before release 0.5.0):
  "We own Drover and Warden and there's no need to keep Drover compatible with Warden older
  than 0.20." **Drover's nine allowances for a Warden before 0.20 are removed** (2026-12-18,
  "Remove the nine"): the release checks of `older_warden`, `status_text` and the shared
  resource, and the `welcome` fallbacks for service lanes, units, system load, priorities,
  ports, first tokens and `drover stop`. `sated` stays: Warden 0.20.0 does not say it. And the two
  found after the list (2026-12-18, "Remove the two too"): `drover status --past` on a Warden
  before the record, and the monitor's fallback for a Warden before the open watch; committed (2026-12-18,
  "Commit"), and released in 0.21.1 (2026-12-18, "Release 0.21.1").
- **Warden provides for no Drover before release 0.21.13** (2026-12-19, the review of 0.21.2, DS-11:
  "Let's do DS-11", "Raise the floor"): the floor of `python/tests/skew.txt` goes there from 0.17.3, no
  project being pinned below it, the tests' own Drover moves there first, and the five members of
  `welcome` that only Drovers up to 0.21.0 read are gone. How the protocol changes is in
  `design-protocol.md` section 1. **A run under an older Warden is still warned and not refused**
  (the same day, "Approve and commit"): no field needs a Warden newer than 0.20, so a refusal would
  stop only runs that work.
- **The running Warden moves forward, never backward** (2026-12-30, on how the history is laid out): "there are
  no older Wardens. We can assume that the running Warden versions move forward, never backward." So the
  history need not stay readable or writable by an earlier release. **The tests' bootstrap release may be moved for it**
  if that is needed: "Wardens are stable and newer versions aren't any less trustworthy I think."
- **The history says how long work waited** (2026-12-19, the review of 0.21.2, DS-9: "Start DS-9"): a
  unit's time on offer and a job's steps before its first unit. It is the scheduler's own delay, and
  not a measure of whether the machine stays usable, which the owner keeps ("let me be the usability
  probe"). The session's choices in it stand (the same day, "Approve and commit"): the figures are in
  the file and in `python -m warden.waits`, and in no message to a monitor; of the resources a unit was
  held up for, the first alone is kept; a job's start is its Drover process's; the lanes that stood
  free are reckoned from the rows, and the dispatcher counts nothing.
- **The rate of short units: measured on a quiet machine first, then Drover's pass mended**
  (2026-12-18, "Run them", then "Mend it"). Under a trial Warden of budget 8, with units that
  sleep, 250 to 1,000 units of 10 ms went at 260 to 340 a second, and 4,000 at 112, Drover busy
  all the while: a pass looked over the copies for every unit that waited (the review of 0.17.2,
  RU12). A pass now stops looking at a process's units once none of them can be given a place
  nor a copy started for it, with Warden and alone, and a start lists the namespace only for
  `"after": "all"`; two tests count the units looked at, not the time. The measurement on a
  machine that others keep full is held for its own word, since it loads the machine. **An
  index of ready units comes next, in three steps** (the same day, "Build the index of ready
  units next", then "Three steps"): the scans that need only the running units go over them,
  and the list of all units is kept as they are listed; every change of a unit's state goes
  through one place, which keeps counts by namespace and a queue of units made final; then
  the units that could start are kept in the one order, entering and leaving as units are
  listed, end and start. Chosen over one change. **A unit's `state` is a property** (the
  same day, "Make state a property"): every change of it, wherever it is made, passes through
  its setter, which keeps the counts and the queue. **Step 3's second half is built** (the
  same day, "Build it"): the pass that makes offers stops once no further ready unit could be
  placed, by a count of the ready units of each process by what they need and by being
  exclusive. Chosen over stopping at the first half, which the session had recommended unless
  jobs of thousands of units were coming. **The CPU meter's `ctypes` classes are made once**
  (the same day, "Mend the meter"), not at every reading. All of it released in 0.21.2
  (2026-12-18, "Release 0.21.2").
- **A copy that exits before `listed` beside healthy ones costs them nothing** (2026-12-19, the review
  of 0.21.2, DR-3: "Let them finish"): it is an error, and the job is BROKEN, but the copies that
  listed run every unit, and no further one is started beside them. The process's first copy, or
  the one started when none is left, still ends the process. Chosen over ending every copy, and
  over letting only the units in flight finish. Replaces the choice of 2026-12-18 to follow the spec
  as it then stood ("Follow the spec", released in 0.21.2); `spec/droverish.md` section 5 is changed.
  Released in 0.21.12 ("Release 0.21.12").
- **Release 0.21.2 is installed** (2026-12-18, "Install it"), against the session's advice to
  wait, since all of it is Drover's and runs under Warden 0.21.1. No restart was asked for.
  **So are 0.21.4,** whose mends are Warden's, **0.21.5** (the same day, "Install it" for each),
  **0.21.6** (the same day, "Install 0.21.6"), **0.21.7** (2026-12-19, "Install 0.21.7"),
  **0.21.8** (the same day, "Install 0.21.8 when ready"), **0.21.9** (the same day, "Install 0.21.9
  when ready"), **0.21.10** (the same day, "Install 0.21.10"), **0.21.11** (the same day,
  "Install 0.21.11"), **0.21.12** (the same day, "Install 0.21.12"), **0.21.13** (the same day,
  "install 0.21.13 when ready") **and 0.21.14** (the same day, "Install 0.21.14"); no restart was
  asked for any. **0.22.0 is installed, and the machine's Warden was restarted into it** (the same
  day, "When ready, install 0.22.0, restart when safe"). **0.22.1 is installed** (2026-12-20, by "Release
  0.22.1"); no restart was asked for.
- **A critical review after release 0.21.2, by a mix of Fable and Opus agents** (2026-12-18,
  "a suitable mix of Fable and Opus agents to do a critical design and code review of Lookout,
  Warden and Drover"): five reviewers, one lens each. **It is filed in `topics/` as the review
  of 0.17.2 was, and DR-1 is mended first** (the same day, "File the review, then mend DR-1"):
  a build's tokens go back and its offers are withdrawn when its unit ends
  (`topics/review-0.21.2.md`). Released in 0.21.3 (the same day, "Tag a release, then
  proceed in suggested order"); the rest goes in the order the session proposed: WC-1,
  then DS-2/WC-2 and DS-3, all three released in 0.21.4 (the same day, "Release 0.21.4"), and DS-1, LK-5 and WP-1's
  guard in 0.21.5 ("Release 0.21.5"). Then WP-2 (the same day, "Start
  WP-2"), released in 0.21.6 ("Commit & release"), WP-7 ("start wp-7") and WC-8 ("Start WC-8"),
  released in 0.21.7 (2026-12-19, "Release 0.21.7"). Then WC-3 (the same day, "Start WC-3"),
  released in 0.21.8 ("Release 0.21.8"). Then WC-4 (the same day, "Start WC-4"),
  released in 0.21.9 ("Release 0.21.9"). Then WP-5 (the same day, "Start WP-5")
  and WP-6 ("Commit, then start WP-6"), both released in 0.21.10 ("Release 0.21.10").
  Then WP-3 (the same day, "Start WP-3")
  and WP-4 ("Commit, start WP-4"), which is no fault, then DR-2 ("Commit, start DR-2")
  and DR-7 ("Commit, start DR-7"); WP-3, DR-2 and DR-7 released in 0.21.11 ("Release 0.21.11").
  Then DR-6 (the same day, "Start DR-6", "Commit") and DR-5 ("Start DR-5"), and DR-3 ("Commit, start DR-3"),
  all three released in 0.21.12 ("Release 0.21.12"). Then DR-4 (the same day, "start DR-4"),
  with its choices ("Your choices are approved"): processes of different hosts may share a namespace,
  where the review's other way was to refuse it; units do not wait for a process that has not
  started, which may itself follow them; and the sentences in `spec/job-file.md` section 3 and
  `spec/droverish.md` section 5. Then WC-5 (the same day, "start WC-5"). Both released
  in 0.21.13 ("Commit, release"). Then WC-6 (the same day, "go for WC-6"), with its choice
  ("Approve the WC-6 choice"): a job's first try at what it holds for its run is left to Warden's pass,
  and what an older job waits for but cannot use yet may go to a newer one, where the review's
  other way was to keep it; and the sentence in `topics/design-server.md` section 5. Then WC-7 (the
  same day, "start WC-7"), with its choice ("Approve and commit"): the spinners are kept, at rest,
  for 10 s after system load is let go; and the sentences in `topics/system-load.md` section 4. Both
  released in 0.21.14 ("Release 0.21.14"). Then DS-4 (the same day, "Start DS-4"),
  with its choices ("Approve and commit"): the wait for a Warden that is stopping counts toward the
  default 30 minutes, where the other way was to leave it out as a wait for lanes is; a job file
  with mistakes is refused before that wait; and the sentences in `spec/running.md` section 5 and
  `spec/limits.md`. With it, a `stop` line is read while a job waits to begin (the same day, "Mend the
  stop line"), with its choices ("Approve and commit"): one `stop` is enough there, as with `drover
  stop`; and the sentence in `spec/job-file.md` section 10. Then DS-5 (the same day, "Start DS-5"),
  with its choices ("Approve and commit"): Warden's first answer is waited for as a silent Warden is in
  the job, a line after 10 s and exit code 3 after 5 minutes, left out of the wait limit, where the
  review's way was to ask again; the answer to `drain` too; and the sentence in `spec/running.md`
  section 5. With it, `drover status` tells a Warden that is slow from none (the same day, "Mend
  status"), with its choices ("Approve and commit"): it waits 10 s; exit code 3 for both, where the
  other way was a code of its own; `--json` then gives `warden` with both members `null` and `state`
  `null`; and the sentences in `spec/README.md` and `spec/running.md` section 2. All
  of it released in 0.21.15 ("Release 0.21.15"). What DR-5 had left, the chains between two large
  processes, is mended in 0.24.1 (2026-12-20, "Do the small mends", "Let's release").
- **The session's choices in those mends stand as built** (2026-12-19, "Approve all", put to the owner
  as a list: WP-2, WP-3, WP-5 to WP-7, WC-3 to WC-5, WC-8, DR-2, DR-3, DR-5 to DR-7, with the wording in
  `spec/`). Four were put with another way, which was not taken:
  - After a further copy failed at its start, no more are started beside the others for the rest
    of the job, and one that prints no list in 120 s is taken the same (DR-3). Not: one more try.
  - A job is refused at once, exit code 2, while Warden's temporary folder cannot be used (WP-3).
    Not: the job waits for the folder.
  - No limit is put on the length of a message to Warden; one too large for memory ends its own
    connection (WP-7). Not: a limit such as 64 MB.
  - A job that lost its connection keeps a block it was granted whole, its unused lanes too, until
    its process has exited (WC-5). Not: the unused lanes are free at once.
- **A critical design and code review after release 0.29.0, five lenses** (2026-12-26, asked
  whether one made sense: "Would it make sense to run a comprehensive critical design review and
  code review? Code review should include good factoring and good SWE practice."; then "Five
  lenses"): the design where it changed since 0.21.2 (Linux, being public, defaults that follow
  the machine, which Warden a machine gets); Warden's core; Drover; Linux and the platform layer;
  factoring and good engineering practice across the Python. Lookout is left out. Read only, as
  the review of 0.21.2 was, and filed in `topics/` as it was (the same day, "Commit it").
  **WK-1 and WK-2 are mended first** (the same day, "Start WK-1, WK-2"), the swap's faults, with
  the session's choice ("Approve and commit"): the jobs have the grace to come back after a swap,
  and 30 s at least (`swap.COME`). Not: a window of 30 s whatever the grace. Then DV-1 and DV-2
  (the same day, "Start DV-1, DV-2"), the wrong results under `--repeat` and `retry`, with the
  session's choices ("Approve and commit"): a unit that ends before its N tries has its worst
  failing try's result, and else none, so it is not run, where the review's other way was a `why`
  that says so; the run says `repeat: NAME ran T of N` for it; and the sentences in
  `spec/running.md` section 1. All four released in 0.29.1 (the same day, "Release 0.29.1"); of
  a project with two sessions open, the newest is told of it (the same day, "[the session],
  newest"). **The machine's Warden is swapped onto 0.29.1 by `--replace`** before the review's next
  item (the same day, "Update Warden first"). **The default brake follows the budget** (the same
  day, the review's DE-1/WK-3, "Budget+overdraft"): with no `brake` in the settings file it
  engages at the budget and the overdraft, one above the budget at least and never past all the
  processors, and lets go one below that: 14 and 13 on 16 as before, 7 and 6 on 8, 4 and 3 on 4,
  none on 1. *Replaces the session's rule of two short of all the processors, let go three short.*
  Chosen over no default brake below 12 processors, and over keeping it. **The processors counted
  are those the process may use** (the same day, the review's DE-3/LX-6, "Usable everywhere"):
  fewer than the machine's under an affinity mask or a container's CPU quota, for Warden's
  budget, overdraft and brake as for a run alone's width and its `timing` lanes. Chosen over the
  usable count for a run alone only, the session's recommendation, and over leaving it. With the
  session's choices ("Approve and commit"): a file that names `budget` and no `brake` has the
  brake of that budget; the meter keeps the machine's scale, so `at` is checked against the
  machine's processors and the words say them (**since 2026-12-30 the default's marks are higher by the processors outside a mask,**
  "Raise the marks", the review of 0.33.0, WK-8: 15 and 14 for 8 of 16. Chosen over a meter of the mask's processors
  alone, and over leaving it); on Windows a machine of more than one processor
  group goes by the machine's count, and the job objects' CPU rates are not read.
- **The review's item 7, the first steps of the factoring plan** (2026-12-27, "Start item 7").
  **Its step 0, SW-1's fault, is a commit of its own** ("Approve and commit"): `run` reports as
  errors what `try` refuses of a `units` line and a `done` line, from one checker each in
  `droverish.py` that both use, written now and not in step 3; a problem does not stop the
  unit, and a wrong `slots` is 1. **Its step 1, a Droverish copy for the set-clock harness**
  ("Approve and commit"): `Script` and `DroverishCopy` in `tests/drover_virtual.py`, of 0.1 s a
  unit, `pass` and 0.05 s to leave by default; three tests of `test_drover.Run` have twins of
  their names in `test_drover_clock.Droverish`, run alone, both kept for a release before the
  owner is asked whether the real ones go. **Its step 2, `ReadyIndex`** ("Approve and commit"):
  the ready index in `drover/ready.py`, behaviour unchanged, checked by a random test against the
  plain rule written first; with the names `reorder`, `taken` and `final_since`, `Counter`s for
  the counts, `Proc.open` left in `Runner`, `made(u)` with no `listed`, and the plan's dozen jobs
  compared by eye left out, the random test standing for it. **Its step 3, one reader:** what
  `try` refuses of a `log` line, a `progress` line, an unknown protocol line or a list line after
  `listed`, `run` says as a warning, its exit code unchanged, and a `progress` value that is not
  a number is not kept (2026-12-27, "Warn"). Chosen over ignoring them as before and over errors
  as `try`. **`try` follows `after` as `run` does** (the same day, "Try as run"): a unit that
  follows one that did not pass is not run, with `run`'s words, unless the pair says
  `"ended": true`; one rule for both. Chosen over `try` running it once the other has finished.
  Approved with the session's choices ("Approve and commit"): the records `Listing`, `Listed`,
  `Done`, `Log`, `Progress`, `Ready`, `Unknown`, each with its `problems`, and `judge_after` and
  `not_listed`; a warning once for each process and kind, none for a copy Drover ended or a plain
  process; a `units` or `listed` line after `listed` ignored; `run`'s words for a wrong `result`
  those of `try`; a declared skip and a unit `--only` leaves out passed for `after` in `try`.
  **Items 6 and 7 are release 0.29.3**, of version 0.29 of the text (the same day, "0.29.3"): no
  field is added, so a patch, its row saying the floor of Python 3.12. Chosen over 0.30.0.
- **After the review's order, Drover's minors that change a run's result** (2026-12-27,
  "Drover minors, DV-5 first"): DV-5 first, a plain process's `retry` that overwrites the
  failed try's log; then DV-4, DV-3 and DE-8 (`--list`'s exit code, `--only` and a followed
  process, `--list` and `after`), and DE-1's rest, the brake's wait and the wait limit. Chosen
  over the swap's edge cases, the newcomers' documents, retiring the three twinned tests, the
  two kept failures and the factoring plan's steps 4 to 8. **A retried plain process's tries are
  appended to its one log, each after the first under a marker line** (the same day, "Append,
  marked"): `<process>.log` as before, the last try at its end, as a Droverish copy's log holds
  every try of its units. Chosen over a file for each later try and over numbering every try's
  file as `--repeat` does. With the session's choices ("Approve and commit"): the marker
  `@ try K of N (the try before: RESULT)`, N the most tries, `retry` and one; the spec's "since
  release 0.29.4"; a plain `Plan` of the set-clock harness with an exit code for each start.
  **`--list` and `try` follow `run` where DV-4 found them laxer** (the same day, "All three, as
  run"): `--list` checks the selection by `run`'s rule and words, exit 2 when every `--only`
  fits nothing; `try` makes a Droverish process's non-zero exit after a clean close an error,
  and gives a `timing` unit its copy alone. Chosen over mending `--list` only and over leaving
  it. With the session's choices ("Approve and commit"): one function for the rule,
  `judge_selection`; `--list`'s words before the names; the rule written into
  `spec/job-file.md` section 9, where it was not; `try --job` taking the process's priority.
  **A followed process is brought whole though the selection names some of its units** (the
  same day, DV-3, "Code to spec"): the units the patterns pick keep `--repeat`, the rest run
  once, marked `(brought)` by `--list`. Chosen over changing the spec's "whole". With the
  session's choices ("Approve and commit"): a plain process left as it was, its one unit picked
  and keeping its `--repeat`; the sentence in `spec/job-file.md` section 9. **`--list` and a
  list that needs what an earlier process makes** (the same day, DE-8, "Say it, and hint"):
  `spec/droverish.md` says such a list cannot be had from `--list` and may be stale, and where a
  process that follows another does not list, `--list` says that it does not run what it
  follows; its exit code stays 2. Chosen over not starting such a process, over reading the
  projects first, and over leaving it. With the session's words ("Approve and commit"): `note:
  process P follows B, which --list does not run: a list made from what that makes cannot be
  had here`, and the rule in `spec/droverish.md` section 4. **A job the brake holds back is
  told so** (the same day, DE-1's rest, "Say it"): Warden still says it waits for `lanes`, which
  every Drover's default wait limit spares, with a `why` that names the brake; and the
  history's free lanes leave out the lanes the brake held. Chosen over a wait kind of its own
  that the wait limit counts, and over leaving it. A Warden change: a release, and a restart at
  the owner's word. With the session's choices ("Approve and commit"): the `why` `held back by
  the brake while the machine is busy, until fewer than N processors are`; Drover saying a
  begun job's `why`, which the question had called built when it was so only before the
  `welcome`; the sentences in `topics/design-protocol.md` and `topics/brake.md`. **These five
  are release 0.29.4**, of version 0.29 of the text (the same day, "Release 0.29.4"): no field
  is added, so a patch. Of it are told the sessions of eight projects that pin PicoLanes, of
  z80js's two the newer by its number (the same day, "Eight, z80js-11"). **The machine's
  Warden is swapped onto 0.29.4 by `--replace`** at once, under three jobs (the same day,
  "Restart Warden onto 0.29.4", then "Swap immediately, it's ok."), not after the jobs held.
- **Next, the swap's edge cases WK-6 and DV-7** (2026-12-27, "Start WK-6 and DV-7"): the old
  Warden dying between `taken` and `gone`, and a unit's `done` sent on the old link while Drover
  looks for the new Warden. Traced in the code first, the findings and the ways to mend them put
  to the owner before anything is written. Chosen over the newcomers' documents, retiring the
  three twinned tests, the factoring plan's steps 4 to 8 and DE-6's choices. **W2 keeps a handle
  on W1** (the same day, WK-6, "Yes, handle on W1"): opened when W2 reads `given`, while W1 is
  surely alive; once W2 has taken the services, a link to W1 that ends without `gone`, or a
  `taken` that cannot be sent, is weighed by that handle, waited on up to about 2 s: W1 gone,
  W2 goes on as the owner and logs that W1 died in the swap; W1 alive, W2 refuses as before. What
  W2 does after `gone` is under the crash log as its loop is. Chosen over looking up W1's pid at
  the end of the link, which a reused pid can fool, and over leaving it. **Drover holds its
  `done`s from `moving` until the `welcome`** (the same day, DV-7, "Hold till welcome"): the
  units that end meanwhile stay among the resume's grants, their `done`s are said after the
  `welcome`, and the resume's `done` and `cpu` leave them out; so W2 records them as a unit that
  ran across the swap, `lost` and then `done` with its result, also after a link that met W1
  once more. Drover alone, no field added. Chosen over a field of `resume` that names them, and
  over leaving it. With the session's choices ("Approve and release"): `swap.DIED` of 2 s,
  looked at every 0.05 s, the handle opened as W2 is made and before it takes; the log line
  `process N died in the swap, after this one had taken what it was given: this one goes on
  with its jobs and services`; every exception but `Refused` from `take_over` written as
  `CRASHED in the swap`, also one before `gone`; Drover's `done` count and CPU counted as a
  `done` is said, not as it is made, which ends a double count of a `done` kept for later;
  the sentences in `topics/replace-under-jobs.md`. **Both are release 0.29.5**, of version 0.29
  of the text: no field is added, so a patch.
- **The three twinned tests of `test_drover.Run` go** (2026-12-28, "Go for 3"; the factoring
  plan's step 1): their twins in `test_drover_clock.Droverish`, kept beside them through 0.29.3 to
  0.29.5, stay. Chosen over the tests that fail under a full machine, telling the projects of the
  push of `spec-0.29.5`, the factoring plan's steps 4 to 8 and the review's open findings. **The
  part of `test_repeat_runs_an_all_unit_once` that its twin lacks stays** (the same day, "Keep
  it"): a plain process that says `"after": "all"` runs once under `--repeat`, a real-process
  test of its own, `test_repeat_runs_a_plain_all_process_once`. Chosen over dropping it too.
- **Of the review of 0.33.0, Lookout's findings first, then Warden's log, then WK-4 and WK-5, then DV-1, DV-5 and DV-6, then the test tools**
  (2026-12-30, "Fix Lookout first", "Fix Warden's log", "Fix those", "Fix those", "Mend the test tools"; `review-0.33.0.md` says what
  each mend is). The last, with the crash of `suite.py` after a stopped run, was checked by selected tests and no
  whole run, the machine's queue being long ("Run tests selectively"). **The session's choices in it stand** (the same day, "They all stand"): the tests a
  stopped run did not get to are not run again and not named in `runs.csv`; `not-run` in its `again_failed`; and a
  function run only at import picks by what uses it, where the least was to name the line. **Of DV-1, DV-5 and DV-6, the session's choices stand** (2026-12-31, "They stand"): a job that ends in a swap waits 5 s at most for the
  Warden that takes over (chosen over 10 s, with the slowest swap at 4.6 s); a unit cut short after a failed try is named, with that try's output; and in `spec/running.md`, `why`
  beside the result of a failed try, and `tries` 0 only for a unit never started.

## Sharing the lanes

- **The budget is 12 lanes** (2026-11-28), shared as fair share, small jobs first: every job
  is served first for its first 30 lane-seconds, then shares (2026-11-28). *Replaces
  predicting a job's length from history (2026-11-27).*
- **There is no free unit or free lane** (2026-11-28). *Replaces "one free unit per job".*
- **The order within a job by chain length comes right after the review of 0.17.2**
  (2026-12-12): "The ordering work in drover should be sequenced right after we're done with
  the review tasks." It is design-server 4.6 (the longest chains first, by expected times), as
  proposed for a job whose longest chains become ready behind a build and start after the units
  offered before them. The window of offers (twice the width) is to be chosen by chain length
  too. How units with no expected time are ordered is still to be put: 4.6 offers them first;
  the proposal put them after.
  **The session's choices in it stand** (2026-12-31, "They stand"; `chain-order.md` section 3).
  **Kept in Warden** (2026-12-13, "A: in Warden"; `chain-order.md`): each offer carries its
  chain in seconds, and wherever Warden takes one of a job's offers it takes the longest chain
  first, then the oldest. Chosen over Drover alone withdrawing and offering again.
  **A unit with no expected time is reckoned as a typical unit** (2026-12-13, "As a typical
  unit"): the median of the job's known times, alone and inside chains, ordered by chain as
  the rest; with no known time in the job, zero, which gives the order listed. Chosen over
  first (design-server 4.6) and last (the proposal).
  **Warden's history comes first** (2026-12-13, "Warden's history"): for the chain, a unit's
  time is the median of its last ten passing runs, else its listed `expect`. What `expect`
  does in dispatch today is not changed by it.
  **A longer chain takes a place in the window** (2026-12-13, "Yes, withdraw it"): when the
  window is full, the standing offer with the shortest chain is withdrawn for a ready unit with
  a longer one, and is offered again in its turn. Chosen over leaving standing offers.
  **One order for plain processes and units** (2026-12-13, "Yes, one order"): longest chain
  first, ties in the order listed. Chosen over plain processes first, as today.
- **Lanes are shared among jobs** (2026-11-29): "Keep by job", not among checkouts first.
- **The allowance is tightened** (2026-11-29): "Yes, tighten it". A `go` charges the unit's
  expected time times its weight when known, and the allowance gives first service only up to
  an even share of the budget.
- **`--width N` under Warden is at most N lanes** (2026-12-19, "At most N lanes", then "Build it" on
  the rules and the wording of `width-cap.md`; the review of 0.21.2, DS-7). The job has none set aside
  and takes its turn like any other; a service's lanes are not among the N; an N over the budget is
  taken, and the budget bounds it; it is version 0.22 of the text; the state's old members of a
  block stay, empty. Chosen over cutting it, over one ordinary wide grant and over leaving it.
  *Replaces the block of exactly N of 2026-12-02 and all that was decided on it: that one that waits
  freezes the others ("Go for A."), that its idle lanes are lost ("Yes, keep them lost"), "Approve all
  three", "A: void the block", and "Go for B" with its "Note A" on DI-8b, which cannot come now.*
  Released in 0.22.0 (the same day, "Release 0.22.0").
- **A job that waits to hold a resource for its run waits in the dispatcher** (2026-12-12): "A:
  in the dispatcher". Its waiting hold is a request with a stop there, under the rules of a
  unit's request for a place, so that other jobs' new units wait their turn behind it and the
  cycle check and the simulator see it. Done last of the mends of section 2 of the review of
  0.17.2.
- **A unit wider than its job's own width is refused at the offer** (2026-12-04): "Yes, refuse
  it".
- **Warden tells every running Drover of a changed budget** (2026-12-04): "Yes, tell them".
  A unit above a budget lowered during its job's run waits ("Yes, it waits", 2026-12-04).
- **A stop is lifted while another need is held for a job's whole run** (2026-12-04): "Yes,
  lift it".
- **"CPU availability" is Warden's count of lanes, with measured load as a brake** (2026-12-20,
  "Lanes, load as a brake", on the rule of 2026-12-04: "Warden lets Drover
  release a unit (task), based on CPU availability at the time"): a unit starts by the lanes free, as
  built; the machine's measured load may only hold grants back, never allow more than the lanes.
  Chosen over lanes alone and over measured load alone. **The brake measures the whole machine**
  (the same day, "Whole machine"): its busy time, PicoLanes' own units included, so that units using
  more than they declare hold back new grants too. Chosen over the load outside PicoLanes alone.
  **It engages at 14 of 16 processors busy for 2 s** (the same day, "14 of 16, 2s"), and lets go
  below 13 (the session's figure, put with it); a setting in `warden.json`. Chosen over 15 of 16
  and over the budget, 12. **Lookout shows the lanes it holds back with a dotted pattern** (the
  same day, the owner's request): **every lane free while the brake is on** (the same day,
  "Every free lane"), chosen over only those that ready units would take. **It is off while a job holds system load** (the same day,
  "Off under system load"), whose point is a full machine. Chosen over leaving the busywork's
  own CPU out of the measure. **The brake is kept in the history** (the same day: "for the
  purpose of analyzing system performance, and for the sake of completeness of the history we
  retain, the brakes should be stored, so that they can be plotted just as backoff lanes are
  plotted"): **its changes on and off, and the machine's measured busy processors averaged over
  each 10 s** (the same day, "On/off and load"). Chosen over the changes alone and over the load
  each second. The held lanes follow from the changes and the lanes on record. **In Lookout's
  larger views the held lanes are dotted as a backstop's idle lanes are hatched, and the load
  is a line over the chart** (the same day, "A line over the chart"), on the lanes' scale, its
  value in the tip. Chosen over the tips alone and over nothing in Lookout yet. **The session's
  choices in the brake stand** (the same day, "Brake's open choices are approved"): those of
  `topics/brake.md` section 7, and letting go below 13. **Measured under real load, it is left as
  it is** (2026-12-29), and **Warden samples what loads the machine while it is on** (the same day):
  its snapshots go to Lookout through Warden, "so that right-clicking on any braked lane would show the
  snapshot of what processes were causing braking", and a process launched from Claude is connected to
  its session if there is any way ("that would be awesome, but if not, that's fine too"). **Lookout lists the processes above 0.5 of a
  processor, and those with a session** (the same day). **Drover says which session started it** (the same day,
  "Build it"), since a shell that has exited cuts a job from its session. Chosen over
  the session's proposal of a sampler beside Warden, run for a day or two.
- **The load's line has no gap between samples up to 11 s apart** (2026-12-30, "Join small gaps"; the review of 0.33.0, LK-5).
  Chosen over Warden saying when each sample began, and over leaving it. The session's own: Warden's `lanes` answer goes by the
  same rule, so that the spec says one thing.
- **A job's CPU time counts the units that run** (2026-12-30, "Let's do the status fix"): nine jobs of one long unit each showed
  none, and looked idle. The session's choices: it goes with Drover's ping, each 5 s; it is the job's figure, and no unit's by
  itself; and a unit inside WSL is left out until it ends.
- **The brake's snapshots are compressed on disk, and stay for 30 days** (2026-12-30, "Build it"; the review of 0.33.0, WK-9).
  Chosen over keeping them for 14 or 7 days, and over leaving them as text at some 250 MB. The table of the grants, whose
  rows could be a third smaller, is left as it is: that is a step of its own, not asked for.
- **Long units get no limited width** (2026-12-20): "Let's abandon this idea. It trades off
  progress (throughput) for latency, and I don't want that." Chosen over a reserve of lanes for
  short units on the whole machine and over a cap on each job's long units; a job of long units
  may take every lane nobody else uses, as before.
- **The jobs are served evenly again, and not the one with the least left first** (2027-01-01): "it preempts longer jobs with shorter ones. In principle, a
  barrage of short jobs will be a denial of service. So we have to undo that change". Replaces the decision below of the same day; `long-jobs.md` section 6.
- **The first 30 lane-seconds of a job are served first no more: the setting `boost`, 0 by default** (2027-01-01): "Let's add a setting to adjust the
  initial 30-lane-second boost, 0 means disabled. Make 0 the default." Replaces "small first" as the default; the allowance stays for the overdraft.
- *(Undone, above.)* **The job with the least left to do is served first** (2027-01-01: "Simulate it", then "Go ahead with your work."), in place of the even share past a job's
  first 30 lane-seconds; the setting `order` has the even share back. **On the owner's conditions:** a unit whose CPU time was never measured is one whose time
  is not known; what projects read says that the same name is the same work; and their sessions are told what not to do. The session added that times far
  apart are not known either (`long-jobs.md` section 5). Its three choices stand ("They stand", the same day): the new order is the default; times more
  than three times apart are not known; and what a job has left counts for half once it is there 5 minutes, a guess of which no other value was tried.

## Resources and cycles

- **A tree request may name a lock file that Drover holds** (2026-12-30, "Design it", then "Approve, build it"), so that tools run by
  hand and a job shut each other out; stride's session asked. Chosen over declining for now, the session's recommendation: it saves one
  process a job and 0.3 s. Approved with it: refused after a second whatever `wait` says, Windows only, a record of the holder in the
  file, a fixed byte (`tree-lock-file.md`).
- **Resources have three lifetimes**: the unit's, the process's and the job's (2026-11-28,
  "yes, that keeps it simple").
- **A job file may declare a resource of any reach, machine-wide included** (2026-11-28):
  "Allow machine scope".
- **One waiting unit of each job goes before a later job's hold for its run** (2026-12-18, the
  review of 0.21.2, DS-3): "One unit per job". Chosen over all the units that waited before the
  job asked, behind whose queue the job would wait, and over leaving the unit to its job's wait
  limit.
- **No unit is overtaken for a resource without end** (2026-12-19, found with DS-10 of the review of
  0.21.2): "Mend all three". A new job's turn counts from its `hello`, a shared grant counts as
  a turn, and a unit that needs several resources takes none whose turn is another job's while
  another unit can go. *Replaces the rule that a job never granted a resource goes first.*
- **Counts that disagree: the smaller is in force and the later job waits** (2026-11-29):
  "Wait, smaller count". *Replaces the refusal of the later job (2026-11-28).*
- **The resource of one checkout is `mode` on a tree need** (2026-12-04): "Mode on tree need",
  version 0.6 of the text.
- **The cycle check is built** (2026-12-04): "Build it" (against the recommendation). A job
  that closes a cycle has its units refused and ends; the others go on.
- **Warden is the broker of desktops, lanes and temporary directories** (2026-11-28): "As long
  as Warden is alive, no temp dir will outlive its job." Desktops: Warden brokers them and
  Drover asks on a process's behalf; "Stand-alone tbbroker is still useful for other people
  who work on [the docs site], if they don't wish to install Drover. However, Drover should
  handle desktop leasing." *Since 2027-01-01 the broker, a process of its own, has the desktops, and
  Warden passes them on ("Services").*
- **Warden's temporary root is `C:\lt`** on this machine (2026-12-03): "Yes, C:\lt", for
  tests whose goldens need `TEMP` on `C:`. *Replaces `D:\lt` of the same day.* The
  code's default stays under `%TEMP%\lanes`.
- **For `mspdbsrv`, a job's own endpoint** (2026-12-04): "Job's own endpoint" — Drover sets
  `_MSPDBSRV_ENDPOINT_` for every Windows process of a job that does not name it. "All choices
  approved" (the eleven of release 0.9.2).

## Limits and waits

- **Drover turns Windows' error dialogs off for every run** (2026-12-30, "Turn them off"), whoever starts it: a program that
  Windows refused to start stood in a dialog box, about ten times on the owner's desktop, and its unit held its lanes
  until the box was closed. Chosen over leaving the setting as the run finds it. The session's choice: the dialog of
  a crash goes with it, and services that Warden starts are left as they are.
- **CPU-time and wall-time limits, separate** (2026-11-28); a unit with all defaults takes its
  limits from the job's. A unit may be ended on history's evidence when it uses many times its
  usual CPU time: "A failed unit can always be forced to have longer timeout" (2026-11-28).
- **CPU time is measured and limited inside WSL too** (2026-12-20): "Both, as on Windows", in place of
  "Windows only" of 2026-12-04. By the cgroup of each copy (`wsl-cpu.md`).
- **In a process with slots, the process reports each unit's CPU time** (2026-12-04): "Let's
  go with process reports." A unit that ends over its `cpu` limit is `error` ("Yes, error").
  A unit's children are counted: "Go for options 2 and opt-in 3" (`unit.popen`, and
  `serve(..., children=True)`).
- **A job that only waits is ended at a limit** (2026-12-04): "Yes, as designed" —
  `limits.wait`, 30 minutes by default, exit code 4; it covers the wait for `welcome` ("Yes,
  cover it") and a run alone ("Yes, alone too"); a line about a minute into a wait says what
  the job waits for ("Yes, add it"). `"wait": null` means no limit; the default stays 30
  minutes ("With null").
- **A unit that names no wall limit is ended after 2 hours** (2026-12-29, "Yes, 2 hours"), under Warden,
  as a setting of `warden.json`; a job's own limit wins, and a job can say that it has none. Of some
  874,000 unit runs on record none that passed took over 2 hours, and two over one. Chosen over 1
  hour and over no default. Released in 0.33.0 (the same day, "Release 0.33.0"). A limit by a unit's own past was not put as an option: at ten times its longest recent
  run and 10 minutes past it, dozens of runs that passed would have been ended. Built the same day: `wall` in
  `warden.json`; a `wall` in the job's `limits` stands in its place, and `null` there is no limit, version
  0.33 of the text.
- **A `wall` in a job's `limits`, whatever it is, turns that default off for the job's units** (2026-12-30, "It stands"), a
  number as well as `null`. Against the recommendation that only `null` does so.
- **A job keeps the default limit it was told as it began** (2026-12-30, "It stands"), through a swap of Warden and a
  reload with another. Chosen over following the setting, which would need a message more.
- **A Warden started with options, a trial's or a test's, has the 2 hours too** (2026-12-30, "Give trials it too"). Replaces
  the session's choice that it has none, as it has no brake, and is against its recommendation.
- **A unit ended at that default says what to do** (2026-12-30, "Use the new wording"): "it ran for 7200 s, the limit for a unit
  that names none, and was ended; if it needs longer, give it a `wall` of its own". It said that Warden's settings gave the limit.
- **The default wait limit leaves out a wait for lanes alone** (2026-12-04): "Let's go for
  option 1." A `limits.wait` the job file names still covers every wait.
- **A silent Warden is waited out** (2026-11-29): "Yes, wait it out". Drover pings every 5 s,
  says so after 10 s, and ends its job only when the pipe breaks or after 5 minutes of
  silence, a constant in `run.py` (2026-12-04, "They stand").
- **Sleep and hibernation are left out of every duration** (2026-12-13): "let's make the time
  accounting more robust so it's not fooled by system sleeps" ... "Sleeps and hibernation, that
  is." Of the two ways put (A, one clock that skips a gap in which the process did not run; B,
  Windows' own record of standby and hibernation, subtracted), **"A, then B if needed"**. This
  machine sleeps in Modern Standby, which `QueryPerformanceCounter` and the "unbiased" interrupt
  time both count; one job, J-129, was aged ten hours, eight of them asleep.
  **A unit's run that spanned a sleep is not kept among its expected times** ("Drop them"): its
  pace was a throttled one. **The clock's looking thread runs time critical** (priority 15:
  "make the 4Hz 'clock following' thread high priority", then "Time critical"), so that only a
  real-time process can starve it.
- **Warden may end a Drover whose connection is gone, after a grace** (2026-11-29): "Yes,
  after a grace" (30 s, a setting).
- **A Drover that hangs with its connection whole is ended by its own watchdog and by Warden**
  (2026-12-04): "Yes, both" (Warden's figure is `silence`, 300 s unless set).
- **Warden's sends leave its dispatch thread; its file work stays on it** (2026-12-04): "Yes,
  sends only". A client that does not read is shown after 60 s and its connection closed
  after 60 s more.
- **A fault inside Warden that can be pinned on one job ends that job only** (2026-12-02):
  "Option 2 please." A fault that cannot be pinned on one job ends Warden (2026-12-04, "Yes,
  end Warden"), logged under `CRASHED` (2026-12-02: "ensure that if Warden crashes due to an
  exception, there's a log file of that"). **But a fault in what Warden only shows or
  records ends no job** (2026-12-11, the review of 0.17.2, SE4: "Yes, guard them"): the
  monitors' batches, the lanes' numbers and the record of what ran, the answers about the
  past. It is logged as a `FAULT`, the monitors are dropped and start afresh, and Warden goes
  on. The rule above stands for dispatch and for the rest of the loop.

## Warden day to day

- **Warden runs in the background, outside the app** (2026-12-02): "start Warden in the
  background, without a monitor, so that it stays up for other session's use."
- **The logon file starts it from `<checkout>`** (2026-12-25, "Yes, repoint it"): the
  repository moved there from another folder, and its old folder and drive are gone. **The files
  in use name the new place** ("Yes, those five"): `WIP.md`, `operating-warden.md`,
  `which-warden.md` and `perf-records.py`; citations of where things were, in other topics and the
  review probes, are left as written. The tbbroker's `VENDORED.md`, the fifth, is left too: it is
  part of the service's definition, whose hash is its version, and a change would make a new one.
- **Settings, log and history live in `%LOCALAPPDATA%\Lanes`** (2026-12-02): "Option 3 ... The
  latter location makes more sense to me." The settings file is read at start and on an
  explicit request to reload (2026-12-02); a file that cannot be used starts no Warden ("Yes,
  start nothing", 2026-12-04). The settings are the owner's.
- **`--stop` winds down, `--abort` drops everything** (2026-12-04): "Make `--stop` wait for
  things to wind down - let existing jobs wrap up but don't allow new jobs. Have `--abort`
  drop everything and exit." A run that meets a stopping Warden waits and starts the new one:
  "The jobs that need the old warden to wind down should wait and let the new one start."
- **The day-to-day points of Warden's slice and cuts are approved** (2026-12-02, "I approve
  them all"; 2026-12-04, "The other points are approved").
- **Which Warden a machine gets: both a start at logon and a replacement of an idle older
  one** (2026-12-07): "Both (Recommended)". The logon entry is a file in the owner's Startup
  folder, written by the session ("Startup file, I write it"). A newer run that finds an older
  Warden with no job, no service and no stop asked has it stop and starts its own, only on the
  usual pipe ("They stand, build").
- **What is left open of the security of Warden's pipe is accepted** (2026-12-18, the review of
  0.21.2, WP-1): "Accept the risk". The pipe keeps Windows' default descriptor and does not
  refuse remote clients, and a client does not check whose process listens, so that a false
  Warden on the name would be believed. Each takes a second, hostile account. That a listener
  may not act as who connects is built (`lanebase.connect`).
- **Warden is installed by release** (2026-12-15, the review of 0.17.2, AR-9: "B: install by
  release"): the machine's Warden runs from a copy of its release under
  `%LOCALAPPDATA%\Lanes\warden\<release>`, not from the checkout that started it. Chosen, against
  the recommendation, over a small mend (Warden leaves the checkout's folder after its start and
  says where it came from) and over leaving it. Built ("Yes, build it", the same day), in
  release 0.20.4 ("Commit and release please", the same day). **A step at the release installs it**
  ("A: at the release", the same day), from this checkout and out of the tag; a project's run
  installs nothing. Chosen over each run installing its own release when that is missing.
  **A start takes the newest installed release** ("A: newest installed", the same day), also when the
  run's own is newer, and an idle Warden is replaced when it is older than the newest installed, not
  than the run's own release; with none installed, the run's checkout's, as before. Chosen over the
  run's own checkout when its release is newer than any installed. **The word that names a release
  covers installing it** (2026-12-19, the review of 0.21.2, DS-6: "Go for DS-6. Start with the cheap
  half"). *Replaces the choice of 2026-12-15 that installing is a word of its own;* uninstalling, and
  installing any other release, still are. Every release is installed, one that is Drover's alone
  too ("Both stand", the same day), since a run warns when Warden is older than its pin. The first one installed is 0.20.4 (2026-12-16, "Yes, install it"), and the
  machine's Warden was restarted into it ("Restart when safe", the same day). 0.20.5 is
  installed (2026-12-18, "Install it"), and the machine's Warden to be restarted into it
  ("Restart when safe", the same day). 0.21.0 the same ("Install, restart when safe", the
  same day). 0.21.1 the same ("Install, restart when safe", the same day; "Commit, no release").
  The session's choices in it stand (2026-12-16, "Stands", "Decisions 3-5 stand as well";
  `installed-warden.md` section 4), but that **an install or a removal first asks the running Warden
  which folder it runs from**, the owner's proposal ("Yes, build it"), with Windows' refusal to
  rename a folder in use kept behind it. **The last three installed releases are kept** ("B: keep last three", the same day):
  an install removes the older ones, never the one that runs. Chosen, against the
  recommendation, over keeping all.
- **A Warden that can be replaced under running jobs: planned swaps only** (2026-12-19, the review of
  0.21.2, DS-6's larger half: "Start the design", then "Planned swaps only"): a newer Warden takes over
  from one that runs, with its jobs and services kept (`replace-under-jobs.md`). One that crashes or is
  ended by `--abort` still ends its jobs. Chosen over a crash too, and over not building it.
  **A command starts a swap, at first** ("Command first", the same day), at the owner's word each time,
  as a restart; a run that finds an older Warden may start one later. **While a job runs whose Drover
  cannot move, the command refuses and names it** ("Refuse, name it", the same day), over waiting for
  that job to end. The design is approved, and the first step of its building ordered ("Approve, start
  step 1", the same day), the second ("Start step 2"), the third ("Start
  step 3"), the fourth ("Start step 4") and the fifth, the machine's own Warden by the same command
  ("Start with the next step"; all the same day).
  **How the swap was built otherwise than designed stands** ("All four stand, with one tweak", the same
  day): the new Warden listens beside the old one; a job that waits to begin gets a new number; a unit
  that ran across a swap has two records in the history; and the times of 5, 10 and 60 s. The tweak:
  "The new Warden starts at a high process priority (highest below realtime), and only drops to normal
  priority once it fully took over the jobs."
  Two additions of the session's stand ("Both stand", the same day): the swap is refused also while a
  job has lost its connection; and a resource that two jobs say they have is logged, and both run.
  **On the machine's usual pipe only an installed release takes over** ("All three stand", the same day):
  with none installed the swap is refused, where any other start takes the checkout's code. It is not
  refused when the newest installed is the release that runs already; and `spec/README.md` says that a
  Warden can be replaced while jobs run. Released in 0.22.1 (the same day, "Release 0.22.1"), with DS-9,
  DS-10 and DS-11. **It was tried with units inside WSL, the LLVM cache and tbbroker on an isolated
  Warden** (2026-12-20, the owner's order), the cache server being a stand-in; the real one, which cannot
  be isolated, need not be tried ("Stand-in is enough").
- **A restart of the machine's Warden is the owner's word** each time ("Restart when safe"):
  the project sessions that use PicoLanes let their jobs finish and start none, `status` shows no
  job, then `--stop` and `--background` from this checkout, and the sessions are told. Where
  `--replace` can be used, it is used in place of a stop and a start, and no session need hold
  for it (2026-12-23): "Warden supports hot restarts, so we don't need to wait for a no-jobs
  condition"
- **0.26.1 is started on the machine before the projects are told of it** (2026-12-24, "Before you
  tell anyone, install and start the newest Warden as none is running now"): the 0.26.0 had been
  stopped by `--stop` with no job, and `--background` started the installed 0.26.1.
- **The start that timed out on 2026-12-24 is looked into** (the same day, "Look into it"):
  a project's Drover 0.25.1 had the idle 0.26.0 stop, and its start of 0.26.1 hung for 120 s.
  **Mended in release 0.26.2** (the same day, "Mend in 0.26.2"): `start_warden` gives its child
  no standard input, where it inherited the pipe that the stop reader waits on. **Committed and
  released** (the same day, "Commit and release"). **Installed and swapped in at once by
  `--replace`** ("Install, then --replace"), so that no Drover from an older pin finds an idle
  older Warden to stop; chosen over an install alone and over none. **The sessions of the projects
  that use PicoLanes are told of 0.26.1 and 0.26.2** ("Tell all four", then "Tell [the fifth]"), where
  a project had two.
- **An `"after": "all"` unit follows every unit of its namespace,** of every process, as Drover has
  done; `droverish.md` section 4b, which said "of the process's list", is reworded to say so in a
  release 0.26.3 of the text alone (2026-12-25, "Yes please"). A project that relies on it was
  asked first, at the owner's word ("ask [its session]"), and chose it: a unit of its follows the
  units of another process of its namespace. Chosen over changing Drover to the old text.
  **Committed and released** (the same day, "Commit and release"). **Installed and swapped in by
  `--replace`** ("Install, then --replace"), as 0.26.2 was, though its code is 0.26.2's: so that
  the running Warden stays the newest installed. Chosen over no install.
- **A start of Warden in the background logs each of its steps** (2026-12-20): "Yes, log each step",
  over a third trial on a guess. A start by a project's Drover after a swap took 120 s and left the
  machine with no Warden for 15 minutes; trials on a pipe of their own, idle and under system load,
  did not show it again (`operating-warden.md`).
- **Warden says why it ends at a logoff, and the next one says when it did not** (2026-12-29, "1+2: If a
  Warden starts and sees no log entry for shutdown, it goes with (1). In all cases, it records the
  logoff/shutdown (2)"): it logs a logoff or a shutdown of Windows as it is told of one; and one that starts
  and finds no line of the one before it for how that ended notes so, with its process, when it last wrote, and whether
  Windows has started again since. Put as either; both chosen. Built the same day (`python/warden/goodbye.py`).
  **The lines' words stand, and the line of a stop and of a swap says which it was** (2026-12-30, "Say which"): "it was asked to stop,
  and no job is left under it" or "another Warden has taken over", which one line said of both.
- **The session's choices since release 0.30 stand** (2026-12-29, "They all stand"): when Warden looks at the
  processes and takes a snapshot, the menu's place and words, and any point of a braked column of the chart; the
  rule and the words for a unit that may hang; `{python}`'s wording and limits; `--progress`'s name, variable, line and
  object; the warning of a process that `limits.cpu` leaves out; and, inside, the WSL trace's times,
  the row "A run under Warden" and the names of what became public in Drover's runner.

## Services

- **Warden starts services itself, at a job's request** (2026-12-02): "Yes, reverse it for
  services only". Units and ordinary processes are still started by Drover on Warden's `go`.
  *Replaces the hand-over of 2026-11-28, in which Drover started a service suspended and
  handed it to Warden.*
- **A project needing resources with independent lifetimes uses several jobs** (2026-11-28).
  A service that several jobs need is kept until the last is over, plus "a configurable
  hold-on period" (2026-11-28).
- **The job holds its services for its whole run** (2026-12-03): "Option 1 is fine."
- **Services end with Warden** (2026-12-03): "Option 1 is fine."
- **Two jobs that declare one service differently: the later job waits** (2026-12-03): "Option
  2 please." Name, scope and `version` decide whether two declarations are one service, and
  everything is compared where there is no `version` ("Option 3 is fine"). An idle old service
  is ended early for the waiting job ("End the old one early", 2026-12-04).
- **The five smaller points of services, and what Drover is told** (2026-12-04): "I approve
  all five. For #2, the Drover should be told about the discrepancy, and about what env did
  the service start with. It's then up to Drover to use that information. For now, it
  doesn't."
- **A service that dies while jobs use it is told to them and not started again** (2026-12-04):
  "Yes, tell only". The next job that asks gets a fresh one.
- **The service for a server that may be there already is a lease holder** (2026-12-06):
  "Lease holder" — it takes the starters' lock and uses a server that is there or starts one.
- **Warden keeps a service's standard input open and closes it to ask the service to leave**
  (2026-12-06): "Warden keeps stdin open", for every service ("Every service"); a `stop`
  command is run as well, and the tree is ended after 10 s. The nine choices in it: "I approve
  all nine choices."
- **A service may hold lanes** (2026-12-07): "A service holds lanes". They count "While a unit
  uses it". "Let the service definition specify which of the two behaviors (wait vs start at
  once with overshoot) should be used for the service. For the LLVM cache, select start at
  once." The draft's other proposals and what the building decided: "They stand".
- **Shared services are defined in this repository** (2026-12-07): "I still want individual
  job files to be able to declare their unique servers. But server configurations we clearly
  use across the repositories will come from this repo." A clone on another machine must work
  with nothing seeded. Another project will use them, "especially the broker for
  private-desktop testing".
- **The draft of shared services: "Everything stands"** (2026-12-07), with two changes: the
  broker is the docs repository's executable, imported here — "It is my job to keep the broker
  up-to-date here" — and the cache server's program is to be an executable the owner writes
  in another session, which finds the newest install. Until then: "A python holder is a fine
  temporary workaround" for the broker, and its seven choices stand (2026-12-07).
- **A shared service keeps no checkout that started it** (2026-12-30, "Do it now", on stride's request as it was put: `hold.py`
  leaves the folder, at a new `version`). **Built otherwise, and it stands** (2026-12-31, "It stands"): the holder's `chdir` was
  tried and the folder was kept, by the Python install manager's launcher, which waits in it. So the declaration that projects copy
  says `"cwd": "/"` and gives the path through `{root}`; `hold.py` and the `version` are as they were, and no project waits
  for another. `llvm-cache`'s says the same, which was not asked for and stands too, not tried with real processes (`shared-services.md` section 3.5). **The projects are
  told** (the same day, "Tell them"): those whose job files declare a shared service.
- **Projects take the shared broker declaration, not their own** (2026-12-08): "Let the
  relevant session(s) know to not re-declare their own broker please."
- **The LLVM cache server's shared definition** (2026-12-09): "It needs to point to the newest
  tB available on the system, and that would be on the user's desktop for us." Its program is
  a holder in Python here ("Python holder here"), standing in until the owner's executable
  holds by itself. The holder puts a server it starts in a job object of its own, as version
  `lease-v6-t4-2` ("Holder jobs the server"); its version name and running the server, with a
  line on standard error, when no job object can be made: "The choices stand."
- **The LLVM cache service holds two lanes, and its server runs two threads** (2026-12-23): "I
  would now like to change the default number of lanes used by llvm cache to two", with the
  threads too ("Threads and lanes"), at a new version; the holder's own default is two as well.
- **Warden starts a service suspended and puts it in its job object before it runs**
  (2026-12-09): "Mend Warden to start a service suspended."
- **tbbroker is maintained in this repository, as Python** (2027-01-01): "`tbbroker` would thus become a part of the
  Python codebase, not a stand-alone tB program." **It runs as a process of its own** (the same day, "Its own
  process"), chosen over inside Warden, where each swap would void the leases. **Its own protocol stays, and Warden
  offers brokerage too** (the same day): "the separate broker protocol can of course stay, but I want Warden to expose
  brokerage via its usual message system." Replaces the choice of 2026-12-07 that the broker is the docs repository's
  executable, once the Python one is there (`broker.md`). **The session's four choices for it stand** (the same day, "I
  confirm your 4 choices"): any process of the user's may ask Warden, not jobs alone; a lease is kept by the process that
  asked, not by its connection; the broker's protocol gains the optional `keeper`; Warden starts the broker when it is
  first asked and none answers, and never stops it. **Its scope stays as it is, with no temporary folders, and all it
  offers goes through Warden's messages,** not desktops alone (the same day): "They are genuinely useful, and Drover could
  expose the slot number and tcp port(s)." **Several ports for one lease, and for one copy of a process, are needed** (the
  same day): "tB needs several ports for each compiler, since the ide<->compiler communications are websockets over tcp." **A process asks for them in Droverish, while it
  runs** (the same day): "As long as a process talking droverish can ask for `n` ports and get a result back, I'll handle
  it from there." **That is built before the broker** ("Build it first"), **with 32 ports at most for one request** ("The compiler uses <10"). **Release 0.41.0 is
  tagged with no complete check** ("Tag it as it is"), for that release: the check had stopped at a test's own fault, and the
  owner had the one test run again and not the whole ("Do not re-run all tests, only the failed ones please"). **The release
  check runs its quick steps first** since (the same day, "Quick steps first"): Linux, the simulator, Node and Lookout, then the whole runs and skew. **The broker goes on giving its three services,
  desktops, slots and ports, by its own protocol** (the same day): "the broker still has to work with legacy applications
  that speak its protocol ... In the long run, the broker protocol will be retired as everything uses drover. But that will take
  some time still." **Its first slice, the contract and its tests, was begun at the owner's word** (the same day, "Start slice 1"), and its second, the pool ("Start slice 2"), and its third, Windows' calls ("Start slice 3"), and its fourth, the pipe's server ("Start slice 4"), and its fifth, the command and the start ("Start slice 5"). **The forms of `for` and of several ports stand, and the sixth, Warden's messages, was begun** ("They stand, start 6"). **The seventh is split: Drover's `desktop` first, the service later** ("Start with Drover"). **Release 0.43.0 is made with these** ("Let's make the release"). **The switch to it is by a short `.ps1` script that the owner runs:** it stops Warden, ends `tbbroker.exe`, starts the Python broker ("Yes, start the python broker too") and starts the new Warden. **Warden has the broker started as it starts itself** (the same day, "Yes, in 0.43.1"), and not only when it is first asked; in 0.43.0 after all, whose first check had failed ("Yes, one release"). **The shared service `tbbroker` is removed** (the same day): "That will force the projects that use newest PicoLanes to update, and I do want that." **Any broker that
  answers on the pipe is used, whoever's it is** (the same day): "That broker may come e.g. from `tblauncher`, and it's fine. Ours basically is there to fill a gap for projects that don't use tB", and Warden's refusal of leases
  from one is gone ("that refusal has to go"). **`lookout/trial.py` takes its desktop through Drover** (the same day). **The broker's ports are 7100 to 7599** (the same day, "Yes, 7100 to 7599"), below what Windows lends on this machine. **A new Warden has an older broker of ours stop if it is idle, and starts the newer** (the same day, "Yes, build it into 0.44.0, then make the release").

## Builds, ninja and a width that follows

- **Drover itself handles ninja** (2026-11-29): "Yes, in Drover", through `NINJA_STATUS` and
  the jobserver; no adapter in the modules. Use the most recent ninja, at least 1.13
  (2026-11-29). The ninja section of the spec is approved provisionally (2026-11-30).
- **A build whose ninja ignores the jobserver is ended** (2026-11-29): "Yes, end it", as a
  fault of the job, exit code 2 — once two or more edges run at once with no announcement of
  the jobserver (2026-12-03, "Yes, go ahead please"). A build by ninja 1.12.1 is a plain
  process with a `width`.
- **A build's first tokens are granted with its unit's `go`** (2026-12-04): "I would choose B,
  because I believe it's the cleanest solution." Its twelve choices: "Approve all". A run
  alone starts ninja after its tokens are put ("Yes, fix it", 2026-12-04).
- **A ninja jobserver inside WSL is an option for the future, not scheduled** (2026-12-03).
- **A width that follows the lanes, for a process that is not ninja** (2026-12-04): "Following
  width". The channel is lines on the standard streams ("Lines"); a process that says it holds
  more than it was told is "Ended as a fault"; the amended draft: "It stands, build it". The
  first width is always the least: "It stands".
- **An even share between a job's builds, in Drover** (2026-12-06): "Drover only", "Whole
  lanes", a ninja build "As an equal", the figures as guesses: "They stand". "All
  nine stand"; a build makes no offer while a sibling with fewer lanes goes without ("They
  stand").
- **A short dip of a process's `held` does not count** (2026-12-06): "Mend in Drover"; the
  figure, a quarter second, is in the text: "One sentence in 6c". A lone process that follows
  is offered lanes again ("Mend it first").
- **A quiet ninja build's semaphore is looked into when a sibling goes without**
  (2026-12-06/07): "Ninja's idle lanes"; "I approve the 8 choices."
- **In Warden, a job's builds are counted together** (2026-12-08): "Even share in Warden".
- **A unit that cannot start beside its job's builds takes no lanes from them** (2027-01-01, "Mend it"): chosen over keeping the rule with a
  warning and over leaving it (`design-server.md` section 4.5; how it was found: `linux.md` section 5). Two choices of the session's stand ("Both stand", the same day): such a
  unit is not put on offer until it fits, since Warden would otherwise keep lanes for it, so that its waits count from then; and the lanes of the overdraft count as
  room for it, by the machine's default, since Drover is not told Warden's.
- **Drover warns of a unit that uses far more processors than its lanes** (2027-01-01, "Build the warning"; in release 0.39.0; the owner had asked
  whether jobs start heavy threads and processes that claim no lane; what was found: `brake.md` section 12). Chosen over telling the projects
  only. The session's choices stand ("They stand", the same day): from 5 s of CPU time and 1.5 times the lanes held; one warning for each process, which
  names the worst of its units; a backstop's lanes count as held; no member of its own in result.json.
- **A plain process's unit has its peak memory in result.json** (2027-01-01, "Build it"; in release 0.40.0; at the wish of a project that
  builds something large): `peak_process` and `peak_tree`, the most its largest process and all its processes together had
  committed, in bytes, the largest of its tries; `null` for a listed unit, on Linux and inside WSL. They are recorded and nothing
  goes by them: "No floor for memory or disk" stands. Warden's history does not have them.
- **The test of a monitor that keeps the state by the batches wants more than one batch** (2027-01-01, "It stands"), where it wanted more
  than four: a quiet machine gives five, and two changes may share one on a busy machine, which stopped the first check of 0.40.0.
- **The even share stays, frozen** (2026-12-15, the review of 0.17.2, AR-7: "Keep, frozen"): no new
  work on it until a job runs two builds at once, which none had by then. Chosen over removing
  Drover's part.
- **Under `spare`, a lane a following process does not hold is asked back only after a quarter
  of a second** (2026-12-08): "Mend the churn in Drover".

## System load

- **System load is a resource any job can claim** (2026-12-08), the owner's proposal: "When
  claimed, Warden ensures that any unassigned CPU lanes are doing busywork ... It never adds
  load to a fully busy system ... This feature would allow load-sensitive bugs to be
  reproducible without slowing down other jobs Warden may be handling."
- **While it is held, the lanes are the logical processors and two, for every job**
  (2026-12-08): "If useful work is available, it shall fill those lanes, using normal rules.
  When the system-load resource is released, the dynamic lane count goes back to the default
  setting." Nothing is ended at the release.
- **Busywork ends at once** when a lane is granted (2026-12-08): "please switch to end at once,
  it makes more sense." *Replaces "Blocks of 250ms" of the same day.*
- **A unit too wide is judged against the settings' budget, unless its job holds the load**
  (2026-12-12): "A: settings', own load". Its weight is checked against the largest budget of
  the settings since its job began; only a job that holds `system-load` itself has its units
  checked against the raised count. Another job's load no longer decides whether a unit is
  refused or waits.
- **System load and `timing` both stay as they are** (2026-12-20, "close DS-8", the session's
  recommendation). The review of 0.21.2 would freeze both and take system load out for want of use;
  the log has it held by the jobs of two projects, twelve times on 2026-12-14 and 15 and twice on
  2026-12-20.
- **The choices in system load stand** (2026-12-08): "The choices stand, build" and, for what
  was built, "They stand".

## A backstop

- **A load-sensitive process may claim a few lanes and leave them idle** (2026-12-11), the
  owner's proposal: "it would help to be able to claim a few lanes as a "backstop". Those lanes
  would be idle but claimed by the job." Built as proposed ("Let's build it"): a field of a
  plain process, which waits for all its lanes before it starts.
- **No trial of a project's perf is needed for it** (the same day): "it runs the perf jobs often
  enough that any improvements will fall out by themselves."
- **It waits for all its lanes, and is lent none above the budget** (2026-12-19, "Yes, wait"; the
  review of 0.21.2, WC-3). Chosen over the same for every `sensitive` unit, one-lane ones too, and
  over leaving it. *Replaces the rule of version 0.16 of the text that it may start two lanes early.*
- **A project is asked to drop its `afd` lock in every job, and to give its Afd work two idle
  lanes** (2026-12-20): the lock "predates Lanes and the availability of a backstop"; "I meant all
  of afd, no matter the job". The owner's wording is a backstop of 2 and priority `timing`. A
  unit that a process lists can have no `backstop`, and `timing` raises nothing inside WSL, so
  for such units inside WSL: "Use w 3 now", `"w": 3` at `batch`, chosen over building a
  `backstop` for units first.
- **How Lookout shows it** (2026-12-11): on the compact strip "a crossed X of the job's color
  inside the compact strip rectangle"; in the other views "a hatched pattern, also of the job's
  color".

## Priority

- **Two priorities, `batch` and `timing`** (2026-12-11), the owner's proposal: "The batch is the
  current priority (below normal). `timing` becomes above-normal. That way timing jobs will
  preempt everything else, and that's fair IMHO." It is said for a job, as the default of its
  processes, and for a process or a unit.
- **`timing` is for serial work, and its lanes are limited over the whole of Warden to a quarter
  of the logical processors** (the same day): "`timing` jobs are meant to be serial, e.g. A/B
  tests, and we shall limit the number of `timing` lanes system-wide (Warden-wide) to 1/4 of the
  logical CPUs available." How Warden does it was left to the session.
- **`timing` and system load shut each other out, and `timing` goes first** (the same day): "if
  system load is active while a timing job starts, it'll have to wait until system load ends. When
  a timing and a system load job waits and a choice is to be made which starts, the timing one
  always has priority."
- **A wait between `timing` work and system load is left out of the default wait limit** (the same
  day): "Yes, leave them out." A `limits.wait` the job file names still covers it.
- **Warden names a resource only while it is in the way** (the same day): "Yes, fix it." A wait for
  lanes that followed one for a resource had counted toward the default wait limit.
- **The wording of versions 0.16 and 0.17 of the text is approved** (the same day).
- **A job's own `timing` units may run beside each other** (the same day), and the text says how a job
  has them one at a time: "A", against making them serial always or by default.
- **A `timing` unit that waits for lanes alone gets them back from its own job's builds** (the same
  day): "Yes, change it", against the session's choice of release 0.17.0.
- **Lanes are kept for a wide unit that waits for `timing` lanes or for a resource**
  (2026-12-12): "A: keep for both". `timing` lanes are kept for the oldest waiting `timing`
  unit as ordinary lanes are kept; a wide unit held up by a resource, whose job has the turn,
  holds the resource while its lanes are gathered; both within the same bound of time as
  ordinary keeping. *Replaces the session's choice in `priority.md` section 1 that no lanes
  are kept for such a unit.* **Two rules bound it** (2026-12-18, the review of 0.21.2, DS-2:
  "Both rules"): no lanes are kept while the resource is expected to be held longer than a
  keeping lasts, and once the unit's lanes are there the rest goes to the others. Chosen over
  the second alone.
- **`sensitive`, `backstop` and `timing` stay three** (2026-12-15, the review of 0.17.2, AR-6:
  "Keep the three"). Chosen over one request, `quiet`, in their place: no load, nothing lent and
  no service above the budget while it runs.
- **A header's system load is held to the text's rule** (2026-12-12): "Yes, fix it." A `timing`
  unit that waits for another resource as well does not keep it out. The code was changed, not
  the text.
- **The spec says what a process's environment is** (the same day), a project's request with its
  owner's decision: "Proposal to write all four points etc: approved" (Drover's own for a Windows
  process with the job's `env` over it, Drover's own variables, a WSL process's, a service's;
  `spec/job-file.md` section 7), with the mend that a name is matched without regard to case on
  Windows (the review's PL-7).
- **A bare program name is found through the job's `PATH`, and the install manager's Python alias
  is started as the interpreter it stands for** (the same day): "Yes, that way".
- **`--known` and Warden's list of resources are taken out** (the same day): "Yes, mend it". A
  name is declared in the job file; an undeclared one in a unit's `needs` is an error in a run.
- **Priority `timing` is to work inside WSL, by cgroups** (2026-12-20): "I would also want to implement
  timing in WSL", then "Yes, cgroups", chosen over `nice`. How it is built: `wsl-timing.md`. **What a WSL
  process leaves running is ended:** "End it", chosen over leaving it running; and as it is there, with
  the job, or with a copy that Drover ends: "Same as Windows", chosen over ending it with every copy. **Work there that is not `timing` is
  weighted by its lanes:** "By lanes", chosen over the same weight for every copy. **It is for root in
  WSL only, at first:** "Root only", chosen over any user.

## This repository's tests under PicoLanes

- **The Python tests run as a job of PicoLanes, under an earlier release's Drover** (2026-12-11): "we'd
  probably need to have it use a "bootsrap" version of Drover, so that it doesn't run tests on the
  same Drover it depends on for running the tests correctly." `bootstrap.md` section 3 has the session's choices.
- **The check before a release is two clean runs of that job in a row** (the same day): "Two parallel
  runs". The one-by-one run is for when the job itself, or its bootstrap release, has changed.
- **The session's remaining choices stand** (the same day; "They stand", to one list of them): in
  the priorities (`priority.md` section 2), the tests' job (`bootstrap.md` section 3), the store
  (`history-store.md` section 8) and Lookout (`lookout.md` sections 9 and 10, a backstop's
  look included). Nothing of the session's is left unanswered.
- **The job's bootstrap release moves to one that has been in use for some days** (the same day):
  "After some days' use". Not with each release. The move to 0.21.13 on the day of its release
  (2026-12-19) was for the floor's sake ("Raise the floor").
- **The simulator's and Node's tests stay out of that job** (the same day): "Keep them apart",
  against the recommendation to have one command for all.
- **Every run of a test goes through a job file** (2026-12-13): "I want to ensure that all of our
  tests, including simulator-based ones, always use a jobfile." All four kinds that ran bare: the
  simulator's and Node's tests (each a job of its own, still apart from the Python tests' job),
  the plain run before a release (one process, the whole of `unittest discover`), and
  a single test, also one shown failing on a copy of the old code ("All four").
- **The plain run has a backstop, and is no longer run alone** (2026-12-20): "There's no way to keep
  this machine quiet. The best we can do is run a job with a backstop to keep more CPUs unoccupied while
  the non-droverized tests run as a single unit." Under Warden, one lane and a `backstop` of 4, the
  session's number.
- **A test's job that outlives its test starts no Warden, and the mend is in the tests alone**
  (2026-12-20): "Tests only (A)", against changing Drover to start one only on the user's own pipe.
  Once a test has ended, a Drover in the test's process that finds no Warden on that test's pipe is
  refused the start, and the refusal names the pipe.
- **The session's choices of 2026-12-20 in the tests stand** (2026-12-20, "The session choices are
  approved"): short tests share a process, and what ends that sharing (`bootstrap.md` section 1);
  a test's Warden does not end the test's own process (`NotThisProcess` in `test_warden.py`).
- **The tests run are to follow what has changed, tried here first** (2026-12-27): "I would like
  to target our tests more towards what actually has changed, if that's possible. We're running
  large suites on a machine on which I work on many projects - so sparing unnecessary tests is
  worth it." Then "Trial here first": on this repository's suite, a map of the functions each
  test runs, measured in a full run, and a run of the tests that ran what changed. Chosen over a
  Drover feature for the projects first, which waits for what the trial shows. The release
  check's full runs stay as they are. **The map is made finer** (the same day, "Make it finer"),
  after a first map by function would have run 67% of the suite's lane-seconds over 25 commits:
  by the lines each test runs, so that a change picks the tests that ran those lines, and,
  outside any function, by the names a changed statement binds, so that a new import or a
  release's `VERSION` picks the tests that ran a function using that name. Then the same 25
  commits replayed. Chosen over using the map by function as it was. **`--changed` is not for
  daily use yet; experience is gathered first** (the same day: "Let's turn it off for daily use.
  ~50% savings are good, but not good enough to warrant trusting it *yet*."). Daily runs are
  whole runs. Where a test fails, it is run again; if it fails again, taken for no fluke of the
  load, the abbreviated suite (`--changed`) is run, to see whether it reproduces the failure.
  About a month of that, and each run's overall line (how many passed, how many failed) kept
  in a CSV file that is committed, so that none is lost. *Replaces "Daily runs use
  `--changed`" (the same day, "Use it daily").* **`bin\tests.cmd` carries out those steps
  itself** (the same day, "bin\tests.cmd itself"): a whole run that fails runs each failing test
  again alone, and where one fails again, `--changed` against the map of the last whole run that
  passed, and writes what that showed into the run's line; the run's verdict stays the whole
  run's. Chosen over the session doing them by hand. **`bin\tests.cmd` appends the line, the
  session commits it** (the same day, "Session's next commit"): with its next commit, and always
  before it ends its turn or hands over; the file's change does not count as a change for
  keeping the map. Chosen over each run committing its own line. **Every Python run writes a
  line** (the same day, "Every Python run"): one for each run of the Python tests on this
  checkout, whole or of a part (`--only`, `--changed`), with a column saying which; the
  rerun's and `--changed`'s outcome go into the whole run's line. Not: runs of another tree
  (`--tree`) and the other jobs (`--sim`, `--node`, `--plain`, `--skew`). Chosen over whole runs
  only and over every run of any kind.
  **The release check leaves `runs.csv` out of its clean tree** (2026-12-28, "Ignore runs.csv
  there"): its own runs add their lines there, which made the second check of 0.30.0 refuse a
  tree whose every step had passed; the check and the tag take a tree whose one change is in
  `runs.csv` as committed, and the session commits the lines after. Chosen over the check's
  runs writing no line.
- **The tests that fail under a full machine are looked into** (2026-12-28, "Yes, look into
  them"): the kept runs and the tests read first, by agents, and what they show put to the
  owner before anything is changed. Chosen over telling the projects of the push of
  `spec-0.29.5`, the factoring plan's steps 4 to 8 and the review's open findings. **All nine
  are mended, test-only, a commit each** (the same day, "Yes, all nine"): `Expected`, the
  real-ninja `ServiceLanes`, `Services`, `Replaces`, `Builds`, `Watch`, `Timing` and
  `ChainOrder` by events or recorded values in place of fixed times, as `STATUS.md` lists
  them, each shown failing on a copy under a forced stall before its mend and passing after;
  `Following` given the assertion that keeps its trace, its cause not settled. Chosen over the
  `Builds` test alone first. **The session's choices in them stand** (the same day, "Accept
  them"): `Builds`' edges from the twentieth on held until `delay` has ended, since a build so
  forced ended before `t0`; the fake ninja's twin of the `ServiceLanes` test mended alike; what
  `ChainOrder` and `ServiceLanes` test less, as `topics/fixed-times.md` says; and the forcings,
  `Timing`'s hello 4 s late and `Builds`' token 1 s late, where 2.5 s and 0.5 s failed nothing.
- **The tests are to pass under the load the owner works under** (2026-12-28: "The machine won't
  realistically be quiet while I work on it. The tests need to be robust in presence of load."):
  a check is not put off until the machine is quiet, and a test that fails under load is mended,
  as the nine were. Said of the third release check of 0.30.0, which a WSL load of about 80
  stopped. Chosen over telling the projects of their WSL runs' load and over checking again
  when quiet. **The WSL tests are traced first** (the same day, "Trace WSL first"): each that
  starts WSL writes, as it goes, how long a WSL process takes to answer, WSL's load and what
  Drover has said, to a file kept with the run's notes also when its wall limit ends it; they
  are mended once a trace shows why they stalled. Chosen over mending them now, one at a time
  with 600 s and a longer list limit, whatever the cause. The session's two other mends, the
  `Priority` test by events and the real-ninja `ServiceLanes` start by Warden's record, are
  made (the same day, "Yes, both"), each shown failing under a forcing on a copy before and
  passing after.

## Releases, versions and commits

- **The spec is versioned by tags; projects take this repository as a submodule** (2026-11-28).
  Tags are `spec-` and the release ("Yes, spec-0.1", 2026-11-29); releases follow semantic
  versioning (2026-11-30, "version names - semantic versioning please"): `major.minor` is the
  version of the text that a job file and a process name, and a patch changes nothing they
  rely on. Tags are annotated.
- **"Runs unchanged" has its exceptions named** (2026-12-29, the review of 0.29.0's DE-6, 1 of 4: "Yes, change the
  text"): a file for an earlier version runs unchanged but for the rows of `spec/CHANGES.md` marked
  "Older files". Chosen over making the promise true, by the old rules kept for old files.
- **An old version of the text is dropped with notice** (the same day, 2 of 4: "Yes, with notice"): every
  one is still spoken, and `spec/CHANGES.md` says at least one release ahead that one goes. It
  replaces the line that the projects of this machine are few and move together. Chosen over deleting the line,
  and over leaving it.
- **Drover's Python module names the lowest version whose lines it writes** (the same day, 3 of 4: "Name the
  lowest"), and a higher one where a unit it lists uses a newer field, as `node/drover.mjs` names 0.4; it
  named its own release's. Chosen, against the session's recommendation, over keeping that, whose
  refusal shows a project that mixes two checkouts. Built the same day (`process.py`, `written_for`).
- **A process's `host` gets no new name** (the same day, 4 of 4: "Text only"): the text says that left out it is where
  Drover runs, and that `windows` is an older name for that. Chosen over `native` with `windows` as
  its alias; no job file of the projects names `windows`.
- **A new field of the job file is a new version of the text** (2026-12-03): "OK, I obviously
  messed up, we need spec-0.2". There is no release 0.1.3; its tag was deleted ("Yes, delete
  it"). A new version may add a paragraph and no field when the owner names it so ("Yes, as
  0.8"; "Yes, paragraph and row", 2026-12-04).
- **Commits, tags and releases are the session's, without asking; a push is the owner's**
  (2026-12-27: "From now on, don't ask about commits. You still cannot push, but commits and
  tags are yours", then, of when to make a release, "Yours too"). A release is made whole: the
  commit, the tag, installing it (since 2026-12-19, DS-6) and telling the project sessions that
  use PicoLanes where that is due ("Projects and other sessions"). Not with it: a restart of
  Warden or a swap, which stay the owner's word; the push a project needs before it can move
  its pin; and approval of the session's own choices, which are still put to the owner.
  *Replaces "the owner names each release" and "commits are made at the owner's word".* A
  change no project can see may be committed with no release; the projects get it when they
  next move their pin. A release may carry documents alone, so that the projects see them at a
  pin (2026-12-09, "Release 0.11.7", for the slimmer spec and READMEs).
- **The spec marks what is not yet done** (2026-12-04): "Mark them."
- **The session's choices up to release 0.20.0 stand** (2026-12-13): "The choices in CLAUDE
  stand", for the list in `STATUS.md` (then `WIP.md`) "The session's choices, not yet put to the owner" (the
  stalls, sections 1, 3 and 4 and stage 5 and 6 of the review, the tests' jobs, ports, the awake
  clock, the Node module, `leave`, the stop, `drover stop`, the output at leaving, `--echo`),
  and the text of versions 0.19 and 0.20 and the added sentences it listed as not read.
- **DI-11, DI-14 and LO-8 of the review of 0.17.2 are to be mended together**, for one
  release that restarts Warden (2026-12-13, "Yes, all three").
- **DI-11 is mended by Drover's word** (2026-12-13, "A: Drover's word"): Drover tells Warden
  when a build holds lanes it does not use, and Warden holds it sated until it offers a token
  again (`build-wants.md`, option A). In release 0.20.1, with DI-14 and LO-8 ("Yes,
  0.20.1", 2026-12-13); the machine's Warden to be restarted at it ("Restart when safe",
  2026-12-14). The session's choices in it stand (2026-12-16, "They stand"; `build-wants.md`
  section 5).
- **A sated build keeps the lane it was given on asking again** (2026-12-17, "A: Warden keeps the
  lane"): found under load, a build said sated with `uses` 0 was granted its one more lane and
  cut back in the same pass, and ran one edge at a time to its end. Warden mends it: a sated
  build's level is `min(out, uses + 1)`, and one more while a token is on offer, so the lane
  stays until Drover says whether it is used. Chosen over Drover never saying 0 and over Drover
  saying nothing before ninja's first line. **The lane is kept only once granted, until Drover's
  next word** (`Job.lent`; 2026-12-18, "A1"): the session's narrower form, chosen over a sated
  build always keeping one lane more, which held an idle third lane in DI-11's case where two
  were due, and over Drover also saying when the kept lane lies unused.
- **A job's services are all or none, also while one of them is stopping** (DI-14; 2026-12-16, "It
  stands"): the job then uses none of the others, and none is started for it.
- **A clock is said to a monitor again when it is more than a second from where counting would have
  brought it** (LO-8; 2026-12-16, "They stand"); the sentence in `spec/monitor.md` section 6, a
  change of wording and so a patch, is approved with it.
- **Section 7 of the review of 0.17.2 comes before section 6** (2026-12-14, "Section 7
  first"): tests, releases and documents before the design's questions. **Its first piece is
  the release check** (2026-12-14, "A: release check"; TE6 and TE7): one home for the release
  number, a test that holds every place to it, and a check before a tag. **The home is
  `python/lanebase/__init__.py`** (`VERSION`, `SPEC`; 2026-12-14, "lanebase is the home"),
  chosen over a new `release.json`: the code reads it already, and every other place is
  compared with it. **The check's record** (2026-12-14, "Tag message + file"): the whole of it
  in an ignored file keyed by the tree's hash, a summary in the annotated tag's message, and a
  tag made only by a script that refuses a tree with no passing record. Chosen over a local
  file only and over a committed record. **Skips** (2026-12-14, "Run WSL, allow alias"): the
  check runs the WSL test (`DROVER_TEST_WSL=1`); only the test of a batch file's `python`
  behind the install manager's alias may skip, by name; any other skip fails the check.
  **What it runs** (2026-12-14, "Run it all itself"): one command runs every gate in turn on a
  clean tree (two runs of the tests, the plain run when it is due, sim, node, Lookout's job
  under a trial Warden), judges each and writes the record; chosen over a check that reads
  runs kept by hand. **The release check and the mend it found go out as release 0.20.2**
  (2026-12-14, "Release 0.20.2"): the WSL removals reaped (the owner, 2026-12-14: "Yes, mend
  it"); the first release made by the three commands. **Section 7's next piece is SP-8**
  (2026-12-14, "SP-8: result.json"): what a third-language author or a CI script needs, with
  `result.json` described in `spec/`; chosen over TE9 (the `tearDown` checks). **Its home is
  a new `spec/running.md`** (2026-12-14, "A: spec/running.md"): the commands and their
  options, the exit codes, where the logs go and `result.json` member by member, with short
  pointers from `job-file.md` sections 7 and 10; chosen over a section 12 of `job-file.md`.
  **`result.json` has no version member** (2026-12-14, "No version member"): a release only
  adds members and a reader ignores those it does not know; chosen over a member `spec`, which
  would have made a version 0.21. **SP-8 goes out as release 0.20.3** (2026-12-14, "Release
  0.20.3"): a patch, the text and the tests only. **The rest of section 7 in the order the
  session put it** (2026-12-14, "Go for the rest of section 7, in the suggested order"): TE9
  (the `tearDown` checks), TE8 (two releases against each other), TE4 (a clock the tests
  control in `run.py`), SP-11 (the documents, after the owner's view of the layout), then
  TE6's lint and TE11's flake history. **TE8 runs the tree against every release from a
  floor** (2026-12-14, "Every tag from a floor"; the floor left at 0.21.13, the release that runs the tests, 2026-12-30, "Agreed"): a file names the oldest release supported,
  and every tag since it is run both ways with the tree (its Warden under the tree's Drover,
  the tree's Warden under its Drover); chosen over a hand-kept list of the pinned releases.
  **TE9 and TE8 are committed with no release** (2026-12-14, "Commit, no release"): they change
  the tests, the release check and the documents, and nothing a project sees. **A plain
  unit's time is counted from before its process is made, mended before TE4** (2026-12-14,
  "Mend it first"): Drover took it after the start had returned, with the process already
  running, so a loaded machine made units look shorter in `result.json`, Warden's record and
  the expected times. **TE4 begins with Warden** (2026-12-14, "A: Warden first"): its clocks
  go through one seam, a test driver runs it on simulated time, and the Warden tests of timing
  logic move to it, the tests of real processes staying as they are; Drover's clock is a second
  stage, put to the owner when the first is done. Chosen over Drover first, both at once, and
  TE11's flake record first. **Its first stage is committed with no release** (2026-12-14,
  "Commit, no release"): Warden's behaviour is unchanged but that a monitor's batches leave
  out the time the machine slept; it is in release 0.20.4, and the running Warden has it at its restart.
  **Its second stage, Drover's clock, comes next** (2026-12-14, "Go on with TE4's second
  stage, Drover's clock"): one clock in `Runner` that the tests set, for the ping and silence,
  the wait limits, `stuck`, dips and the even share; chosen over going on to SP-11. The
  session's choices in it stand (2026-12-16, "They stand"): `Runner.time`, a set clock that moves only
  when the loop would wait, and four real-time tests dropped for those on it. It is
  committed with no release (2026-12-15, "Commit, no release").

## Projects and other sessions

- **One project is ported first** (2026-11-30). Its batch, as a first step, should take
  20 minutes: "Make it 20 minutes. I really am not sure" (2026-11-28).
- **The porting sessions are the owner's** (2026-11-30): "I will deal with porting sessions
  myself, so you don't have to coordinate this work nor start any sessions yourself." This
  session answers their questions and tells them of releases. **Projects that do not use PicoLanes yet
  are no concern of the work here** (2026-12-15): "Let's not worry about the projects that don't
  use Lanes yet. I port them at my convenience."
- **Who is told of releases and asked to hold for a restart:** a session of each project that
  uses PicoLanes and, from release 0.10.2 on, a second session of one of them, which ports a launcher
  (2026-12-07: "[the first session]. The other session ([the second]) works on the launcher
  itself"; then "Yes, from the next release"). Session numbers change; when two carry one
  project's name, the owner is asked. Both sessions of that project are told, for now, since
  both are active (2026-12-18). **A docs site's session too, from 2026-12-13:** "The docs
  project is now being ported to Lanes, so yes, it could use updates" (until then it was told of
  nothing: "not using Warden/Drover yet", 2026-12-07).
  **None is told of a release that is Warden's alone** (2026-12-19, the review of 0.21.2, DS-6: "Go
  for DS-6. Start with the cheap half"): the machine's Warden is the newest installed, whatever a
  project pins. One that asks something of a project is told after all, with what that is ("Both
  stand", the same day).
  **The project that no file here names stays unnamed** (2026-12-31, "Keep it unnamed"): it is private, and its details are not to
  leak to the public. Chosen over naming it.
  **So does a second one** (2027-01-01, "Keep it unnamed"), seen here since 2026-12-31.
  **Both of z80js's sessions, and a session of the project that no file here names, are told from now on** (2026-12-31, "from now on,
  please"; before it, one of z80js's two). **Of stride's two, stride-42 alone** (2027-01-01, "stride-42 is enough"); chosen over both.
- **What a docs site's Node.js tools asked for, all taken** (2026-12-13; the request for their
  screenshot runner, one Node process that runs about 100 IDE jobs, 10 to 150 s each, and has
  to stay one process). In `node/drover.mjs`: 1, `slots` in `serve`; 2, a unit's own output;
  3, a unit's CPU time; 4, `unit.progress` with slots; 5, a graceful end when standard input
  closes; 6, knowing it runs under Drover (`DROVER_SPEC`, already there). The owner: "I want to
  focus on the mix of 1-5 in your preferred order. You can sprinkle in anything from review
  sections 6 or 7 that would help make the implementation cleaner." On Drover's side, also
  taken: a, a graceful step before a process's tree is ended (its standard input closed, some
  seconds given); b, a graceful stop of a running job from outside; c, a process's ordinary
  output echoed live on Drover's own (near another project's wish of an echo). "Everything in
  a..c is a go as well, with similar soft priority over sections 6/7, when it makes sense for
  you to tackle it."
  **A unit's output, with slots, in Node** ("Live log, routed", 2026-12-13): `unit.log(text)`
  sends `log` lines at once, and what the unit's own async code prints (console, standard
  output and error) is routed the same way by AsyncLocalStorage; output with no unit stays the
  process's. Chosen over `unit.log` alone and over Python's way, `out` in `done`, which a limit
  loses.
  **A unit's CPU time in Node** ("Unit gives it, v 0.4", 2026-12-13): `unit.cpu = s` or
  `unit.cpu = () => s`, read about once a second and sent as `progress` lines and in `done`;
  with slots the module says version 0.4, and a unit that gives none sends none. No helper
  that measures a process tree from Node; chosen over one run beside Node and over saying 0.4
  only when asked.
  **The graceful step before a tree is ended (item a): a field a process opts in with, for
  every end** ("Opt-in field, every end", 2026-12-13): a new field on a process in the job file
  (version 0.19) gives its grace in seconds; when Drover ends that process for any reason (a
  unit's wall or CPU limit, the job's limits, the wait limit, a lost Warden, an interrupt), it
  closes its standard input first and ends its tree after the grace, or sooner if it exits. A
  process that does not say it is ended at once, as before. Chosen over the same without CPU
  limits and over a default for every process. **Its name is `leave`, a whole number of
  seconds from 1 to 60** ("`leave`, 1 to 60 s"); anything else is a mistake in the job file.
  Chosen over `grace`, the name of a setting of Warden's, and over no cap. **The lanes of a
  process that leaves stay held until it has left** ("Held until it has left"): what its units
  held stays counted (under Warden, granted) until it exits or its `leave` runs out; chosen over
  freeing them at once. **Our modules tell the units, then wait** ("Tell the units, then
  wait"): when standard input closes while units run (which only an end by Drover does), Node's
  `unit.signal`, an AbortSignal, is aborted and Python's `unit.leaving`, a threading.Event, is
  set; serve() still waits for the units, so the program's cleanup after it runs once they have
  stopped. Chosen over returning at once and over changing nothing.
  **A Drover's standard input ends in that Drover** (2026-12-30, "A Drover's stdin should end in that Drover. Let's
  add it to our spec"): it is given to no second Drover and no other program, `spec/job-file.md` section 10. Put
  after the finding that a Drover's wait for `stop` keeps what shares the pipe from starting. **Drover keeps to it
  too** (the same day, "We'll definitely build the swap"): it reads a duplicate that no child inherits, and its standard
  input is empty from then on. **The rule's wording stands, with two things added** (2026-12-31, "Add the line"): that a run
  typed at a terminal is as it should be, and PowerShell's way to an empty input, tried in PowerShell 5.1.
  **Drover goes on waiting in a blocking read** (the same day, "Drop it"): on Windows that read holds the pipe, and a Python or
  a `git` that the caller starts on the same one stands still until the Drover ends. Chosen over looking four times a second
  with `PeekNamedPipe` and reading what is there, tried on a copy, which is a poll for the whole run against what the spec
  forbids. A wait with neither needs a pipe its maker opened for overlapped I/O: an inherited one cannot be reopened so (error 231),
  waiting on its handle returns at once, `PIPE_NOWAIT` is polling, and Windows refuses an event for it (`FSCTL_PIPE_ASSIGN_EVENT`).
  **A graceful stop of a running job (item b): Drover's own standard input now, Warden later**
  ("Both, input first", 2026-12-13): a line `stop` on Drover's standard input asks for the
  graceful stop, and a second one ends the job at once, as Ctrl+C does; at the next release
  that restarts Warden, `drover stop J-12`, which Warden passes to that job's Drover. Chosen over
  Drover's input only and over Warden only. **A job stopped on request exits with code 5, its
  own** ("Exit code 5, its own"): whatever the units that ran did; the units never started are
  not run, "the job was stopped"; the record's `stopped` says "stopped on request". A new code
  in version 0.19 of the text. Chosen over 2, as other stops, and over 1 when a unit failed.
  `drover stop` through Warden came before sections 6 and 7 of the review (the owner,
  2026-12-13), and is in release 0.20.0 ("Commit with release", 2026-12-13); the machine's
  Warden was restarted at it ("Restart when safe", 2026-12-13). **The stop at once from
  outside: repeat, or `--now`** ("Repeat, or --now", 2026-12-13): a second `drover stop` ends
  the job at once, as a second `stop` line does, Drover counting both kinds together; `--now`
  asks for the stop at once in one go. Chosen over repeating only and over `--now` only.
  **The job is named by its number or a name that is unique** ("J-number or a unique name",
  2026-12-13): `J-215`, `215`, or the job's name when exactly one running job has it; a name two
  jobs have is refused, with their numbers. Chosen over the number only and over stopping every
  job of a name. **Warden is told a job is stopping, whichever way the stop came** ("Yes, from
  either way", 2026-12-13): Drover says `stopping` (graceful or at once), and `status` and the
  monitors' state show it on that job; Lookout is not changed now. Chosen over marking only the
  stops Warden passed and over showing nothing.
  **A process's output echoed live (item c): a flag, every line** ("`--echo` flag, all lines",
  2026-12-13): `python -m drover run JOB --echo` prints every ordinary line of every process as
  it comes, tagged with its unit, or its process where no single unit owns it, beside Drover's
  own lines; nothing in the job file. Chosen over `--echo PATTERN` and over a job-file field.
  **And `--echo json`, specified** ("`--echo json` as well"): every echoed line and every
  unit's start and result as one JSON object per line, specified in the text. Chosen over text
  only with the shape fixed, and over text with nothing fixed. **Pure JSON on standard
  output** ("Pure JSON on stdout"): only JSON objects there, one per line: `out` (a line, with
  `unit` or `process`), `start`, `done`, `say` (each of Drover's own lines), and last `end` (the
  exit code and result.json's path). Chosen over JSON with Drover's text on standard error.
  **Drover's output buffered in a pipe is mended in a release of its own** ("Patch 0.19.1
  now", 2026-12-13, on a project's report that a `stop` did not stop): each line
  Drover prints goes out at once, so `--echo` is live through a pipe; release 0.19.1, Drover
  only, made before the work for 0.20. Chosen over folding it into 0.20.0.
  **What a process prints while it leaves is to be kept** (2026-12-13, on the project's
  wish that a job ended at once leave a word of its process's clean-up): "Feel free to
  entertain [the project's] request." In release 0.20.0.
- **A project's CI is unchanged** (2026-11-28): its build "should assume Warden is
  not present and take all available logical CPUs", its tests "run serially from a script ...
  and that should stay". "On Windows, the tests should use Drover as a runner."
- **A project's rule "never launch two runs at once" is lifted** once its runs go through Drover
  (2026-11-28).
- **A project's request is taken on as `artefacts` built as designed** (2026-12-25, "Yes, go
  ahead"): when a unit fails, Drover moves the files the job file names from that unit's temporary
  directory to the log folder before removing it. The project's session was asked first, at the
  owner's word, and chose it, over `artefacts` reaching into `{jobdir}` and over the project
  copying its files itself; it asks for each try's files kept apart and a size cap that is
  reported. The design goes to the owner, then to the project, before anything is built. **The
  design in `artefacts.md` is approved as written** (the same day, "Approve, send to [the
  project]"): patterns as `--only`'s over the unit's own temporary directory, each failed try
  kept under `artefacts/<unit>/try-<k>/` in the log folder, copied, at most 100 MB a try with a
  warning, the folder emptied at a run's start, a result.json member `artefacts`, nothing inside
  WSL in 0.27, version 0.27 of the text. It goes to the project; building it is a word of its own.
  **Built as release 0.27.0** (the same day, "Build it"), with two changes after the project read
  it: a unit's files are copied as its try ends in every case, also where the folder's removal
  waits for a leaving or ended copy, so that an `"all"` unit finds them all ("A: copy at try's
  end"), chosen over copying once the copy is over; and Drover sets `DROVER_LOGS`, the log
  folder, in every process's environment ("Env DROVER_LOGS"), chosen over a member of the `run`
  line and over the project passing it. **Committed and released** (the same day, "Commit and
  release"). **Installed and swapped in by `--replace`** ("Install, then --replace"), as 0.26.2
  and 0.26.3 were, so that the running Warden stays the newest installed; chosen over an install
  alone. **The newest session of each project is told of 0.26.3 and 0.27.0** ("Newest of each"),
  where a project had two or three open; chosen over telling every one.
- **A namespace whose only units say `"after": "all"` no longer breaks Drover: mended in release
  0.27.1** (2026-12-25, "Mend in 0.27.1"). Checked here by reading: since
  2026-12-19 (`271dd9f`) the end of such a unit read the namespace's count of other units, which
  it never had, and the run ended BROKEN. Chosen over recording it only. **Committed and
  released** (the same day, "Commit and release"). **Installed and swapped in by `--replace`**
  ("Install, then --replace"), as the releases before it.
- **A project's request is taken on** (2026-12-23, "Yes, take it on"): the design of `--repeat N`
  and `--list`, which a project asked for as its build and tests move onto Drover; the design
  goes to the owner before anything is built.
- **`--repeat N` runs each selected unit N times** (2026-12-23, "N tries per unit"): each is put
  back in the queue until it has run N times, its tries beside other units' but never beside its
  own; what is outside the selection, a build that is brought, runs once; a follower waits for
  all N. Chosen over N whole passes one after another, as that project's own runner does.
- **A repeated unit's result is its worst try, with counts** (2026-12-23, "Worst try, with
  counts"): `result` is the worst (error, fail, skip, pass), so the exit code is 1 when any try
  failed; a new member `repeat` counts the tries by result, `null` without `--repeat`; the run
  ends with a line for each unit that failed, or one saying none did. Chosen over counts only and
  exit 0.
- **A repeated unit's tries are marked in the logs it has** (2026-12-23, "Mark tries, keep plain
  logs"): a listed unit's marker says its try, `@ run NAME (try 3 of 10)`; a plain process's log
  is `<proc>.<try>.log` and not overwritten; result.json keeps the end of the first failing try's
  output in `first_out`, beside `out`. Chosen over a file for each try of each unit.
- **`retry` is off under `--repeat`** (2026-12-23, "Retry off under repeat"): each of the N tries
  counts as it comes, with one warning for a unit that has `retry`; `tries` is N, and `flaky` is
  true when its tries both passed and failed. Chosen over a retry inside each try.
- **`drover run JOB --list` starts each Droverish process, with no Warden** (2026-12-23, "Start
  each, no Warden"): one at a time, below normal priority, ended at `listed`; it prints every full
  name after `--only`, `--exclude` and `--set`, plain processes by name, a brought one marked;
  exit 2 for a process that fails to list. Chosen over a lane from Warden for each.
- **`--repeat` and `--list` on a run are version 0.26 of the text, release 0.26.0** (2026-12-23,
  "Version 0.26, release 0.26.0"), chosen over a patch release 0.25.2.
- **`--exclude` over a brought Droverish process is tested, and mended in 0.26.0 if it fails**
  (2026-12-23, "Test, mend in 0.26.0"): read in the code, `run.py` selects every unit of a brought
  process whatever `--exclude` says, where the spec says that `--exclude` wins.
- **Two mismatches found in 0.26.0 are mended in release 0.26.1** (2026-12-24, "Yes,
  mend in 0.26.1"): `--list` refuses an `after` that names a unit of another process of the
  namespace, which a run accepts; and an `"after": "all"` unit runs N times under `--repeat N`,
  where the text says once. Chosen over recording them in STATUS only. **Committed and released**
  (the same day, "Commit and release"), before the wording of droverish.md section 4b is settled.
- **The tests that have failed by timing are made to stand heavy load** (2026-12-17), replacing
  "good enough for now" of 2026-12-09: the load that made them fail comes from work outside
  PicoLanes, such as projects' runs that are not yet ported, which will shrink as work moves under
  Warden; "it wouldn't hurt to make our tests resilient against excessive load. So let's do
  this at least for the few tests that have failed thus far." **Mended as built, by when a
  process was made and by units that wait for each other** (2026-12-18, "B1"), seven tests, and
  any other that fails by timing mended so when it fails. **A look over the whole suite for
  tests that rely on fixed times is a piece of work of its own, later** ("B2 later as its own
  piece of work"). **Started** (2026-12-18, "Start B2 sweep"): an agent's list first, read only,
  put to the owner before anything is mended. **The thin ones are mended, by pattern**
  (2026-12-18, "Thin ones, by pattern", on `topics/fixed-times.md`): the 41 tests judged thin,
  grouped by the mend they share; the moderate ones are left until one fails, as in B1. **The
  first pattern committed, then the next pattern** (2026-12-18, "Commit, then next pattern"):
  chosen over looking first into the five tests a full run under outside load failed. **The
  second pattern committed, then the next** (2026-12-18, "Commit, next pattern"), again over the
  five; and so the third and the fourth (2026-12-18, "Commit, next pattern"). **The last pattern
  committed, then the four failures of the full run looked into** (2026-12-18, "Commit, look at
  four"): all four read as one stall of the machine of about 10 s; **mended as proposed**
  (2026-12-18, "Fix all four"): the holder of the default-limit test has no wait limit,
  `while_loaded` waits for load to be let go, `WardenCase.state()` waits 30 s for its answer,
  and the wall bound of the printing test is 20 s; committed (2026-12-18, "Commit").
- **A port for a process** (2026-12-13; a project asked for `"port": true`, a free 127.0.0.1
  port for each copy of a process, so that eight of its captures run at once): "Yes,
  before chain order". Designed first, each open choice put to the owner; then built in Drover
  and Warden, and released. The order within a job by chain length comes after it.
  **Held for the job's run** ("For the job's run"): Drover asks for them in `hello`, one for
  each copy of each process that says it, Warden gives them in `welcome`, and a copy that takes
  the place of one that ended takes its port. Chosen over a request at each copy's start and over
  process starts as grants.
  **From a range of Warden's** ("A range of Warden's"): the setting `ports`, by default
  7700-7999, below the dynamic range; a port is given only if Warden can bind it on 127.0.0.1
  then, and never to two jobs at once. A run alone picks from the same range the same way.
  Chosen over a port that Windows picks in its dynamic range.
  A run alone picks them itself. *The choice that under a Warden that gives none Drover picks
  them itself, with a warning ("Pick, with a warning"), is replaced (2026-12-18, "Remove the
  nine"): every Warden since 0.20 gives them.*
- **The owner tells the projects that `spec-0.29.5` is on GitHub** (2026-12-28, "No need.
  I'll handle it."): the session sends them nothing of the push. Chosen over the session
  telling the eight, as it told them of the release.

## A monitoring application

Named by the owner (2026-12-09) as what to look at next: "ideally low-level GDI GUI code, that can
show the lanes, their occupancy and history, and the workload waiting to be executed, with timing
estimates if we have those available." The design is in `lookout.md`, `monitor-api.md` and
`history-store.md`; each ends with what is still open.

- **The monitor tracks nothing itself:** "it should communicate with Warden and obtain the data
  when it needs and via push for the ongoing status changes (batched of course)." Confirmed
  ("Yes, that reading"): it measures and samples nothing; it keeps no file but its window's
  settings; in memory it holds what it draws, brought up to date by the pushes; opened again, it
  asks Warden for the stretch on screen.
- **All three views are kept,** "runtime-switchable per user's preference. They all have their
  place I think": lane strips with the queue, stacked occupancy with a job table, and the compact
  strip. One window shows one view at a time and switches in place ("One window only"). The
  stacked chart shows up to a whole day (2026-12-11: "Add a day view", against the
  recommendation to keep two hours until it is missed; `lookout.md` section 11).
- **The monitor's messages are in `spec/`,** "so that another monitor can be written against
  them" (`spec/monitor.md`). **`drover status --watch` is a second monitor on the same
  interface** ("Yes, move it"); under a Warden without it, it asks each second. **A monitor is
  local only** ("Yes, local only"): the same user, the same Windows machine, Warden's named pipe;
  no network listener, and none inside WSL.
- **A monitor may ping** (2026-12-12, the review of 0.17.2, LO-4: "Yes, add it"):
  `spec/monitor.md` section 2 says that `ping` is answered `pong`. Lookout pings every 5 s and
  says that Warden has not answered after 10 s, so that a Warden that hangs with its pipe open is
  told from a quiet one.
- **Lookout is written in C against Win32 and GDI,** in this repository: "We shall use cmake and
  ninja for that. MSVC 2026 is installed, so let's use that." The executable is built on each
  machine by a script and is not checked in ("Yes, build locally"). Its build is a job of PicoLanes,
  a ninja build under Drover ("Yes, under Drover"). Its tests cover the reading of Warden's
  messages and the layout, with no window; the painting is checked by eye ("Yes, that split").
  The name stands: "`Lookout` is upheld."
- **The window:** the compact strip stands (2026-12-10: "The strip stands and it looks great"),
  and so do the two larger views ("The wheel, dragging, and the change of the screen scale stand.
  Excellent work, approved and kudos"); a job that has ended keeps its colour, and the budget's
  line is the one of now. **The running jobs get unique colours** ("I don't mind the colors being
  assigned dynamically in such a way that the running jobs get unique colors, and the remaining
  visible jobs in the history cycle through colors"). **A job that runs on across a swap of Warden
  keeps its colour on both sides** (2026-12-29, "Keep its colour"), known by its number and name;
  chosen over two colours, though unrelated jobs that agree in both then share one.
- **The first version has no controls.** A build is shown as one block on each lane it holds
  ("Yes, one block"), with no count of edges or test files. A unit in WSL is drawn like any other
  ("Yes, same blocks"); where CPU time is shown, it says "not measured" for it. The views scroll
  back past what Warden holds in memory, into the store ("Yes, scroll into store").
- **Picturing the queue is simple in Drover:** "I want to design the 'queue-picturing' to be simple
  to implement in Drover, with the logic of figuring out what's what in Warden, to the extent it
  makes sense." Drover names its processes in `hello`, sends a process's `units` once when it has
  listed, and says `drop` for units that will never be offered; Warden works out the rest
  (`monitor-api.md` section 6). Drover always sends them, whether or not a monitor watches ("Yes,
  always"). Units that are held back are shown in listed order and not ranked by Warden ("Yes,
  listed order").
- **Warden numbers the lanes** for drawing ("Lane numbering is approved"), and **Drover says a
  unit's CPU time in `done`.**
- **History is used for monitoring and diagnostics only,** "for now": it changes nothing in
  dispatch, in the order of offers or in a limit. *Two uses are let in since: the order of offers
  (2026-12-13), and* **who is let through on a lane kept for a wide unit** (2026-12-30, "Use the
  history"): a one-lane unit whose list says no `expect` may have it if the middle of its last ten passing runs
  is 2 s or less. The list's word stands where there is one. Asked after five lanes stood idle for 10 s before
  a unit of six, with 19 units waiting that were short by the history. Chosen over leaving it to the lists,
  of which most projects' say nothing; a unit that runs longer than it usually does holds the wide one up.
- **The store is SQLite:** "I hope that sqlite is a reasonable choice. We can change it later if
  we'd want to." The account of test cases is left out of this cut ("Yes, leave it out"): the
  store holds grants, and is laid out so that cases can be added. A build's row keeps the
  lane-seconds it held beside its wall time ("Yes, keep them"); the expected time shown stays the
  wall time. **Every record is kept for 30 days** ("Yes, 30 days"; 100 to 170 MB by what was
  measured, 360 MB at the most seen), and a summary for each unit name for a year after its last
  run ("One year", 2026-12-11; it was "for good").
- **The figures stand as starting settings** ("They stand"), to be changed once there is real use:
  batches a quarter of a second apart, longer if the monitor asks, never under a tenth; two hours
  of the past in Warden's memory; a unit's expected time is the middle one of its last ten passing
  runs' wall times; a job's expected end is the simple figure, saying how many units are unknown;
  the compact strip stays on top by default and the two larger views do not.
- **The expected times** (2026-12-10: "Your choices 1-8 are approved", with these changes): the
  names `times` and `expected`; a unit's key has the parameters and not the selection; of an even
  count the middle is the mean of the two middle ones; the times are kept since Warden's start,
  for 50,000 names at most; `times` has the units that wait or run; the end is a moment, said
  anew when it has moved by a second. A unit that has run longer than its expected time is
  reckoned by the longest of its recorded runs, and not as having nothing left ("Use the longest
  run", against the recommendation). A running build's time left counts on every lane it holds
  ("Count all its lanes"). The wall time kept is Drover's own ("It stands"). `status` says a job's
  end in whole seconds, and "about now" below one second ("With the touch-ups"). `apply` in the
  Python monitor leaves every event as it was sent ("Yes, make it so").
- **The session's remaining proposals stand** ("They stand"): the spec file is `spec/monitor.md`;
  the whole state is part of the contract; `units` and `drop` stay out of `spec/`; a grant gets
  the lowest free rows at its `go`; a monitor that falls behind gets one fresh state (more than
  four messages behind); a monitor is no job; a view opens on ten minutes, scales from a minute to
  two hours, has a key back to now and says when it is not live; `bin\lookout.cmd` builds into an
  ignored folder and starts the result; a free-text parameter stays in the history key; a store
  from an older release is begun again. In the watch: no `units` and `drop` events, the `queue`
  event says them; `wait` carries `stuck`; times are the machine's clock; the state's grants are
  in the order of their `go`; `v`, `temp`, `leaving`, `left` and a job's `temp` are not promised;
  `--watch SECONDS` is the interval asked of Warden. In the past (`monitor-api.md` section 4a):
  `status --past [MINUTES]`; the two hours a constant, not a setting; a test's Warden keeps the
  record too; a cap of 50,000 ended records; a step's figure is the mean of the lanes; a job's
  steps from its first to its last; a block's own record and `inside`; records in the order of
  their ends; no record of a job itself.
- **A Warden that starts fills its memory from the store** (2026-12-13): "Warden should always
  populate the in-memory history from the database on startup", and "Lookout doesn't need the
  `earlier` flag for the strip". **The loaded records go to every monitor** ("B: give to all"),
  each marked with its `warden` as on disk; the promise of `spec/monitor.md` section 8d that a
  monitor that does not say `earlier` never meets two jobs of one id is dropped. **A Warden with
  a store carries on the job numbers** from it ("Yes, carry on"): J-62 after J-61, not J-1
  again; one with no store begins at J-1. Not built;
  Lookout's strip says `earlier` until it is (commit `e8282c5`).
- **A step is begun at the owner's word;** the order of building (Drover says more and Warden
  holds it, lane numbering, the open watch, the past, the window, then the disk) does not give
  it. The project sessions are told of a release that changes what they depend on.
- **Views of the past are made true to their time first** (2026-12-18, "A: true past views"),
  of the parts of Lookout and the history not built: the budget's line, the table of jobs and the
  queue showed the present when a view looked back. Chosen over better expected times, the pace
  of short units and Lookout's extras; the session had asked that the pace of short units be
  weighed before those. **The budget as it was comes in the `units` answer** (2026-12-18, "1a"):
  a new member, `levels`, the budget's levels over the stretch, so the text goes to 0.21; under
  an older Warden Lookout draws the line of now. Chosen over a second request for `lanes` and over
  a request of its own. **A view that looks back has a table of the jobs in the time on screen,
  added up** (2026-12-18, "2a as recommended"), as the day view's of projects: each job's
  lane-time and share, the most lanes it had, the units that ended and failed, when it came and
  went, its label; the job's row on disk (label, came, went) given with `levels` in the same new
  version. Chosen over the table at one moment, whose waits and ends nothing records, and over
  both. **The queue stays the one of now, and says so** (2026-12-18, "3a please"): headed
  "Waiting now" and fainter while the view is before now, since the history keeps no queue.
  Chosen over hiding it and over recording the queue. **The session's choices in building it**
  (2026-12-18): `levels` and `jobs` in an answer's first part alone, `levels` as `[when, lanes]`
  from the level in force at `from`, the jobs' rows kept in memory with their records and an
  earlier Warden's read from the file ("1a"; chosen over both in every part, and over each
  part's own jobs). A view is before now as soon as its right edge is before now ("2a"; chosen
  over a margin). In the lane strips the budget's line is drawn only where it is below the rows,
  and the lane numbers are grey up to the highest budget on screen ("3a"; chosen over a line on
  the edge and over numbers tinted by the budget). The chart's scale is 0, the last budget on
  screen and the top ("4a"; chosen over a mark for every budget and over the highest). No line
  is drawn where no level is known ("5a"; chosen over the last budget carried across and over a
  dashed line). The past table's columns are job, lane-time, of the lanes, a bar, most, ended /
  failed, came, went, label, the most lane-time first, services a row among them and a line for
  all ("6a"; chosen over the order by number and over fewer columns). Lane-time counts a
  backstop's lanes and "most" a block's ("7a"; chosen over leaving a backstop's idle lanes out).
  Came and went are times of day with seconds, the date only when it is not the view's, and
  "still here" ("8a"; chosen over minutes alone and over how long ago). A job with no row of its
  own shows when its records begin and end, in grey, with a tip, and no label ("9a"; chosen over
  blanks and over leaving it out). The table lists the jobs that held a lane on screen, not those
  that were there and held none ("10a"). The queue before now is headed "Waiting now", bold and
  grey, and fainter, its job marks half way to the background ("11a"; chosen over the heading
  alone and over the fading alone).
- **A cell of the compact strip shows the last two digits of its job's number** (2026-12-18, the
  owner's suggestion): "`54` instead of `854`", so that the cells read in a narrow window, as the
  owner keeps that view. "That's all": nothing else changes, the jobs listed under the cells
  included.
- **Lookout's icon shows the twelve lanes** (2026-12-18, "B, the 12 lanes"): a grid of the
  budget's twelve lanes, some taken in job colours. Chosen over four bars of lanes
  in use (the session's recommendation, for its clarity at 16 px), a stacked chart and a tower.
  **It is made by a Python script** (the same day, "Python script"): standard library only, each
  size laid out to whole pixels, the `.ico` checked in and built into the program by a resource
  file. Chosen over drawing it in C at run time, which Explorer and a pinned shortcut do not see,
  and over an icon editor. **It has no tile** (the same day, "No tile"): the cells stand on the
  taskbar itself, 3 px at 16 px, the free lanes in a grey that must read on light and dark alike.
  Chosen over a dark tile (the session's recommendation, with 2 px cells at 16 px) and a light
  one. **Seven lanes are taken by three jobs** (the same day, "Keep it", the session's proposal):
  the first row's three blue (`#257DE0`) and one orange (`#F47230`), then one orange and two
  green (`#00B894`), the other five free in grey (`#8A8A8A`, to be looked at on the taskbar).
- **Lookout carries version information with the release number** (2026-12-18, "With the
  release number"): a `VERSIONINFO` in `lookout.rc`, the release taken from `lanebase` when it is
  built, so that Task Manager, the taskbar and the file's properties name "Lookout" and the
  release. Chosen over the name alone. The manifest it had already stays as it is.
- **The compact strip has a titlebar that Lookout draws** (2026-12-18, the owner's request): in
  order the icon, the lanes in use of the budget (`6/12`), the units waiting (`4 waiting`), and
  the minimise and close buttons; the other views keep Windows' own. **The strip's top line moves
  into it whole** (the same day, "Move it all"), the note between the two figures and the tips
  included, and leaves the strip, which is a line shorter. Chosen over the figures in the
  titlebar with the line repeated below. **Windows' frame stays** (the same day, "Keep the
  frame"): only the caption is Lookout's; the edges resize, and the shadow, snapping, the
  minimise animation, a double click and Alt+Space are Windows'. Chosen over a bare window.
  **The minimise and close buttons have Windows' look, narrower** (the same day, "Windows' look,
  narrower"): Windows' own glyphs (Segoe MDL2 Assets), its grey wash under the mouse and the red
  of close, about 36 px wide each where Windows' are 46, to leave the figures room in a narrow
  strip; the bar about 32 px high. Chosen over Windows' full width. **A click on the icon opens
  Windows' window menu** (the same day, "Windows' menu"): Restore, Move, Size, Minimise, Close.
  Chosen over Lookout's own menu. **The session's choices in building it stand** (the same day,
  "Works well", then "Record them as decisions"): a line of one dot along the top in the strip's
  line colour, for the frame's line that Windows 10 draws only at the sides and below; the buttons' glyphs faint while the window is not
  active; a double click on the icon does not close the window; the close button's colours are
  Windows 10's (`#E81123`, pressed `#F1707A`); a text with a tip, such as the count, does not
  move the window, the rest of the titlebar does; a right click on the titlebar opens
  Lookout's menu, as on the strip. **The top edge resizes as the bottom one does** (2026-12-20, on LK-3
  of the review of 0.21.2: "let's make the window top react the same as the window bottom"): over the
  whole thickness of Windows' frame, above the buttons too. *Replaces the thinner border of
  2026-12-18 (4 dots at 96 an inch), which could be felt to be narrower.* **The strip's titlebar has the colour of Windows' own**
  (the same day, "Theme plus accent"): Windows 10's black (`#000000`) active and `#2B2B2B`
  inactive in dark mode, white in light, as measured on this machine, and the accent colour
  while active when Windows shows it on title bars. Chosen over the theme alone, and over
  Windows' immersive colours (`uxtheme.dll`'s unnamed exports), first chosen the same day and
  given up once they were found to hold no titlebar colour, only others of the same value.
  **The strip below it keeps its ground** (the same day, "Keep #191919"): `#191919` in the dark,
  as Explorer's is under the same titlebar. Chosen over a black dark theme and over a strip
  that follows the titlebar's shade. **The line of one dot along the top stays** (the same day,
  "Keep, accent when shown"), in the strip's line colour, and in the accent colour while the
  window is active and title bars show it, as Windows 10 draws its frame then. Chosen over the
  line colour alone, over the shades of Windows' frame as measured (it is partly
  see-through), and over no line.
- **A trial Lookout is started on a private desktop, a lease from tbbroker** (2026-12-20): on the owner's it
  "obscures my desktop and stalls my work". `lookout/trial.py` does it.
- **The larger views have Lookout's titlebar too** (2026-12-18, the owner's request: "the
  integrated titlebar from view (1) in all other views", that is 2, 3 and the whole day, D).
  **Their top line moves into it whole** (the same day, "Move the line whole"), as the
  strip's did: the lanes in use, the jobs and units waiting, the note, and at the right the
  peak and release or the stretch that is not now; Windows' title text goes. Chosen over a
  titlebar of Lookout's above the line as it is, and over moving the figures alone. **Three
  buttons, 36 dots wide each, as the strip's** (the same day, "36, as the strip"): minimise,
  maximise (restore while maximised) and close, with Windows' glyphs. Chosen over Windows' 46.
  **The session's choices in building it stand** (the same day, "everything works fine", then
  "Record them as decisions"): a larger view's window keeps the size it had with Windows'
  titlebar, and the view takes in its room; a click on a button presses it before anything
  else, and elsewhere in a larger view still drags the time; the views' sketches in
  `topics/lookout.md` show the top line as the code writes it ("most 13").
- **The session's choices of 2026-12-20 in Lookout stand** (2026-12-20, "The session choices are
  approved"): under High Contrast the button under the mouse has the theme's highlight, close too,
  where it is red otherwise; a job number above a million has its number's own colour, and none is
  kept; a message with a number too large for a double is refused whole.
- **A unit that has run far past its longest run is said to be, before release 0.32.0** (2026-12-29,
  "Add the warning first"), after three hung units of a project held 3 lanes for 40 minutes: `status` and
  Lookout say it, and nothing is ended. Chosen over releasing without it; default time limits
  from Warden's settings are left open. **Then released as 0.32.0** (the same day, "Release 0.32.0").
- **Lookout's waits stay as they are** (2026-12-21, "No, it's fine"): a job that waits for a
  hold another job has, and processes not yet listed because of their `after`, are not shown
  more plainly. Asked after a large job's waiting count was found to climb slowly for those two
  reasons, and not by Warden's sluggishness: it answered the state in 1 to 14 ms throughout.

## Making PicoLanes public

- **All of PicoLanes is made public** (2026-12-26): "We'll make all of it public. It's not version 1
  yet, and for now I expect that only my projects will be the consumers." So that the public
  projects, which take their own paths without Drover, can depend on it.
  *Replaces the choices of the same day of a public Drover of the alone mode only, its Warden
  mode a plug-in under one command, taken from the installed release.*
- **Drover runs on Linux, its alone mode included; Warden and Lookout are Windows-only for now**
  (2026-12-26): "Drover will never find a working Warden on linux, so we don't need to test that
  it works. But the alone mode should work on linux."
- **This repository is published as it is, after a filter of its history** (2026-12-26, "I will
  publish it as it is"): `CLAUDE*.md` renamed `WIP*.md` (only `CLAUDE.md` was ever there); a
  gitignored `CLAUDE.md` that forwards to `WIP.md`; the Claude lines removed from commit
  messages. "Yes, the hashes will change, that's fine. All repos that use Drover+Warden will
  have their submodules repointed to the public repo." Chosen over a fresh start at a release.
  **The filter is done with `git filter-repo`** (the same day, "git filter-repo"); chosen over a
  script of our own on `git fast-export` and `git fast-import`.
- **The existing repository is the one made public, when the time comes** (2026-12-26): "The
  existing repository will be made public when the time comes. Right now we're preparing for
  that." No new repository. **Kept so after the read-through** (2026-12-26, "The existing
  origin"), which found that `origin` had the old, unfiltered history pushed to it before the
  filtered `main` replaced it: commits a push replaced may stay fetchable there by their hash,
  which nothing here can check or undo. Chosen over a fresh repository for the public one.
- **Each mention of another project is judged before publishing** (2026-12-26): "Let's see each
  mention and figure out of it's substantial to the future development of this project. If a
  mention is substantial, we discuss the mention, otherwise, we filter it out." Asked in place of
  choosing between filtering the project notes out of the history and trimming HEAD only. **The
  substantial ones are taken by group** ("By group"): what was learned by decompiling or reverse
  engineering; design facts learned from a project; the shared services and the tools they hold;
  the history. A mention may be taken out of its group. Chosen over one by one. **What was
  learned by decompiling or reverse engineering keeps its facts and drops those sources**
  ("Keep facts, drop sources"): `topics/llvm-cache.md` cites the cache library's README for the
  protocol and "seen on 1052" for the server's keep-alive. Chosen over keeping the sources. **The
  same for every citation of those reverse-engineered notes** ("Same treatment"): a fact the
  holder or Warden rests on stays, marked as stated; what only describes the server's insides
  goes. Chosen over leaving the other six. **A design fact learned from a project keeps the fact
  and names the project by its shape** ("By its shape"), public or not: "a vitest suite of
  thousands of short tests", "a project of long Python units under WSL", "a native C IDE's Python
  test runner", "a Win32 C project built with CMake and ninja", "a docs site's Node.js tools".
  Figures that are the evidence stay; incidental counts and paths go, a path that is the point
  made up; the simulator's scenarios are named by their shape; in the owner's quoted words the
  name is put in brackets. Chosen over keeping the names of the public projects. **The shared
  services keep the names they are about** (proposed for group 3): twinBASIC, `tbbroker`, the LLVM
  cache server and `tblaunch`, and the docs repository as where `tbbroker.exe` comes from, which
  its notice needs; other projects by their shape; paths, branches and line numbers into them go.
  **The files under `services/` are edited too, each changed service with a new version**
  ("New service versions"), so that what is published names nothing private; what a service does
  does not change. Chosen over leaving `services/` as it is. **They stand once their cost was
  known** (the same day, "They stand"): the session had said that the two versions hold one
  service under one name, and they do not: jobs at two versions of a service take turns
  (`spec/shared-services.md`), so the projects move to the release that has `broker-hold-4` and
  `lease-v6-t2-2` together, when they are repointed.
- **What four of the notes deleted on 2026-12-12 knew, and HEAD did not, moves to HEAD** (the
  same day, "Move them to HEAD"): `design-runner.md` section 11 has a hung unit's unflushed output,
  memory and I/O priority, and the two needs of the unbuilt vitest gate, so that the notes can be
  filtered out of the history whole. Chosen over letting them go with the notes.
- **The second filter reaches every past version** (the same day, "Every past version"): one
  `git filter-repo` run, tried first on a clone in `%TEMP%`, removes the 25 notes from every
  commit, rewrites the messages that name a project or a session where no name is needed, and
  replaces names, paths and session names in every older version of every file by a fixed list
  the owner reads first. Every hash changes again and the tags are replaced again. Chosen over
  removing the notes and rewriting the messages alone. **The list is approved as drafted**
  ("Approve the list"): this checkout's paths to `<checkout>`, other projects' folders to
  `<project>`, `C:\Users\<name>` to `%USERPROFILE%`, Warden's pipe and log names to
  `warden.<user>`, session names to `<session>`, and the private projects' names to
  `vitest-project`, `ide-project`, `wsl-project`, `win32-project`, and the vitest project's
  subject to `DSL`; the services' subjects and the public names stay. Messages take the same
  list.
- **The README is written for people first, and the rules for a session move to `AGENTS.md`**
  (the same day, "People first, AGENTS.md"): the README says what PicoLanes solves, its parts, the
  platforms, what it needs, how to get it, a first run and the licence, then keeps the path for a
  project that takes PicoLanes on, for any reader, and points sessions to `AGENTS.md` in one line.
  Chosen over adding an introduction to the README as it is.
- **The commits keep their author, the owner's name and email** (the same day): "I don't mind my
  email staying public." No mailmap rewrite. **A release is to be made** of what is in no release
  yet (the same word: "We should also make a release"). **It is 0.29.0, version 0.29 of the
  text** ("Release 0.29.0"): what a job file gets on Linux changes, `cpu` limits and `priority`
  acted on, so it is more than a fix. Chosen over 0.28.1. **The newest session of each project is
  told of it** ("Newest of each"). **The machine's Warden is swapped onto it by `--replace`**
  ("Replace it now"), though on Windows its Warden differs from 0.28.0's only in its number; chosen
  over letting it take over at the next idle run. **The projects are repointed to `spec-0.29.0`**
  (the same day, "Repoint them"): the newest session of each is sent the steps, and does them in
  its own project under that project's rules. **With the pin, each project moves the service
  versions in its job files** (the same day, "I agree to send the extra line"): a job file copies a
  shared service's declaration, its `version` with it, so `broker-hold-3` becomes `broker-hold-4`
  and `lease-v6-t2-1` becomes `lease-v6-t2-2` there; the session had said the versions came with
  the pin. **Where each project stands is said by its shape** (the same day, "Recommit it by
  shape"): the commit that recorded it named the projects and a path into one, and had not been
  pushed, so it is made again with each named as the second filter's list names it, and no path.
  Chosen over keeping the names.
- **On Linux a run goes alone by itself** (2026-12-26, "Alone by itself"): `python -m drover run
  JOB` runs alone with no `--alone` and says so in one line; CI and the projects' tools call the
  same command on both systems. The rule that `--alone` is for special circumstances only, and
  that a routine run goes under Warden, holds on Windows. Chosen over a run on Linux that stops
  and names the flag.
- **Drover is to go alone by force in two places only, Linux CI and inside WSL, and not on every system like Unix** (2027-01-01; "It's later
  work", not built). On CI lone Drovers run one after another, and a Warden would only be overhead. In WSL it is for now: there "we have
  Windows warden we want to speak to eventually", which stays held. Where `--alone` was not on the command line there, Drover says in a short note that
  it goes alone: a reminder to the owner, and no warning. A Mac, where this repository is used too, is to have Drover with Warden, and Lookout in the
  end. Any other Linux is as a Mac ("Yes, that should do fine just like a Mac"): alone as long as no Warden runs there, and not by force.
  Until it is built, every system but Windows goes alone, by the platform (`supported.WARDEN`).
- **On Linux a process's tree is held by a session of its own, with Drover a subreaper**
  (2026-12-26, "Sessions and a subreaper"): each process starts in a session of its own and is
  ended with its group; what leaves its session comes back to Drover, which ends it when the
  run ends; CPU time from `/proc`. For any user, with no setup (`topics/linux.md`). Chosen over a
  cgroup where Drover can make one, with sessions otherwise. **A lock of scope `project` or
  `machine` is the user's** ("Per user"): a file in `/tmp/drover-<uid>`, the user's alone, as the
  Windows mutex is the logon session's, made and checked at the run's start (2026-12-27, the
  review of 0.29.0, DE-2/LX-7, "/tmp/drover-<uid> only"). Chosen over one folder for every user of
  the machine. *Replaces `$XDG_RUNTIME_DIR/drover` first:* a terminal run has it and a cron,
  systemd, `env -i` or CI run of the same user does not, so both could hold one resource. Chosen
  over keeping it with the checks added. **Drover's processes start at `nice` 10, a `timing`
  unit at 0** ("Nice 10"): the nearest to Windows' below normal; `drive`'s 5 goes to 10 with it.
  Chosen over `nice` 5. (The session said then that the raise needs no privilege: true only of a
  start at 0, since an ordinary user may lower a running process and not raise it back.) **So a
  Droverish copy starts at 0 and is lowered later** ("Start at 0, lower later"): its tree goes
  to 10 once its list has no `timing` unit, or once none of its units left is one, and stays
  there; a plain process starts at its own level. It works for every user; while a copy has
  `timing` units its other units run at 0 too. Chosen over starting at 10 and raising the tree
  while a `timing` unit runs where the system allows it, root or `RLIMIT_NICE`, and saying once
  where it does not. **A process is lowered just after its start** ("Lower it after start"):
  Drover sets it to its level once `Popen` returns, and each reading of its CPU time, which walks
  its session in `/proc`, lowers what it finds above its level; no code runs in the child, and
  `drive` drops its `preexec_fn`. What it starts in its first instant is at 0 until the next
  reading. Chosen over starting each such process from a thread of Drover's kept at 10. **Every
  thread is set** (2026-12-27, the review of 0.29.0, LX-4, "Every thread"): at the lowering and at
  each reading, every thread in `/proc/<pid>/task/`, since a nice is a thread's and threads made
  before the lowering kept 0. Chosen over starting from a low thread, and over the main thread
  alone. With the rest of the review's item 4 (2026-12-27, "Start item 4"), its choices
  ("Approve and commit"): what came back to Drover and has exited is collected at each reading,
  a session's leader only once two readings in a row found it a zombie, a Popen's own and one of
  Drover's own session never; only while a copy is metered; a session is ended over five rounds
  for SIGKILL alone; every thread's nice is looked at in every reading, at level 0 as well; and
  the words "no folder for the user's locks". Then the review's item 5 (2026-12-27, "Start item
  5"), with its wording ("Approve and commit"): `limits.cpu` said not to be enforced only where no
  meter can be had, "measured on Windows and Linux only"; and the lines of `spec/` that said
  Windows where Linux does the same. Items 3 to 5 released in 0.29.2 (the same day, "Release 0.29.2"),
  its check run again after one Warden test stood for 81 s in the first, not explained, the run
  kept (the same day, "Run it again"); the newest of a project's two sessions told, as for 0.29.1. **On
  Linux `/proc` is read every half second** ("Every half second"): one thread of the run reads
  every running copy's session together, keeping each process's latest figure, and a unit's end
  reads once more (a limit's check did too until 2026-12-31, when it was given the last reading: the review
  of 0.29.0, LX-11); a process that lives half a second is counted, a limit is
  late by half a second at most, and the same reading lowers what is above its level. Chosen
  over reading only when a figure is needed. **SIGTERM and SIGHUP end a
  run as Ctrl+C does** ("As Ctrl+C"): every tree ended at once, `result.json` written as
  interrupted, exit code 2. Chosen over taking them as `stop`, which a sender's SIGKILL would
  usually cut short. **A run's job folder and logs go under `<temp>/drover-<uid>`**
  ("Per-user folder"): `/tmp/drover-<uid>` unless `TMPDIR` says otherwise, the user's alone.
  Chosen over `/tmp/drover`, which the first user to make it owns. **The tests run on Linux by
  a Linux bootstrap** (2026-12-26, "Let's work on a linux bootstrap"): `suite.py` gets a path that
  runs them natively under a Linux-capable release. Chosen over a process inside WSL in the
  Windows test job. **The first such release is a small one** ("A small first release"): what
  the suite needs of its runner on Linux (the user's locks, a process's whole tree ended, the
  user's folder, SIGTERM as Ctrl+C), tested on Windows as every release is and by a trial in
  WSL; it is then the Linux bootstrap, under which the rest is tested. Chosen over running the
  Linux tests under this tree's own Drover until a release. **The release check allows the skips
  of `test_posix`**, whose every test is Linux only and skips itself on Windows ("Allow that
  module"): `release.ALLOWED_MODULES`. Chosen over allowing any skip whose reason says Linux only.
  **The Linux bootstrap is a line of `python/tests/bootstrap.txt`** (2026-12-26, "A line in
  bootstrap.txt"): each line names its platform beside the release's tag and commit, the Linux
  one `spec-0.28.0`, and `suite.py` takes the line of the platform it runs on. Chosen over a file
  of its own (`bootstrap-linux.txt`) and over one bootstrap for both, which would move Windows to
  a release one day old. **Only its Windows line makes the plain run due** ("Windows line only"):
  `release.py` takes that line, not the file's blob, into the plain run's key, so a move of the
  Linux bootstrap costs no plain run on Windows. Chosen over any change of the file. **On Linux
  `bin/` has `tests` and `drover`** ("tests and drover"): POSIX `sh` scripts, executable in git and
  LF by `.gitattributes`, each starting `$WARDEN_PYTHON`, else `python3`; `bin/tests` is the
  Linux `bin\tests.cmd`, and `bin/drover` what a project's CI on Linux calls. Chosen over
  `bin/tests` alone. **A Windows-only test skips itself** ("Tests skip themselves"): a Warden
  module raises `SkipTest` at its top off Windows, before its Warden imports; any other test that
  is Windows-only by design has a `skipUnless` with its reason, `host: "wsl"`'s examples among them
  until what `wsl` means on Linux is decided. Chosen over a list of patterns in `suite.py`.
  **On Linux `bin/tests` runs all its kinds but `--skew`** ("All but --skew"): the tests, `--sim`,
  `--node` and `--plain`; `--skew`, whose older releases need Windows, is refused with one line
  and nothing run. The release check stays Windows-only. Chosen over the tests and `--sim` alone.
  **A Linux run keeps all it keeps in `bootstrap/linux/`** ("bootstrap/linux"): its release's
  copy, runs, history and times, in place of `bootstrap/`, so that a Linux run on a checkout that
  Windows also runs shares nothing with it. Chosen over one `bootstrap/` with each file kept by
  platform. **The Linux path is tried in a clone in WSL** ("A clone in WSL"): `/root/lanes-trial`,
  cloned from this checkout onto WSL's own disk, with a venv of `python/tests/requirements.txt`
  from PyPI. Chosen over running from WSL on this checkout under `/mnt/d`. **A release is held to
  Linux by a step of the release check** (2026-12-27, the review of 0.29.0, SW-6, "A step in
  release-check"): it starts WSL, resets the clone to the commit checked and runs `bin/tests`
  there. Chosen over a CI workflow on GitHub, over both, and over leaving it by hand. **Drover
  and Warden need Python 3.12 or later** (the same day, "3.12, as tested"): what the Linux step
  runs, and the Windows runs 3.13 and 3.14; `ruff` targets `py312`. *Replaces the session's floor
  of 3.8,* which nothing ran and the tests' own packages cannot install on. Chosen over keeping
  3.8 or taking 3.10, each gated by a Python downloaded into WSL, and over keeping 3.8 ungated.
  With the session's choices ("Approve and commit"): the Linux run's skips are not judged one by
  one; the clone's `python` folder is cleaned of what is not tracked before the run; a Windows
  with no WSL fails the step; and four `zip` calls say `strict=False`, as they behaved.
  **It is reset to this
  checkout's `main` when it is behind** (2026-12-27, "Reset it to main"), its stale changes
  discarded: then the 0.29.0 bump. Chosen over a second clone beside it, and over a stash.
- **A ninja build runs on Linux, by a fifo** (2026-12-31, "Let's tackle other work that we could start now", of a
  list that named it; `topics/linux.md` section 5). How is the session's choice, which stands (2026-12-31, "They stand"): the
  fifo lies in the folder of the user's locks, one that a killed Drover leaves is not cleaned up, and a signal calls off
  the thread that waits for tokens. A real ninja, 1.13.2, is in the test venv of WSL (the same day, "Install ninja").
- **The licence is MIT** (2026-12-26, "MIT"), as in the owner's public projects; chosen
  over Apache 2.0.
- **Warden's defaults are worked out from the machine's own core count** (2026-12-26): "Warden's
  defaults should indeed be worked out from the machine's own core count." Taken before Drover
  on Linux. **The budget is three quarters of the logical processors,** rounded down, at least 1
  ("Three quarters"): 12 on 16, 6 on 8, 3 on 4; the same as Drover's width alone, from one
  function both use. Chosen over all but four. **The overdraft is half the headroom, the
  processors above the budget, rounded down** ("Half, rounded down"): 2 on 16, 1 on 8, none on 4
  or fewer. Chosen over half with at least 1. **A missing settings file is left unwritten**
  ("Leave it unwritten"): no file is every default, worked out at each start; a person writes
  one only to change something, and a file that is there and cannot be used still starts no
  Warden. Chosen over writing it without `budget` and `brake`. **The overdraft comes from the
  machine's default budget, also when a budget is set** ("From the default"): fixed per machine,
  and capped so that budget and overdraft never pass the processors. Chosen over the set budget's
  headroom, which would lend more as a budget is lowered.
- **No Claude line in a commit message** (2026-12-26): a repository rule; no `Co-Authored-By:
  Claude` and no "Generated with Claude Code", whatever a session's own tools suggest.
- **The project is public as PicoLanes** (2026-12-26): "The project is now public. I have renamed
  it to have a name unique on GH: PicoLanes." Its repository is
  `github.com/Sunderland-Ober-Consulting/PicoLanes`; the README and the other files call the
  whole project PicoLanes; the owner repoints each project's session to it. A lane is still a
  lane. **The folder `%LOCALAPPDATA%\Lanes` keeps its name for now** ("Rename it later"):
  renaming it is a code change, made in a later release with a move of what is there. Chosen over
  keeping it for good and over renaming it now. **`services/` is left as it is** ("Leave
  services/"): its text is renamed with the folder, since any byte changed there is a new
  service version and another move for every project. Chosen over new versions now. **The
  README's submodule is `PicoLanes.git` at `modules/PicoLanes`** ("New URL and path"), for a
  project that takes it on; the projects that have `modules/Warden` keep it. Chosen over the new
  URL at the old path. **Quotations keep "Lanes" as said** ("Quotes as said"); all other prose,
  the reviews included, says PicoLanes. Chosen over the name in brackets and over leaving the
  reviews.
- **The session tells the projects that `spec-0.30.0` is on GitHub** (2026-12-28, "Yes, tell
  them"), after the owner's push: the sessions told of 0.30.0, each message standing on its
  own, since a name may have passed to a session that has none of the first. Chosen over the
  owner telling them, as of `spec-0.29.5`. **Of tbdocs's two sessions, tbdocs-11 is told** (the
  same day, "tbdocs-11"): tbdocs-11 and tbdocs-12 were open. Chosen over tbdocs-12.
- **`drover run --progress SECONDS` is built, as release 0.31.0** (2026-12-28, "Yes, build it"),
  at PELoader-10's request from its owner's word: a run alone on a CI runner is silent for half
  an hour and looks hung. A line every SECONDS: elapsed, units done of those listed, the counts
  by result, lanes in use of the width, the longest-running unit in flight with its age; with
  `DROVER_PROGRESS` beside it; nothing printed without either. Alone and under Warden alike; a
  `progress` object under `--echo json`. The session's shape stands (2026-12-29, "They all stand"): the
  name, the variable, the line's wording. Chosen over pointing the project at `--verbose`
  alone.
- **The review of 0.29.0's open findings come next, the newcomers' documents first**
  (2026-12-28, "Review's findings"): SW-9 and DE-7, then DE-6's four choices, each put as its
  own question. Chosen over the factoring plan's steps 4 to 8.
  **A job file gets a placeholder `{python}`, the Python Drover runs under** (the same day,
  DE-7, "Add it, release 0.30"): a new version of the text, 0.30, in release 0.30.0. Chosen,
  against the session's recommendation, over the README's note alone until a project asks.
- **The factoring plan's steps 4 to 8 come next** (2026-12-28, "Let's continue with the
  factoring plan, please."), read by the session as from step 4, CPU time out of `Runner` and
  then the capability table, in the plan's order. Chosen over DE-6's four choices and over a
  Linux Drover inside WSL as a client of the Windows Warden. **Step 4's module takes all the
  bookkeeping of CPU time** (the same day, "All the bookkeeping, plus the gap you found in a
  separate commit."): where a unit's count starts and its settling, the readings inside WSL, the
  warnings and the judgements; `Runner` keeps the ending of units and copies, the held `done`
  and the wall limit before the CPU limit, and the meter stays the copy's. Tests on the set
  clock come first. Chosen over the plan's sketch, the judgements alone, and over leaving it.
  With it, in a commit of its own, a warning where `limits.cpu` leaves out a process on Windows
  that could not be put in its job object, which was silent. **Its platform table is a small
  one** (2026-12-29, "Small table"): what a user is told of, in `drover/supported.py`, by which
  Drover's refusals and warnings go and to which a test holds "What works"; the other platform
  tests stay where they are. Chosen over every platform test in it, as the plan had it, and
  over going on to step 5. **Step 5, the names other modules call made public** (2026-12-29,
  "Yes, step 5"), renames alone. **Then the refusal of `"host": "wsl"` on Linux, and a release
  of steps 4 and 5 with it** (the same day, "WSL refusal, release"), before step 6. The session
  had said that Drover did not refuse it there, wrongly: it did, for a folder with no drive
  letter, so only the message is mended. **Step 6, the report and the tries as functions** (the
  same day, "Yes, both"), in the shape put: `drover/tries.py`, functions on a unit, and
  `drover/report.py`, functions of one `Outcome`; that two copies died with a unit stays with
  the copies. The set clock's runs of the old and the new code are compared exactly, in place
  of the plan's comparison by eye. With it, in a commit of its own, the mend of a fault found
  in it: a unit with `retry` left that fails after a stop was asked for is final, and said so.
  **A design for a Linux Drover inside WSL as a client of the Windows Warden is not drafted for
  now** (the same day, "Not now").
- **The review of 0.29.0 is closed** (2026-12-31, "Let's close out the findings from the 0.29 review"; "Yes, start
  mending" on the session's split): mended WK-4, WK-5, LX-8, LX-9, LX-11, LX-13 and LX-14; said in the documents LX-5 and
  DE-4; dropped DE-5 (kept as an open wish), DE-9, DE-10, DE-11, SW-7 and SW-10 (`topics/review-0.29.0.md`). Chosen over
  going through them one by one.
- **Five small findings of the review of 0.17.2 are mended** (2026-12-31, "Mend those five"): RU13, SE11, two of SP-12 and one
  of SP-6. They had been left with no word on them. The others left so are listed in the head of `topics/review-0.17.2.md`; that they be
  dropped is the session's proposal, gone through one by one (the same day). Those that other mends took care of are closed (the same
  day, "Discard the mends that other mends have taken care of"). **Dropped, one by one:** PL-12, SE12 ("Drop it", each). **Mended, against the
  session's recommendation:** PL-10 ("Mend it"), the usual pipe is named after the account and not by the shell's variables; SE13 ("Mend
  it"), a job that names another process than the one that connected is refused. **Mended with it:** SE10 ("Mend it"), a
  second `hello` on one connection ends it. FA-11 ("Mend it"), one lock for a resource in a run alone; SP-10 ("Mend
  the three"), null and control characters in the Node module, the rest of its list not taken up. RU14 ("Mend it", against the recommendation), lanes that
  a following process could not be told of are taken back. SP-9 ("Only the hint"), the checker says that a unit's attribute goes
  into `defaults`; the simpler job file it proposed is dropped. AR-8 ("Plan it", then "The whole
  one", against the recommendation to keep lanes for a wide unit alone): a run alone goes by Warden's rules, in Drover's process
  (`topics/alone-dispatch.md`). A unit wider than the width goes on running by itself there, and Drover says so in a warning and
  the spec states it for any unit ("Run it, and say so", 2026-12-31; chosen over leaving it silent and over refusing it, as Warden does),
  for the first such unit of each process alone, the session's choice ("It stands", 2027-01-01; chosen over a warning for each kind, too wide and
  too many lanes for `timing`, and over one for every such unit); the older way
  is removed (2027-01-01: PELoader's whole Linux job, run in a clone by this repository's session, is the real use meant, "It counts"), as it was to go in the first release after a project has run real jobs alone on 0.35.0 or later without harm, a real build of compilers on Linux among them
  ("After real use", 2026-12-31; chosen over the next release and over keeping it for good); a service's lanes count only
  while a unit uses it ("Yes, as Warden does"). AR-11 ("Correct those"): what `design-server.md` said wrongly is corrected, chosen over a
  rewrite. The review of 0.17.2 is closed with it. **And against the recommendation:** PL-11 ("Mend both, please."), every history set
  aside is kept under a dated name, and a clock that jumped far ahead deletes nothing for a week; a week for both, and
  that a Warden writes over the last it set aside itself from its third on, so that a failing disk is not filled, were the session's choices, and stand
  ("Both stand", the same day). **How a signal ends a run** (LX-8, LX-9; the same day, "Change one"): on Linux a second Ctrl+C
  during the ending cuts it short, the run's processes killed first, though `result.json` may then be missing; chosen over passing it over, as
  0.35.0 does, which the session recommended. The rest stands: a signal ignored as Drover starts stays ignored, what cannot be ended is
  waited for 5 s, and on Windows a second Ctrl+C cuts the ending short. **A key given twice in one object of a job file is an
  error** (SP-6; the same day, "Make it an error"), where 0.35.0 warned: the last one counts, so an `after` could vanish and the run still
  pass, and none of some 2,000 job files read in the projects' checkouts has one. A `wrapper` that is not found stays a warning: its
  process fails to start anyway, and an earlier one may make it. Chosen over two warnings and over two errors. **Where Windows does not say
  who connected,** Warden goes on believing the `pid` of a `hello`, and writes a line in its log (SE13; the same day, "Believe it and log it");
  chosen over no line and over refusing the job. **LANES_TEST_USER,** which stands in for the account's name in the tests of the usual pipe
  (PL-10), stands; and so does the rule that a change of behaviour which projects can notice is a new version of the text, though it adds no field,
  as 0.22 and 0.35 were (the same day, "Both stand"). **A ninja build's fifo on Linux** (0.34.3, `topics/linux.md` section 5): its place
  beside the user's locks, that one a killed Drover leaves stays, and SIGURG to call off the thread that waits for tokens, stand (the same day,
  "They stand"); chosen over removing those over a day old whose process is gone. **A reading of `/proc` fails** only where it cannot be listed, or for lack of
  descriptors or memory (WK-7), against the reviewer's advice: this stands (the same day, "It stands"); chosen over failing it for any error but
  "no such process" and "not permitted".
- **Snapshots say more of what was unseen** (2026-12-31, "Build the two cheap improvements"): the readings between the ends of the 2 s are added up, and
  interrupts are a figure of their own. Chosen after the note on the short processes (`topics/short-processes.md`), whose dearer ways were not taken up.

## Not answered or held

- **The wait clock and a busy holder** (a project's candidate: the clock stands still while what
  the job waits for is held by a job whose running units use CPU). Named next on 2026-12-09
  ("We'll deal with the wait clock and a busy holder next"), then held ("Not yet"). Left
  be later that day, until use shows how much it matters: "I want some more experience to
  be built to judge how important such a change would be."
- **The size of `times` on a large job** is to be checked "once we have history with said large
  jobs" (2026-12-10).
- **Six of the eight choices of the LLVM cache holder** (`topics/shared-services.md` section
  7: 1, the holder registers itself and starts no second process; 2, it leaves with code 1
  when the server ends; 3, `TB_IDE` and `--install`, no lower bound on the BETA; 5, the line's
  members and exit codes; 7, its waits; 8, the wording in `spec/shared-services.md`). Put
  2026-12-09, not answered.
- **The owner's executable for the cache server** is awaited; the Python holder stands in
  (2026-12-07, 2026-12-09).
- **Whether a service that says `start` may stand above the lanes that system load raised**
  (seen 2026-12-08: 20 in use of 18). Put, not answered.
- **The session's choices in the test mends of 2026-12-08** (`FOLLOW_AFTER`; 24 units in the
  `SystemLoad` test; what two `ServiceLanes` assertions say) were listed as proposed with
  "Yes, commit" and not answered.
- **Not decided, and not put:** Warden's final language; which ninja
  each project builds with; a project's wishes (a CPU limit set by the caller for one run; Drover
  echoing a passing process's output); the vitest gate, left for a project to propose; a matrix
  in the job file.
