"""What a class reaches through one of its fields (e.g. Session's `self.run`): the attribute names
taken from it, with counts; private ones (leading underscore) marked.

Usage: python -I port.py FILE CLASS FIELD
"""
import ast
import collections
import sys

path, cname, field = sys.argv[1:]
tree = ast.parse(open(path, encoding="utf-8").read())
cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == cname)
seen = collections.Counter()
writes = collections.Counter()
for n in ast.walk(cls):
    if (
        isinstance(n, ast.Attribute)
        and isinstance(n.value, ast.Attribute)
        and n.value.attr == field
        and isinstance(n.value.value, ast.Name)
        and n.value.value.id == "self"
    ):
        seen[n.attr] += 1
        if isinstance(n.ctx, ast.Store):
            writes[n.attr] += 1
priv = [k for k in seen if k.startswith("_")]
print(f"{cname}.{field}: {len(seen)} names, {sum(seen.values())} uses; private: {len(priv)}; written: {dict(writes)}")
print("  ", ", ".join(f"{k} {v}" for k, v in seen.most_common()))
