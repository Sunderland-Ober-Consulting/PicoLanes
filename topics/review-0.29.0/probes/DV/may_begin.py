"""DV probe: may_begin(prefix, pat) against a brute force over short suffixes.
Pure: imports drover.match only; writes nothing."""
import itertools
import random
import sys

sys.path.insert(0, r"<checkout>\python")
from drover.match import matches, may_begin  # noqa: E402

ALPHA = "ab/*?"
NAMES = "ab/"
bad = []
rnd = random.Random(1)
for _ in range(20000):
    pat = "".join(rnd.choice(ALPHA) for _ in range(rnd.randint(0, 5)))
    pre = "".join(rnd.choice(NAMES) for _ in range(rnd.randint(0, 3)))
    got = may_begin(pre, pat)
    want = any(
        matches(pre + "".join(s), pat)
        for n in range(0, 6)
        for s in itertools.product(NAMES, repeat=n)
    )
    if got != want:
        bad.append((pre, pat, got, want))
print("mismatches:", len(bad))
for b in bad[:10]:
    print(b)
