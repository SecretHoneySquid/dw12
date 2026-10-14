# Finds calls in the native build's game code that pass fewer arguments than the called function takes (fine on the PS1 when the register still holds the value, a stray stack word on the PC); also lists functions that read possibly-unset locals (gcc -Wmaybe-uninitialized). Run in WSL after a build.
#   wsl -d Ubuntu-24.04 -- python3 /mnt/c/.../work/tools/native_call_audit.py [--name g3_test] [--uninit]
import re
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import native_build as B  # noqa: E402

TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[A-Za-z_]\w*|\.\.\.|->|\d[\w.]*|\S')
NOT_CALLS = {"if", "while", "for", "switch", "return", "sizeof", "__attribute__", "__asm__", "asm", "typeof",
             "__typeof__", "_Alignof", "__alignof__", "__extension__", "__builtin_offsetof", "__builtin_va_arg",
             "_Static_assert", "__declspec", "__builtin_expect"}
TYPE_WORDS = {"void", "char", "short", "int", "long", "float", "double", "signed", "unsigned", "struct", "union",
              "enum", "const", "volatile", "extern", "static", "register", "inline", "__inline__", "_Bool"}


def tokens(text):
    """(token, file, line) of preprocessed C, line markers followed."""
    out, file, line = [], "?", 1
    for raw in text.split("\n"):
        if raw.startswith("#"):
            m = re.match(r'#\s*(\d+)\s+"([^"]*)"', raw)
            if m:
                line, file = int(m.group(1)), m.group(2)
            continue
        for t in TOKEN.findall(raw):
            out.append((t, file, line))
        line += 1
    return out


def close(toks, i):
    """Index of the parenthesis closing the one at toks[i]."""
    depth = 0
    for j in range(i, len(toks)):
        if toks[j][0] in "([{":
            depth += 1
        elif toks[j][0] in ")]}":
            depth -= 1
            if depth == 0:
                return j
    return len(toks) - 1


def split_args(toks, i, j):
    """The comma-separated parts between toks[i] '(' and toks[j] ')'."""
    parts, cur, depth = [], [], 0
    for t in toks[i + 1:j]:
        if t[0] in "([{":
            depth += 1
        elif t[0] in ")]}":
            depth -= 1
        if t[0] == "," and depth == 0:
            parts.append(cur)
            cur = []
        else:
            cur.append(t[0])
    if cur or parts:
        parts.append(cur)
    return parts


IDENT = re.compile(r"[A-Za-z_]\w*$")


def typedef_name(toks, i):
    """The name a typedef starting at toks[i] declares, and the index of its ';'."""
    j, depth, last, ptr = i, 0, None, None
    while j < len(toks) and not (toks[j][0] == ";" and depth == 0):
        t = toks[j][0]
        if t in "([{":
            if t == "(" and depth == 0 and j + 2 < len(toks) and toks[j + 1][0] == "*" and IDENT.match(toks[j + 2][0]):
                ptr = toks[j + 2][0]   # typedef int (*Name)(...);
            depth += 1
        elif t in ")]}":
            depth -= 1
        elif depth == 0 and IDENT.match(t):
            last = t
        j += 1
    return ptr or last, j


def scan(text, tu):
    """Definitions {name: (params, variadic, static, where)} and calls [(name, args, where, caller)]."""
    toks = tokens(text)
    typedefs = set()
    defs, calls = {}, []
    depth, i, n, caller = 0, 0, len(toks), None
    while i < n:
        t = toks[i][0]
        if t == "typedef" and depth == 0:
            name, _ = typedef_name(toks, i)
            if name:
                typedefs.add(name)
        if t == "{":
            depth += 1
        elif t == "}":
            depth -= 1
            if depth == 0:
                caller = None
        elif IDENT.match(t) and i + 1 < n and toks[i + 1][0] == "(" and t not in NOT_CALLS:
            j = close(toks, i + 1)
            prev = toks[i - 1][0] if i else ""
            if depth == 0:
                # a declarator at file scope: a definition when a body follows, directly or after a K&R
                # parameter declaration list (which starts with a type word, where a prototype has ';')
                k = j + 1
                while k < n and toks[k][0] == "__attribute__":
                    k = close(toks, k + 1) + 1
                if k < n and (toks[k][0] in TYPE_WORDS or toks[k][0] in typedefs):
                    while k < n and toks[k][0] != "{":
                        k += 1
                if k < n and toks[k][0] == "{" and prev != "(":
                    parts = split_args(toks, i + 1, j)
                    variadic = any(p == ["..."] for p in parts)
                    params = [p for p in parts if p != ["..."]]
                    if params == [["void"]] or params == [[]]:
                        params = []
                    head = [toks[x][0] for x in range(max(0, i - 6), i)]
                    defs[t] = (len(params), variadic, "static" in head, f"{toks[i][1]}:{toks[i][2]}")
                    caller = t
                    i = k
                    continue
            elif prev not in (".", "->") and prev not in TYPE_WORDS and prev not in typedefs and \
                    not (prev == "*" and i > 1 and (toks[i - 2][0] in TYPE_WORDS or toks[i - 2][0] in typedefs)):
                calls.append((t, len(split_args(toks, i + 1, j)), f"{toks[i][1]}:{toks[i][2]}", caller))
        i += 1
    return defs, calls


ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}


def order_risks(text, known):
    """Calls whose arguments depend on the order C leaves open: one argument changes a variable (++, --, =) that
    another reads, or two arguments each call a function of the game (which may share state, such as a read
    cursor or the random number generator). [(where, caller, call, kind, detail)]"""
    toks = tokens(text)
    # join multi-character operators the token regex split
    joined, i = [], 0
    while i < len(toks):
        t = toks[i][0]
        if i + 1 < len(toks) and t + toks[i + 1][0] in ("++", "--", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=",
                                                           "==", "!=", "<=", ">=", "&&", "||", "<<", ">>"):
            pair = t + toks[i + 1][0]
            if i + 2 < len(toks) and pair in ("<<", ">>") and toks[i + 2][0] == "=":
                joined.append((pair + "=", toks[i][1], toks[i][2]))
                i += 3
                continue
            joined.append((pair, toks[i][1], toks[i][2]))
            i += 2
            continue
        joined.append(toks[i])
        i += 1
    toks = joined
    out, depth, caller = [], 0, None
    for i, (t, f, l) in enumerate(toks):
        if t == "{":
            depth += 1
        elif t == "}":
            depth -= 1
        if depth == 0 and IDENT.match(t) and i + 1 < len(toks) and toks[i + 1][0] == "(":
            caller = t
        if depth == 0 or not (IDENT.match(t) and i + 1 < len(toks) and toks[i + 1][0] == "(") or t in NOT_CALLS:
            continue
        j = close(toks, i + 1)
        parts = split_args(toks, i + 1, j)
        if len(parts) < 2:
            continue
        info = []
        for p in parts:
            mods, reads, calls = set(), set(), set()
            for k, x in enumerate(p):
                if x in ("++", "--"):
                    for n in (p[k - 1] if k else None, p[k + 1] if k + 1 < len(p) else None):
                        if n and IDENT.match(n):
                            mods.add(n)
                    # (*p)++ and the like: the identifier inside the parentheses before it
                    if k and p[k - 1] == ")":
                        mods.update(y for y in p[max(0, k - 6):k] if IDENT.match(y))
                elif x in ASSIGN and k:
                    mods.update(y for y in p[:k] if IDENT.match(y))
                elif IDENT.match(x):
                    if k + 1 < len(p) and p[k + 1] == "(" and x in known and x not in NOT_CALLS:
                        calls.add(x)
                    else:
                        reads.add(x)
            info.append((mods, reads, calls))
        where = f"{f}:{l}"
        for a in range(len(info)):
            for b in range(len(info)):
                if a != b and info[a][0] & info[b][1]:
                    out.append((where, caller, t, "changes what another argument reads",
                                f"argument {a + 1} changes {sorted(info[a][0] & info[b][1])}, argument {b + 1} reads it"))
        called = [(a, info[a][2]) for a in range(len(info)) if info[a][2]]
        if len(called) >= 2:
            out.append((where, caller, t, "two arguments call functions",
                        "; ".join(f"argument {a + 1}: {', '.join(sorted(c))}" for a, c in called)))
    return out


def preprocess(job):
    src, flags, cwd = job
    r = subprocess.run([B.CC, "-E"] + flags + [str(src)], cwd=cwd, capture_output=True, text=True, errors="replace")
    return str(src), r.stdout, r.returncode


def main():
    a = sys.argv[1:]
    name = a[a.index("--name") + 1] if "--name" in a else "g3_test"
    out = B.NATIVE / "build" / name
    srcdir = out / "src"
    if not srcdir.exists():
        sys.exit(f"{srcdir}: build {name} first (native_build.py)")
    inc = ["-I", str(B.SDK / "include"), "-I", "include", "-I", "build/us/psx/generated", "-idirafter",
           str(B.PSYQ_INCLUDE)]
    native_inc = ["-I", str(B.SDK / "include"), "-I", str(B.SDK), "-I", str(B.HOST), "-I", str(B.SDL / "include"),
                  "-idirafter", str(B.PSYQ_INCLUDE)]
    game = [f for files in B.units((srcdir / "mk/version/us.mk").read_text()).values() for f in files
            if f not in B.SKIPPED]
    jobs = [(Path(f), B.GAME_FLAGS + inc, srcdir) for f in game]
    jobs += [(f, B.NATIVE_FLAGS + native_inc, out) for d in (B.SDK, B.HOST) for f in sorted(d.glob("*.c"))]
    with ThreadPoolExecutor(16) as ex:
        pre = list(ex.map(preprocess, jobs))
    defs_by_tu, all_defs, calls = {}, defaultdict(list), []
    for src, text, rc in pre:
        if rc:
            print(f"{src}: preprocessing failed")
            continue
        d, c = scan(text, src)
        defs_by_tu[src] = d
        for k, v in d.items():
            all_defs[k].append(v)
        if not src.startswith(str(B.SDK)) and not src.startswith(str(B.HOST)):
            calls += [(src,) + x for x in c]
    short, extra = [], 0
    for tu, fn, nargs, where, caller in calls:
        d = defs_by_tu.get(tu, {}).get(fn) or next((x for x in all_defs.get(fn, []) if not x[2]), None)
        if d is None:
            continue
        nparams, variadic, _, at = d
        if nargs < nparams:
            short.append((where, caller, fn, nargs, nparams, at))
        elif nargs > nparams and not variadic:
            extra += 1
    print(f"{len(calls)} calls checked against {sum(len(v) for v in defs_by_tu.values())} definitions")
    print(f"{len(short)} calls pass fewer arguments than the function takes:")
    for where, caller, fn, nargs, nparams, at in sorted(set(short)):
        print(f"  {where} in {caller}: {fn}() given {nargs} of {nparams} (defined {at})")
    print(f"({extra} calls pass more arguments than the function takes: harmless, the extra ones are ignored)")
    if "--order" in a:
        known = set(all_defs)
        risks = []
        for src, text, rc in pre:
            if rc or src.startswith(str(B.SDK)) or src.startswith(str(B.HOST)):
                continue
            risks += order_risks(text, known)
        risks = sorted(set(risks))
        print(f"\n{len(risks)} calls whose arguments depend on the evaluation order (C leaves it open; the PS1 "
              f"compiler goes left to right):")
        for where, caller, fn, kind, detail in risks:
            print(f"  {where} in {caller}: {fn}(): {kind}: {detail}")
    if "--uninit" in a:
        flags = [f for f in B.GAME_FLAGS if f != "-Wno-maybe-uninitialized"] + ["-Wmaybe-uninitialized",
                                                                               "-Wuninitialized"]

        def warn(f):
            r = subprocess.run([B.CC, "-c", "-o", "/dev/null"] + flags + inc + [f], cwd=srcdir, capture_output=True,
                               text=True, errors="replace")
            return [l for l in r.stderr.splitlines() if "uninitialized" in l and "warning" in l]
        with ThreadPoolExecutor(16) as ex:
            found = [l for ls in ex.map(warn, game) for l in ls]
        print(f"\n{len(found)} possibly-unset locals (gcc -Wmaybe-uninitialized at -O1):")
        for l in found:
            print("  " + l)


if __name__ == "__main__":
    main()
