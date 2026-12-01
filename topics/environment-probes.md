# Environment probes: facts a machine-wide job server rests on

Measured 2026-11-27 on this machine (Windows 10 Pro 19045.7846, 16 logical processors, WSL 2 Ubuntu 24.04), from a
Claude desktop app session, by small experiments that each ran for seconds. Every row says how it is known:
**measured** (seen in a run described in the row), **inferred** (reasoned from measured facts or flags, not seen),
**read** (from a file), or **untested**.

**Summary**
1. A session's processes sit in the app's job, which forbids breakaway and has no kill-on-close; a child can still make
   its own nested job and read CPU time and process lists from it, grandchildren included.
2. WMI `Win32_Process.Create` and `explorer.exe` (through a `.vbs` association) start processes outside the app's job.
   Inside the app only new files under `%LOCALAPPDATA%` and `%APPDATA%` are redirected; `%TEMP%`, `C:\ProgramData` and
   the profile root are shared.
3. Named pipes, TCP on 127.0.0.1 and AF_UNIX socket files in `%TEMP%` all connect across the app boundary both ways. A
   pipe server gets the client's pid and can wait on it. A killed client's connection is seen closed at once (pipe, TCP, AF_UNIX).
4. WSL is in NAT mode. A Linux process cannot reach a Windows server on 127.0.0.1, and AF_UNIX files on `/mnt/c` do
   not cross. What works: Windows to a WSL server on 127.0.0.1, and stdin/stdout channels in both directions (interop
   relay, `wsl.exe` pipes). A job on `wsl.exe` does not see Linux CPU time.
5. The projects' ninja is 1.12.1, which has no jobserver client. VS 18's ninja 1.13.2 has one: on Windows it reads a
   named semaphore from `MAKEFLAGS`, and that works with a semaphore created outside the app. Tokens held by a killed
   ninja are lost.

Probe scripts are in `%TEMP%\claude\5623d7cf71bc3a8e\d79d148f-71a2-427d-92f5-7daa4250f25e\scratchpad\probes\` and
`%TEMP%\envprobe\`. Unless a row names another interpreter, Python means `%USERPROFILE%\AppData\Local\Python\pythoncore-3.14-64\python.exe`
run by full path. Job details come from `QueryInformationJobObject(NULL, ...)`, which describes the process's
innermost job. "Inside" means started from this session's Bash or PowerShell tool. "Outside" means started through
WMI unless a row says otherwise.

## 1. The session's own process context

| Run | Seen | How known |
|---|---|---|
| Ancestry of a Bash-tool process (`ancestry.py`, `Win32_Process` + `IsProcessInJob` + `GetPackageFullName`) | python ← bash ×3 ← `claude.exe` (Claude Code 2.1.330 under `%APPDATA%\Claude\claude-code`, **no package identity**) ← `Claude.exe` utility ← `Claude.exe` (package `Claude_6.28899.6.0_x64__pzs8sxrjxfjjc`) ← `explorer.exe`. Every one of them is in a job, explorer included | measured |
| `info.py` from the Bash tool: `IsProcessInJob`, extended limits, token | In a job. Innermost job's limit flags **0x0**: no `BREAKAWAY_OK`, no `SILENT_BREAKAWAY_OK`, no `KILL_ON_JOB_CLOSE`. Not an app container, medium integrity (0x2000), no package identity | measured |
| `jobpids.py` (JobObjectBasicProcessIdList on that job) | 31 processes: 15 `claude.exe`/`Claude.exe` (the app's main process among them), bash, conhost, and other sessions' tools (curl, sed, grep). This is the app's job, shared by every session of the app. Accounting showed 43,022 processes started in its lifetime | measured |
| Same from the PowerShell tool | Innermost job differs: 6 processes (the Claude Code CLI 6228, cmd, powershell, conhost, python), with flags `BREAKAWAY_OK`. It is nested inside the app's job | measured |
| `py -3.14 info.py`, and `python info.py` (the WindowsApps alias of Python install manager) | Each launcher puts the real `python.exe` in a job of its own: 1 process, flags `KILL_ON_JOB_CLOSE | SILENT_BREAKAWAY_OK` (0x3000). `py -3.14t` is the same | measured |
| `Popen(..., CREATE_BREAKAWAY_FROM_JOB)` from a Bash-tool python | Refused: `WinError 5`, access denied | measured |
| The same from a PowerShell-tool python (`breakaway.py`) | CreateProcess succeeds. The child's grandchild reports an innermost job with flags 0x0 and 24 processes, which is the app's job. Breakaway only leaves the CLI's inner job | measured |
| `nested.py`: `CreateJobObject`, set `KILL_ON_JOB_CLOSE`, start a child suspended, `AssignProcessToJobObject`, `NtResumeProcess`. The child burns 0.5 s CPU and starts a grandchild that burns 1.0 s | All calls succeed (nested jobs). During the run, the pid list holds child **and grandchild**, 2 active. Afterwards: 0 active, 2 total, CPU 1.547 s (user plus kernel). `IsProcessInJob(child, ourjob)` is true | measured |
| Closing the only handle to that job while a sleeper is in it | Sleeper ended 2 ms after `CloseHandle`, exit code 0 | measured |

## 2. Getting outside the app

| Run | Seen | How known |
|---|---|---|
| WMI: PowerShell `Invoke-CimMethod Win32_Process Create`, running python with `info.py`, `mark.py`, `ancestry.py` | ReturnValue 0. The parent is `WmiPrvSE.exe`. The process is in a job, but **not** the app's (checked with `injobcheck.py` against the app job's pid list). Its innermost job has flags `BREAKAWAY_OK | SILENT_BREAKAWAY_OK` (0x1800) and about 124 processes: chrome, smartgit, WindowsTerminal, the `Claude.exe` processes, and other desktop programs, but not `explorer.exe`. Who owns that job is unknown. Session 1, medium integrity, not an app container | measured |
| A WMI-started python's environment | `LOCALAPPDATA=%USERPROFILE%\AppData\Local`, `TEMP=%USERPROFILE%\AppData\Local\Temp`, same as inside (the env strings are the same on both sides; only file access differs) | measured |
| `explorer.exe <file>.vbs`; the vbs does `WScript.Shell.Run python ...` hidden | Runs outside the app's job, in the same 0x1800 job as WMI's. Depends on the `.vbs` file association and leaves no window | measured |
| `Shell.Application.ShellExecute` from PowerShell | Runs in-process: the child's parent is powershell, still in the app's job. Not a way out | measured |
| A WSL interop child, with WSL started by a `wsl.exe` that was itself started through WMI | Outside the app's job (0x1800 job). See 4c | measured |
| Task Scheduler, services, `runas` | not run: each needs a persistent change or a prompt | untested |
| Markers: `mark.py write inside` from Bash, `mark.py write outside` through WMI, then `mark.py look` from each side, in `%LOCALAPPDATA%`, `%APPDATA%`, `%TEMP%`, `C:\ProgramData`, `%USERPROFILE%` and a new folder under `%LOCALAPPDATA%` | **Redirected inside: `%LOCALAPPDATA%` and `%APPDATA%`** (new files and new folders). The inside files land in `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local\` and `...\LocalCache\Roaming\`. **Not redirected: `%TEMP%` (though it lies under `%LOCALAPPDATA%`), `C:\ProgramData`, the profile root.** The outside sees only real files. The inside sees the union of real and package files | measured |
| An outside process reading the package folder by its real path | It sees the inside markers there | measured |
| `cow.py`: outside creates `%LOCALAPPDATA%\envprobe-cow.txt` and `envprobe-both.txt`; inside appends to the first and overwrites the second; outside appends again; each side reads | A file that already exists at the real path is read and written **in place** from inside: no copy goes to the package folder, and each side sees the other's writes. Only files the inside creates are redirected | measured |
| `%LOCALAPPDATA%\tbbroker` from each side | Inside: `tbbroker.exe`, `.old-…`, `tblaunch-broker-….exe` and logs. Outside: `tbbroker.log` and `tbbroker.log.1` only. This matches `topics/tbbroker.md` | measured |
| Deleting from inside (`mark.py clean`) | It removes both real and package copies from the union view | measured |
| Would a WMI- or explorer-started process survive the app closing? | Probably yes. It is not in the app's job, and the job it is in has no `KILL_ON_JOB_CLOSE`. The app was not closed | inferred |
| Would a process inside the app's job survive? | Unknown. The app's job has no `KILL_ON_JOB_CLOSE`, so the last handle closing would not kill it, but the app may terminate the job or its tree on exit. ide-project's README says such processes end with the app | inferred / untested |

## 3. One endpoint for both sides

`run3.py` started an `endpoint.py` server on one side and a client on the other. The client did 200 round trips of a
5-byte line, then slept; the orchestrator then ran `taskkill /F` on it. Times are `time.time()` in each process.
The close latency counts from the moment taskkill.exe was *started*, so it includes taskkill's own start-up (about 60 to 70 ms).

| Transport | Server outside, client inside | Server inside, client outside | Kill seen by server | How known |
|---|---|---|---|---|
| Named pipe `\\.\pipe\envprobe-ep` (byte mode, default security) | connects; RTT median 26 µs, p90 35 µs | connects; 26 / 30 µs | `ReadFile` error 109 (broken pipe) 75 ms and 71 ms after taskkill started | measured |
| Pipe: `GetNamedPipeClientProcessId`, then `OpenProcess(SYNCHRONIZE|PROCESS_QUERY_LIMITED_INFORMATION)` and wait | pid correct, open succeeds | same | the process handle signalled about 1 ms after the broken pipe | measured |
| TCP 127.0.0.1:47811 | connects; 42 / 61 µs | connects; 36 / 55 µs | `recv` WSAECONNRESET 10054, 65 ms and 66 ms after | measured |
| AF_UNIX file `%TEMP%\envprobe\ep.sock` (winsock through ctypes, since Windows CPython has no `socket.AF_UNIX`, in 3.13, 3.14 or 3.14t) | connects; 30 / 40 µs | connects; 32 / 46 µs | `recv` 10054, 74 ms and 73 ms after | measured |
| AF_UNIX file under `%LOCALAPPDATA%\envprobe-dir\` | server outside, client inside: connects | server inside: the client fails with 10061. The socket file went to the package folder; the outside found a stale real file | measured |
| Path length | `sockaddr_un` holds 108 bytes; the scratchpad path (119) did not fit | | | measured |
| TCP: finding the client's pid from the server | | | | untested (would need `GetExtendedTcpTable`) |

## 4. WSL to Windows and back

| Run | Seen | How known |
|---|---|---|
| `wsl --version` | WSL 3.0.5.0, kernel 6.18.58.1-1, WSLg 1.0.79, Windows 10.0.19045.7846 | measured |
| `wsl --status`, `wsl -l -v` | default Ubuntu-24.04, version 2, state Stopped before the probes started | measured |
| `wslinfo --networking-mode`; `.wslconfig` | `nat`; `.wslconfig` is `[wsl2] memory=8GB` only. `/etc/wsl.conf`: `systemd=true` | measured / read |
| Inside WSL: `nproc`, `id -u`, route, resolv.conf | `nproc` 16. **Default user is root (uid 0).** eth0 172.26.120.44/20, default route and nameserver 172.26.112.1 | measured |
| a. Windows `tcps.py` on 127.0.0.1:47812; WSL `tcpc.py` to `127.0.0.1`, `localhost`, `172.26.112.1` | 127.0.0.1 and localhost: ECONNREFUSED (111). The host address: times out after 3 s. A Windows client to the same server connects (41 µs) | measured |
| b. WSL `tcps.py` on 127.0.0.1:47813; Windows `tcpc.py` to 127.0.0.1, holding 60 s and pinging every 10 s | Connects (localhost forwarding) on the first try 1 s after start; RTT 163 to 170 µs; held 60 s with all pings answered (390 to 680 µs each). `::1` refused | measured |
| b. Windows client killed by `taskkill /F` | The WSL server saw a clean EOF (not a reset) 136 ms after taskkill started | measured |
| c. WSL `relay.py` starts `/mnt/c/.../python.exe -u wecho.py` and talks over stdin/stdout | Start to first line 94 to 102 ms (VM already running); RTT 127 to 144 µs | measured |
| c. Job of the interop child | When the session's `wsl.exe` was started inside the app: in the **app's job** (flags 0x0). When `wsl.exe` was started through WMI: outside it (0x1800). So the interop child follows the `wsl.exe` that started the Linux session | measured |
| c. From inside `unshare -n` (as root) | Interop still works: only `lo`, which is down, yet `python.exe` starts and answers (99 ms, 135 µs). It goes over the `/run/WSL/*_interop` AF_UNIX socket. TCP to 127.0.0.1 from the namespace: network unreachable | measured |
| c. `kill -9` of the Linux relay | Its Windows child got EOF and ended within 0.3 s (polled with `tasklist.exe`; wecho exits on EOF by design) | measured |
| d. Windows `p4d.py`: `Popen(["wsl.exe","-d","Ubuntu-24.04","--","python3","-u","lecho.py"])` with piped stdin/stdout | Start to first line: 2,436 ms with the VM stopped, 67 ms with it running (an earlier cold `wsl.exe` call took 5.4 s in all). RTT 129 to 138 µs. Still answering after 2 s idle. Closing stdin gives the Linux side EOF and `wsl.exe` exits 0 | measured |
| d. `taskkill /F` of that `wsl.exe` | The Linux process was gone 1 s later (`kill -0` fails) and logged no EOF, so it was killed rather than told | measured |
| d. holding it for a minute or more | not held longer than 2 s | untested |
| e. Windows AF_UNIX server at `%TEMP%\envprobe\ep2.sock`, WSL client to `/mnt/c/.../ep2.sock` | WSL sees a 0-byte regular file; connect ECONNREFUSED | measured |
| e. WSL server binding `/mnt/c/.../ep3.sock` | `bind` fails: EOPNOTSUPP (95) | measured |
| CPU: `p4cpu.py` puts `wsl.exe` in a job of its own, then runs a 2-thread, 4 s CPU burn in Linux | Job accounting: **0.062 s**, 4 processes total. Linux side: `os.times` 4.01 s; the cgroup `cpu.stat` delta 4.01 s | measured |
| CPU: `vmmem` | Visible to `Get-Process`, but `TotalProcessorTime` comes back empty (not readable from a medium-integrity process) | measured |
| CPU: cgroup | Processes started by `wsl.exe --` are in the cgroup `/non-systemd`, so its `cpu.stat` mixes every such session. Per-process figures (`/proc/<pid>/stat`, `os.times`, `getrusage`) work | measured (the mixing is inferred from the name) |
| Windows server reached by WSL through a relay that then holds a pipe or TCP connection to the server | the parts each work (4c with section 3) | inferred; the whole chain untested |

## 5. ninja

How the projects find it [read]:
- ide-project: `build-impl.bat` runs `ninja` from `PATH`, as set by `tools\msvc-env.bat`, which calls VS 2022's
  `vcvarsall.bat` (`tools\vcvars.py:33-36`). The cached environment (`build\vcvars-cache.json`) puts
  `...\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja` on `PATH`.
- win32-project: `tools\build.py:26-28` names `NINJA_DIR` under VS 2022. `build\ninja-win32\CMakeCache.txt` has
  `CMAKE_MAKE_PROGRAM` = VS 2022's `ninja.exe`.

The search covered `C:\Program Files*`, `C:\msys64`, `%USERPROFILE%\AppData`, `O:\wc` and `D:\`. It found no ninja on `PATH` and no `ninja` Python package in 3.13, 3.14 or 3.14t.

| Binary | `--version` | `-j` default in `--help` | Jobserver evidence | How known |
|---|---|---|---|---|
| `C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe` (**the one ide-project and win32-project use**) | 1.12.1 | 18 | No jobserver strings (only `CreateSemaphoreExW`). With `MAKEFLAGS=-j8 --jobserver-auth=<sem with 0 tokens>` it ran 6 one-second edges in 1.1 s, so it ignores the jobserver | measured |
| `C:\Program Files\Microsoft Visual Studio\18\Community\...\CMake\Ninja\ninja.exe` | 1.13.2 | 18 | Strings: `MAKEFLAGS`, `--jobserver-auth=`, `--jobserver-fds=`, `fifo:`, `OpenSemaphoreA`, `ReleaseSemaphore`, `jobserver-win32.cc`, "Jobserver mode detected". The Windows form is a **named semaphore** whose name follows `--jobserver-auth=` in `MAKEFLAGS` | measured |
| same, run with a semaphore (`jstest.py`, `jskill.py`) | | | 0 tokens: 6.2 s (serial: one implicit slot). 2 tokens: 2.1 s (3 at a time). It prints `ninja: Jobserver mode detected: ...`. An explicit `-j6` on the command line overrides the jobserver (1.1 s with 0 tokens) | measured |
| same, semaphore created by a WMI-started (outside) process, ninja inside the app | 1 token, 6 one-second edges: 3.1 s. The name is shared across the app boundary | measured |
| same, `taskkill /F /T` of ninja mid-build | Semaphore started with 3; ninja held all 3; **after the kill the count stayed 0**. Tokens held by a killed client are not returned | measured |
| `C:\Program Files\Wolfram Research\Wolfram\15.0\SystemFiles\Components\WSMCore\bin\ninja.exe` | 1.13.1 | 18 | Same jobserver strings as 1.13.2 (no `fifo:` or `--jobserver-auth=` literal found). No project refers to it | measured (strings) / inferred (not used) |

## 6. Runtimes at hand

| Item | Seen | How known |
|---|---|---|
| Node.js | v24.22.3, `C:\Program Files\nodejs\node.exe`; `availableParallelism()` 16 | measured |
| `py -0p` | `3.14t *` `%USERPROFILE%\AppData\Local\Python\pythoncore-3.14t-64\python3.14t.exe`; `3.14` `...\pythoncore-3.14-64\python.exe`; `3.13` `%USERPROFILE%\AppData\Local\Programs\Python\Python313\python.exe` | measured |
| 3.14t | 3.14.4 free-threading build, `sys._is_gil_enabled()` False, `os.cpu_count()` 16 | measured |
| `python` / `python3` / `py` on PATH | `py` is `%LOCALAPPDATA%\Programs\Python\Launcher\py.exe` (first on PATH). `python` is the Python install manager's WindowsApps alias, giving 3.14.4. Both wrap the interpreter in a kill-on-close job (section 1) | measured |
| C compiler without a VS environment script | `C:\msys64\mingw64\bin\gcc.exe` (MSYS2 gcc 16.2.0, not on PATH) builds and runs a hello world. MSVC `cl.exe` by full path fails: `C1034: stdio.h: no include path set`. No standalone LLVM. VS 2026 (18.12.1) and VS 2022 (17.14.45) are installed; dotnet SDKs 9.0.321 and 11.0.100 | measured |
| WSL | python3 3.12.3 (`/usr/bin/python3`), node v22.23.3 (`/usr/local/bin/node`), gcc 13.3.0 (`/usr/bin/gcc`) | measured |

## Surprises

- The app's job (flags 0x0) holds every session's processes and the app itself, and it has no kill-on-close. The
  Claude Code CLI adds a second job, which allows breakaway, around the PowerShell tool only. Breaking away from it
  lands a process back in the app's job.
- `py.exe` and the `python` alias each wrap the interpreter in a kill-on-close job of their own. A client started as
  `py -3.14t x.py` dies when its launcher does.
- WMI- and explorer-started processes are in a job too: a large, unnamed one that allows breakaway and holds most desktop
  programs and the `Claude.exe` processes.
- Redirection covers only files the app creates. A file that already exists at the real path under `%LOCALAPPDATA%`
  is shared both ways. `%TEMP%` is not redirected at all, though it sits under `%LOCALAPPDATA%`.
- A Windows process started from WSL over interop takes the job of the `wsl.exe` that opened the Linux session, not
  that of the VM. Interop works inside a network namespace that has no network.
- WSL's default user is root.
- Windows CPython (3.13, 3.14, 3.14t) has no `socket.AF_UNIX`, though Windows supports it. Winsock through ctypes works.
- ninja 1.13.2's jobserver works on Windows with a plain named semaphore, but loses its tokens when killed. The
  projects use 1.12.1, which has no jobserver.

## 7. Two probes for Warden (2026-12-01)

Design-server 12b asked for both before anything was built on them. The owner's word: "Yes, probe".
The session ran them itself, not an agent: each was one short script. Python 3.14.4; the scripts
are `probe_rename.py`, `probe_kill.py`, `probe_victim.py` and `probe_killer.py` in the session's
scratchpad under `%TEMP%\claude\`.

### 7a. May a process outside the app end one inside it? Yes

Two processes were started inside the app, from the Bash tool. A third was started outside it
through WMI (section 2) and called `OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE)` and
`TerminateProcess` on each.

| Inside the app | From outside | How sure |
|---|---|---|
| A plain python that sleeps | Opened and ended; its parent saw the exit code the outsider gave | measured |
| A python that put itself in Drover's job object (`drover.run.contain`) and started a child | Opened and ended. The child ended with it, within the 5 s it was watched: the job object does its work when Drover is ended from outside too | measured |

- The outsider's parent was `WmiPrvSE.exe` and its `LOCALAPPDATA` was the real one. That it was
  outside the app's job was not checked again; section 2 measured it for a process started this
  way.
- **Not measured:** a process started by a logon task. It would run as the same user at the same
  integrity level as the WMI-started one, so the same answer is expected (inferred).
- So Warden may end a Drover whose connection is gone and that does not exit (owner, 2026-11-29:
  "Yes, after a grace"), and ending Drover ends everything the run started.

### 7b. Can a directory be renamed while something below it is open? No

A directory `u-1\sub` under `%TEMP%`; something held below `sub`; then `os.rename` of `u-1`, and
then `shutil.rmtree` of the whole.

| Held below the directory | Rename | Remove |
|---|---|---|
| Nothing | ok | ok |
| A file open with Python's `open()`, same process | refused, WinError 5 | refused, WinError 32 |
| A file open with every share flag, `FILE_SHARE_DELETE` too | refused, WinError 5 | ok |
| A file open in a child process | refused, WinError 5 | refused, WinError 32 |
| A child process whose current directory is below | refused, WinError 5 | refused, WinError 32 |
| A child process whose program file is below | ok | refused, WinError 5 |

- **Any open file below a directory, and any process whose current directory is below it, stops
  the rename**, with "access denied" and not "in use".
- A running program's own file does not stop the rename; it stops the removal.
- So design-server 8.1 holds as it guessed: the temporary root can be renamed aside only when
  nothing is alive below it, and a refused rename says that something is. The error does not say
  what.
- All on one volume, C:, NTFS. Not tried: another volume, a file mapped into memory, WSL's side.

## Cleanup

All marker and test files outside `%TEMP%` were removed. An outside listing afterwards showed none in `%LOCALAPPDATA%`,
`%APPDATA%`, `C:\ProgramData`, the profile root or the package folder. `/tmp/envprobe-*` in WSL was removed.
Afterwards no `python.exe`, `wsl.exe`, `ninja.exe` or `wscript.exe` process was left, and no probe process in WSL.
The probe scripts and two stale socket files remain under `%TEMP%`. The probes started the WSL VM, which was Stopped
before; it stops by itself when idle.
