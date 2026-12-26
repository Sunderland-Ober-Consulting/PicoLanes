"""Which names of the runner a module reaches, by `self.run.X` or a local `r`/`run` bound to
`self.run`, counted by name; private ones (leading underscore) apart.

Usage: python -I reach.py FILE...
"""
import ast
import collections
import sys

for path in sys.argv[1:]:
    tree = ast.parse(open(path, encoding="utf-8").read())
    seen = collections.Counter()
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        aliases = set()
        for n in ast.walk(fn):
            if isinstance(n, ast.Assign):
                vals = n.value.elts if isinstance(n.value, ast.Tuple) else [n.value]
                tgts = n.targets[0].elts if isinstance(n.targets[0], ast.Tuple) else [n.targets[0]]
                for t, v in zip(tgts, vals):
                    if (isinstance(t, ast.Name) and isinstance(v, ast.Attribute) and v.attr == "run"
                            and isinstance(v.value, ast.Name) and v.value.id == "self"):
                        aliases.add(t.id)
        for n in ast.walk(fn):
            if not isinstance(n, ast.Attribute):
                continue
            v = n.value
            if isinstance(v, ast.Attribute) and v.attr == "run" and isinstance(v.value, ast.Name) and v.value.id == "self":
                seen[n.attr] += 1
            elif isinstance(v, ast.Name) and v.id in aliases:
                seen[n.attr] += 1
    priv = sorted(k for k in seen if k.startswith("_"))
    print(f"{path.split('/')[-1]}: {len(seen)} names of the runner, {sum(seen.values())} uses; {len(priv)} private: {', '.join(priv)}")
