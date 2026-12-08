"""Busywork for one lane (topics/system-load.md): spins one processor from the line `spin` on
its standard input to the line `rest`, and leaves when its standard input ends, which is also
when Warden goes. Warden starts it; it is of no use by itself."""

import os
import sys
import threading

SPIN = threading.Event()


def listen():
    for line in sys.stdin:
        word = line.strip()
        if word == "spin":
            SPIN.set()
        elif word == "rest":
            SPIN.clear()
    os._exit(0)


def main():
    sys.setswitchinterval(0.001)     # the word `rest` is read within a millisecond or so
    threading.Thread(target=listen, daemon=True).start()
    while True:
        SPIN.wait()
        while SPIN.is_set():
            pass


if __name__ == "__main__":
    main()
