"""What the broker answers to each request (spec/broker.md sections 3 and 5). It knows connections
only as things that have a `number`, a `pid` and a `name`, and that take a reply with `send`; the
pipe is `pipe.py`'s."""

import json
import os

from lanebase import VERSION

from .pool import Refused, local_time
from .request import Request

PROTOCOL = 1  # every client asks for exactly this; what is added does not change it
# "1.0" is the protocol's first broker, and what follows says which program this is.
BROKER = "1.0 PicoLanes " + VERSION


def reply(request_id, ok, members):
    """A reply as its line. `request_id` is JSON already, put in as it was written."""
    head = '{"id":%s,"ok":' % request_id if request_id else '{"ok":'
    rest = json.dumps(members, separators=(",", ":"), ensure_ascii=False)[1:]
    text = head + ("true" if ok else "false") + ("," if members else "") + rest + "\n"
    return text.encode("utf-8", "replace")


class Answers:
    def __init__(self, pool, pipe, log_path="", log=lambda text: None):
        self.pool, self.pipe, self.log_path, self.log = pool, pipe, log_path, log
        self.started = local_time()
        self.connections = {}  # by number
        self.stopping = False

    def connected(self, conn):
        self.connections[conn.number] = conn
        self.log("connection %d from pid %s" % (conn.number, conn.pid))

    def closed(self, conn):
        if self.connections.pop(conn.number, None):
            self.log("connection %d closed" % conn.number)
            self.pool.gone(conn)

    def line(self, conn, data):
        """Answer one line, without its line feed."""
        text = data.decode("utf-8", "replace")
        if self.stopping or not text.strip():
            return
        request = Request(text)
        if request.problem:
            self._refuse(conn, request.id, "bad-request", request.problem)
            return
        op = request.text("op")
        do = self.OPS.get(op)
        if not op:
            self._refuse(conn, request.id, "bad-request", "no op")
        elif do is None:
            self._refuse(conn, request.id, "unknown-op", "unknown op: " + op)
        else:
            try:
                members = do(self, conn, request)
            except Refused as e:
                self._refuse(conn, request.id, e.code, str(e))
            else:
                if members is not None:  # else it waits
                    conn.send(reply(request.id, True, members))

    def too_long(self, conn, limit):
        self._refuse(conn, "", "too-long", "a request longer than %d bytes" % limit)

    def tick(self):
        for waiter, answer in self.pool.tick():
            if isinstance(answer, Refused):
                self._refuse(waiter.owner, waiter.request, answer.code, str(answer))
            else:
                waiter.owner.send(reply(waiter.request, True, answer))

    def _refuse(self, conn, request_id, code, message):
        conn.send(reply(request_id, False, {"error": code, "message": message}))

    # ------------------------------------------------------------ the ops

    def _hello(self, conn, request):
        conn.name = request.text("client") or conn.name
        return {"protocol": PROTOCOL, "version": BROKER, "pid": os.getpid(), "client": conn.pid}

    def _lease(self, conn, request):
        return self.pool.take(
            conn,
            conn.pid,
            request.flag("port"),
            request.text("tag"),
            request.flag("wait"),
            request.id,
        )

    def _hold(self, conn, request):
        lease, pid = request.number("lease"), request.number("pid")
        if lease is None or pid is None:
            raise Refused("bad-request", "hold takes a lease and a pid")
        self.pool.hold(conn, lease, pid)
        return {}

    def _release(self, conn, request):
        lease = request.number("lease")
        if lease is None:
            raise Refused("bad-request", "release takes a lease")
        self.pool.release(conn, lease)
        return {}

    def _status(self, conn, request):
        ports = self.pool.ports
        broker = {
            "pid": os.getpid(),
            "protocol": PROTOCOL,
            "version": BROKER,
            "pipe": self.pipe,
            "prefix": self.pool.prefix,
            "max": self.pool.most,
            "ports": "%d-%d" % ports if ports else "",
            "started": self.started,
            "log": self.log_path,
        }
        connections = [
            {"connection": c.number, "pid": c.pid, "client": c.name}
            for c in self.connections.values()
        ]
        return {"broker": broker, "connections": connections, **self.pool.status()}

    def _stop(self, conn, request):
        self.log("stop requested by pid %s" % conn.pid)
        self.stopping = True
        conn.ending = True  # once it has the reply
        return {}

    OPS = {
        "hello": _hello,
        "lease": _lease,
        "hold": _hold,
        "release": _release,
        "status": _status,
        "stop": _stop,
    }
