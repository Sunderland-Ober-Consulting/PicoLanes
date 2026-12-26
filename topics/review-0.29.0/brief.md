# Common brief: critical review of PicoLanes at 6ba7445 (after release 0.29.0)

You are one of five reviewers of the repository `<checkout>`, at commit `6ba7445` on
`main` (release `spec-0.29.0` and six commits of documents after it). PicoLanes is a
machine-wide scheduler for test suites and builds. It was built for one Windows machine (8 cores,
16 logical processors, a budget of 12 lanes) and since 2026-12-26 it is public, MIT-licensed,
with Drover able to run alone on Linux. Its parts:

- **Warden** (`python/warden/`): one server per user on the named pipe `\\.\pipe\warden.<user>`.
  Decides when each unit may start (`dispatch.py`, also run by the simulator in `sim/`), grants
  named resources, starts shared services, keeps a history (SQLite). Windows only.
- **Drover** (`python/drover/`): the runner, one per job: `python -m drover run JOBFILE`. Offers
  Warden the ready units, starts each on Warden's `go`, speaks "Droverish" with the processes it
  starts. Runs on Python 3.8 and later. On Linux it runs alone (no Warden).
- **`python/lanebase/`**: standard-library-only code both import (`win.py`, `posix.py`, ...).
- **Lookout** (`lookout/`): a Win32 window in C. **Not in this review.**
- **`spec/`** is the contract for projects; `topics/` holds design, decisions and records.

Start with `WIP.md` (the rules), `STATUS.md` (how things stand) and `topics/README.md` (the index).

## Rules you must keep (the owner's, not negotiable)

- **Read only.** Use the reading tools (Read, Grep, Glob, and `git log`/`git show`/`git diff`/
  `git blame` through Bash). Edit nothing in the repository, commit nothing, push nothing,
  switch no branch. Write only your own report and your own probes (below).
- **Run nothing that touches Warden or a project, and run no test:** no `bin\*.cmd`, no `bin/*`,
  no `python -m drover`, no `python -m warden`, no test suite or single test, no simulator
  scenario, no Lookout, no WSL. Never connect to `\\.\pipe\warden.*`. Every test run here goes
  through the owner's runner; a run by hand is forbidden.
- **Probes:** you may write small throwaway Python scripts **only** in your own probe folder
  (named in your task) that import a pure module (for example `warden.dispatch`, `drover.match`,
  `drover.jobfile`, `lanebase.*` parts that do no I/O) to test a suspicion. Run them with
  `python -I script.py`, putting `<checkout>\python` on `sys.path` inside the script,
  and only if the module does no I/O on import and the script opens no pipe, starts no process
  and writes nowhere else. If unsure, do not run it: reason from the code. Say in the report
  which findings a probe confirmed, and keep the probe.
- **Other projects on this machine are out of scope.** Do not open them.
- The Grep tool does not look into hidden folders; nothing you need is in one.
- Never look up, print or store a licence key.

## What already exists: do not repeat it

- **A nine-lens review of release 0.17.2** (2026-12-11): `topics/review-0.17.2.md` and
  `topics/review-0.17.2/*.md`. Its section 5 and `review-0.17.2/factoring.md` are the factoring
  plan that was carried out (stages 0 to 7d), and they list what was judged **not worth doing**:
  asyncio, a schema library, classes for a unit's or a job's life, sharing code with the service
  holders, shorter files for their own sake. Do not propose those again unless you argue
  explicitly against that judgement.
- **A five-lens review of release 0.21.2** (2026-12-18): `topics/review-0.21.2.md` and
  `topics/review-0.21.2/*.md`; what was mended and in which release is at its head and in
  `topics/owner-decisions.md`.
- **Do not re-report a mended finding** unless you can show the mend is wrong or incomplete (say
  so, with its id). A finding left as it is you may raise only with something new.
- **Code added since 0.21.2 is the least reviewed: weight it.** `git log --oneline spec-0.21.2..`
  (135 commits) and `git diff --stat spec-0.21.2.. -- python` (about 12,000 lines added) show it.
- **The owner's decisions** are in `topics/owner-decisions.md`, by subject. If you argue against
  one, say that it is a decision, quote it, and argue: pushback is wanted, but mark it as such.
  `topics/cdr-summary.md` lists earlier findings that argue against decisions.
- Where `spec/` and `topics/` differ, `spec/` is right; where the design and the code differ, the
  code is what was tried.
- `ruff` already lints and formats (`ruff.toml`, `python/tests/test_style.py`): do not report what
  it would catch.

## What to deliver

Write your report to the file named in your task and return a short summary (25 lines at most)
as your final message. The report:

1. **Verdict**, 5 to 10 lines: how sound your area is, and the biggest risks.
2. **Findings**, most severe first, each with:
   - an id with your prefix (given in your task) and a short title;
   - severity: `critical` (wrong grants, lost work, deadlock, a crash of Warden, data loss,
     security), `major` (a wrong result or a stall in a plausible case; for factoring and
     practice: something that makes such bugs likely or blocks a needed change), `minor`,
     `design` (a design concern, not a bug);
   - where: `path:line` at `6ba7445`;
   - the concrete scenario: inputs and state, then what goes wrong. No scenario, no finding.
     For a factoring or practice finding, the scenario is a concrete change or mistake it makes
     harder or likelier, with the code that shows it;
   - **confidence**: `confirmed` (traced through the code, or shown by a probe: say which) or
     `suspected` (say what would settle it);
   - a suggested mend, briefly, and what test would fail on the code before (for a refactor:
     how to check that behaviour is unchanged).
3. **Looked at and found sound**: a short list, so that what was covered is known.

Be critical and concrete. Five real findings are worth more than twenty speculative ones.
Quote at most a few lines of code per finding.
