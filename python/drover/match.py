"""Patterns of a selection (spec/job-file.md section 9): `*` is any text, `?` any one character,
and every other character is itself. A bracket is no wildcard: a test's name may hold one.
"""

import functools
import re


@functools.lru_cache(maxsize=512)
def _compiled(pattern):
    parts = (".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pattern)
    return re.compile("".join(parts), re.DOTALL)


def matches(name, pattern):
    """Whether the whole of `name` fits `pattern`."""
    return _compiled(pattern).fullmatch(name) is not None


def may_begin(prefix, pattern):
    """Whether some name that begins with `prefix` fits `pattern`: a namespace's units are
    known only when its process has listed them."""

    def more(at):
        out = set(at)
        for i in sorted(at):
            while i < len(pattern) and pattern[i] == "*":
                i += 1
                out.add(i)
        return out

    at = more({0})
    for c in prefix:
        at = more(
            {
                i if pattern[i] == "*" else i + 1
                for i in at
                if i < len(pattern) and pattern[i] in ("*", "?", c)
            }
        )
        if not at:
            return False
    return True
