"""Top-level outline of a module: classes and functions with their line spans and sizes.

Usage: python -I outline.py FILE...
"""
import ast
import sys

for path in sys.argv[1:]:
    tree = ast.parse(open(path, encoding="utf-8").read())
    print(path)
    for n in tree.body:
        if isinstance(n, (ast.ClassDef, ast.FunctionDef)):
            kind = "class" if isinstance(n, ast.ClassDef) else "def"
            extra = ""
            if isinstance(n, ast.ClassDef):
                ms = [m for m in n.body if isinstance(m, ast.FunctionDef)]
                extra = f" ({len(ms)} methods)"
            print(f"  {n.lineno:5}-{n.end_lineno:5} {n.end_lineno - n.lineno + 1:5} {kind} {n.name}{extra}")
