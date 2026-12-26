"""Shape of test modules: classes, tests per class, sizes, and some markers of practice.

Usage: python -I tests.py FILE...
"""
import ast
import re
import sys

for path in sys.argv[1:]:
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    tests = 0
    rows = []
    for c in classes:
        ts = [m for m in c.body if isinstance(m, ast.FunctionDef) and m.name.startswith("test")]
        helpers = [m for m in c.body if isinstance(m, ast.FunctionDef) and not m.name.startswith("test")]
        tests += len(ts)
        bases = ",".join(ast.unparse(b) for b in c.bases)
        rows.append((c.end_lineno - c.lineno + 1, c.name, len(ts), len(helpers), bases))
    print(f"{path}: {len(src.splitlines())} lines, {len(classes)} classes, {tests} tests, {len(funcs)} module functions")
    for k, pat in {
        "time.sleep(": r"time\.sleep\(",
        "__new__": r"__new__\(",
        "mock.patch": r"mock\.patch",
        "skipUnless/If": r"skip(Unless|If)\(",
        "deadline/until loops": r"while .*(monotonic|perf_counter|deadline)",
        "assert*Almost/Less (timing)": r"assert(Less|Greater)(Equal)?\(",
        "private access ._x of runner/server": r"\b(r|runner|s|server|self\.server|self\.runner)\._[a-z]",
    }.items():
        print(f"  {k}: {len(re.findall(pat, src))}")
    for size, name, n, h, bases in sorted(rows, reverse=True)[:12]:
        print(f"    {size:5} {name}({bases}): {n} tests, {h} helpers")
