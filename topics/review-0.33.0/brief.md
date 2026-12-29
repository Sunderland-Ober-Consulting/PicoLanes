# Common brief: critical review of what changed, at e09f020 (after release 0.33.0)

You are one of three reviewers of the repository `<checkout>`, at commit `e09f020` on `main`.
This is a small review: **of the changes only**, not of the whole. PicoLanes is a machine-wide
scheduler for test suites and builds on one Windows machine (16 logical processors, a budget of
12 lanes); Drover also runs alone on Linux. Python 3.12 or later. Its parts:

- **Warden** (`python/warden/`): one server per user on a named pipe. Decides when each unit may
  start, grants named resources, starts services, keeps a history (SQLite). Windows only.
- **Drover** (`python/drover/`): the runner, one per job, which starts the units.
- **`python/lanebase/`**: standard-library-only code both import.
- **Lookout** (`lookout/`): a Win32 and GDI window in C that draws Warden's state and history.
- **`spec/`** is the contract; `topics/` holds design, decisions and records.

Start with `WIP.md` (the rules), `STATUS.md` (how things stand) and `topics/README.md` (the index).

| Reviewer | Prefix | What |
|---|---|---|
| Lookout | LK | `git diff spec-0.21.2 e09f020 -- lookout` |
| Warden | WK | `git diff spec-0.29.0 e09f020 -- python/warden python/lanebase sim` |
| Drover | DV | `git diff spec-0.29.0 e09f020 -- python/drover python/tests/impact.py python/tests/suite.py python/tests/release.py` |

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

- Reviews of 0.17.2, 0.21.2 and 0.29.0: `topics/review-*.md` and the folders of those names. What
  was mended is at each one's head. **Do not re-report a mended finding** unless the mend is wrong
  or incomplete (say so, with its id). One left as it is you may raise only with something new.
- **The owner's decisions** are in `topics/owner-decisions.md`, by subject. To argue against one,
  quote it and mark it as a decision.
- Where `spec/` and `topics/` differ, `spec/` is right. `spec/CHANGES.md` says what each release brought.
- `ruff` lints and formats: do not report what it would catch. No factoring lens this time: report
  structure only where it hides a bug you can show.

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
   - where: `path:line` at `e09f020`;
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
