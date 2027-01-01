# Releasing

How a release is made. When a release is made is the session's, since 2026-12-27 ("Yours
too"): "What a release is", below. Three commands do the mechanical part (`python/tests/release.py`; the
owner, 2026-12-14, the review of 0.17.2, TE6 and TE7):

| Command | Does |
|---|---|
| `bin\release-bump.cmd X.Y.Z` | Every place that names the release or the version of the text says X.Y.Z; a new version of the text is added to `drover.SPEAKS` |
| `bin\release-check.cmd [--plain]` | On a tree with nothing uncommitted: every gate in turn, a record |
| `bin\release-tag.cmd X.Y.Z TITLE` | The annotated tag `spec-X.Y.Z`, only for a tree whose check passed, with the check's summary in its message |

## What a release is

- **Each version of the text adds fields and takes nothing away.** A new field is a new `minor`,
  a fix or a change of wording a new `patch` (`spec/CHANGES.md` has what each version
  added). A job file says the version of the newest field it uses.
- **The session decides when to make a release** (the owner, 2026-12-27: commits and tags
  "are yours", then "Yours too"), and makes it whole: the commit, the tag, installing the
  release, and telling the project sessions that use PicoLanes where that is due ("How", step 6),
  and it says so in its report. A restart of Warden or a swap stays the owner's word, and so does
  the push that a project needs before it can move its pin; a release does not approve the
  session's choices, which are listed and put to the owner.
- **A fix that changes nothing a project can see** may be committed with no release; the
  projects get it when they next move their pin.
- **A release number in a comment** ("since release X") is written before the release is made:
  correct it if the release made has another.

## The release number

Its one home is `python/lanebase/__init__.py`: `VERSION`, and `SPEC`, the version of the text
(the owner, 2026-12-14, "lanebase is the home"). `release.PLACES` lists every other text that
names them (the root `README.md`, `python/README.md`, `spec/README.md` six times, `spec/CHANGES.md`, `STATUS.md`), and
`test_release` holds each to the home; it also holds `drover.SPEAKS` to end with `SPEC`, and the
monitor's `KNOWS` to `warden.watch.SPEAKS`. A new place goes into `PLACES`.

By hand still, what a release says in prose:

- For every release: its row in `spec/CHANGES.md`. For a new version of the text also the table
  of versions in `spec/job-file.md` section 1 and, where WSL or a run alone differs, the table "What works" in
  `spec/README.md`; `SPEAKS` in `python/warden/watch.py` and `VERSION` and `KNOWS` in
  `python/drover/monitor.py` when the monitor's messages change, and `KNOWS` in
  `lookout/session.c` when Lookout takes them; the tests that name the version (in
  `test_drover.py` the `listed` line, `test_versions`, and the version that is refused as too
  new, in `test_versions` and in `test_mistakes`; in `test_warden.py` what `watch` speaks and what
  the monitor asks for; in `lookout/tests/tests.c` what Lookout asks for). They fail until done.
- Whatever says "not released" or "not yet in a release" in `spec/`, `python/`, `topics/` and
  `STATUS.md`; the "As built" lines of the design; `topics/owner-decisions.md`; `STATUS.md`'s
  account of where things stand. "Since release X" stays where it says when a thing came.

A release replaces the previous release's account in these files; it does not add to a history.

## The check

`bin\release-check.cmd` refuses a tree with anything not committed or not tracked, so the release
commit comes first. `python/tests/runs.csv` is left out, there and in `release-tag`: the check's
own runs add their lines to it, which the session commits after the tag (the owner, 2026-12-28,
"Ignore runs.csv there"). Then, one after another, stopping at the first that fails, **the quick ones first** (the owner,
2027-01-01: "Quick steps first"; a fault that the Linux step found had cost two whole runs before it):

1. **Linux:** `bin/tests` in the clone in WSL, `/root/lanes-trial`, reset to the commit checked,
   fetched from this checkout, under its venv `/root/lanes-venv`, as root (the owner, 2026-12-27:
   "A step in release-check"; `topics/linux.md` section 3). It passes when the run ends with
   `PASS` and names no `ResourceWarning`; its skips are the tests that are Windows' alone, not
   judged one by one. The venv has a ninja of 1.13 beside its Python (`pip install "ninja>=1.13,<1.14"`, 2026-12-31);
   without it the two tests with a real ninja skip, and nothing says so. It holds the Python floor of 3.12 there, as the Windows runs hold 3.13 and 3.14;
2. `--sim` and `--node`;
3. Lookout's job, by this checkout's Drover under a Warden of its own (budget 4, a pipe of its
   own), stopped after: the machine's Warden is not touched;
4. `bin\tests.cmd`, twice (the owner, 2026-12-11: two clean runs in a row);
5. `bin\tests.cmd --plain`, when it is due: when no earlier passing check ran it with the same
   `windows` line of `bootstrap.txt`, `suite.py`, `lanes.py`, `tests.job.json` and `plain.job.json`
   (`--plain` runs it anyway);
6. `--skew`: this tree against every release from the floor that `python/tests/skew.txt`
   names, both ways (`skew.py`; the owner, 2026-12-14: "Every tag from a floor"). The floor is
   raised, at the owner's word, when no project pins a release below it.

Every run has `DROVER_TEST_WSL=1`, so the test that starts WSL runs. A step fails on a nonzero
exit, a run that does not end with `PASS`, a skip that is not in `release.ALLOWED` (today only
the test of a batch file's `python` behind the install manager's alias, which skips itself where
`python` is no alias) or of a module in `release.ALLOWED_MODULES` (today `test_posix`, Linux only,
which skips itself on Windows; the owner, 2026-12-26, "Allow that module"), or `ResourceWarning`
anywhere in what the run kept ("Run WSL, allow alias"). Which tests skipped is read from the tests' own notes, and in the plain run from
unittest's `-v` lines. The check took 26 minutes on a quiet machine, the plain run 12 of them, and 18 to 58 without it on a machine shared with other jobs (2026-12-29); 13 and 30 without it on 2026-12-31; 22 on 2027-01-01.

The record is `bootstrap/checks/<tree>.json`, keyed by the tree's hash, with each step's whole
output in `bootstrap/checks/<tree>-<time>/`; the runs it names are in `bootstrap/runs/` until
they are pruned. If the tree changes while it runs, the check fails.

## How

1. `bin\release-bump.cmd X.Y.Z`, then the prose above, by hand.
2. `bin\tests.cmd` for daily confidence, as ever, and the new tests on Linux too ([testing.md](testing.md), "A part of the
   tests on Linux before a commit"); then the release commit.
3. `bin\release-check.cmd`. Its output is the record; read the end, and the step that failed if
   one did. A fault found is mended in a new commit, and the check is run again.
4. `bin\release-tag.cmd X.Y.Z TITLE`: the message is `Release X.Y.Z: TITLE` and the check's
   summary. From PowerShell: through Git Bash's `cmd //c` the quoted title comes apart, and no tag is made.
5. `bin\warden.cmd --install X.Y.Z`, for every release, unless the owner says not to: it is part
   of the release (the owner, 2026-12-19, DS-6). The running Warden is not touched: it is
   replaced by the next run that finds it idle, or at a restart, which is the owner's word
   ([installed-warden.md](installed-warden.md)).
6. The project sessions that use PicoLanes are told of the release, with what a project has to change, if
   anything. **They are not told of a release that is Warden's alone,** one whose row in
   `spec/CHANGES.md` says only "Warden" (the same decision): the machine's Warden is the newest
   installed, whatever a project pins, so moving a pin to such a release brings it nothing. The
   exception is one that asks something of a project, which is told what that is.

A project that pins a tag needs it on origin only if its submodule's URL is the remote one, not
a local path.
