"""Drover's side of the pipe to Warden.

A message is one JSON object. What Warden sends is read by a thread and handed to `post`; the
end of the connection is handed over as None. What Drover sends is queued and written by a
thread of its own, so that a Warden that does not read never holds Drover up (design-server
8.1).
"""

import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
from ctypes import wintypes

from lanebase import PROTOCOL, connect, pipe_name, win  # noqa: F401

from . import supported

FLUSH = 2.0  # seconds `close` gives what is still queued to be written
START_WAIT = 120  # seconds a start of Warden in the background is given


def start_warden(pipe=None):
    """Start a Warden in the background, as `python -m warden --background` does, and wait until
    it listens (owner, 2026-12-02: a routine run that finds no Warden starts one). Returns None,
    or why it could not be done: its first line the reason, and after it the steps the start said
    it took, each on a line of its own with its time, which say where it stood."""
    if not supported.WARDEN.on():
        return supported.WARDEN.lacking
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isdir(os.path.join(here, "warden")):
        return "the `warden` package is not beside `drover` in %s" % here
    cmd = [sys.executable, "-m", "warden", "--background"] + (["--pipe", pipe] if pipe else [])
    # No standard input: Drover's own is a pipe that the stop reader waits on, if it was given
    # one, and a Python child that inherits it stands still at its start (2026-12-24).
    try:
        done = subprocess.run(
            cmd,
            cwd=here,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=START_WAIT,
        )
    except subprocess.TimeoutExpired as e:
        return _why(str(e), (e.stdout or "") + (e.stderr or ""), keep=True)
    except OSError as e:
        return str(e)
    if done.returncode == 0:
        return None
    return _why("exit code %d" % done.returncode, done.stdout + done.stderr)


def _why(reason, said, keep=False):
    """A failed start's reason, then the steps it said. What it said besides its steps is the
    reason, if there is any and `keep` does not put `reason` first; an older Warden says no
    steps."""
    lines = [x.strip() for x in said.splitlines() if x.strip()]
    steps = [x for x in lines if x.startswith("warden: start, ")]
    rest = [x for x in lines if x not in steps]
    head = ([reason] if keep or not rest else []) + rest
    return "; ".join(head) + "".join("\n  " + x for x in steps)


class Link:
    def __init__(self, conn):
        self.conn = conn
        self.lost = False
        self.left = False  # Drover let go of it for the Warden that takes over (`Session`)
        self._out = queue.Queue()  # what is to be sent, in order; None ends the sender
        self._sender = None

    @classmethod
    def connect(cls, pipe=None):
        """A Link, or None if no Warden is listening."""
        if not supported.WARDEN.on():
            return None
        try:
            return cls(connect(pipe or pipe_name()))
        except OSError:
            return None

    def process(self):
        """The process that listens at the pipe's other end, by Windows' word; None if it cannot
        be told."""
        pid = wintypes.DWORD()
        try:
            ok = win.kernel().GetNamedPipeServerProcessId(self.conn.fileno(), ctypes.byref(pid))
        except OSError:
            return None
        return pid.value if ok else None

    def listen(self, post):
        def read():
            while True:
                try:
                    msg = json.loads(self.conn.recv_bytes().decode("utf-8"))
                except (EOFError, OSError):
                    self.lost = True
                    post(None)
                    return
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    post(msg)

        threading.Thread(target=read, daemon=True).start()

    def send(self, obj):
        """Queue a message for Warden. Never blocks: while Warden does not read, the messages
        wait in memory, without bound."""
        if self.lost:
            return
        if self._sender is None:
            self._sender = threading.Thread(target=self._write, daemon=True)
            self._sender.start()
        self._out.put(obj)

    def _write(self):
        while True:
            obj = self._out.get()
            if obj is None:
                return
            if self.lost:
                continue
            try:
                self.conn.send_bytes(json.dumps(obj).encode("utf-8"))
            except (OSError, ValueError):
                pass  # the reader will report the loss

    def ask(self, obj, timeout=5.0):
        """Send, and return the next message; None if none comes. For a watcher, not a job."""
        self.send(obj)
        try:
            if self.conn.poll(timeout):
                return json.loads(self.conn.recv_bytes().decode("utf-8"))
        except (EOFError, OSError, ValueError):
            pass
        return None

    def answer(self, timeout):
        """The next message, before `listen`: None if none has come within `timeout` seconds, {}
        if none will, the connection being lost. One that cannot be read is passed over."""
        try:
            if self.conn.poll(timeout):
                msg = json.loads(self.conn.recv_bytes().decode("utf-8"))
                return msg if isinstance(msg, dict) else None
        except (EOFError, OSError):
            return {}
        except ValueError:
            pass
        return None

    def close(self):
        """Close the connection, first giving what is queued `FLUSH` seconds to be written."""
        if self._sender is not None:
            self._out.put(None)
            self._sender.join(FLUSH)
        try:
            self.conn.close()
        except OSError:
            pass


def versions(state):
    """What `python -m drover status --json` says of the two programs (spec/README.md, "Which
    Warden is running"): for each its release and the version of the specification it was
    written for. `warden` is None with no Warden listening, which is a `state` of None; one that
    listens and has not answered is a state of {}, and its release and version are None."""
    from . import SPEC, VERSION

    warden = None
    if state is not None:
        release, spec = state.get("release"), state.get("spec")
        warden = {
            "release": release if isinstance(release, str) else None,
            "spec": spec if isinstance(spec, str) else None,
        }
    return {"warden": warden, "drover": {"release": VERSION, "spec": SPEC}}


def older_warden(state):
    """None, or a sentence, if the Warden with this state is of an older release than this
    Drover. A state with no release is one Warden did not give in time, and says nothing: every
    Warden since 0.5.0 says its release, and none before 0.20 is provided for (owner,
    2026-12-18)."""
    from . import VERSION, release_key

    theirs = (state or {}).get("release")
    if release_key(theirs) is None or release_key(theirs) >= release_key(VERSION):
        return None
    return (
        "the Warden that is running (process %s) is release %s, older than this Drover (release "
        "%s). It stays until it is stopped, or until a run on the usual pipe finds it with "
        "nothing under it and a newer one to start: the newest installed or, with none "
        "installed, one of that run's release" % (state.get("pid"), theirs, VERSION)
    )


def replaceable(state, than=None):
    """True if a run may ask the Warden with this state to stop, so that one of release `than`
    takes its place (owner, 2026-12-07): the newest installed (2026-12-15), or with none
    installed this Drover's own, the default. It is of an older release than that, it knows the
    request to stop (it says `draining`, and so far has not been asked), and nothing is under
    it, neither a job nor a service that still runs."""
    from . import VERSION, release_key

    state = state or {}
    return bool(
        release_key(state.get("release")) is not None
        and release_key(state.get("release")) < release_key(than or VERSION)
        and state.get("draining") is False
        and not state.get("jobs")
        and not state.get("services")
    )


def _lanes(rows):
    """Lane numbers as words: 'lane 3', 'lanes 1-3, 7'."""
    runs = []
    for r in sorted(rows):
        if runs and r == runs[-1][1] + 1:
            runs[-1][1] = r
        else:
            runs.append([r, r])
    return "%s %s" % (
        "lane" if len(rows) == 1 else "lanes",
        ", ".join(str(a) if a == b else "%d-%d" % (a, b) for a, b in runs),
    )


def _about(secs):
    """A span of time in the words of an estimate."""
    if secs < 10:
        return "%.1f s" % secs
    if secs < 90:
        return "%.0f s" % secs
    if secs < 5400:
        return "%.0f min" % (secs / 60.0)
    return "%.1f h" % (secs / 3600.0)


OVERDUE = 3.0  # times its longest run on record, and
OVERDUE_BY = 60.0  # seconds past it at least: a unit that has run so long may hang


def overdue(job):
    """{unit: (the seconds it has run, its longest run on record)} of the job's units that have run
    far past that (the owner, 2026-12-29). One with no passing run on record is never among them.
    Lookout goes by the same rule (`state_overdue` in `lookout/state.c`)."""
    times, out = (job.get("units") or {}).get("times") or {}, {}
    for g in job.get("grants") or []:
        longest = (times.get(g.get("unit")) or [None, None])[1]
        ran = g.get("for") or 0.0
        if longest is not None and ran >= max(OVERDUE * longest, longest + OVERDUE_BY):
            out[g["unit"]] = (ran, longest)
    return out


def status_text(state):
    """The state Warden reports, as lines of text."""
    out = [
        "warden: %d of %d lanes in use (the most so far: %d); %d job(s)"
        % (state["used"], state["budget"], state.get("peak", 0), len(state["jobs"]))
    ]
    out.append(
        "  Warden is release %s, of version %s of the specification"
        % (state.get("release"), state.get("spec"))
    )
    if state.get("draining"):
        out.append(
            "  Warden is stopping: these jobs finish, no new job is taken, and it exits "
            "when the last has gone"
        )
    if state.get("log"):
        out.append("  Warden is process %s; its log is %s" % (state.get("pid"), state["log"]))
        if state.get("folder"):
            out.append("  it runs from %s" % state["folder"])
        if state.get("settings"):
            out.append("  its settings are in %s" % state["settings"])
        store = state.get("store")
        if isinstance(store, dict):
            out.append(
                "  its history is in %s%s"
                % (
                    store.get("path"),
                    "" if not store.get("why") else ", which CANNOT BE WRITTEN: %s" % store["why"],
                )
            )
            if store.get("left_out"):
                out.append(
                    "  entries of its history LEFT OUT for a fault since it started: %d; its log "
                    "has the fault" % store["left_out"]
                )
    load = state.get("load") or {}
    if load.get("held"):
        out.append(
            "  system load is held by %s: the lanes to share are %d, not %d, and %d of "
            "them are in Warden's busywork now"
            % (
                ", ".join(load.get("holders") or ["?"]),
                state["budget"],
                load.get("usual", 0),
                load.get("spinning", 0),
            )
        )
    brake = state.get("brake") or {}
    if brake.get("on"):
        out.append(
            "  the brake is on: the machine is busy, and %d free lane(s) are held back until "
            "fewer than %g processors are" % (brake.get("held", 0), brake.get("below", 0))
        )
    timing = state.get("timing") or {}
    if timing.get("used"):
        out.append(
            "  %d of the %d lanes for work of priority `timing` are in use"
            % (timing["used"], timing.get("lanes", 0))
        )
    for s in state.get("services") or []:
        if s["users"]:
            what = "held by %s" % ", ".join(s["users"])
        elif s.get("ends_in") is not None:
            what = "held by no job; Warden stops it in %.0f s" % s["ends_in"]
        else:
            what = "held by no job"
        if s.get("lanes"):
            # Its own work takes lanes, which count while a unit that uses it runs.
            what += "; its %d lane(s) %s" % (
                s["lanes"],
                "count now" if s.get("counting") else "do not count now",
            )
            if s.get("rows"):
                what += ", as %s" % _lanes(s["rows"])
        out.append(
            "  service %s%s  %s, process %s  %s  (%.0f s)"
            % (
                s["name"],
                " (version %s)" % s["version"] if s.get("version") else "",
                s["state"],
                s["pid"],
                what,
                s["for"],
            )
        )
    for path in state.get("leaving") or []:
        out.append("  %s: its job is over; it goes when nothing below it is in use" % path)
    for path in state.get("left") or []:
        out.append("  %s could not be removed whole" % path)
    for j in state["jobs"]:
        if not j["welcomed"]:
            what = "waiting to start"
        elif not j["connected"]:
            what = "connection lost, process %s still running" % j["pid"]
            if j.get("ends_in") is not None:
                what += "; Warden ends it in %.0f s" % j["ends_in"]
        else:
            total = "" if j["total"] is None else " of %d" % j["total"]
            what = "%d lane(s), %d done%s, %d on offer" % (
                j["lanes"],
                j["done"],
                total,
                j["offered"],
            )
            if j.get("width"):
                what = "at most %d lanes; " % j["width"] + what
            if j.get("block"):  # from a Warden before 0.22
                what = (
                    "fixed width %d, of which " % j["block"]
                    if j.get("has_block")
                    else "waiting for %d lanes at once; " % j["block"]
                ) + what
        out.append("  %s  %s  %s  (%.0f s)" % (j["id"], j["name"], what, j["for"]))
        if j.get("stopping"):
            # Its Drover stops on request (job-file.md section 10; since release 0.20.0).
            out.append(
                "      stopping on request%s"
                % (
                    ", at once"
                    if j["stopping"] == "at once"
                    else ": nothing more starts, and what runs is let finish"
                )
            )
        if j.get("not_reading"):
            out.append(
                "      not reading for %.0f s: Warden closes its connection if that "
                "lasts" % j["not_reading"]
            )
        if j.get("silent"):
            out.append(
                "      has sent nothing for %.0f s, its connection whole: its Drover may "
                "hang%s"
                % (
                    j["silent"],
                    ""
                    if j.get("ends_in") is None
                    else "; Warden ends its process in %.0f s" % j["ends_in"],
                )
            )
        if j.get("label"):
            out.append("      %s" % j["label"])
        if j["wait"]:
            holder = " held by %s" % j["wait"]["holder"] if j["wait"].get("holder") else ""
            if j["wait"].get("why"):
                holder = ": " + j["wait"]["why"]
            out.append("      waits for %s%s" % (j["wait"]["for"], holder))
        if j["holds"]:
            out.append("      holds %s" % ", ".join(j["holds"]))
        for name, b in sorted((j.get("builds") or {}).items()):
            out.append(
                "      build %s has %d token(s) out, and may have %d" % (name, b["out"], b["most"])
            )
        # The lanes by number are Warden's, for drawing (since release 0.11.9).
        lanes = {g.get("unit"): g["rows"] for g in j.get("grants") or [] if g.get("rows")}
        idle = {g.get("unit"): g["backstop"] for g in j.get("grants") or [] if g.get("backstop")}
        timing = {g.get("unit") for g in j.get("grants") or [] if g.get("priority") == "timing"}
        if j.get("block_rows"):
            out.append("      its block is %s" % _lanes(j["block_rows"]))
        for name in sorted(j.get("builds") or {}):
            rows = sorted(
                r for g in j.get("grants") or [] if g.get("token") == name for r in g["rows"]
            )
            if rows:
                out.append("      build %s's tokens are on %s" % (name, _lanes(rows)))
        late = overdue(j)
        for name in sorted(j["running"], key=lambda n: n not in late)[:6]:
            rows, n = lanes.get(name) or [], idle.get(name, 0)
            words = [_lanes(r) for r in (rows[: len(rows) - n], rows[len(rows) - n :]) if r]
            out.append(
                "      running %s%s%s"
                % (
                    name,
                    "  (%s)" % ", and as its backstop ".join(words) if words else "",
                    ", at priority timing" if name in timing else "",
                )
            )
            if name in late:
                out.append(
                    "        for %s, and its longest run on record took %s: it may hang"
                    % tuple(_about(secs) for secs in late[name])
                )
        if len(j["running"]) > 6:
            out.append("      ... and %d more" % (len(j["running"]) - 6))
        u = j.get("units")
        if u:
            # What the job has to run, as its Drover named it to Warden (since release 0.11.8).
            out.append(
                "      %d unit(s) listed%s: %d wait (%d on offer, %d held back)%s"
                % (
                    u["listed"],
                    "" if u["final"] else " so far",
                    len(u["offered"]) + len(u["held"]),
                    len(u["offered"]),
                    len(u["held"]),
                    ", %d will not run" % u["dropped"] if u["dropped"] else "",
                )
            )
            if u["unlisted"]:
                out.append("      not listed yet: %s" % ", ".join(u["unlisted"]))
            waiting = u["offered"] + u["held"]
            # A unit's expected time is the middle one of its last passing runs' wall
            # times, or what its list expected (since release 0.14.0).
            times = u.get("times") or {}
            if waiting:
                more = "" if len(waiting) <= 4 else " ... and %d more" % (len(waiting) - 4)
                out.append(
                    "      waiting: %s%s"
                    % (
                        ", ".join(
                            n + ("  (about %s)" % _about(times[n][0]) if n in times else "")
                            for n in waiting[:4]
                        ),
                        more,
                    )
                )
            ex = j.get("expected")
            if ex and (ex.get("at") is not None or ex.get("left")):
                unknown = (
                    "; %d unit(s) of unknown time are not counted" % ex["unknown"]
                    if ex.get("unknown")
                    else ""
                )
                if ex.get("at") is not None:
                    # Warden says the end to a whole second, so no tenths are shown.
                    away = ex["at"] - state.get("at", ex["at"])
                    out.append(
                        "      expected to end %s%s"
                        % (
                            "at no known time: a unit is far past its longest run"
                            if away < 1 and late
                            else "about now"
                            if away < 1
                            else "in about %.0f s" % away
                            if away < 10
                            else "in about " + _about(away),
                            unknown,
                        )
                    )
                else:
                    out.append(
                        "      about %s of work waits, on one lane%s"
                        % (_about(ex["left"]), unknown)
                    )
        if j.get("cpu") is not None:
            out.append("      its units have used %.1f s of CPU time" % j["cpu"])
    return out
