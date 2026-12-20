"""Stands for the shell that reads `cpu.stat` inside WSL (drover/wslcpu.py), with no WSL.

    python cpustat.py DIR [MODE]

A group's microseconds are what the file of its number in DIR says: the copy itself writes it there.
MODE: `silent` answers nothing, and `goes` ends at the first line.
"""

import os
import sys

folder, mode = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
for line in sys.stdin:
    if mode == "goes":
        break
    if mode == "silent":
        continue
    number, group = line.split()
    try:
        with open(os.path.join(folder, group.rsplit(".", 1)[1])) as f:
            used = f.read().strip()
    except OSError:
        used = ""
    print(number, used or "none", flush=True)
