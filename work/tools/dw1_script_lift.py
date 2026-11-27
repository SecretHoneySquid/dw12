# Lifts DW1's retail event scripts into dw1_script_asm.py's text language: a whole script (lossless: it assembles back byte for byte) or one section with its labels renamed, for copying retail logic into new scripts (stdlib only).
#   python dw1_script_lift.py <script id> [--section N --prefix p] [--disc PATH]    (script 0 = MAPHEAD.SCN)
#   python dw1_script_lift.py check [--disc PATH]      every retail script: lift, assemble, compare
# Instruction lengths and control flow come from dw1_script_disasm.py (after the decomp's script_interp.c). Typed
# lines are written only where they encode to the same bytes; anything else (unknown ops, unreachable bytes) is BYTES.
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_script_asm as A  # noqa: E402
import dw1_script_disasm as D  # noqa: E402
from dw1_disc import iso_files, read_sector  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DISC = ROOT / "Digimon World (USA).bin"
REV = {v: k for k, v in A.CHARS.items()}
TEXT_HEAD = b"\x1a\x00"


def retail_scripts(disc=DISC):
    """{0: MAPHEAD.SCN, n: DG.SCN script n} from the disc image (.bin or .cue)."""
    disc = Path(disc)
    if disc.suffix.lower() == ".cue":
        import re
        disc = disc.parent / re.search(r'FILE\s+"([^"]+)"', disc.read_text(errors="replace")).group(1)
    files = iso_files(str(disc))

    def read(name):
        lba, size, _ = files[name]
        with open(disc, "rb") as f:
            return b"".join(read_sector(f, lba + k) for k in range((size + 2047) // 2048))[:size]
    dg, out = read("DG.SCN"), {0: read("MAPHEAD.SCN")}
    table = struct.unpack_from("<512I", dg, 0)
    k = 1
    while k < 511 and table[k + 1] > table[k] and table[k + 1] <= len(dg):
        out[k] = dg[table[k]:table[k + 1]]
        k += 1
    return out


def table(data):
    """[(section, offset)] in table order and where the code starts."""
    out, p = [], 2
    while struct.unpack_from("<H", data, p)[0] != 0xFFFF:
        out.append(struct.unpack_from("<HH", data, p))
        p += 4
    return out, p + 2


JUMP_TABLES = True   # see decode
CANCEL_STUB = b"\x12\x00"   # what retail menus have right after their text (see decode)


class Decoded(dict):
    """decode's result, {offset: (end, targets)}; cancel_only: the offsets only a menu's cancel path reaches."""
    cancel_only = frozenset()


def decode(data, starts, tables=None):
    """{offset: (end, targets)} of every instruction reachable from `starts`. With JUMP_TABLES, a JUMP_TO followed by
    another JUMP_TO is a jump table and its entries are decoded too: the game reads entry n of such a section as the
    word at section + 4n + 2 (resolveMapHeadEntry: shop and jukebox lines in MAPHEAD.SCN; getCupDataJumpTableEntry:
    the arena's cup texts), so every entry needs a label, or moved text would leave it pointing at the old place.
    A menu's cancel path is code too: Triangle on a SELECT goes on at the menu text's end + 2 (tickSelectionDialogue
    sets SCRIPT_POINTER to DIALOGUE_SELECTION.endPointer, scriptShowSelection), and retail menus put 12 00 there and
    then the cancel code, mostly a JUMP_TO to the menu's "No" line or END_SECTION (305 of 328 menus). Left as BYTES,
    that JUMP_TO kept its retail offset when the text around it moved: Triangle at the plaza farm's Palmon's
    "Buy / Don't buy" jumped into Vegiemon's lines (2026-11-24). The cancel paths are decoded after everything else;
    the instructions only they reach are in the result's .cancel_only (their TEXT is written as BYTES, so the text
    rewrite's box ids stay as they were). A stub then joins its SELECT, which the lift writes as
    SELECT ... cancel @x / end / next / none "..." (dw1_script_asm.py)."""
    tables = JUMP_TABLES if tables is None else tables
    d = bytearray(data) + bytearray(64)
    insns, todo = Decoded(), list(starts)

    def walk(tables):
        while todo:
            i = todo.pop()
            while i not in insns and 0 <= i < len(data) and i % 2 == 0:
                try:
                    _, targets, nxt = D.insn(d, i)
                except (struct.error, IndexError):
                    break                   # not an instruction after all: these bytes stay BYTES
                if nxt > len(data) or any(not 0 <= t < len(data) for t in targets):
                    break
                insns[i] = (nxt, targets)
                todo.extend(t for t in targets if 0 <= t < len(data))
                if d[i] in D.STOPS:
                    if tables and d[i] == 0x16 and d[nxt] == 0x16 and d[nxt + 1] == 0 and nxt + 4 <= len(data):
                        i = nxt             # the next entry of a jump table
                        continue
                    break
                i = nxt
    walk(tables)
    plain = set(insns)
    while True:                             # the menus' cancel paths (a cancel path may hold a menu too)
        todo.extend(insns[i][0] + 2 for i in insns if d[i] == 0x10
                    and d[insns[i][0]:insns[i][0] + 2] == CANCEL_STUB and insns[i][0] + 2 not in insns)
        if not todo:
            break
        walk(False)                         # no jump tables there (script 126 has a dead JUMP_TO after one)
    # each menu with a stub takes it into its SELECT (the language's "cancel"): 12 00 and a JUMP_TO (its target
    # joins the menu's) or END_SECTION 0x00 when nothing else jumps there or starts there; else 12 00 only, its
    # cancel code staying separate ("cancel next")
    targeted = {t for n, ts in insns.values() for t in ts} | set(starts)
    for i in sorted(i for i in insns if d[i] == 0x10):
        end, targets = insns[i]
        if d[end:end + 2] != CANCEL_STUB:
            continue
        c = end + 2
        if c in insns and c not in targeted and d[c] == 0x16 and insns[c][0] == c + 4:
            insns[i] = (c + 4, targets + insns[c][1])
            del insns[c]
        elif c in insns and c not in targeted and d[c] == 0xFE and d[c + 1] == 0:
            insns[i] = (c + 2, targets)
            del insns[c]
        else:
            insns[i] = (c, targets)
    insns.cancel_only = frozenset(set(insns) - plain)
    return insns


def box_end(data, i, end):
    """Where a TEXT's or a SELECT's text ends (a SELECT's cancel stub follows it, see decode)."""
    if data[i] != 0x10:
        return end
    return D.text(bytearray(data) + bytearray(64), i + 2 + (data[i + 1] + 1) * 2)[1]


def render_at(data, insns, i, lab, rev):
    """render() for decoded instruction i; a TEXT only a menu's cancel path reaches stays BYTES (see decode)."""
    if i in insns.cancel_only and data[i] == 0x1A:
        return f"BYTES {data[i:insns[i][0]].hex(' ')}", True
    return render(data, i, insns[i][0], lab, rev)


def data_tables(data):
    """True when the script's jump tables lead into data, not just code (the arena's cup records in scripts 102, 168,
    209, 213: tables of records of pointers into texts and trigger lists, some at odd offsets): such a script is lifted
    without decoding tables and cannot move; its text has to keep its layout."""
    try:
        _lift(data, "", False, True)
        return False
    except ValueError:
        return True


def table_targets(data):
    """Offsets that a jump table's entries point at (each is read as one box by the game: never split)."""
    if data_tables(data):
        return set()
    secs, _ = table(data)
    insns = decode(data, [o for _, o in secs], True)
    out = set()
    for i, (nxt, targets) in insns.items():
        if data[i] == 0x16 and ((nxt in insns and data[nxt] == 0x16) or (i - 4 in insns and data[i - 4] == 0x16)):
            out.update(targets)
    return out


def render_text(b):
    out, i = [], 0
    while i < len(b):
        if b[i:i + 2] == b"\x0d\x00":
            out.append("|")
            i += 2
        elif b[i] == 3:
            out.append("{" + b[i:i + 4].hex() + "}")
            i += 4
        else:
            v = b[i] << 8 | b[i + 1]
            out.append(REV.get(v) or "{" + b[i:i + 2].hex() + "}")
            i += 2
    return "".join(out)


def render_if(raw, lab):
    """IF entries in the language, or None when one cannot be written (then the IF stays BYTES)."""
    toks, i, first = [], 2, True
    while raw[i] != 0x19:
        c, cat = raw[i], raw[i] & 0x38
        if cat in (0, 8, 0x10, 0x18):
            n = 4
        elif cat == 0x20:
            n = {0: 6, 1: 6, 4: 6, 2: 4, 3: 4, 5: 8}.get(c & 7, 4)
        else:
            n = 2
        e = raw[i:i + n]
        join = "and " if c & 0x80 else "or " if c & 0x40 else ""
        if c & 0xC0 == 0xC0:
            toks.append(f"raw({e.hex(' ')})")
        elif cat == 0 and c & 0x3F in (0, 1) and e[1] == 0:
            toks.append(f"{join}{'!' if c & 1 else ''}trigger({struct.unpack_from('<H', e, 2)[0]})")
        elif cat == 8 and c & 7 <= 5 and e[1] == 0:
            cmp = [k for k, v in A.CMP.items() if v == c & 7][0]
            toks.append(f"{join}pstat[0x{e[2]:02X}] {cmp} {e[3]}")
        elif c in (0x10, 0x18) and e[1] == 0:
            toks.append(f"{'then' if c == 0x10 else 'else'} {lab(struct.unpack_from('<H', e, 2)[0])}")
        elif cat in (0x10, 0x18):
            return None                     # a jump with extra bits: its target could not move
        else:
            toks.append(f"raw({e.hex(' ')})")
        first = False
        i += n
    return " ".join(toks)


def render(data, i, end, lab, rev):
    """(line, relocatable) for the instruction at i..end; lab: offset -> label text, rev: label -> offset."""
    raw, op = data[i:end], data[i]
    line = None
    if op == 0x19:
        conds = render_if(raw, lab)
        line = f"IF {conds}" if conds is not None else None
    elif op == 0x1A and raw[1] == 0 and raw.endswith(A.END_TEXT):
        line = f'TEXT "{render_text(raw[2:-4])}"'
    elif op == 0x10:
        n = raw[1]
        targets = struct.unpack_from(f"<{n}H", raw, 2)
        body = raw[2 + 2 * n:box_end(data, i, end) - i]
        tail = raw[len(body) + 2 + 2 * n:]
        cancel = {b"": "none", CANCEL_STUB: "next", CANCEL_STUB + b"\xfe\x00": "end"}.get(bytes(tail))
        if cancel is None and len(tail) == 6 and tail[:4] == CANCEL_STUB + b"\x16\x00":
            cancel = lab(struct.unpack_from("<H", tail, 4)[0])
        if body[:2] == TEXT_HEAD and body.endswith(A.END_TEXT) and cancel is not None:
            line = f"SELECT {' '.join(lab(t) for t in targets)} cancel {cancel} \"{render_text(body[2:-4])}\""
    elif op == 0x18:
        n = struct.unpack_from("<H", raw, 2)[0]
        line = f"SWITCH 0x{raw[1]:02X} " + " ".join(lab(t) for t in struct.unpack_from(f"<{n}H", raw, 4))
    else:
        name = next((k for k, (c, _) in A.SCHEMA.items() if c == op), None)
        if name:
            fields, vals, p = A.SCHEMA[name][1], [], 1
            for f in fields:
                if f == "x":
                    p += 1
                elif f in "hL":
                    v = struct.unpack_from("<H", raw, p)[0]
                    vals.append(lab(v) if f == "L" else str(v))
                    p += 2
                else:
                    vals.append(f"0x{raw[p]:02X}")
                    p += 1
            line = f"{name} {' '.join(vals)}".rstrip()
    if line is not None:
        try:
            if A.encode(line, "lift", rev) == bytes(raw):
                return line, True
        except (SyntaxError, IndexError, struct.error, ValueError):
            pass
    jumps = op in (0x10, 0x13, 0x16, 0x18, 0x19)
    return f"BYTES {raw.hex(' ')}   ; {D.insn(bytearray(data) + bytearray(64), i)[0]}", not jumps


def lift(data, prefix="", relocatable=False, tables=None):
    """The whole script as text (assembles back to `data`, up to its trailing zero padding). relocatable: every jump
    written with a label (prefix_L_xxxx) and no table order or fixed offsets, so the text can sit in a bigger script
    (new sections before it); ValueError when the script cannot be written that way. Jump tables are decoded
    (JUMP_TABLES) unless they lead into data (data_tables): then a plain lift falls back to not decoding them and a
    relocatable one fails."""
    tables = JUMP_TABLES if tables is None else tables
    if tables and not relocatable:
        try:
            return _lift(data, prefix, relocatable, True)
        except ValueError:
            return _lift(data, prefix, relocatable, False)
    return _lift(data, prefix, relocatable, tables)


def _lift(data, prefix, relocatable, tables):
    secs, head = table(data)
    insns = decode(data, [o for _, o in secs], tables)
    starts = sorted(insns)
    for a, b in zip(starts, starts[1:]):
        if insns[a][0] > b:
            raise ValueError(f"instructions overlap at 0x{a:X} / 0x{b:X}")
    end = max([insns[s][0] for s in starts] + [len(data.rstrip(b"\0"))] + [o for _, o in secs])
    end += end % 2
    inside = {o for _, o in secs if o not in insns and (o % 2 or any(s < o < insns[s][0] for s in starts))}
    if relocatable and inside:
        raise ValueError("a section entry points inside an instruction")
    secs_here = [(s, o) for s, o in secs if o not in inside]
    targets = {t for s in starts for t in insns[s][1]}
    names = {t: f"@{prefix + '_' if prefix else ''}L_{t:04X}" for t in targets}
    marks = sorted(set(targets) | {o for _, o in secs_here} | set(starts) | {end})
    by_off = {}
    for s, o in secs_here:
        by_off.setdefault(o, []).append(s)
    out = [] if relocatable else ["order " + " ".join(f"0x{s:X}" for s, _ in secs)]
    out += [f"section 0x{s:X} = 0x{o:X}   ; points inside an instruction" for s, o in secs if o in inside]
    pos, emitted = head, set()
    lab = lambda t: names.get(t, f"0x{t:X}")  # noqa: E731
    rev = {v: k for k, v in names.items()}
    while pos < end or pos in by_off:
        for s in by_off.get(pos, []):   # a repeated id is a dead table entry (getScriptSection finds the first)
            out.append(f"\nsection 0x{s:X}" + (" again" if s in emitted else ""))
            emitted.add(s)
        if pos in names:
            out.append(f"{names[pos]}:")
        if pos >= end:
            break
        if pos in insns:
            line, movable = render_at(data, insns, pos, lab, rev)
            if relocatable and not movable:
                raise ValueError(f"the jump at 0x{pos:X} cannot be moved ({line})")
            out.append("    " + line)
            pos = insns[pos][0]
        else:   # bytes nothing reaches: kept as they are, cut at the next mark
            nxt = next(m for m in marks if m > pos)
            if (nxt - pos) % 2:
                raise ValueError(f"odd gap at 0x{pos:X}")
            out.append(f"    BYTES {data[pos:nxt].hex(' ')}")
            pos = nxt
    return "\n".join(out) + "\n", end


def lift_section(data, section, prefix):
    """One section's code (everything reachable from it) as text with labels prefix_L_xxxx, ready to place under a
    new section line. ValueError when a jump could not be written with a label."""
    secs, _ = table(data)
    entry = dict(secs).get(section)
    if entry is None:
        raise ValueError(f"no section 0x{section:X}")
    insns = decode(data, [entry], not data_tables(data))
    targets = {t for s in insns for t in insns[s][1]}
    names = {t: f"@{prefix}_L_{t:04X}" for t in targets | {entry}}
    lab = lambda t: names.get(t, f"0x{t:X}")  # noqa: E731
    rev = {v: k for k, v in names.items()}
    out = [f"    JUMP_TO {names[entry]}"] if entry != min(insns) else []
    for i in sorted(insns):
        if i in names and (i != entry or out):
            out.append(f"{names[i]}:")
        line, movable = render_at(data, insns, i, lab, rev)
        if not movable:
            raise ValueError(f"section 0x{section:X}: the jump at 0x{i:X} cannot be moved ({line})")
        out.append("    " + line)
    return "\n".join(out) + "\n"


def check(scripts):
    bad = 0
    for k, data in sorted(scripts.items()):
        try:
            text, end = lift(data)
            got, _ = A.assemble(text, f"script {k}", pad=False, max_size=None)
            ok = got == data[:end] and not any(data[end:])
        except (ValueError, SyntaxError) as ex:
            ok, got = False, str(ex).encode()
        if not ok:
            bad += 1
            n = next((i for i in range(min(len(got), len(data))) if got[i] != data[i]), None)
            print(f"script {k}: differs ({len(data)} B, first difference at {n})" if n is not None else f"script {k}: {got[:80]!r}")
    typed = sum(1 for k, d in scripts.items() for line in lift(d)[0].splitlines() if line.startswith("    ") and "BYTES" not in line)
    raw = sum(1 for k, d in scripts.items() for line in lift(d)[0].splitlines() if "BYTES" in line)
    print(f"{len(scripts) - bad} of {len(scripts)} scripts lift and assemble back byte for byte; {typed} typed lines, {raw} BYTES lines")
    return bad == 0


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit("usage: dw1_script_lift.py <script id> [--section N --prefix p] [--disc PATH] | check [--disc PATH]")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    scripts = retail_scripts(a[a.index("--disc") + 1] if "--disc" in a else DISC)
    if a[0] == "check":
        sys.exit(0 if check(scripts) else 1)
    data = scripts[int(a[0], 0)]
    if "--section" in a:
        print(lift_section(data, int(a[a.index("--section") + 1], 0), a[a.index("--prefix") + 1] if "--prefix" in a else "s"), end="")
    else:
        print(lift(data)[0], end="")


if __name__ == "__main__":
    main()
