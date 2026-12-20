"""A process inside WSL whose units say the weight of the cgroup they run in
(`test_drover.Groups`). Only the standard library, and what Drover gives a process."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from drover.process import serve  # noqa: E402


def work(name, unit):
    with open("/proc/self/cgroup") as f:
        group = "/sys/fs/cgroup" + f.readline().strip().split(":", 2)[2]
    with open(group + "/cpu.weight") as f:
        print("%s weighs %s" % (name, f.read().strip()), flush=True)


serve(
    [
        {"name": "a"},
        {"name": "quick", "priority": "timing", "after": ["a"]},
        {"name": "b", "w": 2, "after": ["quick"]},
    ],
    work,
)
