# Disassemble DW1 map scripts (SCN\MAPHEAD.SCN = script 0, SCN\DG.SCN = scripts 1..) from a disc image, after the decomp's script.h and script_interp.c.
#   python dw1_script_disasm.py <disc .bin/.cue> <script id> [--section N] [--raw FILE (a dumped script instead of the disc)]
import re
import struct
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from dw1_disc import iso_files, read_sector  # noqa: E402

# op: (name, operand bytes after the op byte); None = decoded specially
OPS = {
    0x10: ("SET_SELECTION", None), 0x13: ("JUMP_AND_LINK", 3), 0x14: ("JUMP_TO_FILE_AND_LINK", 5),
    0x15: ("JUMP_RETURN", 1), 0x16: ("JUMP_TO", 3), 0x17: ("JUMP_TO_FILE", 5), 0x18: ("SWITCH", None),
    0x19: ("IF", None), 0x1A: ("SHOW_TEXTBOX", None), 0x1B: ("SET_DIALOG_OWNER", 1), 0x1C: ("SET_TRIGGER", 3),
    0x1D: ("UNSET_TRIGGER", 3), 0x1E: ("SET_PSTAT", 3), 0x1F: ("ADD_TO_PSTAT", 3), 0x20: ("REDUCE_PSTAT", 3),
    0x21: ("STORE_MAP_ID", 1), 0x22: ("STORE_DIGIMON_TYPE", 1), 0x23: ("SET_INVENTORY_SIZE", 1),
    0x24: ("STORE_RANDOM", 3), 0x25: ("STORE_DATE", 1), 0x26: ("SET_TEXTBOX_SIZE", 3), 0x27: ("FADEOUT_HUD", 1),
    0x28: ("GIVE_ITEM", 3), 0x29: ("REMOVE_ITEM", 3), 0x2A: ("ADD_MONEY", 5), 0x2B: ("REDUCE_MONEY", 5),
    0x2C: ("COMPARE_DATE", 9), 0x2D: ("LEARN_MOVE", 1), 0x2E: ("UNUSED_2E", 1), 0x2F: ("GIVE_CARD", 1),
    0x30: ("TAKE_CARD", 1), 0x31: ("SET_MERIT", 3), 0x32: ("ADD_MERIT", 3), 0x33: ("REDUCE_MERIT", 3),
    0x34: ("SET_STAT", 3), 0x35: ("ADD_STAT", 3), 0x36: ("REDUCE_STAT", 3), 0x37: ("ADVANCE_TO_DATE_AT", 1),
    0x38: ("ADD_MINUTES_TO_DATE_AT", 5), 0x39: ("ADD_MINUTES_TO_DATE_AT_2", 5), 0x3A: ("UNUSED_3A", 3),
    0x3B: ("UNUSED_3B", 3), 0x3C: ("UNUSED_3C", 3), 0x3D: ("UNUSED_3D", 1), 0x3E: ("UNUSED_3E", 1),
    0x3F: ("STORE_DIGIMON_VALUE", 3), 0x46: ("LOAD_DIGIMON", 1), 0x47: ("SET_DIGIMON", 3), 0x48: ("UNLOAD_ENTITY", 1),
    0x49: ("CALL_DIGIMON_ROUTINE", 1), 0x4A: ("WAIT_FOR_ENTITY", 1), 0x4B: ("WARP_TO", 3),
    0x4C: ("ENTITY_LOOK_AT_ENTITY", 3), 0x4D: ("ENTITY_SET_ROTATION", 3), 0x4E: ("ENTITY_WALK_TO", 7),
    0x4F: ("MOVE_CAMERA_TO", 5), 0x50: ("MOVE_CAMERA_TO_ENTITY", 3), 0x51: ("ENTITY_WALK_TO_ENTITY", 3),
    0x52: ("ENTITY_WALK_TO_WITH_CAMERA", 7), 0x53: ("ENTITY_WALK_TO_ENTITY_WITH_CAMERA", 3),
    0x54: ("RESET_ENTITY_ORIGIN", 1), 0x55: ("SET_TEXTBOX_ORIGIN", 7), 0x56: ("PLAY_ANIMATION", 3),
    0x57: ("SET_OBJ_VISIBILITY", 3), 0x58: ("TELEPORT", 1), 0x5A: ("PLAY_SOUND", 3), 0x5B: ("UNUSED_5B", 1),
    0x5C: ("UNUSED_5C", 1), 0x5D: ("SET_BGM", 1), 0x5E: ("STOP_BGM", 1), 0x5F: ("UNUSED_5F", 1),
    0x64: ("CALL_ROUTINE", 1), 0x65: ("REMOVE_CONDITION", 1), 0x66: ("START_BATTLE", 1), 0x67: ("DELAY", 3),
    0x68: ("SET_TEXTBOX_MODE", 3), 0x69: ("DEAL_DAMAGE", 1), 0x6A: ("SET_AUTOTALK", 3), 0x6B: ("DATA", None),
    0x6C: ("ENTITY_MOVE_TO", 7), 0x6D: ("ENTITY_MOVE_TO_ENTITY", 3), 0x6E: ("ENTITY_MOVE_TO_WITH_CAMERA", 7),
    0x6F: ("ENTITY_MOVE_TO_ENTITY_WITH_CAMERA", 3), 0x70: ("ROTATE_3D_OBJECT", 3), 0x71: ("MOVE_OBJECT_TO", 9),
    0x72: ("ENTITY_MOVE_TO_AXIS", 5), 0x73: ("ENTITY_MOVE_TO_AXIS_WITH_CAMERA", 5), 0x74: ("SPAWN_ITEM", 5),
    0x75: ("SPAWN_CHEST", 11), 0x76: ("SPAWN_BOULDER", 1), 0x77: ("MOVE_BOULDER", 5), 0x78: ("DESPAWN_BOULDER", 1),
    0x79: ("UNLOAD_DIGIMON", 1), 0x7A: ("COPY_PSTAT", 3), 0x7B: ("SECTION_ON_EXIT", 1),
    0x7C: ("SET_RECT_IMPASSABLE", 7), 0x7D: ("SPAWN_SPRITE_AT_LOCATION", 9), 0x7E: ("SPAWN_SPRITE_AT_ENTITY", 3),
    0xFB: ("SET_SCRIPT", 5), 0xFE: ("END_SECTION", 1), 0xFF: ("END_SCRIPT", 1),
}
CMP = ["==", "!=", ">=", "<=", ">", "<", "?6", "?7"]
# DW1's text uses Japanese punctuation glyphs for English punctuation
PUNCT = {"。": ".", "「": "'", "」": "'", "、": ",", "・": "-"}
STOPS = {0x10, 0x15, 0x16, 0x17, 0xFE, 0xFF}   # control does not fall through (a menu jumps to a choice)


def text(d, i):
    """Decoded text from i (script_textbox.c showTextbox), and the offset after it."""
    out = []
    while i + 1 < len(d):
        c = d[i]
        if c == 3:
            out.append(f"{{3 {d[i + 1:i + 4].hex()}}}")
            i += 4
        elif c == 13:
            if d[i + 2] == 0:
                return "".join(out), i + 4
            out.append("/")
            i += 2
        elif c in (4, 7, 8, 9, 17, 18):
            out.append(f"{{{ {4: 'pstat', 7: 'digimon', 8: 'move', 9: 'item', 17: 'bgm', 18: 'cup'}[c]} p{d[i + 1]:02X}}}")
            i += 2
        elif c in (5, 6, 10, 11, 16, 19, 20, 21):
            out.append(f"{{{ {5: 'tamer', 6: 'partner', 10: 'money', 11: 'merit', 16: 'shopvar', 19: 'cups won', 20: 'wins', 21: 'cups lost'}[c]}}}")
            i += 2
        elif c in (1, 2, 12, 14):
            i += 2   # colour / layout controls
        else:
            try:
                ch = unicodedata.normalize("NFKC", bytes(d[i:i + 2]).decode("cp932"))
                out.append(PUNCT.get(ch, ch))
            except UnicodeDecodeError:
                out.append(f"<{d[i]:02X}{d[i + 1]:02X}>")
            i += 2
    return "".join(out), i


def if_entries(d, i):
    """IF entries from i (after the IF's skipped byte): [(text, jump target or None)], offset after the closing 0x19."""
    out = []
    while True:
        c = d[i]
        if c == 0x19:
            return out, i + 2
        cat, a = c & 0x38, d[i + 2:i + 8]
        join = "and " if c & 0x80 else "or " if c & 0x40 else ""   # scriptIfInstruction: 0x80 and, 0x40 or
        if cat == 0:
            t = struct.unpack_from("<H", a)[0]
            out.append((f"{join}{'!' if c & 7 else ''}trigger({t})", None))
            i += 4
        elif cat == 8:
            out.append((f"{join}pstat[0x{a[0]:02X}] {CMP[c & 7]} {a[1]}", None))
            i += 4
        elif cat in (0x10, 0x18):
            t = struct.unpack_from("<H", a)[0]
            out.append((f"if {'true' if cat == 0x10 else 'false'} goto 0x{t:04X}", t))
            i += 4
        elif cat == 0x20:
            sub = c & 7
            if sub in (0, 1, 4):
                v = struct.unpack_from("<h" if sub == 0 and a[0] == 9 else "<H", a, 2)[0]
                what = {0: f"stat[{a[0]}]", 1: f"card[{a[0]}]", 4: f"item_count[0x{a[0]:02X}]"}[sub]
                out.append((f"{join}{what} {CMP[a[1] & 7]} {v}", None))
                i += 6
            elif sub in (2, 3):
                what = f"has_move({a[0]})" if sub == 2 else f"condition & 0x{a[0]:02X}"
                out.append((f"{join}{'!' if a[1] else ''}{what}", None))
                i += 4
            elif sub == 5:
                v = struct.unpack_from("<i", a, 2)[0]
                out.append((f"{join}money {CMP[a[1] & 7]} {v}", None))
                i += 8
            else:
                out.append((f"?compare {c:02X}", None))
                i += 4
        else:
            out.append((f"?entry {c:02X}", None))
            i += 2


def insn(d, i):
    """(text, targets, next offset) of the instruction at i."""
    op = d[i]
    name, n = OPS.get(op, (f"OP_{op:02X}", 1))
    if op == 0x19:
        ents, nxt = if_entries(d, i + 2)
        return "IF " + "; ".join(e for e, _ in ents), [t for _, t in ents if t is not None], nxt
    if op == 0x1A:
        s, nxt = text(d, i + 2)
        return f'TEXT "{s}"', [], nxt
    if op == 0x10:
        count = d[i + 1]
        targets = list(struct.unpack_from(f"<{count + 1}H", d, i + 2))
        s, nxt = text(d, i + 2 + (count + 1) * 2)
        # the menu ends with its text: the first choice's code can start right there (script 6 at 0x7C2)
        return f'SELECT {", ".join(f"0x{t:04X}" for t in targets[:count])} "{s}"', targets[:count], nxt
    if op == 0x18:
        count = struct.unpack_from("<H", d, i + 2)[0]
        targets = list(struct.unpack_from(f"<{count}H", d, i + 4))
        return f"SWITCH pstat[0x{d[i + 1]:02X}] -> {', '.join(f'0x{t:04X}' for t in targets)}", targets, i + 4 + 2 * count
    if op == 0x6B:
        j = i + 2
        while d[j] != 0xFF:
            j += 1
        return f"DATA {d[i + 2:j].hex(' ')}", [], (j + 2) & ~1
    args = d[i + 1:i + 1 + n]
    if op in (0x13, 0x16):
        t = struct.unpack_from("<H", args, 1)[0]
        return f"{name} 0x{t:04X}", [t], i + 1 + n
    if op in (0x1C, 0x1D):
        return f"{name} {struct.unpack_from('<H', args, 1)[0]}", [], i + 1 + n
    if op in (0x1E, 0x1F, 0x20):
        return f"{name} pstat[0x{args[1]:02X}] {args[2]}", [], i + 1 + n
    if op in (0x14, 0x17, 0xFB):
        s, sec = struct.unpack_from("<HH", args, 1)
        what = "map" if op == 0xFB else "section"
        return f"{name} script {s} {what} 0x{sec:X}", [], i + 1 + n
    return f"{name} {args.hex(' ')}".rstrip(), [], i + 1 + n


def load(disc, script_id):
    if disc.lower().endswith(".cue"):
        m = re.search(r'FILE\s+"([^"]+)"', Path(disc).read_text(errors="replace"))
        disc = str(Path(disc).parent / m.group(1))
    files = iso_files(disc)

    def read(name):
        lba, size, _ = files[name]
        with open(disc, "rb") as f:
            return b"".join(read_sector(f, lba + k) for k in range((size + 2047) // 2048))[:size]
    if script_id == 0:
        return read("MAPHEAD.SCN")
    dg = read("DG.SCN")
    start, end = struct.unpack_from("<II", dg, script_id * 4)
    return dg[start:end]


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit("usage: dw1_script_disasm.py <disc .bin/.cue> <script id> [--section N] [--raw FILE]")
    raw = a[a.index("--raw") + 1] if "--raw" in a else None
    d = bytearray(Path(raw).read_bytes() if raw else load(a[0], int(a[1], 0))) + bytearray(64)
    sections, p = [], 2
    while p + 4 <= len(d):
        sec, off = struct.unpack_from("<HH", d, p)
        if sec == 0xFFFF:
            break
        sections.append((sec, off))
        p += 4
    only = int(a[a.index("--section") + 1], 0) if "--section" in a else None
    starts = [(s, o) for s, o in sections if only is None or s == only]
    todo, seen, lines, labels = [o for _, o in starts], set(), {}, {o: f"section 0x{s:X}" for s, o in sections}
    while todo:
        i = todo.pop()
        while i not in seen and i < len(d) - 64:
            seen.add(i)
            try:
                s, targets, nxt = insn(d, i)
            except (struct.error, IndexError):
                lines[i] = "?? decode error"
                break
            lines[i] = s
            for t in targets:
                labels.setdefault(t, f"L_{t:04X}")
                todo.append(t)
            if d[i] in STOPS:
                break
            i = nxt
    for i in sorted(lines):
        if i in labels:
            print(f"\n{labels[i]}:")
        print(f"  {i:04X}  {lines[i]}")


if __name__ == "__main__":
    main()
