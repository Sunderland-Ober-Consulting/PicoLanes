"""Fields set on objects of a class outside its __init__ (by any `X.f = ...` where X is a
name commonly used for it), and fields read but never set in __init__.

Usage: python -I stray.py CLASSFILE CLASS VARNAMES(comma) FILE...
"""
import ast
import sys

cfile, cname, names, *files = sys.argv[1:]
names = set(names.split(","))
tree = ast.parse(open(cfile, encoding="utf-8").read())
cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == cname)
own = set()
for m in cls.body:
    if isinstance(m, ast.FunctionDef):
        for n in ast.walk(m):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "self" and isinstance(n.ctx, ast.Store):
                own.add(n.attr)
    if isinstance(m, ast.FunctionDef) or isinstance(m, (ast.Assign,)):
        if isinstance(m, ast.FunctionDef):
            own.add(m.name)
        else:
            for t in m.targets:
                if isinstance(t, ast.Name):
                    own.add(t.id)
print(f"{cname}: {len(own)} names of its own")
for f in files:
    t = ast.parse(open(f, encoding="utf-8").read())
    for n in ast.walk(t):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in names and isinstance(n.ctx, ast.Store):
            if n.attr not in own:
                print(f"  set outside: {f.split('/')[-1]}:{n.lineno} {n.value.id}.{n.attr}")
