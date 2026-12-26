"""Measure a class: lines, methods, fields, and which methods use each field.

Usage: python -I matrix.py FILE CLASS [--detail]
Reads FILE only (by ast); imports nothing from the repository.
"""
import ast
import sys
from collections import defaultdict


def measure(path, name, detail=False):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == name)
    lines = cls.end_lineno - cls.lineno + 1
    methods = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    props = [m for m in methods if any(
        isinstance(d, ast.Name) and d.id == "property" for d in m.decorator_list)]
    written = set()
    uses = defaultdict(set)
    for m in methods:
        for n in ast.walk(m):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "self":
                if isinstance(n.ctx, ast.Store):
                    written.add(n.attr)
                if m.name != "__init__":
                    uses[n.attr].add(m.name)
    # class-level assignments
    for n in cls.body:
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                if isinstance(t, ast.Name):
                    written.add(t.id)
    mnames = {m.name for m in methods}
    fields = sorted(written - mnames)
    few = [f for f in fields if len(uses[f]) <= 3]
    sizes = sorted(((m.end_lineno - m.lineno + 1, m.name) for m in methods), reverse=True)
    print(f"{name} in {path}: lines {cls.lineno}-{cls.end_lineno} = {lines}")
    print(f"  methods {len(methods)} (properties {len(props)}), fields {len(fields)}, "
          f"fields used by <=3 methods: {len(few)}")
    print("  largest methods:", ", ".join(f"{n} {s}" for s, n in sizes[:15]))
    top = sorted(fields, key=lambda f: -len(uses[f]))
    print("  most used fields:", ", ".join(f"{f} {len(uses[f])}" for f in top[:20]))
    if detail:
        print("  fields used by <=3 methods:")
        for f in few:
            print(f"    {f}: {sorted(uses[f])}")
        print("  methods by size:")
        for s, n in sizes:
            print(f"    {s:5} {n}")


if __name__ == "__main__":
    measure(sys.argv[1], sys.argv[2], "--detail" in sys.argv)
