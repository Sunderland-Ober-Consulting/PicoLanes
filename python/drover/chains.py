"""The length of each unit's chain, for the order within a job (topics/chain-order.md; the
owner, 2026-12-13).

A unit's chain is its own expected time and the longest chain among what waits for it. A unit
with no expected time is reckoned as the job's typical unit: the middle of the known times, or
0 with none known, which leaves the order listed.

Pure: what Drover knows of the job is handed in, and nothing is kept here.
"""

import statistics


def lengths(times, after, joints=()):
    """{node: seconds}: each node's chain.

    times  {node: its expected seconds, or None if it has none}
    after  {node: the nodes that wait for it}; a node named there and not in `times` counts as
           one with no expected time
    joints nodes of no unit, which take no time: what waits for each of many, through one link
           from each of those
    A cycle, which a checked job file does not have, is cut where it closes."""
    known = [t for t in times.values() if t is not None]
    typical = float(statistics.median(known)) if known else 0.0

    joints = set(joints)

    def own(n):
        if n in joints:
            return 0.0
        t = times.get(n)
        return typical if t is None else float(t)

    out = {}
    nodes = list(times) + [d for ds in after.values() for d in ds if d not in times]
    for start in nodes:
        if start in out:
            continue
        # Depth first without recursion: a job may chain thousands of units.
        on = {start}
        stack = [(start, iter(after.get(start, ())))]
        while stack:
            n, rest = stack[-1]
            for d in rest:
                if d not in out and d not in on:
                    on.add(d)
                    stack.append((d, iter(after.get(d, ()))))
                    break
            else:
                stack.pop()
                on.discard(n)
                out[n] = own(n) + max((out.get(d, 0.0) for d in after.get(n, ())), default=0.0)
    return out
