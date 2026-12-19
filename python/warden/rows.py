"""The lanes by number, for drawing only (topics/monitor-api.md section 5). What holds lanes has
the numbers of its lanes, from 1. A key is ("grant", job, k) or ("service", key).
No process is bound to a processor by them, and dispatch never reads them.

Pure: what the dispatcher has is turned into wants, and the wants into numbers.
"""

import itertools


def wants(d):
    """What holds lanes in the dispatcher `d` now: key -> (when it began, its order then, its
    lanes)."""
    want = {}
    for dj in d.jobs.values():
        for o in dj.grants.values():
            want["grant", dj.id, o.k] = (o.t_go, o.seq, o.got)
    for key in d.counting():
        want["service", key] = (float("inf"), 0, d.svc[key][0])
    return want


def assign(rows, want):
    """The numbers for `want`, from those of `rows` (what was numbered before): a grant keeps
    its numbers from its `go` to its end; a new one gets the lowest that are free, the oldest
    grant first. A service has numbers while its lanes count. Returns new rows; `rows` is not
    changed."""
    rows = {key: r for key, r in rows.items() if key in want}
    for key in sorted((key for key in want if key not in rows), key=lambda key: want[key][:2]):
        taken = {r for got in rows.values() for r in got}
        free = (r for r in itertools.count(1) if r not in taken)
        rows[key] = list(itertools.islice(free, want[key][2]))
    return rows
