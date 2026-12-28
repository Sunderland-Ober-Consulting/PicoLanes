"""The release: its number in one home, the check before a tag, and the tag.

    bin\\release-bump.cmd X.Y.Z          every place that names the release says X.Y.Z
    bin\\release-check.cmd [--plain]     every gate, in turn, on a clean tree; a record
    bin\\release-tag.cmd X.Y.Z TITLE     the tag `spec-X.Y.Z`, for a tree whose check passed

The home of the release number is `python/lanebase/__init__.py`: `VERSION`, and `SPEC`, the
version of the text (the owner, 2026-12-14, "lanebase is the home"). PLACES are the other texts
that name them; test_release.py holds each to the home, and `bump` rewrites them all. What a
release says in prose (the versions' history, "since release", what is not yet in a release) is
not here: topics/releasing.md.

The check (the owner, 2026-12-14, "Run it all itself"; the review of 0.17.2, TE6) refuses a tree
with anything not committed, then runs, one after another and stopping at the first that fails:
the Python tests twice, the plain run when it is due, the Linux tests in the clone in WSL at the
commit checked, the simulator's and Node's tests, the tree against every release from a floor
(skew.py), and
Lookout's job under a Warden of its own. Every run has `DROVER_TEST_WSL=1`, so the test that
starts WSL runs; a skip other than those in ALLOWED fails the check ("Run WSL, allow alias"), as
does a `ResourceWarning` anywhere in what a run kept. The record is
bootstrap/checks/<tree>.json, keyed by the tree's hash, with each run's whole output beside it;
the tag carries its summary in its message ("Tag message + file").
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import time

import suite

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CHECKS = os.path.join(ROOT, "bootstrap", "checks")
PYTHON = getattr(sys, "_base_executable", None) or sys.executable

HOME = "python/lanebase/__init__.py"
# {R} is the release, {S} the version of the text. Each template stands exactly once in its file.
PLACES = [
    (HOME, 'VERSION = "{R}"'),
    (HOME, 'SPEC = "{S}"'),
    ("README.md", "**Release {R}**, tagged `spec-{R}`: version {S} of the specification."),
    ("README.md", "git -C modules/PicoLanes checkout spec-{R}"),
    ("python/README.md", "by semantic versioning (`{R}`)"),
    ("python/README.md", "this package writes (`{S}`)"),
    ("spec/README.md", "version {S} of the text, release {R}, tagged `spec-{R}`."),
    ("spec/README.md", "| Part | At {S} (release {R}) |"),
    ("spec/README.md", '{"warden": {"release": "{R}", "spec": "{S}"},'),
    ("spec/README.md", ' "drover": {"release": "{R}", "spec": "{S}"},'),
    ("spec/README.md", "`Warden is release {R}, of version {S} of the specification`"),
    (
        "spec/README.md",
        "**This release is {R}, tagged `spec-{R}`. The version of the text is {S}.**",
    ),
    ("spec/README.md", "**This Drover speaks 0.1 to {S}.**"),
    ("spec/README.md", "**`drover.process` writes {S}:** a program that uses it names {S} in"),
    ("spec/README.md", "it needs a Drover that speaks {S},"),
    ("spec/CHANGES.md", "**The newest release is {R}, of version {S} of the text.**"),
    ("STATUS.md", "**The spec is at version {S}; the newest release is `spec-{R}`.**"),
    ("spec/job-file.md", "**Version {S}.**"),
    ("spec/droverish.md", "**Version {S}.**"),
    ("spec/running.md", "**Version {S}.**"),
]
SPEAKS = "python/drover/__init__.py"  # drover.SPEAKS, which ends with SPEC

# The skips a release may have, by test (the owner, 2026-12-14): this one skips itself where the
# first `python` on PATH is no alias of the install manager, which is the session's environment.
ALLOWED = {
    "test_drover.Run.test_a_batch_file_s_python_is_counted_where_the_alias_comes_first",
}
# The modules whose every test a release may skip (the owner, 2026-12-26, "Allow that module"):
# test_posix is Linux only, and on Windows each of its tests skips itself.
ALLOWED_MODULES = ("test_posix.",)
# What makes the plain run due when it changes (topics/testing.md): these files, and the release
# bootstrap.txt names for Windows, where the plain run is; not its Linux line (the owner,
# 2026-12-26, "Windows line only").
BOOTSTRAP = "python/tests/bootstrap.txt"
PLAIN_KEY = [
    "python/tests/suite.py",
    "python/tests/lanes.py",
    "python/tests/tests.job.json",
    "python/tests/plain.job.json",
]


# --- the places -----------------------------------------------------------------------------


def pattern(template):
    """A regular expression for `template`: the first {R} and {S} are caught, the others must say
    the same."""
    out, seen = [], set()
    for part in re.split(r"(\{[RS]\})", template):
        if part in ("{R}", "{S}"):
            name = part[1]
            if name in seen:
                out.append("(?P=%s)" % name)
            else:
                seen.add(name)
                out.append(r"(?P<%s>\d+\.\d+%s)" % (name, r"\.\d+" if name == "R" else ""))
        else:
            out.append(re.escape(part))
    return re.compile("".join(out))


def fill(template, release, spec):
    return template.replace("{R}", release).replace("{S}", spec)


def read(root, path):
    with open(os.path.join(root, *path.split("/")), encoding="utf-8", newline="") as f:
        return f.read()


def write(root, path, text):
    full = os.path.join(root, *path.split("/"))
    with open(full + ".new", "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(full + ".new", full)


def home(root=ROOT):
    """(release, version of the text), as the home says them."""
    text = read(root, HOME)
    return (
        pattern(PLACES[0][1]).search(text).group("R"),
        pattern(PLACES[1][1]).search(text).group("S"),
    )


def problems(root=ROOT):
    """What does not say the home's release and version, one line each."""
    try:
        release, spec = home(root)
    except (OSError, AttributeError):
        return ["%s names no VERSION or SPEC" % HOME]
    wrong = []
    if not release.startswith(spec + "."):
        wrong.append("%s: release %s is not of version %s" % (HOME, release, spec))
    for path, template in PLACES:
        try:
            found = list(pattern(template).finditer(read(root, path)))
        except OSError:
            wrong.append("%s cannot be read" % path)
            continue
        if len(found) != 1:
            wrong.append("%s: %r stands %d times, not once" % (path, template, len(found)))
            continue
        said = found[0].groupdict()
        if said.get("R", release) != release or said.get("S", spec) != spec:
            wrong.append(
                "%s: %r says %s, not %s"
                % (path, template, found[0].group(0), fill(template, release, spec))
            )
    return wrong


def bump(root, release):
    """Make every place say `release`; a new version of the text is added to drover.SPEAKS."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", release):
        raise ValueError("a release is X.Y.Z, not %r" % release)
    spec = release.rsplit(".", 1)[0]
    old = problems(root)
    if old:
        raise ValueError("the places do not agree now: " + "; ".join(old))
    texts = {}
    for path, template in PLACES:
        text = texts.get(path) or read(root, path)
        texts[path] = pattern(template).sub(lambda m: fill(template, release, spec), text, count=1)  # noqa: B023
    text = read(root, SPEAKS)
    speaks = re.search(r"SPEAKS = \(([^)]*)\)", text)
    if '"%s"' % spec not in speaks.group(1):
        # One version to a line, as the formatter has them.
        end = speaks.end(1)
        ends = "\r\n" if "\r\n" in text else "\n"
        texts[SPEAKS] = text[:end] + '    "%s",%s' % (spec, ends) + text[end:]
    for path, text in texts.items():
        write(root, path, text)
    return sorted(texts)


# --- the check ------------------------------------------------------------------------------


def git(*words):
    return subprocess.run(
        ["git"] + list(words), cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    ).stdout.strip()


def dirty():
    """What git sees as changed or not tracked: a release is checked only on a committed tree.
    runs.csv aside, where the check's own runs add their lines, which the session commits after
    it (the owner, 2026-12-28, "Ignore runs.csv there"), as `suite.is_clean` has it."""
    mine = os.path.relpath(suite.CSV, ROOT).replace(os.sep, "/")
    said = git("status", "--porcelain").splitlines()
    return "\n".join(s for s in said if s.strip() and s.split(None, 1)[-1] != mine)


def plain_key(run=None):
    run = run or git
    blobs = [run("rev-parse", "HEAD:" + p) for p in PLAIN_KEY]
    windows = suite.bootstrap(run("show", "HEAD:" + BOOTSTRAP), "windows")
    return hashlib.sha1(" ".join(blobs + list(windows)).encode()).hexdigest()


def records():
    if not os.path.isdir(CHECKS):
        return []
    got = []
    for name in sorted(os.listdir(CHECKS)):
        if name.endswith(".json"):
            try:
                with open(os.path.join(CHECKS, name), encoding="utf-8") as f:
                    got.append(json.load(f))
            except (OSError, ValueError):
                pass
    return got


def plain_due(key, earlier):
    """None when it is due, else the tree of a passing check that ran it with the same bootstrap
    and jobs."""
    for rec in earlier:
        for step in rec.get("steps", []):
            if step["name"] == "plain" and step["passed"] and rec.get("plain_key") == key:
                return rec["tree"]
    return None


def warnings_in(folder):
    """The lines that name a ResourceWarning in what a run kept."""
    n = 0
    for here, _, files in os.walk(folder):
        for name in files:
            try:
                with open(os.path.join(here, name), encoding="utf-8", errors="replace") as f:
                    n += f.read().count("ResourceWarning")
            except OSError:
                pass
    return n


def kept_in(output):
    """The run's folder, as suite.py says it."""
    m = re.search(r"all is kept in (.+)$", output, re.M)
    return m.group(1).strip() if m else None


def skips_of_tests(run):
    """The tests that skipped in a run of the Python tests, from their own notes."""
    got = []
    notes = os.path.join(run, "notes")
    for name in sorted(os.listdir(notes)) if os.path.isdir(notes) else []:
        try:
            with open(os.path.join(notes, name), encoding="utf-8") as f:
                note = json.load(f)
        except (OSError, ValueError):
            continue
        if note.get("result") == "skip":
            got.append(note["test"])
    return got


def skips_of_plain(run):
    """The tests that skipped in the plain run, from unittest's own lines (`-v`)."""
    got = []
    for here, _, files in os.walk(run):
        for name in files:
            if name.endswith(".log"):
                with open(os.path.join(here, name), encoding="utf-8", errors="replace") as f:
                    for line in f:
                        m = re.search(r"\(([\w.]+)\)\s*\.\.\. skipped", line)
                        if m:
                            got.append(m.group(1))
    return sorted(got)


def judge(step, code, output, run, skips):
    """A step's verdict: suite.py's word, the skips against ALLOWED, the warnings."""
    last = output.rstrip().splitlines()[-1] if output.strip() else ""
    wrong = []
    if code:
        wrong.append("exit code %d" % code)
    if step["kind"] in ("suite", "linux") and last != "PASS":
        wrong.append("the run does not end with PASS: %r" % last)
    if run is None and step["kind"] in ("suite", "lookout"):
        wrong.append("the run's folder is not known")
    other = [s for s in skips if s not in ALLOWED and not s.startswith(ALLOWED_MODULES)]
    if other:
        wrong.append("skipped, and not allowed: " + ", ".join(other))
    warned = (warnings_in(run) if run and os.path.isdir(run) else 0) + output.count(
        "ResourceWarning"
    )
    if warned:
        wrong.append("ResourceWarning named %d times" % warned)
    return {"passed": not wrong, "wrong": wrong, "skips": skips, "warnings": warned}


def run_suite(words, out, env):
    with open(out, "w", encoding="utf-8", errors="replace") as f:
        code = subprocess.run(
            [PYTHON, os.path.join(HERE, "suite.py")] + words,
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
        ).returncode
    with open(out, encoding="utf-8", errors="replace") as f:
        return code, f.read()


def run_lookout(folder, out, env):
    """Lookout's job, under a Warden of its own on a pipe of its own, which is stopped after."""
    pipe = r"\\.\pipe\warden.release-check-%d" % os.getpid()
    temp = os.path.join(os.environ.get("TEMP", folder), "release-check-%d-wt" % os.getpid())
    warden = os.path.join(ROOT, "bin", "warden.cmd")
    logs = os.path.join(folder, "lookout")
    with open(out, "w", encoding="utf-8", errors="replace") as f:
        f.write("Warden of its own on %s, budget 4, temporary root %s\n" % (pipe, temp))
        f.flush()
        subprocess.run(
            ["cmd", "/c", warden, "--pipe", pipe, "--background", "--budget", "4", "--temp", temp],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
        )
        try:
            code = subprocess.run(
                [
                    PYTHON,
                    "-m",
                    "drover",
                    "run",
                    os.path.join(ROOT, "lookout", "lookout.job.json"),
                    "--logs",
                    logs,
                ],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=subprocess.STDOUT,
                env=dict(env, WARDEN_PIPE=pipe, PYTHONPATH=os.path.join(ROOT, "python")),
            ).returncode
        finally:
            f.flush()
            subprocess.run(
                ["cmd", "/c", warden, "--pipe", pipe, "--stop"],
                cwd=ROOT,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=subprocess.STDOUT,
            )
    with open(out, encoding="utf-8", errors="replace") as f:
        return code, f.read(), logs


# The Linux step (the owner, 2026-12-27, "A step in release-check"; the review of 0.29.0, SW-6):
# the clone in WSL (topics/linux.md section 3; "A clone in WSL") is reset to the commit checked,
# fetched from this checkout, and runs `bin/tests` under its venv, as root.
LINUX_CLONE = "/root/lanes-trial"
LINUX_PYTHON = "/root/lanes-venv/bin/python3"


def linux_script(commit):
    """The shell lines the Linux step runs in WSL for `commit`."""
    return (
        "set -e; cd %s; git fetch -q origin; git reset -q --hard %s; git clean -q -fd python; "
        "WARDEN_PYTHON=%s bin/tests" % (LINUX_CLONE, commit, LINUX_PYTHON)
    )


def run_linux(commit, out):
    """The Linux step: `bin/tests` in the clone in WSL at `commit`. Its skips are the tests that
    are Windows' alone (topics/linux.md section 3), and are not judged one by one."""
    with open(out, "w", encoding="utf-8", errors="replace") as f:
        try:
            code = subprocess.run(
                ["wsl", "-u", "root", "-e", "sh", "-c", linux_script(commit)],
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=subprocess.STDOUT,
            ).returncode
        except OSError as e:
            f.write("WSL cannot be started: %s\n" % (e.strerror or e))
            code = 127
    with open(out, encoding="utf-8", errors="replace") as f:
        return code, f.read()


STEPS = [
    {"name": "tests-1", "kind": "suite", "words": []},
    {"name": "tests-2", "kind": "suite", "words": []},
    {"name": "plain", "kind": "suite", "words": ["--plain"]},
    {"name": "linux", "kind": "linux", "words": []},
    {"name": "sim", "kind": "suite", "words": ["--sim"]},
    {"name": "node", "kind": "suite", "words": ["--node"]},
    {"name": "skew", "kind": "suite", "words": ["--skew"]},
    {"name": "lookout", "kind": "lookout", "words": []},
]


def check(force_plain=False):
    left = dirty()
    if left:
        print("release-check: the tree has what is not committed; nothing is run:\n" + left)
        return 1
    tree, commit = git("rev-parse", "HEAD^{tree}"), git("rev-parse", "HEAD")
    release, spec = home()
    wrong = problems()
    folder = os.path.join(CHECKS, "%s-%s" % (tree[:12], time.strftime("%Y%m%d-%H%M%S")))
    os.makedirs(folder)
    key = plain_key()
    rec = {
        "tree": tree,
        "commit": commit,
        "release": release,
        "spec": spec,
        "began": time.strftime("%Y-%m-%d %H:%M:%S"),
        "folder": folder,
        "plain_key": key,
        "allowed": sorted(ALLOWED),
        "steps": [],
        "passed": False,
    }
    path = os.path.join(CHECKS, tree + ".json")

    def save():
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=1)
        os.replace(path + ".new", path)

    print(
        "release-check: release %s, tree %s (commit %s); all is kept in %s"
        % (release, tree[:12], commit[:12], folder),
        flush=True,
    )
    if wrong:
        rec["wrong"] = wrong
        save()
        for w in wrong:
            print("release-check: " + w)
        print("FAIL")
        return 1
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["DROVER_TEST_WSL"] = "1"
    earlier = [r for r in records() if r.get("tree") != tree]
    for step in STEPS:
        name = step["name"]
        if name == "plain" and not force_plain:
            done = plain_due(key, earlier)
            if done:
                rec["steps"].append({"name": name, "passed": True, "not_due": done})
                print(
                    "release-check: plain: not due, it passed at tree %s with the same "
                    "bootstrap and jobs" % done[:12],
                    flush=True,
                )
                continue
        out = os.path.join(folder, name + ".txt")
        print("release-check: %s ..." % name, flush=True)
        t0 = time.time()
        if step["kind"] == "lookout":
            code, output, run = run_lookout(folder, out, env)
            skips = []
        elif step["kind"] == "linux":
            code, output = run_linux(commit, out)
            run, skips = kept_in(output), []  # a folder inside WSL: its warnings are in output
        else:
            code, output = run_suite(step["words"], out, env)
            run = kept_in(output)
            skips = (
                (
                    skips_of_plain(run)
                    if name in ("plain", "skew")
                    else skips_of_tests(run)
                    if name.startswith("tests")
                    else []
                )
                if run
                else []
            )
        got = judge(step, code, output, run, skips)
        got.update(name=name, code=code, run=run, output=out, wall=round(time.time() - t0))
        if step["kind"] in ("suite", "linux") and not step["words"]:
            m = re.search(r"tests: (\d+) of (\d+) tests have run", output)
            got["tests"] = int(m.group(1)) if m else None
        rec["steps"].append(got)
        save()
        print(
            "release-check: %s: %s in %d s%s"
            % (
                name,
                "PASS" if got["passed"] else "FAIL",
                got["wall"],
                "".join("\n  " + w for w in got["wrong"]),
            ),
            flush=True,
        )
        if not got["passed"]:
            print("FAIL")
            return 1
    if dirty() or git("rev-parse", "HEAD^{tree}") != tree:
        rec["wrong"] = ["the tree changed while it was checked"]
        save()
        print("release-check: the tree changed while it was checked\nFAIL")
        return 1
    rec["passed"] = True
    rec["ended"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save()
    print("release-check: record %s\nPASS" % path)
    return 0


def summary(rec):
    """The lines a tag carries."""
    lines = [
        "Release check of tree %s (%s to %s): PASS. Record: bootstrap/checks/%s.json"
        % (rec["tree"][:12], rec["began"], rec.get("ended", "?"), rec["tree"])
    ]
    for s in rec["steps"]:
        if "not_due" in s:
            lines.append("- %s: not due (passed at tree %s)" % (s["name"], s["not_due"][:12]))
            continue
        bits = ["PASS" if s["passed"] else "FAIL", "%d s" % s["wall"]]
        if s.get("tests") is not None:
            bits.append("%d tests" % s["tests"])
        if s["skips"]:
            bits.append(
                "skipped as allowed: " + ", ".join(t.rsplit(".", 1)[-1] for t in s["skips"])
            )
        bits.append("%d ResourceWarning" % s["warnings"])
        if s.get("run"):
            bits.append(os.path.basename(s["run"].rstrip("\\/")))
        lines.append("- %s: %s" % (s["name"], "; ".join(bits)))
    return lines


def tag(release, title):
    if dirty():
        print("release-tag: the tree has what is not committed")
        return 1
    have, _ = home()
    if have != release:
        print("release-tag: lanebase says release %s, not %s" % (have, release))
        return 1
    name = "spec-" + release
    if git("tag", "--list", name):
        print("release-tag: %s exists already" % name)
        return 1
    tree = git("rev-parse", "HEAD^{tree}")
    try:
        with open(os.path.join(CHECKS, tree + ".json"), encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        print("release-tag: no check of tree %s: run bin\\release-check.cmd" % tree[:12])
        return 1
    if not rec.get("passed") or rec.get("release") != release:
        print(
            "release-tag: the check of tree %s did not pass for release %s" % (tree[:12], release)
        )
        return 1
    message = os.path.join(CHECKS, tree + ".tag.txt")
    with open(message, "w", encoding="utf-8", newline="\n") as f:
        f.write("Release %s: %s\n\n%s\n" % (release, title, "\n".join(summary(rec))))
    got = subprocess.run(["git", "tag", "-a", name, "-F", message], cwd=ROOT)
    if got.returncode:
        return got.returncode
    print("release-tag: %s on %s" % (name, git("rev-parse", "--short", "HEAD")))
    return 0


def main(words):
    if words[:1] == ["bump"] and len(words) == 2:
        try:
            changed = bump(ROOT, words[1])
        except ValueError as e:
            print("release-bump: %s" % e)
            return 1
        print("release-bump: %s changed: %s" % (words[1], ", ".join(changed)))
        left = problems()
        for w in left:
            print("release-bump: " + w)
        return 1 if left else 0
    if words[:1] == ["check"] and words[1:] in ([], ["--plain"]):
        return check(force_plain=words[1:] == ["--plain"])
    if words[:1] == ["tag"] and len(words) == 3:
        return tag(words[1], words[2])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
