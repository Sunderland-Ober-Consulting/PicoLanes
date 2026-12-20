# The brake: new grants held back while the machine is busy

**The contract is `spec/monitor.md` section 4 (`brake`) and the settings in `python/README.md`;
the owner's decisions are in `owner-decisions.md`, "Sharing the lanes" (2026-12-20).**

## 1. What it is for

Warden's lanes decide when a unit starts: a lane is a promise, not a measure. Work outside
Lanes (an IDE, a browser, ide-project and win32-project, WSL), vitest's forks before the gate, a link
with code generation threads, and a unit that uses more processors than it declared all load
the machine while Warden's count says lanes are free. The owner's rule, relayed by vitest-project, was
that Warden releases a unit "based on CPU availability at the time"; the owner's reading
(2026-12-20) is the count of lanes, with measured load as a brake.

## 2. What it does

- **Warden reads the machine** at each look of its loop (every 0.25 s), through
  `GetSystemTimes`: the seconds every processor was idle and the seconds they ran. The load is
  the average over the last `after` seconds, in logical processors busy: the whole machine,
  Lanes' own units included (owner: "Whole machine").
- **It engages** once that average has been taken over a whole `after` seconds and is `at` or
  more; **it lets go** when the average is below `below`. On this machine 14, 13 and 2 s (owner:
  "14 of 16, 2s"; the 13 is the session's figure, put with it).
- **While it is on, nothing new is granted:** no unit, no tool, no build's token, no lane kept
  for a wide unit, none lent and no overdraft. What runs is never stopped. The waits are still
  noted and a keeping still lapses on time, in `dispatch.py` (`braked`, in `_step`).
- **It is off while a job holds system load,** whose point is a full machine (owner: "Off under
  system load"). What was read under it is forgotten, so its busywork is not counted once it is
  let go: the brake can engage again only after a whole `after` seconds.
- **Every lane free while it is on is held back** (owner: "Every free lane"): the state's
  `brake.held`, which Lookout dots.

## 3. Where it is

| | |
|---|---|
| `python/warden/brake.py` | `Meter`, the machine; `Brake`, the decision on Warden's clock; the setting's default and check |
| `python/warden/dispatch.py` | `braked`, set by the server before each pass; `held` |
| `python/warden/server.py` | `_brake` in the tick, before the dispatch; the setting read, reloaded and handed over; `brake` in the state; the log lines |
| `python/warden/watch.py` | `brake` among the members of a `lanes` event |
| `python/drover/link.py` | a line in `status` while it is on |
| `python/tests/test_warden_clock.py` | `Brake`, on a set clock and a meter the test sets |

## 4. The setting

`brake` in `warden.json`: `{"at": ..., "below": ..., "after": ...}`, or `null` for none. A file
without it has two processors short of all of them, three, and 2 s; a machine of fewer than
four has none. Only a Warden with a settings file has a brake: one started with options, as
the tests and the trials start theirs, has none, so that a full machine cannot hold back a
test's own Warden. It changes at once on `--reload`, and what was read is then forgotten.

## 5. The log

`warden: the brake is on: 14.6 of 16 processors busy over 2 s; nothing new starts until fewer
than 13 are`, and `warden: the brake is off: 12.4 of 16 processors busy`. Nothing else is kept
of it: not in the history, not the measured load in the state.

## 6. The session's choices, for the owner to read

1. The average over the window, not "at or above for every look of 2 s".
2. The brake comes from the settings file only; a Warden started with options has none.
3. The measured load is not in the state, only in the log lines: it would change every batch.
4. A meter that cannot be read lets the brake go.
5. Services are not held back: a service starts at a job's admission, by its own rules.
6. The brake engaged is a fresh look: no lanes kept and no overdraft while it is on, and a
   keeping that lapses meanwhile starts the machine's bar as it would otherwise.
7. The setting's names `at`, `below`, `after`, and the log lines' wording.

## 7. Not tried

On the machine's own Warden under real load; whether it engages and lets go too often (the log
says each change); how it meets the lanes a service with `busy: start` takes.
