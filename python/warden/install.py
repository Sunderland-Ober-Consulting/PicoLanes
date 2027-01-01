"""Installing a release of Warden, and taking one away (topics/installed-warden.md): `python -m
warden --install X.Y.Z`, `--uninstall X.Y.Z`, `--installed`.

A release comes out of its tag in git, never from a checkout's files, so that no work between
releases gets in. It is taken out into %TEMP%, which the Claude app does not redirect; a process
outside the app then does what is to be done in %LOCALAPPDATA%, and leaves its answer beside it.

The one that runs is never taken away. The Warden that listens is asked first which folder it runs
from (the owner, 2026-12-16); its release number would not do, since a checkout's Warden may say the
same one. Behind that stands Windows, for a Warden on another pipe, one that does not answer and
one that starts meanwhile: a Warden's current folder is its release's, and Windows renames no folder
that a process is in. So a release is renamed aside first, and removed only if that went well.
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

from lanebase import installed, outside, release_key
from lanebase.files import remove_tree

KEEP = 3  # the installed releases that are kept (the owner, 2026-12-15: "B: keep last three")
WAIT = 60.0  # seconds the process outside has to answer
STALE = 3600.0  # seconds after which half an install is one that nobody is still writing
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder of the packages
ANSWER = "answer.json"
VERSION = re.compile(r'^VERSION = "([^"]+)"', re.M)


class Refused(Exception):
    """Why nothing was done, in words for a person."""


def _git(root, *words):
    try:
        return subprocess.run(["git", "-C", root] + list(words), capture_output=True)
    except OSError as e:
        raise Refused("git cannot be run (%s)" % (e.strerror or e)) from e


def take_out(release, folder, root=None):
    """Write the packages of `release`, as its tag has them, into `folder`. Raises Refused."""
    root = root or os.path.dirname(HERE)
    tag = "spec-" + release
    found = _git(root, "rev-parse", "--verify", "--quiet", "refs/tags/%s^{commit}" % tag)
    if found.returncode:
        raise Refused("git in %s has no tag %s" % (root, tag))
    commit = found.stdout.decode("ascii").strip()
    paths = ["python/" + p for p in installed.PARTS]
    for name in installed.LATER:
        if not _git(root, "cat-file", "-e", "%s:python/%s/__init__.py" % (commit, name)).returncode:
            paths.append("python/" + name)
    got = _git(root, "-c", "core.autocrlf=false", "archive", commit, *paths)
    if got.returncode:
        raise Refused(
            "git gives no files of %s: %s" % (tag, got.stderr.decode("utf-8", "replace").strip())
        )
    names = set()
    with tarfile.open(fileobj=io.BytesIO(got.stdout)) as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            parts = member.name.split("/")[1:]
            names.add("/".join(parts))
            path = os.path.join(folder, *parts)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(tar.extractfile(member).read())
    if "lanebase/installed.py" not in names:
        raise Refused("release %s is from before a release could be installed" % release)
    with open(os.path.join(folder, "lanebase", "__init__.py"), encoding="utf-8") as f:
        says = VERSION.search(f.read())
    if not says or says.group(1) != release:
        raise Refused("%s says it is release %s" % (tag, says.group(1) if says else "unknown"))


def running(state, where):
    """(release, process id) of the installed release that the Warden with this state runs from,
    or None: no Warden, one that does not say its folder, or one that runs from elsewhere."""
    folder = (state or {}).get("folder")
    if folder:
        for release, path in installed.listed(where):
            if os.path.normcase(path) == os.path.normcase(folder):
                return release, state.get("pid")
    return None


def _aside(where, release):
    """Take a release away. False if it is in use, and then it is left whole."""
    gone = os.path.join(where, ".gone-%s-%d" % (release, os.getpid()))
    try:
        os.rename(os.path.join(where, release), gone)
    except OSError:
        return False
    remove_tree(gone)
    return True


def _sweep(where):
    """Remove what an install or a removal that was cut short left."""
    for name in os.listdir(where):
        path = os.path.join(where, name)
        try:
            old = time.time() - os.path.getmtime(path) > STALE
        except OSError:
            continue
        if name.startswith(".gone-") or (name.startswith(".part-") and old):
            remove_tree(path)


def put(release, folder, where, runs=None):
    """Put the packages in `folder` where the installed releases are, and take away those older
    than the last KEEP, but for the one that `runs` (`running`). Returns lines that say what was
    done. Raises Refused."""
    os.makedirs(where, exist_ok=True)
    _sweep(where)
    have = [r for r, _ in installed.listed(where)]
    if release in have:
        return ["release %s is installed already, in %s" % (release, os.path.join(where, release))]
    newer = [r for r in have if release_key(r) > release_key(release)]
    if len(newer) >= KEEP:
        raise Refused(
            "%d newer releases are installed (%s), and no more are kept"
            % (len(newer), ", ".join(newer))
        )
    part = os.path.join(where, ".part-%s-%d" % (release, os.getpid()))
    target = os.path.join(where, release)
    try:
        for name in installed.PARTS + installed.LATER:
            if name in installed.LATER and not os.path.isdir(os.path.join(folder, name)):
                continue
            shutil.copytree(os.path.join(folder, name), os.path.join(part, name))
        os.rename(part, target)
    except OSError as e:
        remove_tree(part)
        raise Refused("%s could not be written (%s)" % (target, e)) from e
    out = ["release %s is installed, in %s" % (release, target)]
    for old, _ in installed.listed(where)[:-KEEP]:
        if runs and old == runs[0]:
            out.append(
                "release %s stays until a later install: Warden, process %s, runs from it"
                % (old, runs[1])
            )
        elif _aside(where, old):
            out.append("release %s is removed: the last %d are kept" % (old, KEEP))
        else:
            out.append("release %s is in use and stays until a later install" % old)
    return out


def take_away(release, where, runs=None):
    """Remove one installed release. Returns lines that say what was done. Raises Refused."""
    if not os.path.isdir(os.path.join(where, release)):
        raise Refused("release %s is not installed in %s" % (release, where))
    if runs and release == runs[0]:
        raise Refused("release %s is in use: Warden, process %s, runs from it" % (release, runs[1]))
    if not _aside(where, release):
        raise Refused(
            "release %s is in use, though not by the Warden that was asked: by one on another "
            "pipe, one that does not answer, or another program in its folder" % release
        )
    return ["release %s is removed" % release]


def _answer(work, ok, lines):
    """Leave the answer for the process that waits: whole, or not there."""
    path = os.path.join(work, ANSWER)
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump({"ok": ok, "lines": lines}, f)
    os.replace(path + ".new", path)


def act(what, release, work, where, *runs):
    """What the process outside the app does. `runs` is what `running` said, if anything."""
    try:
        if what == "put":
            lines = put(release, work, where, runs)
        else:
            lines = take_away(release, where, runs)
        _answer(work, True, lines)
    except Refused as e:
        _answer(work, False, [str(e)])
    except Exception as e:
        _answer(work, False, ["%s: %s" % (type(e).__name__, e)])


def _ask(what, release, work, where, runs):
    words = [what, release, work, where] + [str(r) for r in runs or ()]
    pid, why = outside.python(["-m", "warden.install"] + words, HERE)
    if pid is None:
        raise Refused(why)
    path = os.path.join(work, ANSWER)
    t_end = time.monotonic() + WAIT
    while not os.path.exists(path):
        if time.monotonic() > t_end:
            raise Refused(
                "process %d, started outside the app to do it, has not answered in %g s: look at "
                "`--installed`" % (pid, WAIT)
            )
        time.sleep(0.1)
    with open(path, encoding="utf-8") as f:
        got = json.load(f)
    if not got["ok"]:
        raise Refused("; ".join(got["lines"]))
    return got["lines"]


def command(what, release, where=None, root=None, say=print, state=None):
    """`--install` and `--uninstall`. `state` is that of the Warden that listens, if one does.
    Returns the exit code."""
    where = os.path.abspath(where or installed.place())
    if release_key(release) is None:
        say("warden: a release is three numbers, such as 0.20.4, not %s" % release)
        return 2
    work = tempfile.mkdtemp(prefix="lanes-install-")
    try:
        if what == "put":
            take_out(release, work, root)
        for line in _ask(what, release, work, where, running(state, where)):
            say("warden: " + line)
    except Refused as e:
        say("warden: nothing was changed: %s" % e)
        return 1
    finally:
        remove_tree(work)
    return 0


def show(state, where=None, say=print):
    """`--installed`. `state` is that of the Warden that listens, if one does."""
    where = where or installed.place()
    got = installed.listed(where)
    runs = running(state, where)
    say("warden: %d release(s) installed in %s" % (len(got), where))
    for release, _ in got:
        here = runs and release == runs[0]
        say("  %s%s" % (release, "  runs now, process %s" % runs[1] if here else ""))
    if state and not runs:
        say(
            "  The Warden that runs, process %s, release %s, is none of these: it runs from %s"
            % (
                state.get("pid"),
                state.get("release"),
                state.get("folder") or "a folder it does not say",
            )
        )
    return 0


if __name__ == "__main__":
    act(*sys.argv[1:])
