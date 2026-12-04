# `mspdbsrv.exe` under Lanes: the probe (2026-12-04)

The owner's word (2026-12-04): "Let's start a worktree and probe mspdbsrv." This file says what
was tried on a toy MSVC build, what happened, and what follows for a port of ide-project or
win32-project. No project was run or changed; two were read. Nothing in `spec/`, in Warden or in
Drover was changed by the probe. **The owner has since chosen** (2026-12-04): to "Which answer
should a port take for mspdbsrv?", "Job's own endpoint". It is built, and released as 0.9.2; the
last section says how. **The owner approved every choice in what was built** (2026-12-04: "All
choices approved", to eleven as they were put; `owner-decisions.md`). The rest of this file is
the probe as it was written, and its other choices and proposals are the session's.

## The verdict

- **The problem is real, and narrower than `cdr-platform.md` P5 says.** Only a compile with `/FS`
  (or `/MP`, which implies it) uses `mspdbsrv.exe`. Under Drover the server is inside the job's
  job object and ends with the job; a build of another job that shares it then fails with
  `fatal error C1090: PDB API call failed, error code '23': (0x000006BA)`, or survives by luck.
- **`mspdbsrv` as a Warden service fits as built.** Nothing in Warden, Drover or the spec has to
  change: two jobs that declared it alike used the one process Warden started, it outlived the
  first job, and Warden stopped it after its hold-on time with `mspdbsrv -stop`.
- **A simpler answer also works, and needs a small change:** an endpoint of the job's own, so
  that each job's `cl` starts its own server inside its own job object, and nothing is shared.
  It needs a name that is unique to the run and has no backslash. **This is the answer the
  owner chose, and Drover now sets such a name itself** ("What was built", at the end).
- **ide-project does not need either:** it compiles with `/Z7`, which starts no server. win32-project
  does: its ninja manifest has `/FS` on every compile.

Which of the two answers a port should take was the owner's to say, and the owner said the
second. The session's recommendation, as it was put, is near the end.

## What `mspdbsrv` is, and where each fact comes from

**From Microsoft's documentation** (read on 2026-12-04):

- `/FS` "forces writes to go through MSPDBSRV.EXE, which serializes access"; without it, `/Zi`
  has the compiler write the PDB itself. `/MP` turns `/FS` on.
  (learn.microsoft.com/en-us/cpp/build/reference/fs-force-synchronous-pdb-writes)
- With `/Z7` the compiler writes no PDB; the linker still makes one under `/DEBUG`.
  (.../build/reference/z7-zi-zi-debug-information-format)
- LNK1318 can come when `mspdbsrv.exe` "is launched by one instance of link, and is shut down
  before another instance of link is done using it". (.../error-messages/tool-errors/linker-tools-error-lnk1318)
- C1902 means that `mspdbsrv.exe`, `mspdbcore.dll` and the `mspdb` DLL differ in version.
  (.../error-messages/compiler-errors-1/fatal-error-c1902)

**Not documented by Microsoft; from third parties** (Chromium's gyp `win_tool.py` and its review
83803003, Peter Brett's note of 2017, Jenkins issue 9104):

- The variable `_MSPDBSRV_ENDPOINT_` names the server a tool connects to.
- The switches `-start`, `-spawn`, `-stop`, `-endpoint` and `-shutdowntime`.
- An idle server exits after 10 minutes.

Each of these was then measured here, below. The survey was made by an agent; of its sources
the session checked none itself, and relies on them only where a trial agrees.

## The toy

In `%TEMP%\mspdbsrv-probe\`, not in the repository:

- `gen.py` writes 40 C files of about 400 KB each; `build.py` compiles some of them with one
  `cl` (`/Od`, the flags under trial, one PDB) and links them with `/DEBUG`. After each step it
  lists every `mspdbsrv.exe`, its parent, and whether it is in the build's own job object
  (`QueryInformationJobObject` with no handle, which asks about the caller's job).
- `watch.py` runs beside every trial and notes each `mspdbsrv.exe` that appears or goes, with
  its command line, every 50 ms. What is said below about which server existed when is from its
  log, not from the builds' own account.
- `mkjob.py` writes a job file around `build.py`; a Warden of this checkout ran on the pipe
  `\\.\pipe\warden.mspdbsrv-probe` with a budget of 8.
- Toolsets: Visual Studio 18's 14.52.37025 (x64) and 14.44.35207 (x64), and Visual Studio
  2022's 14.44.35207 (x86, `vcvars32.bat`, which is what win32-project builds with).
- Every run's output is in `%TEMP%\mspdbsrv-probe\out\`, the watcher's in `watch.log`, the
  trial Warden's in `warden.log`. The names below (`t1-B2`) are files and folders there.

## 1. The problem, shown

| Tried | Happened |
|---|---|
| `/Zi` alone, and `/Z7`, with no server running (`t0-zi2`, `t0-z7`) | No `mspdbsrv.exe` appeared, for `cl` or for `link /DEBUG` |
| `/Zi /FS` (`t0-fs`), and `/Zi /MP` (`t4-mp`) | `cl` started `mspdbsrv.exe -start -spawn`; it stayed after the build |
| The same under `drover run --alone` (`t1-alone`) and under the trial Warden (`t1-warden`) | The server was in the build's job object, and was gone 0.3 s after the build's process ended |
| Two jobs under Warden, A short and first, B long, both `/Zi /FS` (`t1-A`, `t1-B`) | B used A's server. A ended, the server with it, in the middle of B's `cl`. B's `cl` waited, started a server of its own four seconds later, and **passed**: 16.6 s for what takes 9 |
| The same, with A run again and again beside B (`t1-A2`, `t1-B2`) | B's `cl` **failed** when the first A ended: `f009.c(4508): fatal error C1090: PDB API call failed, error code '23': (0x000006BA)`, exit code 2 |

**What follows.**

- The failure depends on what `cl` is doing at the moment the server is ended: between two
  files it starts another, inside a write it fails. One trial of two passed. That is a failure
  that comes and goes, the worst kind.
- Outside Drover, in a session, the server `cl` started was **not** in the build's job object;
  under Drover it was. So the server tries to leave the job it is started in, and Drover's job
  objects do not let it. This was seen, not looked into.
- `link /DEBUG` of 14.52 started no server in any trial. Whether it uses one that is running
  was not determined; LNK1318 was never seen.

## 2. The endpoint

| Tried | Happened |
|---|---|
| Three builds at once, one with no variable and two with `_MSPDBSRV_ENDPOINT_=probe_e1` (`t2-default`, `t2-e1a`, `t2-e1b`) | Two servers for the three builds. `mspdbsrv -stop` with the variable set ended one, and without it the other |
| The variable names an endpoint where nothing listens, under Drover (`t2b`) | `cl` started a server for that endpoint itself, **inside the job**, and it ended with the job. The build passed |
| 14.52 and 14.44 with no variable (`t4-def-1452`, `t4-def-1444`) | Each started its own server: the default endpoint differs by toolset |
| Values for the variable (`t5-val-*`) | Dots, hyphens, a space, `/`, `:`, braces and 200 characters all worked. **A backslash gave C1902**, "Program database manager mismatch", for every file |

**What follows.**

- A value is a server: builds with one value share one, and the build that finds none starts it.
- The variable alone moves nothing out of the job. It only says which server is shared.
- `{jobdir}` cannot be the value, since it is a path. The error it gives says nothing of the
  cause.

## 3. As a service

`mspdbsrv.exe -start -spawn` started by hand does not return: the process started **is** the
server, and it prints nothing (`t2-start-*`). It takes its endpoint from the variable or from
`-endpoint NAME`; a build with the variable set found a server started with the switch
(`t3-useidle`). So the declaration that was tried is:

```json
"env": { "_MSPDBSRV_ENDPOINT_": "lanes_probe_svc" },
"services": [
  { "name": "mspdbsrv",
    "scope": "machine",
    "version": "14.52.37025",
    "run": ["C:\\...\\MSVC\\14.52.37025\\bin\\Hostx64\\x64\\mspdbsrv.exe",
            "-start", "-spawn", "-shutdowntime", "-1"],
    "ready": { "seconds": 0.5 },
    "stop": ["C:\\...\\mspdbsrv.exe", "-stop"],
    "hold": 15 }
]
```

- **`run`:** as above. The header's `env` reaches the service and its `stop`, so the endpoint
  is written once.
- **`ready`:** `seconds` only. The server prints no line, and its endpoint is not a named pipe:
  nothing of its name appeared in `\\.\pipe\`. With no `ready` at all, six jobs in a row each
  built at once and passed, and no second server appeared (`t3-race-*`); the six are not proof
  that there is no race, and half a second costs little.
- **`stop`:** `mspdbsrv -stop`, with the same variable. It ended the server within half a
  second every time. **It exits with code 1 when it stopped a server and with 0, and a line
  "server not found", when there was none.** Warden does not read that code.
- **`hold`:** any. A server that is idle costs nothing measurable.

| Tried | Happened |
|---|---|
| Jobs A (short) and B (long) declare it alike, under the trial Warden (`t3-A`, `t3-B`) | Warden started one server (ready after 0.6 s). Both builds listed it as not in their job object, and no other server appeared. It outlived A. `status` showed it held by B, then "held by no job; Warden stops it in 15 s". Warden asked it to stop 15 s after B and it stopped. B's `cl` took 8.4 s |
| `-shutdowntime 20` (`t3-useidle`) | The server left by itself 20 s after its last use |
| No `-shutdowntime` (`t3-idle2`) | The server left by itself 600 s after its last use, to the second. Before any use it had stood for 12 minutes: the time counts from the end of a use |
| `-shutdowntime -1` | Still there 19 minutes after its last use, when the probe ended it |

**What follows.**

- **It fits as built.** The service must be started with `-shutdowntime -1`, or a job that
  holds it for longer than the idle time without compiling finds it gone: Warden then says the
  service ended by itself, and the job's next `cl` starts a server inside the job, which is the
  problem again, with no error.
- **A service that is gone fails silently in the same way** for any reason: Warden ended, the
  server crashed, or the build ran `--alone` beside a job under Warden. The build passes, and
  the server it started is one that other jobs with the same endpoint now share and lose.
- **One service for each toolset** (section 4), so `version`, the endpoint's name and the path
  in `run` all carry the toolset's version, and a job file must know which toolset its build
  uses. A parameter can hold it.

## 4. What else a port must know

| Tried | Happened |
|---|---|
| `cl` 14.52 on a named endpoint served by `mspdbsrv` 14.44 (`t4-1452-on-1444`) | **C1902 for every file.** The `cl` also tried to start a server, which left at once |
| `cl` 14.44 (x64, and VS 2022's x86) on a named endpoint served by 14.52 x64 (`t4-1444-on-1452`, `t4-2022x86-on-1452`) | Passed, and started no server of its own |
| VS 2022's x86 toolset with no variable (`t4-2022x86`) | As the others: its own server, from `Hostx86\x86` |
| ninja 1.13.2 with `-j4` and the variable in ninja's environment (`t6`) | The server that appeared was the named one: the stop for the default endpoint found none, the stop for the name ended it |

- **Toolsets.** On the default endpoint each toolset has its own server. On a named endpoint
  they share, and a newer `cl` on an older server fails. An older `cl` on a newer server worked
  in two trials; Microsoft's text on C1902 does not promise it. So: **one endpoint for each
  toolset version, never one for a machine.**
- **`/Z7` is the way round** where a project can take it: no server at all, nothing to share,
  nothing to end. ide-project's `build.ninja` has `/Z7` in both `cflags` and `cxxflags` (read, not
  run), so ide-project needs nothing from this file.
- **`/FS` is the cause, not a cure.** CMake's ninja generator adds it. win32-project's
  `build/ninja-win32` manifests have `/FS` 66 times, and its `CMakeLists.txt` adds `/Zi` for
  Release and MinSizeRel (read, not run). It builds with Visual Studio 2022's `vcvars32.bat`,
  toolset 14.44.35207, so its server is `...\2022\Community\VC\Tools\MSVC\14.44.35207\bin\Hostx86\x86\mspdbsrv.exe`.
- **`cwd`.** A service keeps its `cwd` open. The trial gave the probe's folder; a port should
  give a folder that nobody needs to remove, not the checkout.
- **How the variable reaches `cl`.** Drover puts the header's `env` in the process's
  environment; ninja hands its environment to `cl`. win32-project's `tools/build.py` runs its
  steps with the environment it cached from `vcvars32.bat` and nothing else
  (`msvc_environment()`, then `subprocess.run(..., env=env)`), so the variable, like
  `MAKEFLAGS`, is dropped there. That script has to copy `_MSPDBSRV_ENDPOINT_` from its own
  environment, which is win32-project's change, in its own session.
- **The idle time counts from the end of a use.** The 14.44 server that refused the 14.52 `cl`
  was started with `-shutdowntime 60` and was still there eleven minutes later; it left 60 s
  after a 14.44 `cl` had used it once. A server that nothing has used does not leave.

## 5. The other answer: an endpoint of the job's own

`cdr-platform.md` P5 proposed it: every job has its own endpoint, so its `cl` starts its own
server, inside its own job object, and the end of a job ends only what that job used.

| Tried | Happened |
|---|---|
| A (short, again and again) and B (long), each with a plain name of its own in the header's `env` (`t5-A`, `t5-B`) | B passed in 11.4 s with a server in its own job object, while five of A's came and went |
| The same with `"_MSPDBSRV_ENDPOINT_": "{jobdir}"` | C1902 in both jobs: the backslashes |

- It needs no service, no path to `mspdbsrv.exe`, no `-shutdowntime`, and it cannot fail
  silently: there is no shared server to lose. The toolset question stays only for a job that
  builds with two toolsets, and such a job needs two names.
- It costs one start of the server for each job: the first `cl` took about 0.4 s longer.
- **It needs a name that is unique to the run.** A name written in the job file is the same for
  two runs of that file, from two worktrees say. What would do, each a small change:
  1. **A placeholder for the job's own name** without a path, such as the last part of
     `{jobdir}` (`J-20261204-195531-12528-38f7`; a name of that shape worked as a value). A new
     placeholder is a new field of the text, so a new `minor` of the spec.
  2. **Drover sets `_MSPDBSRV_ENDPOINT_` itself** for every Windows process of a job that does
     not name it, as it sets `TEMP`. Nothing for a job file to write; a line in the spec.
  3. **The project's build script makes the name,** from its own process id. No change here;
     every project does it again.

## What the session recommends

1. **ide-project:** nothing. It uses `/Z7`.
2. **win32-project, and any later project with `/FS`:** the job's own endpoint (section 5), by
   Drover setting the variable (the second way). It is the smaller mechanism, it has no silent
   failure, and no job file has to know a toolset's path. The service stays as the answer for a
   project whose builds gain from a server that stays up, and none was seen to.
3. **Until either is built,** a port can declare the service as in section 3; it works today.
   (The job's own endpoint is built since; see below.)
4. **No test was added.** What a test could hold is that MSVC behaves as it did on this day;
   the service mechanism it would lean on is already tested with the stand-in.

## What was not tried

- Whether `link` uses a running server, and LNK1318.
- `/DEBUG:FASTLINK`, `mspdbcmf.exe`, `/Zf`, precompiled headers, C++ modules.
- A service that dies under a running `cl` (the same as section 1, by what was seen there).
- Visual Studio 2019's toolset, which is installed.
- A real build of win32-project or ide-project.
- Why the server is outside a session's job object and inside Drover's.

## What was built (2026-12-04)

The owner's words: to "Which answer should a port take for mspdbsrv?", "Job's own endpoint";
to "Build it now in a worktree of its own, to be rebased onto main afterwards?", "Yes, in a
worktree". Built is the second way of section 5.

- **Drover sets `_MSPDBSRV_ENDPOINT_` for every Windows process of a job** (`run.py`, `_env`,
  beside `TEMP`), to the last part of the job's folder, such as
  `J-20261204-202532-23164-4d04`. The name is made once for a run, from the time, Drover's
  process id and four random digits, and is the same under Warden and alone.
- **What the job file says of the variable stands,** in the header's `env` or the process's,
  whatever the case of the name, and a `null` too: that process then has no variable and
  uses the endpoint all builds of its toolset share. The variable of the session that
  started Drover does not stand.
- **A service does not get it.** Warden starts a service with the header's `env` over its own
  environment, and nothing of Drover's reaches it, so a job that declares the service of
  section 3 still names the endpoint in its header, and that name then stands for its
  processes as well. Nothing had to change for that.
- **A WSL process does not get it:** its environment is handed over on the command line and
  is made of the job file's `env` and Drover's own names only.
- The wording is in `spec/job-file.md`, section 7. No field was added.
- A test in `test_drover.py` (class `Run`) holds the four things that need no MSVC: the
  variable is set for a plain process, differs between two runs of one job file, has the
  shape above and so no backslash, and gives way to the job file's.

**The check with MSVC** (`t7`, by hand, 14.52.37025; outputs in `%TEMP%\mspdbsrv-probe\out\`,
the watcher's in `watch-t7.log`, the trial Warden's in `warden-t7.log`). A Warden of the
worktree on the pipe `\.\pipe\warden.mspdbsrv-endpoint`, budget 8. Job B compiled 41 files
with `/Zi /FS` in one `cl`; job A compiled 2 and was run four times beside it. Neither job
file names the variable.

| Seen | Where |
|---|---|
| Each of the five runs had a value of its own, of the shape above | each build's first line in `t7-A\trace.log`, `t7-B\trace.log` |
| Five servers appeared, each started by a `cl`, one for each run | `watch-t7.log` |
| Each build listed its own server as in its job object, and the other job's as not in it | the traces |
| B's server lived 7.7 s, through the end of three of A's runs, and went as B ended; each of A's went as its run ended | `watch-t7.log` |
| All five runs passed; B's `cl` took 7.3 s | `t7-B.out`, `t7-A-0.out` to `t7-A-3.out` |
| No `mspdbsrv.exe` was left | `tasklist` after the trial |

**What the build corrects in the text above.** Section 5 says a name "unique to the run" was
missing; it is there now and needs nothing in a job file. "How the variable reaches `cl`" in
section 4 holds as written, and matters more: a build script that drops its environment, as
win32-project's `tools/build.py` does, loses Drover's value silently and shares the default
server again. That script's change is still win32-project's.

**Not tried:** the variable under a real ninja build inside a job (ninja handed it on in
`t6`, outside Drover); a run with `--alone` beside a run under Warden, with MSVC (the test
holds that a run alone sets the variable); two toolsets in one job.
