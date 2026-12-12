# Releasing

How a release is made. When a release is made is the owner's word ("Commit and tag 0.9.4"):
`CLAUDE.md`, "Releases".

## What a release commit touches

- The release number in the root `README.md`, `python/README.md`, `node/README.md` where it
  names one, `python/lanebase/__init__.py` (`VERSION`, and `SPEC` for a new version of the
  text, for Drover and Warden both; then `SPEAKS` in `python/drover/__init__.py` and
  `python/warden/watch.py`,
  `VERSION` and `KNOWS` in `python/drover/monitor.py`, and `KNOWS` in `lookout/session.c`).
- `spec/README.md`: the status, the table's head, the two lines of the `status --json` example,
  the line `status` prints, "This release" (the release number stands eight times on six lines
  that every release changes; where it says since when a thing works, it stays), and the table
  "What works".
- Whatever says "not released" or "not yet in a release" in `spec/`, `python/`, `topics/` and
  `CLAUDE.md`; the "As built" lines of the design; `topics/owner-decisions.md`.
- For a new version of the text only, the tests that name the version: in `test_drover.py` the
  `listed` line, `test_versions`, and the version that is refused as too new, in
  `test_versions` and in `test_mistakes`; in `test_warden.py` what `watch` speaks and what the
  monitor asks for; in `lookout/tests/tests.c` what Lookout asks for.

A release replaces the previous release's account in these files; it does not add to a history.

## How

- The edits are made by a script written into the scratchpad, which names each text to change
  with the count of its places and fails if a count is off.
- Then, on that tree: two clean runs of `bin\tests.cmd` in a row, and `bin\tests.cmd --plain`
  too when `python/tests/bootstrap.txt` or the tests' jobs (`suite.py`, `lanes.py`, the job files)
  changed since it was last done; `bin\tests.cmd --sim`, `--node`, and Lookout's job. Each
  run's output is kept and read, and its `ResourceWarning`s counted.
- Only then the commit and the tag. The tag is annotated, `spec-X.Y.Z`.
- The project sessions that use Lanes are told of the release; the word that names a release
  covers that. A message says what a project has to change, if anything.
- A project that pins a tag needs it on origin only if its submodule's URL is the remote one;
  wsl-project and vitest-project use the local path (`modules/Warden` in each).
