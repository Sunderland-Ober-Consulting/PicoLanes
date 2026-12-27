"""Reading what a process says in Droverish (spec/droverish.md): its lines, and the units it lists.

One reader for `check`, `try` and `run` (the review of 0.17.2, section 5, stage 2): a unit's
attributes are read and checked here, and wherever a unit is used it is a `UnitSpec`.
`drover.process`, the process side, stays apart and light.
"""

import json
import math
from dataclasses import dataclass, field

from .process import PREFIX, RESULTS

UNIT = {
    "name",
    "runs",
    "cpu",
    "wall",
    "w",
    "needs",
    "expect",
    "after",
    "retry",
    "sensitive",
    "fresh",
    "exclusive",
    "group",
    "measure",
    "skip",
    "priority",
    "backstop",
}
# How a unit's work stands to everything else on the machine (since version 0.17): `batch`, below
# normal priority, or `timing`, above it, on a limited number of lanes over all jobs.
PRIORITIES = ("batch", "timing")


def parse(line):
    """One line of a process's standard output, its line end taken off. Returns (message, None)
    for a protocol line, (None, None) for ordinary output, and (None, why) for a protocol line
    that cannot be read."""
    if not line.startswith(PREFIX):
        return None, None
    try:
        msg = json.loads(line[len(PREFIX) :])
    except ValueError:
        return None, "a protocol line is not JSON: %s" % line[:160]
    if not isinstance(msg, dict):
        return None, "a protocol line is not a JSON object: %s" % line[:160]
    return msg, None


def unit_problems(attrs):
    """What is wrong in a unit's attributes, by spec/droverish.md section 3: a list of texts, empty
    if nothing is. A list's `name` is checked by `UnitSpec.read`; the rest here, so that
    `check`, `try` and `run` read them alike (the review of 0.17.2, SP-3, FA-1)."""
    out = []

    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    for key in ("cpu", "wall"):
        if key in attrs and not (number(attrs[key]) and attrs[key] > 0):
            out.append(
                "`%s` is a number of seconds above 0, not %s" % (key, json.dumps(attrs[key]))
            )
    if "expect" in attrs and not (number(attrs["expect"]) and attrs["expect"] >= 0):
        out.append(
            "`expect` is a number of seconds, 0 or more, not %s" % json.dumps(attrs["expect"])
        )
    for key, least in (("w", 1), ("retry", 0), ("backstop", 0)):
        v = attrs.get(key, least)
        if isinstance(v, bool) or not isinstance(v, int) or v < least:
            out.append("`%s` is a whole number, %d or more, not %s" % (key, least, json.dumps(v)))
    for key in ("sensitive", "exclusive"):
        if key in attrs and not isinstance(attrs[key], bool):
            out.append("`%s` is true or false, not %s" % (key, json.dumps(attrs[key])))
    if "skip" in attrs and not isinstance(attrs["skip"], str):
        out.append("`skip` is a string, its reason, not %s" % json.dumps(attrs["skip"]))
    if "priority" in attrs and attrs["priority"] not in PRIORITIES:
        out.append(
            "`priority` is %s, not %s"
            % (" or ".join("`%s`" % p for p in PRIORITIES), json.dumps(attrs["priority"]))
        )
    after = attrs.get("after", [])
    if after != "all" and not (
        isinstance(after, list)
        and all(
            (isinstance(a, str) and a)
            or (
                isinstance(a, dict)
                and isinstance(a.get("name"), str)
                and a["name"]
                and isinstance(a.get("ended", False), bool)
                and not set(a) - {"name", "ended"}
            )
            for a in after
        )
    ):
        out.append(
            '`after` is "all" or a list of names and {"name": ..., "ended": true}, '
            "not %s" % json.dumps(after)[:80]
        )
    needs = attrs.get("needs", [])
    if not isinstance(needs, list):
        out.append("`needs` is a list of resource requests, not %s" % json.dumps(needs)[:80])
    else:
        for it in needs:
            if isinstance(it, str) and it:
                continue
            if isinstance(it, dict) and "tree" in it:
                out.append(
                    "a tree is held for the whole job, in its header's `needs`: a unit "
                    "cannot ask for one"
                )
            elif not (
                isinstance(it, dict)
                and isinstance(it.get("name"), str)
                and it["name"]
                and it.get("mode", "exclusive") in ("exclusive", "shared")
                and not set(it) - {"name", "mode"}
            ):
                out.append(
                    'a request in `needs` is a name or {"name": ..., "mode": "shared"}, '
                    "not %s" % json.dumps(it)[:80]
                )
    return out


@dataclass(frozen=True)
class UnitSpec:
    """A unit's attributes, read and checked: each of a type it may be used as."""

    name: str
    w: int = 1
    wall: object = None  # seconds, or None
    cpu: object = None  # seconds, or None
    expect: object = None  # seconds, or None
    retry: int = 0
    after: object = field(default_factory=list)  # "all", or a list as written
    needs: list = field(default_factory=list)  # as written
    exclusive: bool = False
    sensitive: bool = False
    skip: object = None  # its reason, or None
    backstop: int = 0  # lanes claimed beside `w` and left idle
    priority: object = None  # "batch", "timing", or None to take its process's

    @classmethod
    def read(cls, entry, defaults=None):
        """A unit as a process listed it, over its process's `defaults`. Returns the unit, the
        problems with it, and the attributes nobody knows. With a problem the unit is one with
        nothing but its name, which is not run; with no name it is None."""
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("name"), str)
            or not entry["name"]
        ):
            return None, ["a list entry needs a `name`: %s" % json.dumps(entry)[:120]], []
        name = entry["name"]
        attrs = dict(defaults or {})
        attrs.update(entry)
        problems = (
            ["a name may not hold control characters"]
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in name)
            else []
        ) + unit_problems(attrs)
        unknown = sorted(k for k in entry if k not in UNIT)
        if problems:
            return cls(name), problems, unknown
        return cls.of(name, attrs), [], unknown

    @classmethod
    def of(cls, name, attrs):
        """A unit of attributes that `unit_problems` has found nothing wrong in."""
        return cls(
            name=name,
            w=attrs.get("w", 1),
            wall=attrs.get("wall"),
            cpu=attrs.get("cpu"),
            expect=attrs.get("expect"),
            retry=attrs.get("retry", 0),
            after=attrs.get("after", []),
            needs=attrs.get("needs", []),
            exclusive=attrs.get("exclusive", False) is True,
            sensitive=attrs.get("sensitive", False) is True,
            skip=attrs.get("skip"),
            backstop=attrs.get("backstop", 0),
            priority=attrs.get("priority"),
        )


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def listing_problems(msg):
    """What is wrong with a `units` line beside each unit's own (`unit_problems`): one checker
    for `try` and `run`, where `run` took what `try` refused (the review of 0.29.0, SW-1)."""
    out = []
    if not isinstance(msg.get("units"), list):
        out.append("`units` must be a list")
    if "slots" in msg:
        n = msg["slots"]
        if not (isinstance(n, int) and not isinstance(n, bool) and n >= 1):
            out.append("`slots` must be a whole number, 1 or more: %r" % (n,))
    return out


def done_problems(msg):
    """What is wrong with a `done` line beside its `result`: its `cases`, `out` and `cpu`. One
    checker for `try` and `run` (SW-1)."""
    out = []
    cases = msg.get("cases", [])
    if not isinstance(cases, list):
        out.append("`cases` must be a list")
        cases = []
    for c in cases:
        if not (
            isinstance(c, dict)
            and isinstance(c.get("name"), str)
            and c.get("result") in RESULTS
            and all(c.get(k) is None or _number(c[k]) for k in ("wall", "cpu"))
        ):
            out.append(
                "a case needs `name` and `result`, and its times are numbers: %s"
                % json.dumps(c)[:120]
            )
            break
    if not isinstance(msg.get("out", ""), str):
        out.append("`out` must be a string")
    cpu = msg.get("cpu")
    if cpu is not None and not _number(cpu):
        out.append("`cpu` must be a number of seconds")
    return out


def follows(after, units):
    """The names of the units that one whose `after` is `after` must follow. "all" is every
    unit of `units`, pairs of a name and its `after`, that does not itself say so."""
    if after == "all":
        return [name for name, theirs in units if theirs != "all"]
    if not isinstance(after, list):
        return []
    return [a if isinstance(a, str) else a.get("name") for a in after if isinstance(a, (str, dict))]
