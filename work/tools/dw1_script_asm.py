# Assembles DW1 event scripts (the DG.SCN / MAPHEAD.SCN format) from a small text language with sections, labels, typed ops, IF conditions, menus and US text; dw1_script_lift.py writes the same language from retail scripts (stdlib only).
#   python dw1_script_asm.py <in.dws> <out.bin> [--listing] [--set NAME=VALUE ...] [--disc PATH (for #lift)]
# Language (one instruction per line, ';' starts a comment):
#   section 0x51                 a section: its id goes in the script's table (0x100: a mod screen's map head)
#   order 0xfe 0x51 ...          (optional) the table's order when it is not the order of the section lines
#   section 0x34 = 0x1615        a table entry with a fixed offset (lifted retail tables point a few into text)
#   @label:                      a jump target
#   SET_SCRIPT 222 239           typed ops take numbers (decimal or 0x..) and @labels; see SCHEMA
#   IF pstat[0x11] == 2 and trigger(219) else @label
#                                conditions: trigger(n), !trigger(n), pstat[a] OP b, raw(hex) (an entry's own bytes);
#                                joins: and / or (none: the result restarts from this condition);
#                                jumps: else @l (if false), then @l (if true)
#   TEXT "Line one.|Line two."   US text: '|' starts a new line, {01 06} is a raw 2-byte control unit
#   SELECT @yes @no "Yes|No"     a menu: one jump per line of the text. Triangle (cancel) jumps to the last one
#                                (retail's rule: its menus put the "no / leave" line last and cancel to it, or end)
#   SELECT @a @b cancel @x "A|B" Triangle jumps to @x instead; cancel end: Triangle ends the section; cancel next:
#                                the code written after the menu is Triangle's; cancel none: nothing (as 23 retail
#                                menus: Triangle then runs whatever bytes follow). 'cancel X' may also follow the text.
#                                On Triangle the game goes on at the menu text's end + 2 (tickSelectionDialogue:
#                                DIALOGUE_SELECTION.endPointer); a menu is written as retail's: the text, 12 00, then
#                                JUMP_TO @x or END_SECTION (cancel next: 12 00 only).
#   SWITCH 0x2a @a @b @c         jump by a pstat's value
#   BYTES 64 13                  raw bytes (any op the schema does not know)
#   #lift 162 0x33 mk            (g9 builds) a retail section's code here, labels prefixed with mk_
#   #lift-script 178 h           (g9 builds) a whole retail script with its sections, labels prefixed with h_
#   #sub ~regex~replacement~     rewrites the block just lifted (any separator; \n spans lines)
# Format after the decomp's script_interp.c: word 0 = where the code starts, then (section, offset) pairs up to
# 0xFFFF; every op is a whole number of 2-byte units. The game reads a script in whole sectors: the output is padded
# to 2048 bytes and must stay within MAP_SCRIPT_BUFFER (0x4000 in the US build).
import re
import struct
import sys
from pathlib import Path

MAX_SIZE = 0x4000
CANCEL_STUB = b"\x12\x00"   # after a menu's text: where Triangle goes on (+2), then the cancel code (see SELECT)

# op: (code, fields) with x = zero byte, b = u8, h = u16, L = u16 label (jump target), after the op byte.
SCHEMA = {
    "JUMP_AND_LINK": (0x13, "xL"), "JUMP_RETURN": (0x15, "b"), "JUMP_TO": (0x16, "xL"),
    "JUMP_TO_FILE": (0x17, "xhh"), "JUMP_TO_FILE_AND_LINK": (0x14, "xhh"), "SET_DIALOG_OWNER": (0x1B, "b"),
    "SET_TRIGGER": (0x1C, "xh"), "UNSET_TRIGGER": (0x1D, "xh"), "SET_PSTAT": (0x1E, "xbb"),
    "ADD_TO_PSTAT": (0x1F, "xbb"), "REDUCE_PSTAT": (0x20, "xbb"), "STORE_DIGIMON_TYPE": (0x22, "b"),
    "LOAD_DIGIMON": (0x46, "b"), "SET_DIGIMON": (0x47, "bbb"), "UNLOAD_ENTITY": (0x48, "b"),
    "CALL_DIGIMON_ROUTINE": (0x49, "b"), "WAIT_FOR_ENTITY": (0x4A, "b"), "WARP_TO": (0x4B, "bbb"),
    "SET_BGM": (0x5D, "b"), "STOP_BGM": (0x5E, "b"), "CALL_ROUTINE": (0x64, "b"), "SECTION_ON_EXIT": (0x7B, "b"),
    "SET_SCRIPT": (0xFB, "xhh"), "END_SECTION": (0xFE, "b"), "END_SCRIPT": (0xFF, "b"),
}
DEFAULTS = {"END_SECTION": [0], "END_SCRIPT": [0], "STOP_BGM": [0], "JUMP_RETURN": [0]}
CMP = {"==": 0, "!=": 1, ">=": 2, "<=": 3, ">": 4, "<": 5}

# US text: each character's 2 bytes as the retail scripts write it (measured over all of them) and the US font
# draws it (font.c CHAR_TO_GLYPH_TABLE, US block)
CHARS = {" ": 0x8140, "!": 0x8149, "'": 0x8175, ",": 0x8143, "-": 0x817C, ".": 0x8142, ":": 0x8146, "?": 0x8148,
         "+": 0x817B, ";": 0x8147, "=": 0x8181}
CHARS.update({chr(ord("A") + i): 0x8260 + i for i in range(26)})
CHARS.update({chr(ord("a") + i): 0x8281 + i for i in range(26)})
CHARS.update({chr(ord("0") + i): 0x824F + i for i in range(10)})
NEWLINE, END_TEXT = b"\x0d\x00", b"\x0d\x00\x00\x00"
IF_TOKENS = re.compile(r"\s*(?:(?P<join>and|or)\b|(?P<neg>!?)trigger\((?P<trig>\w+)\)|"
                       r"pstat\[(?P<ps>\w+)\]\s*(?P<cmp>==|!=|>=|<=|>|<)\s*(?P<val>\w+)|raw\((?P<raw>[0-9a-fA-F ]+)\)|"
                       r"(?P<jmp>then|else)\s+(?P<target>@\w+|0x[0-9a-fA-F]+|\d+))")


def num(tok):
    if isinstance(tok, int):
        return tok
    try:
        return int(tok, 0)
    except ValueError:
        raise SyntaxError(f"not a number: {tok!r}") from None


def encode_text(s, where):
    out, i = bytearray(), 0
    while i < len(s):
        c = s[i]
        if c == "|":
            out += NEWLINE
        elif c == "{":
            j = s.index("}", i)
            raw = bytes.fromhex(s[i + 1:j])
            if len(raw) % 2:
                raise SyntaxError(f"{where}: a raw text unit is 2 bytes ({s[i:j + 1]})")
            out += raw
            i = j
        elif c in CHARS:
            out += struct.pack(">H", CHARS[c])
        else:
            raise SyntaxError(f"{where}: the US font has no {c!r}")
        i += 1
    return bytes(out)


def encode_if(text, where, lab):
    out, join, pos, text = bytearray(), None, 0, text.strip()
    while pos < len(text):
        m = IF_TOKENS.match(text, pos)
        if not m or m.end() == pos:
            raise SyntaxError(f"{where}: cannot read the condition at {text[pos:]!r}")
        pos = m.end()
        if m.group("join"):
            join = m.group("join")
            continue
        flag = {"and": 0x80, "or": 0x40}.get(join, 0)   # scriptIfInstruction: none = this condition alone
        if m.group("trig") is not None:
            out += struct.pack("<BBH", flag | (1 if m.group("neg") else 0), 0, num(m.group("trig")))
        elif m.group("ps") is not None:
            out += struct.pack("<BBBB", flag | 0x08 | CMP[m.group("cmp")], 0, num(m.group("ps")), num(m.group("val")))
        elif m.group("raw") is not None:
            if join:
                raise SyntaxError(f"{where}: raw(...) carries its own join bits")
            out += bytes.fromhex(m.group("raw"))
        else:
            if join:
                raise SyntaxError(f"{where}: no and/or before {m.group('jmp')}")
            out += struct.pack("<BBH", 0x10 if m.group("jmp") == "then" else 0x18, 0, lab(m.group("target")))
        join = None
    return b"\x19\x00" + bytes(out) + b"\x19\x00"


def strip_comment(line):
    """The line without its ';' comment (a ';' inside quotes is text)."""
    quoted = False
    for i, c in enumerate(line):
        if c == '"':
            quoted = not quoted
        elif c == ";" and not quoted:
            return line[:i]
    return line


def preprocess(src, lift=None, lift_script=None):
    """Expands '#lift SCRIPT SECTION PREFIX' (one retail section's code, lift(script, section, prefix) -> text) and
    '#lift-script SCRIPT PREFIX' (a whole retail script with its sections, lift_script(script, prefix) -> text); the
    '#sub ~pattern~replacement~' lines after one rewrite its block as one text (patterns may span lines), and
    must each change something."""
    out, block = [], None
    for line in src.splitlines():
        s = line.strip()
        if s.startswith("#lift"):
            parts = strip_comment(s).split()
            if block is not None:
                out.append(block)
            if parts[0] == "#lift-script":
                if lift_script is None:
                    raise SyntaxError("#lift-script needs the disc (run through g9_maps.py or with --disc)")
                block = lift_script(num(parts[1]), parts[2])
            else:
                if lift is None:
                    raise SyntaxError("#lift needs the disc (run through g9_maps.py or with --disc)")
                block = lift(num(parts[1]), num(parts[2]), parts[3])
        elif s.startswith("#sub"):
            if block is None:
                raise SyntaxError("#sub without a #lift before it")
            rest = s[4:].strip()
            _, pat, rep, _ = rest.split(rest[0])
            new = re.sub(pat, rep, block)
            if new == block:
                raise SyntaxError(f"#sub changed nothing: {pat!r}")
            block = new
        elif block is not None and (not s or s.startswith(";")):
            continue   # blank and comment lines between a lift's #sub lines keep the block open
        else:
            if block is not None:
                out.append(block)
                block = None
            out.append(line)
    if block is not None:
        out.append(block)
    return chr(10).join(out)


def assemble(src, name="script", pad=True, max_size=MAX_SIZE):
    """Script bytes (padded to 2048 unless pad=False) and a listing [(offset, text)]."""
    entries, items, order = [], [], None   # entries: [id, offset]; items: (kind, payload, where)
    for n, line in enumerate(src.splitlines(), 1):
        where, line = f"{name}:{n}", strip_comment(line).strip()
        if not line:
            continue
        if m := re.fullmatch(r"section\s+(\w+)\s*=\s*(\w+)", line):   # a table entry with its own offset
            entries.append([num(m.group(1)), num(m.group(2))])
        elif m := re.fullmatch(r"section\s+(\w+)(\s+again)?", line):
            # 'again': a second table entry with the same id (getScriptSection only ever finds the first)
            if num(m.group(1)) in [e[0] for e in entries] and not m.group(2):
                raise SyntaxError(f"{where}: section 0x{num(m.group(1)):X} twice (write 'again' for a dead copy)")
            entries.append([num(m.group(1)), None])
            items.append(("section", entries[-1], where))
        elif m := re.fullmatch(r"order((?:\s+\w+)+)", line):
            order = [num(v) for v in m.group(1).split()]
        elif m := re.fullmatch(r"(@\w+):", line):
            items.append(("label", m.group(1), where))
        else:
            items.append(("op", line, where))
    if order is not None and sorted(order) != sorted(e[0] for e in entries):
        raise SyntaxError(f"{name}: 'order' must list every section entry once")
    head = 2 + 4 * len(entries) + 2
    labels, pos = {}, head                       # pass 1: where every label lands
    for kind, payload, where in items:
        if kind == "label":
            if payload in labels:
                raise SyntaxError(f"{where}: {payload} twice")
            labels[payload] = pos
        elif kind == "op":
            pos += len(encode(payload, where, None))
    pos, out, listing = head, bytearray(), []
    for kind, payload, where in items:           # pass 2: the bytes
        if kind == "section":
            payload[1] = pos
        elif kind == "op":
            code = encode(payload, where, labels)
            listing.append((pos, payload))
            out += code
            pos += len(code)
    if order is not None:   # entries with the same id fill the order's repeats in the order they were written
        left = list(entries)
        entries = [left.pop(next(k for k, e in enumerate(left) if e[0] == s)) for s in order]
    table = struct.pack("<H", head) + b"".join(struct.pack("<HH", s, off) for s, off in entries)
    data = table + struct.pack("<H", 0xFFFF) + bytes(out)
    if pad:
        data += bytes(-len(data) % 2048)
    if max_size and len(data) > max_size:
        raise SyntaxError(f"{name}: {len(data)} bytes, more than the game's 0x{max_size:X}-byte script buffer")
    return data, listing


def encode(line, where, labels):
    """The bytes of one instruction; labels None = size only (labels resolve to 0)."""
    op, _, rest = line.partition(" ")
    rest = rest.strip()

    def lab(t):
        if not t.startswith("@"):
            return num(t)
        if labels is None:
            return 0
        if t not in labels:
            raise SyntaxError(f"{where}: no label {t}")
        return labels[t]
    if op == "TEXT":
        m = re.fullmatch(r'"(.*)"', rest)
        if not m:
            raise SyntaxError(f'{where}: TEXT "..."')
        return b"\x1a\x00" + encode_text(m.group(1), where) + END_TEXT
    if op == "IF":
        return encode_if(rest, where, lab)
    if op == "SELECT":
        m = re.fullmatch(r'((?:@\w+\s+)+)(?:cancel\s+(@\w+|end|next|none)\s+)?"(.*)"(?:\s+cancel\s+(@\w+|end|next|none))?',
                         rest)
        if not m or (m.group(2) and m.group(4)):
            raise SyntaxError(f'{where}: SELECT @a @b [cancel @x|end|next|none] "A|B"')
        targets = m.group(1).split()
        if len(targets) != m.group(3).count("|") + 1:
            raise SyntaxError(f"{where}: one jump per menu line")
        cancel = m.group(2) or m.group(4) or targets[-1]
        stub = {"none": b"", "next": CANCEL_STUB, "end": CANCEL_STUB + b"\xfe\x00"}.get(cancel)
        if stub is None:
            stub = CANCEL_STUB + b"\x16\x00" + struct.pack("<H", lab(cancel))
        return (bytes([0x10, len(targets)]) + b"".join(struct.pack("<H", lab(t)) for t in targets) + b"\x1a\x00" +
                encode_text(m.group(3), where) + END_TEXT + stub)
    if op == "SWITCH":
        p = rest.split()
        if len(p) < 2:
            raise SyntaxError(f"{where}: SWITCH pstat @a @b ...")
        return bytes([0x18, num(p[0])]) + struct.pack("<H", len(p) - 1) + b"".join(struct.pack("<H", lab(t)) for t in p[1:])
    if op == "BYTES":
        b = bytes(num("0x" + t) if not t.startswith("0x") else num(t) for t in rest.split())
        if len(b) % 2:
            raise SyntaxError(f"{where}: BYTES must be a whole number of 2-byte units")
        return b
    if op not in SCHEMA:
        raise SyntaxError(f"{where}: unknown op {op} (use BYTES)")
    code, fields = SCHEMA[op]
    vals = rest.split() if rest else DEFAULTS.get(op, [])
    want = len(fields.replace("x", ""))
    if len(vals) != want:
        raise SyntaxError(f"{where}: {op} takes {want} values ({fields})")
    out, k = bytearray([code]), 0
    for f in fields:
        if f == "x":
            out.append(0)
            continue
        v = vals[k]
        k += 1
        if f == "L":
            out += struct.pack("<H", lab(v))
        elif f == "h":
            out += struct.pack("<H", num(v) & 0xFFFF)
        else:
            out.append(num(v) & 0xFF)
    if len(out) % 2:
        raise SyntaxError(f"{where}: {op} is {len(out)} bytes, not whole 2-byte units")
    return bytes(out)


def find_section(data, section):
    """Offset of `section` in an assembled script (getScriptSection), or None."""
    p = 2
    while p + 4 <= len(data):
        s, off = struct.unpack_from("<HH", data, p)
        if s == 0xFFFF:
            return None
        if s == section:
            return off
        p += 4
    return None


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit("usage: dw1_script_asm.py <in.dws> <out.bin> [--listing] [--set NAME=VALUE ...] [--disc PATH]")
    src = Path(a[0]).read_text(encoding="utf-8")
    for k, v in enumerate(a):   # --set SCRIPT=222: $SCRIPT in the source (g9_maps.py sets SCRIPT and SCREEN)
        if v == "--set":
            name, val = a[k + 1].split("=", 1)
            src = src.replace(f"${name}", val)
    lift = None
    if "--disc" in a:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import dw1_script_lift as L
        scripts = L.retail_scripts(a[a.index("--disc") + 1])
        lift = lambda s, sec, pre: L.lift_section(scripts[s], sec, pre)  # noqa: E731
        lift_script = lambda s, pre: L.lift(scripts[s], pre, relocatable=True)[0]  # noqa: E731
    else:
        lift_script = None
    try:
        data, listing = assemble(preprocess(src, lift, lift_script), Path(a[0]).name)
    except SyntaxError as e:
        sys.exit(f"error: {e}")
    Path(a[1]).write_bytes(data)
    if "--listing" in a:
        for off, text in listing:
            print(f"  {off:04X}  {text}")
    print(f"{a[0]} -> {a[1]} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
