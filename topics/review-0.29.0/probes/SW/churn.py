"""Which functions of a file changed in each commit of a range (read only, by `git show`).

Usage: python -I churn.py REPO RANGE PATH
For each commit in RANGE that touches PATH, compares each function's source (methods as
Class.name) with the parent's, and counts the commits that changed it.
"""
import ast
import collections
import subprocess
import sys

repo, rng, path = sys.argv[1:]


def git(*a):
    return subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def funcs(src):
    out = {}
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return out
    lines = src.splitlines()
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            out[n.name] = "\n".join(lines[n.lineno - 1:n.end_lineno])
        elif isinstance(n, ast.ClassDef):
            for m in n.body:
                if isinstance(m, ast.FunctionDef):
                    out[n.name + "." + m.name] = "\n".join(lines[m.lineno - 1:m.end_lineno])
    return out


commits = git("log", "--format=%h", rng, "--", path).split()
count = collections.Counter()
for c in commits:
    new = funcs(git("show", "%s:%s" % (c, path)))
    old = funcs(git("show", "%s~1:%s" % (c, path)))
    for k, v in new.items():
        if old.get(k) != v:
            count[k] += 1
print(f"{len(commits)} commits touch {path} in {rng}")
for k, v in count.most_common(30):
    print(f"  {v:3} {k}")
