# Artefacts: a failed unit's files, kept

**Approved by the owner, built in release 0.27.0** (2026-12-25: "Approve, send to ide-project",
then "Build it"). The owner took on ide-project's RQ-1 as `artefacts` built as designed ("Yes, go
ahead"); this design went to the owner, who approved it as written, and then to ide-project, whose
reading changed two points, each at the owner's word: the copy at a try's end in every case, and
`DROVER_LOGS`.

## 1. What there was before 0.27.0

- `artefacts` is a field of a process, a list of strings (`jobfile.py`, the `PROCESS` keys and
  `c.strings`). It is not a unit attribute, so `defaults` refuses it. Drover accepts it and warns
  that it is not acted on (`run.py`, `unbuilt`); `spec/job-file.md` section 2 says "Files to keep
  from a failed unit's temporary directory ... **Not built**", and section 7 the same.
- The design (`design-server.md` section 5b, `design-runner.md` sections 3 and 4) says Drover moves
  what the job file names as artefacts to the log folder before a failed unit's directory goes. It
  says nothing of how they are named, nor of where in the log folder they go.
- A listed unit gets a directory of its own for each try, `u-...` under the job's folder, named as
  `temp` in its `run` line (`run.py`, `_start_on`). The copy's `TEMP`, `TMP` and `TMPDIR` point at
  the copy's own `p-...` directory, which its units share. When a try ends, `_finish` settles the
  result, then lists the directory (`left`, top-level names), then removes it (`_clear`); where
  the unit was cut short in a copy that is leaving or ended, the removal waits until the copy is
  over. A plain process has no unit directory: its one unit's is the copy's `p-...`, removed when
  the copy is over (`_on_eof`).
- Inside WSL a unit's directory is on the Linux side, made and removed through `wsl.exe`; Drover
  reads no file there, and `left` is always empty.
- The log folder is the caller's `--logs`, the header's `logs`, or one under `%TEMP%\drover\logs`.
  With `--logs` each run uses the same folder.

## 2. The rule

- **What is named.** Each entry of `artefacts` is a pattern, matched by
  `match.py` as `--only` is (`*` any text, `/` included; `?` one character), against each file's
  path relative to the unit's temporary directory, with `/` between parts. `["*"]` keeps
  everything; `["*.dmp", "repo/*"]` keeps dumps and one subfolder. A directory is not named, only
  files; an empty directory is not kept.
- **Whose.** The directory is the unit's own for that try: for a listed unit the `temp` of its
  `run` line, for a plain process the copy's (its `TEMP`). Files a listed unit writes to `TEMP`
  rather than to `temp` are the copy's, shared by its units, and are not kept. This is
  said in the spec, as a reason to use `temp`.
- **When.** A try whose result is `fail` or `error`, a unit ended at a limit included. Not `pass`,
  not `skip`, and not a try that is not counted (a unit named to a copy as it left, run again
  elsewhere). Under `retry`, each failed try; under `--repeat`, each failed try, as ide-project asks.
- **Where.** In the log folder: `artefacts/<unit>/try-<k>/<the file's relative path>`, `<unit>` the
  full name, made safe as a log's name is (letters, digits, `-_.`; for a plain process its name).
  So one try never overwrites another's: `<k>` is the `try` of the `run` line, which counts on
  across `retry` and `--repeat` alike and never starts again at 1.
- **How.** Copied, file by file, as the try ends: after Drover has read the unit's `done` line,
  so the unit may look at its own `temp` before it says `done`, and before the directory is
  removed as now. Where the removal waits for a leaving or ended copy, the files are still copied
  as the try ends (the owner, "A: copy at try's end"): what a cut-short unit's process writes
  after that is not kept. So every kept file is in place before a unit that follows, an `"all"`
  unit included, is given its `run` line. Copied rather than moved, since the job's folder and
  the log folder are often on different drives.
- **The log folder, told.** Drover sets `DROVER_LOGS`, the log folder's full path, in every
  process's environment, as it sets `DROVER_SPEC` (the owner, "Env DROVER_LOGS"), so a unit can
  name where a try's files were kept.
- **A bound.** At most 100 MB a try, by the files' sizes in the order of their paths;
  what is past it is not copied, and a warning names the unit, the try and how many files and
  bytes were left out. Never silently. The figure is the designer's guess: ide-project's are "a few
  small files". There is no field to change it.
- **A run's earlier ones.** At the start of a run, `artefacts/` in the log folder is
  removed if it is there, as a run's logs replace the last run's in a folder named by `--logs`.
- **In result.json.** A unit's new member `artefacts`, the paths kept, relative to the
  log folder, in the order kept, `[]` for none (`running.md` section 4 gets its row, which
  `test_result_json_has_the_members_that_running_md_names_and_no_others` holds it to). What was
  left out by the bound is in `warnings`.
- **Inside WSL.** Not built in 0.27. A process whose `host` is `wsl` and that names
  `artefacts` gets a warning that inside WSL nothing is kept, and spec/README.md's "What works"
  says so. To build it later: a `tar` of the matching files through `wsl.exe` to the Windows side.
- **A run alone** keeps them the same way. **A job that is LOST** keeps nothing more: its Drover is
  gone and Warden removes the job's folder. **A job that ends BROKEN** keeps what its failed tries
  had kept as each ended.
- **`scratch`** stays not built.

## 3. Versions

- `artefacts` is not a new field, so a job file that names it need not say a newer version: under
  an older Drover it is warned of and nothing is kept, as now. The change is version
  0.27 of the text, the row in `spec/CHANGES.md` saying "Drover".
- No change to Warden, nor to Droverish: a process need do nothing but write its files to `temp`.

## 4. What ide-project changes

Its runner puts each task's leftovers, for each try, in the `temp` Drover names in the `run`
line, where it now makes `{jobdir}\units\tmp\<pid>\p<K>t<NNN>` (its Task 96.61), and its job file
names them in `artefacts` on the process. Its own words of where they were "kept for diagnosis"
then point into the log folder: `artefacts/<unit>/try-<k>/`.

## 5. As built

`drover/artefacts.py` matches and copies; `Runner._keep` (`run.py`) calls it as a try ends in
`fail` or `error`, before the directory is cleared, and the run's start empties the folder;
`start.py` sets `DROVER_LOGS`; `jobfile.py` keeps the patterns on the process and warns of them
inside WSL. The tests, each shown failing on the code before: in `test_drover.Run`, a failed
unit's matching files kept and others not, a passing unit's not, a unit cut short at its wall
limit, `DROVER_LOGS`, and an `"all"` unit that finds them (`..._before_an_all_unit_runs`); two
failed tries under `--repeat` kept apart and the folder emptied first; a plain process's, and the
bound with its warning; in `test_drover.JobFile`, no warning of it but inside WSL.
