# Shared services

**Since release 0.10.2.**

A service is declared in a job file (`job-file.md` section 6b). Two job files that declare
the same service share one instance; two that mean the same service and declare it
differently do not, and the difference costs a wait or a failed build. So a service that
several repositories use is defined here, once, and every job file takes that definition.
A service that only one job file uses stays that job file's own, declared whole.

## Where a shared service lives

`services/<name>/` in this repository, which a project has as its submodule:

| File | What it is |
|---|---|
| `service.json` | The declaration, whole, as section 6b has it. `{here}` in it stands for this folder |
| the programs | Everything the service's command needs. A shared service reaches into no project |
| `VENDORED.md` | Where a copied file comes from, and who keeps it current |

`services/hashes.json` says, for each service and each `version`, the hash of its folder.

## How a job file takes one

**Today: it copies the declaration below,** and gives `run` the path of the program in its
own copy of this repository. The `version` is what makes two projects' copies one service:
with the same name, scope and `version` they are the same, wherever their files lie.

- Copy the `name`, the `scope`, the `version`, `ready` and `hold` as they are.
- Change nothing but the path, and the `cwd` that the path is relative to.
- A job file that declares one of these names with another `version`, or with none, has a
  different service: its job waits for the others', or theirs for it.

**Later, a job file will name it** (`{ "shared": "tbbroker" }`), and Drover will fill in
the rest from its own checkout. That is a new field and is not built.

## The rules that keep a definition one

- **A definition that changes gets a new `version`.** A change to `service.json` or to any
  file of the folder under the same `version` fails a test here
  (`test_shared_services.Definitions`).
- **Two projects that pin two releases** may have two versions of one service. The later
  job then waits until the jobs that use the earlier one are over. Nothing breaks.
- **What a shared service needs on the machine** is said below, for each.

## tbbroker

The broker of private desktops, slots and ports that every tool which starts a twinBASIC
IDE or a program on a desktop of its own takes a lease from. Its pipe is
`\\.\pipe\tbbroker-<user>`.

For a job file in `<checkout>\jobs`, with this repository at `<checkout>\modules\Warden`:

```json
"services": [
  { "name": "tbbroker", "cwd": "..",
    "run": ["python", "modules/Warden/services/tbbroker/hold.py"],
    "scope": "machine", "version": "broker-hold-2",
    "ready": { "line": "\"broker\":\"ready\"" }, "hold": 60 }
]
```

- **What it does.** `hold.py` connects to the user's broker. If none answers it starts one,
  from the `tbbroker.exe` beside it, with the broker's defaults. It prints the `ready`
  line, and leaves when Warden closes its standard input or when the broker goes away.
- **What it needs.** Windows and Python, which Drover needs too. Nothing of twinBASIC: the
  broker's executable is carried here.
- **A broker that is there is used,** whoever started it: the docs repository's tools,
  tblaunch or a test. It is not stopped and not replaced.
- **A broker the service started outlives the service,** and Warden: `tbbroker start`
  starts it outside the service's job. It runs until logoff or `tbbroker stop`, as a broker
  started by any other tool does. Tried under a Warden of a trial's own.
- **The broker runs from a copy** of the executable in `%LOCALAPPDATA%\Lanes\tbbroker`,
  named with its hash, so a running broker locks no file of a checkout.
- **The service holds no lanes,** and a process does not say that it `uses` it.
- **With `--alone`** the holder is started inside the run. A broker it starts is then
  started from inside that run's job, and may end with it.
- **`hold.py` is temporary:** it stands in until `tbbroker.exe` can hold by itself.
- **`broker-hold-2`, since the release after 0.17.3,** waits up to 5 s for a broker whose
  pipe is busy; `broker-hold-1` gave up at once.

## The LLVM cache server

**Since release 0.11.5; the version below, `lease-v6-t4-3`, since the release after 0.17.3.**
Release 0.11.5 has `lease-v6-t4`, and releases 0.11.6 to 0.17.3 `lease-v6-t4-2`, whose holder
gave up at once when every instance of the server's pipe was busy. Jobs at two versions share
no server: a job at either waits for the other's jobs to end. Tried on a real server, not with a build. twinBASIC's
`bin\twinBASIC_win64.exe --cache=1`, which every twinBASIC compiler on the machine finds
through one pipe and compiles in.

For a job file in `<checkout>\jobs`, with this repository at `<checkout>\modules\Warden`:

```json
"services": [
  { "name": "llvm-cache", "cwd": "..",
    "run": ["python", "modules/Warden/services/llvm-cache/hold.py", "4"],
    "scope": "machine", "version": "lease-v6-t4-3",
    "ready": { "line": "\"serverPid\"" }, "hold": 15, "lanes": 4, "busy": "start" }
]
```

and each process that builds with LLVM says `"uses": ["llvm-cache"]`.

- **What it does.** `hold.py` finds the install, and looks for a server on its pipe. If
  one is there it registers with it. If none is, it takes the lock that every starter of
  the server takes, looks again, and starts the install's server with four threads. It
  prints the `ready` line, and leaves when Warden closes its standard input or when the
  server goes away.
- **Which install.** The newest `twinBASIC_IDE_BETA_<n>` on the user's Desktop whose
  compiler DLL names a cache pipe. Elsewhere: the folder of the IDE that `TB_IDE` names,
  in the environment Warden was started in. A job's own `env` does not reach a service.
- **The install matters only when a server is started.** Every install from BETA 1005
  names the same pipe, and a compiler of any of them uses the server that is there.
- **What it needs.** Windows, Python, and a twinBASIC install. Nothing of Node.js.
- **A server that is there is used,** whoever started it and with whatever threads: an
  IDE, tblaunch, the docs repository's tools. It is not stopped.
- **A server the service started ends with the service,** also under a build outside
  Warden that still uses it: the holder puts it in a job object of its own, which ends it
  when the holder ends, however the holder ends. The same holds in a run alone. Warden's
  job for the service is not enough: the Python install manager's `python` puts the
  interpreter in a job that lets what the interpreter starts leave every job, so at
  `lease-v6-t4` such a server ends 15 s after the service, by its own count of its
  clients, under every Warden release.
- **The service holds four lanes,** counted once while a unit of a process that `uses` it
  runs, and `"busy": "start"`: the server is the compiler, on its own threads.
- **Threads, lanes and the version go together.** Another count is another `version`,
  made here, not in a job file.
- **`hold.py` is temporary:** it stands in until an executable can hold by itself.
