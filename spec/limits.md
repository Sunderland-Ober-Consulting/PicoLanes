# Limits: what is not built, and what is known not to work well

Beside the table "What works" in [README.md](README.md), which says what differs inside WSL and in a run alone. Nothing here is a promise to mend.

## Not built

- **History:** any use of a unit's recorded time but showing it and the order of a job's offers.
- **CPU time and CPU limits inside WSL for a user who is not root;** default CPU limits from Warden;
  a limit from history.
- **A unit's peak memory** (running.md section 4) for a listed unit, on Linux and inside WSL.
- **Inside WSL:** containment and `timing` for a user who is not root (a Linux process that left its
  session survives its `wsl.exe`), and for a job whose Drover was killed; a
  service for a WSL process; a ninja jobserver (Ubuntu's ninja is 1.11.1).
- **In Drover:** `--rerun`; the vitest plug-in; the `node --test` layer; a measure of a unit's CPU
  time by the Node module (the unit gives it); any use of what `welcome` says about a shared
  service that differs.
- **In Warden:** desktops; process starts as grants; a restart under running jobs; its raised
  priority; the cycle check for what a process holds; pause; any look for a server it did not
  start.
- **In the job file:** `{ "shared": name }`. A job file copies a shared service's declaration whole
  ([shared-services.md](shared-services.md)).

## Reserved names

Not to be used: `judge` and `cases` in the job file; `runs`, `fresh`,
`group` and `measure` on a unit; the `ready` line. The checker refuses or ignores them.

## Known limits of what is built

- `--width N` bounds a job and promises it nothing: on a busy machine it may have fewer than N lanes;
- a holder that hangs with no wall limit keeps a job that waits for its lanes waiting for 2 hours, when
  it is ended (job-file.md section 5), or until someone looks at `status`, which says that it may
  hang; under a Drover or a Warden from before the default limit, for as long as nobody looks;
- the time before Warden's `waiting` message, a wait with no unit ready, the wait for
  `welcome` (but one for system load) and the wait for a Warden that is stopping (since release
  0.21.15) all count toward the default 30 minutes;
- a job that declares a service differently waits while jobs use the other one;
- a service that neither reads its standard input nor has a `stop` command lingers 10 s
  after its hold-on time, and a job that waits for another declaration of it waits that
  much longer;
- a service run as `python` on this machine has what its interpreter starts outside
  Warden's job; a service's own program has to hold such a child in a job of its own, as the
  cache holder does;
- a service's own CPU is counted by no lane unless it says `lanes`;
- system load loads processors only, and every job runs on the raised lanes while one
  job holds it; a job that holds it and hangs keeps them raised until someone looks at
  `status`;
- a run under Warden and a run alone do not see each other's named resources, and a run alone
  holds a shared request exclusively;
- a stop of Warden cannot be taken back;
- on a Linux whose kernel groups processes by session (`/proc/sys/kernel/sched_autogroup_enabled` is
  1, as on many desktops), `nice` may do little against the desktop's other sessions, since each
  process Drover starts has a session, and so a group, of its own (not tried);
- on Linux a `cpu` limit is looked at by a reading up to half a second old;
- two job files in different folders that leave out a service's `cwd` differ in it;
- a wide unit beside long units still does not start; a suite wider than the budget cannot be
  wrapped whole (15 threads, no width argument, a budget of 12);
- a ninja build whose unit is granted the last free lane starts with no token; those
  granted later lie unseen until an edge of the build ends;
- a process that `follows` is believed: one that uses more lanes than it says is not caught.
  A wrapper that gives it another standard input, or keeps its standard output, loses the
  lines, and it then stays at its least width, with a warning;
- with vitest under `follows`, the forks that wait for a lane have already started, and their
  start is CPU that no lane counts (not measured).

## Ninja

- **Ninja:** a build that runs two or more edges at once without having printed `ninja:
  Jobserver mode detected` is ended, with exit code 2. A build by ninja 1.12.1, or by a wrapper
  that drops what Drover sets, is a plain process with a `width`; a runner of its own may fit as
  one process with slots (`spec/droverish.md`).
