"""How a command from a job file is found and started on Windows: a process's by Drover, a
service's by Warden (or by Drover, run alone), so that a batch file is quoted the same way for
both. Once `drover/launch.py`, which still names it.

The checker and the runner find a command the same way, by `find`: through `PATHEXT`, as a shell
would. So `npx` is `npx.cmd`. CreateProcess does not look for a batch file, and what it does when
handed one is not documented, so a batch file is started through `cmd.exe /d /s /v:off /c` with
the quoting done here. An argument that cmd.exe would read as its own inside quotes cannot be
passed safely and is refused: by the checker first, and by `args` if it comes later.
"""

import os
import shutil
import stat
import string
import subprocess

BATCH = (".cmd", ".bat")

# Arguments made of these alone go unquoted. `=`, `,` and `;` are left out: a batch file splits
# its arguments at them.
_PLAIN = frozenset(string.ascii_letters + string.digits + "_-./\\:+@~#")

# What no quoting keeps from cmd.exe.
_REFUSED = (
    ("%", "a `%`, which cmd.exe expands even inside quotes"),
    ('"', "a `\"`, which ends cmd.exe's quoting"),
    ("\n", "a line break"),
    ("\r", "a line break"),
)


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
    found = shutil.which(cmd, path=path)
    if not found and os.name == "nt":
        # Off Windows a bare name is not looked for in the process's folder as it is started,
        # so that one found there alone would pass the checker and fail to start (the review of
        # 0.29.0, LX-13).
        found = shutil.which(cmd, path=cwd)
    return found


def with_env(base, changes):
    """`base`, a copy, with `changes` applied: a value of None removes the variable. On Windows
    a name is matched without regard to case, as Windows matches it, so that `Path` is `PATH`
    and not a second variable beside it."""
    out = dict(base)
    for k, v in changes.items():
        if os.name == "nt":
            for old in [o for o in out if o.upper() == k.upper()]:
                del out[old]
        else:
            out.pop(k, None)
        if v is not None:
            out[k] = v
    return out


# The Python install manager's aliases, which start the interpreter in a job object of its own
# that lets every child break away from Drover's (topics/llvm-cache.md section 8h).
_PYTHONS = ("python.exe", "python3.exe", "pythonw.exe")
_resolved = {}


def _alias(path):
    """Whether `path` is an app execution alias, as WindowsApps holds."""
    try:
        tag = os.stat(path, follow_symlinks=False).st_reparse_tag
    except (OSError, AttributeError):
        return False
    return tag == getattr(stat, "IO_REPARSE_TAG_APPEXECLINK", 0x8000001B)


def interpreter(path, env=None):
    """The interpreter that the install manager's alias `path` starts, asked once for each run;
    or `path` itself if it is no such alias, or cannot say. Started directly, it is in Drover's
    job object and so are its children."""
    if os.path.basename(path).lower() not in _PYTHONS or not _alias(path):
        return path
    key = _key(path, env)
    if key not in _resolved:
        try:
            got = subprocess.run(
                [path, "-c", "import sys; print(sys.executable)"],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=60,
            )
            found = (
                got.stdout.strip().splitlines()[-1]
                if got.returncode == 0 and got.stdout.strip()
                else ""
            )
        except (OSError, subprocess.SubprocessError):
            found = ""
        _resolved[key] = found if found and os.path.isfile(found) and not _alias(found) else path
    return _resolved[key]


def asks(cmd, cwd=None, env=None):
    """Whether `args` would ask an alias for its interpreter now, which takes a process's start
    and up to 60 s: one that it has not asked yet. Warden's loop has that done beside it."""
    if os.name != "nt" or not cmd:
        return False
    path = next((v for k, v in (env or {}).items() if k.upper() == "PATH"), None)
    found = find(cmd[0], cwd or os.getcwd(), path)
    if not found or os.path.basename(found).lower() not in _PYTHONS or not _alias(found):
        return False
    return _key(os.path.abspath(found), env) not in _resolved


def _key(path, env):
    """What an alias's answer goes by: which one it is, and the variable that chooses for it."""
    return path.lower(), (env or {}).get("PYTHON_MANAGER_DEFAULT")


def python_first(env):
    """`env`, with the interpreter's folder put first on its PATH where the first `python`
    there is one of the install manager's aliases; else `env` itself. A batch file's `python`
    is found by cmd.exe and not by `args`, and the alias would let what it starts leave Drover's
    job object (the review of 0.17.2, RU5; the owner's "A"). Windows only."""
    if os.name != "nt":
        return env
    path = next((v for k, v in env.items() if k.upper() == "PATH"), None)
    if not path:
        return env
    found = shutil.which("python", path=path)
    if not found or not _alias(found):
        return env
    found = os.path.abspath(found)
    real = interpreter(found, env)
    if real == found:
        return env
    return with_env(env, {"PATH": os.path.dirname(real) + os.pathsep + path})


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
    bare = not any(s in cmd[0] for s in (os.sep, "/", "\\"))
    if bare and found and not is_batch(found):
        # As a shell finds it, through the job's PATH (spec/job-file.md section 2), and not first
        # in Drover's own folder, which CreateProcess looks into before the PATH: a bare `python`
        # was always Drover's interpreter. One of the install manager's aliases is resolved to
        # the interpreter it would start (the review of 0.17.2, RU4 and RU5).
        return [interpreter(os.path.abspath(found), env)] + list(cmd[1:])
    if not os.path.isabs(cmd[0]) and not bare:
        # A program named with a folder is the process's own, in its `cwd`, as the checker found
        # it. CreateProcess would look in Drover's folder instead, and run another checkout's
        # `build\tests.exe` there (found by the review of 0.17.2). Not found, it is still that
        # place, and fails to start.
        cmd = [os.path.abspath(found or os.path.join(cwd or os.getcwd(), cmd[0]))] + list(cmd[1:])
    if not found or not is_batch(found):
        if cmd and os.path.isabs(cmd[0]):
            # The alias named by its full path is started as its interpreter too (the owner,
            # 2026-12-20: "Both: resolve and recapture").
            cmd = [interpreter(cmd[0], env)] + list(cmd[1:])
        return cmd
    found = os.path.abspath(found)
    why = refused([found] + list(cmd[1:]))
    if why:
        raise OSError(why)
    shell = os.environ.get("ComSpec") or os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe"
    )
    line = " ".join(['"%s"' % found] + [_quote(a) for a in cmd[1:]])
    # With /s, cmd.exe drops the first and the last quote of what follows /c and runs the rest
    # as it stands.
    return '"%s" /d /s /v:off /c "%s"' % (shell, line)
