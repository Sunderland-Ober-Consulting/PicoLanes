# Shared services: one definition for every project

**As built (2026-12-09, release 0.11.5; its holder mended in release 0.11.6):** stage 1
for the LLVM cache server, section 7 below, on a holder in Python, tried on BETA 997's real
server and not with a build.

**As built (2026-12-07, release 0.10.2):** stage 1 for tbbroker only, section 6 below. The
nine choices of section 4 have the owner's word ("Everything stands"), two of them changed
by it: the broker's program is the docs repository's built executable, carried here and run
from this repository's copy, behind a holder in Python that is temporary; and the cache
server's part waits for an executable the owner writes in another session. Sections 1 to 5
are the draft as it was put, and section 6 says where what was built differs.

The owner's concern: the projects that use tbbroker and the LLVM cache server "will have
mismatched or differently-named service entries in their jobfiles". And the weight that
decided the form: Lanes "will have to be used by anyone who builds our repositories", on
another machine or as another user, perhaps from a public repository, so nothing may need
seeding. The owner's word: "Yes, draft it. Note: I still want individual job files to be
able to declare their unique servers. But server configurations we clearly use across the
repositories will come from this repo."

## 1. What a mismatch does today

Warden tells services apart by name, scope and `version` (`spec/job-file.md` section 6b).
Every job file carries its own whole declaration, so nothing makes two projects agree.

| Two job files differ in | What happens |
|---|---|
| the name | Two services. For the cache server: two lease holders on one server. The one that started the server ends it with its service, under the other's build, which fails. The lanes count twice |
| the `version` | The later job waits until every job that uses the earlier service has gone |
| the content, with one `version` | The first declaration stands, silently. The other job is told in `welcome`, and Drover does nothing with that |
| nothing, but neither says `version` | They differ still, in `cwd`, which is each job file's folder: the later job waits |

## 2. What the projects have today

Read on 2026-12-07 by three reading agents; the lines marked "checked" were then read here.

- **wsl-project, the worktree `wsl-project-tbLaunch`** (tblaunch, the session `wsl-project
  21`) is the only place that declares services. `jobs/landing.job.json` (checked):

  ```json
  { "name": "tbbroker", "cwd": "..", "run": ["node", "tools/broker-hold.mjs"],
    "scope": "machine", "version": "broker-hold-1",
    "ready": { "line": "\"broker\":\"ready\"" }, "hold": 60 },
  { "name": "llvm-cache", "cwd": "..", "run": ["node", "tools/llvm-hold.mjs", "{beta}", "4"],
    "scope": "machine", "version": "lease-v6-t4",
    "ready": { "line": "\"serverPid\"" }, "hold": 15, "lanes": 4, "busy": "start" }
  ```

  Two of its processes say `"uses": ["llvm-cache"]`; none says it uses the broker.
- **Its two holder programs reach into two other checkouts** (checked):
  `tools/broker-hold.mjs` imports the docs repository's `scripts/lib/tb-broker.mjs`;
  `tools/llvm-hold.mjs` imports the docs repository's `scripts/lib/tb-install.mjs` and
  starts wsl-project's `linux/accept/llvm_lease.mjs`, which imports
  `linux/vendor/llvm-cache/llvm-cache.mjs`.
- **wsl-project's other job files** (`linux/batch/*.job.json`, version 0.1) declare no
  service, though their tests take broker leases (the agent's account).
- **vitest-project** declares no service and uses neither today (the agent's account). The owner:
  "it will at some point, especially the broker for private-desktop testing". It has
  nothing of twinBASIC in it.
- **The docs repository** has no job file. Its tools start the broker and take a cache
  lease by themselves (the agent's account).
- **The cache server's library**, `llvm-cache.mjs`, has its master in wsl-project's
  `tools/llvm-cache` and is copied byte for byte into wsl-project's `linux/vendor` and the
  docs repository, each with a `VENDORED.md`. It needs Node's own modules only.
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
  llvm-cache/   service.json   hold.mjs   llvm-cache.mjs (a copy)   VENDORED.md
  tbbroker/     service.json   hold.mjs   tbbroker.exe (a copy)     VENDORED.md
spec/shared-services.md        the contract: each service, what it needs, what it does
```

`service.json` is a declaration of section 6b, whole, with one placeholder, `{here}`, for
its own folder:

```json
{ "name": "llvm-cache",
  "run": ["node", "{here}\\hold.mjs", "4"], "cwd": "{here}",
  "scope": "machine", "version": "lease-v6-t4",
  "ready": { "line": "\"serverPid\"" }, "hold": 15,
  "lanes": 4, "busy": "start" }
```

Everything a shared service's program needs is in its folder. It reaches into no project.

### 3.2 How a job file gets one

- **Stage 1, no code:** the job file copies the declaration from `spec/shared-services.md`,
  with `run` pointing into its own `modules/Warden/services/...`. The `version` is what
  makes two projects' copies one service, so the paths may differ.
- **Stage 2, version 0.11 of the text:** the job file names it,

  ```json
  "services": [ { "shared": "llvm-cache" }, { "shared": "tbbroker" },
                { "name": "my-own-server", "run": ["..."] } ]
  ```

  and Drover reads `services/<name>/service.json` from its own checkout, fills `{here}`
  and sends Warden the whole declaration, as today. **Warden does not change.** A whole
  declaration of the job file's own stays what it is, beside the shared ones.

### 3.3 What keeps the definitions one

- A job file that names a shared service can change nothing in it.
- **A changed definition changes its `version`.** A test here keeps, for each `version`,
  a hash of the definition and its programs, and fails when they change under one
  `version`.
- **Two pins, two definitions:** they then differ in `version`, and the later job waits
  until the earlier service's jobs are gone. Slow, and nothing breaks.
- A whole declaration in a job file under a shared service's name is the drift this is
  meant to end. Stage 2's checker says so.

### 3.4 The two services

**`llvm-cache`.** `hold.mjs` finds the install, takes the cache server's start lock, uses
the server that is there or starts one with four threads, prints its line, and lets go when
its standard input ends: `llvm_lease.mjs` and the install finder in one file, on the copied
library. Four threads, four lanes, `"busy": "start"`, a hold of 15 s: as tried here
(`topics/llvm-cache.md` section 8f, `topics/services.md`) and as tbLaunch declares it.

**`tbbroker`.** `hold.mjs` connects to the user's broker, starts one with `tbbroker.exe
start` if none answers, prints its line, and leaves when its standard input ends or the
broker goes away. No lanes. Warden runs outside the Claude app, so a broker it starts sees
the real `%LOCALAPPDATA%`, not the app's copy.

## 4. The choices, the session's own

1. **Stage 1 first, then stage 2.** The folder, the programs and the page are useful at
   once, and stage 2 changes how a job file says it, not what runs.
2. **The names and the versions are tbLaunch's:** `llvm-cache` at `lease-v6-t4`, `tbbroker`
   at `broker-hold-1`. A job file of tbLaunch's as it is today and one that takes the
   shared definition are then one service from the first day.
3. **The programs are in Node.js,** copied from their masters with a `VENDORED.md`, as the
   two repositories already do: the cache server's lock and registration are delicate and
   proven there. The other way is Python, with nothing to install beyond what Drover
   needs, and both protocols written anew.
4. **`tbbroker.exe` is carried here** and put into `%LOCALAPPDATA%\tbbroker` only if none
   is installed, as wsl-project and ide-project do. Without it vitest-project, which cannot build the
   broker, has nothing to start. It is a binary in a repository that may become public.
5. **The cache server's install is found, not named:** `TB_IDE`, else the newest on the
   Desktop from BETA 1010. Every install since 1005 shares the server's pipe, so the
   install decides only which program is started when none is there. tbLaunch names an
   exact BETA today; a parameter for that could come with stage 2.
6. **Threads and lanes are fixed in the definition** at four. Another count is another
   `version`, by a release here, not by a job file.
7. **Stage 2's word is `"shared"`,** an entry of the `services` list with that one member.
8. **Stage 2's checker refuses** a whole declaration under a shared service's name, and
   does not only warn.
9. **`scope` stays `machine`** for both, though the broker's pipe is the user's: Warden is
   the user's too.

## 5. Open, to try before anything is released

- **A broker that the service started ends with the service,** a minute after the last job
  that holds it, and every lease of a run outside Warden is then void. Today a broker
  "runs until logoff". Whether the holder can start it so that it stays (`tbbroker start`
  asks to break away from the job; whether Warden's job object for a service lets it is
  not known), or the hold should be long, is to be tried.
- **A cache server that the service started** ends the same way, 15 s after the last job:
  known, in `CLAUDE.md`.
- **Which install starts the server** when two projects want different BETAs: the first.
- **Node.js** becomes a need of any project that uses these two services.
- **The master copies stay where they are.** A change to the library or the broker is made
  there and copied here, with a new `version` if it changes what the service does.
- **Not looked at:** ide-project and win32-project; the docs repository's own tools, which start
  both by themselves and are not under Warden.

## 6. As built: tbbroker, stage 1

The owner: "We'll need to import that executable, and our service definition will point to
our own copy. It is my job to keep the broker up-to-date here"; and, of the holder, "A
python holder is a fine temporary workaround. Go for it."

| File | What it is |
|---|---|
| `services/tbbroker/tbbroker.exe` | The docs repository's `scripts/broker/Build/tbbroker_win32.exe`, 231,424 bytes, SHA-256 `f955c7f6...38d3`: the same file wsl-project and ide-project carry |
| `services/tbbroker/hold.py` | The holder, standard library only |
| `services/tbbroker/service.json` | The declaration, with `{here}` |
| `services/tbbroker/VENDORED.md` | Where the executable comes from; the owner keeps it current |
| `services/hashes.json` | For each service and `version`, the hash of its folder |
| `spec/shared-services.md` | The contract, with the declaration a job file copies |
| `python/tests/test_shared_services.py` | Six tests |

**Where it differs from the draft above:**

- **Python, not Node.js** (choice 3), for the broker. Nothing beyond what Drover needs.
- **The executable is not installed into `%LOCALAPPDATA%\tbbroker`** (choice 4). The holder
  copies it to `%LOCALAPPDATA%\Lanes\tbbroker\tbbroker-<hash>.exe` and runs that, so a
  running broker locks no file of a checkout and no other tool's installed copy is touched.
- **The name and the version are tbLaunch's** (`tbbroker`, `broker-hold-1`), as choice 2
  says, and the `ready` line is the same text. The holder's line has one member more,
  `started`.

**What the holder does** (`hold.py`): connects to `\\.\pipe\tbbroker-<user>`, or the pipe
`--pipe` names; if nothing answers, runs `tbbroker.exe start` from the copy with the options
it was given; says `hello` and checks protocol 1; prints the line; then leaves with code 0
when its standard input ends and with code 1 when the broker goes away. It never stops a
broker.

**Tried (2026-12-07):**

- The tests run the real broker on a pipe and desktop names of their own (`--max 2 --ports
  none --log none`): a holder starts one; a second holder finds it and starts none; each
  leaves with code 0 when asked and the broker stays; a holder leaves with code 1 when the
  broker is stopped.
- **The open point of section 5, settled by a trial:** under a trial Warden (budget 2, a
  job with the service at a hold of 2 s), the broker the service started was still serving
  16 s after the job, when Warden's log said "service tbbroker has stopped", and after the
  trial Warden itself had stopped. `tbbroker start` starts it outside the service's job. So
  the service makes sure a broker runs and does not end it: it runs until logoff, as one
  started by any other tool. The trial's broker was then stopped by the trial; no process
  and no pipe of the trial was left.
- The hash test was seen to fail with no hash recorded for the version.

**Not tried:** the default pipe, the user's real broker (the trial and the tests name their
own); a project's job file with the declaration; `--alone`; a broker of another program
(tblaunch's built-in one) found by the holder.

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
   the path" and that the page said "not yet in a release" until release 0.10.2.
7. The test's broker is stopped by the test; the trial's files are in
   `%TEMP%\lanes-broker-trial`.

## 7. As built: the LLVM cache server, stage 1 (2026-12-09, release 0.11.5)

The owner: "let's look at the LLVM cache server's shared definition. It needs to point
to the newest tB available on the system, and that would be on the user's desktop for
us", and, of the program, "Python holder here". The executable of the owner's that was
to carry it is not there yet; the holder stands in for it, as the broker's does.

| File | What it is |
|---|---|
| `services/llvm-cache/hold.py` | The holder, standard library only |
| `services/llvm-cache/service.json` | The declaration, with `{here}` |
| `python/tests/fixtures/cacheserver.py` | A stand-in for the server, for the tests |
| `python/tests/test_shared_services.py` | Seven tests more (`LlvmCache`) |

**What the holder does** (`hold.py [threads] [--install FOLDER]`):

- **finds the install:** `--install`, else the folder of the IDE `TB_IDE` names, else the
  newest `twinBASIC_IDE_BETA_<n>` on the Desktop (as Windows names that folder) that has
  `bin\twinBASIC_win64.exe` and whose compiler DLL names a cache pipe;
- **reads the pipe's name** from that DLL, as the lease library does;
- **registers if the pipe is there,** else takes the starters' lock, looks again and
  starts `twinBASIC_win64.exe --threads=<n> --keepalive=0 --cache=1` with no window, as
  its own child;
- **registers itself,** not a process of its own beside it as the library does: the
  server counts the registered process, and the holder is one that ends when asked;
- **prints** `{"pipe", "serverPid", "holderPid", "started", "install", "threads"}`;
  `threads` is null when it found the server, whose threads are its starter's;
- **leaves** with code 0 when its standard input ends, and with code 1 when the server's
  process ends, which it watches as a process. A server it cannot watch it holds on to.

**Where it differs from tblaunch's own holder** (`tools/llvm-hold.mjs` on
`llvm_lease.mjs`), whose declaration has the same name and version:

- the install is the newest, not the BETA the job names. Both are 1052 today;
- it leaves when the server goes away; the other stays, registered with nothing;
- its line has `install` and `threads` more.

**Tried (2026-12-09), on the stand-in and on names of the tests' own:**

- a holder starts a server and registers its own process; a second finds it and starts
  none; each leaves with code 0 when asked;
- two started at once, with a server whose pipe comes a second late, start one server;
  with the lock taken out, on a copy, they start two, and the test fails;
- a holder waits while another process has the lock, and starts when it is let go; on
  the same copy it does not wait, and the test fails;
- a holder leaves with code 1 when its server is ended;
- of four installs it takes the newest that has the program and names a pipe; with none
  it leaves with code 2.
- **The lock against Node's** (`llvm-cache.mjs`, `takeLock`), on a lock name of the
  probe's own: with the lock's pipe made for one instance, Node was told `EBUSY`, which
  the library throws and does not wait on. Made for any number, Node is told
  `EADDRINUSE`, and Python is refused while Node holds it and has it 0.1 s after. A test
  keeps that, where Node.js is installed.
- **Read on the real installs, files only:** the holder's finder gives BETA 1052, and
  the pipe v6 for every install from 1005 (v5 for 997, v3 for 995, v1 for 987, none
  before).

**Tried on a real server (2026-12-09), BETA 997's, on the pipe v5 that no tool here
uses** (`llvm-cache.md` section 8g): under a trial Warden the declaration started the
server and registered, found one that was there and left it running, and a holder left
with code 1 when its server was ended. **Found:** a server the holder started was not
ended with the service's tree; it went 15 s after the holder, by `--keepalive=0`. The
cause first read, that Warden put the service in its job a moment late, was wrong
(release 0.11.5 mended that and the server still outlived the service, found by
`<session>`): the install manager's `python` lets what the interpreter starts leave
every job (`llvm-cache.md` section 8h).

**Mended in the holder (2026-12-09, version `lease-v6-t4-2`, release 0.11.6), at the
owner's word ("Holder jobs the server", "Release 0.11.6"):** a server the holder starts is started
suspended, put in a job object of the holder's own that ends it when its one handle
closes, and then let run (`hold.py`, `job`, `bind`). A test starts the holder in a job
like the launcher's (`KILL_ON_JOB_CLOSE` and `SILENT_BREAKAWAY_OK`) and checks that the
server ends with it; on `lease-v6-t4` the server outlived it. Tried through the real
`python` alias under a trial Warden, on the stand-in server: the server ended with the
service.

**Not tried:** a real build through a server this holder started (that needs v6, the pipe
every session uses); tblaunch's own lock in twinBASIC against the holder's; a project's
job file with the declaration; `--alone`; a Desktop that Windows has moved.

**The session's own, for the owner to read:**

1. The holder registers itself and starts no second process.
2. It leaves with code 1 when the server ends. Warden then tells the jobs that hold the
   service, and does not start it again for them.
3. `TB_IDE` names an install elsewhere, read from Warden's environment; `--install` is
   for a trial. No lower bound on the BETA: the newest that names a pipe.
4. A server it starts is its child, with no window, in a job object of its own that ends
   it with the holder (since `lease-v6-t4-2`); one that cannot be put there runs all the
   same, with a line on standard error.
5. The line's members `install` and `threads`, and the exit codes 0, 1 and 2.
6. The name is tblaunch's, `llvm-cache`. The version was tblaunch's, `lease-v6-t4`, so
   that the two were one service though the program differs; **`lease-v6-t4-2` parts
   from it:** a job at `lease-v6-t4` (wsl-project's main checkout, on its Node holder)
   and one at `lease-v6-t4-2` are two services, and the later waits for the earlier's
   jobs to end. The name of the new version is the session's.
7. Its waits are the library's: 60 s for the lock, 15 s for a started server's pipe,
   four tries.
8. The wording of the section in `spec/shared-services.md`.
