"""Exception handlers by module: broad ones (bare, Exception, BaseException), and those whose
body is only `pass` (swallowed). Lists the broad-and-swallowed and the OSError-and-swallowed.

Usage: python -I excepts.py FILE...
"""
import ast
import sys

tot = {"handlers": 0, "broad": 0, "swallowed": 0, "broad_swallowed": 0}
for path in sys.argv[1:]:
    tree = ast.parse(open(path, encoding="utf-8").read())
    hs = [n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)]
    broad = []
    swallowed = []
    for h in hs:
        t = ast.unparse(h.type) if h.type is not None else "<bare>"
        is_broad = h.type is None or any(x in t for x in ("Exception", "BaseException"))
        only_pass = all(isinstance(s, (ast.Pass,)) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) for s in h.body)
        if is_broad:
            broad.append((h.lineno, t, only_pass))
        if only_pass:
            swallowed.append((h.lineno, t))
    tot["handlers"] += len(hs)
    tot["broad"] += len(broad)
    tot["swallowed"] += len(swallowed)
    tot["broad_swallowed"] += sum(1 for b in broad if b[2])
    name = "/".join(path.split("/")[-2:])
    if hs:
        print(f"{name}: {len(hs)} handlers, {len(broad)} broad, {len(swallowed)} only pass; "
              f"broad+pass at {[l for l, _, p in broad if p]}; swallowed types {sorted(set(t for _, t in swallowed))}")
print(tot)
