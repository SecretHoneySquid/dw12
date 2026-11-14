# Helpers for scripted edits of the DW1 decomp sources (used by g1_patch_sources.py / g3_patch_sources.py); set `root` first.
import re
import time
from pathlib import Path

root = Path(".")


def edit(rel, fn):
    p = root / rel
    s = p.read_text(encoding="utf-8")
    t = fn(s)
    if t == s:
        raise SystemExit(f"{rel}: nothing changed")
    for wait in (0.2, 0.5, 1, 2, 4, 0):   # Windows: a file another program has open for a moment (an editor's indexer,
        try:                             # a virus scan) refuses the write: "Permission denied" (2026-10-28, twice)
            p.write_text(t, encoding="utf-8")
            return
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def rep(s, old, new, count=1):
    n = s.count(old)
    if n != count:
        raise SystemExit(f"expected {count} x {old!r}, found {n}")
    return s.replace(old, new)


def rsub(s, pat, new, count, flags=0):
    t, n = re.subn(pat, new, s, flags=flags)
    if n != count:
        raise SystemExit(f"expected {count} x /{pat}/, found {n}")
    return t


def array_body(s, decl):
    """(start, end) of the initializer body of the array declared by regex `decl` (ending at '= {')."""
    m = re.search(decl, s)
    if not m:
        raise SystemExit(f"declaration not found: {decl}")
    i = s.index("{", m.end() - 1)
    depth = 0
    for j in range(i, len(s)):
        depth += {"{": 1, "}": -1}.get(s[j], 0)
        if depth == 0:
            return i + 1, j
    raise SystemExit("unbalanced braces")


def groups(body):
    """Top-level {...} rows of a struct array body."""
    out, depth, start = [], 0, None
    for k, c in enumerate(body):
        if c == "{":
            if depth == 0:
                start = k
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                out.append(body[start:k + 1])
    return out


def flat(body):
    return [v.strip() for v in re.sub(r"/\*.*?\*/", "", body).split(",") if v.strip()]


def append_rows(s, decl, rows):
    a, b = array_body(s, decl)
    body = s[a:b].rstrip()
    code = re.sub(r"(/\*.*?\*/\s*)+$", "", body, flags=re.S).rstrip()  # ignore a trailing comment like "0x0c, /* x */"
    sep = "" if code.endswith(",") else ","
    return s[:a] + body + sep + "\n" + "".join(f"\t{r},\n" for r in rows) + s[b:]
