"""A test program for how Drover learns that a process has ended (the review of 0.17.2: RU6,
RU7, FA-3). The last argument is a file the child it leaves writes its process id to."""

import json
import os
import subprocess
import sys
import time

SLEEPER = "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)"


def say(obj):
    sys.stdout.write("@drover " + json.dumps(obj) + "\n")
    sys.stdout.flush()


def leave(pidfile, **kw):
    """Start a child that sleeps for a minute, and wait until it has said its id."""
    subprocess.Popen([sys.executable, "-c", SLEEPER, pidfile], **kw)
    end = time.time() + 20
    while not (os.path.exists(pidfile) and os.path.getsize(pidfile)) and time.time() < end:
        time.sleep(0.05)


def main():
    mode = sys.argv[1]
    if mode == "leave":
        # Exits at once, and leaves a child that holds its standard output.
        leave(sys.argv[2])
        return 0
    if mode == "quiet":
        # Closes its standard output, works on, and passes.
        sys.stdout.flush()
        sys.stdout.close()
        os.close(1)
        time.sleep(float(sys.argv[2]))
        return 0
    if mode == "later":
        # The unit `a` follows `b`, which comes in a later line of the list.
        say({"units": [{"name": "a", "after": ["b"]}]})
        time.sleep(0.5)
        say({"units": [{"name": "b"}]})
        say({"listed": True, "v": "0.1"})
    elif mode == "three":
        # Every unit passes, and the process exits with code 3 when its input closes (RU8).
        say({"units": [{"name": "a"}]})
        say({"listed": True, "v": "0.1"})
    elif mode == "orphan":
        # The unit leaves a grandchild whose parent has gone, and hangs past its wall limit.
        say({"units": [{"name": "o", "wall": 1}]})
        say({"listed": True, "v": "0.1"})
    for line in sys.stdin:
        msg = json.loads(line[len("@drover ") :]) if line.startswith("@drover ") else {}
        name = msg.get("run")
        if not name:
            continue
        if mode == "orphan":
            # The middle process starts the sleeper and leaves at once.
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import subprocess, sys; subprocess.Popen([sys.executable, '-c', %r, "
                    "sys.argv[1]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, "
                    "stdin=subprocess.DEVNULL)" % SLEEPER,
                    sys.argv[2],
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
            )
            end = time.time() + 20
            while (
                not (os.path.exists(sys.argv[2]) and os.path.getsize(sys.argv[2]))
                and time.time() < end
            ):
                time.sleep(0.05)
            time.sleep(60)
        say({"done": name, "result": "pass"})
    return 3 if mode == "three" else 0


if __name__ == "__main__":
    sys.exit(main())
