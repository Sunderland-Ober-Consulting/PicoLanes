"""Reading and checking a job file (spec/job-file.md).

    job, problems = check("all.job.json", params={"cc": "gcc"})

`problems` is a list of Problem; the file is good when none has level "error". `job` is the file
with defaults filled in and placeholders expanded, or None when it could not be read at all.

Nothing is started and WSL is not touched. For a process whose host is wsl, the command is not
looked for, since that would mean starting WSL.
"""

import json
import math
import os
import re
import shutil
import sys

from . import SPEC, launch, refusal
from .match import matches, may_begin

HEADER = {"project", "job", "version", "limits", "params", "env", "needs", "resources", "services",
          "sets", "wsl", "logs", "priority", "processes"}
PROCESS = {"name", "run", "cwd", "env", "host", "plain", "namespace", "after", "copies", "width",
           "follows", "uses", "backstop", "priority",
           "holds", "desktop", "port", "defaults", "tool", "on_timeout", "sensitive",
           "secret_env", "wrapper", "artefacts", "scratch"}
UNIT = {"name", "runs", "cpu", "wall", "w", "needs", "expect", "after", "retry", "sensitive", "fresh",
        "exclusive", "group", "measure", "skip", "priority"}
# How a unit's work stands to everything else on the machine (since version 0.17): `batch`, below
# normal priority, or `timing`, above it, on a limited number of lanes over all jobs.
PRIORITIES = ("batch", "timing")
DROPPED = {"list": "`list` and `each` were dropped: give the program a flag that makes it speak "
                   "Droverish (spec/droverish.md section 6)",
           "each": "`list` and `each` were dropped: give the program a flag that makes it speak "
                   "Droverish (spec/droverish.md section 6)"}
for _key in ("judge", "cases"):  # placeholders: kept out of use, possibly specified later
    DROPPED[_key] = ("`%s` is a reserved name with no meaning yet: do not use it. A program that needs more "
                    "than its exit code speaks Droverish and judges itself" % _key)
RESERVED = {"root", "jobdir", "n"}
SCOPES = ("job", "project", "machine")
SERVICE = {"name", "run", "cwd", "env", "scope", "version", "ready", "stop", "hold", "lanes",
           "busy"}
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
            name = text[i + 1:j]
            if name in values:
                out.append(values[name])
            else:
                on_problem("placeholder {%s} names nothing; write `{{` and `}}` for literal braces"
                           % name)
                out.append(text[i:j + 1])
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
LOAD = "system-load"


def unit_problems(attrs):
    """What is wrong in a unit's attributes, by spec/droverish.md section 3: a list of texts, empty
    if nothing is. A list's `name` is checked by whoever reads the list; the rest here, so that
    `check`, `try` and `run` read them alike (the review of 0.17.2, SP-3, FA-1)."""
    out = []

    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    for key in ("cpu", "wall"):
        if key in attrs and not (number(attrs[key]) and attrs[key] > 0):
            out.append("`%s` is a number of seconds above 0, not %s" % (key, json.dumps(attrs[key])))
    if "expect" in attrs and not (number(attrs["expect"]) and attrs["expect"] >= 0):
        out.append("`expect` is a number of seconds, 0 or more, not %s" % json.dumps(attrs["expect"]))
    for key, least in (("w", 1), ("retry", 0)):
        v = attrs.get(key, least)
        if isinstance(v, bool) or not isinstance(v, int) or v < least:
            out.append("`%s` is a whole number, %d or more, not %s" % (key, least, json.dumps(v)))
    for key in ("sensitive", "exclusive"):
        if key in attrs and not isinstance(attrs[key], bool):
            out.append("`%s` is true or false, not %s" % (key, json.dumps(attrs[key])))
    if "skip" in attrs and not isinstance(attrs["skip"], str):
        out.append("`skip` is a string, its reason, not %s" % json.dumps(attrs["skip"]))
    if "priority" in attrs and attrs["priority"] not in PRIORITIES:
        out.append("`priority` is %s, not %s" % (" or ".join("`%s`" % p for p in PRIORITIES),
                                                 json.dumps(attrs["priority"])))
    after = attrs.get("after", [])
    if after != "all" and not (isinstance(after, list) and all(
            (isinstance(a, str) and a) or (isinstance(a, dict) and isinstance(a.get("name"), str)
                                           and a["name"] and isinstance(a.get("ended", False), bool)
                                           and not set(a) - {"name", "ended"})
            for a in after)):
        out.append("`after` is \"all\" or a list of names and {\"name\": ..., \"ended\": true}, "
                   "not %s" % json.dumps(after)[:80])
    needs = attrs.get("needs", [])
    if not isinstance(needs, list):
        out.append("`needs` is a list of resource requests, not %s" % json.dumps(needs)[:80])
    else:
        for it in needs:
            if isinstance(it, str) and it:
                continue
            if isinstance(it, dict) and "tree" in it:
                out.append("a tree is held for the whole job, in its header's `needs`: a unit "
                           "cannot ask for one")
            elif not (isinstance(it, dict) and isinstance(it.get("name"), str) and it["name"]
                      and it.get("mode", "exclusive") in ("exclusive", "shared")
                      and not set(it) - {"name", "mode"}):
                out.append("a request in `needs` is a name or {\"name\": ..., \"mode\": \"shared\"}, "
                           "not %s" % json.dumps(it)[:80])
    return out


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
            c.error(w + ".wait", "`wait` is for what the job holds for its whole run, in the "
                                 "header's `needs`")
        if not header and isinstance(it, dict) and "tree" in it:
            c.error(w, "a tree is held for the whole job, in the header's `needs`; a process or "
                       "a unit cannot hold one")
            continue
        if header and isinstance(it, dict) and "wait" in it and not isinstance(it["wait"], bool):
            c.error(w + ".wait", "must be true or false")
        if isinstance(it, str):
            used.append((w, it))
            if modes is not None:
                modes.append((w, it, "shared" if it == LOAD else "place"))
        elif isinstance(it, dict) and isinstance(it.get("tree"), str):
            extra = set(it) - {"tree", "mode", "wait"}
            if extra:
                c.error(w, "unknown field `%s` in a tree request" % sorted(extra)[0])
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
                c.error(w + ".mode", "`%s` is held together by every job that asks for it: "
                                     "leave `mode` out, or say `shared`" % LOAD)
            used.append((w, it["name"]))
            if modes is not None:
                shared = it.get("mode") == "shared" or it["name"] == LOAD
                modes.append((w, it["name"], "shared" if shared else "place"))
        else:
            c.error(w, "must be a name, {\"name\": ..., \"mode\": \"shared\"} or {\"tree\": ...}")


def _before(version, minor):
    """True if a job file's `version` is 0.x with x below `minor`."""
    parts = str(version or "").split(".")
    return len(parts) >= 2 and parts[0] == "0" and parts[1].isdigit() and int(parts[1]) < minor


def _asks_load(needs):
    """Whether a list of needs asks for system load."""
    return isinstance(needs, list) and any(
        it == LOAD or (isinstance(it, dict) and it.get("name") == LOAD) for it in needs)


def _priority(c, where, owner, version):
    """The `priority` of a header, a process or a process's `defaults`, or None."""
    if "priority" not in owner:
        return None
    if _before(version, 17):
        c.error(where + ".priority", "`priority` came with version 0.17 of the specification, "
                                     "and this job file says it was written for %s: write "
                                     "\"version\": \"0.17\"" % version)
    if owner["priority"] not in PRIORITIES:
        c.error(where + ".priority", "must be `batch` or `timing`")
        return None
    return owner["priority"]


def _after(c, where, value):
    """Normalise `after` to ('all' | list of (name, must_pass))."""
    if value == "all":
        return "all"
    if not isinstance(value, list):
        c.error(where, "must be a list, or the string \"all\"")
        return []
    out = []
    for k, it in enumerate(value):
        w = "%s[%d]" % (where, k)
        if isinstance(it, str) and it:
            out.append((it, True))
        elif isinstance(it, dict) and isinstance(it.get("name"), str) and \
                set(it) <= {"name", "ended"} and isinstance(it.get("ended", False), bool):
            out.append((it["name"], not it.get("ended", False)))
        else:
            c.error(w, "must be a name, or {\"name\": ..., \"ended\": true}")
    return out


_find_command = launch.find


def check(path, params=None, known=(), jobdir=None):
    """Read and check the job file at `path`.

    params  values for the job's parameters, over the defaults in its header
    known   names of resources in Warden's own list, which a job file may use undeclared
    jobdir  the job's folder, for {jobdir}; left out, a stand-in path is used
    """
    c = _Check()
    path = os.path.abspath(path)
    try:
        with open(path, encoding="utf-8") as f:
            job = json.load(f)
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

    for key in sorted(set(job) - HEADER):
        c.error("header", DROPPED.get(key, "unknown field `%s`" % key))
    c.typed("header", job, "project", str, "a string", required=True)
    c.typed("header", job, "job", str, "a string", required=True)
    if isinstance(job.get("version"), (int, float)) and not isinstance(job.get("version"), bool):
        c.error("header.version", "names the specification's version as a string: write "
                                  "\"version\": \"%s\"" % SPEC)
    else:
        problem = refusal(job.get("version"), "the job file")
        if problem:
            c.error("header.version", problem)
    limits = c.typed("header", job, "limits", dict, "an object with `cpu`, `wall` and `wait`")
    for k, v in (limits or {}).items():
        if k == "wait" and str(job.get("version", "")).split(".")[:2] in (
                ["0", "1"], ["0", "2"], ["0", "3"], ["0", "4"], ["0", "5"], ["0", "6"]):
            c.error("header.limits.wait", "`limits.wait` came with version 0.7 of the "
                                          "specification, and this job file says it was written "
                                          "for %s: write \"version\": \"0.7\"" % job.get("version"))
        if k == "wait" and v is None:
            continue                 # no wait limit: the job waits as long as it must
        if k not in ("cpu", "wall", "wait"):
            c.error("header.limits", "unknown limit `%s`" % k)
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            c.error("header.limits.%s" % k, "must be a number of seconds above 0")
    c.typed("header", job, "logs", str, "a path")
    job_priority = _priority(c, "header", job, job.get("version"))

    # Parameters: the header's defaults, then the caller's.
    values = {}
    declared = c.typed("header", job, "params", dict, "an object of names and default values") or {}
    for name, default in declared.items():
        if name in RESERVED:
            c.error("header.params.%s" % name, "`%s` is reserved" % name)
        elif default is not None and not isinstance(default, str):
            c.error("header.params.%s" % name, "the default must be a string, or null for none")
        elif default is not None:
            values[name] = default
    for name, v in (params or {}).items():
        if name not in declared:
            c.error("--param %s" % name, "the job file declares no such parameter")
        else:
            values[name] = str(v)
    for name in declared:
        if name not in values and name not in RESERVED:
            c.error("header.params.%s" % name, "has no default and no value was given")
            values[name] = "<%s>" % name

    wsl = c.typed("header", job, "wsl", dict, "an object with `distro` and `user`") or {}
    for k in wsl:
        if k not in ("distro", "user") or not isinstance(wsl[k], str):
            c.error("header.wsl.%s" % k, "only `distro` and `user`, both strings")

    # Resources declared here.
    scopes = {}
    out_resources = {}
    for k, r in enumerate(c.typed("header", job, "resources", list, "a list of declarations") or []):
        w = "header.resources[%d]" % k
        if not isinstance(r, dict) or not isinstance(r.get("name"), str) or not r["name"]:
            c.error(w, "must be an object with a `name`")
            continue
        for extra in sorted(set(r) - {"name", "count", "scope"}):
            c.error(w, "unknown field `%s`" % extra)
        count = r.get("count", 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            c.error(w + ".count", "must be a whole number, 1 or more")
        if r.get("scope", "job") not in SCOPES:
            c.error(w + ".scope", "must be one of %s" % ", ".join(SCOPES))
        if r["name"] == LOAD:
            c.error(w, "`%s` is Warden's own resource and is not declared: ask for it in "
                       "`needs`" % LOAD)
            continue
        if r["name"] in scopes:
            c.error(w, "`%s` is declared twice" % r["name"])
        scopes[r["name"]] = r.get("scope", "job")
        out_resources[r["name"]] = {"count": count if isinstance(count, int) else 1,
                                    "scope": r.get("scope", "job")}

    used, held, asked = [], [], []
    if "needs" in job:
        _needs(c, "header.needs", job["needs"], used, held, header=True)
        early = str(job.get("version", "")).split(".")[:2] in (
            ["0", "1"], ["0", "2"], ["0", "3"], ["0", "4"], ["0", "5"])
        for where, name, mode in held:
            if name == "tree" and mode == "shared" and early:
                c.error(where + ".mode", "`mode` on a tree request came with version 0.6 of the "
                                         "specification, and this job file says it was written "
                                         "for %s: write \"version\": \"0.6\"" % job.get("version"))

    def env_of(where, obj, vals, host):
        env = c.typed(where, obj, "env", dict, "an object of names and values") or {}
        out = {}
        for k, v in env.items():
            if v is None:
                out[k] = None
            elif isinstance(v, str):
                out[k] = expand(v, vals, lambda t: c.error("%s.env.%s" % (where, k), t))
            else:
                c.error("%s.env.%s" % (where, k), "must be a string, or null to remove the variable")
        return out

    def host_values(host):
        vals = dict(values)
        if host == "wsl":
            r, j = to_wsl(root), to_wsl(jobdir)
            if r is None or j is None:
                c.error("header", "the job file's folder has no drive letter, so WSL cannot be "
                                  "given its path")
            vals["root"], vals["jobdir"] = r or root, j or jobdir
        else:
            vals["root"], vals["jobdir"] = root, jobdir
        return vals

    out = {"project": job.get("project"), "job": job.get("job"), "root": root, "jobdir": jobdir,
           "params": values, "limits": limits or {}, "wsl": wsl,
           "env": env_of("header", job, host_values("windows"), "windows"), "processes": [],
           "resources": {}, "needs": job.get("needs") if isinstance(job.get("needs"), list) else [],
           "logs": job.get("logs"), "services": []}

    out["resources"] = out_resources
    # Services: long-lived processes the job holds for its whole run. Warden starts them, so
    # the program and the folder are made full paths here: Warden's PATH is not this session's.
    services = c.typed("header", job, "services", list, "a list of services") or []
    if services and str(job.get("version", "")).split(".")[:2] == ["0", "1"]:
        c.error("header.services", "`services` came with version 0.2 of the specification, and "
                                   "this job file says it was written for 0.1: write "
                                   "\"version\": \"0.2\"")
    seen = set()
    for k, s in enumerate(services):
        w = "header.services[%d]" % k
        if not isinstance(s, dict) or not isinstance(s.get("name"), str) or not s["name"]:
            c.error(w, "must be an object with a `name` and a `run`")
            continue
        w = "service %s" % s["name"]
        for extra in sorted(set(s) - SERVICE):
            c.error(w, "unknown field `%s`" % extra)
        if s["name"] in seen:
            c.error(w, "the name is used twice")
        seen.add(s["name"])
        vals = host_values("windows")
        cwd = s.get("cwd", "")
        if not isinstance(cwd, str):
            c.error(w + ".cwd", "must be a string")
            cwd = ""
        cwd = os.path.normpath(os.path.join(root, expand(cwd, vals,
                                                         lambda t: c.error(w + ".cwd", t))))
        if not os.path.isdir(cwd):
            c.error(w + ".cwd", "no such folder: %s" % cwd)

        def command(key, required):
            cmd = c.strings(w, s, key, "a command as a non-empty list of strings", required,
                            True) or []
            cmd = [expand(a, vals, lambda t: c.error("%s.%s" % (w, key), t)) for a in cmd]
            if cmd and os.path.isdir(cwd):
                found = _find_command(cmd[0], cwd)
                if found:
                    cmd[0] = os.path.abspath(found)
                    why = launch.refused(cmd) if launch.is_batch(found) else None
                    if why:
                        c.error("%s.%s" % (w, key), why)
                else:
                    c.error("%s.%s" % (w, key), "command not found: %s" % cmd[0])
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
            if x in ready and (isinstance(ready[x], bool) or not isinstance(ready[x], (int, float))
                               or ready[x] < 0 or (x == "within" and ready[x] == 0)):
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
        if ("lanes" in s or "busy" in s) and _before(job.get("version"), 10):
            c.error(w + (".lanes" if "lanes" in s else ".busy"),
                    "`lanes` and `busy` came with version 0.10 of the specification, and this "
                    "job file says it was written for %s: write \"version\": \"0.10\""
                    % job.get("version"))
        env = dict(out["env"])
        env.update(env_of(w, s, vals, "windows"))
        out["services"].append({
            "lanes": lanes, "busy": busy,
            "name": s["name"], "run": run_x, "cwd": cwd, "env": env,
            "scope": s.get("scope", "job"),
            "version": s.get("version") if isinstance(s.get("version"), str) else None,
            "ready": ready, "stop": stop_x or None, "hold": hold})

    header_env = job.get("env") if isinstance(job.get("env"), dict) else {}
    procs = c.typed("header", job, "processes", list, "a list of processes", required=True)
    if procs is not None and not procs:
        c.error("header.processes", "is empty")
    by_name, spaces, afters = {}, {}, {}
    for k, p in enumerate(procs or []):
        w = "processes[%d]" % k
        if not isinstance(p, dict):
            c.error(w, "must be an object")
            continue
        name = c.typed(w, p, "name", str, "a string", required=True)
        if name == "":
            c.error(w + ".name", "must not be empty")
        if name:
            w = "process %s" % name
            if "/" in name or name == "all":
                c.error(w, "a process name may not contain `/` or be `all`")
            if name in by_name:
                c.error(w, "the name is used twice")
            by_name[name] = p
        for key in sorted(set(p) - PROCESS):
            c.error(w, DROPPED.get(key, "unknown field `%s`" % key))

        host = p.get("host", "windows")
        if host not in ("windows", "wsl"):
            c.error(w + ".host", "must be `windows` or `wsl`")
            host = "windows"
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
            if service_name not in seen:
                c.error(w + ".uses", "`%s` is not a service of this job file" % service_name)
        if "uses" in p and _before(job.get("version"), 10):
            c.error(w + ".uses", "`uses` came with version 0.10 of the specification, and this "
                                 "job file says it was written for %s: write \"version\": "
                                 "\"0.10\"" % job.get("version"))
        follows = c.typed(w, p, "follows", bool, "true or false") or False
        if follows and plain:
            if "tool" in p:
                c.error(w + ".follows", "a ninja build takes its width from Drover already; "
                                        "`follows` does not apply")
            elif "width" not in p:
                c.error(w + ".follows", "is for a process with a `width`: write "
                                        "\"width\": [least, most]")
            if _before(job.get("version"), 9):
                c.error(w + ".follows", "`follows` came with version 0.9 of the specification, "
                                        "and this job file says it was written for %s: write "
                                        "\"version\": \"0.9\"" % job.get("version"))
        # Lanes the process claims beside its own and leaves idle (since version 0.16), so that
        # less runs beside a load-sensitive one.
        backstop = p.get("backstop", 0)
        if isinstance(backstop, bool) or not isinstance(backstop, int) or backstop < 0:
            c.error(w + ".backstop", "must be a whole number of lanes, 0 or more")
            backstop = 0
        if "backstop" in p:
            if not plain:
                c.error(w + ".backstop", "applies to a plain process only: a unit that a process "
                                         "lists says the lanes it claims in `w`")
            elif "tool" in p or follows:
                c.error(w + ".backstop", "does not apply to a ninja build or to a process that "
                                         "`follows`, whose lanes come and go as it runs")
            if _before(job.get("version"), 16):
                c.error(w + ".backstop", "`backstop` came with version 0.16 of the "
                                         "specification, and this job file says it was written "
                                         "for %s: write \"version\": \"0.16\"" % job.get("version"))
        if plain and "tool" in p:
            if p["tool"] != "ninja":
                c.error(w + ".tool", "the only tool Drover knows is \"ninja\"")
            elif "width" in p:
                c.error(w + ".width", "a ninja build takes its width from Drover as it runs; "
                                      "`width` does not apply")
            elif any(isinstance(a, str) and re.match(r"-j\d*$", a) for a in p.get("run") or []):
                c.error(w + ".run", "a ninja build takes its width from Drover as it runs: "
                                    "leave -j out")
        if host == "wsl" and p.get("desktop"):
            c.error(w + ".desktop", "a desktop is a Windows thing")
        space = c.typed(w, p, "namespace", str, "a string")
        if space is not None and (not space or "/" in space):
            c.error(w + ".namespace", "must be a non-empty name without `/`")
        if name and not plain:
            spaces.setdefault(space or name, []).append(name)

        vals = host_values(host)
        # The header's `env` as this process's host sees it: {root} and {jobdir} are Linux paths
        # for a WSL process. Mistakes in it were reported once, for the header.
        job_env = {k: (None if v is None else expand(v, vals, lambda t: None))
                   for k, v in header_env.items() if v is None or isinstance(v, str)}
        width = p.get("width")
        if width is not None:
            if (isinstance(width, list) and len(width) == 2
                    and all(isinstance(x, int) and not isinstance(x, bool) for x in width)
                    and 1 <= width[0] <= width[1]):
                vals["n"] = str(width[0])
            else:
                c.error(w + ".width", "must be [least, most], whole numbers, least 1 or more")
                width = None

        cwd = p.get("cwd", "")
        if not isinstance(cwd, str):
            c.error(w + ".cwd", "must be a string")
            cwd = ""
        cwd = expand(cwd, {k: v for k, v in host_values("windows").items()},
                     lambda t: c.error(w + ".cwd", t))
        cwd_win = os.path.normpath(os.path.join(root, cwd))
        in_jobdir = os.path.normcase(cwd_win).startswith(os.path.normcase(jobdir))
        if not os.path.isdir(cwd_win) and not in_jobdir:
            c.error(w + ".cwd", "no such folder: %s" % cwd_win)

        run = c.strings(w, p, "run", "a command as a non-empty list of strings", True, True) or []
        run_x = [expand(a, vals, lambda t: c.error(w + ".run", t)) for a in run]
        env_x = env_of(w, p, vals, host)
        # What is started is the wrapper, if there is one, with the command after it.
        wrapper = p.get("wrapper")
        started = run_x
        if isinstance(wrapper, list) and wrapper and all(isinstance(a, str) for a in wrapper):
            started = [expand(a, vals, lambda t: None) for a in wrapper] + run_x
        if started and host == "windows" and os.path.isdir(cwd_win):
            found = _find_command(started[0], cwd_win)
            if not found and not wrapper:
                c.error(w + ".run", "command not found: %s" % run_x[0])
            elif found and launch.is_batch(found):
                # A batch file is started through cmd.exe (launch.py).
                why = launch.refused([os.path.abspath(found)] + started[1:])
                if why:
                    c.error(w + ".run", why)
        for key in ("on_timeout", "wrapper"):
            for a in c.strings(w, p, key, "a command as a non-empty list of strings",
                               nonempty=True) or []:
                expand(a, vals, lambda t: c.error(w + "." + key, t))
        for key in ("secret_env", "artefacts", "scratch"):
            c.strings(w, p, key)

        if "holds" in p:
            _needs(c, w + ".holds", p["holds"], used, asked)
        defaults = c.typed(w, p, "defaults", dict, "an object of unit attributes") or {}
        for key in sorted(k for k in defaults if k not in UNIT or k == "name"):
            c.error(w + ".defaults", "`%s` is not a unit attribute that can be defaulted" % key)
        # `needs` is checked as a process's `holds` is, below; `priority` by `_priority`.
        for text in unit_problems({k: v for k, v in defaults.items()
                                   if k not in ("needs", "priority")}):
            c.error(w + ".defaults", text)
        priority = _priority(c, w + ".defaults", defaults, job.get("version")) or \
            _priority(c, w, p, job.get("version")) or job_priority or "batch"
        if priority == "timing" and ("tool" in p or follows):
            c.error(w + ".priority", "a ninja build, or a process that `follows`, takes lanes as "
                                     "they come and cannot have priority `timing`: write "
                                     "\"priority\": \"batch\"")
        if priority == "timing" and any(_asks_load(v) for v in (
                job.get("needs"), p.get("holds"), defaults.get("needs"))):
            c.error(w + ".priority", "work of priority `timing` does not run under system load, "
                                     "and the job or the process asks for `%s`" % LOAD)
        if "needs" in defaults:
            _needs(c, w + ".defaults.needs", defaults["needs"], used, asked)
        if name:
            afters[name] = _after(c, w + ".after", p["after"]) if "after" in p else []
            out["processes"].append({
                "name": name, "host": host, "plain": plain, "namespace": None if plain else
                (space or name), "run": run_x, "cwd": cwd_win,
                "cwd_host": to_wsl(cwd_win) if host == "wsl" else cwd_win, "env": env_x,
                "job_env": job_env,
                "unbuilt": [k for k in ("desktop", "port", "artefacts", "scratch", "secret_env")
                            if p.get(k)],
                "copies": copies if isinstance(copies, int) else 1, "width": width,
                "after": afters[name], "defaults": defaults,
                "raw_run": run, "raw_env": p.get("env") if isinstance(p.get("env"), dict) else {},
                "values": vals, "holds": p.get("holds") if isinstance(p.get("holds"), list) else [],
                "sensitive": p.get("sensitive") is True, "tool": p.get("tool"),
                "follows": bool(follows and plain and width and "tool" not in p),
                "uses": [n for n in uses if n in seen],
                "priority": priority,
                "backstop": backstop if plain and "tool" not in p and not follows else 0,
                "wrapper": p.get("wrapper") if isinstance(p.get("wrapper"), list) else [],
                "on_timeout": p.get("on_timeout")})

    # Order: every name is real, and there is no cycle.
    graph = {}
    for name, after in afters.items():
        deps = set()
        for ref, _ in ([] if after == "all" else after):
            if ref in by_name and afters.get(ref) == "all":
                c.error("process %s.after" % name,
                        "`%s` says \"after\": \"all\", so nothing may follow it" % ref)
            if ref in by_name:
                deps.add(ref)
            elif "/" in ref and ref.split("/", 1)[0] in spaces:
                deps.update(spaces[ref.split("/", 1)[0]])
            else:
                c.error("process %s.after" % name,
                        "`%s` names no process and no namespace of this job" % ref)
        graph[name] = deps
    state = {}

    def visit(n, trail):
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            loop = trail[trail.index(n):] + [n]
            c.error("process %s.after" % n, "a cycle: %s" % " -> ".join(loop))
            return
        state[n] = 1
        for d in sorted(graph.get(n, ())):
            visit(d, trail + [n])
        state[n] = 2

    for n in sorted(graph):
        visit(n, [])

    # What the job holds shared for its whole run, other jobs may hold with it: a process or a
    # unit of this job cannot have a place in it. (What the job holds exclusively, they pass.)
    together = {name for _, name, mode in held
                if mode == "shared" and name != "tree" and scopes.get(name, "job") != "job"}
    for where, name, mode in asked:
        if mode == "place" and name in together:
            c.error(where, "resource `%s` is held shared by the job (the header's `needs`), so "
                           "nothing in the job can ask for it exclusively: ask for it "
                           "`shared` here, or exclusively in the header" % name)

    for where, name in used:
        if name not in scopes and name not in known and name != LOAD:
            c.error(where, "resource `%s` is not declared: add it to the header's `resources`, "
                           "or pass --known %s if it is in Warden's list" % (name, name))

    # Named subsets: each is what --only and --exclude would say. A unit's full name begins
    # with a plain process's name or with a namespace, so a pattern whose head matches neither
    # can select nothing; the units themselves are known only when the processes list them.
    sets = c.typed("header", job, "sets", dict, "an object of names and sets") or {}
    if sets and str(job.get("version", "")).split(".")[:2] in (["0", "1"], ["0", "2"]):
        c.error("header.sets", "`sets` came with version 0.3 of the specification, and this job "
                               "file says it was written for %s: write \"version\": \"0.3\""
                               % job.get("version"))
    plain = {p["name"] for p in out["processes"] if p["plain"]}
    out["sets"] = {}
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
                if not any(matches(h, pat) for h in plain) \
                        and not any(may_begin(h + "/", pat) for h in spaces):
                    c.error("%s.%s" % (w, key), "`%s` matches no process and no namespace of "
                                                "this job" % pat)
            got[key] = list(pats)
        if not got["only"] and not got["exclude"]:
            c.error(w, "selects nothing: give `only`, `exclude` or both")
        out["sets"][name] = got
    return out, c.problems
