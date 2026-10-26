# Build a DW1 species from one of the hatch scene's Digi-Eggs (TAMA.TMD / TAMA.TIM): its six shell parts each on a bone of its own (so the evolution scene shatters them one by one), its texture and palette in the species' ALLTIM slot, and every animation slot of a template (Botamon) with its timing, loops and root motion but the egg's own still / rocking poses; writes the MMD, ALLTIM slot and meta JSON like dw1_species_rigid.py.
#   python dw1_species_egg.py <dw1 disks/us> <dw1 decomp root> <template type> <STEM> <out dir> --name NAME [--egg N] [--size 1.0]
# --egg: 1-4 the retail eggs, 5 G8's fifth (egg 3's prims with TAMA.TIM row 497), 6 G10's secret egg (default; egg 3's
#   prims with row 499: near-black shell, purple stripe; dw1_tama.py makes both rows from the retail file).
# Skeleton: bone 0 root, bone 1 the egg's centre (no object), bones 2-7 the parts (top, four sides, bottom; TAMA object
# order), each at its part's centre: EVL's spark streak runs from bone 1 towards each shattered bone (evl.c
# EVL_renderSparkStreak divides by that distance squared), so no part bone may sit on bone 1.
# Prims: the egg's own lit GT3 / GT4 (0x34 / 0x3C, flag 0) with the CBA at palette row 0 (0x7A00: the game adds the
# Digimon's CLUT column, graphics.c updateTMDTextureData) and the template's TSB (its page bits are replaced at load).
# Texture: TAMA.TIM's 256 x 80 image at the top of the 256 x 128 slot (the UVs stay as they are), the egg's palette as
# row 0 (rows 1-15 repeat it).
# Animations: the template's table (47 slots on Botamon); each template animation becomes one of the same frame count
# and loop structure (Botamon's: a one-shot, or one forever loop over the whole stream), its root-motion records (bone 0:
# walking speed, the frame-1 stops) copied, its sounds and texture copies dropped. The template's slot 0 (idle) rocks
# the egg gently on its bottom point, slot 0x0C (the evolution scene's start, evl.c state 2) shakes it, slot 1 (played
# after 0x0C) trembles; every other one holds the egg still.
import json
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_species_rigid as R  # noqa: E402
import dw1_tama as TA  # noqa: E402
import tim as T  # noqa: E402

CBA_BASE = R.CBA_BASE
PART_NAMES = ("top", "side 1", "side 2", "side 3", "side 4", "bottom")
FIRST_PART_BONE = 2
# slot -> (motion, degrees, cycles per loop or per animation)
MOTION = {0x00: ("rock", 1.5, 1), 0x0C: ("shake", 6.0, 3), 0x01: ("rock", 1.0, 2)}


def opt(a, k, d=None):
    return a[a.index(k) + 1] if k in a else d


def egg_source(disk, egg):
    """(the six parts as (vertex bytes, normal bytes, prims), the egg's 16 palette words, TAMA.TIM)."""
    tmd, tim_bytes = TA.read_sources(disk)
    objs = TA.parse_tmd(tmd)
    if len(objs) != TA.EGGS * TA.PARTS:
        raise SystemExit(f"TAMA.TMD has {len(objs)} objects, expected the retail {TA.EGGS * TA.PARTS}")
    tim, _ = T.Tim.parse(tim_bytes)
    if egg in (1, 2, 3, 4):
        prims_egg, row, words = egg - 1, TA.CLUT_Y + egg - 1, tim.clut
    elif egg in (5, 6):   # G8 / G10: egg 3's prims, their palettes as dw1_tama.py writes them into TAMA.TIM
        prims_egg, row = TA.PATTERN_SLOT, TA.MODEL_ROW if egg == 5 else TA.EGG6_ROW
        words = TA.build_tim(tim).clut
    else:
        raise SystemExit(f"--egg {egg}: 1-6")
    parts = [(objs[k][0], objs[k][1], objs[prims_egg * TA.PARTS + k][2]) for k in range(TA.PARTS)]
    pal = list(struct.unpack_from("<16H", words, (row - TA.CLUT_Y) * 32))
    if any(pal[i] & 0x7FFF == 0 for i in (TA.SHELL, *TA.RAMP)):
        raise SystemExit(f"egg {egg}: a shell colour is 0x0000 (transparent)")
    return parts, pal, tim


def retarget_prims(prims, tsb):
    """The egg's prims with CBA = palette row 0 and the template's TSB; only lit GT3 / GT4 (what EVL's shards and
    GsSortObject4 take; EVL_buildShardSet reads their normals)."""
    out, p, n = bytearray(prims), 0, 0
    while p < len(out):
        olen, ilen, flag, mode = out[p:p + 4]
        if (mode, flag, ilen) not in ((0x34, 0, 6), (0x3C, 0, 8)):
            raise SystemExit(f"unexpected egg primitive mode {mode:#x} flag {flag} length {ilen}")
        struct.pack_into("<H", out, p + 6, CBA_BASE)
        struct.pack_into("<H", out, p + 10, tsb)
        p += 4 + ilen * 4
        n += 1
    return bytes(out), n


def rock_pose(deg, half_height):
    """Bone 1's rotation (DW1 units) and location tipping the egg by `deg` about z on its bottom point (y down: the
    bottom is half_height below the centre)."""
    rz = math.radians(deg)
    return [0.0, 0.0, deg * A.TURN / 360], [math.sin(rz) * half_height, -math.cos(rz) * half_height, 0.0]


def main():
    a = sys.argv[1:]
    if len(a) < 5 or "--name" not in a:
        sys.exit("".join(open(__file__).readlines()[1:2]))
    disk, dw1, tmpl, stem, out = Path(a[0]), Path(a[1]), int(a[2], 0), a[3].upper(), Path(a[4])
    egg, size = int(opt(a, "--egg", "6")), float(opt(a, "--size", "1"))
    types = M.load_types(dw1)
    tstem, tbones, tskel_name = types[tmpl]
    tmmd = M.Mmd.parse(M.mmd_path(disk, tmpl, tstem).read_bytes())
    tsb = M.decode_prims(tmmd.tmd.objects[0]["prims"])[0]["tsb"]
    base_tim, _ = T.read_alltim_slot((disk / "CHDAT/ALLTIM.TIM").read_bytes(), tmpl)
    if base_tim.pmode != 0 or base_tim.image_rect[2:] != (64, 128):
        raise SystemExit(f"template {tmpl}'s texture is not a 256 x 128 4-bit slot: {base_tim.image_rect}")
    parts, pal, tama = egg_source(disk, egg)
    if tama.pmode != 0 or tama.image_rect[2] != 64 or tama.image_rect[3] > 128:
        raise SystemExit(f"TAMA.TIM is not a 256-wide 4-bit picture of at most 128 rows: {tama.image_rect}")

    # --- geometry: egg coordinates (y down, the bottom at y 0) scaled; each part's vertices around its own centre
    verts = [[[v * size for v in struct.unpack_from("<3h", vb, i)] for i in range(0, len(vb), 8)] for vb, _, _ in parts]
    allv = [v for pv in verts for v in pv]
    top, bottom = min(v[1] for v in allv), max(v[1] for v in allv)
    centre = [0, int(round((top + bottom) / 2)), 0]
    half = bottom - centre[1]
    objects, vpool, npool, centres, nprims = [], b"", b"", [], 0
    for k, ((_, nb, prims), pv) in enumerate(zip(parts, verts)):
        c = [int(round(sum(v[i] for v in pv) / len(pv))) for i in range(3)]
        if max(abs(c[i] - centre[i]) for i in range(3)) < 8:
            raise SystemExit(f"part {k} ({PART_NAMES[k]}) is centred on the egg's centre: EVL's spark would divide by 0")
        centres.append(c)
        local = b"".join(struct.pack("<4h", *[int(round(v[i] - c[i])) for i in range(3)], 0) for v in pv)
        pr, n = retarget_prims(prims, tsb)
        objects.append({"prims": pr, "nprims": n, "v_index": len(vpool) // 8, "nv": len(pv),
                        "n_index": len(npool) // 8, "nn": len(nb) // 8, "scale": 0})
        vpool += local
        npool += nb
        nprims += n
    tmd = M.Tmd(tmmd.tmd.tid, tmmd.tmd.flags, objects, vpool, npool)
    skel = [(-1, -1), (-1, 0)] + [(k, 1) for k in range(len(parts))]
    bones = len(skel)
    rest = [[4096, 4096, 4096, 0, 0, 0, *centre]] + [[4096, 4096, 4096, 0, 0, 0, *[c[i] - centre[i] for i in range(3)]]
                                                     for c in centres]

    # --- animations: one per template animation, same frames and loop structure, the template's root motion
    def still_anim(blob):
        """The template's stream as it is (its frames, loops and the forever loops partner.c breaks out of by setting
        loopCount 0xff -> 1, then waits for the end), its bones' records dropped (root records kept), sounds and
        texture copies dropped, the egg's rest pose as the start record."""
        d = M.decode_anim(blob, tbones)
        ops = [("key", op[1], [r for r in op[2] if r[0] & 0x3F == 0]) if op[0] == "key" else op
               for op in d["ops"] if op[0] in ("key", "loop", "endloop")]
        pose = [int(round(v)) & 0xFFFF for r in rest for v in r[3:9]]
        return M.encode_anim({"head": d["head"] & 0x7FFF, "pose": pose, "ops": ops, "tail": d["tail"]})

    def moving_anim(blob, slot):
        d = M.decode_anim(blob, tbones)
        fc, looped = d["head"] & 0x7FFF, any(op[0] == "loop" for op in d["ops"])
        if looped and not (d["ops"][0][0] == "loop" and d["ops"][0][1] == 0x10FF and d["ops"][-1][0] == "endloop"
                           and d["ops"][-1][1:] == (0x2000 | fc, 1)
                           and sum(op[0] in ("loop", "endloop") for op in d["ops"]) == 2):
            raise SystemExit(f"template slot {slot:#x}: a loop other than one forever loop over the whole stream")
        roots = [(op[1] & 0xFFF, [ins, div, *vals]) for op in d["ops"] if op[0] == "key"
                 for ins, div, vals in op[2] if ins & 0x3F == 0]
        kind, deg, cycles = MOTION[slot]
        target = []
        for f in range(fc):
            t = f / max(1, fc - 1)          # a loop's last frame repeats its first (A.close_loop: no drift)
            if kind == "rock":
                ang = deg * math.sin(2 * math.pi * cycles * t)
            else:                           # shake: from rest, shaking, easing back to rest
                ang = deg * math.sin(2 * math.pi * cycles * t) * math.sin(math.pi * t)
            frame = [list(r) for r in rest]
            if ang:
                rot, loc = rock_pose(ang, half)
                frame[0][3:6] = rot
                frame[0][6:9] = [centre[0] + loc[0], bottom + loc[1], centre[2] + loc[2]]
            target.append(frame)
        if looped:
            A.close_loop(target)
        blob_out = A.encode(target, False, fc, looped, root_records=roots)
        err = A.max_error(blob_out, target, bones)
        if err["rot"] > 8 or err["loc"] > 2:
            raise SystemExit(f"slot {slot:#x}: encoding error {err}")
        return blob_out

    def build_anim(blob, slot):
        new = moving_anim(blob, slot) if slot in MOTION else still_anim(blob)
        # the template's timing and root motion, tick for tick (300 ticks: forever loops are cut there)
        t_vals, t_line = A.play(blob, tbones, ticks=300, keep_root=True, return_timeline=True)
        n_vals, n_line = A.play(new, bones, ticks=300, keep_root=True, return_timeline=True)
        if t_line != n_line or [v[0] for v in t_vals] != [v[0] for v in n_vals]:
            raise SystemExit(f"slot {slot:#x}: timing or root motion differs from the template's")
        return new, MOTION.get(slot, ("still",))[0]

    first_slot = {}
    for slot, ai in enumerate(tmmd.anim.table):
        if ai is not None and (ai not in first_slot or slot in MOTION and first_slot[ai] not in MOTION):
            first_slot[ai] = slot
    for ai, slot in first_slot.items():   # a template animation shared by a moving slot and others moves in all
        clash = [s for s, x in enumerate(tmmd.anim.table) if x == ai and s in MOTION and s != slot]
        if clash:
            raise SystemExit(f"template animation {ai} serves slots {slot:#x} and {clash}: give them one motion")
    anims, kinds = [], {}
    for ai in range(len(tmmd.anim.anims)):
        if ai in first_slot:
            blob, kinds[ai] = build_anim(tmmd.anim.anims[ai], first_slot[ai])
        else:
            blob = A.encode([rest[:]], False, 1, False)   # unused by every slot: a one-frame stand-in
        anims.append(blob)
    mmd = M.Mmd(tmd, M.AnimBlock(list(tmmd.anim.table), anims))
    data = mmd.build()
    if len(data) > R.MAX_MMD:
        raise SystemExit(f"MMD {len(data)} B > {R.MAX_MMD}")
    if M.Mmd.parse(data).build() != data:
        raise SystemExit("MMD does not parse back")

    # --- texture slot: TAMA.TIM's picture on top, the egg's palette as row 0
    image = tama.image + bytes(64 * 2 * (128 - tama.image_rect[3]))
    clut = struct.pack("<16H", *pal) * 16
    tim = T.Tim(0, base_tim.image_rect, image, base_tim.clut_rect[:2] + (16, 16), clut, base_tim.flag_bits)

    # --- size data for DIGIMON_DATA from the idle pose (DW1 y is down), as dw1_species_rigid.py
    pose = M.bind_pose(anims[tmmd.anim.table[0]], bones)
    w = M.world_matrices(skel, pose)
    pts = []
    for b, (obj, _) in enumerate(skel):
        if obj >= 0:
            r, t = w[b]
            o = objects[obj]
            for i in range(o["nv"]):
                v = struct.unpack_from("<3h", vpool, (o["v_index"] + i) * 8)
                pts.append([sum(r[j][k] * v[k] for k in range(3)) + t[j] for j in range(3)])
    height = int(round(max(-q[1] for q in pts)))
    radius = int(round(max(math.hypot(q[0], q[2]) for q in pts) * 0.6))
    techs = R.template_techs(dw1, tmpl)

    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}.MMD").write_bytes(data)
    (out / f"{stem}.TIM").write_bytes(T.build_alltim_slot(tim))
    info = {"source": f"TAMA.TMD egg {egg}", "parts": len(parts), "triangles_and_quads": nprims,
            "vertices": len(vpool) // 8, "size": size, "palette": [f"{x:04x}" for x in pal],
            "moving_slots": {f"{s:#04x}": MOTION[s][0] for s in MOTION if s < len(tmmd.anim.table)
                             and tmmd.anim.table[s] is not None}}
    meta = {"stem": stem, "name": opt(a, "--name"), "template": tmpl, "bone_count": bones, "skeleton": skel,
            "tech_anchors": [], "height": height, "radius": radius, "mmd_size": len(data),
            "anim_slots": sum(1 for x in mmd.anim.table if x is not None), "unique_anims": len(anims),
            "palettes": 1, "techs": techs, "tech_positions": list(range(len(techs))), "efe_bones": [],
            "condition_fx": [0, -(height + 24), 0, 0], "egg": info}
    (out / f"{stem}.json").write_text(json.dumps(meta, indent=1))
    M.export_obj(mmd, tim, skel, w, out / "preview", f"{stem.lower()}_idle")
    print(f"{meta['name']} -> {stem}: egg {egg} of TAMA.TMD, {len(parts)} parts on bones {FIRST_PART_BONE}-{bones - 1}, "
          f"{nprims} prims, MMD {len(data)} B, height {height} radius {radius}, template {tstem} "
          f"({len(first_slot)} animations), techs {[hex(x) for x in techs]}")


if __name__ == "__main__":
    main()
