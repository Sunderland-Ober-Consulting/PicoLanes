"""Two processes, each with a Warden's `Services`, of which one gives its service to the other
(topics/replace-under-jobs.md section 5). Each is started through WMI, as the machine's Warden is.

    handservice.py hold FOLDER      starts the service, writes what it gives, and lets go
    handservice.py take FOLDER      takes it, and stops it when told; or goes without a word

They speak by files in FOLDER, each written under another name and renamed: `given` (what `give`
said, and the holder's pid), `taken` (None, or why not, and the taker's pid), `leave` (the test: the
service's last job is over), `vanish` (the test: the taker is to end at once), `over` (the taker:
what its Services said). Neither stays longer than 60 s.
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from warden.services import Services, clean  # noqa: E402

ROLE, FOLDER = sys.argv[1:3]
KEY, JOB = "m|srv", "J-1"
CODE = "import sys; print('is listening', flush=True); sys.stdin.read(); print('asked', flush=True)"


def there(name):
    return os.path.exists(os.path.join(FOLDER, name))


def write(name, what):
    path = os.path.join(FOLDER, name)
    with open(path + ".new", "w") as f:
        json.dump(what, f)
    os.replace(path + ".new", path)


def read(name):
    with open(os.path.join(FOLDER, name)) as f:
        return json.load(f)


def until(test, services=None):
    end = time.monotonic() + 60
    while not test():
        if time.monotonic() > end:
            os._exit(1)
        if services is not None:
            services.tick(time.monotonic())
        time.sleep(0.02)


said = []
services = Services(os.path.join(FOLDER, "services"), said.append)
if ROLE == "hold":
    decl = clean(
        {
            "name": "srv",
            "scope": "machine",
            "run": [sys.executable, "-c", CODE],
            "ready": {"line": "is listening"},
        }
    )
    until(lambda: services.want(KEY, decl, JOB, time.monotonic())[0] == "ready", services)
    write("given", [services.give(time.monotonic()), os.getpid()])
    until(lambda: there("taken"))
    services.let_go()
else:
    until(lambda: there("given"))
    given, pid = read("given")
    write("taken", [services.take(given, pid, time.monotonic()), os.getpid()])
    until(lambda: there("leave") or there("vanish"), services)
    if there("vanish"):
        os._exit(0)
    services.leave(JOB, time.monotonic())
    until(lambda: not services.by_key, services)
    write("over", said)
