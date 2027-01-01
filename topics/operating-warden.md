# Operating Warden

The Warden on this machine: its settings and logs, how it is started, stopped and restarted, a
trial with a Warden of its own, and the traps of both. **A restart and a change of the settings
are the owner's word only.** Which release of Warden a machine gets is in
[which-warden.md](which-warden.md).

## The Warden that is running

It runs outside the Claude app, so it stays up when the app closes.

- **It is started at logon** (the owner's choice) by the file `lanes-warden.cmd` in the owner's
  Startup folder (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`), whose one line is
  `@call <checkout>\bin\warden.cmd --background`. It starts the newest installed
  release or, with none installed, what this checkout holds at that moment. The file is the owner's setting, outside this repository.
- **With none listening, the first routine run starts one:** the newest installed release or, with
  none installed, its own checkout's. **A run that finds an older Warden with nothing under it
  replaces it** with the same, on the usual pipe only (`topics/which-warden.md`,
  `topics/installed-warden.md`).
- **A release is installed as it is made,** by the word that names it (`topics/releasing.md`);
  installing another one, and uninstalling, are a word of their own: `bin\warden.cmd --install
  X.Y.Z`, `--uninstall X.Y.Z`, `--installed` for a list. The next run that finds Warden idle then
  has it replaced.

| | |
|---|---|
| What is going on | `bin\drover.cmd status`, or `status --watch`; `status --json` for a program |
| Settings | `%LOCALAPPDATA%\Lanes\warden.json`: `budget` (12), `grace` (30), `temp` (`C:\lt`), `silence` (300 if not named), `history` (30 days if not named), `brake` (14, 13 and 2 s if not named; `brake.md`), `wall` (7200 s if not named: the limit of a unit that names none, `spec/job-file.md` section 5), `order` (`"even"`, named there since 2027-01-01 16:28, since releases 0.38.0 to 0.41.0 take `"least"` for a file that does not say; `long-jobs.md` section 6), `boost` (0 if not named, the lane-seconds a new job is served first for; from release 0.42.0 on, and 30 and no setting before). Read at start and on `bin\warden.cmd --reload` |
| What a setting not named is | `budget` three quarters of the logical processors Warden may use, fewer than the machine's under an affinity mask, at least 1 (12 of 16); `grace` 30 s; `silence` 300 s; `temp` none, so `%TEMP%\lanes`; `history` 30 days; `ports` 7700 to 7999; `wall` 7200 s; `order` `"even"`, and `"least"` in releases 0.38.0 to 0.41.0; `brake` at the budget and the overdraft, one above the budget at least and never past the processors, let go one below that, over 2 s, none on 1 (14 and 13 on 16; under a mask both higher by the processors outside it; `brake.md`). With no file every setting is so, and **no file is written** (the owner, 2026-12-26). The overdraft is no setting: half the processors above the default budget, rounded down (2 on 16), and never past the processors |
| Log | `%LOCALAPPDATA%\Lanes\warden.log`. Look for `CRASHED` (Warden ended) and `FAULT` (one job's connection was ended). A Warden that ends says `process N ends: WHY`, a logoff and a shutdown of Windows among the reasons; where one could not, the next one's first lines say that it `ended without a word`, and when it last wrote (`python/warden/goodbye.py`, since release 0.33.0) |
| Services' output | `%LOCALAPPDATA%\Lanes\services\<name>.log`; a second instance of one name at once writes `<name>.2.log` |
| Temporary folders | `C:\lt\`, emptied when Warden starts, if it has the file `.lanes-warden-root` or nothing but `J-...` and `.gone-...`; nothing else may use it. While it cannot be made or read, Warden runs and refuses each job with the reason. On `C:` because the goldens of a project of long Python units under WSL need `TEMP` there |
| Start, stop | `bin\warden.cmd --background`, `--stop`, `--abort`. **`--stop` lets the jobs under it finish, takes no new job, and exits when the last has gone.** **`--abort` ends Warden and every job under it at once** |
| A start that failed | `--background` says each step with the seconds since it began (`warden: start, 2.1 s: ...`) and adds the lines to the log of the Warden it starts: `warden.log` on the usual pipe, if it is there already, or on another pipe the log it names to that Warden. A Drover whose start fails repeats them. The starts that took 120 s on 2026-12-20 and 2026-12-24 stood still before their first step: a Drover before 0.26.2 gave the start its own standard input, a pipe under node, on which its stop reader waited |

- **A change in `python/warden/` or `python/lanebase/` reaches the running Warden only by a
  release and a stop and a start,** each at the owner's word. A change in `python/drover/` needs
  nothing; one in `lanebase` reaches every Drover started from this checkout at once.
- **How a restart is done,** at the owner's word only: ask the project sessions that use PicoLanes
  (`ListAgents` has their names) to let their jobs finish, start none and say so; check `status`
  for zero jobs; then `bin\warden.cmd --stop` and `bin\warden.cmd --background` from this
  checkout; check `status` for the release; and tell those sessions it is up. `--stop` refuses a
  new job and ends none, so with zero jobs in `status` the stop need not wait for their answers.
- **A swap in place of a restart** (since release 0.22.1; [replace-under-jobs.md](replace-under-jobs.md)):
  `bin\warden.cmd --replace` has the newest installed release take over, with every job and service
  kept, so nobody is asked to hold. **At the owner's word only, each time, as a restart.** It works once
  the Warden that runs and the Drover of every job under it are of release 0.22.1 or later; otherwise it
  refuses, says why, and changes nothing. Nothing new starts for about a second. The owner's "Reload the warden" beside a new release
  meant this (2027-01-01): `--reload` reads the settings again and leaves the release that runs.
- **The settings are the owner's:** change them only at the owner's word. A session can read
  `%LOCALAPPDATA%\Lanes` and cannot write it directly, because the Claude app is a Windows Store
  app and a write from inside it lands in the app's own copy. To change the settings, start a
  process outside the app through WMI and then reload. In PowerShell (not Git Bash, which eats
  backslashes in pipe names and paths):

  ```
  $cmd = 'cmd.exe /c "(echo {"budget": 12, "grace": 30, "temp": "C:\\lt", "order": "even"})> "%LOCALAPPDATA%\Lanes\warden.json""'
  Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cmd}
  <checkout>\bin\warden.cmd --reload
  ```
- **A Warden started inside the Claude app reads no settings file.** Where the environment has
  `CLAUDECODE` set, as the app's sessions do, a Warden started in the foreground on the usual pipe
  takes its settings from its options and their defaults, since it would read and write the app's
  copy of `%LOCALAPPDATA%\Lanes`; one started with `--background` runs outside the app and takes
  the file, as does one given `--settings` (`warden/server.py`, `main`).
- **Tests and trials never touch it.** They run a Warden on a pipe of their own (`--pipe`, or
  `WARDEN_PIPE`), which uses no settings file and keeps no history; `--history FILE` gives a trial one.

## The broker

It gives private desktops, slots and ports ([broker.md](broker.md)). The machine's Warden has it started as it starts itself, and says in `warden.log` which one it found: `the broker is 1.0 PicoLanes X.Y.Z`,
or `another program's, and is used`.

- **What it has given out:** `bin\broker.cmd status`, one line of JSON.
- **`bin\broker.cmd stop` ends whichever broker serves the pipe, and voids every lease,** also those of IDEs started outside Warden: as `--abort`, not without the owner's word. It is started again at the next
  lease asked of Warden.
- **Its log is `%LOCALAPPDATA%\tbbroker\tbbroker.log`, and a session of the Claude app reads an old copy of it there,** the app's own, which ends on 2026-12-23. Read it by a process started through WMI that
  writes what is wanted into `%TEMP%`. Look for `FAULT` and `took no reply`.
- **A Warden and a broker together are switched** by `bootstrap\switch-warden.ps1`, which the owner runs in a terminal (not in git; `-Release`, its default the release to switch to, is to be set for each). It stops
  Warden once its jobs are over, asks the broker to stop and starts both. From 0.44.0 on a new Warden sees to an idle older broker by itself, so a plain restart or `--replace` will do.
- **A trial** has a broker of its own: `bin\broker.cmd start --pipe NAME --prefix TEXT --log none`. A trial Warden asks the usual one all the same; a test sets `server.brokerage.pipe`.

## A trial with a Warden of its own

For anything that is to be tried on real programs without the machine's Warden. In PowerShell:

```
<checkout>\bin\warden.cmd --pipe '\\.\pipe\warden.trial-NAME' --background --budget 2 --temp "$env:TEMP\NAME-wt"
$env:WARDEN_PIPE = '\\.\pipe\warden.trial-NAME'
<checkout>\bin\drover.cmd run JOBFILE     # output to a file, as for the tests
<checkout>\bin\warden.cmd --pipe '\\.\pipe\warden.trial-NAME' --stop
```

- `--replace` in place of `--stop` has another Warden take over from it while jobs run, from this
  checkout's code as it is then. **Without `--pipe` or `WARDEN_PIPE` it is the machine's own that is
  replaced.**
- It runs outside the app, from this checkout's code, whatever is installed. Its log is the temporary root's name with
  `.log` added, and a service's output is in the folder of that name with `.services` added.
- Stop it when the trial is over, and check that no process and no pipe of the trial is left.
- **A trial that puts something on a machine-wide name** (the cache server's pipe) is seen by
  every other session's runs. Check that the machine is quiet just before it starts, not
  minutes before, and wait if it is not; whether to run beside another project's job is the
  owner's to say. End by its pid only what the trial itself started.

## Traps

- `bin\warden.cmd --abort` on the usual pipe ends the owner's jobs.
- A foreground `python -m warden` started inside a session dies with the app and uses no
  settings file; use `--background`.
- `bin\drover.cmd status` piped into `Select-Object -First` exits with 255; the output is
  good. `status --json` comes as lines: join them with `Out-String` before
  `ConvertFrom-Json`, and Warden's state is under `.state`.
- **`bin\drover.cmd run` from this checkout, on the usual pipe, replaces an idle older
  Warden with this checkout's code,** uncommitted work and all, while no release is installed. Build Lookout under a trial
  Warden (`WARDEN_PIPE`) while such work is in hand.
- A check that the machine is quiet goes stale in seconds.
- A loop that waits for a line in a log matches the same line of an earlier run, if it reads
  more than the lines written since it began.
- A PowerShell function that returns a list of one hashtable returns the hashtable:
  wrap it in `@( )` where it is used, or `ConvertTo-Json` writes an object.
- A session cannot remove a folder at a drive's root, even at the owner's word.
