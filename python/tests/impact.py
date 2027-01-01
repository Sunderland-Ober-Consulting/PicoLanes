"""Which tests to run for what has changed (the owner, 2026-12-27: "Trial here first",
then "Make it finer", "Use it daily").

A run with `--record` (suite.py) has each test note the functions and the lines of python/ that
it ran, each the first time it runs in that test (`Recorder`, by `sys.monitoring`, which sees
every thread of the test's process). The notes of a whole run on a clean tree make the map,
bootstrap/impact.json, of that commit. A run with `--changed` runs the tests that ran what has
changed since then (`select`):

- a line changed or taken away inside a function picks the tests that ran its statement; lines
  put in, or put in the place of a comment, pick those that ran the statements on either side of
  them in that function;
- a line that no test ran is named as such, and where no test ran its function, that may run as the
  file is imported: the statements outside functions that use it count as changed;
- a statement changed outside any function picks, by the names it binds (an import, a
  constant), the tests that ran a function that uses one of them; one that binds none, the tests
  that ran anything of that file; one in a class body, those that ran anything of that class;
- a function or class put in or taken away at the top of a file is such a statement too; a
  method put in, the tests that ran anything of its class;
- a test the map does not know is run; and a file outside the map is judged by `RULES`, by its
  name in the tests' code (`mentions`), or the whole suite is run.

What it cannot see: code that a test runs in another process (a unit, a fixture, a Warden started
through WMI), met only by a file's name in the test's code; and a line that a test runs only now
and then, which is what the trial is to measure.

    python impact.py select [BASE [HEAD]]   what `--changed` would run, and why; HEAD the working
                                            tree when not given, BASE the map's commit
"""

import ast
import fnmatch
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.dirname(HERE)
ROOT = os.path.dirname(PYTHON)
MAP = "impact.json"  # in bootstrap/
CODE = (
    "python/warden/",
    "python/drover/",
    "python/broker/",
    "python/lanebase/",
    "python/tests/",
)
# The tests run whatever has changed: they take no time, and hold the whole tree.
ALWAYS = ("test_style.*", "test_release.*")
# Files outside the map: the tests they pick, or None for the whole suite. The first that fits.
RULES = (
    ("python/tests/lanes.py", None),  # what runs every test
    ("python/tests/suite.py", None),
    ("python/tests/impact.py", None),
    ("python/tests/runs.csv", ()),  # what the runs said: no code
    ("python/tests/bootstrap.txt", None),
    ("python/tests/*.job.json", None),
    ("*.md", ("test_docs.*",)),
    ("services/*", ("test_shared_services.*", "test_broker.*", "test_docs.*")),
    ("ruff.toml", ()),
    (".gitignore", ()),
    ("LICENSE", ()),
    ("node/*", ("test_docs.*",)),
    ("sim/*", ("test_docs.*",)),
    ("lookout/*", ("test_docs.*", "test_lookout_start.*")),
)
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# A process a test starts that runs our code, by what its command says: what the recorder cannot
# see into, so such a test is picked by any change to that package (`spawned`).
SPAWNS = {
    "warden": re.compile(r"-m\W+warden\b|warden\.cmd", re.I),
    "drover": re.compile(r"-m\W+drover\b|drover\.cmd", re.I),
}


# ---------------------------------------------------------------------- recording


class Recorder:
    """The functions and lines of `root` that run in this process between `begin` and `end`,
    each noted once."""

    def __init__(self, root=PYTHON, tool=None):
        m = sys.monitoring
        self.root = os.path.normcase(os.path.abspath(root)) + os.sep
        self.tool = m.COVERAGE_ID if tool is None else tool  # a test's own beside the run's
        self.functions, self.lines = set(), set()
        m.use_tool_id(self.tool, "lanes-impact")
        m.register_callback(self.tool, m.events.PY_START, self._started)
        m.register_callback(self.tool, m.events.LINE, self._line)
        self.spawned, self.active = set(), False
        sys.addaudithook(self._audit)  # for as long as the process: it does nothing when idle

    def _audit(self, event, args):
        if self.active and event == "subprocess.Popen":
            said = repr(args[1])
            self.spawned |= {name for name, mark in SPAWNS.items() if mark.search(said)}

    def _started(self, code, offset):
        self.functions.add((code.co_filename, code.co_qualname))
        return sys.monitoring.DISABLE  # once for each, until `begin`

    def _line(self, code, line):
        self.lines.add((code.co_filename, line))
        return sys.monitoring.DISABLE

    def close(self):
        sys.monitoring.set_events(self.tool, 0)
        sys.monitoring.register_callback(self.tool, sys.monitoring.events.PY_START, None)
        sys.monitoring.register_callback(self.tool, sys.monitoring.events.LINE, None)
        sys.monitoring.free_tool_id(self.tool)

    def begin(self):
        self.functions, self.lines, self.spawned, self.active = set(), set(), set(), True
        sys.monitoring.restart_events()
        events = sys.monitoring.events
        sys.monitoring.set_events(self.tool, events.PY_START | events.LINE)

    def end(self):
        """What ran: `ran`, as `path:qualname`; `lines`, for each path, as runs `[first, last]`."""
        sys.monitoring.set_events(self.tool, 0)
        self.active = False
        names, rels = set(), {}

        def rel(path):
            if path not in rels:
                if path.startswith("<"):  # frozen, or made from a string: no file of ours
                    rels[path] = None
                    return None
                full = os.path.normcase(os.path.abspath(path))
                rels[path] = (
                    os.path.relpath(full, os.path.dirname(self.root.rstrip(os.sep))).replace(
                        os.sep, "/"
                    )
                    if full.startswith(self.root)
                    else None
                )
            return rels[path]

        for path, name in self.functions:
            if rel(path):
                names.add(rel(path) + ":" + name)
        by_file = {}
        for path, line in self.lines:
            if rel(path) and line is not None:
                by_file.setdefault(rel(path), set()).add(line)
        return {
            "ran": sorted(names),
            "lines": {p: _runs(ls) for p, ls in sorted(by_file.items())},
            "spawned": sorted(self.spawned),
        }


def _runs(lines):
    out = []
    for n in sorted(lines):
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def build(notes, commit):
    """The map from a whole run's notes: the functions each test ran; and for each line, which
    tests ran it, by an index into `sets`, each a list of tests by their place in `order`."""
    functions, index, tests, order, spawned = [], {}, {}, [], {}
    by_line = {}
    for note in notes:
        if note.get("ran") is None:
            continue
        ids = []
        for f in note["ran"]:
            if f not in index:
                index[f] = len(functions)
                functions.append(f)
            ids.append(index[f])
        tests[note["test"]] = sorted(ids)
        if note.get("spawned"):
            spawned[note["test"]] = note["spawned"]
        t = len(order)
        order.append(note["test"])
        for path, runs in (note.get("lines") or {}).items():
            lines = by_line.setdefault(path, {})
            for first, last in runs:
                for n in range(first, last + 1):
                    lines.setdefault(n, []).append(t)
    sets, set_index, lines = [], {}, {}
    for path, got in by_line.items():
        lines[path] = {}
        for n, ts in got.items():
            key = tuple(ts)
            if key not in set_index:
                set_index[key] = len(sets)
                sets.append(list(key))
            lines[path][str(n)] = set_index[key]
    return {
        "commit": commit,
        "functions": functions,
        "tests": tests,
        "order": order,
        "sets": sets,
        "lines": lines,
        "spawned": spawned,
    }


def load(place):
    try:
        with open(os.path.join(place, MAP), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------- git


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


def changed_files(base, head):
    if head is None:
        said = git("diff", "--name-only", base)
        new = git("ls-files", "--others", "--exclude-standard")
        if said is None or new is None:
            return None
        return sorted(set(said.split()) | set(new.split()))
    said = git("diff", "--name-only", base, head)
    return None if said is None else sorted(set(said.split()))


def hunks(base, head, path):
    """The changes to `path` from `base` to `head` (the working tree if None), as (a, b, c, d):
    the old lines a to a+b-1 became the new lines c to c+d-1; b of 0 puts lines in after line a."""
    said = git(*(["diff", "-U0", "--no-color", base] + ([head] if head else []) + ["--", path]))
    out = []
    for line in (said or "").splitlines():
        m = _HUNK.match(line)
        if m:
            a, b, c, d = m.groups()
            out.append((int(a), 1 if b is None else int(b), int(c), 1 if d is None else int(d)))
    return out


def translator(base, commit, path):
    """A function from a line of `path` at `base` to its line at `commit`, None where it changed."""
    if base == commit or git("rev-parse", base) == git("rev-parse", commit):
        return lambda n: n
    moves = hunks(base, commit, path)

    def at(n):
        delta = 0
        for a, b, _, d in moves:
            if b == 0:
                if n <= a:
                    break
                delta += d
            elif n < a:
                break
            elif n < a + b:
                return None
            else:
                delta += d - b
        return n + delta

    return at


# ---------------------------------------------------------------------- the syntax of a file


class Shape:
    """A file's statements and functions, by the lines they span; a function's span begins at
    its first decorator."""

    def __init__(self, source):
        self.tree = ast.parse(source or "")
        self.statements, self.functions = [], []  # (first, last, node, qualname or None, where)
        self._walk(self.tree.body, "", None, "module")

    def _walk(self, body, prefix, owner, where):
        for node in body:
            first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
            name = None
            if isinstance(node, (*_DEFS, ast.ClassDef)):
                name = prefix + node.name
            self.statements.append((first, node.end_lineno, node, name, where))
            if isinstance(node, _DEFS):
                self.functions.append((first, node.end_lineno, node, name, where))
                self._walk(node.body, name + ".<locals>.", node, "function")
            elif isinstance(node, ast.ClassDef):
                self._walk(
                    node.body,
                    name + ".",
                    node,
                    "class " + name if where != "function" else "function",
                )
            else:
                for field in ("body", "orelse", "finalbody", "handlers"):
                    inner = getattr(node, field, None)
                    if isinstance(inner, list):
                        self._walk(
                            [n for n in inner if isinstance(n, ast.stmt)]
                            + [h for h in inner if isinstance(h, ast.ExceptHandler)],
                            prefix,
                            owner,
                            where,
                        )
                if isinstance(node, ast.Match):
                    for case in node.cases:
                        self._walk(case.body, prefix, owner, where)

    def statement(self, n):
        """The smallest statement that holds line `n`, or None."""
        best = None
        for s in self.statements:
            if s[0] <= n <= s[1] and (best is None or s[1] - s[0] < best[1] - best[0]):
                best = s
        return best

    def function(self, n):
        """The smallest function that holds line `n`, or None."""
        best = None
        for s in self.functions:
            if s[0] <= n <= s[1] and (best is None or s[1] - s[0] < best[1] - best[0]):
                best = s
        return best

    def holding(self, n):
        """The functions that hold line `n`, the smallest first."""
        return sorted((s for s in self.functions if s[0] <= n <= s[1]), key=lambda s: s[1] - s[0])

    def named(self, qualname):
        return next((s for s in self.functions if s[3] == qualname), None)


def _blank(lines, n):
    """Whether line `n` (from 1) holds nothing but a comment or space."""
    t = lines[n - 1].strip() if 0 < n <= len(lines) else ""
    return not t or t.startswith("#")


def bound(node):
    """The names a statement outside functions binds; None for a docstring or a lone constant."""
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return None
    names = set()
    if isinstance(node, (*_DEFS, ast.ClassDef)):
        names.add(node.name)
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        for a in node.names:
            names.add(a.asname or a.name.split(".")[0])
    else:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                names.add(sub.id)
    return names


def uses(node):
    """The names a function uses, and the attributes it reads, inner functions too."""
    names, attributes = set(), set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            names.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            attributes.add(sub.attr)
    return names, attributes


def imported(tree, modules, package):
    """The names a file takes by `from ... import` from a module whose last part is one of
    `modules`; `from . import` takes them from `package`, the file's own."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            source = node.module.split(".")[-1] if node.module else package
            if source in modules:
                out |= {a.asname or a.name for a in node.names}
    return out


def module_of(path):
    """The name a file is imported by, its last part: a package's `__init__.py` by the package."""
    stem = os.path.splitext(os.path.basename(path))[0]
    return os.path.basename(os.path.dirname(path)) if stem == "__init__" else stem


# ---------------------------------------------------------------------- choosing


class Chooser:
    """What the map says of who ran what, for `select`."""

    def __init__(self, the_map):
        self.map = the_map
        self.ran_by = {}
        for test, ids in the_map["tests"].items():
            for i in ids:
                self.ran_by.setdefault(the_map["functions"][i], set()).add(test)
        self.by_file = {}
        for f in the_map["functions"]:
            path, name = f.split(":", 1)
            self.by_file.setdefault(path, set()).add(name)
        self._uses = None

    def named_elsewhere(self, last, qualname):
        """Whether a method called `last` other than `qualname` is in the map."""
        return any(
            f.rsplit(".", 1)[-1] == last and not f.endswith(":" + qualname)
            for f in self.map["functions"]
        )

    def spawning(self, package):
        """The tests that started a process of `package`'s code, or of any for lanebase."""
        return {
            t
            for t, names in self.map.get("spawned", {}).items()
            if package in names or package == "lanebase"
        }

    def of_line(self, path, n):
        i = self.map["lines"].get(path, {}).get(str(n))
        return set() if i is None else {self.map["order"][t] for t in self.map["sets"][i]}

    def ran(self, path, test_name):
        """The tests that ran a function of `path` for which `test_name(qualname)` is true."""
        got = set()
        for name in self.by_file.get(path, ()):
            if test_name(name):
                got |= self.ran_by.get(path + ":" + name, set())
        return got

    def using(self, path, names, head, local=False):
        """The tests that ran a function that uses one of `names` bound in `path`: in `path`
        itself; and, unless `local` (an import binds a name in its own file alone), in a file
        that imports one of them from `path`'s module, or reads one as an attribute and names
        that module."""
        if self._uses is None:
            self._uses = {}
            for p in (git("ls-files", *CODE) or "").split():
                if p.endswith(".py") and not p.startswith("python/tests/fixtures/"):
                    source = text(head, p)
                    try:
                        shape = Shape(source)
                    except (SyntaxError, ValueError):
                        continue
                    tops = [f for f in shape.functions if ".<locals>." not in f[3]]
                    self._uses[p] = (source or "", shape.tree, [(f[3], uses(f[2])) for f in tops])
        module = module_of(path)
        # A module that takes one of the names from another that has it has it too, as
        # `warden/__init__.py` has lanebase's VERSION for `from . import VERSION`.
        carriers, more = {module}, True
        while more and not local:
            more = False
            for p, (_, tree, _) in self._uses.items():
                package = os.path.basename(os.path.dirname(p))
                if module_of(p) not in carriers and imported(tree, carriers, package) & names:
                    carriers.add(module_of(p))
                    more = True
        got = set()
        for p, (source, tree, functions) in self._uses.items():
            package = os.path.basename(os.path.dirname(p))
            if p == path:
                as_name, as_attribute = names, names
            elif local:
                continue
            else:
                as_name = names & imported(tree, carriers, package)
                as_attribute = names if any(c in source for c in carriers) else set()
            for qualname, (used, read) in functions:
                if used & as_name or read & as_attribute:
                    got |= self.ran_by.get(p + ":" + qualname, set())
                    got |= self.ran(p, lambda q, qn=qualname: q.startswith(qn + ".<locals>."))
        return got


def _code(chooser, path, base, head, commit):
    """The tests a change to the code file `path` picks, with why, or None for the whole suite."""
    old_source, new_source = text(base, path), text(head, path)
    try:
        old, new = Shape(old_source), Shape(new_source)
    except (SyntaxError, ValueError):
        return None
    if new_source is not None and old_source is None and head is None:
        changes = [(0, 0, 1, len(new_source.splitlines()))]  # not in git yet
    else:
        changes = hunks(base, head, path)
    at = translator(base, commit, path)
    picked, whys, outside = set(), [], []

    def ran_lines(first, last):
        got = set()
        for n in range(first, last + 1):
            m = at(n)
            if m is not None:
                got |= chooser.of_line(path, m)
        return got

    def nearest(fn, a):
        """The tests that ran the lines of the old function `fn` on either side of line `a`."""
        before = after = None
        for n in range(fn[0], fn[1] + 1):
            m = at(n)
            if m is None or not chooser.of_line(path, m):
                continue
            if n <= a:
                before = m
            elif after is None:
                after = m
        got = set()
        for m in (before, after):
            if m is not None:
                got |= chooser.of_line(path, m)
        return got

    def picks(got, what):
        """Take the tests `got`, and say for what; or that no test ran it."""
        picked.update(got)
        whys.append(what if got else what + ", which no test ran")

    def imports(fn):
        """If no test ran the function `fn`, the statements outside functions that use it."""
        if chooser.ran(path, lambda q: q == fn[3]):
            return []
        last = fn[3].rsplit(".", 1)[-1]
        mains = [
            s
            for s in new.statements
            if isinstance(s[2], ast.If) and "__name__" in uses(s[2].test)[0]
        ]
        return [
            s
            for s in new.statements
            if s[4] != "function"
            and not hasattr(s[2], "body")
            and any(last in names for names in uses(s[2]))
            and not any(m[0] <= s[0] <= m[1] for m in mains)
        ]

    old_lines = (old_source or "").splitlines()
    new_lines = (new_source or "").splitlines()
    for a, b, c, d in changes:
        touched = set()  # the functions with a line of code changed or taken away here
        for n in range(a, a + b):
            if _blank(old_lines, n):
                continue
            fn = old.function(n)
            if fn is not None:
                touched.add(fn[3])
                s = old.statement(n)
                if bound(s[2]) is None:
                    continue  # a docstring, which does not run
                picks(ran_lines(s[0], s[1]), "line %d (%s)" % (n, fn[3]))
                outside.extend(imports(fn))
            elif old.statement(n) is not None:
                outside.append(old.statement(n))
        for n in range(c, c + d):
            if _blank(new_lines, n):
                continue
            holders = new.holding(n)  # the smallest first
            kept = next((f for f in holders if old.named(f[3]) is not None), None)
            if kept is not None:
                # Where code of the function gave way, that has picked. A comment or another
                # function's line that did has picked nothing for this one.
                if kept[3] not in touched:
                    fn = old.named(kept[3])
                    picks(nearest(fn, a), "lines put in after %d (%s)" % (a, kept[3]))
                    outside.extend(imports(fn))
            elif holders:
                top = new.statement(holders[-1][0])
                if top[4].startswith("class "):
                    # A method put in changes its class only where it takes the place of one of
                    # that name elsewhere, as an override does; else what runs it is what changed.
                    name = holders[-1][3]
                    last = name.rsplit(".", 1)[-1]
                    if chooser.named_elsewhere(last, name):
                        cls = top[4][6:] + "."
                        got = chooser.ran(path, lambda q, cls=cls: q.startswith(cls))
                    else:
                        got = chooser.ran(path, lambda q, name=name: q == name)
                    if got:
                        picked |= got
                        whys.append("method %s put in" % name)
                elif top[4] == "module":
                    outside.append(top)
            elif new.statement(n) is not None:
                outside.append(new.statement(n))
    seen = set()
    for first, _, node, _, where in outside:
        if id(node) in seen:
            continue
        seen.add(id(node))
        if where.startswith("class "):
            cls = where[6:] + "."
            got = chooser.ran(path, lambda q, cls=cls: q.startswith(cls))
            what = "the body of class %s" % where[6:]
        else:
            names = bound(node)
            if names is None:
                continue
            if not names:
                got, what = chooser.ran(path, lambda q: True), "a statement at line %d" % first
            else:
                local = isinstance(node, (ast.Import, ast.ImportFrom))
                got = chooser.using(path, names, head, local)
                what = "names %s" % ", ".join(sorted(names))
        if got:
            picked |= got
            whys.append(what)
    package = path.split("/")[1] if path.count("/") >= 2 else None
    meant = any(not _blank(old_lines, n) for a, b, _, _ in changes for n in range(a, a + b)) or any(
        not _blank(new_lines, n) for _, _, c, d in changes for n in range(c, c + d)
    )
    if meant and package in ("warden", "drover", "lanebase"):
        got = chooser.spawning(package)
        if got:
            picked |= got
            whys.append("%d test(s) that start %s in another process" % (len(got), package))
    return picked, list(dict.fromkeys(whys))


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
        if isinstance(node, _DEFS):
            if name in (ast.get_source_segment(source, node) or ""):
                yield prefix + node.name
        elif isinstance(node, ast.ClassDef):
            yield from _naming(node.body, prefix + node.name + ".", name, source)


def select(the_map, found, base=None, head=None):
    """The tests to run for what changed from `base` (the map's commit) to `head` (the working
    tree if None), and why: (tests, whys), with tests None for the whole suite."""
    commit = the_map["commit"]
    base = base or commit
    if git("merge-base", "--is-ancestor", commit, head or "HEAD") is None:
        return None, ["the map's commit %s is not under this one" % commit[:12]]
    if "lines" not in the_map:
        return None, ["the map has no lines: a whole run with --record makes one that has"]
    files = changed_files(base, head)
    if files is None:
        return None, ["git cannot say what changed since %s" % base[:12]]
    chooser = Chooser(the_map)
    tests_files = [
        p
        for p in (git("ls-files", "python/tests/test_*.py") or "").split()
        if os.path.exists(os.path.join(ROOT, p))
    ]
    picked, whys, patterns = set(), [], list(ALWAYS)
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
            got = _code(chooser, path, base, head, commit)
            if got is None:
                return None, ["%s cannot be parsed" % path]
            tests, said = got
            picked |= tests
            whys.append(
                "%s: %d test(s)%s" % (path, len(tests), (", by " + "; ".join(said)) if said else "")
            )
            continue
        got = set()
        for f in mentions(os.path.basename(path), tests_files):
            p, q = f.split(":", 1)
            got |= chooser.ran(p, lambda name, q=q: name == q)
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
