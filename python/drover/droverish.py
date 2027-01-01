"""Reading what a process says in Droverish (spec/droverish.md): its lines, and the units it lists.

One reader for `check`, `try` and `run` (the review of 0.17.2, section 5, stage 2): a unit's
attributes are read and checked here, and wherever a unit is used it is a `UnitSpec`. So are its
lines (the review of 0.29.0, SW-1): `read` makes a record of each, and `judge_after` is the rule
for a name in `after`, for `try` and `run` alike. `drover.process`, the process side, stays apart
and light.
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
MOST_PORTS = 1000  # that one `ports` line may ask for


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


def _whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _seconds(v):
    return _number(v) and v >= 0


# What a process says, read: one record for each kind of line, with the problems found in it as
# texts. `try` and `run` take the same records, so that neither takes what the other refuses (the
# review of 0.29.0, SW-1). What depends on the moment, a unit that is not running or a list line
# after `listed`, is the reader's caller's to judge.


@dataclass(frozen=True)
class Listing:
    """A `units` line: its entries as written, each read by `UnitSpec.read` where it is used
    ([] where `units` is no list), and its `slots`, None where it says none or says it wrongly."""

    entries: list
    slots: object
    problems: tuple = ()


@dataclass(frozen=True)
class Listed:
    """A `listed` line, with its `v`. One whose `listed` is not true has a problem."""

    v: object
    problems: tuple = ()


@dataclass(frozen=True)
class Done:
    """A `done` line. `result` is one of RESULTS, `error` where the line's is not one; `cases` a
    list and `out` a string, empty where the line's are wrong; `cpu` a number or None."""

    name: object
    result: str
    msg: object
    at: object
    cases: list
    out: str
    cpu: object
    problems: tuple = ()


@dataclass(frozen=True)
class Log:
    """A `log` line: `text` is a string, or None where it has none."""

    name: object
    text: object
    problems: tuple = ()


@dataclass(frozen=True)
class Progress:
    """A `progress` line, its values as given: with a problem, none of them is to be kept."""

    name: object
    n: object
    of: object
    cpu: object
    problems: tuple = ()


@dataclass(frozen=True)
class Ports:
    """A `ports` line: the process asks for `n` ports, for its unit `unit` or, with None, for as
    long as it runs (spec/droverish.md section 4d). `id` is None where the line's is wrong: then
    it cannot be answered."""

    n: object
    id: object
    unit: object = None
    problems: tuple = ()


@dataclass(frozen=True)
class Ready:
    """A `ready` line: reserved, and passed over (spec/droverish.md section 2)."""

    problems: tuple = ()


@dataclass(frozen=True)
class Unknown:
    """A protocol line of no kind this side knows."""

    msg: dict
    problems: tuple = ()


def read(msg):
    """The record of a protocol line, the object `parse` returned. A line's kind is the first
    of `units`, `listed`, `log`, `progress`, `done`, `ports` and `ready` it holds (spec/droverish.md
    section 2 allows one)."""
    if "units" in msg:
        problems = listing_problems(msg)
        entries = msg["units"] if isinstance(msg["units"], list) else []
        slots = None
        if "slots" in msg and not any(p.startswith("`slots`") for p in problems):
            slots = msg["slots"]
        return Listing(entries, slots, tuple(problems))
    if "listed" in msg:
        return Listed(msg.get("v"), () if msg["listed"] is True else ("`listed` is not true",))
    if "log" in msg:
        name, text = msg["log"], msg.get("text")
        if isinstance(text, str):
            return Log(name, text)
        return Log(name, None, ("a `log` line for %s has no `text`" % (name,),))
    if "progress" in msg:
        name, n, of, cpu = msg["progress"], msg.get("n"), msg.get("of"), msg.get("cpu")
        problems = ()
        if "cpu" in msg and not _seconds(cpu):
            problems = (
                "unit %s: `cpu` in a `progress` line must be a number of seconds not below 0: %s"
                % (name, json.dumps(msg)[:120]),
            )
        elif "cpu" in msg and n is None and of is None:
            pass  # a report of the unit's CPU time so far, and nothing else
        elif not _seconds(n) or not (of is None or _seconds(of)):
            problems = (
                "unit %s: `progress` needs `n`, and `of` if given, as numbers not below 0: %s"
                % (name, json.dumps(msg)[:120]),
            )
        return Progress(name, n, of, cpu, problems)
    if "done" in msg:
        result = msg.get("result")
        problems = []
        if result not in RESULTS:
            problems.append("`result` is %r; it must be one of %s" % (result, ", ".join(RESULTS)))
            result = "error"
        problems += done_problems(msg)
        cases = msg.get("cases", [])
        out = msg.get("out", "")
        cpu = msg.get("cpu")
        return Done(
            msg["done"],
            result,
            msg.get("msg"),
            msg.get("at"),
            cases if isinstance(cases, list) else [],
            out if isinstance(out, str) else "",
            cpu if _number(cpu) else None,
            tuple(problems),
        )
    if "ports" in msg:
        n, ident, unit = msg["ports"], msg.get("id"), msg.get("unit")
        problems = []
        if not (_whole(n) and 1 <= n <= MOST_PORTS):
            problems.append(
                "`ports` is how many are asked for, a whole number from 1 to %d, not %s"
                % (MOST_PORTS, json.dumps(n)[:80])
            )
        if not (_whole(ident) or (isinstance(ident, str) and ident)):
            problems.append(
                "a `ports` line needs an `id`, a string or a whole number: %s"
                % json.dumps(msg)[:120]
            )
            ident = None
        if unit is not None and not isinstance(unit, str):
            problems.append("`unit` in a `ports` line is a unit's name, not %s" % json.dumps(unit))
        return Ports(n, ident, unit, tuple(problems))
    if "ready" in msg:
        return Ready()
    return Unknown(msg, ("unknown protocol line (ignored): %s" % json.dumps(msg)[:120],))


def follows(after, units):
    """The names of the units that one whose `after` is `after` must follow. "all" is every
    unit of `units`, pairs of a name and its `after`, that does not itself say so."""
    if after == "all":
        return [name for name, theirs in units if theirs != "all"]
    if not isinstance(after, list):
        return []
    return [a if isinstance(a, str) else a.get("name") for a in after if isinstance(a, (str, dict))]


def not_listed(units, names):
    """(unit, name) for each name in the `after` of `units`, pairs of a unit's name and its
    `after`, that is not among `names`, in order: a mistake once the namespace has said `listed`
    (spec/droverish.md section 3). One rule for `try` and `run --list` (SW-1). "all" names only
    what was listed."""
    return [
        (unit, a)
        for unit, after in units
        if after != "all"
        for a in follows(after, None)
        if a not in names
    ]


def judge_after(after, lookup, listing=False):
    """Whether a unit whose `after` is the list `after` may start: "go", "wait", or why it will
    never run (spec/droverish.md section 3). `lookup(name)` is None for a name its namespace has
    not listed, else (key, final, passed) of that unit: its full name, whether it will change no
    more, and whether it passed in the sense of `after` (pass or skip, or not selected).
    `listing`: a process of the namespace may list more yet, so a name not listed may come. A
    pair that says `"ended": true` needs the unit only to have ended. One rule for `run` and `try`
    (the review of 0.29.0, SW-1; the owner, 2026-12-27, "Try as run")."""
    for name in follows(after, None):
        if not isinstance(name, str) or not name:
            continue  # a unit with such an `after` is refused as it is listed
        it = lookup(name)
        if it is None:
            if listing:
                return "wait"
            return "it follows `%s`, which no process of its namespace listed" % name
        key, final, passed = it
        if not final:
            return "wait"
        ended = any(isinstance(a, dict) and a.get("name") == name and a.get("ended") for a in after)
        if not ended and not passed:
            return "it follows %s, which did not pass" % key
    return "go"
