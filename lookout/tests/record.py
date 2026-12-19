"""Write recorded.jsonl: what a Warden says to a monitor while four small jobs run under it.

    python record.py

It starts a Warden of its own, on a pipe of its own, with four lanes, and needs about 20 s.
The jobs have what the larger views draw: many units, one of which fails; a block of fixed
width; a build that takes lanes as they come; a service whose lanes count. Two seconds in, it
opens a watch and asks for the past as Lookout does (session.c). Its last line is Warden's own
count of the lanes in use over the whole of it, which the tests hold Lookout's to.

**recorded.jsonl has a block, as `--width` gave one before 0.22.** A Warden since gives none, so a
record made anew would leave Lookout's reading of an earlier one's untried.

The paths in the messages are taken out: they are this machine's.
"""

import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.join(HERE, "..", "..", "python")
FOLLOW = os.path.join(PYTHON, "tests", "fixtures", "follow.py")
sys.path.insert(0, PYTHON)
from drover.link import Link  # noqa: E402

UNITS = """
import json, sys, time
def say(o): print("@drover " + json.dumps(o), flush=True)
n, secs, bad = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
say({"units": [{"name": "u%d" % i} for i in range(n)]}); say({"listed": True, "v": "0.1"})
for line in sys.stdin:
    if line.startswith("@drover "):
        name = json.loads(line[8:]).get("run")
        if name:
            time.sleep(secs); say({"done": name, "result": "fail" if name == bad else "pass"})
"""


def job(folder, name, process, *words, **more):
    where = os.path.join(folder, name)
    os.makedirs(where)
    path = os.path.join(where, name + ".job.json")
    with open(path, "w") as f:
        json.dump(
            dict(
                {"project": "toy", "job": name, "version": "0.10", "processes": [process]}, **more
            ),
            f,
        )
    return [sys.executable, "-m", "drover", "run", path] + list(words)


def main():
    pipe = r"\\.\pipe\warden.lookout-record-%d" % os.getpid()
    env = dict(os.environ, WARDEN_PIPE=pipe, PYTHONPATH=PYTHON)
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": env}
    said = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        units = os.path.join(folder, "units.py")
        with open(units, "w") as f:
            f.write(UNITS)
        serve = os.path.join(folder, "serve.py")
        with open(serve, "w") as f:
            f.write("import sys\nsys.stdin.read()\n")
        cache = {
            "name": "cache",
            "run": [sys.executable, serve],
            "version": "1",
            "lanes": 1,
            "busy": "start",
            "hold": 1,
        }
        alpha = job(
            folder,
            "alpha",
            {"name": "p", "run": [sys.executable, units, "14", "0.8", "u5"], "copies": 4},
        )
        beta = job(
            folder,
            "beta",
            {"name": "p", "run": [sys.executable, units, "6", "0.9", ""], "copies": 4},
            "--width",
            "2",
        )
        gamma = job(
            folder,
            "gamma",
            {
                "name": "tool",
                "plain": True,
                "width": [1, 3],
                "follows": True,
                "run": [sys.executable, FOLLOW, "greedy", "4"],
                "uses": ["cache"],
            },
            services=[cache],
        )
        delta = job(
            folder,
            "delta",
            {"name": "p", "run": [sys.executable, units, "5", "0.5", ""], "copies": 2},
        )
        warden = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "warden",
                "--pipe",
                pipe,
                "--budget",
                "4",
                "--temp",
                os.path.join(folder, "wt"),
            ],
            **quiet,
        )
        try:
            link = None
            for _ in range(100):
                link = Link.connect(pipe)
                if link:
                    break
                time.sleep(0.1)
            began = time.time()
            runs = [subprocess.Popen(alpha, **quiet)]
            time.sleep(2)
            link.send({"t": "watch", "v": "0.14", "every": 0.25})

            def later():
                for words, wait in ((gamma, 3), (beta, 4), (delta, 0)):
                    runs.append(subprocess.Popen(words, **quiet))
                    time.sleep(wait)

            thread = threading.Thread(target=later)
            thread.start()
            end = None
            while True:
                if link.conn.poll(0.1):
                    m = json.loads(link.conn.recv_bytes().decode("utf-8"))
                    said.append(m)
                    if m["t"] == "state":
                        at = m["at"]
                        link.send(
                            {
                                "t": "history",
                                "key": "used",
                                "what": "lanes",
                                "from": (math.floor(at / 5) - 119) * 5,
                                "step": 5,
                            }
                        )
                        link.send(
                            {
                                "t": "history",
                                "key": "units1",
                                "what": "units",
                                "from": math.floor(at - 600),
                                "to": at,
                            }
                        )
                    if m.get("key") == "check":
                        break
                elif (
                    end is None
                    and not thread.is_alive()
                    and all(r.poll() is not None for r in runs)
                ):
                    end = time.time() + 2  # and the last batches, and the service's end
                elif end and time.time() > end:
                    link.send(
                        {
                            "t": "history",
                            "key": "check",
                            "what": "lanes",
                            "from": began,
                            "to": end - 1,
                            "step": 0.5,
                        }
                    )
                    end = time.time() + 60
            link.close()
        finally:
            subprocess.run(
                [sys.executable, "-m", "warden", "--pipe", pipe, "--stop"], timeout=60, **quiet
            )
            warden.wait(30)

    def clean(v):
        if isinstance(v, dict):
            return {k: None if k in ("log", "settings", "temp") else clean(x) for k, x in v.items()}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return "a path" if isinstance(v, str) and (":\\" in v or ":/" in v) else v

    with open(os.path.join(HERE, "recorded.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for m in said:
            f.write(json.dumps(clean(m)) + "\n")
    print("%d messages" % len(said))


main()
