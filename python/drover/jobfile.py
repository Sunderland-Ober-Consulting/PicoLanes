"""Reading and checking a job file (spec/job-file.md).

    job, problems = check("all.job.json", params={"cc": "gcc"})

`problems` is a list of Problem; the file is good when none has level "error". `job` is a `Job`,
the file with defaults filled in and placeholders expanded, or None when it could not be read at
all. What came with which version of the specification is the table `SINCE`.

Nothing is started and WSL is not touched. For a process whose host is wsl, the command is not
looked for, since that would mean starting WSL.
"""

import json
import os
import re
import sys
from dataclasses import dataclass

import lanebase

from . import SPEC, launch, lockfile, refusal, supported

# A unit's attributes are read in droverish.py; these names are kept for their users.
from .droverish import PRIORITIES, UNIT, unit_problems
from .match import matches, may_begin

HEADER = {
    "project",
    "job",
    "version",
    "limits",
    "params",
    "env",
    "needs",
    "resources",
    "services",
    "sets",
    "wsl",
    "logs",
    "priority",
    "processes",
}
PROCESS = {
    "name",
    "run",
    "cwd",
    "env",
    "host",
    "plain",
    "namespace",
    "after",
    "copies",
    "width",
    "follows",
    "uses",
    "backstop",
    "priority",
    "holds",
    "desktop",
    "port",
    "leave",
    "defaults",
    "tool",
    "on_timeout",
    "sensitive",
    "secret_env",
    "wrapper",
    "artefacts",
    "scratch",
}
DROPPED = {
    "list": "`list` and `each` were dropped: give the program a flag that makes it speak "
    "Droverish (spec/droverish.md section 6)",
    "each": "`list` and `each` were dropped: give the program a flag that makes it speak "
    "Droverish (spec/droverish.md section 6)",
}
for _key in ("judge", "cases"):  # placeholders: kept out of use, possibly specified later
    DROPPED[_key] = (
        "`%s` is a reserved name with no meaning yet: do not use it. A program that needs more "
        "than its exit code speaks Droverish and judges itself" % _key
    )
# Attributes of a unit that a process gives its units in `defaults`, a plain one its only unit. Who
# writes one on the process itself is told where it goes (the review of 0.17.2, SP-9).
UNIT_S = ("cpu", "expect", "needs", "retry", "w", "wall")
RESERVED = {"root", "jobdir", "n", "port"}
PATHS = {"root": "", "jobdir": ""}  # the placeholders a parameter's value may hold
# `{python}`, the Python this Drover runs under (job-file.md section 2a; since version 0.30).
# From then it is no parameter's name; in an older file a parameter of that name stays its own.
PYTHON = "python"
WSL_PYTHON = (
    "`{python}` is the Python Drover runs under, which a process inside WSL cannot start: "
    "name the one it has, such as `python3`"
)


class Refused(str):
    """A placeholder's value that is a mistake where it is used: `expand` says this text."""


SCOPES = ("job", "project", "machine")
LEAVE_MOST = 60  # the most seconds a process's `leave` may give it (section 6h)
DESKTOP = ("desktop", "slot")  # what a copy on a desktop of its own has in place of these
PORT_SHOWN = "<port>"  # {port} where no copy's port is known: in `check`, and to show
SERVICE = {
    "name",
    "run",
    "cwd",
    "env",
    "scope",
    "version",
    "ready",
    "stop",
    "hold",
    "lanes",
    "busy",
}
BUSY = ("wait", "start")


class Problem:
    def __init__(self, level, where, text):
        self.level, self.where, self.text = level, where, text

    def __str__(self):
        return "%s: %s: %s" % (self.level, self.where, self.text)

    __repr__ = __str__


class _Check:
    def __init__(self):
        self.problems = []

    def error(self, where, text):
        self.problems.append(Problem("error", where, text))

    def warn(self, where, text):
        self.problems.append(Problem("warning", where, text))

    def typed(self, where, obj, key, kind, what, required=False):
        """Fetch obj[key], which must be of `kind`. Returns the value or None."""
        if key not in obj:
            if required:
                self.error(where, "`%s` is missing" % key)
            return None
        v = obj[key]
        ok = isinstance(v, kind) and (kind is bool or not isinstance(v, bool))
        if not ok:
            self.error("%s.%s" % (where, key), "must be %s" % what)
            return None
        return v

    def strings(self, where, obj, key, what="a list of strings", required=False, nonempty=False):
        v = self.typed(where, obj, key, list, what, required)
        if v is None:
            return None
        if not all(isinstance(s, str) for s in v) or (nonempty and not v):
            self.error("%s.%s" % (where, key), "must be %s" % what)
            return None
        return v


def subst_target(drive):
    """The real path behind a `subst` drive such as 'O:', or None if it is an ordinary drive."""
    if sys.platform != "win32":
        return None
    import ctypes

    buf = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.QueryDosDeviceW(drive, buf, len(buf)):
        return None
    target = buf.value
    if target.startswith("\\??\\") and not target.startswith("\\??\\UNC\\"):
        return target[4:]
    return None


def to_wsl(path):
    """A Windows path as Linux sees it under /mnt, or None if it has no drive letter."""
    path = os.path.abspath(path)
    for _ in range(8):  # a subst may point at another
        drive, rest = os.path.splitdrive(path)
        target = subst_target(drive) if len(drive) == 2 else None
        if not target:
            break
        path = target.rstrip("\\") + rest
    drive, rest = os.path.splitdrive(path)
    if len(drive) != 2 or drive[1] != ":":
        return None
    return "/mnt/" + drive[0].lower() + rest.replace("\\", "/").rstrip("/")


def expand(text, values, on_problem):
    """Replace {name} in `text`. `{{` and `}}` are literal braces."""
    out, i = [], 0
    while i < len(text):
        if text.startswith("{{", i):
            out.append("{")
            i += 2
        elif text.startswith("}}", i):
            out.append("}")
            i += 2
        elif text[i] == "{":
            j = text.find("}", i)
            if j < 0:
                on_problem("`{` is not closed in %r; write `{{` for a literal brace" % text)
                out.append(text[i:])
                break
            name = text[i + 1 : j]
            if isinstance(values.get(name), Refused):
                on_problem(str(values[name]))
                out.append(text[i : j + 1])
            elif name in values:
                out.append(values[name])
            else:
                on_problem(
                    "placeholder {%s} names nothing; write `{{` and `}}` for literal braces" % name
                )
                out.append(text[i : j + 1])
            i = j + 1
        elif text[i] == "}":
            on_problem("stray `}` in %r; write `}}` for a literal brace" % text)
            out.append("}")
            i += 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


# System load (topics/system-load.md): a resource of Warden's own, which no job file declares.
# While a job holds it, the lanes to share are the machine's logical processors and two more,
# and Warden keeps those that nothing uses in busywork. Every job that asks for it holds it
# with the others.
LOAD = lanebase.LOAD


def _needs(c, where, items, used, modes=None, header=False):
    """Check a list of resource requests; collect the names used and, in `modes`, how each
    name is asked for: (where, name, "place" or "shared"). A tree is named "tree". A tree, and
    `wait`, belong to the header's `needs` alone: elsewhere the runner would drop them."""
    if not isinstance(items, list):
        c.error(where, "must be a list of resource requests")
        return
    for k, it in enumerate(items):
        w = "%s[%d]" % (where, k)
        if not header and isinstance(it, dict) and "wait" in it:
            c.error(
                w + ".wait",
                "`wait` is for what the job holds for its whole run, in the header's `needs`",
            )
        if not header and isinstance(it, dict) and "tree" in it:
            c.error(
                w,
                "a tree is held for the whole job, in the header's `needs`; a process or "
                "a unit cannot hold one",
            )
            continue
        if header and isinstance(it, dict) and "wait" in it and not isinstance(it["wait"], bool):
            c.error(w + ".wait", "must be true or false")
        if isinstance(it, str):
            used.append((w, it))
            if modes is not None:
                modes.append((w, it, "shared" if it == LOAD else "place"))
        elif isinstance(it, dict) and isinstance(it.get("tree"), str):
            extra = set(it) - {"tree", "mode", "wait", "lock"}
            if extra:
                c.error(w, "unknown field `%s` in a tree request" % sorted(extra)[0])
            if "lock" in it:
                why = lockfile.problem(it["lock"])
                if why:
                    c.error(w + ".lock", why)
                if it.get("mode") == "shared":
                    c.error(
                        w + ".lock",
                        "the lock is exclusive: two jobs that hold the tree shared would "
                        "refuse each other",
                    )
            if it.get("mode", "exclusive") not in ("exclusive", "shared"):
                c.error(w + ".mode", "must be `exclusive` or `shared`")
            if modes is not None:
                modes.append((w, "tree", "shared" if it.get("mode") == "shared" else "place"))
        elif isinstance(it, dict) and isinstance(it.get("name"), str):
            extra = set(it) - {"name", "mode", "wait"}
            if extra:
                c.error(w, "unknown field `%s` in a resource request" % sorted(extra)[0])
            if it.get("mode", "exclusive") not in ("exclusive", "shared"):
                c.error(w + ".mode", "must be `exclusive` or `shared`")
            if it["name"] == LOAD and it.get("mode") == "exclusive":
                c.error(
                    w + ".mode",
                    "`%s` is held together by every job that asks for it: "
                    "leave `mode` out, or say `shared`" % LOAD,
                )
            used.append((w, it["name"]))
            if modes is not None:
                shared = it.get("mode") == "shared" or it["name"] == LOAD
                modes.append((w, it["name"], "shared" if shared else "place"))
        else:
            c.error(w, 'must be a name, {"name": ..., "mode": "shared"} or {"tree": ...}')


# What came with which version of the specification (spec/CHANGES.md): a job file
# that says an earlier version may not use it. The minor version, and how a problem names it.
SINCE = {
    "services": (2, "`services`"),
    "sets": (3, "`sets`"),
    "tree mode": (6, "`mode` on a tree request"),
    "tree lock": (34, "`lock` on a tree request"),
    "limits.wait": (7, "`limits.wait`"),
    "limits.wall null": (33, "`null` for `limits.wall`"),
    "follows": (9, "`follows`"),
    "lanes": (10, "`lanes` and `busy`"),
    "uses": (10, "`uses`"),
    LOAD: (11, "`%s`" % LOAD),
    "backstop": (16, "`backstop`"),
    "priority": (17, "`priority`"),
    "port": (18, "`port`"),
    "leave": (19, "`leave`"),
    "units' backstop": (23, "`backstop` in `defaults`"),
    "params' paths": (25, "`{root}` or `{jobdir}` in a parameter's value"),
    PYTHON: (30, "`{python}`"),
    "desktop": (43, "what `desktop` does"),
}


def _before(version, minor):
    """True if a job file's `version` is 0.x with x below `minor`."""
    parts = str(version or "").split(".")
    return len(parts) >= 2 and parts[0] == "0" and parts[1].isdigit() and int(parts[1]) < minor


def _since_text(version, what):
    minor, named = SINCE[what]
    return (
        "%s came with version 0.%d of the specification, and this job file says it "
        'was written for %s: write "version": "0.%d"' % (named, minor, version, minor)
    )


def _since(c, where, version, what):
    """An error at `where` if the job file's `version` is older than what `what` came with."""
    if _before(version, SINCE[what][0]):
        c.error(where, _since_text(version, what))


def _reserved(name, version):
    """True if no parameter may have this name in a job file of this `version`."""
    return (
        name in RESERVED
        or (name == PYTHON and not _before(version, SINCE[PYTHON][0]))
        or (name in DESKTOP and not _before(version, SINCE["desktop"][0]))
    )


def _load_in(c, where, needs, version):
    """System load asked for in a list of needs: an error if the file is older than it."""
    if isinstance(needs, list):
        for k, it in enumerate(needs):
            if it == LOAD or (isinstance(it, dict) and it.get("name") == LOAD):
                _since(c, "%s[%d]" % (where, k), version, LOAD)


def _asks_load(needs):
    """Whether a list of needs asks for system load."""
    return isinstance(needs, list) and any(
        it == LOAD or (isinstance(it, dict) and it.get("name") == LOAD) for it in needs
    )


def _priority(c, where, owner, version):
    """The `priority` of a header, a process or a process's `defaults`, or None."""
    if "priority" not in owner:
        return None
    _since(c, where + ".priority", version, "priority")
    if owner["priority"] not in PRIORITIES:
        c.error(where + ".priority", "must be `batch` or `timing`")
        return None
    return owner["priority"]


def _after(c, where, value):
    """Normalise `after` to ('all' | list of (name, must_pass))."""
    if value == "all":
        return "all"
    if not isinstance(value, list):
        c.error(where, 'must be a list, or the string "all"')
        return []
    out = []
    for k, it in enumerate(value):
        w = "%s[%d]" % (where, k)
        if isinstance(it, str) and it:
            out.append((it, True))
        elif (
            isinstance(it, dict)
            and isinstance(it.get("name"), str)
            and set(it) <= {"name", "ended"}
            and isinstance(it.get("ended", False), bool)
        ):
            out.append((it["name"], not it.get("ended", False)))
        else:
            c.error(w, 'must be a name, or {"name": ..., "ended": true}')
    return out


_find_command = launch.find


@dataclass(frozen=True)
class Service:
    """A service the job declares, checked: its program and folder are full paths, since Warden
    starts it and Warden's PATH is not this session's."""

    name: str
    run: list
    cwd: str
    env: dict
    scope: str
    version: object  # a string, or None
    ready: dict
    stop: object  # a command, or None
    hold: float
    lanes: int  # since version 0.10
    busy: str

    def as_dict(self):
        """As it is sent to Warden in `hello`."""
        return {
            "lanes": self.lanes,
            "busy": self.busy,
            "name": self.name,
            "run": list(self.run),
            "cwd": self.cwd,
            "env": dict(self.env),
            "scope": self.scope,
            "version": self.version,
            "ready": dict(self.ready),
            "stop": list(self.stop) if self.stop else None,
            "hold": self.hold,
        }


@dataclass(frozen=True)
class Process:
    """A process of the job, checked. What it starts, and with what in its environment, is
    `command(n)` and `environment(n)`: `n` is the width it was given, or None for its least."""

    name: str
    host: str  # windows or wsl
    plain: bool
    namespace: object  # None for a plain process
    cwd: str  # as Windows sees it
    cwd_host: str  # as its host sees it
    job_env: dict  # the header's `env`, as its host sees it
    unbuilt: list  # fields it uses that Drover does not do yet
    artefacts: list  # patterns of a failed try's files to keep (topics/artefacts.md)
    port: bool  # each copy is given a port of its own (section 6g)
    desktop: bool  # each copy runs on a desktop of its own (section 6i)
    leave: object  # seconds to leave in when Drover ends it, or None (section 6h)
    copies: int
    width: object  # [least, most], or None
    after: object  # "all", or a list of (name, must_pass)
    defaults: dict
    holds: list
    sensitive: bool
    tool: object  # "ninja", or None
    follows: bool
    uses: list
    priority: str
    backstop: int
    on_timeout: object
    values: dict  # the placeholders' values for its host, {n} its least width
    raw_run: list
    raw_env: dict
    raw_wrapper: list

    def _values(self, n, port=None, lease=None):
        vals = self.values if n is None else dict(self.values, n=str(n))
        if lease is not None:
            vals = dict(vals, desktop=lease["desktop"], slot=str(lease["slot"]))
        return vals if port is None else dict(vals, port=str(port))

    def command(self, n=None, port=None, lease=None):
        """The wrapper, if there is one, then the command, with every placeholder replaced (the
        review of 0.17.2, FA-2: a wrapper's were checked and not replaced)."""
        vals = self._values(n, port, lease)
        return [expand(a, vals, lambda t: None) for a in self.raw_wrapper + self.raw_run]

    def environment(self, n=None, port=None, lease=None):
        """The process's own `env`, placeholders replaced; None removes a variable."""
        vals = self._values(n, port, lease)
        return {
            k: (None if v is None else expand(v, vals, lambda t: None))
            for k, v in self.raw_env.items()
        }

    @property
    def run(self):
        """Its command, without the wrapper, at its least width: to show."""
        vals = self._values(None)
        return [expand(a, vals, lambda t: None) for a in self.raw_run]


@dataclass(frozen=True)
class Job:
    """A job file, checked, with its defaults filled in."""

    project: object
    job: object
    root: str
    jobdir: str
    params: dict
    limits: dict
    wsl: dict
    env: dict
    processes: list
    resources: dict  # name -> {"count", "scope"}
    needs: list  # the header's, as written
    logs: object
    services: list
    sets: dict


class _Reading:
    """What `check` has learnt so far, which its parts share."""

    def __init__(self, c, job, root, jobdir):
        self.c, self.job, self.root, self.jobdir = c, job, root, jobdir
        self.version = job.get("version")
        self.values = {}  # the parameters' values
        self.scopes, self.resources = {}, {}
        self.used, self.held, self.asked = [], [], []
        self.service_names = set()
        self.by_name, self.spaces, self.afters = {}, {}, {}
        self.processes, self.services = [], []
        self.limits, self.wsl, self.env, self.job_priority = {}, {}, {}, None

    def env_of(self, where, obj, vals):
        c = self.c
        env = c.typed(where, obj, "env", dict, "an object of names and values") or {}
        out = {}
        for k, v in env.items():
            if v is None:
                out[k] = None
            elif isinstance(v, str):
                out[k] = expand(v, vals, lambda t: c.error("%s.env.%s" % (where, k), t))  # noqa: B023
            else:
                c.error(
                    "%s.env.%s" % (where, k), "must be a string, or null to remove the variable"
                )
        return out

    def host_values(self, host):
        if host == "wsl":
            r, j = to_wsl(self.root), to_wsl(self.jobdir)
            # Off Windows no path has one, and each such process is refused for what it is.
            if (r is None or j is None) and supported.INSIDE_WSL.on():
                self.c.error(
                    "header",
                    "the job file's folder has no drive letter, so WSL cannot be given its path",
                )
            paths = {"root": r or self.root, "jobdir": j or self.jobdir}
        else:
            paths = {"root": self.root, "jobdir": self.jobdir}
        # A parameter's value may hold `{root}` and `{jobdir}`, as this host has them, and no
        # other placeholder; its mistakes were said once, in `_header` (job-file.md section 2a).
        vals = {name: expand(v, paths, lambda t: None) for name, v in self.values.items()}
        vals.update(paths)
        if not _before(self.version, SINCE[PYTHON][0]):
            vals[PYTHON] = self.python(host)
        elif PYTHON not in vals:  # an older file's parameter of that name stays its own
            vals[PYTHON] = Refused(_since_text(self.version, PYTHON))
        return vals

    @staticmethod
    def python(host):
        """What `{python}` is for a process of this host: the Python Drover runs under."""
        if host == "wsl":
            return Refused(WSL_PYTHON)
        if not sys.executable:
            return Refused("`{python}`: the Python Drover runs under is not known")
        return sys.executable


def _object(c, path, pairs):
    """An object of the file. A key it has twice is a mistake: JSON's reader keeps the last alone,
    and an `after` could vanish so, and the run still pass (the review of 0.17.2, SP-6; the owner,
    2026-12-31, "Make it an error")."""
    out = {}
    for key, value in pairs:
        if key in out:
            c.error(path, "gives `%s` twice in one object" % key)
        out[key] = value
    return out


def check(path, params=None, jobdir=None):
    """Read and check the job file at `path`. Returns the job, a `Job`, and the problems; the job
    is None when the file could not be read at all.

    params  values for the job's parameters, over the defaults in its header
    jobdir  the job's folder, for {jobdir}; left out, a stand-in path is used
    """
    c = _Check()
    path = os.path.abspath(path)
    try:
        with open(path, encoding="utf-8") as f:
            job = json.load(f, object_pairs_hook=lambda pairs: _object(c, path, pairs))
    except OSError as e:
        c.error(path, "cannot be read: %s" % e.strerror)
        return None, c.problems
    except ValueError as e:
        c.error(path, "is not JSON: %s" % e)
        return None, c.problems
    if not isinstance(job, dict):
        c.error(path, "must be a JSON object")
        return None, c.problems

    root = os.path.dirname(path)
    jobdir = os.path.abspath(jobdir) if jobdir else os.path.join(root, "<jobdir>")
    r = _Reading(c, job, root, jobdir)
    _header(r, params)
    _services(r)
    _processes(r)
    _order(r)
    _resources(r)
    sets = _sets(r)
    return Job(
        project=job.get("project"),
        job=job.get("job"),
        root=root,
        jobdir=jobdir,
        params=r.values,
        limits=r.limits,
        wsl=r.wsl,
        env=r.env,
        processes=r.processes,
        resources=r.resources,
        needs=job.get("needs") if isinstance(job.get("needs"), list) else [],
        logs=job.get("logs"),
        services=r.services,
        sets=sets,
    ), c.problems


def _header(r, params):
    """The header: its fields, limits, parameters, WSL, resources, the job's own needs and env."""
    c, job = r.c, r.job
    for key in sorted(set(job) - HEADER):
        c.error("header", DROPPED.get(key, "unknown field `%s`" % key))
    c.typed("header", job, "project", str, "a string", required=True)
    c.typed("header", job, "job", str, "a string", required=True)
    if isinstance(r.version, (int, float)) and not isinstance(r.version, bool):
        c.error(
            "header.version",
            'names the specification\'s version as a string: write "version": "%s"' % SPEC,
        )
    else:
        problem = refusal(r.version, "the job file")
        if problem:
            c.error("header.version", problem)
    limits = c.typed("header", job, "limits", dict, "an object with `cpu`, `wall` and `wait`")
    for k, v in (limits or {}).items():
        if k == "wait":
            _since(c, "header.limits.wait", r.version, "limits.wait")
        if k == "wait" and v is None:
            continue  # no wait limit: the job waits as long as it must
        if k == "wall" and v is None:
            _since(c, "header.limits.wall", r.version, "limits.wall null")
            continue  # no limit, nor Warden's default one for a unit that names none
        if k not in ("cpu", "wall", "wait"):
            c.error("header.limits", "unknown limit `%s`" % k)
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            c.error("header.limits.%s" % k, "must be a number of seconds above 0")
    r.limits = limits or {}
    c.typed("header", job, "logs", str, "a path")
    r.job_priority = _priority(c, "header", job, r.version)

    # Parameters: the header's defaults, then the caller's.
    declared = c.typed("header", job, "params", dict, "an object of names and default values") or {}
    for name, default in declared.items():
        if _reserved(name, r.version):
            c.error("header.params.%s" % name, "`%s` is reserved" % name)
        elif default is not None and not isinstance(default, str):
            c.error("header.params.%s" % name, "the default must be a string, or null for none")
        elif default is not None:
            r.values[name] = default
    given = set()
    for name, v in (params or {}).items():
        if name not in declared:
            c.error("--param %s" % name, "the job file declares no such parameter")
        else:
            r.values[name] = str(v)
            given.add(name)
    for name in declared:
        if name not in r.values and not _reserved(name, r.version):
            c.error("header.params.%s" % name, "has no default and no value was given")
            r.values[name] = "<%s>" % name
    # Inside a value, the caller's too, `{root}` and `{jobdir}` are the one placeholders, and
    # `{{` `}}` literal braces (the owner, 2026-12-21). The value stays as written: it is part
    # of the job's history key, and `{jobdir}` differs in every run.
    for name in [n for n in declared if n in r.values and not _reserved(n, r.version)]:
        where = "--param %s" % name if name in given else "header.params.%s" % name
        value = r.values[name]
        expand(value, PATHS, lambda t: c.error(where, t))  # noqa: B023
        if set(re.findall(r"\{([^{}]*)\}", value.replace("{{", "").replace("}}", ""))) & set(PATHS):
            _since(c, where, r.version, "params' paths")

    r.wsl = c.typed("header", job, "wsl", dict, "an object with `distro` and `user`") or {}
    for k in r.wsl:
        if k not in ("distro", "user") or not isinstance(r.wsl[k], str):
            c.error("header.wsl.%s" % k, "only `distro` and `user`, both strings")

    # Resources declared here.
    for k, res in enumerate(
        c.typed("header", job, "resources", list, "a list of declarations") or []
    ):
        w = "header.resources[%d]" % k
        if not isinstance(res, dict) or not isinstance(res.get("name"), str) or not res["name"]:
            c.error(w, "must be an object with a `name`")
            continue
        for extra in sorted(set(res) - {"name", "count", "scope"}):
            c.error(w, "unknown field `%s`" % extra)
        count = res.get("count", 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            c.error(w + ".count", "must be a whole number, 1 or more")
        if res.get("scope", "job") not in SCOPES:
            c.error(w + ".scope", "must be one of %s" % ", ".join(SCOPES))
        if res["name"] == LOAD:
            c.error(
                w, "`%s` is Warden's own resource and is not declared: ask for it in `needs`" % LOAD
            )
            continue
        if res["name"] in r.scopes:
            c.error(w, "`%s` is declared twice" % res["name"])
        r.scopes[res["name"]] = res.get("scope", "job")
        r.resources[res["name"]] = {
            "count": count if isinstance(count, int) else 1,
            "scope": res.get("scope", "job"),
        }

    if "needs" in job:
        _needs(c, "header.needs", job["needs"], r.used, r.held, header=True)
        for where, name, mode in r.held:
            if name == "tree" and mode == "shared":
                _since(c, where + ".mode", r.version, "tree mode")
        for k, it in enumerate(job["needs"] if isinstance(job["needs"], list) else ()):
            if isinstance(it, dict) and "tree" in it and "lock" in it:
                _since(c, "header.needs[%d].lock" % k, r.version, "tree lock")
        _load_in(c, "header.needs", job["needs"], r.version)
    r.env = r.env_of("header", job, r.host_values("windows"))


def _services(r):
    """Services: long-lived processes the job holds for its whole run. Warden starts them, so
    the program and the folder are made full paths here: Warden's PATH is not this session's."""
    c, job = r.c, r.job
    services = c.typed("header", job, "services", list, "a list of services") or []
    if services:
        _since(c, "header.services", r.version, "services")
    for k, s in enumerate(services):
        w = "header.services[%d]" % k
        if not isinstance(s, dict) or not isinstance(s.get("name"), str) or not s["name"]:
            c.error(w, "must be an object with a `name` and a `run`")
            continue
        w = "service %s" % s["name"]
        for extra in sorted(set(s) - SERVICE):
            c.error(w, "unknown field `%s`" % extra)
        if s["name"] in r.service_names:
            c.error(w, "the name is used twice")
        r.service_names.add(s["name"])
        if any(
            isinstance(a, str) and a.replace("\\", "/").endswith("services/tbbroker/hold.py")
            for a in s.get("run") or ()
        ):
            # Said for itself: Warden would only say that Python found no such file.
            c.error(
                w,
                "the shared service `tbbroker` is gone since release 0.44.0: take it out of "
                "`services`. Warden has the broker running; a process that is to run on a private "
                'desktop says "desktop": true, and one that asks the broker itself goes on so',
            )
            continue
        vals = r.host_values("windows")
        cwd = s.get("cwd", "")
        if not isinstance(cwd, str):
            c.error(w + ".cwd", "must be a string")
            cwd = ""
        cwd = os.path.normpath(
            os.path.join(r.root, expand(cwd, vals, lambda t: c.error(w + ".cwd", t)))  # noqa: B023
        )
        if not os.path.isdir(cwd):
            c.error(w + ".cwd", "no such folder: %s" % cwd)

        def command(key, required):
            cmd = (
                c.strings(w, s, key, "a command as a non-empty list of strings", required, True)  # noqa: B023
                or []
            )
            cmd = [expand(a, vals, lambda t: c.error("%s.%s" % (w, key), t)) for a in cmd]  # noqa: B023
            if cmd and os.path.isdir(cwd):  # noqa: B023
                found = _find_command(cmd[0], cwd)  # noqa: B023
                if found:
                    cmd[0] = os.path.abspath(found)
                    why = launch.refused(cmd) if launch.is_batch(found) else None
                    if why:
                        c.error("%s.%s" % (w, key), why)  # noqa: B023
                else:
                    c.error("%s.%s" % (w, key), "command not found: %s" % cmd[0])  # noqa: B023
            return cmd

        run_x = command("run", True)
        stop_x = command("stop", False) if "stop" in s else None
        if s.get("scope", "job") not in SCOPES:
            c.error(w + ".scope", "must be one of %s" % ", ".join(SCOPES))
        c.typed(w, s, "version", str, "a string")
        hold = s.get("hold", 0)
        if isinstance(hold, bool) or not isinstance(hold, (int, float)) or hold < 0:
            c.error(w + ".hold", "must be a number of seconds, 0 or more")
            hold = 0
        ready = c.typed(w, s, "ready", dict, "an object with `pipe`, `line` or `seconds`") or {}
        ways = [x for x in ("pipe", "line", "seconds") if x in ready]
        for extra in sorted(set(ready) - {"pipe", "line", "seconds", "within"}):
            c.error(w + ".ready", "unknown field `%s`" % extra)
        if len(ways) > 1:
            c.error(w + ".ready", "says one way to tell: `pipe`, `line` or `seconds`")
        for x in ("pipe", "line"):
            if x in ready and (not isinstance(ready[x], str) or not ready[x]):
                c.error("%s.ready.%s" % (w, x), "must be a non-empty string")
        for x in ("seconds", "within"):
            if x in ready and (
                isinstance(ready[x], bool)
                or not isinstance(ready[x], (int, float))
                or ready[x] < 0
                or (x == "within" and ready[x] == 0)
            ):
                c.error("%s.ready.%s" % (w, x), "must be a number of seconds")
        # The lanes the service's own work takes (since version 0.10): Warden counts them
        # while a unit that names the service in `uses` runs. `busy` says what the first such
        # unit does when they are not free.
        lanes = s.get("lanes", 0)
        if isinstance(lanes, bool) or not isinstance(lanes, int) or lanes < 0:
            c.error(w + ".lanes", "must be a whole number of lanes, 0 or more")
            lanes = 0
        busy = s.get("busy", "wait")
        if busy not in BUSY:
            c.error(w + ".busy", "must be one of %s" % ", ".join(BUSY))
            busy = "wait"
        elif "busy" in s and not lanes:
            c.error(w + ".busy", "says what becomes of the service's `lanes`, and it has none")
        if "lanes" in s or "busy" in s:
            _since(c, w + (".lanes" if "lanes" in s else ".busy"), r.version, "lanes")
        env = dict(r.env)
        env.update(r.env_of(w, s, vals))
        r.services.append(
            Service(
                lanes=lanes,
                busy=busy,
                name=s["name"],
                run=run_x,
                cwd=cwd,
                env=env,
                scope=s.get("scope", "job"),
                version=s.get("version") if isinstance(s.get("version"), str) else None,
                ready=ready,
                stop=stop_x or None,
                hold=hold,
            )
        )


def _processes(r):
    c, job = r.c, r.job
    procs = c.typed("header", job, "processes", list, "a list of processes", required=True)
    if procs is not None and not procs:
        c.error("header.processes", "is empty")
    header_env = job.get("env") if isinstance(job.get("env"), dict) else {}
    for k, p in enumerate(procs or []):
        _process(r, k, p, header_env)


def _process(r, k, p, header_env):
    c, job = r.c, r.job
    w = "processes[%d]" % k
    if not isinstance(p, dict):
        c.error(w, "must be an object")
        return
    name = c.typed(w, p, "name", str, "a string", required=True)
    if name == "":
        c.error(w + ".name", "must not be empty")
    if name:
        w = "process %s" % name
        if "/" in name or name == "all":
            c.error(w, "a process name may not contain `/` or be `all`")
        if name in r.by_name:
            c.error(w, "the name is used twice")
        r.by_name[name] = p
    for key in sorted(set(p) - PROCESS):
        text = DROPPED.get(key, "unknown field `%s`" % key)
        if key in UNIT_S:
            text += ' of a process: it is a unit\'s, and goes into `defaults`: "defaults": %s' % (
                json.dumps({key: p[key]})
            )
        c.error(w, text)

    host = p.get("host", "windows")
    if host not in ("windows", "wsl"):
        c.error(w + ".host", "must be `windows` or `wsl`")
        host = "windows"
    if host == "wsl" and not supported.INSIDE_WSL.on():
        c.error(w + ".host", supported.INSIDE_WSL.lacking)
    plain = c.typed(w, p, "plain", bool, "true or false") or False
    for flag in ("desktop", "port", "sensitive"):
        c.typed(w, p, flag, bool, "true or false")
    copies = p.get("copies", 1)
    if isinstance(copies, bool) or not isinstance(copies, int) or copies < 1:
        c.error(w + ".copies", "must be a whole number, 1 or more")
    if plain:
        for key in ("namespace", "copies"):
            if key in p and not (key == "copies" and copies == 1):
                c.error(w + "." + key, "a plain process is one unit; `%s` does not apply" % key)
    else:
        for key in ("width", "tool", "follows"):
            if key in p:
                c.error(w + "." + key, "applies to a plain process only")
    # The services whose own work this process's units cause (since version 0.10): the
    # lanes of each count while a unit of the process runs.
    uses = c.strings(w, p, "uses", "a list of the names of services", False, True) or []
    for service_name in uses:
        if service_name not in r.service_names:
            c.error(w + ".uses", "`%s` is not a service of this job file" % service_name)
    if "uses" in p:
        _since(c, w + ".uses", r.version, "uses")
    follows = c.typed(w, p, "follows", bool, "true or false") or False
    if follows and plain:
        if "tool" in p:
            c.error(
                w + ".follows",
                "a ninja build takes its width from Drover already; `follows` does not apply",
            )
        elif "width" not in p:
            c.error(w + ".follows", 'is for a process with a `width`: write "width": [least, most]')
        _since(c, w + ".follows", r.version, "follows")
    # Lanes the process claims beside its own and leaves idle (since version 0.16), so that
    # less runs beside a load-sensitive one.
    backstop = p.get("backstop", 0)
    if isinstance(backstop, bool) or not isinstance(backstop, int) or backstop < 0:
        c.error(w + ".backstop", "must be a whole number of lanes, 0 or more")
        backstop = 0
    if "backstop" in p:
        if not plain:
            c.error(
                w + ".backstop",
                "applies to a plain process only: a unit that a process lists says "
                "its own, or the process says it for all of them in `defaults`",
            )
        elif "tool" in p or follows:
            c.error(
                w + ".backstop",
                "does not apply to a ninja build or to a process that "
                "`follows`, whose lanes come and go as it runs",
            )
        _since(c, w + ".backstop", r.version, "backstop")
    if plain and "tool" in p:
        if p["tool"] != "ninja":
            c.error(w + ".tool", 'the only tool Drover knows is "ninja"')
        elif "width" in p:
            c.error(
                w + ".width",
                "a ninja build takes its width from Drover as it runs; `width` does not apply",
            )
        elif isinstance(p.get("run"), list) and any(
            isinstance(a, str) and re.match(r"-j\d*$", a) for a in p["run"]
        ):
            c.error(
                w + ".run", "a ninja build takes its width from Drover as it runs: leave -j out"
            )
    if host == "wsl" and p.get("desktop"):
        c.error(w + ".desktop", "a desktop is a Windows thing")
    if p.get("artefacts") and not supported.ARTEFACTS.on(host):
        c.warn(w + ".artefacts", supported.ARTEFACTS.lacking)
    if p.get("port") is True:
        _since(c, w + ".port", r.version, "port")
        if host == "wsl":
            c.error(w + ".port", "a port is given on Windows' 127.0.0.1; not to a WSL process")
    # The seconds a process is given to leave, its standard input closed, when Drover ends it
    # (since version 0.19, section 6h).
    leave = p.get("leave")
    if "leave" in p:
        _since(c, w + ".leave", r.version, "leave")
        if isinstance(leave, bool) or not isinstance(leave, int) or not 1 <= leave <= LEAVE_MOST:
            c.error(w + ".leave", "must be a whole number of seconds, 1 to %d" % LEAVE_MOST)
            leave = None
        elif plain:
            c.error(
                w + ".leave",
                "applies to a process that speaks Droverish: a plain process "
                "is given no standard input to close",
            )
            leave = None
    space = c.typed(w, p, "namespace", str, "a string")
    if space is not None and (not space or "/" in space):
        c.error(w + ".namespace", "must be a non-empty name without `/`")
    if name and not plain:
        r.spaces.setdefault(space or name, []).append(name)

    vals = r.host_values(host)
    # The header's `env` as this process's host sees it: {root} and {jobdir} are Linux paths
    # for a WSL process. Mistakes in it were reported once, for the header; but `{python}`, which
    # a Windows process is given, is a mistake for a WSL one only.
    said = []
    job_env = {
        key: (None if v is None else expand(v, vals, said.append))
        for key, v in header_env.items()
        if v is None or isinstance(v, str)
    }
    if WSL_PYTHON in said:
        c.error(w, "the header's `env` says {python}; " + WSL_PYTHON)
    width = p.get("width")
    if width is not None:
        if (
            isinstance(width, list)
            and len(width) == 2
            and all(isinstance(x, int) and not isinstance(x, bool) for x in width)
            and 1 <= width[0] <= width[1]
        ):
            vals["n"] = str(width[0])
        else:
            c.error(w + ".width", "must be [least, most], whole numbers, least 1 or more")
            width = None
    if p.get("port") is True:
        # {port} in its `run`, `wrapper` and `env`: each copy's own, given as it starts
        # (job-file.md section 6g). Not in the header's `env` or a `cwd`, read before.
        vals["port"] = PORT_SHOWN
    # Before version 0.43 `desktop` was taken, with a warning, and nothing was done.
    on_desktop = p.get("desktop") is True and not _before(r.version, SINCE["desktop"][0])
    if on_desktop:
        vals.update({name: "<%s>" % name for name in DESKTOP})

    cwd = p.get("cwd", "")
    if not isinstance(cwd, str):
        c.error(w + ".cwd", "must be a string")
        cwd = ""
    cwd = expand(cwd, r.host_values("windows"), lambda t: c.error(w + ".cwd", t))
    cwd_win = os.path.normpath(os.path.join(r.root, cwd))
    in_jobdir = os.path.normcase(cwd_win).startswith(os.path.normcase(r.jobdir))
    if not os.path.isdir(cwd_win) and not in_jobdir:
        c.error(w + ".cwd", "no such folder: %s" % cwd_win)

    run = c.strings(w, p, "run", "a command as a non-empty list of strings", True, True) or []
    run_x = [expand(a, vals, lambda t: c.error(w + ".run", t)) for a in run]
    r.env_of(w, p, vals)  # its mistakes; the process expands it when started
    # What is started is the wrapper, if there is one, with the command after it.
    given = p.get("wrapper")
    wrapper = (
        given
        if isinstance(given, list) and given and all(isinstance(a, str) for a in given)
        else []
    )
    started = [expand(a, vals, lambda t: None) for a in wrapper] + run_x
    if started and host == "windows" and os.path.isdir(cwd_win):
        found = _find_command(started[0], cwd_win)
        if not found and not given:
            c.error(w + ".run", "command not found: %s" % run_x[0])
        elif not found and wrapper:
            # Said and not refused: an earlier process of the job may make it (the review of
            # 0.17.2, SP-6).
            c.warn(w + ".wrapper", "command not found: %s" % started[0])
        elif found and launch.is_batch(found):
            # A batch file is started through cmd.exe (launch.py).
            why = launch.refused([os.path.abspath(found)] + started[1:])
            if why:
                c.error(w + ".run", why)
    for key in ("on_timeout", "wrapper"):
        for a in (
            c.strings(w, p, key, "a command as a non-empty list of strings", nonempty=True) or []
        ):
            expand(a, vals, lambda t: c.error(w + "." + key, t))  # noqa: B023
    for key in ("secret_env", "artefacts", "scratch"):
        c.strings(w, p, key)

    if "holds" in p:
        _needs(c, w + ".holds", p["holds"], r.used, r.asked)
        _load_in(c, w + ".holds", p["holds"], r.version)
    defaults = c.typed(w, p, "defaults", dict, "an object of unit attributes") or {}
    for key in sorted(x for x in defaults if x not in UNIT or x == "name"):
        c.error(w + ".defaults", "`%s` is not a unit attribute that can be defaulted" % key)
    if "backstop" in defaults:
        if plain:
            c.error(
                w + ".defaults.backstop",
                "is for the units a process lists: a plain process says `backstop` itself",
            )
        _since(c, w + ".defaults.backstop", r.version, "units' backstop")
    # `needs` is checked as a process's `holds` is, below; `priority` by `_priority`.
    for text in unit_problems(
        {x: v for x, v in defaults.items() if x not in ("needs", "priority")}
    ):
        c.error(w + ".defaults", text)
    priority = (
        _priority(c, w + ".defaults", defaults, r.version)
        or _priority(c, w, p, r.version)
        or r.job_priority
        or "batch"
    )
    if priority == "timing" and ("tool" in p or follows):
        c.error(
            w + ".priority",
            "a ninja build, or a process that `follows`, takes lanes as "
            "they come and cannot have priority `timing`: write "
            '"priority": "batch"',
        )
    if priority == "timing" and any(
        _asks_load(v) for v in (job.get("needs"), p.get("holds"), defaults.get("needs"))
    ):
        c.error(
            w + ".priority",
            "work of priority `timing` does not run under system load, "
            "and the job or the process asks for `%s`" % LOAD,
        )
    if "needs" in defaults:
        _needs(c, w + ".defaults.needs", defaults["needs"], r.used, r.asked)
        _load_in(c, w + ".defaults.needs", defaults["needs"], r.version)
    if not name:
        return
    r.afters[name] = _after(c, w + ".after", p["after"]) if "after" in p else []
    r.processes.append(
        Process(
            name=name,
            host=host,
            plain=plain,
            namespace=None if plain else (space or name),
            cwd=cwd_win,
            cwd_host=to_wsl(cwd_win) if host == "wsl" else cwd_win,
            job_env=job_env,
            unbuilt=[
                x
                for x in ("desktop", "scratch", "secret_env")
                if p.get(x) and not (x == "desktop" and on_desktop)
            ],
            desktop=on_desktop,
            artefacts=[a for a in p.get("artefacts") or [] if isinstance(a, str)]
            if isinstance(p.get("artefacts"), list) and supported.ARTEFACTS.on(host)
            else [],
            port=p.get("port") is True,
            leave=leave,
            copies=copies if isinstance(copies, int) else 1,
            width=width,
            after=r.afters[name],
            defaults=defaults,
            holds=p.get("holds") if isinstance(p.get("holds"), list) else [],
            sensitive=p.get("sensitive") is True,
            tool=p.get("tool"),
            follows=bool(follows and plain and width and "tool" not in p),
            uses=[n for n in uses if n in r.service_names],
            priority=priority,
            backstop=backstop if plain and "tool" not in p and not follows else 0,
            on_timeout=p.get("on_timeout"),
            values=vals,
            raw_run=list(run),
            raw_env={x: v for x, v in p["env"].items() if v is None or isinstance(v, str)}
            if isinstance(p.get("env"), dict)
            else {},
            raw_wrapper=list(wrapper),
        )
    )


def _order(r):
    """Every name in a process's `after` is real, and there is no cycle."""
    c = r.c
    graph = {}
    for name, after in r.afters.items():
        deps = set()
        for ref, _ in [] if after == "all" else after:
            if ref in r.by_name and r.afters.get(ref) == "all":
                c.error(
                    "process %s.after" % name,
                    '`%s` says "after": "all", so nothing may follow it' % ref,
                )
            if ref in r.by_name:
                deps.add(ref)
            elif "/" in ref and ref.split("/", 1)[0] in r.spaces:
                deps.update(r.spaces[ref.split("/", 1)[0]])
            else:
                c.error(
                    "process %s.after" % name,
                    "`%s` names no process and no namespace of this job" % ref,
                )
        graph[name] = deps
    state = {}

    def visit(n, trail):
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            loop = trail[trail.index(n) :] + [n]
            c.error("process %s.after" % n, "a cycle: %s" % " -> ".join(loop))
            return
        state[n] = 1
        for d in sorted(graph.get(n, ())):
            visit(d, trail + [n])
        state[n] = 2

    for n in sorted(graph):
        visit(n, [])


def _resources(r):
    """What the job holds shared for its whole run, other jobs may hold with it: a process or a
    unit of this job cannot have a place in it. (What the job holds exclusively, they pass.)
    And every resource named is declared."""
    c = r.c
    together = {
        name
        for _, name, mode in r.held
        if mode == "shared" and name != "tree" and r.scopes.get(name, "job") != "job"
    }
    for where, name, mode in r.asked:
        if mode == "place" and name in together:
            c.error(
                where,
                "resource `%s` is held shared by the job (the header's `needs`), so "
                "nothing in the job can ask for it exclusively: ask for it "
                "`shared` here, or exclusively in the header" % name,
            )
    for where, name in r.used:
        if name not in r.scopes and name != LOAD:
            c.error(
                where, "resource `%s` is not declared: add it to the header's `resources`" % name
            )


def _sets(r):
    """Named subsets: each is what --only and --exclude would say. A unit's full name begins
    with a plain process's name or with a namespace, so a pattern whose head matches neither
    can select nothing; the units themselves are known only when the processes list them."""
    c = r.c
    sets = c.typed("header", r.job, "sets", dict, "an object of names and sets") or {}
    if sets:
        _since(c, "header.sets", r.version, "sets")
    plain = {p.name for p in r.processes if p.plain}
    out = {}
    for name, s in sets.items():
        w = "header.sets.%s" % name
        if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
            c.error(w, "a set's name is letters, digits, `.`, `_` and `-`")
        if not isinstance(s, dict):
            c.error(w, "must be an object with `only`, `exclude` or both")
            continue
        for key in sorted(set(s) - {"only", "exclude"}):
            c.error(w, "unknown field `%s`" % key)
        got = {}
        for key in ("only", "exclude"):
            pats = s.get(key, [])
            if not isinstance(pats, list) or not all(isinstance(x, str) and x for x in pats):
                c.error("%s.%s" % (w, key), "must be a list of patterns")
                pats = []
            for pat in pats:
                if not any(matches(h, pat) for h in plain) and not any(
                    may_begin(h + "/", pat) for h in r.spaces
                ):
                    c.error(
                        "%s.%s" % (w, key),
                        "`%s` matches no process and no namespace of this job" % pat,
                    )
            got[key] = list(pats)
        if not got["only"] and not got["exclude"]:
            c.error(w, "selects nothing: give `only`, `exclude` or both")
        out[name] = got
    return out
