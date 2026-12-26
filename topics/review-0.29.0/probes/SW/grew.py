"""Which methods of a class are new, gone or grown between versions.

Usage: python -I grew.py CLASS OLD.py NEW.py
"""
import ast
import sys


def methods(path, name):
    tree = ast.parse(open(path, encoding="utf-8").read())
    cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == name)
    return {m.name: m.end_lineno - m.lineno + 1 for m in cls.body if isinstance(m, ast.FunctionDef)}


name, old, new = sys.argv[1:4]
a, b = methods(old, name), methods(new, name)
added = sorted(((b[k], k) for k in b if k not in a), reverse=True)
gone = sorted(((a[k], k) for k in a if k not in b), reverse=True)
grown = sorted(((b[k] - a[k], k, a[k], b[k]) for k in b if k in a and b[k] != a[k]), reverse=True)
print(f"{name}: {sum(a.values())} -> {sum(b.values())} lines in methods")
print(f"new ({len(added)}, {sum(s for s, _ in added)} lines):", ", ".join(f"{k} {s}" for s, k in added))
print(f"gone ({len(gone)}):", ", ".join(f"{k} {s}" for s, k in gone))
print("grown most:", ", ".join(f"{k} {x}->{y}" for d, k, x, y in grown[:15]))
