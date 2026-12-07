# Shared services

**Since release 0.10.2.** The owner, 2026-12-07: "server configurations we clearly use across
the repositories will come from this repo", and "I still want individual job files to be
able to declare their unique servers."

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
    "scope": "machine", "version": "broker-hold-1",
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

## The LLVM cache server

Not defined here yet. It will be, around an executable that finds the newest twinBASIC
install and starts its compiler as the cache server (the owner, 2026-12-07). Until then
a job file that needs it declares it whole; one that does, tblaunch's, uses the name
`llvm-cache` and the version `lease-v6-t4`.
