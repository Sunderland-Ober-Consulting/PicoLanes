# `mspdbsrv.exe` under Lanes: the probe

What Lanes does about `mspdbsrv.exe`: Drover gives every job an endpoint of its own ("What was
built", at the end). The rest of this file is the probe on a toy MSVC build that backs it, and
what follows for a port of ide-project or win32-project. The owner's choices are in
`owner-decisions.md`.

## The verdict

- **The problem is real, and narrower than `cdr-platform.md` P5 says.** Only a compile with `/FS`
  (or `/MP`, which implies it) uses `mspdbsrv.exe`. Under Drover the server is inside the job's
  job object and ends with the job; a build of another job that shares it then fails with
  `fatal error C1090: PDB API call failed, error code '23': (0x000006BA)`, or survives by luck.
- **The answer built: an endpoint of the job's own,** so that each job's `cl` starts its own
  server inside its own job object, and nothing is shared. Drover sets the name itself.
- **`mspdbsrv` as a Warden service also fits as built,** with nothing changed: two jobs that
  declared it alike used the one process Warden started, it outlived the first job, and Warden
  stopped it after its hold-on time with `mspdbsrv -stop`. It stays the answer for a project
  whose builds gain from a server that stays up; none was seen to.
- **ide-project does not need either:** it compiles with `/Z7`, which starts no server. win32-project
  does: its ninja manifest has `/FS` on every compile.

## What `mspdbsrv` is, and where each fact comes from

**From Microsoft's documentation:**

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
83803003, Peter Brett's note of 2017, Jenkins issue 9104), and each measured here, below:

- The variable `_MSPDBSRV_ENDPOINT_` names the server a tool connects to.
- The switches `-start`, `-spawn`, `-stop`, `-endpoint` and `-shutdowntime`.
- An idle server exits after 10 minutes.

## The toy

40 C files of about 400 KB each, compiled by one `cl` (`/Od`, the flags under trial, one PDB)
and linked with `/DEBUG`, under a trial Warden; a watcher noted every `mspdbsrv.exe` that
appeared or went, every 50 ms. Toolsets: Visual Studio 18's 14.52.37025 (x64) and 14.44.35207
(x64), and Visual Studio 2022's 14.44.35207 (x86, `vcvars32.bat`, which is what win32-project
builds with).

## 1. The problem, shown

| Tried | Happened |
|---|---|
| `/Zi` alone, and `/Z7`, with no server running | No `mspdbsrv.exe` appeared, for `cl` or for `link /DEBUG` |
| `/Zi /FS`, and `/Zi /MP` | `cl` started `mspdbsrv.exe -start -spawn`; it stayed after the build |
| The same under `drover run --alone` and under Warden | The server was in the build's job object, and was gone 0.3 s after the build's process ended |
| Two jobs under Warden, A short and first, B long, both `/Zi /FS` | B used A's server. A ended, the server with it, in the middle of B's `cl`. B's `cl` waited, started a server of its own, and passed late; with A run again and again, B's `cl` **failed** with C1090 |

**What follows.**

- The failure depends on what `cl` is doing at the moment the server is ended: between two
  files it starts another, inside a write it fails. It comes and goes.
- Outside Drover, in a session, the server `cl` started was **not** in the build's job object;
  under Drover it was. So the server tries to leave the job it is started in, and Drover's job
  objects do not let it. This was seen, not looked into.
- `link /DEBUG` of 14.52 started no server in any trial. Whether it uses one that is running
  was not determined; LNK1318 was never seen.

## 2. The endpoint

| Tried | Happened |
|---|---|
| Three builds at once, one with no variable and two with one value | Two servers for the three builds. `mspdbsrv -stop` with the variable set ended one, and without it the other |
| The variable names an endpoint where nothing listens, under Drover | `cl` started a server for that endpoint itself, **inside the job**, and it ended with the job. The build passed |
| 14.52 and 14.44 with no variable | Each started its own server: the default endpoint differs by toolset |
| Values for the variable | Dots, hyphens, a space, `/`, `:`, braces and 200 characters all worked. **A backslash gave C1902**, "Program database manager mismatch", for every file |

**What follows.**

- A value is a server: builds with one value share one, and the build that finds none starts it.
- The variable alone moves nothing out of the job. It only says which server is shared.
- A path cannot be the value. The error it gives says nothing of the cause.

## 3. As a service

`mspdbsrv.exe -start -spawn` started by hand does not return: the process started **is** the
server, and it prints nothing. It takes its endpoint from the variable or from `-endpoint
NAME`; a build with the variable set found a server started with the switch. So the
declaration that was tried is:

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
- **`ready`:** `seconds` only. The server prints no line, and its endpoint is not a named pipe.
  With no `ready` at all, six jobs in a row passed with no second server; that is not proof
  that there is no race, and half a second costs little.
- **`stop`:** `mspdbsrv -stop`, with the same variable. It ended the server within half a
  second every time. **It exits with code 1 when it stopped a server and with 0, and a line
  "server not found", when there was none.** Warden does not read that code.
- **`hold`:** any. A server that is idle costs nothing measurable.

| Tried | Happened |
|---|---|
| Jobs A (short) and B (long) declare it alike, under Warden | Warden started one server. Both builds listed it as not in their job object, and no other server appeared. It outlived A, and Warden stopped it 15 s after B |
| `-shutdowntime 20` | The server left by itself 20 s after its last use |
| No `-shutdowntime` | The server left by itself 600 s after its last use. Before any use it does not leave: the time counts from the end of a use |
| `-shutdowntime -1` | Still there 19 minutes after its last use |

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
| `cl` 14.52 on a named endpoint served by `mspdbsrv` 14.44 | **C1902 for every file.** The `cl` also tried to start a server, which left at once |
| `cl` 14.44 (x64, and VS 2022's x86) on a named endpoint served by 14.52 x64 | Passed, and started no server of its own |
| VS 2022's x86 toolset with no variable | As the others: its own server, from `Hostx86\x86` |
| ninja 1.13.2 with `-j4` and the variable in ninja's environment | The server that appeared was the named one |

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
- **`cwd`.** A service keeps its `cwd` open. A port should give a folder that nobody needs to
  remove, not the checkout.
- **How the variable reaches `cl`.** Drover puts it in the process's environment; ninja hands
  its environment to `cl`. win32-project's `tools/build.py` runs its steps with the environment
  it cached from `vcvars32.bat` and nothing else (`msvc_environment()`, then
  `subprocess.run(..., env=env)`), so the variable, like `MAKEFLAGS`, is dropped there, silently,
  and the build shares the default server again. That script has to copy `_MSPDBSRV_ENDPOINT_`
  from its own environment, which is win32-project's change, in its own session.
- **The idle time counts from the end of a use.** A server that nothing has used does not leave.

## 5. The other answer: an endpoint of the job's own

`cdr-platform.md` P5 proposed it: every job has its own endpoint, so its `cl` starts its own
server, inside its own job object, and the end of a job ends only what that job used.

| Tried | Happened |
|---|---|
| A (short, again and again) and B (long), each with a plain name of its own in the header's `env` | B passed with a server in its own job object, while five of A's came and went |
| The same with `"_MSPDBSRV_ENDPOINT_": "{jobdir}"` | C1902 in both jobs: the backslashes |

- It needs no service, no path to `mspdbsrv.exe`, no `-shutdowntime`, and it cannot fail
  silently: there is no shared server to lose. The toolset question stays only for a job that
  builds with two toolsets, and such a job needs two names.
- It costs one start of the server for each job: the first `cl` took about 0.4 s longer.
- It needs a name that is unique to the run and has no backslash. Drover makes one (below).

## What the session recommends

1. **ide-project:** nothing. It uses `/Z7`.
2. **win32-project, and any later project with `/FS`:** the job's own endpoint, which Drover
   sets. win32-project's `tools/build.py` has to pass the variable through (section 4).
3. **A project whose builds gain from a server that stays up** can declare the service as in
   section 3.
4. **No test holds MSVC's behaviour;** the service mechanism is tested with a stand-in.

## What was not tried

- Whether `link` uses a running server, and LNK1318.
- `/DEBUG:FASTLINK`, `mspdbcmf.exe`, `/Zf`, precompiled headers, C++ modules.
- A service that dies under a running `cl` (the same as section 1, by what was seen there).
- Visual Studio 2019's toolset, which is installed.
- A real build of win32-project or ide-project.
- Why the server is outside a session's job object and inside Drover's.

## What was built

Since release 0.9.2.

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
  processes as well.
- **A WSL process does not get it:** its environment is handed over on the command line and
  is made of the job file's `env` and Drover's own names only.
- The wording is in `spec/job-file.md`, section 7. No field was added.
- A test in `test_drover.py` (class `Run`) holds the four things that need no MSVC: the
  variable is set for a plain process, differs between two runs of one job file, has the
  shape above and so no backslash, and gives way to the job file's.

**Checked with MSVC** (14.52.37025) under a trial Warden: job B compiled 41 files with
`/Zi /FS`, job A compiled 2 and was run four times beside it, neither naming the variable.
Each run had its own value and its own server, in its own job object; each server went as its
run ended; all five runs passed; no `mspdbsrv.exe` was left.

**Not tried:** the variable under a real ninja build inside a job (ninja handed it on outside
Drover); a run with `--alone` beside a run under Warden, with MSVC (the test holds that a run
alone sets the variable); two toolsets in one job.
