"""For each method of a class: its size, the self fields it reads/writes, the self methods it calls.

Usage: python -I uses.py FILE CLASS [PREFIX...]   (PREFIX filters method names by substring)
"""
import ast
import sys

path, name, *want = sys.argv[1:]
tree = ast.parse(open(path, encoding="utf-8").read())
cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == name)
methods = {m.name: m for m in cls.body if isinstance(m, ast.FunctionDef)}
for mname, m in methods.items():
    if want and not any(w in mname for w in want):
        continue
    reads, writes, calls = set(), set(), set()
    for n in ast.walk(m):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "self":
            calls.add(n.func.attr)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "self":
            if n.attr in methods:
                continue
            (writes if isinstance(n.ctx, ast.Store) else reads).add(n.attr)
    print(f"{mname} [{m.lineno}, {m.end_lineno - m.lineno + 1}] r={sorted(reads)} w={sorted(writes)} calls={sorted(calls)}")
