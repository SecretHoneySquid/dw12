# Count the PsyQ SDK functions / macros DW1's C uses (not counting ones DW1's own source defines) and check which a PC-port SDK layer (the DW2 port's psyq/ directory) already defines; lists the missing ones per library header.
#   python psyq_coverage.py <dw1 root> <port psyq dir>
import re
import sys
from collections import defaultdict
from pathlib import Path

LIBC_HEADERS = {"abs", "assert", "convert", "ctype", "limits", "malloc", "memory", "qsort", "rand", "setjmp", "stddef",
                "stdio", "stdlib", "string", "strings"}   # the host C library provides these (behaviour differences aside)
KEYWORDS = {"return", "else", "case", "sizeof", "if", "while", "for", "switch", "do", "goto", "defined", "typedef"}


def strip_comments(s):
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", s, flags=re.S)


def scan(text):
    """name -> 'def' | 'proto' | 'macro': function-like macros, and NAME( preceded by a type token (a definition when
    the balanced parentheses are followed by '{', a prototype when by ';'). Calls are skipped: their previous
    character is an operator or a delimiter."""
    out = {}
    for m in re.finditer(r"#[ \t]*define[ \t]+([A-Za-z_]\w*)\(", text):
        out[m.group(1)] = "macro"
    for m in re.finditer(r"\b([A-Za-z_]\w*)[ \t]*\(", text):
        name = m.group(1)
        if name in KEYWORDS:
            continue
        i = m.start(1) - 1
        while i >= 0 and text[i] in " \t\r\n":
            i -= 1
        if i < 0 or not (text[i].isalnum() or text[i] in "_*"):
            continue
        j = i
        while j >= 0 and (text[j].isalnum() or text[j] == "_"):
            j -= 1
        if text[j + 1:i + 1] in KEYWORDS:
            continue
        k, depth = m.end(), 1
        while k < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[k], 0)
            k += 1
        while k < len(text) and text[k] in " \t\r\n":
            k += 1
        nxt = text[k] if k < len(text) else ""
        if nxt == "{":
            out[name] = "def"
        elif nxt == ";" and name not in out:
            out[name] = "proto"
    return out


def read(path):
    return strip_comments(Path(path).read_text(errors="replace"))


def main():
    root, port = Path(sys.argv[1]), Path(sys.argv[2])
    api = {}
    for h in sorted((root / "external/psyq_headers/mw_lib41/include").glob("*.h")):
        for name, kind in scan(read(h)).items():
            api.setdefault(name, (h.stem, kind))
    files = [f for f in (root / "src").rglob("*.c") if "_jp" not in f.name and "_bss_" not in f.name]
    texts = {f: read(f) for f in files}
    own = {n for t in texts.values() for n, k in scan(t).items() if k == "def"}   # defined by DW1's own source
    used = defaultdict(int)
    for t in texts.values():
        for name in set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", t)):
            if name in api and name not in own:
                used[name] += 1
    funcs, decls = set(), set()
    for f in list(port.glob("*.c")) + list(port.glob("*.h")):
        for name, kind in scan(read(f)).items():
            (funcs if kind == "def" else decls).add(name)
    rows = defaultdict(list)
    for name in sorted(used):
        lib, kind = api[name]
        status = "libc" if lib in LIBC_HEADERS else "defined" if name in funcs else "declared" if name in decls else \
            "MISSING macro" if kind == "macro" else "MISSING function"
        rows[(lib, status)].append(name)
    owned = sorted(n for n in api if n in own)
    print(f"SDK names in DW1's PsyQ headers: {len(api)}; {len(owned)} of them are defined by DW1's own source "
          f"(decompiled library code, not an SDK dependency); used by DW1's C ({len(files)} files): {len(used)}")
    total = defaultdict(int)
    for (lib, status), names in rows.items():
        total[status] += len(names)
    print("  " + ", ".join(f"{k}: {v}" for k, v in sorted(total.items())))
    for status in ("MISSING function", "MISSING macro"):
        for lib in sorted({l for l, s in rows if s == status}):
            print(f"{status} in {lib} ({len(rows[(lib, status)])}): " + " ".join(rows[(lib, status)]))
    print("per library: used / missing functions / missing macros")
    for lib in sorted({l for l, _ in rows}):
        n = sum(len(v) for (l, s), v in rows.items() if l == lib)
        mf = len(rows.get((lib, "MISSING function"), []))
        mm = len(rows.get((lib, "MISSING macro"), []))
        print(f"  {lib:10s} {n:3d} used, {mf:3d} functions, {mm:3d} macros missing")
    print("defined by DW1's own source although the SDK declares them: " + " ".join(owned[:60]))


if __name__ == "__main__":
    main()
