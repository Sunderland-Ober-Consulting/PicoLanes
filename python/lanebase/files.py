"""Removing what a job left behind."""

import os
import shutil
import stat
import sys


def remove_tree(path):
    """Remove a directory and all below it, read-only files included, and never raise.
    `shutil.rmtree` alone leaves every read-only file on Windows, and says nothing with
    `ignore_errors`: a test that marks its files read-only then leaves its whole tree."""

    def again(func, p, exc):
        try:
            os.chmod(os.path.dirname(p), stat.S_IRWXU)
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
            func(p)
        except OSError:
            pass

    how = {"onexc": again} if sys.version_info >= (3, 12) else {"onerror": again}
    try:
        shutil.rmtree(path, **how)
    except OSError:
        pass
