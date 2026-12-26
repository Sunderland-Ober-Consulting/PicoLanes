"""Start Lookout, building it first if its source is newer than what was last built and passed
its tests. `bin\\lookout.cmd` runs this.

The build is a job of PicoLanes (lookout.job.json), run by Drover as any other. What is started is
a copy of the executable, since a program that runs cannot be written over: a Lookout that is
open does not stop the next build."""

import glob
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
PASSED = os.path.join(BUILD, "passed")  # written when a build and its tests have passed
RUN = os.path.join(BUILD, "run")


def newest_source():
    # The release's home too, which the version information names.
    newest = os.path.getmtime(os.path.join(HERE, "..", "python", "lanebase", "__init__.py"))
    for folder, folders, files in os.walk(HERE):
        if folder == HERE:
            folders[:] = [f for f in folders if f not in ("build", "logs", "__pycache__")]
        for name in files:
            newest = max(newest, os.path.getmtime(os.path.join(folder, name)))
    return newest


def pipe_of(args):
    """The Warden that `--pipe NAME` names, read as Lookout itself reads it (window.c), or None."""
    name, i = None, 0
    while i < len(args):
        if args[i] == "--pipe" and i + 1 < len(args):
            i += 1
            name = args[i]
        i += 1
    return name


def build(pipe=None):
    """Build and test, unless what is there is newer than the source. Returns an exit code. The
    job runs under the Warden on `pipe`, if one was named: a trial's Lookout is not built under the
    machine's Warden (the review of 0.21.2, LK-5)."""
    newest = newest_source()
    if os.path.exists(PASSED) and os.path.getmtime(PASSED) >= newest:
        return 0
    code = subprocess.run(
        [sys.executable, "-m", "drover", "run", os.path.join(HERE, "lookout.job.json")],
        env=dict(os.environ, WARDEN_PIPE=pipe) if pipe else None,
    ).returncode
    if code == 0:
        with open(PASSED, "w"):
            pass
        os.utime(PASSED, (newest, newest))  # a source changed while it was built is newer
    return code


def main():
    code = build(pipe_of(sys.argv[1:]))
    if code:
        print("lookout: the build did not pass, so nothing is started", file=sys.stderr)
        return code
    built = os.path.join(BUILD, "lookout.exe")
    os.makedirs(RUN, exist_ok=True)
    copy = os.path.join(RUN, "lookout-%d.exe" % os.stat(built).st_mtime_ns)
    for old in glob.glob(os.path.join(RUN, "lookout-*.exe")):
        if old != copy:
            try:
                os.remove(old)
            except OSError:
                pass  # it runs
    if not os.path.exists(copy):
        shutil.copy2(built, copy)
    subprocess.Popen([copy] + sys.argv[1:], cwd=RUN, close_fds=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
