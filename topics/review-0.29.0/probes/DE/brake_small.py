"""DE probe: the default brake (at P-2, below P-3, 2 s) beside the default budget (3/4 of P) and
overdraft, on machines of 4, 8, 12 and 16 logical processors. One job of CPU-bound units of 1 lane
and 5 s each, with a steady desktop load outside PicoLanes. Pure: warden.dispatch and warden.brake
with a made-up meter; no pipe, no process, no file. Run: python -I brake_small.py"""

import sys

sys.path.insert(0, r"<checkout>\python")

import lanebase  # noqa: E402
from warden import brake as braking  # noqa: E402
from warden.dispatch import Settings, Warden  # noqa: E402


class FakeMeter:
    def __init__(self, p):
        self.processors = p
        self.idle = 0.0
        self.run = 0.0

    def read(self):
        return self.idle, self.run


def trial(p, desktop, seconds=300.0, unit=5.0, use_brake=True, units=10000):
    budget = lanebase.budget(p)
    s = Settings(budget=budget)
    s.overdraft = min(lanebase.overdraft(p), max(0, p - budget))
    d = Warden(s)
    setting = {"at": p - 2, "below": p - 3, "after": 2.0} if p >= 4 else None
    meter = FakeMeter(p)
    b = braking.Brake(setting if use_brake else None, meter)
    d.hello("J", 0.0)
    offered = 0
    running = {}  # k -> end
    done_n = 0
    on_time = 0.0
    dt = 0.25
    now = 0.0
    lane_secs = 0.0
    while now < seconds:
        # top up the offers: keep 2*budget on offer
        while offered < units and len(d.jobs["J"].offers) < 2 * budget:
            d.offer("J", now, "u%d" % offered, w=1, expect=unit)
            offered += 1
        for k, end in list(running.items()):
            if end <= now:
                d.done("J", k, now)
                del running[k]
                done_n += 1
        b.look(now)
        d.braked = b.on
        d.dispatch(now)
        for k, o in d.jobs["J"].grants.items():
            if k not in running:
                running[k] = now + unit
        busy = min(p, len(running) + desktop)
        meter.run += p * dt
        meter.idle += (p - busy) * dt
        if b.on:
            on_time += dt
        lane_secs += len(running) * dt
        now += dt
    return done_n, on_time, lane_secs / seconds, budget, s.overdraft, setting


for p in (4, 8, 12, 16):
    for desktop in (0.0, 0.5, 1.0, 1.5):
        n0, _, l0, budget, od, setting = trial(p, desktop, use_brake=False)
        n1, on, l1, _, _, _ = trial(p, desktop, use_brake=True)
        print(
            "P=%2d budget=%2d overdraft=%d brake=%s desktop=%.1f: units in 300 s %4d without the "
            "brake, %4d with it (%3.0f%%); brake on %3.0f s; mean lanes in use %.1f vs %.1f"
            % (p, budget, od, setting and (setting["at"], setting["below"]), desktop, n0, n1,
               100.0 * n1 / max(1, n0), on, l0, l1)
        )
