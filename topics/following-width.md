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

## 14. The evening as built (2026-12-06; released in 0.9.5)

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

**Held, not run** then, and run later (section 16): the real tool, two Node.js processes
on `follow()` whose threads each burn a processor, eight at once for some ten seconds. It
uses CPU that the machine's Warden does not count, and jobs of two projects were running;
whether to run it beside them is the owner's to say.

The files are kept in `%TEMP%\lanes-even-trial`; the trial Warden's log is
`%TEMP%\even-wt.log`.

## 16. The real tool, run (2026-12-06, on release 0.9.5): the share comes late or not at all

The owner: "Real-tool trial", then "Keep waiting", then "Run the trial. Quiet machine is
not gonna happen today I'm afraid." So it ran **beside the projects' jobs**: the machine's
Warden had two jobs on all 12 lanes (vitest-project's and wsl-project's) and the processors were at
100 %. Each run once, its output kept. Nothing was built or changed.

**The tool** (`tool.mjs` in each folder): a pool of worker threads, each burning a
processor for 0.4 s, 60 such chunks a process, as wide as `follow()` says. When a worker
ends it says `held` one lower, starts the next and says `held` one higher: two lines, a
few milliseconds apart on a quiet machine, up to 0.1 s apart in these runs. Two such
processes `a` and `b`, each `"width": [1, 6]`, in one job of width 8.

| Run | What the widths did | Ended |
|---|---|---|
| Alone (`--alone --width 8`) | `a` first: 6 and 2. `b` had 3 at 2.6 s and 4 at 4.2 s, `a` then 4. On the way `a` was told 5 and 6 again at once, twice | `a` 11.9 s, `b` 14.4 s |
| Under a trial Warden, budget 8 | `b` first: 6 and 2. `a` had 3 at 3.6 s **and no more until `b` had ended** at 10.3 s. `b` was told 4 three times and 5 again within 0.07 s each time, with no lane given | `b` 11.1 s, `a` 16.5 s |

Both jobs passed, and no process held more than it was told. The trial Warden was stopped;
no process and no pipe of it was left.

**Why, from Drover's trace** (`logs\lanes.log` of the Warden run) **and the code:**

- `a holds 2 of 3` comes 25 times in the run, each followed by `a holds 3 of 3`: the dip
  of one lane each time a worker ends.
- A dip ends the smaller build's going without: `_hungry` wants `held >= told`, so
  `_even` sets `hungry` to nothing and the half second begins anew at the next line. With
  three workers of 0.4 s each the dips come more often than every half second, so the
  build is seldom found to go without at all.
- A dip takes back what was asked of the larger. `even` is set anew in every pass; the
  larger had answered its narrower width with what it still held (`b holds 5 of 4`,
  which clears `pending` and frees nothing until a worker of its own ends), so
  `reclaim(0)` was free to tell it its old width again. In the trace: `b is told a width
  of 4` at 4.86, `a holds 2 of 3` at 4.93, `b is told a width of 5` at 4.93.
- Under Warden a dip also withdraws the smaller build's offer (`_on_held`, "a lane lies
  unused").
- The stand-in of the tests and of sections 12 to 15 (`follow.py`) holds what it is told
  and never dips, which is why none of them showed it.

**What is not known:** how much of this a quiet machine takes away. The dips are shorter
there, but each one still ends the going without and still takes the asking back, so the
session expects the same in kind; that is its inference, not a run.

**What could mend it, none chosen or built:**

1. In Drover: a build still goes without through a dip shorter than some time, and what
   was asked of the larger stands until the lane has come back or the smaller has ended
   or truly has a lane it does not use.
2. In `follow()` of `node/drover.mjs`: a lower `held` is said only if it still holds at
   the end of the turn, so a pool that refills at once says nothing. It helps Node.js
   tools only, and only those that refill in the same turn.
3. In the spec's text only: a tool says `held` after it has refilled. It leaves every
   tool to get it right.

## 17. The dips mended in Drover (2026-12-06; released in 0.9.6)

The owner: "Mend in Drover" (the first of the three ways above). In `run.py` only; Warden,
the simulator and `node/drover.mjs` are unchanged.

- **A dip is not the end of going without.** A process that follows, went without, and
  now holds less than it was told still goes without for `DIP` seconds, 0.25 (`_dips`,
  from `_even`). Its half second does not begin anew, and since `even` is set from who
  goes without, what was asked of the larger build stands through the dip.
- **A dip is not an unused lane.** `_idle_lanes` gives 0 for a process that goes without,
  so no lane is asked of it for a sibling because two of its workers ended together, and
  alone a free lane still goes to it.
- **Under Warden its offers stand through a dip** (`_on_held`). A dip that lasts longer
  than `DIP` ends the going without, and the offers are then withdrawn
  (`_own_units_first`), as they were at once before.
- **A job with one build is as before:** nothing there goes without, so a dip withdraws
  its offers as it did.

**The tests:** `follow.py` has a mode `pool`, which says one lane fewer every 0.15 s and
one more again 0.03 s later. `test_two_whose_held_dips_come_to_an_even_share`, in
`test_drover.Follows` (eight lanes) and in `test_warden.Following` (four): the two come to
an even share and the larger is never told a wider width again. On a copy of the code
before, with the new tests and fixture laid over, both fail by their assertions (`7 != 4`
and `3 != 2`: the two stayed as they began); on the mend both pass.

**The session's choices** (the owner, 2026-12-06: "They stand"):

1. The figure, 0.25 s: half of the half second, and more than twice the longest dip the
   trial showed on a loaded machine (0.1 s).
2. A dip has no depth: a process that for a moment holds nothing still goes without.
3. One mechanism for both faults: the asking stands because the going without stands,
   not by a rule of its own. A dip longer than 0.25 s still takes the asking back.
4. A build that goes without is counted as having no unused lane at all (the second
   bullet), which the trial did not show to be needed; it is there because with the dips
   forgiven two builds at an even share would otherwise each be asked for a lane whenever
   the other's workers ended two at a time.
5. The spec's text is unchanged. It says "uses every lane it has and goes without for half
   a second" and does not say that a short dip is forgiven.

**The real tool on the mend** (the owner: "Run it now"; the same two runs, once each,
beside vitest-project's job on 11 of the machine's 12 lanes, the processors at 100 %):

| Run | Release 0.9.5 (section 16) | The mend |
|---|---|---|
| Alone: even at 4 and 4 | after 4.2 s, the larger raised again twice on the way | after 1.5 s, no width raised again |
| Alone: the job's wall time | 14.5 s | 12.9 s |
| Under a trial Warden: even at 4 and 4 | never (5 and 3 until the first ended) | after 2.7 s, no width raised again |
| Under a trial Warden: the job's wall time | 16.5 s | 12.0 s |

Both jobs passed; the trial Warden was stopped and nothing of it was left. The outputs of
the first runs are kept in each folder's `run-0.9.5`. Still not run on a quiet machine.

## 18. A lone process that follows, narrowed once, stayed narrow (2026-12-06; mended in 0.9.6)

**Found by vitest-project** (its phase 405, its account; `docs/lanes-vitest-proposal.md` there, not
read here). Its vitest follows with `"width": [1, 8]`, alone in a job with some 2,600
units of Droverish suites, under the machine's Warden of release 0.9.5:

- at 87 s, while units of the job waited for lanes, vitest was told a width of 1;
- it then held 1 of 1 with work waiting, its count never changed, and it said nothing
  more;
- no lane was offered to it until it ended at 2,401 s, the last 80 s of them with 11 of
  the 12 lanes free.

**Checked here** by reading `run.py` and by a test, not by vitest-project's run. Under Warden a
process that follows makes its offers when it speaks (`_on_held`). While units of the job
wait, its offers are withdrawn and it is asked for its tokens (`_own_units_first`). The
offer that `_own_units_first` keeps standing was made only for a build that goes without
beside another (`hungry`, which `_even` sets with two builds or more). So a lone process
that held all of its narrowed width had no offer and no occasion to make one. A run
alone has no such fault: `_share` gives every free lane in every pass.

**The mend** (the owner: "Mend it first, then 0.9.6"): `_own_units_first` keeps one offer
standing for any process that follows which uses all it has and could be given more
(`_hungry`), lone or not, when no unit of the job waits. Granted one lane, the process
speaks, and `_on_held` offers as many again, as before.

**The test:** `test_narrowed_for_units_of_its_own_job_it_widens_again_when_they_are_done`
in `test_warden.Following`: four lanes, a process that follows, a unit of one second and
three units after it. On a copy of the code before, the widths are `[1, 2, 3, 1]` and the
test fails (`1 != 4`); on the mend it ends at 4.

**The session's choices** (the owner, 2026-12-06: "They stand"):

1. The mend is the first of the two vitest-project put (Drover offers); the other was to let a
   process repeat an unchanged `held`. The spec's lines are unchanged by it.
2. One lane is offered, not as many as are free: the process's answer brings the rest.
3. No waiting time before the offer: it is made in the first pass in which no unit of the
   job waits. A pass comes at least every half second under Warden.
4. It is not limited to a lone process: a build beside another that is not yet counted
   as going without is covered by the same line, and yields as before.

**vitest-project's run on the mend** (its account, 2026-12-06, pinned at `spec-0.9.6`): green,
2,598 units in 960 s. vitest was narrowed to 1 at 193 s and stayed there until it ended
at 925 s, because units of its own job waited for lanes the whole time (the last ended at
958 s). So the case the mend covers, a full process with no unit of its job waiting, did
not arise there: the mend is shown by the test here and not by a project's run.

## 19. A ninja build in long edges gives what it passed over (2026-12-06; released in 0.9.7)

The owner: "Ninja's idle lanes". Section 15 found that a ninja build in one long edge
keeps lanes it does not use: Drover learns what ninja passes over from its status lines,
and such a build prints none. Its sibling was given one lane at a time while the build
had two more, and stopped at an even share with the build's tokens lying unused.

**What was built,** in `run.py` only:

- **The look** (`_look`, from `_even`). When a build of the job goes without, a ninja
  build of that job that has printed no status line for half a second (`QUIET`) has its
  semaphore looked into: every token there is taken
  and put back, and those that were not put since ninja last looked are counted as
  passed over (`lying`). They are then given as any unused lane is, but for one that
  the build keeps (rule 1 of section 13). Under Warden the build's standing offers are
  withdrawn, since a token granted now would lie there too.
- **Before the build's first status line** ninja's last look was at its start. So a token
  put before the build's process was made is dated -1, and one put after it 0; only the
  first kind can be counted as passed over while no line has come. The two places that
  compared the date with the lines read take -1 as 0, so nothing else changes.
- **A status line ends it:** `lying` is 0 again, and the lines say what is passed over,
  as before. A run alone now also notes when each line came (`t_line`), which only a
  run under Warden did.
- Warden's own look (`_settle`, when lanes are wanted) is unchanged, and still waits for
  a first status line.

**The tests:** `test_a_build_in_one_long_edge_gives_the_tokens_it_passed_over` in
`test_drover.Follows` and in `test_warden.Following`, eight lanes each: a build of one
edge of four seconds (the fake ninja, in its new kind `late`) beside a process that
follows. On a copy of the code before, the process comes to four lanes and both fail
(`4 != 6`); on the change it comes to six and the build keeps two.

**What the real ninja showed, and the session's first version got wrong.** The first
version looked only into a build that had said it found the jobserver. The tests passed
on the fake ninja, which says so at its start. The real ninja 1.13.2, in the trial's
build of one edge of ten seconds, was not looked into at all: its line `ninja: Jobserver
mode detected` is in the build's log, but reached Drover only with the first status
line, ten seconds on. That is inferred from the effect: with that one condition taken
out, the same run gave five tokens at 0.55 s. So the condition is gone, and the fake
ninja has a kind `late` that says the line only with its first status line, which the
two tests use.

**A second fault of the first version, also shown by the real ninja.** The trial's other
build has thirty short edges and one of twelve seconds. When the short ones were over,
the look gave the tool the tokens that lay there, and the tool had six lanes. But the
build's last status line (`30 of 31 edges, 2 were running`) counts the edge that ended as
running, so by its lines the build still used every token it had, and `_hungry` took it
to go without. The tool was then asked for a lane for it: alone the lane went to and fro
(6, 5, 6, 5 every 0.8 s), and under the trial Warden the tool came down to three with
three lanes free until the build ended, which is worse than release 0.9.6 did (five).
The fault in `_hungry` was there before; the look made it bite, because before it the
build was never the smaller one.

**Its mend:** for a ninja build whose last status line is older than half a second,
`_hungry` asks the semaphore and not the line: the build goes without only if no token
lies there (`_lies`, a look not older than `DIP`, which `_look` uses too). Two more
tests, `test_a_build_whose_short_edges_are_over_is_not_taken_to_want_more`, in both
classes, on the fake ninja with a first edge that is long (its new last argument). On
the code before the tool never has six lanes; on the first version of the look it has
`[6, 5, 6, 5, 6]` alone and `[6, 5, 4]` under Warden; on the mend it has six and stays.

**The real ninja, before and after** (ninja 1.13.2 beside the stand-in that follows,
eight lanes, each case run once alone and once under a trial Warden; the machine's
Warden had no job and the load was low; the first runs' outputs are in each folder's
`run-before`):

| Case | Release 0.9.6 | Now |
|---|---|---|
| One edge of 10 s, alone | the tool at 4 lanes after 1.6 s, the build's 3 tokens lying | the tool at 6 after 0.5 s |
| One edge of 10 s, under Warden | the tool at 5 after about 4 s | the tool at 6 after 0.8 s |
| 30 short edges and one of 12 s, alone | the tool at 5 from 4 s on | the tool at 6 from 4.5 s on, and it stays |
| The same under Warden | the tool at 5 from 4.2 s on | the tool at 6 from 4.9 s on, and it stays |

In each the build keeps two lanes and uses one. All jobs passed; the trial Warden was
stopped and nothing of it was left.

**The session's choices; the owner on 2026-12-07: "I approve the 8 choices."**

1. The look is made only when a build of the job goes without, in every pass while it
   does, and not otherwise: nothing is taken from a build that has no sibling in need.
   A look is at most a quarter of a second old (`DIP`, the figure reused).
2. The same half second as elsewhere, counted from the last status line, or from the
   making of the process if there was none.
3. A build is looked into whether or not it has said it found the jobserver (above). So
   a ninja that takes no token at all, one older than 1.13, has its tokens given to the
   sibling too, which is right. And a build that first brings its manifest up to date
   for more than half a second (CMake's "Re-running CMake") loses its first tokens but
   for one to a sibling that goes without, and has them again only by the even share,
   one at a time, once its edges run.
4. One lane is left with the build, as for every unused lane. A build in one long edge
   so keeps two lanes and uses one.
5. Tokens put since ninja's last look are never counted, so a build given tokens in the
   middle of a long edge keeps them until its next status line.
6. Warden's look when lanes are wanted was left as it is, though the same reasoning
   would let it act before a build's first status line.
7. A ninja build that has been quiet for half a second goes without only if no token at
   all lies in its semaphore (the mend above). Given one token in the middle of long
   edges, it is asked for no more until an edge ends.
8. The fake ninja has a new kind `late` and a new last argument for a long first edge.

**Not tried:** nothing that was listed here. Two ninja builds of which one is in long
edges, and a real CMake build that brings its manifest up to date first (choice 3's
cost, measured), were tried on 2026-12-07, below.

**Its risk:** in the instant of a look the semaphore is empty. A ninja whose edge ends
just then finds no token and starts less than it could, until its next edge ends. Such
a build is not in a long edge, and its status line would have come within the half
second; the existing look under Warden has the same window.

### Two ninja builds, one of them in long edges (tried on 2026-12-07)

The owner: "Try two ninja builds in the scenario you have not tried." Two real ninja
builds (1.13.2) in one job of eight lanes: `many` is 150 edges of 0.4 to 0.55 s; `slow`
is one edge of 12 s (case "long"), or 30 such short edges and one of 14 s (case
"mixed"). Each case alone (`--alone --width 8`) and under a trial Warden of budget 8,
on a copy of release 0.9.6 and on the working tree: eight runs, each once, all passed.
The machine's Warden had no job before and after, and the load read before each run
was 7 to 22 %. The figures are the edges' own notes of their start and end.

| Case | Release 0.9.6 | The working tree |
|---|---|---|
| long, alone | `many` runs 4 at once until `slow` ends at 12 s; done at 16.0 s | 6 at once from 1.0 s; done at 13.2 s |
| long, under the trial Warden | 1, then one more each 1.5 s to 4 at 4.8 s, and 4 until 12 s; done at 17.3 s | 6 at once from 1.5 s; done at 13.9 s |
| mixed, alone | 4 at once, 5 from 5.4 s (when `slow`'s short edges are over) until 14 s; done at 15.9 s | 5 from 5.4 s and 6 from 6.0 s; done at 14.9 s |
| mixed, under the trial Warden | 5 at once from 3.6 s until 14 s; done at 16.8 s | 5 from 3.6 s and 6 from 4.6 s; done at 15.5 s |

- **In every case `slow` in its long edge is left two lanes and `many` has six,** and
  it stays so until the long edge ends: no lane went to and fro (the trace has one
  move in each direction and no more).
- **Alone, the look came at 1.03 s, not at 0.5 s.** Both builds start with four lanes,
  and `many` counts as going without only after its own first status line (0.4 s) and
  the half second after. The two tokens `slow` passed over went in one step.
- **Under the trial Warden five tokens came back in one step at 1.46 s** (the first
  comer was granted seven with its unit and had given one), where release 0.9.6 gave
  one each 1.5 s and stopped at an even four.
- **Seen and not of this change:** under Warden the build that comes first is granted
  every lane with its unit, and the second starts with none. In case "mixed" `slow` ran
  7 and 6 edges at once for its first three seconds while `many` had 1 to 3: the even
  share takes a lane each 1.5 s or so from a build that uses all it has. That is
  release 0.9.5's rule 2 as built, and Warden's first grant.
- **The reader's flaw:** in a half second in which no edge of a build starts or ends,
  the row for that build repeats the half second before. `slow`'s row in "mixed, alone"
  says 3 during its long edge; it ran one. `many`'s rows have an edge in every half
  second.

The cases are in `%TEMP%\lanes-even-trial\two-ninja-long-*` and `two-ninja-mixed-*`
(each with `run-before.txt`, `run-now.txt`, `read-*.txt` and `logs-*`); the trial
Warden's log is `%TEMP%\even-wt5.log`. It was stopped, and no process and no pipe of
the trial was left.

### A real CMake build (tried on 2026-12-07)

The owner: "Please try with real cmake now please." A project that CMake 4.3.1 made for
Ninja 1.13.2 and MSVC (`cl`, Debug, `-Zi`): 120 C files in a static library and a
program, 124 edges, in `%TEMP%\lanes-even-trial\cmake-src`. Beside it in one job of
eight lanes the stand-in that follows (`follow.py greedy`, 18 s). Two cases: "regen",
where `CMakeLists.txt` is newer than the build's files, so ninja runs CMake again
before anything else, and configuring sleeps 3 s; and "plain", where it does not. Each
alone and under a trial Warden of budget 8, on a copy of release 0.9.6 and on the
working tree: eight runs, each once, all passed. Each run had a build folder made anew.

| Case | Release 0.9.6 | The working tree |
|---|---|---|
| regen, alone | tool at 2, 3, 4 lanes at 0.6, 1.1, 1.6 s; the build has 4 edges at once from 3.7 s, when CMake is done; build done at 12.0 s | tool at 6 at 0.6 s; the build has 2 edges at 3.7 s, 3 at 5.0 s, 4 at 6.0 s; build done at 13.0 s |
| regen, under the trial Warden | tool at 4 at 2.4 s; the build has 4 edges at once from 3.8 s; build done at 13.4 s | tool at 6 at 0.8 s; the build has 2 edges at 3.8 s, 3 at 5.2 s, 4 at 6.5 s; build done at 15.5 s |
| plain, alone | an even 4 and 4 from 1.8 s; build done at 8.7 s | the same, to the tenth of a second in the tool's widths; build done at 9.3 s |
| plain, under the trial Warden | an even 4 and 4 from 3.0 s; build done at 10.9 s | an even 4 and 4 from 2.7 s; build done at 8.7 s |

- **Choice 3's cost, measured: the build comes to its even four lanes 2.2 s (alone)
  and 2.7 s (under the trial Warden) after CMake is done,** where release 0.9.6 had
  them at once. It starts with two lanes, as choice 4 leaves it, and is given one
  more each second or so (rule 2's pace). The build ended 1.0 s and 2.1 s later. One
  run each; the two "plain" cases, which the look does not touch, differ by 0.6 s
  and 2.2 s between the two codes, so a second is within what one run shows.
- **What it buys:** while CMake runs, the tool has six lanes where it had four, for
  the three seconds from 0.6 s.
- **The look came at 0.56 s,** counted from ninja's status line for the pass before
  (`[0/1] Re-running CMake...`, at 0.04 s), which is one edge. The real ninja said it
  had found the jobserver only after that pass, as C27 has it, and was looked into
  all the same, which is choice 3.
- **A build that CMake made and that has nothing to bring up to date is not touched:**
  the trace of "plain" has the same moves on both codes.
- **An `mspdbsrv` was seen after the last three runs under the trial Warden** and after
  none of the runs alone. It was made at 14:34:07, two seconds after wsl-project's
  `a4-win` began under the machine's Warden (J-134, 14:34:05), and was gone when that
  job was over. Taken to be that job's; not shown. CMake's own trial compiles, when a
  build folder is made, start one outside any job; the runner ended each of those by
  its process id.
- The machine: the machine's Warden had no job when the runs began, and wsl-project's
  J-134 ran beside the last three. The load read before each run was 10 to 40 %.

The cases are in `%TEMP%\lanes-even-trial\cmake-regen-*` and `cmake-plain-*` (each with
`configure-*.txt`, `run-*.txt`, `read-*.txt` and `logs-*`); the trial Warden's log is
`%TEMP%\even-wt6.log`. It was stopped, and no process and no pipe of the trial was left.

## 20. The two faults in Warden, mended (2026-12-08; released in 0.11.1)

The owner, asked which open item to pick up: "Even share in Warden (Recommended)". The
two faults are section 15's, found by reading `dispatch.py` and by its runs. Both were in
`_tokens`, and both are mended there; Drover is not changed.

**A job with two builds fell below its share.** A build's level was the job's share less
every other lane of the job, the other builds' tokens among them. While the job had less
than its share that is right: it is what one build may still take. While it had more,
each build was cut by all that the whole job was over. Two cases, on a budget of eight,
beside a job that arrives and has a share of four:

| The job's builds, in tokens | Before | Now |
|---|---|---|
| 3 and 3 (with their units: 4 and 4 lanes) | told 0 and 0: the job falls to 2 lanes | told 1 and 1: 4 lanes |
| 5 and 1 | told 1 and 0: the smaller loses its only token | told 1 and 1 |

- Now what the job's builds may have out between them is counted once: its share less
  the lanes its units hold; less by the excess while the machine is above its budget,
  and by what is missing for a wide unit or a block, as before.
- While the builds have less than that, each level is that count less the others'
  tokens, as before.
- While they have more, the levels are cut from the largest build, one lane at a time
  (`_cut`). Each lane over is cut once, and what is left is as even as it can be, which
  is also what Drover's evening works toward.
- **A job has a count of its own** (`Job.cap`): no token is granted that would bring it
  above its units' lanes and that count. By reading: before, with room for two tokens, each of two
  builds had a level of two, and in one pass both could be granted two. It is not kept
  for a job with no build, so a later build starts as a first one does, and a job of
  fixed width has none.
- For a job with one build every figure is as it was.

**A lane freed for a sibling was granted a pass late.** Levels were said after the
grants of a pass, so when the larger build gave a token back, the smaller build's offer
was not ready until Warden's next pass.

- Now a level that has risen is said before the grants as well (`_tokens` with `rise`,
  `_tell`). The token is granted in the same pass, and in what Warden sends, the level
  is before the token's `go`: a Drover that had the token first would find the build
  above its level and send the token back.
- Before the grants only a rise is said. `spare` is said after them as it was: said
  before, it would go off when a lane came free and on again when the lane was granted,
  and going on drops the build's token offers.
- This holds for one build too: a build whose share rises is granted a token that
  stands on offer in that pass, not the next. The scenario
  `test_a_builds_first_tokens_are_granted_with_its_unit` had the late pass written
  into it, and was changed.

**Shown:** three new scenarios in `sim/test_scenarios.py`
(`test_a_job_with_two_builds_keeps_its_share_when_another_job_arrives`,
`test_two_builds_that_are_uneven_are_cut_from_the_larger`,
`test_a_lane_freed_for_a_sibling_build_is_granted_in_the_same_pass`). Each drives the
dispatcher itself, since the simulator's world has one build to a job. All three fail on
a copy of the dispatcher before, with the figures of the table's "Before" column, and
pass now; the 38 scenarios before still pass, one of them changed as said.

**Not done:**

- Nothing was tried on real programs: no trial Warden with two processes that follow
  and a second job, which is where section 15 saw it. What Drover does when both of its
  builds are told a lower level at once is as it was, and was read, not run.
- Between several jobs that each have a build, each is still lowered by the whole of
  what the machine is above its budget. That was so before and is not looked into.
- The machine's Warden does not have this until a pin of release 0.11.1, or a restart from
  this checkout.

### Tried on the stand-in, beside a second job (2026-12-08, after the release)

The owner: "try the mend on real programs". The case is section 15's last: a job of two
processes that follow (`follow.py greedy`, 26 s, widths 1 to 8), and a second job of
twenty units that sleep 2 s, started 6 s later. Each run under a trial Warden of budget 8
on a pipe of its own, started anew: three runs on a copy of release 0.11.0 (`git archive
spec-0.11.0`, its Warden and its Drover) and three on this checkout, by turns. All twelve
jobs ended with exit code 0, and no trial Warden's log has `CRASHED` or `FAULT`. The
lanes are as `status --json` gave them, about every 0.45 s.

| | Release 0.11.0 | Release 0.11.1 |
|---|---|---|
| The levels told when the second job arrives, the builds at 3 and 3 tokens | 0 and 0 (seen in one run; the others' samples fell after it) | 1 and 1 (seen in one run with the tokens still out) |
| The first sample with the second job at its lanes | one build at 2 tokens and the other at none: 4 lanes, uneven | 1 and 1: 4 lanes, even |
| Then | 3 lanes for 1.2 to 1.5 s, while the larger gives one back and the smaller waits for it | no change until the second job thins out |
| Even at 1 and 1 after the second job began | 2.6 to 3.4 s | 0.6 to 1.0 s, which is the first sample that has it |
| Below four lanes beside the second job | 1.5, 1.3 and 1.2 s | none, in each run |

- **The mend does what the scenarios say, on processes.** The job is not cut below
  its share, and the builds come down even; Drover's own evening then has nothing to do.
- **What 0.11.0 did was less than section 15 saw** ("both told 1", the job at 2 lanes):
  here the job was at 4 lanes by the first sample, because one build had been granted
  two tokens again as soon as both had none, which is the same formula's other face. The
  cost was the uneven second and the lane that stood with the second job meanwhile, not
  two lanes lost.
- **The lane given back for a sibling** is not measured apart here: the samples are too
  far apart to show 0.05 to 0.27 s.
- **The real tool was run after this** (below; then held: two Node.js processes on `follow()` whose threads each
  burn a processor, up to eight at once for some twenty seconds, on each release). The
  machine's Warden had four jobs on 18 of 18 lanes, with system load held by a
  wsl-project job; whether to run it beside them was put to the owner.
- The machine meanwhile: those jobs of vitest-project and wsl-project. The stand-in sleeps.

The files are in `%TEMP%\lanes-share-trial` (`trial.py`, `read.py`, `tool.mjs`, the copy
`r0110`, a folder for each run, `read-standin-*.txt`); the trial Wardens' logs are
`%TEMP%\share-wt-standin-*.log`. Each was stopped, and no process and no pipe of the
trial was left.

### Tried on the real tool (2026-12-08; the owner: "Run it now")

Put to the owner as running it beside the jobs then on the machine. The same case with
the real tool in place of the stand-in: two Node.js processes on `follow()`, widths 1 to
8, each with 170 pieces of work of 0.4 s on a thread that burns a processor; the second
job as before. One run on each release. All four jobs ended with exit code 0. The
machine's Warden had four jobs on 18 of 18 lanes, system load held, as the run began
(`machine-at-real-1.txt`). The times below are the tools' own, from their logs.

| | Release 0.11.0 | Release 0.11.1 |
|---|---|---|
| Told when the second job arrives, each at 4 lanes | width 1, both, at 6.25 s | width 2, both, at 5.87 s |
| Then | width 2 again at 6.84 and 6.87 s: 0.6 s at their least | they stay at 2 |
| When the second job has gone | 3 and then 4 each, within 0.2 s | the same, within 0.1 s |
| The job's whole time | 32.0 s | 26.8 s |

- **The mend shows on a real tool as it did on the stand-in:** told its share at once,
  where release 0.11.0 told each build its least width and gave the lanes back 0.6 s
  later.
- **What the fault cost here is small:** two lanes for 0.6 s. The five seconds between
  the two jobs' whole times are not the mend's: most of them fall after the second job
  had gone, with both tools at four lanes on both releases. One run each on a full
  machine; not looked into.
- **Found, on both releases, so there before: beside the second job each tool is told
  width 1 and then width 2 again, within 10 ms, at every end of one of its workers,**
  some thirty times in the eight seconds. By reading, not shown: lanes are wanted
  (`spare`), so `_settle` asks a process that follows for what it does not hold, the
  worker that ended is such a lane for the moment before the pool starts the next, the
  token goes back to Warden, and Warden grants it to the same job again because that is
  its share. The quarter second that release 0.9.6 allows a pool (`_dips`) is asked by
  the evening and not here. The tool was never short of its two lanes for longer than
  that, and it was not ended for holding two while told one. What it costs is messages,
  and a lane that for a moment is anyone's. Not mended; the owner's to order.

The files are `real-r0110-1` and `real-r0111-1` in `%TEMP%\lanes-share-trial`, with
`read-real-1.txt`; the trial Wardens' logs are `%TEMP%\share-wt-real-*.log`. Each was
stopped, and no process and no pipe of the trial was left.

## 21. A pool told a lane fewer at every worker's end, mended in Drover (2026-12-08; released in 0.11.2)

The owner: "Mend the churn in Drover". It is what section 20's trial with the real tool
found, on release 0.11.0 and on 0.11.1 alike.

**What it was.** While another job has a ready unit and no lane for it, Warden says that
lanes are wanted (`spare`), and Drover then asks a process that follows for every lane
it was told and does not hold (`_settle`). A pool of workers holds one lane fewer for
the moment between one worker's end and the next one's start, and says so. At each such
moment it was told a lane fewer.

- **The session's account in section 20 was wrong in one thing.** It said that the
  token went back to Warden and was granted again. With the real tool it did not: by
  Drover's own trace (`real-r0111-1\logs-a\lanes.log`) the tool had its next worker
  started before it read the narrower width, answered that it holds two of one, and was
  told two again; no token moved, and Warden heard nothing. Two `width` lines and two
  `held` lines for each worker's end, and no more.
- **With a pool that keeps to its width it is worse,** as the tests' stand-in does
  (`follow.py pool`): told one lane fewer, it does not start the next worker, says that
  it holds one of one, and the token does go back to Warden. The other job has the
  lane, the pool goes without and is offered a lane again. In the new test's run on the
  code before, a pool whose share was two lanes was at one for 0.45 s after the first
  such moment, and was told one again six times more before the second job was done.
- Release 0.9.6 let a pool dip for a quarter of a second (`DIP`, `_dips`), but only
  where the evening between a job's builds asks whether a build goes without. Here
  nothing asked.

**The mend** (`run.py`: `Follower.lasting`, `slack`; `_settle`; `_next_deadline`): under
`spare`, a lane that a process that follows was told and does not hold is asked back
only when it has not held it for `DIP`, a quarter of a second, without a break. The mark
is taken away when the process says it holds all it was told, and when its width
changes. Drover wakes when the quarter second is over, so a lane that does lie unused
comes back a quarter of a second later than before, and no later. Nothing else is
changed: a run alone is never told that lanes are wanted, and a ninja build is asked by
its status lines as before.

**Shown:** `test_warden.Following.test_a_pool_beside_another_job_keeps_its_share_at_each_workers_end`:
a pool of widths 1 to 4 for 6 s, and a second job of twelve units beside it. On the code
before it fails (the widths told were 1, 2, 4, 2, 1, 2, 1, 2, 1, 2, ... where the share
was two); on the mended code it passes.

**Read and not changed:** at a `held` line that names fewer lanes than the width, a
process that follows and is not counted as going without has its token offers withdrawn
(`_on_held`), and `_own_units_first` offers one again when it holds all it has. For a
lone process that follows, as vitest-project's vitest is, that is an offer withdrawn and made
again at each worker's end while it could be given more. It moves no lane. Not looked
into further.

### The mend tried on the real tool (2026-12-08; the owner: "Run it now")

One run of section 20's case with the real tool, on the mended tree, under a trial Warden
of budget 8 (`real-mend-2` in `%TEMP%\lanes-share-trial`). Both jobs ended with exit
code 0, and the trial Warden's log has no `CRASHED` and no `FAULT`.

- **Beside the second job each tool was told its width once:** 2 at 6.0 s, and then 3
  and 4 at 16.2 s when that job was done. No width was told at a worker's end. Each
  tool's log has 11 lines for the whole run, where section 20's runs had about seventy.
- The job's lanes were 4 from the first sample with the second job to its end, and never
  fewer.
- The whole time, 23.8 s, is not to be set beside section 20's 26.8 and 32.0 s: this
  time the machine's Warden had no job (`machine-at-real-2.txt`), and then it had four
  on every lane.

The trial Warden was stopped, and no process and no pipe of the trial was left.
