"""What a unit's tries come to: whether it runs again, and what its result is once it does not.

Each function takes a unit (`run.Unit`) and reads or sets what it keeps of its tries, and nothing
else: no clock, no lanes, no line said. `Runner._finish` calls them as a try ends (the review of
0.29.0, the factoring plan's step 6). That two copies died with a unit in flight is not judged
here: it is about its copies, and stays with them.
"""

FAILED = ("fail", "error")
RANK = {"pass": 0, "skip": 1, "fail": 2, "error": 3}  # under --repeat, the worst try is the result
OUT_KEPT = 4000  # characters of the end of a try's output that the record keeps


def count(u, result, msg, at):
    """Under --repeat, a try that ran has ended: counted by its result, its output kept if it is
    the first that failed, and it is the worst so far unless a worse one came before."""
    if result not in RANK:
        return
    u.counts[result] += 1
    if result in FAILED and not u.first_out:
        u.first_out = u.out[-OUT_KEPT:]
    if u.worst is None or RANK[result] >= RANK[u.worst[0]]:
        u.worst = (result, msg, at, u.out)


def again(u, result, ran, stopping):
    """Whether the unit runs again after an attempt that ended in `result`. `ran`: the attempt
    was a try, and not a unit made final with none; `stopping`: a stop was asked for, which
    starts nothing more, a later try neither."""
    if stopping:
        return False
    if u.repeat:
        # Every try counts as it comes, a failed one as a passed one.
        return ran and u.tries < u.repeat
    return result in FAILED and u.limit is None and u.tries <= u.spec.retry


def settle(u):
    """The unit has had its last try. Under --repeat its result is its worst try's, with that
    try's word and output; one whose last try came before its Nth, by a stop, is cut short."""
    if not u.repeat or u.worst is None:
        return
    if u.tries < u.repeat:
        cut_short(u)
        return
    u.result, u.msg, u.at, u.out = u.worst
    u.flaky = _mixed(u)


def failed_once(u):
    """Without --repeat, a try failed and the unit is to run again: what it came to is kept, for
    a unit that is cut short before its next try has ended (`cut_short`)."""
    u.worst = (u.result, u.msg, u.at, u.out)


def cut_short(u):
    """A unit that ends before its tries are done has its worst try's result if one failed, with
    that try's word and output. Else it has none under --repeat: one pass of N is no pass (the
    review of 0.29.0, DV-2)."""
    if u.worst is not None and u.worst[0] in FAILED:
        u.result, u.msg, u.at, u.out = u.worst
    elif u.repeat:
        u.result = u.msg = u.at = None
    if u.repeat:
        u.flaky = _mixed(u)


def _mixed(u):
    """Under --repeat, whether its tries both passed and failed."""
    return u.counts["pass"] > 0 and failed(u) > 0


def failed(u):
    """Under --repeat, how many of its tries failed."""
    return u.counts["fail"] + u.counts["error"]


def ran(u):
    """Under --repeat, how many of its tries ended."""
    return sum(n for k, n in u.counts.items() if k != "of")
