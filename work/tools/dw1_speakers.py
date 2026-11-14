# Name the speakers in the text rewrite's script copies: which screens run each event script and which Digimon stands at each talk id (map NPC records, the map head's and the script's own SET_DIGIMON), written as annotated copies for the rewriters (stdlib only).
#   python dw1_speakers.py <scripts dir> <out dir> [--disc PATH]   -> <out dir>/NNN.txt (copies with a speaker header and
#                                                                    "; = Name" on each SET_DIALOG_OWNER) and speakers.json
# Talk ids: an NPC record's "script" field is the id SET_DIALOG_OWNER and the talk sections use; SET_DIGIMON <type>
# <slot> places record <slot> as <type> (its talk id stays the record's). 0xFD is the Tamer, 0xFC the partner, 0xFF the
# narrator. The output is game content: keep it in work/out (ignored by git).
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
import dw1_script_disasm as S  # noqa: E402
from dw1_disc import iso_files  # noqa: E402
from dw1_evo_data import yaml_names  # noqa: E402

FIXED = {0xFD: "the Tamer", 0xFC: "the partner", 0xFF: "narrator (no name shown)"}


def sections(d):
    out, p = {}, 2
    while p + 4 <= len(d):
        sec, off = struct.unpack_from("<HH", d, p)
        if sec == 0xFFFF:
            break
        out[sec] = off
        p += 4
    return out


def ops(d, start):
    """The decoded instructions from start on, following no jumps, up to END_SECTION."""
    i, out = start, []
    while i < len(d) - 64:
        try:
            s, _, nxt = S.insn(d, i)
        except (struct.error, IndexError):
            break
        out.append(s)
        if d[i] in S.STOPS:
            break
        i = nxt
    return out


def set_digimon(lines):
    """[(type, slot)] of the SET_DIGIMON instructions in these lines."""
    return [(int(m.group(1), 16), int(m.group(2), 16)) for m in
            (re.match(r"SET_DIGIMON ([0-9a-f]{2}) ([0-9a-f]{2})", s) for s in lines) if m]


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit("usage: dw1_speakers.py <scripts dir> <out dir> [--disc PATH]")
    src, out = Path(a[0]), Path(a[1])
    disc = a[a.index("--disc") + 1] if "--disc" in a else str(ROOT / "Digimon World (USA).bin")
    names = yaml_names((ROOT / "work/dw1/text/main/main.yaml").read_text(encoding="utf-8"), "DIGIMON_NAMES")
    areas = yaml_names((ROOT / "work/dw1/text/main/map.yaml").read_text(encoding="utf-8"), "MAP_NAMES")
    name = lambda t: names[t] if 0 <= t < len(names) else f"type {t}"  # noqa: E731
    files = iso_files(disc, by_path=True)
    entries = M.map_entries()
    head = bytearray(S.load(disc, 0)) + bytearray(64)
    head_secs = sections(head)

    info = {}   # script id -> {"screens": [...], "talk": {talk id: set(names)}}
    for e in entries:
        scr = e["screen"]
        if not e["name"] or scr not in head_secs:
            continue
        lines = ops(head, head_secs[scr])
        sid = next((int(m.group(1)) for m in (re.match(r"SET_SCRIPT script (\d+)", s) for s in lines) if m), None)
        if sid is None:
            continue
        stem = f"MAP/MAP{scr // 15 + 1}/{e['name']}"
        try:
            mp = M.read_file(disc, files, stem + ".MAP")
            first = struct.unpack_from("<I", mp, 0)[0]
            offs = list(struct.unpack_from(f"<{first // 4}I", mp, 0))
            ent_off = offs[-2]                      # header: setup, images..., objects, entities, collision
            ents, _ = M.parse_entities(mp, ent_off, len(mp))
            npcs = ents["npcs"]
        except (KeyError, struct.error, ValueError):
            npcs = []
        area = areas[e["loading_name"]] if 0 <= e["loading_name"] < len(areas) else ""
        rec = info.setdefault(sid, {"screens": [], "talk": {}, "slots": {}})
        rec["screens"].append(f"{scr} {e['name']}" + (f" ({area})" if area else ""))
        for k, n in enumerate(npcs):
            rec["slots"].setdefault(scr, {})[k] = n["script"]
            rec["talk"].setdefault(n["script"], set()).add(name(n["type"]))
        for typ, slot in set_digimon(lines):
            if slot < len(npcs):
                rec["talk"].setdefault(npcs[slot]["script"], set()).add(name(typ))

    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for p in sorted(src.glob("*.txt")):
        sid = int(p.stem)
        rec = info.get(sid, {"screens": [], "talk": {}, "slots": {}})
        if sid:   # the script's own SET_DIGIMON: each screen it runs on maps the slot to that screen's record
            d = bytearray(S.load(disc, sid)) + bytearray(64)
            mine = [x for off in sections(d).values() for x in set_digimon(ops(d, off))]
            for typ, slot in mine:
                for slots in rec["slots"].values():
                    if slot in slots:
                        rec["talk"].setdefault(slots[slot], set()).add(name(typ))
        talk = {k: sorted(v) for k, v in sorted(rec["talk"].items())}
        summary[sid] = {"screens": rec["screens"], "talk": {f"0x{k:02X}": v for k, v in talk.items()}}
        hdr = [f"; script {sid}: runs on " + (", ".join(rec["screens"]) or "no screen found (shared or menu script)")]
        hdr += [f";   speaker 0x{k:02X} = " + " / ".join(v) for k, v in talk.items()]
        hdr += [f";   speaker 0x{k:02X} = {v}" for k, v in FIXED.items()]
        body = []
        for ln in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*SET_DIALOG_OWNER 0x([0-9A-Fa-f]{2})\s*$", ln)
            if m:
                k = int(m.group(1), 16)
                who = FIXED.get(k) or " / ".join(talk.get(k, ["?"]))
                ln = f"{ln}   ; = {who}"
            body.append(ln)
        (out / p.name).write_text("\n".join(hdr + body) + "\n", encoding="utf-8")
    (out / "speakers.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    known = sum(1 for v in summary.values() if v["talk"])
    print(f"{len(summary)} scripts annotated, {known} with named speakers -> {out}")


if __name__ == "__main__":
    main()
