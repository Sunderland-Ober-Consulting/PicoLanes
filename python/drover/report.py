"""What a run says at its end: the content of result.json, the closing lines and the exit code.

Each is a function of an `Outcome`, which `Runner._report` makes once every unit is final, and
each only reads it (the review of 0.29.0, the factoring plan's step 6). The contract of
result.json and of the exit codes is spec/running.md, sections 2 and 4.
"""

from . import tries
from .process import RESULTS

NO_WARDEN = 3  # the exit code of a job that lost its Warden
WAITED = 4  # the exit code of a job that was ended at its wait limit
STOPPED = 5  # the exit code of a job that was stopped on request (`stop`)
VERDICTS = {
    0: "PASS",
    1: "FAIL",
    2: "BROKEN: the job did not run as its file says",
    NO_WARDEN: "BROKEN: Warden was lost, and the job with it",
    WAITED: "WAITED: the job was ended at its wait limit",
    # Whatever the units that ran did: a job stopped on request did not run as its file says, and
    # is never a pass (the owner, 2026-12-13: "Exit code 5, its own").
    STOPPED: "STOPPED: the job was stopped on request",
}


class Outcome:
    """How a run ended. `units` is every unit, in the job file's order and then as listed;
    `stopped` why the job was stopped, or None; `ended` the exit code of one that was ended from
    outside (`ended_code`), or None; `errors` and `warnings` the run's own lists."""

    def __init__(
        self, job, width, repeat, units, procs, errors, warnings, wall, cpu, stopped, ended
    ):
        self.job, self.width, self.repeat, self.units = job, width, repeat, units
        self.errors, self.warnings, self.wall, self.cpu = errors, warnings, wall, cpu
        self.stopped, self.ended = stopped, ended
        self.counts = {
            r: sum(1 for u in units if u.state == "done" and u.result == r) for r in RESULTS
        }
        self.not_run = [u for u in units if u.result is None and u.selected]
        # The processes that speak Droverish and were not started.
        self.whole = [p for p in procs if p.state == "blocked" and not p.plain and p.selected]

    @property
    def empty(self):
        """Nothing was run, and nothing says why."""
        return not (
            sum(self.counts.values())
            or self.not_run
            or self.whole
            or self.errors
            or self.stopped
            or self.ended
        )


def ended_code(lost, waited, stops):
    """The exit code of a job that was ended from outside: its Warden lost, its wait limit
    reached, or a stop asked for, the first of them that is so. None if none is."""
    return NO_WARDEN if lost else WAITED if waited else STOPPED if stops else None


def exit_code(o):
    if o.ended is not None:
        return o.ended
    if o.errors or o.stopped:
        return 2
    return 1 if o.counts["fail"] or o.counts["error"] or o.not_run or o.whole else 0


def record(o):
    """The content of result.json."""
    return {
        "project": o.job.project,
        "job": o.job.job,
        "params": o.job.params,
        "width": o.width,
        "wall": round(o.wall, 3),
        "cpu": None if o.cpu is None else round(o.cpu, 3),
        "stopped": o.stopped,
        "counts": o.counts,
        "errors": o.errors,
        "warnings": o.warnings,
        "not_started": [{"process": p.name, "why": p.why} for p in o.whole],
        "units": [_unit(u) for u in o.units],
    }


def _unit(u):
    return {
        "name": u.key,
        "result": u.result,
        "why": u.why,
        "wall": round(u.total_wall, 3),
        "tries": u.tries,
        # Under --repeat: its tries both passed and failed. Else: it passed on a later try.
        "flaky": u.flaky and (bool(u.repeat) or u.result == "pass"),
        "repeat": u.counts,
        "cpu": u.cpu,
        "peak_process": u.peaks[0] if u.peaks else None,
        "peak_tree": u.peaks[1] if u.peaks else None,
        "msg": u.msg,
        "at": u.at,
        "cases": u.cases,
        "left": u.left,
        "artefacts": u.artefacts,
        "follows": None,
        "build": None,
        **(u.js.record() if u.js else {}),
        "out": u.out[-tries.OUT_KEPT :] if u.result in tries.FAILED else "",
        "first_out": u.first_out,
    }


def summary(o, path):
    """The lines a run ends with, its verdict the last. `path` is where result.json is."""
    out = ["warning: %s" % w for w in o.warnings]
    out += ["error: %s" % e for e in o.errors]
    reasons = {}
    for u in o.not_run:
        reasons.setdefault(u.why, []).append(u.key)
    for why, keys in reasons.items():
        more = ", ..." if len(keys) > 4 else ""
        out.append("not run: %d (%s): %s%s" % (len(keys), why, ", ".join(keys[:4]), more))
    out += ["not started: process %s (%s)" % (p.name, p.why) for p in o.whole]
    flaky = [u.key for u in o.units if u.flaky and u.result == "pass" and not u.repeat]
    if flaky:
        out.append("flaky (passed on a later try): %s" % ", ".join(flaky))
    if o.repeat:
        out += _repeats(o)
    out.append(
        "%d units: %d pass, %d fail, %d error, %d skip, %d not run; %.1f s wall, width %d"
        % (
            len(o.units),
            o.counts["pass"],
            o.counts["fail"],
            o.counts["error"],
            o.counts["skip"],
            len(o.not_run),
            o.wall,
            o.width,
        )
    )
    out.append("result: %s" % path)
    if o.stopped:
        out.append("drover: %s" % o.stopped)
    out.append(VERDICTS[exit_code(o)])
    return out


def _repeats(o):
    units = [u for u in o.units if u.counts]
    out = [
        "repeat: %s failed %d of %d" % (u.key, tries.failed(u), u.repeat)
        for u in units
        if tries.failed(u)
    ]
    out += [
        "repeat: %s ran %d of %d" % (u.key, tries.ran(u), u.repeat)
        for u in units
        if tries.ran(u) < u.repeat
    ]
    return out or ["repeat: %d tries each, no failures" % o.repeat]
