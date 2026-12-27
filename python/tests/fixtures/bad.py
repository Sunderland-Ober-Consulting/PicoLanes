"""Processes that break Droverish, each in one way. Usage: bad.py MODE"""

import json
import os
import sys
import time


def say(obj):
    sys.stdout.write("@drover " + json.dumps(obj) + "\n")
    sys.stdout.flush()


def listed(*names):
    say({"units": [{"name": n} for n in names]})
    say({"listed": True, "v": "0.1"})


def runs():
    for line in sys.stdin:
        if line.startswith("@drover "):
            yield json.loads(line[8:])["run"]


mode = sys.argv[1]
if mode == "exit-early":
    say({"units": [{"name": "a"}]})
    sys.exit(3)
elif mode == "not-json":
    sys.stdout.write("@drover {oops\n")
    listed("a")
    for n in runs():
        say({"done": n, "result": "pass"})
elif mode == "twice":
    listed("a", "a")
    for n in runs():
        say({"done": n, "result": "pass"})
elif mode == "wrong-name":
    listed("a")
    for n in runs():
        say({"done": "zzz", "result": "pass"})
        say({"done": n, "result": "pass"})
elif mode == "bad-result":
    listed("a")
    for n in runs():
        say({"done": n, "result": "ok"})
elif mode == "hang":
    listed("a", "b")
    for _ in runs():
        time.sleep(60)
elif mode == "dies":
    listed("a", "b")
    for _ in runs():
        sys.exit(7)
elif mode == "leaves":
    # Allowed: it exits by itself, with code 0, after a `done`.
    listed("a", "b", "c")
    for n in runs():
        say({"done": n, "result": "pass"})
        sys.exit(0)
elif mode == "flushes":
    # Allowed too, and slow: it closes its standard input, says `done`, and has work to do before
    # it exits. Arguments: the seconds it takes, the first copy's exit code, a folder it writes to.
    secs, code, out = float(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    listed("a", "b", "c")
    for n in runs():
        first = not os.listdir(out)
        open(os.path.join(out, n + " began"), "w").close()
        os.close(0)
        say({"done": n, "result": "pass"})
        time.sleep(secs)
        open(os.path.join(out, n + " flushed"), "w").close()
        os._exit(code if first else 0)
elif mode == "obeys":
    # It breaks nothing: each unit passes, and it exits once its standard input closes.
    listed("a", "b")
    for n in runs():
        say({"done": n, "result": "pass"})
elif mode == "quits":
    # The first copies exit by themselves once they have listed and a unit's folder is being made
    # for them, before the unit is named to them. Arguments: how many do, a folder in which each
    # leaves a file with its process's number; FOLDER.making-TIMES-N says that the folder is being
    # made, N copies having started.
    times, out = int(sys.argv[2]), sys.argv[3]
    n = len(os.listdir(out)) + 1
    with open(os.path.join(out, str(n)), "w") as f:
        f.write(str(os.getpid()))
    listed("a")
    if n <= times:
        end = time.time() + 30
        while time.time() < end and not os.path.exists("%s.making-%d-%d" % (out, times, n)):
            time.sleep(0.02)
        sys.exit(0)
    for name in runs():
        say({"done": name, "result": "pass"})
elif mode == "starts":
    # Each copy does what its word says, the last word standing for those after it. Arguments: a
    # folder in which each copy leaves a file, the words. `good` runs its units, the first one
    # until a second copy has started and SECS more; `once` runs one and exits; `early` exits
    # before `listed`; `mute` prints nothing.
    out, secs, words = sys.argv[2], float(sys.argv[3]), sys.argv[4:]
    n = len(os.listdir(out)) + 1
    open(os.path.join(out, str(n)), "w").close()
    word = words[min(n, len(words)) - 1]
    if word == "early":
        sys.exit(3)
    if word == "mute":
        time.sleep(60)
    listed("a", "b", "c")
    for name in runs():
        end = time.time() + 20
        while word == "good" and len(os.listdir(out)) < 2 and time.time() < end:
            time.sleep(0.02)
        if word == "good" and name == "a":
            time.sleep(secs)
        say({"done": name, "result": "pass"})
        if word == "once":
            sys.exit(0)
elif mode == "shares":
    # One of two processes that share a namespace. Arguments: a folder, its name, what it does,
    # the file it waits for before it lists (- for none), the units. It leaves a file of its name
    # once it has listed. `meets`: a unit ends once two have begun, so each process runs one;
    # `holds`: each ends once `gone` is there; `serves`: each ends at once; any other word: before
    # `listed`, it waits for that file (- for none), leaves the file `gone` and exits. A unit leaves
    # a file with its process and folder.
    out, me, does, first, names = sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6:]

    def until(ready):
        end = time.time() + 20
        while not ready() and time.time() < end:
            time.sleep(0.02)

    def there(name):
        until(lambda: os.path.exists(os.path.join(out, name)))
        time.sleep(1)  # what it stands for is taken in by then

    def leave(name, text=""):
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(text)

    if first != "-":
        there(first)
    say({"units": [{"name": n} for n in names]})
    if does not in ("meets", "holds", "serves"):
        leave(me)
        if does != "-":
            there(does)
        leave("gone")
        sys.exit(3)
    say({"listed": True, "v": "0.1"})
    leave(me)
    for line in sys.stdin:
        if line.startswith("@drover "):
            msg = json.loads(line[8:])
            leave("ran " + msg["run"], json.dumps([me, msg["temp"]]))
            if does == "meets":
                until(lambda: sum(n.startswith("ran ") for n in os.listdir(out)) >= 2)
            if does == "holds":
                there("gone")
            say({"done": msg["run"], "result": "pass"})
elif mode == "stays":
    listed("a")
    for n in runs():
        say({"done": n, "result": "pass"})
    time.sleep(60)
elif mode == "midline":
    listed("a")
    for n in runs():
        sys.stdout.write("partial")
        say({"done": n, "result": "pass"})
        say({"done": n, "result": "pass"})
elif mode == "bad-case":
    listed("a")
    for n in runs():
        say({"done": n, "result": "pass", "cases": [{"name": "c"}]})
elif mode == "exits-after-close":
    # Its unit passes, and it exits with code 3 once its standard input closes, as a leak
    # checker may at shutdown: a run makes that an error (droverish.md section 4).
    listed("a")
    for n in runs():
        say({"done": n, "result": "pass"})
    sys.exit(3)
elif mode == "timing":
    # Of two slots, unit t is `timing`, to run with nothing beside it; a unit that ran beside
    # it fails, and so does t. b and c may run side by side.
    import threading

    say({"units": [{"name": "t", "priority": "timing"}, {"name": "b"}, {"name": "c"}], "slots": 2})
    say({"listed": True, "v": "0.1"})
    lock, flying, met, threads = threading.Lock(), set(), set(), []

    def work(n):
        time.sleep(0.3)
        with lock:
            flying.discard(n)
            ok = n not in met
            say({"done": n, "result": "pass" if ok else "fail", "msg": None if ok else "beside t"})

    for n in runs():
        with lock:
            if flying and "t" in flying | {n}:
                met.update(flying | {n})
            flying.add(n)
        threads.append(threading.Thread(target=work, args=(n,)))
        threads[-1].start()
    for t in threads:
        t.join()
elif mode == "order":
    # Unit b passes only if a ran first: an order dependence the checker should expose.
    listed("a", "b")
    seen = []
    for n in runs():
        ok = n == "a" or "a" in seen
        seen.append(n)
        say({"done": n, "result": "pass" if ok else "fail", "msg": None if ok else "a did not run"})
