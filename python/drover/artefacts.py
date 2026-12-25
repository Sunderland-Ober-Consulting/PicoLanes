"""A failed try's files, kept in the log folder (`artefacts`, topics/artefacts.md; the owner,
2026-12-25).

The files of a unit's temporary directory whose paths, relative to it with `/` between parts,
match a pattern of its process's `artefacts` (as `--only` matches, match.py) are copied to
`<logs>/artefacts/<unit>/try-<k>/` as the try ends, before the directory is removed. At most CAP
bytes a try, by path order; what is past it is said, not dropped silently.
"""

import os
import shutil

from .match import matches

CAP = 100 * 1024 * 1024  # bytes a try (the designer's guess; no field changes it)
FOLDER = "artefacts"


def safe(name):
    """A unit's full name as a folder's: letters, digits and `-_.`, as a log's name is."""
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in name)


def clear(logdir):
    """At a run's start: the last run's kept files go, as its logs are replaced."""
    shutil.rmtree(os.path.join(logdir, FOLDER), ignore_errors=True)


def keep(temp, patterns, logdir, unit, k):
    """Copy the files of `temp` that `patterns` name. Returns (the paths kept, relative to
    `logdir` with `/`, in path order; a warning or None)."""
    found = []
    for top, dirs, files in os.walk(temp):
        dirs.sort()
        for f in files:
            path = os.path.join(top, f)
            rel = os.path.relpath(path, temp).replace(os.sep, "/")
            if any(matches(rel, p) for p in patterns):
                found.append((rel, path))
    found.sort()
    base = "%s/%s/try-%d" % (FOLDER, safe(unit), k)
    kept, used, over, over_bytes, failed = [], 0, 0, 0, []
    for rel, path in found:
        try:
            size = os.path.getsize(path)
        except OSError:
            continue  # gone meanwhile
        if used + size > CAP:
            over, over_bytes = over + 1, over_bytes + size
            continue
        dest = os.path.join(logdir, *(base + "/" + rel).split("/"))
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(path, dest)
        except OSError as e:
            failed.append("%s (%s)" % (rel, e.strerror or e))
            continue
        used += size
        kept.append(base + "/" + rel)
    said = []
    if over:
        said.append(
            "%d file(s), %d byte(s), past the %d bytes kept of a try, not kept"
            % (over, over_bytes, CAP)
        )
    if failed:
        said.append("not copied: %s" % ", ".join(failed[:5]))
    warning = "artefacts of %s, try %d: %s" % (unit, k, "; ".join(said)) if said else None
    return kept, warning
