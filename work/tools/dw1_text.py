# English rewrite of DW1's event scripts: extract every text box and menu with its limits, check rewritten text against them (font, pixel width, lines, control codes, script sizes), and build the rewritten scripts (stdlib only).
#   python dw1_text.py extract <out dir> [--disc PATH] [--batches N]   -> boxes.json, scripts/<id>.txt, batches/NN.json
#   python dw1_text.py check <fixed.json ...> [--boxes boxes.json]     -> every problem, one per line; exit 1 if any
#   python dw1_text.py build <fixed dir> <out dir> [--disc PATH]       -> <out dir>/<script id>.bin for changed scripts
# fixed.json: {"<id>": "Line one.|Line two."} or {"<id>": ["page one", "page two"]} (a box may become several boxes;
# not in menus or custom-sized boxes). Ids are "<script>:<n>", the n-th TEXT / SELECT in the lifted script.
# Limits (font.c, script_textbox.c): the US font's glyph widths; a line at most LINE_PX pixels (the dialogue box is
# 262 wide, glyphs starting past x 244 are not drawn; retail lines reach 229) and 31 two-byte units (64-byte rows);
# lines per box: 3 under a speaker's name, 4 without one (owner 0xFF), never fewer than the retail box had; boxes in
# sections that size their own text box keep their line count and width; menus keep their option count. Text is
# game content: everything this writes belongs in work/out (ignored by git).
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_script_asm as A  # noqa: E402
import dw1_script_lift as L  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LINE_PX = 232
LINE_UNITS = 31
MAPHEAD_MAX = 0x61A8      # MAPHEAD_SCRIPT_BUFFER (US); the sector read spills into the offset table, re-read after it
SCRIPT_MAX = 0x4000       # MAP_SCRIPT_BUFFER (US)
NAME_PX = 72              # a Tamer / partner name ({0500} / {0600}): 6 capitals
INSERT_PX = {0x07: 120, 0x08: 120, 0x09: 120, 0x11: 160, 0x12: 160, 0x04: 24, 0x0A: 48, 0x0B: 32, 0x10: 40,
             0x13: 24, 0x14: 24, 0x15: 24}   # showTextbox's inserted names and numbers (widest expected)
BOX_OPS = ("SET_TEXTBOX_SIZE", "SET_TEXTBOX_MODE", "SET_TEXTBOX_ORIGIN")


def glyph_widths():
    """{glyph code: advance} from the US font (font.c, the US CHAR_TO_GLYPH_TABLE and GLYPH_DATA widths)."""
    src = (ROOT / "work/dw1/src/main/font.c").read_text(encoding="utf-8")
    us = src[src.index("#else\n// clang-format off\nuint16_t CHAR_TO_GLYPH_TABLE"):]   # the US block
    table = us[us.index("CHAR_TO_GLYPH_TABLE"):]
    codes = [int(v, 16) for v in re.findall(r"0x([0-9a-fA-F]{4})", table[:table.index("};")])]
    data = us[us.index("GLYPH_DATA[NUM_GLYPHS]"):]
    widths = [int(w) for w in re.findall(r"\},\s*(\d+)\s*\}", data[:data.index("\n};")])]
    return dict(zip(codes, widths))


WIDTHS = None


def line_px(line):
    """Pixel width of one line of the language's text (control units counted by what they show)."""
    global WIDTHS
    if WIDTHS is None:
        WIDTHS = glyph_widths()
    w, i = 0, 0
    while i < len(line):
        if line[i] == "{":
            j = line.index("}", i)
            u = bytes.fromhex(line[i + 1:j])
            i = j + 1
            if u[0] >= 0x80:
                w += WIDTHS.get(u[0] << 8 | u[1], 12)
            elif u[0] in (5, 6):
                w += NAME_PX
            else:
                w += INSERT_PX.get(u[0], 0)
            continue
        w += WIDTHS[A.CHARS[line[i]]]
        i += 1
    return w


def line_units(line):
    """Two-byte units the line takes in its 64-byte row (text, controls, the line end)."""
    return len(A.encode_text(line, "units")) // 2 + 1


def codes_of(text):
    return re.findall(r"\{[0-9a-f]+\}", text)


def boxes_of(script_id, data):
    """[{id, script, section, kind, owner, text, max_lines, split, max_px}] in lifted order."""
    text, _ = L.lift(data)
    tables = L.table_targets(data)   # boxes the game reads through a jump table: one box each, never split
    fixed_layout = L.data_tables(data)   # tables into data: the script cannot move, each box keeps its byte length
    out, n, section, owner, custom = [], 0, None, 0xFD, False
    sec_custom = {}
    cur, label = None, None
    for line in text.splitlines():   # pass 1: sections that size or place their own box
        if m := re.match(r"section (\w+)", line.strip()):
            cur = m.group(1)
        elif cur and any(op in line for op in BOX_OPS):
            sec_custom[cur] = True
    for line in text.splitlines():
        s = line.strip()
        if m := re.match(r"@L_([0-9A-F]+):$", s):
            label = int(m.group(1), 16)
            continue
        if m := re.match(r"section (\w+)", s):
            section, owner, custom = m.group(1), 0xFD, sec_custom.get(m.group(1), False)
        elif m := re.match(r"SET_DIALOG_OWNER (\w+)", s):
            owner = int(m.group(1), 0)
        elif m := re.match(r'(TEXT|SELECT)\b.*?"(.*)"$', s):
            kind, body = m.group(1), m.group(2)
            lines = body.split("|")
            base = 4 if owner == 0xFF else 3
            big = custom or len(lines) > 4
            in_table = label in tables
            out.append({"id": f"{script_id}:{n}", "script": script_id, "section": section, "kind": kind,
                        "owner": owner, "text": body,
                        "max_lines": len(lines) if kind == "SELECT" or big else max(len(lines), base),
                        "exact_lines": kind == "SELECT",
                        "split": kind == "TEXT" and not big and not in_table and script_id != 0 and not fixed_layout,
                        "fixed_bytes": len(A.encode_text(body, "box")) if fixed_layout else None,
                        "max_px": max(max(line_px(x) for x in lines), LINE_PX) if not big else
                        max(line_px(x) for x in lines)})
            n += 1
        label = None   # only a label right before a box marks it as a table entry's target
    return out


def check_one(box, new):
    """Problems of one rewritten box (a string or a list of pages)."""
    pages = new if isinstance(new, list) else [new]
    probs = []
    if len(pages) > 1 and not box["split"]:
        probs.append("this box cannot be split into pages (a menu or a custom-sized box)")
    if not pages or any(not p for p in pages):
        probs.append("empty text")
    if box.get("fixed_bytes") is not None and len(pages) == 1 and all(c in A.CHARS or c in "|{}0123456789abcdef"
                                                                        for c in pages[0]):
        n = len(A.encode_text(pages[0], "box"))
        if n > box["fixed_bytes"]:
            probs.append(f"this script keeps its layout (the arena's cup tables point into it): the box may not grow; "
                         f"shorten by {(n - box['fixed_bytes']) // 2} characters")
    if codes_of("".join(pages)) != codes_of(box["text"]):
        probs.append(f"control units changed: {codes_of(box['text'])} -> {codes_of(''.join(pages))}")
    for k, p in enumerate(pages):
        where = f"page {k + 1}: " if len(pages) > 1 else ""
        bad = sorted({c for c in re.sub(r"\{[0-9a-f]+\}", "", p) if c not in A.CHARS and c != "|"})
        if bad:
            probs.append(f"{where}characters the font does not have: {''.join(bad)!r} (use only letters, digits, "
                         f"space and ! ' , - . : ; ? + =)")
            continue
        lines = p.split("|")
        if box["exact_lines"] and len(lines) != box["max_lines"]:
            probs.append(f"{where}{len(lines)} lines; the menu has exactly {box['max_lines']} options")
        elif len(lines) > box["max_lines"]:
            probs.append(f"{where}{len(lines)} lines; at most {box['max_lines']} fit")
        for x in lines:
            if line_px(x) > box["max_px"]:
                probs.append(f"{where}line too wide ({line_px(x)} px > {box['max_px']}): {x!r}")
            elif line_units(x) > LINE_UNITS:
                probs.append(f"{where}line too long ({line_units(x)} units > {LINE_UNITS}): {x!r}")
    return probs


def box_ops(data):
    """[(offset, end)] of the TEXT / SELECT instructions the lift writes as boxes, in its order."""
    secs, _ = L.table(data)
    insns = L.decode(data, [o for _, o in secs], not L.data_tables(data))
    # labels as the lift writes them: a menu (SELECT) only renders as one with @labels for its jumps
    names = {t: f"@L_{t:04X}" for i in insns for t in insns[i][1]}
    rev = {v: k for k, v in names.items()}
    out = []
    for i in sorted(insns):
        line, _ = L.render_at(data, insns, i, lambda t: names.get(t, f"0x{t:X}"), rev)
        if line.startswith(("TEXT ", "SELECT ")):
            out.append((i, L.box_end(data, i, insns[i][0])))   # a SELECT's cancel stub is not its text
    return out


def padded(text, units, max_lines):
    """The box's text with `units` invisible spaces added at line ends (last line first, within LINE_UNITS), then on
    added lines of spaces while the box has lines to spare (a line break is one unit)."""
    lines = text.split("|")
    for k in range(len(lines) - 1, -1, -1):
        while units and line_units(lines[k]) < LINE_UNITS:
            lines[k] += " "
            units -= 1
    while units and len(lines) < max_lines:
        lines.append("")
        units -= 1
        while units and line_units(lines[-1]) < LINE_UNITS:
            lines[-1] += " "
            units -= 1
    if units:
        raise SyntaxError(f"no room to pad {text!r} by {units} spaces")
    return "|".join(lines)


def patch_in_place(data, boxes, fixed):
    """A fixed-layout script with its boxes rewritten at their own offsets, each padded to its retail length."""
    out = bytearray(data)
    for (i, end), box in zip(box_ops(data), boxes):
        if box["id"] not in fixed:
            continue
        new = fixed[box["id"]]
        if isinstance(new, list):
            raise SyntaxError(f"{box['id']}: no pages in a fixed-layout script")
        head = bytes(data[i:i + 2]) if data[i] == 0x1A else bytes(data[i:i + 2 + 2 * data[i + 1] + 2])
        body = len(A.encode_text(new, box["id"]))
        room = (end - i) - len(head) - len(A.END_TEXT) - body
        if room < 0:
            raise SyntaxError(f"{box['id']}: {-room} bytes longer than the original")
        op = head + A.encode_text(padded(new, room // 2, box["max_lines"]), box["id"]) + A.END_TEXT
        assert len(op) == end - i
        out[i:end] = op
    return bytes(out)


def apply_script(data, boxes, fixed):
    """The script's bytes with its boxes rewritten (relabelled lift, text swapped, assembled; fixed-layout scripts
    are patched in place)."""
    if L.data_tables(data):
        return patch_in_place(data, boxes, fixed)
    text, end = L.lift(data)
    out, n = [], 0
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r'(TEXT|SELECT)\b(.*?)"(.*)"$', s)
        if m:
            bid = boxes[n]["id"]
            n += 1
            if bid in fixed:
                new = fixed[bid]
                pages = new if isinstance(new, list) else [new]
                if m.group(1) == "SELECT":
                    out.append(f'    SELECT{m.group(2)}"{pages[0]}"')
                else:
                    out += [f'    TEXT "{p}"' for p in pages]
                continue
        out.append(line)
    new_data, _ = A.assemble("\n".join(out), "text", pad=False, max_size=None)
    return new_data


def remap(old_boxes, new_boxes, fixed):
    """Rewrites keyed by an older extraction's ids, re-keyed to a newer one: per script the old boxes are a
    subsequence of the new (the newer lift decodes more, e.g. jump tables), matched in order by kind and text."""
    new_by_script = {}
    for b in new_boxes:
        new_by_script.setdefault(b["script"], []).append(b)
    old_by_id = {b["id"]: b for b in old_boxes}
    mapping = {}
    for k in sorted({b["script"] for b in old_boxes}):
        news = new_by_script.get(k, [])
        j = 0
        for ob in [b for b in old_boxes if b["script"] == k]:
            while j < len(news) and (news[j]["kind"], news[j]["text"]) != (ob["kind"], ob["text"]):
                j += 1
            if j == len(news):
                raise ValueError(f"box {ob['id']} not found in the new extraction")
            mapping[ob["id"]] = news[j]["id"]
            j += 1
    return {mapping[i]: v for i, v in fixed.items() if i in old_by_id}, mapping


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("extract", "check", "build"):
        sys.exit("usage: dw1_text.py extract <out dir> | check <fixed.json ...> [--boxes F] | build <fixed dir> <out dir>")
    disc = a[a.index("--disc") + 1] if "--disc" in a else str(L.DISC)
    if a[0] == "extract":
        out = Path(a[1])
        (out / "scripts").mkdir(parents=True, exist_ok=True)
        (out / "batches").mkdir(exist_ok=True)
        scripts = L.retail_scripts(disc)
        allb = []
        for k, data in sorted(scripts.items()):
            b = boxes_of(k, data)
            if not b:
                continue
            allb += b
            # a readable copy of the script for context: speakers, menus, jumps, with each box's id
            text, _ = L.lift(data)
            lines, n = [], 0
            for line in text.splitlines():
                if re.match(r'\s+(TEXT|SELECT)\b', line):
                    lines.append(f"[{b[n]['id']}] {line.strip()}")
                    n += 1
                elif line.strip().startswith(("section", "@", "IF", "SET_DIALOG_OWNER", "JUMP", "END_SECTION",
                                              "SWITCH", "SET_TRIGGER", "GIVE", "CALL", "WARP")) or "START_BATTLE" in line:
                    lines.append(line)
            (out / "scripts" / f"{k:03d}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (out / "boxes.json").write_text(json.dumps(allb, indent=0), encoding="utf-8")
        nb = int(a[a.index("--batches") + 1]) if "--batches" in a else 8
        by_script = {}
        for b in allb:
            by_script.setdefault(b["script"], []).append(b)
        total = sum(len(json.dumps(v)) for v in by_script.values())
        batches, cur, size = [], [], 0
        for k in sorted(by_script):
            cur.append(k)
            size += len(json.dumps(by_script[k]))
            if size >= total / nb * (len(batches) + 1) and len(batches) < nb - 1:
                batches.append(cur)
                cur = []
        if cur:
            batches.append(cur)
        for i, ks in enumerate(batches):
            (out / "batches" / f"{i:02d}.json").write_text(json.dumps({"scripts": ks}), encoding="utf-8")
        print(f"{len(allb)} boxes in {len(by_script)} scripts -> {out}; {len(batches)} batches: "
              + ", ".join(f"{b[0]}-{b[-1]}" for b in batches))
    elif a[0] == "check":
        bfile = Path(a[a.index("--boxes") + 1]) if "--boxes" in a else ROOT / "work/out/text/boxes.json"
        boxes = {b["id"]: b for b in json.loads(bfile.read_text(encoding="utf-8"))}
        files = [x for x in a[1:] if x.endswith(".json") and x != str(bfile) and (a.index(x) == 0 or a[a.index(x) - 1] != "--boxes")]
        bad = 0
        fixed_all = {}
        for f in files:
            fixed = json.loads(Path(f).read_text(encoding="utf-8"))
            for bid, new in fixed.items():
                if bid not in boxes:
                    print(f"{f}: {bid}: no such box")
                    bad += 1
                    continue
                for p in check_one(boxes[bid], new):
                    print(f"{bid}: {p}")
                    bad += 1
                fixed_all[bid] = new
        scripts = L.retail_scripts(disc)   # sizes after the rewrite
        by_script = {}
        for b in boxes.values():
            by_script.setdefault(b["script"], []).append(b)
        for k in sorted({int(i.split(":")[0]) for i in fixed_all}):
            try:
                size = len(apply_script(scripts[k], by_script[k], fixed_all))
            except SyntaxError as e:
                print(f"script {k}: {e}")
                bad += 1
                continue
            limit = MAPHEAD_MAX if k == 0 else SCRIPT_MAX
            if size > limit:
                print(f"script {k}: {size} bytes after the rewrite, more than its buffer ({limit}): shorten its text by "
                      f"{size - limit} bytes (2 per character)")
                bad += 1
        print(f"{len(fixed_all)} boxes checked: {'no problems' if not bad else f'{bad} problems'}")
        sys.exit(1 if bad else 0)
    else:
        fixed_dir, out = Path(a[1]), Path(a[2])
        out.mkdir(parents=True, exist_ok=True)
        boxes = json.loads((ROOT / "work/out/text/boxes.json").read_text(encoding="utf-8"))
        fixed = {}
        for f in sorted(fixed_dir.glob("*.json")):
            fixed.update(json.loads(f.read_text(encoding="utf-8")))
        by_script = {}
        for b in boxes:
            by_script.setdefault(b["script"], []).append(b)
        scripts = L.retail_scripts(disc)
        n = 0
        for k in sorted({int(i.split(":")[0]) for i in fixed}):
            data = apply_script(scripts[k], by_script[k], fixed)
            (out / f"{k:03d}.bin").write_bytes(data)
            n += 1
        print(f"{len(fixed)} boxes rewritten in {n} scripts -> {out}")


if __name__ == "__main__":
    main()
