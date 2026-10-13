# Syntax-check DW1's US C sources with a host gcc (Cygwin) against the decomp's own headers; summarises errors by kind and identifier, plus the 64-bit pointer<->int cast warnings, to size the native-port gap (work/NATIVE_PORT_PLAN.md).
#   python native_syntax_check.py <dw1 root> <out dir> [--gcc C:/cygwin64/bin/gcc.exe] [-j 8] [--extra-flag FLAG ...]
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FLAGS = ["-fsyntax-only", "-std=gnu99", "-DLANGUAGE_C", "-DVERSION_US", "-Iinclude/mwcc",
         "-Iexternal/psyq_headers/mw_lib41/include", "-Iinclude", "-Ibuild/us/psx/generated",
         "-Werror=implicit-function-declaration", "-Wpointer-to-int-cast", "-Wint-to-pointer-cast",
         "-Wno-builtin-declaration-mismatch", "-fno-diagnostics-show-caret", "-fmax-errors=0"]
LINE = re.compile(r"^(?P<file>[^\s:][^:]*):(?P<line>\d+):(?:\d+:)? (?P<kind>fatal error|error|warning): (?P<msg>.*)$")
IDENT = re.compile(r"'([^']+)'")


def kind_of(msg):
    """(category, identifier or None) for an error message."""
    for pat, cat in ((r"unknown type name '([^']+)'", "unknown type"),
                     (r"'([^']+)' undeclared", "undeclared identifier"),
                     (r"implicit declaration of function '([^']+)'", "implicit function declaration"),
                     (r"conflicting types for '([^']+)'", "conflicting types"),
                     (r"redefinition of '([^']+)'", "redefinition"),
                     (r"([^\s:]+): No such file or directory", "missing header")):
        m = re.search(pat, msg)
        if m:
            return cat, m.group(1)
    return IDENT.sub("'X'", msg)[:90], None


def check(args):
    gcc, root, f, extra = args
    r = subprocess.run([gcc] + FLAGS + extra + [str(f.relative_to(root)).replace("\\", "/")], cwd=root,
                       capture_output=True, text=True, errors="replace", timeout=300)
    return f, r.stderr


def main():
    a = sys.argv[1:]
    root, out = Path(a[0]).resolve(), Path(a[1])
    gcc = a[a.index("--gcc") + 1] if "--gcc" in a else "C:/cygwin64/bin/gcc.exe"
    jobs = int(a[a.index("-j") + 1]) if "-j" in a else 8
    extra = [a[i + 1] for i, v in enumerate(a) if v == "--extra-flag"]
    files = sorted(f for f in (root / "src").rglob("*.c") if "_jp" not in f.name and "_bss_" not in f.name)
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        results = list(ex.map(check, [(gcc, root, f, extra) for f in files]))
    cats, idents = Counter(), defaultdict(Counter)
    per_file_errors, casts = {}, Counter()
    for f, text in results:
        rel = str(f.relative_to(root)).replace("\\", "/")
        n = 0
        (out / (rel.replace("/", "__") + ".log")).write_text(text, encoding="utf-8")
        for line in text.splitlines():
            m = LINE.match(line)
            if not m:
                continue
            if m["kind"] == "warning":
                if "Wpointer-to-int-cast" in m["msg"]:
                    casts["pointer -> int"] += 1
                    casts[rel] += 1
                elif "Wint-to-pointer-cast" in m["msg"]:
                    casts["int -> pointer"] += 1
                    casts[rel] += 1
                continue
            n += 1
            cat, ident = kind_of(m["msg"])
            cats[cat] += 1
            if ident:
                idents[cat][ident] += 1
        per_file_errors[rel] = n
    clean = sum(1 for n in per_file_errors.values() if n == 0)
    lines = [f"{len(files)} files checked with {gcc} {' '.join(extra)}; {clean} without errors; "
             f"{sum(per_file_errors.values())} errors in {len(files) - clean} files",
             f"64-bit pointer casts: {casts['pointer -> int']} pointer->int, {casts['int -> pointer']} int->pointer"]
    lines.append("errors by kind:")
    lines += [f"  {n:6d}  {c}" for c, n in cats.most_common(25)]
    for cat in ("unknown type", "undeclared identifier", "implicit function declaration", "missing header", "conflicting types"):
        if idents[cat]:
            lines.append(f"top {cat}s: " + ", ".join(f"{k} ({v})" for k, v in idents[cat].most_common(30)))
    worst = sorted(per_file_errors.items(), key=lambda kv: -kv[1])[:12]
    lines.append("files with most errors: " + ", ".join(f"{k} ({v})" for k, v in worst))
    cast_files = sorted(((k, v) for k, v in casts.items() if k.endswith(".c")), key=lambda kv: -kv[1])[:12]
    lines.append("files with most pointer-cast warnings: " + ", ".join(f"{k} ({v})" for k, v in cast_files))
    (out / "summary.txt").write_text("\n".join(lines), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps({"errors": dict(cats), "casts": {k: v for k, v in casts.items()},
                                                  "per_file_errors": per_file_errors}), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
