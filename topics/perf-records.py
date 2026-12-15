"""What load did to vitest-project's perf, by the records its kit keeps (topics/backstop.md section 1).

    python topics/perf-records.py [FROM [TO]] [--folder <project>\\.perf-kit\\records]

It only reads. FROM and TO are the beginnings of file names, such as 2026-12-11: the runs from
the first on and before the second. `ext` is the kit's figure for the processors that anything
but the measured run kept busy. For each step of it: the rate, of the arm's best run; and how far
the ratio of two arms of one round, by which the kit judges, is from its file's median.
"""

import argparse
import glob
import json
import math
import os
import statistics as st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("span", nargs="*")
    ap.add_argument("--folder", default=r"<project>\.perf-kit\records")
    a = ap.parse_args()
    lo, hi = (a.span + ["", ""])[:2]
    rates, errors, files = {}, {}, 0

    def step(ext):
        return min(12, int(ext // 2) * 2)

    for path in sorted(glob.glob(os.path.join(a.folder, "*.jsonl"))):
        name = os.path.basename(path)
        if name < lo or (hi and name >= hi):
            continue
        rounds = {}
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                r = o.get("result") if o.get("kind") == "run" else None
                if r and r.get("lcMain") and r.get("lw"):
                    rounds.setdefault(o["attempt"], {})[o["arm"]] = (
                        r["ticks"] / r["lcMain"],
                        max(0.0, (r["busy"] - r["own"]) / r["lw"]),
                    )
        if len(rounds) < 4:
            continue
        files += 1
        arms = sorted(set.intersection(*(set(r) for r in rounds.values())))
        for arm in arms:
            best = max(r[arm][0] for r in rounds.values())
            for r in rounds.values():
                rates.setdefault(step(r[arm][1]), []).append(r[arm][0] / best)
        for arm in arms[1:]:
            ratio = {n: math.log(r[arm][0] / r[arms[0]][0]) for n, r in rounds.items()}
            middle = st.median(ratio.values())
            for n, v in ratio.items():
                ext = (rounds[n][arm][1] + rounds[n][arms[0]][1]) / 2
                errors.setdefault(step(ext), []).append(abs(v - middle))
    print("%d files" % files)
    for k in sorted(rates):
        e = sorted(errors.get(k, []))
        print(
            "ext %2d%s  %5d runs  rate %3.0f%%   ratio's error: median %s, 90th percentile %s"
            % (
                k,
                "+  " if k == 12 else "-%-2d" % (k + 2),
                len(rates[k]),
                100 * st.median(rates[k]),
                *(
                    ("%.1f%%" % (100 * v) for v in (st.median(e), e[int(0.9 * len(e))]))
                    if e
                    else "--"
                ),
            )
        )


if __name__ == "__main__":
    main()
