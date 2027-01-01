"""Which releases of Warden are installed on this machine, and which one a start takes
(topics/installed-warden.md; the owner, 2026-12-15: "B: install by release", "A: newest installed").

Each release has a folder of its own, `%LOCALAPPDATA%\\Lanes\\warden\\<release>`, with the packages
`warden` and `lanebase`, and `broker` once the release has it. This module only reads;
`warden/install.py` puts a release there and takes one away.

Only the machine's usual pipe takes an installed one. A Warden on a pipe of its own, a trial's or a
test's, runs the code of the checkout that starts it, unless WARDEN_INSTALLED names a folder of
releases: then that folder's are taken, on any pipe.
"""

import os

from . import release_key, user

PARTS = ("warden", "lanebase")  # the packages a release is made of
LATER = ("broker",)  # those that releases have since a later one: a release without them is whole


def place():
    """The folder that holds the installed releases."""
    return os.environ.get("WARDEN_INSTALLED") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Lanes", "warden"
    )


def listed(where=None):
    """[(release, its folder)], the oldest first. What is not whole, or not named as a release
    is, does not count."""
    where = where or place()
    try:
        names = os.listdir(where)
    except OSError:
        return []
    return [
        (name, os.path.join(where, name))
        for name in sorted((n for n in names if release_key(n)), key=release_key)
        if all(os.path.isfile(os.path.join(where, name, p, "__init__.py")) for p in PARTS)
    ]


def usual(pipe):
    """True if `pipe` is the one the machine's Warden listens on."""
    return pipe.lower() == (r"\\.\pipe\warden.%s" % user()).lower()


def newest(pipe):
    """(release, its folder) of the Warden that a start on `pipe` takes, or None if it is to run
    the code of the checkout that starts it."""
    if not (usual(pipe) or os.environ.get("WARDEN_INSTALLED")):
        return None
    got = listed()
    return got[-1] if got else None


def newest_broker(usual):
    """(release, its folder) of the newest installed release that has the broker, or None. As with
    Warden, only the broker's usual pipe takes one, or any if WARDEN_INSTALLED names the folder."""
    if not (usual or os.environ.get("WARDEN_INSTALLED")):
        return None
    got = [x for x in listed() if os.path.isfile(os.path.join(x[1], "broker", "__init__.py"))]
    return got[-1] if got else None
