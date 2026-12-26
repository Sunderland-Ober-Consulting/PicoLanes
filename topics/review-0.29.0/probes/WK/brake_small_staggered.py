"""WK-2 (staggered units, 5 to 15 s): the default brake on machines smaller than 16 processors.

A world of CPU-bound one-lane units, each 10 s, always more waiting. Each 0.25 s: the brake looks at
a fake meter whose busy processors are the running units plus `background`; then, if it is off, units
start up to the budget (the overdraft left out, so that the figure is the brake's alone). Prints the
mean of running units against the budget. Pure: imports warden.brake and lanebase, opens nothing."""

import random
import sys

sys.path.insert(0, r"<checkout>\python")

import lanebase  # noqa: E402
from warden import brake as braking  # noqa: E402


class Meter:
    def __init__(self, processors):
        self.processors = processors
        self.idle = self.run = 0.0

    def advance(self, dt, busy):
        busy = min(busy, self.processors)
        self.run += self.processors * dt
        self.idle += (self.processors - busy) * dt

    def read(self):
        return self.idle, self.run


RNG = random.Random(1)


def world(p, background=0.3, unit=10.0, secs=600.0, dt=0.25):
    braking.PROCESSORS = p
    setting = braking.default()
    budget = lanebase.budget(p)
    meter = Meter(p)
    b = braking.Brake(setting, meter)
    running, t, area, ons = [], 0.0, 0.0, 0
    while t < secs:
        meter.advance(dt, len(running) + background)
        t += dt
        running = [end for end in running if end > t]
        if b.look(t) and b.on:
            ons += 1
        if not b.on:
            while len(running) < budget:
                running.append(t + RNG.uniform(0.5 * unit, 1.5 * unit))
        area += len(running) * dt
    return setting, budget, lanebase.overdraft(p), area / secs, ons


for p in (4, 6, 8, 12, 16):
    setting, budget, over, mean, ons = world(p)
    print(
        "P=%2d brake %s budget %2d overdraft %d: mean running %.2f of %d (%.0f%%), brake on %d times"
        % (p, setting, budget, over, mean, budget, 100 * mean / budget, ons)
    )
