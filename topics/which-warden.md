# Which Warden a machine gets

What decides which release of Warden serves the machine, what went wrong with it, and what
was built (2026-12-07). The contract is in `spec/README.md`, "Which Warden is running".

## How it was

- One Warden serves every job. Nothing started it at logon: the first routine run that found
  none started one, from the `warden` package beside that run's own `drover`.
- So the Warden a machine got after a restart was that of whichever project ran first. A
  project pinned at an older tag brought up an older Warden, and it stayed until someone
  stopped it. A run of a newer Drover under it said one line and ran.
- **Met for real on 2026-12-07.** The machine was restarted at 14:47. The first run after it
  came from a project pinned at `spec-0.9.5`, and its Warden served every job until the
  owner ordered a restart at 18:34, after release 0.10.0. It mattered that day: a Warden
  before release 0.10.0 counts no service's lanes, and one before 0.9.4 gives a service no
  standard input.

## What the owner chose

"Both" (2026-12-07), of: a start at logon, a newer run replacing an idle older Warden, both,
or neither. Then "Startup file, I write it" for the logon entry, and "They stand, build" for
the replacement's eight rules. `topics/owner-decisions.md` has the questions as put.

## 1. The logon entry

A file in the owner's Startup folder, beside the owner's own `subst-auto.bat`:

```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\lanes-warden.cmd

@call <checkout>\bin\warden.cmd --background
```

- It is outside this repository and is the owner's setting. The session wrote it at the
  owner's word, through a process started outside the Claude app (WMI, as for the settings),
  and read it back.
- It names the `D:` path, so it does not need the `subst` of `O:` to have run.
- `--background` starts Warden with no window and returns; with a Warden listening already
  it says so and starts nothing.
- **It starts what this checkout holds at that moment,** a tree with work in progress
  included, as a restart by the procedure in `CLAUDE.md` does.
- Tried: run once outside the app with a Warden up; it found Python and that Warden and
  started nothing (`%TEMP%\lanes-logon-try.txt`). **Not tried: a logon itself.**
- What it leaves: a Warden that ends later in the day is started again by the next run, from
  that run's checkout; and after a new release the Warden that is up stays the old one until
  it is restarted or replaced.

## 2. A newer run replaces an idle older Warden

In Drover only (`python/drover/run.py`, `run`; `python/drover/link.py`, `replaceable`).
Built on 2026-12-07 and released in 0.10.1 (the owner: "Release 0.10.1"). No new field and no new message.

The rules, as the owner approved them:

1. **When.** A `run` reads Warden's state before it greets it. If Warden is of an older
   release than the run's Drover, has no job under it and no service still running, and has
   not been asked to stop, it may be replaced. `status` never replaces anything.
2. **What.** Drover asks it to stop (`drain`, what `warden --stop` sends), says one line,
   waits until it has gone, and starts one from its own checkout. From the stop on this is
   the path a run has taken for a stopping Warden since 2026-12-04. The run then runs under
   the new Warden, with no warning.
3. **Never** a Warden of the same or a newer release, whichever checkout it came from.
4. **A service still running,** one in its hold time included, keeps the Warden: a stop
   would end the service's tree. The run goes under the older Warden with the warning.
5. **A Warden too old to know the request** is left. Such a one does not say `draining` in
   its state, and that is what Drover goes by; one that answers the request with anything
   but `draining` is left as well.
6. **A job that arrives between the look and the stop** is let finish by the stopping
   Warden, and the replacing run waits for it, as any run does for a stopping Warden. A stop
   cannot be taken back.
7. **Only on the machine's usual pipe.** A Warden on a pipe named by `WARDEN_PIPE`, or given
   to `drover.run.run` as `warden`, is a trial's or a test's and is left alone. `run` has an
   argument `replace` for the tests: `None` is this rule, `True` replaces on a named pipe.
8. **A patch release,** 0.10.1: a project gets it when its pin moves.

A run asks once: if the Warden it then finds is older still, it runs under it.

The line a run says when it replaces one:

```
drover: the Warden that is running (process 8172) is release 0.9.5, older than this Drover
(release 0.10.0), and nothing is under it: it was asked to stop, and one of this release is
started
```

The warning of a run that goes under an older Warden now ends "It stays until it is stopped,
or until a run of a newer release on the usual pipe finds it with nothing under it; a Warden
of that run's release is then started".

### What it does not cover

- A run from an older pin goes under whatever Warden is there, and starts an older one if
  there is none.
- A busy older Warden stays until a newer run finds it idle.
- A Warden of this release started from another checkout, or from this one with other code in
  it, is not told apart: only the release is compared.

### Tests

`Replaces` in `python/tests/test_warden.py`, four tests:

- an idle older Warden, a process of its own that says release 0.9.0, is replaced: the run
  says the line, the old process exits with code 0, the new one says this release, and the
  job's record has no warning;
- one with a job under it stays, and the run goes under it beside that job;
- on a pipe that was named an idle older one stays;
- `replaceable` over the states: the same release, a newer one, one that is stopping, one
  with a job, one with a service, one that does not say `draining`.

On a copy of the code before (`da1433d`'s `python`, with `run` taking the new argument and
doing nothing with it) the first fails ("was asked to stop" is not said) and the last cannot
import `replaceable`; the two that say what stays pass there, as they must.

**Not tried:** two runs that arrive at once at an idle older Warden (the second finds it
stopping and waits, by the older path); a Warden with a service in its hold time, for
real; a logon.

### Seen for real (2026-12-07, 19:33)

The owner ordered a trial on the usual pipe ("Try the replacement for real"). It was not
run, because the case had happened by itself an hour after the release. From Warden's log:

```
19:33:28 warden: J-22 (wsl-project:all) is over: 1806 unit(s) done in 544 s
19:33:33 warden: asked to stop: 0 job(s) under it finish first, and no new job is taken
19:33:33 warden: process 40772 has no job left and stops, as asked by --stop
19:33:34 warden: release 0.10.1, process 20472 listening on \\.\pipe\warden.<user>, budget 12, ...
19:33:34 warden: J-1 (vitest-project:test) began  [<project>\jobs]
19:33:52 warden: J-2 (wsl-project:a1_win) began
```

- The Warden of release 0.10.0, this checkout's, started at 18:34, was idle for five
  seconds when a run of vitest-project, whose pin was by then at `spec-0.10.1`, found it, had it
  stop and started one. The new Warden took the settings file (budget 12, `C:\lt`), and
  the run's job began in the same second.
- wsl-project's jobs, of an older Drover, ran under the new Warden from 19:33:52.
- So the usual pipe and a real older release's Warden are both shown, in a project's own
  run. Not seen from here: the line vitest-project's Drover said, and the checkout the new Warden
  runs from (by the code, vitest-project's `modules/Warden`).
