# A Warden installed by release

**In release 0.20.4; asking the running Warden (section 4, item 2) since 0.20.5. What is installed: `bin\warden.cmd --installed`.** Section 2 is the owner's
(2026-12-15, item 4 2026-12-19; `owner-decisions.md`, "Warden day to day"). Section 3 was put to the owner as a list
("Yes, build it", the same day); section 4 is what the building decided, approved since.

## 1. What it is for

With none installed the machine's Warden runs from the checkout that started it
([which-warden.md](which-warden.md)), and then:

1. Its current folder is that checkout's `python/`, so Windows refuses to remove a worktree it was
   started from.
2. A moved pin changes the files under it. It has loaded its own modules by then; `spin.py` is
   started from there later, and a traceback quotes the source as it is at that moment.
3. Before this, neither its log nor `status` said which checkout it came from.
4. A start at logon, or any start from this checkout between releases, runs code that is in no
   release and says the last release's number.

## 2. The owner's choices

1. **The machine's Warden runs from a copy of its release** under
   `%LOCALAPPDATA%\Lanes\warden\<release>`.
2. **A step at the release installs it,** from this checkout and out of the tag. A project's run
   installs nothing.
3. **A start takes the newest installed release,** also when the run's own is newer; that run goes
   under it with the usual warning. With none installed it is the run's checkout's, as today. **An
   idle Warden is replaced when it is older than the newest installed,** not than the run's own
   release.
4. **The word that names a release covers installing it** (2026-12-19, DS-6 of the review of 0.21.2).
   Installing another one, and uninstalling, are a word of their own.
5. **The last three are kept.** An install removes the older ones, never the one that runs.

## 3. How it works

**The commands.**

| Command | Does |
|---|---|
| `bin\warden.cmd --install X.Y.Z` | Takes `python/warden` and `python/lanebase` (about 320 kB), and `python/broker` once a release has it ([broker.md](broker.md)), out of the tag `spec-X.Y.Z` with `git archive`, puts them in their folder, then removes what is older than the last three |
| `bin\warden.cmd --uninstall X.Y.Z` | Removes one, and refuses the one that runs. This is the way back from a faulty release: the newest installed wins |
| `bin\warden.cmd --installed` | Lists what is installed, and which one runs |

- **Nothing but a tag is installed.** The release that `lanebase` names inside the tag has to be the
  tag's. A release that is installed already is left as it is.
- **The first release that can be installed is the one that brings this.**
- **Half an install never counts:** the folder is written under another name beside its place and
  renamed when whole.
- **The last three** are the three highest release numbers. One that runs and is older is kept
  beside them until a later install finds it idle.
- **On the usual pipe every start takes the installed one:** the logon file, `--background`, a run
  that finds no Warden, and `bin\warden.cmd` in a terminal. The logon file does not change. A Warden
  on a pipe of its own, a trial's or a test's, runs the checkout's code as now.
- **`--replace` takes the newest installed too,** under running jobs, and on the usual pipe nothing else
  (since release 0.22.1; [replace-under-jobs.md](replace-under-jobs.md)).
- **The log's start line and `status` say the folder** Warden runs from, and its state has it as a
  new member, which a reader that does not know it ignores.
- **The text:** `spec/README.md`, "Which Warden is running", and `folder` in `spec/monitor.md` section 4.
  No field of a job file changes, so it is a patch release.
- **Where:** `lanebase/installed.py` says which releases are there and which one a start takes, for
  Drover and Warden both; `warden/install.py` is the commands; `lanebase/outside.py` starts a program
  through WMI; `warden/server.py`, `main`, `background` and `hand_over`; `drover/run.py`, `run`.

**What bounds it.**

- **A write from inside the Claude app goes to the app's own copy** of `%LOCALAPPDATA%`
  ([environment-probes.md](environment-probes.md)), which a Warden outside the app does not see. So
  `--install` takes the release out of git into `%TEMP%`, which is not redirected, and a process
  started outside the app through WMI puts it in place and leaves its answer in `%TEMP%`.
  `--uninstall` goes the same way.
- **A Drover of an older pin is not changed by this.** When it finds no Warden, or an idle one older
  than itself, it starts one from its own checkout, until that project's pin moves.
- **A Warden that runs from a checkout and says the newest installed release** is not replaced: only
  the release is compared. The first change to an installed one takes a restart, the owner's word.

**The tests** are `python/tests/test_installed.py`. None looks into the real folder.

## 4. What the building decided

All five stand (the owner, 2026-12-16), the second as the owner changed it.

1. **WARDEN_INSTALLED names another folder of releases,** and then a Warden on any pipe takes the newest
   in it. The design had the folder as an argument of every function; a start goes through several
   processes, and the tests need it in all of them.
2. **A release in use is known by asking Warden, and behind that by Windows' refusal to rename it.**
   `--install` and `--uninstall` ask the Warden on the pipe which folder it runs from, and leave that
   one alone, naming its process. The folder is compared and not the release number, which a
   checkout's Warden may say too. Any other is renamed before it is removed: a Warden's current
   folder is its release's, and Windows renames no folder that a process is in. That covers a
   Warden on another pipe, one that does not answer and one that starts meanwhile, so Warden must
   still never leave its folder. (In release 0.20.4 by the refusal alone.)
3. **An install older than three that are there is refused,** since it would be removed at once.
4. **In a terminal the checkout's Warden starts the installed one in the same window** and waits for it;
   Ctrl+C reaches both.
5. **The warning of a run under an older Warden ends in other words,** since what takes its place is
   the newest installed.
