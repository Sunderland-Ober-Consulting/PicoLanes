# Common brief: critical review of Lanes at ae3e500 (after release 0.21.2)

You are one of five reviewers of the repository `<checkout>` (also `<checkout>`),
at commit `ae3e500` on `main`. Lanes is a machine-wide scheduler for test suites and builds on one
Windows machine (8 cores, 16 logical processors, budget 12 lanes). Its parts:

- **Warden** (`python/warden/`): one server per user on the named pipe `\\.\pipe\warden.<user>`.
  Decides when each unit may start (`dispatch.py`, also run by the simulator in `sim/`), grants named
  resources, starts shared services, keeps a history (SQLite).
- **Drover** (`python/drover/`): the runner, one per job: `python -m drover run JOBFILE`. Offers
  Warden the ready units, starts each on Warden's `go`, speaks "Droverish" with the processes it starts.
- **`python/lanebase/`**: shared standard-library-only code.
- **Lookout** (`lookout/`): a Win32 window in C showing Warden's state and history.
- **`spec/`** is the contract for projects; `topics/` holds design and decisions.

## Rules you must keep (the owner's, not negotiable)

- **Read only.** Use the reading tools (Read, Grep, Glob, and `git log`/`git show`/`git diff`/`git blame`
  through Bash). Edit nothing in the repository, commit nothing, push nothing.
- **Run nothing that touches Warden or a project:** no `bin\*.cmd`, no `python -m drover`, no
  `python -m warden`, no test suite, no Lookout. Never connect to `\\.\pipe\warden.*`. Do not read or
  touch the other projects on the machine (`<project>` other than this repository).
  You may write small throwaway Python scripts **only** in your own scratch folder (below) that
  import a pure module (e.g. `warden.dispatch`, `drover.match`, `lanebase.*`) to probe a suspicion
  with `python -I`, if and only if the module does no I/O on import and the script opens no pipe,
  starts no process and writes nowhere else. If unsure, do not run it: reason from the code.
- **The Grep tool does not look into hidden folders**; nothing you need is in one.
- Never look up, print or store a licence key.

## What already exists — do not repeat it

A nine-lens review of release 0.17.2 (2026-12-11) is in `topics/review-0.17.2.md` and
`topics/review-0.17.2/*.md`; most of it is mended (the table in `review-0.17.2.md` says which).
Read the summary table first. **Do not re-report a mended finding** unless you can show the mend is
wrong or incomplete (say so explicitly, with the id). Findings listed as not mended (e.g. SE8–SE13,
DI-8b's first half) you may raise only if you have something new to add. 118 commits have landed
since (`git log --oneline spec-0.17.2..HEAD`); code added since is the least reviewed — weight it.

The owner's decisions are in `topics/owner-decisions.md`. If you would argue against one, say that
it is a decision, quote it, and argue — pushback is wanted, but mark it as such.

## What to deliver

Write your report to the file named in your task (in
`%USERPROFILE%\AppData\Local\Temp\claude\s\828861722025\scratchpad\review\`), and return a short
summary (≤ 25 lines) as your final message. The report:

1. **Verdict** — 5–10 lines: how sound is your area, what the biggest risks are.
2. **Findings**, most severe first, each with:
   - an id with your prefix (given in your task) and a short title;
   - severity: `critical` (wrong grants, lost work, deadlock, crash of Warden, data loss, security),
     `major` (wrong result or stall in a plausible case), `minor`, `design` (a design concern, not a bug);
   - where: `path:line` at ae3e500;
   - the concrete scenario: inputs/state → what goes wrong. No scenario, no finding;
   - **confidence**: `confirmed` (you traced it through the code, or probed it with a pure script —
     say which) or `suspected` (say what would settle it);
   - a suggested mend, briefly, and what test would fail on the code before.
3. **Things you looked at and found sound** — a short list, so the next reviewer knows what was covered.

Be critical and concrete. Prefer five real findings to twenty speculative ones. Do not pad with
style remarks (ruff already lints). Quote at most a few lines of code per finding.
