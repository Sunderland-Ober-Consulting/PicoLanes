"""`drover run JOB --list`: the full names of a job's units, after its selection, with nothing
run (spec/running.md section 1; the owner, 2026-12-23, "Start each, no Warden").

Each Droverish process the selection may need is started in its turn, below normal priority,
and ended once it has said `listed`. Warden is not asked, so no shared service is started for
it. A plain process is its one unit, named by itself.
"""

import os
import shutil
import tempfile

from . import jobfile, launch, supported
from .drive import drive
from .droverish import not_listed
from .match import matches
from .run import LIST_WALL, Runner, judge_selection


def list_job(path, params=None, only=None, exclude=None, subset=None, say=print):
    """Say each unit the run would run, one full name to a line, a brought one marked. Returns 0,
    or 2 when the job file has mistakes, a process does not list, or the selection fits no unit
    (as a run judges it)."""
    jobdir = tempfile.mkdtemp(prefix="drover-list-")
    try:
        return _list(path, params, only, exclude, subset, say, jobdir)
    finally:
        shutil.rmtree(jobdir, ignore_errors=True)


def _list(path, params, only, exclude, subset, say, jobdir):
    job, problems = jobfile.check(path, params, jobdir=jobdir)
    for p in problems:
        say(str(p))
    if job is None or any(p.level == "error" for p in problems):
        say("drover: the job file has mistakes; nothing was started")
        return 2
    if subset is not None:
        chosen = job.sets.get(subset)
        if chosen is None:
            say(
                "drover: the job file has no set `%s`; its sets: %s. Nothing was started"
                % (subset, ", ".join(sorted(job.sets)) or "none")
            )
            return 2
        only = chosen["only"]
        exclude = chosen["exclude"] + list(exclude or [])
    runner = Runner(job, 1, only, exclude, say=say)
    runner._select_processes()
    code, shown, listed = 0, [], {}
    for p in runner.procs:
        if not p.selected:
            continue
        shown.append(p)
        if p.plain:
            continue
        spec = p.spec
        if not supported.LIST.on(spec.host):
            say("error: process %s %s" % (p.name, supported.LIST.lacking))
            code = 2
            continue
        # As a run starts it: its command, its folder, and the environment merged as Windows
        # matches a name (`drover try --job`).
        env = dict(os.environ)
        for src in (spec.job_env, spec.environment()):
            env = launch.with_env(env, src)
        lines = []
        rep = drive(
            spec.command(),
            cwd=spec.cwd,
            env=env,
            list_only=True,
            list_wall=LIST_WALL,
            below=True,
            on_line=lambda unit, text, lines=lines: lines.append(text),
            whole=False,
        )
        for e in rep.errors:
            say("error: process %s: %s" % (p.name, e))
        if rep.errors:
            # What it said last, as a run says of a unit that failed.
            for text in [t for t in lines if t.strip()][-6:]:
                say("      | %s" % text)
            # Its list may need what a process it follows makes, which --list does not run (the
            # review of 0.29.0, DE-8; the owner, 2026-12-27, "Say it, and hint").
            if spec.after:
                whom = (
                    "every other process"
                    if spec.after == "all"
                    else ", ".join(ref for ref, _ in spec.after)
                )
                say(
                    "note: process %s follows %s, which --list does not run: a list made from"
                    " what that makes cannot be had here" % (p.name, whom)
                )
            code = 2
            continue
        listed[p.name] = rep.units
    # A name in `after` is one of the namespace's units (spec/droverish.md section 3), judged once
    # every process of the namespace has listed; where one was not started or did not list, its
    # names are not known, and nothing is judged.
    spaces = {}
    for p in runner.procs:
        if not p.plain:
            spaces.setdefault(p.space, []).append(p)
    for procs in spaces.values():
        if not all(p.name in listed for p in procs):
            continue
        names = {u["name"] for p in procs for u in listed[p.name]}
        for p in procs:
            wrong = [
                "unit %s: its `after` names `%s`, which no process of its namespace listed"
                % (unit, a)
                for unit, a in not_listed(
                    [(u["name"], u.get("after", [])) for u in listed[p.name]], names
                )
            ]
            for e in wrong:
                say("error: process %s: %s" % (p.name, e))
            if wrong:
                del listed[p.name]
                code = 2
    # A selection that fits nothing, judged as a run judges it (the review of 0.29.0, DV-4).
    keys = [p.name for p in runner.procs if p.plain]
    keys += [
        "%s/%s" % (p.space, u["name"])
        for p in runner.procs
        if p.name in listed
        for u in listed[p.name]
    ]
    dark = [p.space + "/" for p in runner.procs if not p.plain and p.name not in listed]
    errors, warnings = judge_selection(runner.only, runner.exclude, keys, dark)
    for e in errors:
        say("error: " + e)
    for w in warnings:
        say("warning: " + w)
    if errors:
        code = 2
    seen = set()
    for p in shown:
        brought = getattr(p, "brought", False)
        if p.plain:
            say(p.name + ("  (brought)" if brought else ""))
            continue
        for u in listed.get(p.name, []):
            key = "%s/%s" % (p.space, u["name"])
            if key in seen:
                continue  # listed by another process of its namespace too
            seen.add(key)
            if runner._picked(key):
                say(key)
            elif brought and not any(matches(key, x) for x in runner.exclude):
                say(key + "  (brought)")
    return code
