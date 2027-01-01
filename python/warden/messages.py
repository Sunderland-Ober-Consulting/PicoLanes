"""What comes in on Warden's pipe, checked at the door (the review of 0.17.2, SE1 and SE2).

Warden stores what a message says and uses it later, in its loop's tick: a value nobody checked
there ended Warden and every job (`"expect": Infinity` with a monitor watching, `w` of 1.5, a
message nested 200,000 deep). So each message is read here before anything of it is stored,
and what is wrong is refused for its own connection alone.

`parse(data)` turns the bytes of one message into an object, refusing what JSON allows and
Warden cannot use: `NaN`, `Infinity` and numbers too large for a float, and nesting too deep.
`problem(msg)` says what is wrong in a message of a known kind, or None. It checks the values
Warden uses, by their type and range, and leaves alone what it passes over or only echoes.
"""

import json
import math

DEEPEST = 64  # levels of nesting a message may have; Drover's deepest is 4


class Unreadable:
    """What the reader puts on the queue for a message that cannot be read."""

    def __init__(self, why):
        self.why = why


def _constant(name):
    raise ValueError("%s is not a number Warden takes" % name)


def _float(text):
    v = float(text)
    if not math.isfinite(v):
        raise ValueError("%s is too large a number" % text[:40])
    return v


def _depth(obj):
    """How deep the message is nested, counted without recursion."""
    most, todo = 0, [(obj, 1)]
    while todo:
        v, d = todo.pop()
        if isinstance(v, dict):
            v = list(v.values())
        elif not isinstance(v, list):
            continue
        most = max(most, d)
        if d > DEEPEST:
            return d
        todo.extend((x, d + 1) for x in v)
    return most


def parse(data):
    """The message in `data`, or an `Unreadable` that says why not."""
    try:
        text = data.decode("utf-8")
        msg = json.loads(text, parse_constant=_constant, parse_float=_float)
    except (ValueError, RecursionError) as e:
        return Unreadable("it is not JSON that Warden reads: %s" % str(e)[:200])
    if not isinstance(msg, dict):
        return Unreadable("it is not a JSON object")
    if _depth(msg) > DEEPEST:
        return Unreadable("it is nested more than %d deep" % DEEPEST)
    return msg


# ---------------------------------------------------------------------- values


def _whole(v, least=None):
    return isinstance(v, int) and not isinstance(v, bool) and (least is None or v >= least)


def _secs(v):
    """A number of seconds, 0 or more: what `expect`, `wall`, `cpu` and `ran` are."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0


def _text(v):
    return isinstance(v, str)


def _strings(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _shown(v):
    return json.dumps(v)[:80]


def _key(k):
    """A unit's or a token's number in its job: what Drover gives, a whole number."""
    return _whole(k)


def _unit_in_offer(i, u):
    if not isinstance(u, dict):
        return "units[%d] is not an object" % i
    if not _key(u.get("k")):
        return "units[%d]'s `k` is a whole number, not %s" % (i, _shown(u.get("k")))
    if u.get("chain") is not None and not _secs(u["chain"]):
        return "units[%d]'s `chain` is a number of seconds, 0 or more, not %s" % (
            i,
            _shown(u["chain"]),
        )
    if "token" in u:
        if u.get("with") is not None and not _key(u["with"]):
            return "units[%d]'s `with` is a whole number, not %s" % (i, _shown(u["with"]))
        return None
    if "w" in u and not _whole(u["w"], 1):
        return "units[%d]'s `w` is a whole number of lanes, 1 or more, not %s" % (i, _shown(u["w"]))
    if "width" in u:
        w = u["width"]
        if not (
            isinstance(w, list)
            and len(w) == 2
            and _whole(w[0], 1)
            and _whole(w[1], 1)
            and w[0] <= w[1]
        ):
            return "units[%d]'s `width` is two whole numbers of lanes, the least first, not %s" % (
                i,
                _shown(w),
            )
    if u.get("expect") is not None and not _secs(u["expect"]):
        return "units[%d]'s `expect` is a number of seconds, 0 or more, not %s" % (
            i,
            _shown(u["expect"]),
        )
    if "backstop" in u and not _whole(u["backstop"], 0):
        return "units[%d]'s `backstop` is a whole number of lanes, not %s" % (
            i,
            _shown(u["backstop"]),
        )
    needs = u.get("needs")
    if needs is not None and not (
        isinstance(needs, list)
        and all(
            isinstance(n, list) and len(n) == 2 and _text(n[0]) and (n[1] is None or _text(n[1]))
            for n in needs
        )
    ):
        return "units[%d]'s `needs` is a list of [name, mode], not %s" % (i, _shown(needs))
    if u.get("uses") is not None and not _strings(u["uses"]):
        return "units[%d]'s `uses` is a list of names, not %s" % (i, _shown(u["uses"]))
    if u.get("unit") is not None and not _text(u["unit"]):
        return "units[%d]'s `unit` is a name, not %s" % (i, _shown(u["unit"]))
    if u.get("priority") is not None and not _text(u["priority"]):
        return "units[%d]'s `priority` is a name, not %s" % (i, _shown(u["priority"]))
    return None


def _unit_listed(i, u):
    if not isinstance(u, dict):
        return "units[%d] is not an object" % i
    if not _text(u.get("unit")):
        return "units[%d]'s `unit` is a name, not %s" % (i, _shown(u.get("unit")))
    if "w" in u and not _whole(u["w"], 1):
        return "units[%d]'s `w` is a whole number of lanes, 1 or more, not %s" % (i, _shown(u["w"]))
    if u.get("expect") is not None and not _secs(u["expect"]):
        return "units[%d]'s `expect` is a number of seconds, 0 or more, not %s" % (
            i,
            _shown(u["expect"]),
        )
    if u.get("over") is not None and not _text(u["over"]):
        return "units[%d]'s `over` is a name, not %s" % (i, _shown(u["over"]))
    return None


def _list_of(msg, field, each):
    v = msg.get(field)
    if v is None:
        return None
    if not isinstance(v, list):
        return "`%s` is a list, not %s" % (field, _shown(v))
    for i, x in enumerate(v):
        why = each(i, x)
        if why:
            return why
    return None


def _resumed(msg):
    """What a Drover says that comes from another Warden (`swap.py`)."""
    if msg.get("age") is not None and not _secs(msg["age"]):
        return "`age` is a number of seconds, 0 or more, not %s" % _shown(msg["age"])
    back = msg.get("resume")
    if back is None:
        return None
    if not isinstance(back, dict) or not _text(back.get("id")):
        return "`resume` is an object with the job's `id`, not %s" % _shown(back)
    for f in ("since", "cpu"):
        if back.get(f) is not None and not _secs(back[f]):
            return "resume's `%s` is a number of seconds, 0 or more, not %s" % (f, _shown(back[f]))
    if back.get("done") is not None and not _whole(back["done"], 0):
        return "resume's `done` is a count, not %s" % _shown(back["done"])
    ports = back.get("ports")
    if ports is not None and not (isinstance(ports, list) and all(_whole(p, 1) for p in ports)):
        return "resume's `ports` is a list of ports, not %s" % _shown(ports)

    def grant(i, g):
        why = _unit_in_offer(i, g)
        if why:
            return why.replace("units[", "grants[", 1)
        if not _whole(g.get("got"), 1) or not _secs(g.get("ran")):
            return "grants[%d] says the lanes it `got` and the seconds it `ran`, not %s" % (
                i,
                _shown([g.get("got"), g.get("ran")]),
            )
        return None

    return _list_of(back, "grants", grant)


def _hello(msg):
    job = msg.get("job")
    if job is not None:
        if not isinstance(job, dict):
            return "`job` is an object, not %s" % _shown(job)
        for f in ("project", "job", "label", "session"):
            if job.get(f) is not None and not _text(job[f]):
                return "job's `%s` is a string, not %s" % (f, _shown(job[f]))
        if job.get("pid") is not None and not _whole(job["pid"], 0):
            return "job's `pid` is a process id, not %s" % _shown(job["pid"])
        if job.get("units") is not None and not _whole(job["units"], 0):
            return "job's `units` is a count, not %s" % _shown(job["units"])
    if msg.get("width") is not None and not _whole(msg["width"], 1):
        return "`width` is a whole number of lanes, 1 or more, not %s" % _shown(msg["width"])
    if msg.get("temp") is not None and not _text(msg["temp"]):
        return "`temp` is a name, not %s" % _shown(msg["temp"])
    if msg.get("ports") is not None and not (_whole(msg["ports"], 0) and msg["ports"] <= 1000):
        return "`ports` is a count, 0 to 1000, not %s" % _shown(msg["ports"])
    for f in ("stop", "launchers"):
        if msg.get(f) is not None and not isinstance(msg[f], bool):
            return "`%s` is true or false, not %s" % (f, _shown(msg[f]))

    def resource(i, r):
        if not isinstance(r, dict) or not _text(r.get("name")):
            return "resources[%d] is an object with a `name`, not %s" % (i, _shown(r))
        if "count" in r and not _whole(r["count"], 1):
            return "resources[%d]'s `count` is a whole number, 1 or more, not %s" % (
                i,
                _shown(r["count"]),
            )
        if r.get("scope") is not None and r["scope"] not in ("job", "project", "machine"):
            return "resources[%d]'s `scope` is job, project or machine, not %s" % (
                i,
                _shown(r["scope"]),
            )
        return None

    why = _resumed(msg)
    if why:
        return why

    def need(i, n):
        if not isinstance(n, dict):
            return "needs[%d] is an object, not %s" % (i, _shown(n))
        if "tree" in n:
            if not _text(n["tree"]) or not n["tree"]:
                return "needs[%d]'s `tree` is a folder, not %s" % (i, _shown(n["tree"]))
        elif not _text(n.get("name")):
            return "needs[%d] names a resource or a tree, not %s" % (i, _shown(n))
        if n.get("mode") is not None and not _text(n["mode"]):
            return "needs[%d]'s `mode` is a word, not %s" % (i, _shown(n["mode"]))
        if n.get("wait") is not None and not isinstance(n["wait"], bool):
            return "needs[%d]'s `wait` is true or false, not %s" % (i, _shown(n["wait"]))
        return None

    def process(i, p):
        if not isinstance(p, dict) or not _text(p.get("name")):
            return "processes[%d] is an object with a `name`, not %s" % (i, _shown(p))
        return None

    return (
        _list_of(msg, "resources", resource)
        or _list_of(msg, "needs", need)
        or _list_of(msg, "processes", process)
        or (
            None
            if msg.get("services") is None or isinstance(msg["services"], list)
            else "`services` is a list, not %s" % _shown(msg["services"])
        )
    )


def _done(msg):
    if not _key(msg.get("k")):
        return "`k` is a whole number, not %s" % _shown(msg.get("k"))
    for f in ("wall", "cpu", "ran"):
        if msg.get(f) is not None and not _secs(msg[f]):
            return "`%s` is a number of seconds, 0 or more, not %s" % (f, _shown(msg[f]))
    if msg.get("result") is not None and not _text(msg["result"]):
        return "`result` is a name, not %s" % _shown(msg["result"])
    return None


def _ping(msg):
    said = msg.get("cpu")
    if said is not None and not (
        isinstance(said, list)
        and all(isinstance(x, list) and len(x) == 2 and _key(x[0]) and _secs(x[1]) for x in said)
    ):
        return "`cpu` is a list of [`k`, seconds], not %s" % _shown(said)
    return None


def _withdraw(msg):
    k = msg.get("k")
    if k is not None and not (isinstance(k, list) and all(_key(x) for x in k)):
        return "`k` is a list of whole numbers, not %s" % _shown(k)
    return None


def _units(msg):
    if msg.get("process") is not None and not _text(msg["process"]):
        return "`process` is a name, not %s" % _shown(msg["process"])
    return _list_of(msg, "units", _unit_listed)


def _drop(msg):
    for f in ("units", "processes"):
        if msg.get(f) is not None and not _strings(msg[f]):
            return "`%s` is a list of names, not %s" % (f, _shown(msg[f]))
    return None


def _sated(msg):
    if msg.get("token") is None or isinstance(msg["token"], (dict, list)):
        return "`token` names a build, not %s" % _shown(msg.get("token"))
    if msg.get("uses") is not None and not _whole(msg["uses"], 0):
        return "`uses` is a whole number of tokens, 0 or more, or null, not %s" % _shown(
            msg["uses"]
        )
    return None


def _ports(msg):
    if not _key(msg.get("a")):
        return "`a` is a whole number, not %s" % _shown(msg.get("a"))
    if not (_whole(msg.get("n"), 1) and msg["n"] <= 32):
        return "`n` is how many ports, 1 to 32, not %s" % _shown(msg.get("n"))
    return None


def _ports_back(msg):
    ports = msg.get("ports")
    if not (isinstance(ports, list) and all(_whole(p, 1) for p in ports)):
        return "`ports` is a list of ports, not %s" % _shown(ports)
    return None


def _lease(msg):
    if not _key(msg.get("k")):
        return "`k` is a whole number, not %s" % _shown(msg.get("k"))
    if msg.get("ports") is not None and not (_whole(msg["ports"], 0) and msg["ports"] <= 32):
        return "`ports` is how many ports, 32 at most, not %s" % _shown(msg["ports"])
    if msg.get("tag") is not None and not _text(msg["tag"]):
        return "`tag` is a string, not %s" % _shown(msg["tag"])
    if msg.get("wait") is not None and not isinstance(msg["wait"], bool):
        return "`wait` is true or false, not %s" % _shown(msg["wait"])
    return None


def _of_lease(msg):
    for f in ("lease", "pid") if msg["t"] == "hold" else ("lease",):
        if not _whole(msg.get(f), 1):
            return "`%s` is a whole number, 1 or more, not %s" % (f, _shown(msg.get(f)))
    return None


def _now(msg):
    if msg.get("now") is not None and not isinstance(msg["now"], bool):
        return "`now` is true or false, not %s" % _shown(msg["now"])
    return None


def _stop(msg):
    if not _text(msg.get("job")) or not msg["job"].strip():
        return "`job` names a job, not %s" % _shown(msg.get("job"))
    return _now(msg)


CHECKS = {
    "hello": _hello,
    "ping": _ping,
    "stop": _stop,
    "stopping": _now,
    "offer": lambda m: _list_of(m, "units", _unit_in_offer),
    "done": _done,
    "void": _done,
    "withdraw": _withdraw,
    "units": _units,
    "drop": _drop,
    "sated": _sated,
    "ports": _ports,
    "ports_back": _ports_back,
    "lease": _lease,
    "hold": _of_lease,
    "release": _of_lease,
}


def problem(msg):
    """What is wrong in a message whose kind Warden checks, or None."""
    check = CHECKS.get(msg.get("t"))
    return check(msg) if check else None
