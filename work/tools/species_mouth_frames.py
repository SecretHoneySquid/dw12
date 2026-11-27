# Painted mouth frames for the added species whose mouth is painted on the face (no jaw part; the jawed ones move
# their jaw bone instead: species_mouth.py). 2026-11-19, agent N; the user: "gomamon doesnt have a mouth. its just
# closed all the time. looks a bit uncanny"; on the frames "looks good"; on the Gomamon / Mushroomon GIFs "looks good on
# both!" (prototypes and renders: work/out/mouth_jawless_20261119).
#   python -P -E species_mouth_frames.py apply <species build dir> <species.json> [STEM ...]
#   python -P -E species_mouth_frames.py check <species build dir> <species.json> [STEM ...]
#   python -P -E species_mouth_frames.py plan  <species build dir> <species.json> [STEM ...]   (prints the schedules)
# species.json "mouth_frames" per species: {"paint": painter (mouth_frames_paint.PAINTERS), "default": the frame the
# texture's own face shows ("closed" keeps the face as built; Gomamon's is his open grin), "timing": "profile" (the
# rules below, the same for every species) or "retail" (the template's own mouth copies, where it has them)}.
# apply: paints the frames from the face as the builder made it (on a re-run, from the record's copy of it), sets the
# palette entries the painter names (refusing one a texel outside the face rect uses), stores every frame in free
# texels (no primitive samples them, not a sleep-eye frame or face rect, not a V-pet spot; 4-aligned, as G15's eye
# frames: MoveImage moves 16-bit units), writes the default frame into the face rect and records "mouth_frames" in the
# build JSON (face rect, frame places, default, palette, the face's original texels, reserved rects, crc). Run it after
# species_eyes.py and before vpet_sprites.py (which keeps its sprites off "reserved"); build_species_batch.py does.
# The game swaps the frames (g17_mouth_frames_patch_sources.py, anim.c): startAnimation copies the slot's start frame,
# tickAnimation copies a frame on the slot's events; schedule() gives them, from the build's own animations at
# every disc build (sound cues move with the animations).
# Profile (the frame names a species lacks fall back: sad -> closed, half -> the nearer of open / closed):
#   held through a slot: closed in sleep 0x09, sleepy 0x11, toilet 0x0A; sad in sad 0x07, scold 0x0C, refuse 0x0D,
#     scold (deserved) 0x19, unhappy 0x13, sick 0x0E; half in hungry 0x0F, tired 0x12;
#   happy 0x05 / praise 0x0B: laughing, open and half every 4 frames;
#   eat 0x08: open as he leans in (6 frames before the first bite, when his face is not open anyway), snaps shut on
#     each bite cue (sound bank 1 id 0; none: frame 11, when the game takes the food, then every 7), half 2 frames
#     later, open 2 before the next bite; two chews after the last
#     (shut, half, shut), then the default;
#   hits 0x28 / 0x29: sad (no sad frame: open, a cry) from the first sound cue for 9 frames; faint 0x2B: sad
#     (no sad frame: half, slack) from its first cue to the end;
#   every other slot: the default, with a flap around each voice cue (bank 4): half 2 frames before, open on it, half
#     3 after, open 2 after that, and back to the default 3 later.
# The face rect may be sampled by more than one palette row (Candlemon's): a frame may change such a texel only to an
# index both rows show alike.
# Retail: the template's mouth copies (MoveImage ops for its mouth rect) per slot, each stored frame labelled shut /
# part open / open (RETAIL), frames scaled where the built slot is longer or shorter; a jump between shut and open
# shows half for one frame first.
import json
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402
import mouth_frames_paint as P  # noqa: E402
import species_eyes as E  # noqa: E402
import tim as T  # noqa: E402
import vpet_sprites as V  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ORDER = ("closed", "half", "open", "sad")   # frame ids in the game's table
HOLD = {0x09: "closed", 0x11: "closed", 0x0A: "closed", 0x07: "sad", 0x0C: "sad", 0x0D: "sad", 0x19: "sad",
        0x13: "sad", 0x0E: "sad", 0x0F: "half", 0x12: "half"}
LAUGH, LAUGH_EVERY, HIT_FRAMES = (0x05, 0x0B), 4, 9
# retail mouth rects (texture px) and how open each stored frame is (0 shut .. 1 open), read off the retail textures
RETAIL = {46: {"rect": (0, 28, 48, 16), "open": {(184, 24): 0.0, (136, 24): 1.0}},                      # Palmon
          31: {"rect": (0, 48, 16, 24), "open": {(88, 40): 0.0, (72, 40): 0.0, (56, 40): 0.0, (40, 40): 0.6,
                                                 (24, 40): 1.0}}}                                       # Patamon


# ---------------------------------------------------------------- texture


def used_texels(d, stem, meta, mmd):
    """Texels a frame may not go on: sampled by a primitive (vpet_sprites.used_map), a sleep-eye frame or face rect,
    a V-pet sprite spot (work/out/vpet/<STEM>.json)."""
    used, _ = V.used_map(mmd)
    rects = [tuple(r) for r in meta.get("sleep_eyes", {}).get("reserved", [])]
    vp = ROOT / "work/out/vpet" / f"{stem}.json"
    if vp.exists():
        rects += [(u, v, 15, 15) for u, v in json.loads(vp.read_text(encoding="utf-8")).get("flat_uv", [])]
    for x, y, w, h in rects:
        for j in range(h):
            for i in range(w):
                if 0 <= x + i < 256 and 0 <= y + j < 128:
                    used[(y + j) * 256 + x + i] = 1
    return used


def fit(taken, w, h):
    for y in range(0, 129 - h):
        for x in range(0, 257 - w, 4):
            if not any(taken[(y + j) * 256 + x:(y + j) * 256 + x + w].count(1) for j in range(h)):
                for j in range(h):
                    taken[(y + j) * 256 + x:(y + j) * 256 + x + w] = b"\1" * w
                return x, y
    return None


def crc_of(tim, rec):
    idx = bytearray(tim.indices())
    x, y, w, h = rec["dst"]
    data = bytearray()
    for name in ORDER:
        if name in rec["frames"]:
            fx, fy = rec["frames"][name]
            data += bytes(sum(E.get_rect(idx, 256, fx, fy, w, h), []))
    data += bytes(sum(E.get_rect(idx, 256, x, y, w, h), []))
    n = tim.clut_rect[2]
    data += tim.clut[rec["row"] * n * 2:(rec["row"] + 1) * n * 2]
    return "%08x" % zlib.crc32(bytes(data))


def apply(d, sp):
    stem = sp["stem"]
    cfg = sp["mouth_frames"]
    meta_p, tim_p = d / f"{stem}.json", d / f"{stem}.TIM"
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    mmd = M.Mmd.parse((d / f"{stem}.MMD").read_bytes())
    raw = tim_p.read_bytes()
    tim, _ = T.Tim.parse(raw, 0)
    idx = bytearray(tim.indices())
    dst, painter = P.PAINTERS[cfg["paint"]]
    x, y, w, h = dst
    old = meta.get("mouth_frames")
    if old and old.get("dst") == list(dst) and old.get("orig"):   # a re-run: the face as the builder made it
        flat = bytes.fromhex(old["orig"])
        original = [list(flat[j * w:(j + 1) * w]) for j in range(h)]
    else:
        original = E.get_rect(idx, 256, x, y, w, h)
    spec = painter(original)
    if tuple(spec["dst"]) != tuple(dst) or cfg["default"] not in spec["frames"]:
        sys.exit(f"{stem}: painter {cfg['paint']} has no {cfg['default']} frame for {dst}")
    rows = E.texel_rows(mmd)
    row = spec["row"]
    clut = bytearray(tim.clut)
    n = tim.clut_rect[2]
    for k, rgb in spec["palette"].items():
        users = [(t % 256, t // 256) for t, rs in enumerate(rows) if row in rs and idx[t] == k
                 and not (x <= t % 256 < x + w and y <= t // 256 < y + h)]
        if users:
            sys.exit(f"{stem}: row {row} entry {k:x} is used outside the face rect at {users[:6]}")
        r5, g5, b5 = (c * 31 // 255 for c in rgb)
        struct.pack_into("<H", clut, (row * n + k) * 2, r5 | g5 << 5 | b5 << 10)
    tim.clut = bytes(clut)
    word = lambda r, k: struct.unpack_from("<H", clut, (r * n + k) * 2)[0]  # noqa: E731
    for j in range(h):   # texels another palette row samples too: only indices both rows show alike may change
        for i in range(w):
            others = rows[(y + j) * 256 + x + i] - {row}
            for name, blk in spec["frames"].items():
                v, o = blk[j][i], original[j][i]
                if others and v != o and any(word(r, v) != word(row, v) for r in others):
                    sys.exit(f"{stem}: frame {name} changes texel ({x + i}, {y + j}), which rows {sorted(others)} "
                             f"also sample, to index {v:x} they show differently")
    taken = used_texels(d, stem, meta, mmd)
    for j in range(h):   # the face rect: the game writes it
        taken[(y + j) * 256 + x:(y + j) * 256 + x + w] = b"\1" * w
    at = {}
    for name in ORDER:
        if name not in spec["frames"]:
            continue
        p = fit(taken, w, h)
        if p is None:
            sys.exit(f"{stem}: no free {w} x {h} texels for its {name} mouth frame")
        E.put_rect(idx, 256, p[0], p[1], spec["frames"][name])
        at[name] = list(p)
    E.put_rect(idx, 256, x, y, spec["frames"][cfg["default"]])
    E.pack(tim, idx)
    data = tim.build()
    tim_p.write_bytes(data + raw[len(data):])
    rec = {"dst": list(dst), "row": row, "frames": at, "default": cfg["default"], "timing": cfg.get("timing", "profile"),
           "palette": {f"{k:x}": "%02x%02x%02x" % rgb for k, rgb in spec["palette"].items()},
           "orig": bytes(sum(original, [])).hex(),
           "reserved": [list(dst)] + [p + [w, h] for p in at.values()]}
    rec["crc"] = crc_of(T.Tim.parse(tim_p.read_bytes(), 0)[0], rec)
    meta["mouth_frames"] = rec
    meta_p.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return f"{stem}: frames {at} ({len(at)} x {w} x {h}: {len(at) * w * h // 2} B of texels), default {cfg['default']}, " \
           f"row {row} entries {rec['palette']}, crc {rec['crc']}"


def check(d, stem):
    """None when the record's frames, face and palette row are still in the texture as recorded, else what is wrong."""
    meta = json.loads((d / f"{stem}.json").read_text(encoding="utf-8"))
    rec = meta.get("mouth_frames")
    if not rec:
        return "no mouth_frames record in its build JSON"
    got = crc_of(T.Tim.parse((d / f"{stem}.TIM").read_bytes(), 0)[0], rec)
    return None if got == rec["crc"] else f"mouth frames changed since species_mouth_frames.py apply (crc {got}, " \
                                          f"recorded {rec['crc']})"


# ---------------------------------------------------------------- the schedule


def _name(rec, want):
    have = rec["frames"]
    if want in ("ouch", "slack"):   # a hit's wince / a faint's slack face: sad, else open / half (a shut face shows it)
        want = "sad" if "sad" in have else "open" if want == "ouch" else "half"
    if want in have:
        return want
    if want == "sad":
        return "closed" if "closed" in have else rec["default"]
    if want == "half":
        return rec["default"]
    return rec["default"]


def _profile(a, slot, default):
    fc = a["head"] & 0x7FFF
    snd = [(op[1] & 0xFFF, op[2] >> 8, op[2] & 0xFF) for op in a["ops"] if op[0] == "sound"]
    if slot in HOLD:
        return HOLD[slot], []
    ev = []
    if slot in LAUGH:
        for f in range(1 + LAUGH_EVERY, fc, LAUGH_EVERY):
            ev.append((f, "half" if (f // LAUGH_EVERY) % 2 else "open"))
        return "open", ev
    if slot == 0x08:
        bites = [f for f, b, i in snd if b == 1 and i == 0]
        if not bites:   # no bite cues: the bite when the game takes the food (partner.c: animFrame 11), then chomps
            bites = [f for f in range(11, fc - 12, 7)][:4]
        if bites and default != "open":
            ev.append((max(1, bites[0] - 6), "open"))
        for k, f in enumerate(bites):
            ev += [(f, "closed"), (f + 2, "half")]
            if k + 1 < len(bites):
                ev.append((max(f + 3, bites[k + 1] - 2), "open"))
        if bites:
            f = bites[-1] + 4
            ev += [(f, "closed"), (f + 3, "half"), (f + 6, "closed"), (f + 9, default)]
        return default, sorted(ev)
    if slot in (0x28, 0x29, 0x2B) and snd:
        f = snd[0][0]
        ev.append((f, "slack" if slot == 0x2B else "ouch"))
        if slot != 0x2B:
            ev.append((f + HIT_FRAMES, default))
        return default, ev
    voices = [f for f, b, i in snd if b == 4]
    for f in voices:
        ev += [(max(1, f - 2), "half"), (f, "open"), (f + 3, "half"), (f + 5, "open")]
        if default != "open" and not any(f < g <= f + 11 for g in voices):   # the next cry keeps it open
            ev.append((f + 8, default))
    return default, sorted(ev)


_tmpl = {}


def _retail(meta, a, slot, default):
    t = meta["template"]
    spec = RETAIL.get(t)
    if spec is None:
        return None
    if t not in _tmpl:
        stem, nb, _ = M.load_types(ROOT / "games/dw1")[t]
        _tmpl[t] = (M.Mmd.parse(M.mmd_path(ROOT / "work/dw1/disks/us", t, stem).read_bytes()), nb)
    tm, nb = _tmpl[t]
    if slot >= len(tm.anim.table) or tm.anim.table[slot] is None:
        return default, []
    ta = M.decode_anim(tm.anim.anims[tm.anim.table[slot]], nb)
    tfc, fc = ta["head"] & 0x7FFF, a["head"] & 0x7FFF
    ev = []
    for op in ta["ops"]:
        if op[0] == "texmove":
            src, wh, dst = op[2], op[3], op[4]
            if ((dst >> 8) * 4, dst & 0xFF, (wh >> 8) * 4, wh & 0xFF) == spec["rect"]:
                f = op[1] & 0xFFF
                if tfc != fc and tfc > 1 and f > 1:
                    f = max(1, min(fc, round(1 + (f - 1) * (fc - 1) / (tfc - 1))))
                o = spec["open"][((src >> 8) * 4, src & 0xFF)]
                ev.append((f, "closed" if o <= 0 else "open" if o >= 1 else "half"))
    start = default
    while ev and ev[0][0] == 1:   # the slot's face on its first frame
        start = ev.pop(0)[1]
    out, cur = [], start
    for f, nm in ev:
        if {cur, nm} == {"closed", "open"}:
            out += [(f, "half"), (f + 1, nm)]
        elif nm != cur:
            out.append((f, nm))
        cur = nm
    return start, out


def schedule(meta, mmd, rec):
    """{slot: (start frame name, [(frame, frame name)])} for every slot whose mouth is not the default throughout."""
    nb = meta["bone_count"]
    out = {}
    for slot, ai in enumerate(mmd.anim.table):
        if ai is None:
            continue
        a = M.decode_anim(mmd.anim.anims[ai], nb)
        got = _retail(meta, a, slot, rec["default"]) if rec.get("timing") == "retail" else None
        start, ev = got if got is not None else _profile(a, slot, rec["default"])
        start = _name(rec, start)
        fc = a["head"] & 0x7FFF
        ev = [(f, _name(rec, nm)) for f, nm in ev if 1 <= f <= fc]
        if got is None and ev and ev[-1][1] != rec["default"] and slot not in HOLD and slot != 0x2B:
            # a short slot cut a flap: its last frame shows the default again (a one-shot holds it till the next slot)
            ev.append((max(fc, ev[-1][0] + 1), rec["default"]))
        if ev or start != rec["default"]:
            out[slot] = (start, ev)
    return out


def main():
    a = sys.argv[1:]
    if len(a) < 3 or a[0] not in ("apply", "check", "plan"):
        sys.exit("usage: species_mouth_frames.py apply|check|plan <species build dir> <species.json> [STEM ...]")
    d, cfg = Path(a[1]), json.loads(Path(a[2]).read_text(encoding="utf-8"))
    want = set(a[3:])
    bad = 0
    for sp in cfg["species"]:
        if "mouth_frames" not in sp or (want and sp["stem"] not in want):
            continue
        sd = d / sp["stem"]
        if a[0] == "apply":
            print(apply(sd, sp))
        elif a[0] == "check":
            err = check(sd, sp["stem"])
            bad += bool(err)
            print(f"{sp['stem']}: {err or 'ok'}")
        else:
            meta = json.loads((sd / f"{sp['stem']}.json").read_text(encoding="utf-8"))
            mmd = M.Mmd.parse((sd / f"{sp['stem']}.MMD").read_bytes())
            sch = schedule(meta, mmd, meta["mouth_frames"])
            print(f"== {sp['stem']} ({meta['mouth_frames']['timing']}, default {meta['mouth_frames']['default']}): "
                  f"{len(sch)} slots, {sum(len(e) for _, e in sch.values())} events")
            for slot, (st, ev) in sorted(sch.items()):
                print(f"  {slot:#04x} {st}: " + " ".join(f"{f}:{nm}" for f, nm in ev))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
