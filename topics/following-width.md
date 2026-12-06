# A width that follows the lanes, for a process that is not ninja

**Built on 2026-12-04 and released as 0.9.0, tagged `spec-0.9.0`.** It began as a draft for version 0.9 of the
specification. The owner chose the shape ("Following width"), the channel ("Lines") and what
becomes of a breach ("Ended as a fault"), and approved the draft as amended in section 10 ("It
stands, build it"); `owner-decisions.md` has the entries. **The contract is now
`spec/job-file.md` section 6c; where this file and that differ, that is right.** Sections 1
to 10 are the draft as it was approved; section 11 says what was built and where it differs.

## 1. What it is for

A plain process with a `width` has it chosen once, when it starts. vitest-project runs vitest that way
(`jobs/test.job.json`, `"width": [1, 8]`): a run that starts while one lane is free has one lane
to its end, however many come free. A ninja build does not have this trouble, because Drover is
its jobserver. This gives the same to any tool that can change its width while it runs.

## 2. The job file

One new field of a process, beside `width`:

| Field | Meaning |
|---|---|
| `follows` | `true`: the process's width follows the lanes while it runs (below). Only for a plain process that has a `width` and no `tool` |

```json
{ "name": "vitest", "plain": true, "width": [1, 8], "follows": true,
  "run": ["node", "scripts/args-entry.mjs", "vitest"] }
```

- A job file that uses it says `"version": "0.9"`.
- The process starts as one with a `width` does today: when `least` lanes are free, at a width
  from `least` to `most`, which it finds in `{n}` and in `DROVER_WIDTH`. That is its **first
  width**.
- The width stays between `least` and `most` for the whole run. The process holds `least` lanes
  from its start to its exit, whatever it says.
- The checker refuses `follows` without `width`, beside `tool`, and on a process that is not
  plain.

## 3. The lines

The framing is Droverish's: the prefix `@drover `, one JSON object, a newline. Every other line
is ordinary output, as for any plain process.

To the process, on its standard input:

```
@drover {"width":5}
```

From the process, on its standard output:

```
@drover {"held":3,"width":5}
```

| Line | Direction | Meaning |
|---|---|---|
| `width` | to the process | The process's width from now on: the most lanes it may use |
| `held` | from the process | The lanes the process is using now. `width` beside it is the width the process last read, its first width if it has read none |

**Rules for the process:**

1. **Say `held` once at the start,** naming the first width. Until it has, Drover does not
   change its width: a process that never speaks keeps its first width to its end, and the job
   gets a warning that says so. A tool that ignores the lines therefore runs as one with a fixed
   width does today.
2. **Answer every `width` line at once** with a `held` line that names that width, whether or
   not what it holds has changed.
3. **Say `held` again whenever what it holds changes.**
4. **Use a lane only within the width last read.** After a wider `width` it may take the new
   lanes at once. After a narrower one it starts nothing new until it is within the width, and
   lets what is running end: a long piece of work keeps its lane.
5. **A breach.** A `held` above the width the same line names is allowed only while the process
   narrows, so it must not be above the `held` of the line before. One that is, or a `held`
   line that names a width Drover never told, is a fault of the job: the process is ended, its
   unit's result is `error`, and the job's exit code is 2.
6. Standard input stays open while the process runs. Its closing means nothing and is no
   request to leave.

**Why `held` names the width.** The two directions cross. A process told `5`, then `3`, may
have taken its fifth lane before it read the `3`. Its line `{"held":5,"width":5}` is true and
no breach, and it does not free anything; only a line that names `3` answers the `3`.

## 4. What Drover does

- **Widening.** Drover asks Warden for a lane as it does for a ninja build's token, and tells
  the process the wider width when the lane is granted. The lane counts as the process's from
  that moment, used or not.
- **Narrowing.** When lanes are wanted elsewhere, by Warden's word or for the job's own units,
  Drover tells a narrower width. A lane is given back when a `held` line that names that width,
  or one told after it, shows the process within it. Lanes the process was told and is not
  using come back with its answer, at once.
- **Lanes that lie unused.** When Warden says lanes are wanted, Drover narrows the process to
  what it holds; otherwise the process keeps its width.
- **The lines are kept out of the log,** as every protocol line is.
- **With no Warden** (`--alone`) the same holds within the runner's own width.
- **A process started again** (a `retry` of its unit) starts at a first width chosen then.
- Limits, containment, the temporary directory and the measurement of CPU time are as for any
  plain process.

## 5. What Warden does

Nothing new is meant. The process is offered to Warden as a ninja build is: one unit of `least`
lanes, and each further lane a token (`dispatch.py`, the `token` offers; design-server 4.5).
So it shares the lanes as a build does, by the one order in `dispatch.py`. **To check when it is
built:** that no message changes, and so whether the running Warden needs a restart; and what a
Warden of release 0.8.0 says to a Drover that speaks 0.9.

## 6. What it does not do

- **It does not see a lane.** Drover believes what the process says. A process that uses more
  than it says is not caught; measuring the tree's CPU use against its width was put to the
  owner as an option and is not built.
- **It is not the vitest gate.** Warden sees one process that holds some lanes, not a file per
  unit. Results, CPU time and limits stay those of the whole process. The gate stays vitest-project's
  phase 405.
- **It does not settle the owner's rule for short units,** which is about units released one by
  one.
- **Inside WSL** the lines pass through `wsl.exe` as Droverish's do; that is to be tried, not
  assumed.
- **A wrapper has to pass the two streams through.** A batch file or a script that gives its
  tool another standard input loses the lines, and the process then keeps its first width.

## 7. What vitest-project would change (theirs, not checked)

Its allocator (`src/testing/jobs/server.ts`) has a fixed number of slots and a count of those
held. It would read `width` lines on vitest's standard input and make them the number of slots,
and write a `held` line when the count held changes. vitest's own `maxWorkers` is read once
(the review's finding Z7, not checked again), so it would be set to `most`, with the allocator
deciding how many forks run a file. Whether that fits is for the vitest-project session to say.

## 8. Open in this draft

- **The names** `follows`, `width` and `held`.
- **A helper in `node/drover.mjs`** and in the Python module, for a tool that would rather call
  a function than read lines. Not in this draft; vitest-project could say whether it wants one.
- **Whether a process may ask for less** than its width for a while (a `want`). Left out: the
  lanes it does not hold come back when they are wanted, which is what a ninja build has.

## 9. vitest-project's answer (2026-12-04, night)

The vitest-project session answered the six questions the same night, from its own source (vitest
4.1.7; it built nothing against the draft). Its account, with what this session then read in
its checkout marked **checked**; the rest is its word.

- **A. The allocator fits.** `Allocator` has `readonly slots` and a private `heldTotal` that
  changes in three places (**checked**, `src/testing/jobs/server.ts:47-149`). By its account
  nothing revokes a grant, so a narrower number of slots takes effect as files and pool tasks
  end, which is rule 4; one hook gives a `held` line on every change. It would set `Z80JS_JOBS`
  to `most` and start the slots at `DROVER_WIDTH`. Its usage report and its postmortem record
  assume a fixed number and would record the width over time.
- **B. The lines get through for `test.job.json`.** `args-entry.mjs` starts the tool with
  standard input and standard error inherited, and standard output inherited unless
  `Z80JS_REPORT_OUT` is set (**checked**, line 107); `test.job.json` does not set it, and
  bench, flake-batch, in-tier, mutate, perf and profile do (**checked**). vitest touches
  standard input only under `stdin.isTTY && ctx.config.watch` (**checked**,
  `cli-api.C6CiCDM3.js:14528`). Its broker lives in vitest's main process. flake-batch, in-tier
  and mutate start vitest themselves and would keep their first width.
- **C. `maxWorkers` would be `most`,** the allocator deciding. `maxWorkers: jobs()` today
  (**checked**, `vitest.config.ts:69`); each fork takes its file's slot in the setup file and
  waits there (**checked**, `src/testing/vitest-setup.ts:33-34`). A parked fork costs a node
  process and its start, which is CPU outside any slot; it believes tens of MB each, not
  measured. At width 1 that is up to seven parked forks.
- **D. `least` and a long file fit.** In its slow tier a narrowing can take minutes (serial
  gates, a 200 s fuzz file); its phases 406 and 407 are to shorten those.
- **E. It wants a helper in `node/drover.mjs`:** something like
  `follow({ width: (n) => void })` returning `{ held(n) }`, which keeps the framing, the first
  `held` and the answer to each `width` in the module, reads standard input without keeping
  the process alive, and never closes it.
- **F. Three notes.** Whether "at once" in rule 2 has a bound; that its `held` counts slots
  granted, not workers busy; and that the names read well, none to change.
- **Its pin:** `spec-0.8.0` (**checked**: `git describe` in its `modules/Warden`).

## 10. What the answer changes in the draft (the session's, proposed)

- **Rule 2, "at once":** as soon as the process reads the line. There is no bound: a process
  that is slow to answer a narrower width keeps the lanes meanwhile, as one whose work is long
  does, and nothing is ended for it.
- **`held`** is the lanes the process has given to its work, from the moment it gives them,
  whether or not that work has begun to use a processor. So a process never holds less than it
  says.
- **A helper `follow()` in `node/drover.mjs`** is part of what is built, with the rules of
  section 3 inside it; `node/` then speaks 0.9 for this and stays at 0.3 for `serve`.
- **Known and not helped:** the start of a parked fork is CPU that no lane counts (the review's
  A5 and Z7).

## 11. As built (2026-12-04, night)

- **Where:** the checker (`jobfile.py`, `follows`); Drover (`run.py`, the class `Follower`,
  `_tell`, `_on_held`); `node/drover.mjs`, `follow()`; the spec's text, job-file.md section 6c.
  With the release, `SPEC` is 0.9 and `VERSION` 0.9.0 in both packages.
- **Warden did not change.** The process is offered as one unit of `least` lanes and its other
  lanes as tokens, which `dispatch.py` already shares. The tests ran it under a Warden of this
  checkout's unchanged code, which is what runs on the machine, so no restart is needed for
  it. Since `dispatch.py` did not change, no scenario was added to the simulator.
- **One difference from the approved draft: the first width is always `least`.** The draft had
  the process start "at a width from `least` to `most`" as a fixed width does. As built it
  starts at `least` and is told wider at its first `held`, a few hundredths of a second later.
  The reason: a unit's lanes are one grant of Warden's that cannot be made smaller, so a
  process that started at 8 could never go below 8; with the unit at `least` every other lane
  is a token that can come back. It follows that a process that never speaks keeps `least`,
  not a width chosen from the range.
- **One `width` line is unanswered at a time.** Drover sends the next only when the last is
  answered, which is what makes a `held` line that names the width told last an answer to it.
- **A malformed `held` line is a breach too** (`held` or `width` not a whole number).
- **A process that closes its standard input** is told no further width and keeps what it has.
- **Offers under Warden:** at its first `held` the process is offered every lane up to `most`;
  when it holds less than it was told the offers are withdrawn; when it holds all it was told
  it is offered as many again. When Warden says lanes are wanted, what it was told and does
  not hold is asked back.
- **Tested:** `test_drover.py`, class `Follows` (seven tests, no Warden); `test_warden.py`,
  class `Following` (five tests, under a Warden of the tests' own); `node/test`, three tests,
  one of them a real Node process under `drover run --alone`.
- **Not tried:** a process inside WSL; two processes that follow in one job; a process that
  follows beside a ninja build; vitest-project's own allocator, which is theirs to change. The second
  and third were tried on 2026-12-06: section 12.

## 12. Tried: two that follow in one job, and one beside a ninja build (2026-12-06)

The owner: "Go with following width trials." Seven runs of release 0.9.4's code, each once,
each with its output kept. Three job files, each run alone (`--alone --width 8`) and under a
trial Warden of budget 8 on a pipe of its own, and a fourth added after the first results:

| Case | Processes |
|---|---|
| two greedy | `a` and `b`, each `fixtures/follow.py greedy 12 0.5`, width `[1, 8]` |
| greedy, idle | `a` greedy, `b` idle (never holds more than one lane), each `[1, 8]` |
| idle, greedy | `a` idle, `b` greedy, each `[1, 8]` |
| beside ninja | `build`, a real ninja 1.13.2 on 120 edges of 0.4 to 0.55 s; `tool`, greedy, 14 s, `[1, 6]` |

The stand-ins sleep and use no CPU, so a job of vitest-project's that ran on the machine meanwhile
does not bear on the figures. In every run `a` was started first and spoke first, about a
hundredth of a second before `b`; no run had the other order.

**Nothing failed.** Every run ended with exit code 0 and with no error and no warning; no
process was ended for its width; ninja found its jobserver in both runs.

**The share is the first comer's, and it is never evened:**

- **Two greedy.** `a` is told 2 and then 7; `b` stays at its least width of 1 for the twelve
  seconds, and is told wider only when `a` has ended. Alone and under Warden alike. Under
  Warden `b` is told "may have 0 token(s) out".
- **Idle first, greedy second.** `a` is told 7 and says it holds 1, for the whole run; `b`,
  which would use them, stays at 1. Six lanes are counted in use and used by nobody for
  twelve seconds. Alone and under Warden alike.
- **Greedy first, idle second.** `a` has 7, `b` 1, which is all `b` wants.
- **Beside a ninja build.** The build has every token from its start (6 alone; under Warden 7
  granted with its unit, of which one came back for the tool's own lane) and runs 7 edges
  at once to its end. `tool` stays at 1 for the build's nine seconds and is then told 6.

**Why, by reading the code, not by a test:**

- Alone, `_share` gives each free lane to the taker with the fewest tokens out, but a process
  that follows can take none until it has spoken (`Follower.room`), and a ninja build can
  from its start. Whoever can take first is given every free lane in that one pass.
- Under Warden a process that follows offers every lane up to its `most` at its first `held`
  (`_on_held`), and Warden grants what is free; a ninja build's first tokens are granted
  with its unit.
- Afterwards a token comes back only for a unit that waits for lanes (`_share`'s `short`;
  under Warden, "lanes are wanted"). A process that follows and would take more is not
  such a unit, so it is asked for by nothing.
- Lanes a process was told and does not hold are asked back when lanes are wanted, and
  under Warden its standing offers are withdrawn (`_withdraw_tokens`); the tokens it has
  out stay with it otherwise.

**What it means for a project.** One process that follows in a job, as vitest-project plans, is not
touched by this. A job with two of them, or with one beside a ninja build that runs at the
same time, runs the later comer at its least width for as long as the other lasts: it is
slow, not wrong. A `least` above 1 is the only thing a job file can do about it today.

**Seen in passing:** the trace (`lanes.log`) says "token(s) offered to the build" of a
process that follows too.

**Not tried:** the other order of speaking; three or more; a second job that arrives while
two follow; a process that follows inside WSL; anything with a real tool in place of the
stand-in. No test was written, since nothing was changed.

The files are kept in `%TEMP%\lanes-follow-trial` (a folder for each case with `job.json`,
`run.txt`, the widths each process read, and `logs\lanes.log`); the trial Warden's log is
`%TEMP%\follow-wt.log`. The maker of the job files was in the session's scratchpad.

## 13. An even share between a job's builds (draft, 2026-12-06; proposed, not built)

The owner, on section 12's findings: "Draft an evening". Everything here is the session's
and is proposed. "Build" below means what `run.py` calls one: a ninja build or a process
that follows. Both have a part that is their unit's (ninja's one slot, a follower's `least`)
and tokens above it.

### 13.1 What it is to do

- Two builds of one job that run at the same time and can both use more lanes end up within
  one lane of each other, whoever came first.
- A build that can use no more gives what it does not use to one of the same job that can.
- Nothing changes for a job with one build, for the job's own units (which still come
  first), or between jobs.

### 13.2 Where: in Drover only (recommended)

Inside a job the order is the job's own, and Drover already keeps it: units first
(`_own_units_first`, `owed`), and a build kept to its level (`_settle`). The evening is the
same kind of thing, so it is Drover's:

- **Alone,** in `_share`: free lanes already go to the build with the fewest tokens. New:
  when no lane is free, a build that is hungry (13.3), and a build of the job that has more
  than it, the larger is asked for one token (13.4).
- **Under Warden,** the same asking. The token that comes back is said `done` to Warden as
  today, and the hungry build's offer stands, so Warden grants it by its own order. If
  another job is ahead in that order the lane goes there: that is Warden's order, and right.
- **Warden does not change:** no change in `dispatch.py`, no scenario in the simulator, no
  restart, no new message. Its `level` for a build is the job's share less what the rest of
  the job holds, so it rises for the smaller build as the larger one gives back.

The other way, in Warden: `_tokens` gives each build of a job a level that is an even part.
Against it: Warden would have to know which build is hungry, which only Drover sees (a
`held` line, ninja's status lines); a run alone needs Drover's code anyway; and it costs a
change of `dispatch.py`, a scenario and a restart.

### 13.3 Which build is hungry, and which can use no more

By what Drover already reads:

| | Hungry | Can use no more |
|---|---|---|
| A process that follows | it has spoken, holds every lane it was told, and is below its `most` | it holds less than it was told (`unused`) |
| A ninja build | every token out is in use by its last status line | a token was passed over (`_passed_over`) |

A build is asked for nothing on behalf of one that is not hungry.

### 13.4 The rule

Counted in whole lanes: the unit's part and the tokens together.

1. **What is not used goes first.** While a build of the job is hungry and no lane is free
   for it, each other build of the job gives back what it can use no more of. Today that
   happens only when a unit waits or Warden says lanes are wanted.
2. **Then the larger gives.** While a build is hungry, no lane is free for it, and the
   job's largest build has two lanes or more above it, the largest is asked for one token.
   When it has come back, the rule is looked at again.
3. **The larger does not take it back.** A build that has two lanes or more above a hungry
   one is offered no token, and under Warden makes no offer.
4. **A difference of one is left.** So two builds do not pass a lane to and fro.
5. **"No lane is free"** is said after the hungry build has gone without for `QUIET`
   (0.5 s), so that a lane on its way is not taken from a sibling instead.

What it would have done in section 12's runs: two greedy of `[1, 8]` at width 8 go from 7
and 1 to 4 and 4, one token for each time `a` lets one go (its lag, 0.5 s in the trial);
the idle one of the third case gives its six unused lanes at once; the build's tokens come
to the tool as its edges end, down to 4 and 4.

### 13.5 What it costs, and what it does not do

- **A token moves only as fast as its holder lets go:** a process that follows at its own
  word, ninja at an edge's end. A build in one long edge gives nothing meanwhile. So two
  builds that start together are uneven for the first seconds, as now, and then even out.
- **A ninja build still has every first token.** It is put before ninja starts (release
  0.9.3) and is not held back for a sibling that has not yet spoken.
- **Even is not best.** A build near its end, or one whose work is worth less, has the same
  part. Nothing here weighs builds.
- **It can lose the job a lane under Warden,** when the job is above its share and a lane
  given back goes to another job. It would have been asked for anyway.
- **Not covered:** a build and a process with slots (units), which stay "units first".

### 13.6 What would be built, and how it is shown

- `python/drover/run.py` only: `_share` for a run alone, `_own_units_first` and `_on_held`
  and `_build_line` for a run under Warden; the trace says "to `<name>`" in place of "to the
  build".
- Tests, each shown to fail on the code before, on a copy: in `Follows` and `Following`,
  two greedy that end within one lane of each other; an idle one first that gives its
  unused lanes; a follower beside the fake build. Then section 12's seven runs again.
- No field is new. The spec gets a sentence in job-file.md section 6c and a row in "What
  works"; a project sees the change, so it goes out in a release, which the owner names.

### 13.7 What was open in this draft, and the owner's answers (2026-12-06)

1. Where: Drover only, or Warden's levels. The owner: "Drover only".
2. What is evened: whole lanes, or tokens alone, which leaves a `[4, 8]` three lanes above
   a `[1, 8]`. The owner: "Whole lanes".
3. Whether a ninja build takes part as an equal, or keeps what it has while it runs, with
   only the unused lanes of rule 1 moving. The owner: "As an equal".
4. The figures: a difference of two, one token at a time, `QUIET` as the wait. All three
   are the session's guesses. The owner: "They stand".

With these the draft is as the owner chose it. The owner then: "Build it". Section 14 is
what was built.

## 14. The evening as built (2026-12-06; in the working tree, in no release)

- **Where:** `python/drover/run.py` only: `_even`, with `_hungry`, `_idle_lanes`,
  `_lanes_of` and `_home`; `_share` for a run alone; `_own_units_first`, `_settle`,
  `_on_held` and `_build_line` for a run under Warden; the constant `EVEN_GAP`. Warden did
  not change, and needs no restart.
- **As the draft has it:** rules 2 to 5 of section 13.4; whole lanes; a ninja build as an
  equal; the three figures.

**Where what was built differs from the draft, all of it the session's** (the owner,
2026-12-06, on these and on the wording of job-file.md section 6c: "All nine stand"):

1. **One unused lane is left with its build** (rule 1). A process that follows at one lane
   of one, and a ninja build in one long edge, cannot be told from a build that would use
   more: both hold all they have. Given a lane, each shows it does not use it. If that lane
   were then taken back for a sibling, the build would look hungry again, be given it again,
   and the lane would go to and fro for ever. So each build keeps one lane above what it
   uses, which is also how it can show that it has work again. The cost is one lane counted
   and not used for each such build, in place of the six of section 12.
2. **A free lane goes first to a build that has not shown it can use no more,** where a job
   has two builds or more. With one build it goes as it always did.
3. **A lane that came back for a hungry build starts the half second anew** for every
   hungry build (`t_even`), so that the larger build is not asked for a second lane while
   the first is on its way. The draft's "when it has come back, the rule is looked at
   again" would have asked at once under Warden, where the grant takes a round trip.
4. **Under Warden a hungry process that follows keeps one offer standing.** It makes its
   offers when it speaks, and its offers are withdrawn while it is the larger; without
   this it would be granted nothing afterwards.
5. **A run alone now looks at its builds every half second** when it has two or more
   (`_next_deadline`); it looked every second, and the first lane moved a second late.
6. **A run alone dates a ninja build's tokens** (`Jobserver.tokens`), as a run under Warden
   did, to tell which were passed over.
7. **The trace was not changed.** It still says "to the build" of a process that follows:
   two tests read those words.

**What "hungry" is, as built.** A process that follows: it has spoken, no width is
unanswered, nothing is wanted back of it, it holds what it was told or more, and it is below
its `most`. A ninja build: it has said it found the jobserver, and by its last status line,
which counts the ended edge as running, every token out was held; a token put since that
line does not count until the next.

**How fast.** One lane for each half second and the holder's letting go. In the runs below,
7 and 1 came to 4 and 4 in 3 s under Warden and 4.5 s alone, before the fifth point above
was built, with a holder that lets go after 0.5 s.

**Tests,** each shown to fail on a copy of the code before, with the new tests and the
fixture copied over, and to pass on the new code: in `test_drover.Follows`, two greedy that
come to four and four; an idle one first that gives its lanes but one; a process beside
the fake build that comes to three of six. In `test_warden.Following`, the first two
under a Warden of the tests' own. `fixtures/follow.py` has a fourth argument, a delay
before it first speaks, so that a test can say who speaks first.

**The trial's cases again,** on the new code, each once, output kept beside the first runs
(`run2.txt`, `logs2`):

| Case | Alone | Under the trial Warden |
|---|---|---|
| two greedy | 7 and 1 to 4 and 4 | the same |
| idle first, greedy second | the idle one to 2, the greedy one to 6 | the same |
| greedy and idle, the idle one speaking first | not run again | the idle one to 2, the greedy one to 6 |
| beside a real ninja | build and tool to 4 and 4 by 2.1 s; the build then took 14.7 s, not 9.4 | the same, 14.8 s |

**Not tried, and not covered by a test:** three builds or more; two ninja builds in one
job; a second job arriving while two are evened; a ninja build in one long edge beside a
process that follows (the first point's case for ninja is by reasoning only); a real tool
in place of the stand-in; inside WSL. All but the real tool were tried the same day:
section 15.

## 15. The cases not tried, tried (2026-12-06, on the commit `3fd390f`)

The owner: "Let's cover the cases of the evening that were not tried thus far." Eleven
runs, each once, each with its output kept: five cases alone (`--alone --width 8`) and the
same five under a trial Warden of budget 8, and one case of two jobs under it. Stand-ins
that sleep, a real ninja 1.13.2, and Ubuntu's `python3` inside WSL. Every run ended with
exit code 0, no error and no warning. Jobs of vitest-project and wsl-project were on the machine
meanwhile.

| Case | Alone | Under the trial Warden |
|---|---|---|
| Three greedy, `[1, 8]` each | 6, 1, 1 to 3, 3, 2 in 3.1 s | the same |
| Two ninja builds of 100 edges | 4 and 4 from the start | 7 and 1 to 4 and 4 in 3.7 s |
| A build of one edge of 10 s, and a greedy process | the build keeps 4 lanes and uses 1; the process has 4 | the same |
| A build of one edge of 12 s and 30 short ones, and a greedy process | 4 and 4, then 3 and 5 once the short edges are over; the build then uses 1 of its 3 | the same |
| Two greedy inside WSL | 7 and 1 to 4 and 4 | the same, with one lane taken back once (below) |
| Two greedy, and a second job of eight units of 2 s that arrives at 6 s | | 4 and 4; both told 1 when the job arrives; 2 or 3 and 1 or 2 beside it; 4 and 4 again 0.8 s after it ends |

**What works:** three builds; two ninja builds; a process inside WSL, where the lines pass
through `wsl.exe` both ways; the share stays within one lane while another job has its
share, and evens again after.

**Found, the session's own defect:**

- **Under Warden the larger build can take its lane back once at the last step.** In the
  WSL run `a` came down to 4 for `b` at 3, was told 5 again, came down again, and only then
  was `b` told 4: 0.8 s lost. Seen in one of the six runs so far with two or three
  processes that follow under Warden, section 14's three among them. By reading: when the difference falls to one the larger is no
  longer held back (`capped` needs two lanes), it holds all it has, so it makes an offer;
  that offer and the `done` of its token reach Warden together, and in that pass Warden
  still has the smaller build's old level, so only the larger's offer can be granted. A
  run alone gives a free lane to the smaller build itself and does not have this. The
  mending is in `run.py`: a build makes no offer while a build of its job that has fewer
  lanes goes without (`_yields`, which the three places that make a token offer ask).
  **Mended the same day** (the owner: "Mend it"). Its test,
  `test_warden.Following.test_the_larger_makes_no_offer_while_the_smaller_goes_without`,
  watches the offers Drover makes: whether Warden granted the lane back was a race, that
  the offer was made is not. On a copy of the code before it fails (the larger, at two
  lanes, offered while the smaller went without at one), and on the mended code it passes.
  With the larger silent, the smaller is granted its lane at Warden's next pass, as in
  every earlier step of an evening.

**Found, as designed, and worth knowing:**

- **A ninja build in a long edge keeps lanes it does not use.** Drover learns what ninja
  passes over from its status lines, and a build in one long edge prints none. The build
  that only ever ran its one edge kept three tokens lying in the semaphore for ten seconds;
  the one whose short edges were over kept two, one by the rule that leaves a lane and one
  because its last status line still counted the edge that had ended. Under Warden Drover
  can look into the semaphore of a build that has been quiet (`_settle`, when lanes are
  wanted); the evening does not use that.

**Found in Warden, there before the evening, by these runs and by reading
`dispatch.py`; nothing was changed:**

- **A job with two builds falls below its share when another job arrives.** Each build's
  level is the job's share less what the rest of the job holds, the other build's tokens
  among it. With two builds at 4 and 4 and a share of 4, both were told 0, the job fell to
  2 lanes, and it had 3 to 5 again only over the next seconds.
- **A lane freed for a sibling is granted a pass late.** Warden tells a build's level after
  the grants of a pass (`dispatch`: the steps, then `_tokens`), so the smaller build's
  offer is ready only at the next message. Seen as 0.05 to 0.27 s between "token back" and
  the wider width in the runs with a ninja build.

**Held, not run:** the real tool, two Node.js processes on `follow()` whose threads each
burn a processor, eight at once for some ten seconds. It uses CPU that the machine's Warden
does not count, and jobs of two projects were running; whether to run it beside them is
the owner's to say.

The files are kept in `%TEMP%\lanes-even-trial`; the trial Warden's log is
`%TEMP%\even-wt.log`.
