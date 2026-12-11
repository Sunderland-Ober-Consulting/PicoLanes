# Shared services: one definition for every project

**As built:** stage 1, for tbbroker (section 6, since release 0.10.2) and the LLVM cache
server (section 7, since release 0.11.5; its holder at `lease-v6-t4-2` since release
0.11.6, at `lease-v6-t4-3` since the release after 0.17.3). tbbroker's holder is at
`broker-hold-2` since the release after 0.17.3. Both new versions wait for a pipe whose
every instance is busy, as the earlier ones meant to and did not (the review of 0.17.2,
PL-2). Stage 2 is not built. The contract is `spec/shared-services.md`.

A service that several repositories use is defined here once, with every program it needs,
so that their job files do not carry mismatched or differently named entries, and so that
nothing needs seeding on another machine or for another user. A job file may still declare
servers of its own. The owner's words are in `owner-decisions.md`.

## 1. What a mismatch does

Warden tells services apart by name, scope and `version` (`spec/job-file.md` section 6b).
Every job file carries its own whole declaration, so nothing makes two projects agree.

| Two job files differ in | What happens |
|---|---|
| the name | Two services. For the cache server: two lease holders on one server. The one that started the server ends it with its service, under the other's build, which fails. The lanes count twice |
| the `version` | The later job waits until every job that uses the earlier service has gone |
| the content, with one `version` | The first declaration stands, silently. The other job is told in `welcome`, and Drover does nothing with that |
| nothing, but neither says `version` | They differ still, in `cwd`, which is each job file's folder: the later job waits |

## 2. What the projects have

- **tblaunch's job files** (wsl-project, `jobs/landing.job.json` and
  `jobs/beta-recheck.job.json`, in the main checkout and in the worktree
  `wsl-project-tbLaunch`) are the only ones that declare services. The worktree's take the
  shared `tbbroker` declaration and the shared `llvm-cache` declaration at `lease-v6-t4`.
  The main checkout's still run tblaunch's own holders (`node tools/broker-hold.mjs`,
  `tools/llvm-hold.mjs`) under the same names and versions.
- **wsl-project's other job files** (`linux/batch/*.job.json`) declare no service, though
  their tests take broker leases.
- **vitest-project** declares no service. It may come to use the broker, for private-desktop testing.
- **The docs repository** has no job file. Its tools start the broker and take a cache
  lease by themselves.
- **The cache server's library**, `llvm-cache.mjs`, has its master in wsl-project's
  `tools/llvm-cache` and is copied byte for byte into wsl-project's `linux/vendor` and the
  docs repository. The holder here does not use it.
- **tbbroker** is one program, `tbbroker.exe`, 231 KB, built from the docs repository with a
  twinBASIC IDE, installed at `%LOCALAPPDATA%\tbbroker\tbbroker.exe`; wsl-project and ide-project
  each carry a copy and put it there if none is installed. Its pipe is
  `\\.\pipe\tbbroker-<user>`. `tbbroker start` looks before it starts one. It has no idle
  exit, by the owner's choice (`topics/tbbroker.md`).
- **The twinBASIC install** is found by every tool the same way: `--ide`, then `TB_IDE`,
  then the newest `twinBASIC_IDE_BETA_<n>` on the Desktop (the docs tools from BETA 1007,
  tblaunch from 1010). tbLaunch's job file adds `TB_BETA` for an exact one.

## 3. The design

### 3.1 Where a shared service lives

A folder for each, in this repository, shipped with the submodule at the project's tag:

```
services/
  llvm-cache/   service.json   hold.py
  tbbroker/     service.json   hold.py   tbbroker.exe (a copy)   VENDORED.md
  hashes.json   for each service and version, the hash of its folder
spec/shared-services.md        the contract: each service, what it needs, what it does
```

`service.json` is a declaration of section 6b, whole, with one placeholder, `{here}`, for
its own folder:

```json
{ "name": "llvm-cache",
  "run": ["python", "{here}\\hold.py", "4"], "cwd": "{here}",
  "scope": "machine", "version": "lease-v6-t4-3",
  "ready": { "line": "\"serverPid\"" }, "hold": 15,
  "lanes": 4, "busy": "start" }
```

Everything a shared service's program needs is in its folder. It reaches into no project.

### 3.2 How a job file gets one

- **Stage 1, built, no code:** the job file copies the declaration from
  `spec/shared-services.md`, with `run` pointing into its own `modules/Warden/services/...`.
  The `version` is what makes two projects' copies one service, so the paths may differ.
- **Stage 2, not built, a new version of the text:** the job file names it,

  ```json
  "services": [ { "shared": "llvm-cache" }, { "shared": "tbbroker" },
                { "name": "my-own-server", "run": ["..."] } ]
  ```

  and Drover reads `services/<name>/service.json` from its own checkout, fills `{here}`
  and sends Warden the whole declaration. **Warden does not change.** A whole declaration
  of the job file's own stays what it is, beside the shared ones.

### 3.3 What keeps the definitions one

- A job file that names a shared service can change nothing in it.
- **A changed definition changes its `version`.** `test_shared_services` keeps, for each
  `version`, a hash of the definition and its programs (`services/hashes.json`), and fails
  when they change under one `version`.
- **Two pins, two definitions:** they then differ in `version`, and the later job waits
  until the earlier service's jobs are gone. Slow, and nothing breaks.
- A whole declaration in a job file under a shared service's name is the drift this is
  meant to end. Stage 2's checker would say so.

### 3.4 The two services

**`llvm-cache`.** `hold.py` finds the install, takes the cache server's start lock, uses
the server that is there or starts one with four threads, prints its line, and lets go when
its standard input ends or the server goes. Four threads, four lanes, `"busy": "start"`, a
hold of 15 s (`topics/llvm-cache.md` section 8f, `topics/services.md`). Section 7.

**`tbbroker`.** `hold.py` connects to the user's broker, starts one with `tbbroker.exe
start` if none answers, prints its line, and leaves when its standard input ends or the
broker goes away. No lanes. Warden runs outside the Claude app, so a broker it starts sees
the real `%LOCALAPPDATA%`, not the app's copy. Section 6.

## 4. The rules

The owner's word on the draft: "Everything stands" (`owner-decisions.md`).

1. **Stage 1 first, then stage 2.**
2. **The names are tblaunch's:** `llvm-cache` and `tbbroker`. `tbbroker` is at tblaunch's
   version, `broker-hold-1`; `llvm-cache` was at tblaunch's `lease-v6-t4` and is now at
   `lease-v6-t4-2`, which parts from it (section 7).
3. **The programs are holders in Python,** standard library only, nothing beyond what
   Drover needs. They are temporary: the owner writes the executables that are to replace
   them, in another session.
4. **`tbbroker.exe` is carried here,** the docs repository's built executable, kept current
   by the owner, and run from a copy of this repository's (section 6).
5. **The cache server's install is found, not named:** `TB_IDE`, else the newest on the
   Desktop. Every install since 1005 shares the server's pipe, so the install decides only
   which program is started when none is there.
6. **Threads and lanes are fixed in the definition** at four. Another count is another
   `version`, by a release here, not by a job file.
7. **Stage 2's word is `"shared"`,** an entry of the `services` list with that one member.
8. **Stage 2's checker refuses** a whole declaration under a shared service's name, and
   does not only warn.
9. **`scope` stays `machine`** for both, though the broker's pipe is the user's: Warden is
   the user's too.

## 5. Open

- **A broker the service started stays** after the service and after Warden: `tbbroker
  start` starts it outside the service's job, and it runs until logoff (section 6).
- **A cache server the holder started ends with the service,** 15 s after the last job,
  also if a run outside Warden still uses it.
- **Which install starts the server** when two projects want different BETAs: the first.
- **The master copies stay where they are.** A change to the broker is made in the docs
  repository and copied here, with a new `version` if it changes what the service does.
- **Not looked at:** ide-project and win32-project; the docs repository's own tools, which start
  both by themselves and are not under Warden.

## 6. As built: tbbroker, stage 1

| File | What it is |
|---|---|
| `services/tbbroker/tbbroker.exe` | The docs repository's `scripts/broker/Build/tbbroker_win32.exe`, 231,424 bytes, SHA-256 `f955c7f6...38d3`: the same file wsl-project and ide-project carry |
| `services/tbbroker/hold.py` | The holder, standard library only |
| `services/tbbroker/service.json` | The declaration, with `{here}` |
| `services/tbbroker/VENDORED.md` | Where the executable comes from; the owner keeps it current |
| `services/hashes.json` | For each service and `version`, the hash of its folder |
| `spec/shared-services.md` | The contract, with the declaration a job file copies |
| `python/tests/test_shared_services.py` | Its tests |

- **The executable is not installed into `%LOCALAPPDATA%\tbbroker`.** The holder copies it
  to `%LOCALAPPDATA%\Lanes\tbbroker\tbbroker-<hash>.exe` and runs that, so a running broker
  locks no file of a checkout and no other tool's installed copy is touched.
- **The name, the version and the `ready` line are tblaunch's.** The holder's line has one
  member more, `started`.

**What the holder does** (`hold.py`): connects to `\\.\pipe\tbbroker-<user>`, or the pipe
`--pipe` names; if nothing answers, runs `tbbroker.exe start` from the copy with the options
it was given; says `hello` and checks protocol 1; prints the line; then leaves with code 0
when its standard input ends and with code 1 when the broker goes away. It never stops a
broker; one it started runs until logoff.

**Tested** on the real broker on a pipe and desktop names of the tests' own; tried under a
trial Warden. **Not tried:** the default pipe, the user's real broker; `--alone`; a broker
of another program (tblaunch's built-in one) found by the holder.

**The session's own, for the owner to read:**

1. The copy runs from `%LOCALAPPDATA%\Lanes\tbbroker`, named with the first 16 digits of
   its hash. Old copies there are not removed.
2. The holder's exit codes, 0, 1 and 2, and its line's new member `started`.
3. The holder passes its other arguments to `tbbroker start`; the definition gives none, so
   a broker it starts has the broker's defaults.
4. `services/hashes.json` and the rule of its test: a text file counts with LF line ends,
   and `__pycache__` does not count.
5. In `service.json` the command is `python`, as in the projects' job files, not
   `WARDEN_PYTHON`.
6. The wording of `spec/shared-services.md`, among it that a job file "changes nothing but
   the path".

## 7. As built: the LLVM cache server, stage 1

The definition points to the newest twinBASIC on the system, on the user's Desktop. The
owner's executable that is to carry it is not there yet; the holder stands in for it.

| File | What it is |
|---|---|
| `services/llvm-cache/hold.py` | The holder, standard library only |
| `services/llvm-cache/service.json` | The declaration, with `{here}` |
| `python/tests/fixtures/cacheserver.py` | A stand-in for the server, for the tests |
| `python/tests/test_shared_services.py` | Its tests (`LlvmCache`) |

**What the holder does** (`hold.py [threads] [--install FOLDER]`):

- **finds the install:** `--install`, else the folder of the IDE `TB_IDE` names, else the
  newest `twinBASIC_IDE_BETA_<n>` on the Desktop (as Windows names that folder) that has
  `bin\twinBASIC_win64.exe` and whose compiler DLL names a cache pipe;
- **reads the pipe's name** from that DLL, as the lease library does;
- **registers if the pipe is there,** else takes the starters' lock, looks again and
  starts `twinBASIC_win64.exe --threads=<n> --keepalive=0 --cache=1` with no window, as
  its own child, suspended, in a job object of the holder's own that ends it when its one
  handle closes, and then lets it run (`hold.py`, `job`, `bind`). So the server ends with
  the holder also where `python` is the install manager's launcher (`llvm-cache.md`
  section 8h);
- **registers itself,** not a process of its own beside it as the library does: the
  server counts the registered process, and the holder is one that ends when asked;
- **prints** `{"pipe", "serverPid", "holderPid", "started", "install", "threads"}`;
  `threads` is null when it found the server, whose threads are its starter's;
- **leaves** with code 0 when its standard input ends, and with code 1 when the server's
  process ends, which it watches as a process. A server it cannot watch it holds on to.

**Its lock's pipe is made for any number of instances.** Made for one, Node's starter
(`llvm-cache.mjs`, `takeLock`) is told `EBUSY`, which it throws and does not wait on. Made
for any number, Node is told `EADDRINUSE`, and Python is refused while Node holds it and
has it 0.1 s after. A test keeps that, where Node.js is installed.

**Where it differs from tblaunch's own holder** (`tools/llvm-hold.mjs` on
`llvm_lease.mjs`):

- the install is the newest, not the BETA the job names;
- it leaves when the server goes away; the other stays, registered with nothing;
- its line has `install` and `threads` more;
- its version, `lease-v6-t4-2`, is not tblaunch's `lease-v6-t4`: jobs at the two versions
  hold two services, and the later job waits for the earlier one's jobs to end.

**Tested** on the stand-in server: start and find, two at once start one server, the lock
held by another process, the server's end, the choice of install, and the server ending
with a holder started in a job like the launcher's. **Tried** on BETA 997's real server, on
the pipe v5 that no tool here uses (`llvm-cache.md` section 8g), and through the real
`python` alias under a trial Warden on the stand-in.

**Not tried:** a real build through a server this holder started (that needs v6, the pipe
every session uses); `lease-v6-t4-2` on a real server; tblaunch's own lock in twinBASIC
against the holder's; `--alone`; a Desktop that Windows has moved.

**The holder's choices.** Choices 4 and 6 have the owner's word (2026-12-09). The others are
the session's own, for the owner to read:

1. The holder registers itself and starts no second process.
2. It leaves with code 1 when the server ends. Warden then tells the jobs that hold the
   service, and does not start it again for them.
3. `TB_IDE` names an install elsewhere, read from Warden's environment; `--install` is
   for a trial. No lower bound on the BETA: the newest that names a pipe.
4. A server it starts is its child, with no window, in a job object of its own that ends
   it with the holder; one that cannot be put there runs all the same, with a line on
   standard error. *Approved.*
5. The line's members `install` and `threads`, and the exit codes 0, 1 and 2.
6. The name is tblaunch's, `llvm-cache`; the version `lease-v6-t4-2` parts from tblaunch's
   `lease-v6-t4`, and its name is the session's. *Approved.*
7. Its waits are the library's: 60 s for the lock, 15 s for a started server's pipe,
   four tries.
8. The wording of the section in `spec/shared-services.md`.
