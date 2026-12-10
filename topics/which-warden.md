# Which Warden a machine gets

What decides which release of Warden serves the machine. The contract is in
`spec/README.md`, "Which Warden is running".

## How it was

One Warden serves every job. Without more, the first routine run that finds none starts one,
from the `warden` package beside that run's own `drover`; so a project pinned at an older tag
could bring up an older Warden, which stayed until someone stopped it. The two answers below
were both chosen by the owner (`owner-decisions.md`).

## What the owner chose

Both: a start at logon (section 1), and a newer run replacing an idle older Warden (section 2).

## 1. The logon entry

A file in the owner's Startup folder:

```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\lanes-warden.cmd

@call <checkout>\bin\warden.cmd --background
```

- It is outside this repository and is the owner's setting.
- It names the `D:` path, so it does not need the `subst` of `O:` to have run.
- `--background` starts Warden with no window and returns; with a Warden listening already it
  says so and starts nothing.
- **It starts what this checkout holds at that moment,** a tree with work in progress
  included, as a restart by the procedure in `CLAUDE.md` does.
- Tried: run once outside the app with a Warden up; it started nothing. **Seen at a logon**
  (2026-12-10): Warden was up 27 s after Explorer started, on the usual pipe, with the
  settings file and this checkout's release, before any job ran.
- What it leaves: a Warden that ends later in the day is started again by the next run, from
  that run's checkout; and after a new release the Warden that is up stays the old one until
  it is restarted or replaced.

## 2. A newer run replaces an idle older Warden

In Drover only (`python/drover/run.py`, `run`; `python/drover/link.py`, `replaceable`). Since
release 0.10.1. No new field and no new message.

The rules:

1. **When.** A `run` reads Warden's state before it greets it. If Warden is of an older
   release than the run's Drover, has no job under it and no service still running, and has
   not been asked to stop, it may be replaced. `status` never replaces anything.
2. **What.** Drover asks it to stop (`drain`, what `warden --stop` sends), says one line, waits
   until it has gone, and starts one from its own checkout, as a run does for a stopping
   Warden. The run then runs under the new Warden, with no warning.
3. **Never** a Warden of the same or a newer release, whichever checkout it came from.
4. **A service still running,** one in its hold time included, keeps the Warden: a stop would
   end the service's tree. The run goes under the older Warden with the warning.
5. **A Warden too old to know the request** is left. Such a one does not say `draining` in its
   state, and that is what Drover goes by; one that answers the request with anything but
   `draining` is left as well.
6. **A job that arrives between the look and the stop** is let finish by the stopping Warden,
   and the replacing run waits for it, as any run does for a stopping Warden. A stop cannot be
   taken back.
7. **Only on the machine's usual pipe.** A Warden on a pipe named by `WARDEN_PIPE`, or given to
   `drover.run.run` as `warden`, is a trial's or a test's and is left alone. `run` has an
   argument `replace` for the tests: `None` is this rule, `True` replaces on a named pipe.
8. **A patch release:** a project gets it when its pin moves.

A run asks once: if the Warden it then finds is older still, it runs under it.

The line a run says when it replaces one:

```
drover: the Warden that is running (process 8172) is release 0.9.5, older than this Drover
(release 0.10.0), and nothing is under it: it was asked to stop, and one of this release is
started
```

The warning of a run that goes under an older Warden ends "It stays until it is stopped, or
until a run of a newer release on the usual pipe finds it with nothing under it; a Warden of
that run's release is then started".

### What it does not cover

- A run from an older pin goes under whatever Warden is there, and starts an older one if
  there is none.
- A busy older Warden stays until a newer run finds it idle.
- A Warden of this release started from another checkout, or from this one with other code in
  it, is not told apart: only the release is compared.

### Tests

`Replaces` in `python/tests/test_warden.py`:

- an idle older Warden, a process of its own that says release 0.9.0, is replaced: the run says
  the line, the old process exits with code 0, the new one says this release, and the job's
  record has no warning;
- one with a job under it stays, and the run goes under it beside that job;
- on a pipe that was named an idle older one stays;
- `replaceable` over the states: the same release, a newer one, one that is stopping, one with
  a job, one with a service, one that does not say `draining`.

**Not tried:** two runs that arrive at once at an idle older Warden (the second finds it
stopping and waits, by the older path); a Warden with a service in its hold time, for real.

### Seen for real (2026-12-07, 19:33)

A project's run of a newer pin found the idle Warden of an older release on the usual pipe,
had it stop and started its own, which took the settings file; the run's job began in the same
second, and jobs of an older Drover then ran under the new Warden.
