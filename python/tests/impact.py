"""Which tests to run for what has changed: a trial (the owner, 2026-12-27: "Trial here first").

A run with `--record` (suite.py) has each test note the functions of python/ that it ran, each
the first time it runs in that test (`Recorder`, by `sys.monitoring`, which sees every thread of
the test's process). The notes of a whole run on a clean tree make the map, bootstrap/impact.json,
of that commit. A run with `--changed` runs the tests that ran what has changed since then
(`select`): a function whose text differs, by its syntax tree, picks the tests that ran it; a
change outside any function, the tests that ran anything of that file or class; a test the map
does not know is run; and a file the map cannot speak for is judged by `RULES`, or the whole suite
is run.

What it cannot see: code that a test runs in another process (a unit, a fixture, a Warden started
through WMI), and a function that a test runs only now and then. The first is met by a file's
name in the test's code (`mentions`); the second is what the trial is to measure.

    python impact.py select [BASE [HEAD]]   what `--changed` would run, and why; HEAD the working
                                            tree when not given, BASE the map's commit
"""

import ast
import fnmatch
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.dirname(HERE)
ROOT = os.path.dirname(PYTHON)
MAP = "impact.json"  # in bootstrap/
CODE = ("python/warden/", "python/drover/", "python/lanebase/", "python/tests/")
# The tests run whatever has changed: they take no time, and hold the whole tree.
ALWAYS = ("test_style.*", "test_release.*")
# Files outside the map: the tests they pick, or None for the whole suite. The first that fits.
RULES = (
    ("python/tests/lanes.py", None),  # what runs every test
    ("python/tests/suite.py", None),
    ("python/tests/bootstrap.txt", None),
    ("python/tests/*.job.json", None),
    ("*.md", ("test_docs.*",)),
    ("services/*", ("test_shared_services.*", "test_docs.*")),
    ("ruff.toml", ()),
    (".gitignore", ()),
    ("LICENSE", ()),
    ("THIRD-PARTY-NOTICES.md", ()),
    ("node/*", ("test_docs.*",)),
    ("sim/*", ("test_docs.*",)),
    ("lookout/*", ("test_docs.*", "test_lookout_start.*")),
)


# ---------------------------------------------------------------------- recording


class Recorder:
    """The functions of `root` that run in this process between `begin` and `end`, each once."""

    def __init__(self, root=PYTHON):
        m = sys.monitoring
        self.root = os.path.normcase(os.path.abspath(root)) + os.sep
        self.tool, self.seen = m.COVERAGE_ID, set()
        m.use_tool_id(self.tool, "lanes-impact")
        m.register_callback(self.tool, m.events.PY_START, self._started)

    def _started(self, code, offset):
        self.seen.add((code.co_filename, code.co_qualname))
        return sys.monitoring.DISABLE  # once for each function, until `begin`

    def begin(self):
        self.seen = set()
        sys.monitoring.restart_events()
        sys.monitoring.set_events(self.tool, sys.monitoring.events.PY_START)

    def end(self):
        sys.monitoring.set_events(self.tool, 0)
        out = set()
        for path, name in self.seen:
            full = os.path.normcase(os.path.abspath(path))
            if full.startswith(self.root):
                rel = os.path.relpath(full, os.path.dirname(self.root.rstrip(os.sep)))
                out.add(rel.replace(os.sep, "/") + ":" + name)
        return sorted(out)


def build(notes, commit):
    """The map from a whole run's notes: the functions, and for each test the ones it ran."""
    functions, index, tests = [], {}, {}
    for note in notes:
        ran = note.get("ran")
        if ran is None:
            continue
        ids = []
        for f in ran:
            if f not in index:
                index[f] = len(functions)
                functions.append(f)
            ids.append(index[f])
        tests[note["test"]] = sorted(ids)
    return {"commit": commit, "functions": functions, "tests": tests}


def load(place):
    try:
        with open(os.path.join(place, MAP), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------- what has changed


def git(*words):
    got = subprocess.run(
        ["git"] + list(words), cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    return None if got.returncode else got.stdout.decode("utf-8", "replace")


def text(rev, path):
    """The file at `rev`, or in the working tree when `rev` is None; None if there is none."""
    if rev is not None:
        return git("show", "%s:%s" % (rev, path))
    try:
        with open(os.path.join(ROOT, path), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def parts(source):
    """A file's functions and classes by the names `co_qualname` gives them, each with its syntax
    tree as text; a class's own part is what is in it outside its functions; `""` is what is
    outside every function and class. None if it cannot be parsed."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    out, rest = {}, []

    def walk(body, prefix, into):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[prefix + node.name] = ast.dump(node)  # what it holds is in it
            elif isinstance(node, ast.ClassDef):
                name = prefix + node.name
                own = [n for n in node.body if not isinstance(n, _DEFS)]
                out[name + "."] = ast.dump(
                    ast.Module(body=own + node.decorator_list + node.bases, type_ignores=[])
                )
                walk(node.body, name + ".", None)
            elif into is not None:
                into.append(node)

    walk(tree.body, "", rest)
    out[""] = ast.dump(ast.Module(body=rest, type_ignores=[]))
    return out


_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def changed_files(base, head):
    if head is None:
        said = git("diff", "--name-only", base)
        new = git("ls-files", "--others", "--exclude-standard")
        if said is None or new is None:
            return None
        return sorted(set(said.split()) | set(new.split()))
    said = git("diff", "--name-only", base, head)
    return None if said is None else sorted(set(said.split()))


def mentions(name, test_files):
    """The functions of the tests' files whose text names `name`, as `path:qualname`."""
    out = set()
    for path in test_files:
        source = text(None, path) or ""
        if name not in source:
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        out |= {path + ":" + q for q in _naming(tree.body, "", name, source)}
    return out


def _naming(body, prefix, name, source):
    """The qualified names of the functions in `body` whose text holds `name`."""
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if name in (ast.get_source_segment(source, node) or ""):
                yield prefix + node.name
        elif isinstance(node, ast.ClassDef):
            yield from _naming(node.body, prefix + node.name + ".", name, source)


def select(the_map, found, base=None, head=None):
    """The tests to run for what changed from `base` (the map's commit) to `head` (the working
    tree if None), and why: (tests, whys), with tests None for the whole suite."""
    base = base or the_map["commit"]
    if git("merge-base", "--is-ancestor", the_map["commit"], head or "HEAD") is None:
        return None, ["the map's commit %s is not under this one" % the_map["commit"][:12]]
    files = changed_files(base, head)
    if files is None:
        return None, ["git cannot say what changed since %s" % base[:12]]
    functions = the_map["functions"]
    ran_by = {}
    for test, ids in the_map["tests"].items():
        for i in ids:
            ran_by.setdefault(functions[i], set()).add(test)
    by_file = {}
    for f in functions:
        by_file.setdefault(f.split(":", 1)[0], set()).add(f)
    tests_files = [
        p
        for p in (git("ls-files", "python/tests/test_*.py") or "").split()
        if os.path.exists(os.path.join(ROOT, p))
    ]
    picked, whys, patterns = set(), [], list(ALWAYS)

    def ran(fs):
        got = set()
        for f in fs:
            got |= ran_by.get(f, set())
        return got

    for path in files:
        rule = next((r for r in RULES if fnmatch.fnmatchcase(path, r[0])), None)
        if rule is not None:
            if rule[1] is None:
                return None, ["%s: the whole suite" % path]
            patterns.extend(rule[1])
            whys.append("%s: %s" % (path, ", ".join(rule[1]) or "no test"))
            continue
        if (
            path.endswith(".py")
            and path.startswith(CODE)
            and not path.startswith("python/tests/fixtures/")
        ):
            old, new = text(base, path), text(head, path)
            a, b = parts(old or ""), parts(new or "")
            if a is None or b is None:
                return None, ["%s cannot be parsed" % path]
            known = by_file.get(path, set())
            for name in sorted(set(a) | set(b)):
                if a.get(name) == b.get(name):
                    continue
                if name == "":
                    got, what = ran(known), "outside its functions"
                elif name.endswith("."):
                    got = ran(f for f in known if f.split(":", 1)[1].startswith(name))
                    what = "class %s" % name[:-1]
                else:
                    got = ran(
                        f
                        for f in known
                        if f.split(":", 1)[1] == name
                        or f.split(":", 1)[1].startswith(name + ".<locals>.")
                    )
                    what = name
                if got:
                    picked |= got
                    whys.append("%s %s: %d test(s)" % (path, what, len(got)))
            continue
        got = ran(mentions(os.path.basename(path), tests_files))
        if not got:
            return None, ["%s: no test names it, and no rule speaks for it" % path]
        picked |= got
        whys.append("%s, by name in the tests: %d test(s)" % (path, len(got)))
    new = sorted(set(found) - set(the_map["tests"]))
    if new:
        picked |= set(new)
        whys.append("%d test(s) the map does not know" % len(new))
    picked |= {t for t in found if any(fnmatch.fnmatchcase(t, p) for p in patterns)}
    return sorted(picked & set(found)), whys


def main(words):
    sys.path.insert(0, HERE)
    import lanes

    place = os.path.join(ROOT, "bootstrap")
    the_map = load(place)
    if the_map is None:
        sys.exit("impact: no map: a whole run with --record on a clean tree makes one")
    found = lanes.names()
    base = words[1] if len(words) > 1 else None
    head = words[2] if len(words) > 2 else None
    tests, whys = select(the_map, found, base, head)
    took = lanes.last_times()
    for w in whys:
        print("impact: " + w)
    total = sum(took.get(t, 1.0) for t in found)
    if tests is None:
        print("impact: the whole suite, %d tests, about %.0f s of lanes" % (len(found), total))
    else:
        secs = sum(took.get(t, 1.0) for t in tests)
        print(
            "impact: %d of %d tests, about %.0f of %.0f s of lanes"
            % (len(tests), len(found), secs, total)
        )
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["select"]:
        sys.exit(main(sys.argv[1:]))
    sys.exit("impact.py: select [BASE [HEAD]]")
