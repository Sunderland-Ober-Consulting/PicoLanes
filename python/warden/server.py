"""Warden's server: the pipe, the jobs connected to it, and what `dispatch.py` does not decide.

One thread accepts connections and one reads each; everything they read goes to one queue, and
one loop takes from it, tells the dispatcher, and sends what the dispatcher answers. The rules for
lanes and for a unit's resources are the dispatcher's. What is added here:

- names of resources, made apart by their scope: a job's own, a project's, the machine's;
- the count in force when jobs declare one name differently: the smallest;
- what a job holds for its whole run (the header's `needs`), and waiting for it before `welcome`;
- a job whose connection has gone: it keeps what it has until its process has exited.

A message is one JSON object, sent as one message of the pipe (multiprocessing.connection), not
as a line: a shortcut of this prototype.
"""

import ctypes
import json
import os
import queue
import threading
import time
from multiprocessing.connection import Listener

from . import PROTOCOL, pipe_name
from .dispatch import Settings, Warden

TICK = 0.25              # seconds between looks at the clock when nothing arrives


class Hold:
    """What stands in a resource's place for a job that holds it for its whole run."""
    expect = None

    def __init__(self, job, now):
        self.job, self.t_go = job, now


class Job:
    def __init__(self, conn, ident, hello, now):
        self.conn, self.id = conn, ident
        j = hello.get("job") or {}
        self.name = "%s:%s" % (j.get("project", "?"), j.get("job", "?"))
        self.project = j.get("project", "?")
        self.pid = j.get("pid")
        self.label = j.get("label", "")
        self.total = j.get("units")
        self.t_hello = now
        self.scopes = {}             # the names it declared -> scope
        self.declared = []           # the qualified names it declared
        self.wants = []              # [(qualified name, shown name)] it is to hold for its run
        self.wait = True             # False: refuse at once if a need is taken
        self.holds = []              # [(qualified name, Hold)]
        self.welcomed = False
        self.connected = True
        self.handle = None           # of its process, to learn when it has exited
        self.units = {}              # k -> the unit's name, for the status
        self.done = 0
        self.waits_on = None         # what its `hello` waits for, as last told

    def qualify(self, name):
        scope = self.scopes.get(name)
        if scope is None:
            return None
        if scope == "machine":
            return "m|" + name
        if scope == "project":
            return "p|%s|%s" % (self.project, name)
        return "j|%s|%s" % (self.id, name)


def _open_process(pid):
    """A handle that tells when the process has exited, or None."""
    if os.name != "nt" or not isinstance(pid, int):
        return None
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    return k.OpenProcess(0x00100000, False, pid) or None          # SYNCHRONIZE


def _exited(handle):
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.WaitForSingleObject.restype = ctypes.c_uint32
    return k.WaitForSingleObject(handle, 0) == 0


def _close(handle):
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.CloseHandle(handle)


class Server:
    def __init__(self, pipe=None, settings=None, say=print):
        self.pipe = pipe or pipe_name()
        self.d = Warden(settings or Settings())
        self.say = say
        self.q = queue.Queue()
        self.jobs = {}               # id -> Job, from `hello` to the job's end
        self.by_conn = {}
        self.decl = {}               # qualified name -> {job id: count}
        self.n = 0
        self.peak = 0                # the most lanes ever in use at once
        self.t0 = time.monotonic()
        self._listener = None
        self._stop = False
        self._conns = set()

    # ------------------------------------------------------------------ the pipe

    def start(self):
        """Open the pipe. Raises OSError if another Warden has it."""
        self._listener = Listener(self.pipe, "AF_PIPE")
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self._stop:
            try:
                conn = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._read, args=(conn,), daemon=True).start()

    def _read(self, conn):
        self._conns.add(conn)
        while True:
            try:
                msg = json.loads(conn.recv_bytes().decode("utf-8"))
            except (EOFError, OSError):
                self._conns.discard(conn)
                self.q.put((conn, None))
                return
            except ValueError:
                continue
            if isinstance(msg, dict):
                self.q.put((conn, msg))

    def _send(self, conn, obj):
        try:
            conn.send_bytes(json.dumps(obj).encode("utf-8"))
        except (OSError, ValueError):
            pass                     # its reader will see the end of the connection

    def stop(self):
        self._stop = True
        self.q.put((None, "stop"))
        if self._listener:
            try:
                self._listener.close()
            except OSError:
                pass
        for conn in list(self._conns):       # every job connected to it ends
            try:
                conn.close()
            except OSError:
                pass

    def serve(self):
        """The loop. Returns when `stop` is called."""
        while True:
            try:
                conn, msg = self.q.get(timeout=TICK)
            except queue.Empty:
                conn = msg = None
            while conn is not None or msg is not None:
                if msg == "stop":
                    return
                self._on(conn, msg)
                try:
                    conn, msg = self.q.get_nowait()
                except queue.Empty:
                    conn = msg = None
            self._tick()

    def now(self):
        return time.monotonic() - self.t0

    # ------------------------------------------------------------------ what arrives

    def _on(self, conn, msg):
        job = self.by_conn.get(conn)
        if msg is None:
            if job is not None:
                self._lost(job)
            try:
                conn.close()
            except OSError:
                pass
            return
        t = msg.get("t")
        if t == "hello":
            self._hello(conn, msg)
        elif t == "watch":
            self._send(conn, self.state())
        elif t == "ping":
            self._send(conn, {"t": "pong", "key": msg.get("key")})
        elif job is None:
            self._send(conn, {"t": "no", "why": "say `hello` first"})
        elif t == "offer":
            self._offer(job, msg)
        elif t == "withdraw":
            for k in msg.get("k") or []:
                self.d.withdraw(job.id, k)
                if k not in self.d.jobs[job.id].grants:
                    job.units.pop(k, None)
        elif t in ("done", "void"):
            self._end_grant(job, msg, t)
        elif t == "bye":
            self._end(job)

    def _hello(self, conn, msg):
        if msg.get("v") != PROTOCOL:
            self._send(conn, {"t": "no", "why": "this Warden speaks %s, not %s"
                                                % (PROTOCOL, msg.get("v")), "speaks": [PROTOCOL]})
            return
        self.n += 1
        job = Job(conn, "J-%d" % self.n, msg, self.now())
        for r in msg.get("resources") or []:
            if not isinstance(r, dict) or not isinstance(r.get("name"), str):
                continue
            job.scopes[r["name"]] = r.get("scope", "job")
            q = job.qualify(r["name"])
            count = r.get("count", 1)
            self.decl.setdefault(q, {})[job.id] = count if isinstance(count, int) and count > 0 else 1
            job.declared.append(q)
            self._count(q)
        for need in msg.get("needs") or []:
            if not isinstance(need, dict):
                continue
            if need.get("wait") is False:
                job.wait = False
            if "tree" in need:
                q, shown = "t|" + os.path.normcase(str(need["tree"])), str(need["tree"])
                if q not in self.d.res:
                    self.d.declare(q, 1)
            else:
                q, shown = job.qualify(need.get("name")), need.get("name")
                if q is None:
                    self._forget(job)
                    self._send(conn, {"t": "no", "why": "resource %r is not declared" % shown})
                    return
            job.wants.append((q, shown))
        job.handle = _open_process(job.pid)
        self.jobs[job.id] = job
        self.by_conn[conn] = job
        self._admit(job)

    def _count(self, q):
        """The count in force for a name is the smallest that a connected job declared."""
        counts = self.decl.get(q)
        if counts:
            if q in self.d.res:
                self.d.res[q].count = min(counts.values())
            else:
                self.d.declare(q, min(counts.values()))

    def _holder(self, q):
        """Who holds a resource, for a message."""
        r = self.d.res.get(q)
        for h in (list(r.places) + list(r.shared)) if r else []:
            j = h.job if isinstance(h, Hold) else self.jobs.get(h.job.id)
            if j is not None:
                return j.name
        return None

    def _admit(self, job):
        """Give the job what it is to hold for its run, all or none, and then welcome it."""
        if job.welcomed or not job.connected:
            return
        for q, shown in job.wants:
            r = self.d.res[q]
            if r.shared or len(r.places) >= r.count:
                holder = self._holder(q)
                if not job.wait:
                    self._send(job.conn, {"t": "no", "why": "busy", "for": shown, "holder": holder})
                    self.by_conn.pop(job.conn, None)
                    self._forget(job)
                    return
                if job.waits_on != (shown, holder):
                    job.waits_on = (shown, holder)
                    self._send(job.conn, {"t": "waiting", "for": shown, "holder": holder})
                return
        now = self.now()
        for q, shown in job.wants:
            hold = Hold(job, now)
            self.d.res[q].places.add(hold)
            job.holds.append((q, hold))
        job.welcomed, job.waits_on = True, None
        self.d.hello(job.id, now)
        self._send(job.conn, {"t": "welcome", "v": PROTOCOL, "id": job.id,
                              "budget": self.d.s.budget})

    def _offer(self, job, msg):
        if not job.welcomed:
            return
        for u in msg.get("units") or []:
            k = u.get("k")
            if "token" in u:         # one more lane for a ninja build that is running
                self.d.offer(job.id, self.now(), k, kind="token", build=str(u["token"]))
                continue
            needs = []
            for name, mode in u.get("needs") or []:
                q = job.qualify(name)
                if q is None:
                    self._send(job.conn, {"t": "no", "k": k,
                                          "why": "resource %r is not declared" % name})
                    break
                needs.append((q, "shared" if mode == "shared" else "place"))
            else:
                spec = {"needs": needs, "expect": u.get("expect"),
                        "sensitive": bool(u.get("sensitive"))}
                width = u.get("width")
                least = width[0] if width else u.get("w", 1)
                if least > self.d.s.budget:
                    self._send(job.conn, {"t": "no", "k": k, "why": "weight %d is above the "
                                          "budget of %d" % (least, self.d.s.budget)})
                    continue
                if width:
                    spec.update(kind="tool", width=(width[0], width[1]))
                else:
                    spec.update(w=u.get("w", 1))
                self.d.offer(job.id, self.now(), k, **spec)
                job.units[k] = u.get("unit", "?")

    def _end_grant(self, job, msg, t):
        k = msg.get("k")
        dj = self.d.jobs.get(job.id)
        if dj is None or k not in dj.grants:
            return
        if t == "done":
            job.done += dj.grants[k].kind != "token"
            self.d.done(job.id, k, self.now(), msg.get("wall"))
        else:
            self.d.void(job.id, k, self.now(), msg.get("ran"))
        job.units.pop(k, None)

    # ------------------------------------------------------------------ a job's end

    def _lost(self, job):
        """The connection closed with no `bye`: free nothing while its process may be running."""
        job.connected = False
        self.by_conn.pop(job.conn, None)
        if job.handle is None or _exited(job.handle):
            self._end(job)
        else:
            self.say("warden: %s (%s) lost its connection; process %s is still running, and "
                     "keeps what it has" % (job.id, job.name, job.pid))
            dj = self.d.jobs.get(job.id)
            if dj is not None:
                dj.offers = []       # nothing more of it can start

    def _forget(self, job):
        for q in job.declared:
            self.decl.get(q, {}).pop(job.id, None)
        self.jobs.pop(job.id, None)
        if job.handle:
            _close(job.handle)
            job.handle = None
        self._sweep()

    def _end(self, job):
        if job.id not in self.jobs:
            return
        if job.id in self.d.jobs:
            self.d.bye(job.id)
        for q, hold in job.holds:
            self.d.res[q].places.discard(hold)
        self.by_conn.pop(job.conn, None)
        self._forget(job)

    def _sweep(self):
        """Drop the resources nobody declares or holds, and set the counts of the rest."""
        for q in list(self.d.res):
            r = self.d.res[q]
            if q.startswith("t|"):
                if not r.places and not any(q == w for j in self.jobs.values() for w, _ in j.wants):
                    del self.d.res[q]
                continue
            if self.decl.get(q):
                r.count = min(self.decl[q].values())
            elif not r.places and not r.shared:
                del self.d.res[q]
                self.decl.pop(q, None)

    # ------------------------------------------------------------------ the clock

    def _tick(self):
        for job in list(self.jobs.values()):
            if not job.connected and (job.handle is None or _exited(job.handle)):
                self.say("warden: %s (%s) has exited; what it held is free" % (job.id, job.name))
                self._end(job)
        for job in sorted(self.jobs.values(), key=lambda j: j.t_hello):
            self._admit(job)
        for m in self.d.dispatch(self.now()):
            job = self.jobs.get(m[1])
            if job is None or not job.connected:
                continue
            if m[0] == "go":
                self._send(job.conn, {"t": "go", "k": m[2], "w": m[3]})
            elif m[0] == "level":
                self._send(job.conn, {"t": "level", "token": m[2], "most": m[3], "spare": m[4]})
        self.peak = max(self.peak, self.d.used)

    # ------------------------------------------------------------------ the state, for watchers

    def state(self):
        jobs = []
        for job in sorted(self.jobs.values(), key=lambda j: j.t_hello):
            dj = self.d.jobs.get(job.id)
            wait = None
            if not job.welcomed and job.waits_on:
                wait = {"for": job.waits_on[0], "holder": job.waits_on[1]}
            elif dj is not None and dj.offers and not dj.grants:
                held = [(n, o) for o in dj.offers for n in o.held_up]
                if held:
                    q = held[0][0]
                    wait = {"for": q.split("|")[-1], "holder": self._holder(q)}
                else:
                    wait = {"for": "lanes", "holder": None}
            jobs.append({
                "id": job.id, "name": job.name, "label": job.label, "pid": job.pid,
                "connected": job.connected, "welcomed": job.welcomed,
                "lanes": dj.lanes if dj else 0, "offered": len(dj.offers) if dj else 0,
                "running": sorted(job.units[k] for k in (dj.grants if dj else ()) if k in job.units),
                "done": job.done, "total": job.total, "wait": wait,
                "builds": {b: {"out": dj.out(b), "most": most}
                           for b, most in (dj.level.items() if dj else ())
                           if dj.out(b) or any(o.build == b for o in dj.offers)},
                "holds": [shown for _, shown in job.wants] if job.welcomed else [],
                "for": round(self.now() - job.t_hello, 1)})
        return {"t": "state", "v": PROTOCOL, "budget": self.d.s.budget, "used": self.d.used,
                "peak": self.peak, "jobs": jobs}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m warden", description="Warden, the machine-wide "
                                 "server of Lanes: a first slice of the prototype.")
    ap.add_argument("--budget", type=int, default=Settings.budget, metavar="N",
                    help="lanes to share (default %d)" % Settings.budget)
    ap.add_argument("--pipe", metavar="NAME", help="the pipe to listen on (default: WARDEN_PIPE, "
                    "or one for this user)")
    a = ap.parse_args(argv)
    server = Server(a.pipe, Settings(budget=max(1, a.budget)))
    try:
        server.start()
    except OSError as e:
        print("warden: cannot open %s: another Warden has it, most likely (%s)"
              % (server.pipe, e.strerror or e))
        return 1
    print("warden: listening on %s, budget %d" % (server.pipe, server.d.s.budget), flush=True)
    try:
        server.serve()
    except KeyboardInterrupt:
        print("warden: stopped; every job connected to it ends")
    return 0
