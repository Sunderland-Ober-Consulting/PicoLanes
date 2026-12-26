"""Names defined (functions, methods, module constants, self fields) in the packages that no other
text under the given roots mentions: candidates for dead code. Name-based, so a hit is only a
candidate: getattr by string, dunder methods and overrides are left out or must be judged.

Usage: python -I dead.py PKGDIR... -- SEARCHROOT...
"""
import ast
import os
import re
import sys

args = sys.argv[1:]
sep = args.index("--")
pkgs, roots = args[:sep], args[sep + 1:]

texts = []
for root in roots:
    for d, _, fs in os.walk(root):
        if "__pycache__" in d or "bootstrap" in d.split(os.sep):
            continue
        for f in fs:
            if f.endswith((".py", ".c", ".h", ".md", ".json", ".cmd", ".mjs")) or f in ("drover", "tests"):
                try:
                    texts.append(open(os.path.join(d, f), encoding="utf-8", errors="replace").read())
                except OSError:
                    pass
blob = "\n".join(texts)

for pkg in pkgs:
    for f in sorted(os.listdir(pkg)):
        if not f.endswith(".py"):
            continue
        path = os.path.join(pkg, f)
        tree = ast.parse(open(path, encoding="utf-8").read())
        names = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                names.add((n.name, n.lineno))
            elif isinstance(n, ast.Assign) and n in tree.body:
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        names.add((t.id, n.lineno))
        for name, line in sorted(names, key=lambda x: x[1]):
            if name.startswith("__") or name.startswith("test") or len(name) < 3:
                continue
            count = len(re.findall(r"\b%s\b" % re.escape(name), blob))
            if count <= 1:
                print(f"{pkg.split('/')[-1]}/{f}:{line} {name} ({count})")
