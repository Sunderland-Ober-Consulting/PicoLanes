"""How a command from a job file is found and started on Windows.

The checker and the runner find a command the same way, by `find`: through `PATHEXT`, as a shell
would. So `npx` is `npx.cmd`. CreateProcess does not look for a batch file, and what it does when
handed one is not documented, so a batch file is started through `cmd.exe /d /s /v:off /c` with
the quoting done here. An argument that cmd.exe would read as its own inside quotes cannot be
passed safely and is refused: by the checker first, and by `args` if it comes later.
"""

import os
import shutil
import string

BATCH = (".cmd", ".bat")

# Arguments made of these alone go unquoted. `=`, `,` and `;` are left out: a batch file splits
# its arguments at them.
_PLAIN = frozenset(string.ascii_letters + string.digits + "_-./\\:+@~#")

# What no quoting keeps from cmd.exe.
_REFUSED = (("%", "a `%`, which cmd.exe expands even inside quotes"),
            ('"', "a `\"`, which ends cmd.exe's quoting"),
            ("\n", "a line break"), ("\r", "a line break"))


def find(cmd, cwd, path=None):
    """The file that `cmd` names, for a process whose folder is `cwd`; or None.

    path  the PATH to search, left out for this process's own
    """
    if os.sep in cmd or "/" in cmd or "\\" in cmd:
        full = cmd if os.path.isabs(cmd) else os.path.join(cwd, cmd)
        if os.path.isfile(full):
            return full
        for ext in os.environ.get("PATHEXT", "").split(os.pathsep):
            if ext and os.path.isfile(full + ext):
                return full + ext
        return None
    return shutil.which(cmd, path=path) or shutil.which(cmd, path=cwd)


def is_batch(path):
    return path.lower().endswith(BATCH)


def refused(args):
    """Why the first of `args` that a batch file cannot be given cannot be, or None."""
    for a in args:
        for ch, what in _REFUSED:
            if ch in a:
                return "a batch file cannot be given the argument %r: it has %s" % (a, what)
    return None


def _quote(arg):
    if arg and all(ch in _PLAIN for ch in arg):
        return arg
    # Backslashes at the end are doubled, or the program the batch file starts would read the
    # closing quote as escaped.
    return '"%s%s"' % (arg, "\\" * (len(arg) - len(arg.rstrip("\\"))))


def args(cmd, cwd=None, env=None):
    """What to give Popen for the command `cmd`: `cmd` itself, or a command line for cmd.exe
    when it names a batch file. Raises OSError for a batch file's argument that cannot be
    passed."""
    if os.name != "nt" or not cmd:
        return cmd
    path = None
    for k, v in (env or {}).items():
        if k.upper() == "PATH":
            path = v
    found = find(cmd[0], cwd or os.getcwd(), path)
    if not os.path.isabs(cmd[0]) and any(s in cmd[0] for s in (os.sep, "/", "\\")):
        # A program named with a folder is the process's own, in its `cwd`, as the checker found
        # it. CreateProcess would look in Drover's folder instead, and run another checkout's
        # `build\tests.exe` there (found by the review of 0.17.2). Not found, it is still that
        # place, and fails to start.
        cmd = [os.path.abspath(found or os.path.join(cwd or os.getcwd(), cmd[0]))] + list(cmd[1:])
    if not found or not is_batch(found):
        return cmd
    found = os.path.abspath(found)
    why = refused([found] + list(cmd[1:]))
    if why:
        raise OSError(why)
    shell = os.environ.get("ComSpec") or os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe")
    line = " ".join(['"%s"' % found] + [_quote(a) for a in cmd[1:]])
    # With /s, cmd.exe drops the first and the last quote of what follows /c and runs the rest
    # as it stands.
    return '"%s" /d /s /v:off /c "%s"' % (shell, line)
