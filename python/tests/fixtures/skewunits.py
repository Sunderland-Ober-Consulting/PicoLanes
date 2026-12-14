"""Three units over Droverish, by the Drover on PYTHONPATH: the process of skew.py's job."""

import time

from drover.process import serve


def work(name, unit):
    time.sleep(0.2)


serve(["a", "b", "c"], work)
