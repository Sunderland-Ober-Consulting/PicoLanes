"""The lanes by number, for drawing only (topics/monitor-api.md section 5). What holds lanes has
the numbers of its lanes, from 1. A key is ("grant", job, k), ("block", job) or ("service", key).
No process is bound to a processor by them, and dispatch never reads them.

Pure: what the dispatcher has is turned into wants, and the wants into numbers.
"""

import itertools


def wants(d):
    """What holds lanes in the dispatcher `d` now: key -> (when it began, its order then, its
    lanes, the job whose block it is inside or None)."""
    want = {}
    for dj in d.jobs.values():
        if dj.has_block:
            want["block", dj.id] = (0.0, 0, dj.block, None)
        for o in dj.grants.values():
            want["grant", dj.id, o.k] = (o.t_go, o.seq, o.got, dj.id if dj.has_block else None)
    for key in d.counting():
        want["service", key] = (float("inf"), 0, d.svc[key][0], None)
    return want


def assign(rows, want):
    """The numbers for `want`, from those of `rows` (what was numbered before): a grant keeps
    its numbers from its `go` to its end; a new one gets the lowest that are free, the oldest
    grant first. A job of fixed width has its block's numbers while it has the block, and its
    units are numbered within them. A service has numbers while its lanes count. Returns new
    rows; `rows` is not changed."""
    rows = {key: r for key, r in rows.items() if key in want}
    new = sorted(
        (key for key in want if key not in rows),
        key=lambda key: (key[0] != "block", want[key][0], want[key][1]),
    )
    for key in new:
        _, _, n, block = want[key]
        if block is None:
            taken = {
                r
                for k, got in rows.items()
                for r in got
                if not (k[0] == "grant" and ("block", k[1]) in rows)
            }
            free = (r for r in itertools.count(1) if r not in taken)
        else:
            # Inside its job's block; past it only if the block is full, which a service
            # that starts beside its unit can make it.
            taken = {r for k, got in rows.items() for r in got if k[0] != "block" or k[1] != block}
            mine = [r for r in rows.get(("block", block), []) if r not in taken]
            free = itertools.chain(
                mine, (r for r in itertools.count(1) if r not in taken and r not in mine)
            )
        rows[key] = sorted(itertools.islice(free, n))
    return rows
