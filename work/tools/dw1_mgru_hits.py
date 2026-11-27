# Writes the hit reactions (slots 0x28 / 0x29) of MetalGarurumon, Raidramon, SaberLeomon, Crabmon and Dolphmon as frames files for dw1_new_species.py --slot-frames: a recoil from the battle stance.
#   python -P -E dw1_mgru_hits.py <built species dir: work/out/species/MGRU, RAID, SABR, CRAB or DOLP> <out dir>
# The user, 2026-11-05 (a screenshot in the arena): "metalgarurumon model breaks when attacked". The hit reactions were
# Garurumon's (his template) retargeted: Garurumon rears onto his hind legs when hit from the front (0x28) and bucks,
# rump up, when hit from behind (0x29); on MetalGarurumon's long armoured legs that flung a hind leg sideways and
# swung both hind legs over his back. No other mapping (structural, special), donor (Monochromon, Unimon, Elecmon) or
# his own DW2 hit clips (20 / 21: they tumble flat without DW2's hop) looked right. These are built from his battle
# stance (0x21's first frame of the built MMD, dw1_roof_anims.Rig), so no leg motion is carried over from another
# body: the whole body tips back about the hind feet (front hit) or forward about the front feet (back hit), the head
# tossed with it, the lifted legs hanging, then settles. The files keep the template slots' lengths (41 / 61 ticks) and
# have no root track, so the builder keeps the template's knock-back (root records: 460 back / 700 forward). numpy.
# 2026-11-09, the user: "sure, same recoil for raidramon" (also on Garurumon: his 0x29 swung both hind legs over his
# back, 0x28 tucked them up); the same recoil from his own stance, bones per stem in RIGS.
# 2026-11-16 (animation audit, round 2): three more DW2 builds whose template hits broke. SaberLeomon (Garurumon's
# too): 0x28 flung a hind leg over his back and both slots put his legs 75 under the floor; Garurumon's recoil, tipped
# about the toe that leads the tip (pivot "toe": his fore paws stand in a stride, the right one 150 ahead of the left,
# and a tip about their middle put it 99 under). Crabmon (on Betamon, 47 / 47 ticks): Betamon's 0x28 stood him on his
# end with a leg in the floor, and his 0x29 put a rear leg 79 under; he rears back about his rear leg tips, claws
# thrown up, or (from behind) tips forward onto his front walking feet with the claws raised clear and a small hop
# over the shove (his feet skated it). Dolphmon (on Whamon, 41 / 47 ticks; no legs, he floats with the tail fluke just
# off the floor): Whamon's hits split him in two; the whole fish turns about his waist (bone 12's joint), head and
# snout together (they hang from the root apart), nose up and tail flung back for a front hit, nose down and tail
# curled under for a back hit, mouth open, fins swept. His DW2 clips scale his root's parts 1.15 in every slot: his
# files hold the poses without it (frame_scaled) plus the stance's "scale", which the builder must encode (else he
# plays 13% smaller for the hit). The new front hits peak on tick 4 (Garurumon's keys, on tick 3, stop dead on the
# peak: a one-tick pop to species_anim_check.py). The knock-back stays the template's (Whamon 650 back / 600 forward,
# Betamon 400 / 400, Garurumon 460 / 700). Each file's deepest point is printed (the stance's own: SaberLeomon's paws
# stand 5 in the floor). Then the same toe pivot where MetalGarurumon's and Raidramon's sank: his 0x28 hind heel 23
# under (and its tick-3 pop: the new front keys), his 0x29 fore paws 55, Raidramon's 0x29 fore paws 36; Raidramon's
# 0x28 stayed on the floor and is unchanged (pivot per slot).
# 2026-11-19 (the user on SaberLeomon's review GIF: "hit front he is gliding back to much in the end for no reason"):
# the template's knock-back went on long after the recoil had settled, his feet planted: Garurumon's root takes 0x28
# 263 back by tick 19, then 200 more over ticks 19-40; 0x29 401 forward by tick 8, then 300 more at a steady 9-10 a
# tick to tick 40 (MetalGarurumon and Raidramon carry the same root). SHOVE gives a stem's hits a root track of their
# own: a shove on the impact that eases out and stops (units, ticks), then still. JAW opens a lower jaw on the impact
# (SaberLeomon's bone 3 is one, hinged at its origin, +x opens: agent M's find, checked on a close-up render).
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
from dw1_roof_anims import Rig, axis_rot  # noqa: E402
from dw1_warg_anims import hermite, turn  # noqa: E402

X = (1.0, 0.0, 0.0)
Y = (0.0, 1.0, 0.0)
# bones per build (battle stance: y down, facing -z): body = the root's children, neck = turned for the head toss,
# front / hind legs = the shoulders / thighs, front / hind feet = the pivots. Optional: pivot "toe" (the floor under
# the foremost / hindmost floor contact of the feet, on the side the tip turns down; default: under their origins),
# "bone" (a floating body: the feet entry is one bone, the turn is about its origin); head = [(bones, about)] in
# place of neck, each group turned about one bone's origin (None: each bone about its own).
RIGS = {
    # rump, chest (neck, head, front legs, blades), hind legs, tail
    "MGRU": dict(body=(1, 2, 16, 19, 22), neck=3, front_legs=(6, 10), hind_legs=(16, 19),
                 front_feet=(8, 12), hind_feet=(18, 21), pivot="toe"),
    # rump plate, hind legs, tail, chest (neck 15 -> head 25, front legs 17 / 21)
    "RAID": dict(body=(1, 2, 7, 11, 14), neck=15, front_legs=(17, 21), hind_legs=(2, 7),
                 front_feet=(20, 24), hind_feet=(6, 10), pivot={0x29: "toe"}),
    # torso and mane (neck 2 -> head 23, fore legs 5 / 8), hips (tail 12, hind legs 15 / 19)
    "SABR": dict(body=(1, 11), neck=2, front_legs=(5, 8), hind_legs=(15, 19),
                 front_feet=(7, 10), hind_feet=(18, 22), pivot="toe"),
    # shell 22 (walking legs 3-4, 6-8, 11-12, 13-14; rear legs 24-2, 9-10 arching back to the floor; claws 15-17 and
    # the big one 18-21 lying across his front), face 23
    "CRAB": dict(body=(22, 23), head=[((15, 18), None)], front_legs=(6, 13), hind_legs=(3, 11, 24, 9),
                 front_feet=(8, 14), hind_feet=(2, 10), pivot="toe"),
    # head 3 (eyes, dorsal fin), snout 9 (jaw 10), fins 7 / 8, body 12 -> rear body 11 -> tail 4 -> 5 -> fluke 6
    "DOLP": dict(body=(3, 7, 8, 9, 12), head=[((3, 9, 7, 8), 12)], waist=(12,), pivot="bone"),
}

# per hit: (slot, name, ticks, body pitch at the peak (degrees; + tips the front down), pivot feet, head extra, lifted
#  legs, timing keys (tick, share of the peak)[, more turns at the peak [(bones, axis, degrees)], lift at the peak
#  (units up; or (units, its own timing keys))])
GARURU = [
    (0x28, "hit_front", 41, -20.0, "hind_feet", -14.0, "front_legs",
     [(0, 0.0), (3, 1.0), (9, 0.85), (22, 0.15), (30, 0.0)]),
    (0x29, "hit_back", 61, 14.0, "front_feet", 12.0, "hind_legs",
     [(0, 0.0), (4, 1.0), (12, 0.8), (32, 0.1), (42, 0.0)]),
]
# a front hit's peak on tick 4 through 0.6 on tick 2: Garurumon's keys (peak on 3) stop the snap dead on the peak, a
# one-tick pop to species_anim_check.py (Raidramon's 0x28, which kept to the floor, keeps them)
FRONT = [(0, 0.0), (2, 0.6), (4, 1.0), (10, 0.85), (22, 0.15), (30, 0.0)]
HITS = {
    "MGRU": [   # 2026-11-16: his hind heel went 23 under in 0x28, his fore paws 55 in 0x29 (pivot "toe")
        (0x28, "hit_front", 41, -20.0, "hind_feet", -14.0, "front_legs", FRONT),
        # 2026-11-22 (agent Z; the user: "fix please" to the leftovers): the back hit's 340 shove ran with his fore paws
        # planted (they slid 489 / 337 units along the floor; his hind paws hang in the tip). Now a lurch: the hit
        # throws him forward off his fore paws too (up 45 over ticks 1-3, down on them by tick 8, the tip as before),
        # and the shove moves him only while no paw touches the floor
        # (AIR). Written as mgru_hit_back_air (the 11-16 / 11-19 mgru_hit_back stays as it was).
        (0x29, "hit_back_air", 61, 14.0, "front_feet", 12.0, "hind_legs",
         [(0, 0.0), (4, 1.0), (12, 0.8), (32, 0.1), (42, 0.0)], [],
         (45.0, [(0, 0.0), (1, 0.55), (3, 1.0), (5, 0.85), (7, 0.3), (8, 0.0)]))],
    "RAID": GARURU,   # his 0x28 stays on the floor (only 0x29's fore paws went 36 under: pivot "toe" there)
    "SABR": [   # from behind his head lags the lurch (his sabre fangs reach the floor: tossed down, they dug in)
        (0x28, "hit_front", 41, -20.0, "hind_feet", -14.0, "front_legs", FRONT),
        (0x29, "hit_back", 61, 14.0, "front_feet", -16.0, "hind_legs",
         [(0, 0.0), (4, 1.0), (12, 0.8), (32, 0.1), (42, 0.0)])],
    "CRAB": [   # Betamon's lengths; claws up 30 (front hit) or 28 against the forward tip (clear of the floor); from
        # behind a hop over Betamon's fast shove (400 in 12 ticks: his feet skated it; Betamon's own leave the floor)
        (0x28, "hit_front", 47, -14.0, "hind_feet", -30.0, "front_legs",
         [(0, 0.0), (2, 0.6), (4, 1.0), (10, 0.85), (24, 0.15), (33, 0.0)]),
        (0x29, "hit_back", 47, 15.0, "front_feet", -28.0, "hind_legs",
         [(0, 0.0), (4, 1.0), (10, 0.8), (25, 0.1), (33, 0.0)], [],
         (30.0, [(0, 0.0), (1, 0.6), (3, 1.0), (9, 0.8), (14, 0.0)])),
    ],
    "DOLP": [   # Whamon's lengths; head and snout 12 / 10 more than the body, the rear body and tail flung back /
        # curled under, the jaw open, the fins swept back, a bob up on the impact
        (0x28, "hit_front", 41, -14.0, "waist", -12.0, None, FRONT,
         [((11,), X, 22.0), ((4, 5), X, 12.0), ((10,), X, 22.0), ((7,), Y, 30.0), ((8,), Y, -30.0)], 40.0),
        (0x29, "hit_back", 47, 12.0, "waist", 10.0, None,
         [(0, 0.0), (4, 1.0), (10, 0.8), (25, 0.1), (33, 0.0)],
         [((11,), X, -22.0), ((4, 5), X, -14.0), ((10,), X, 18.0), ((7,), Y, -25.0), ((8,), Y, 25.0)], 25.0),
    ],
}
WHO = {"MGRU": "MetalGarurumon", "RAID": "Raidramon", "SABR": "SaberLeomon", "CRAB": "Crabmon", "DOLP": "Dolphmon"}
# per stem, per slot: (units, ticks) of the shove (0x28 back, +z; 0x29 forward, -z); stems not listed keep the
# template's knock-back (no root track in the file)
SHOVE = {"SABR": {0x28: (240.0, 10), 0x29: (340.0, 11)},
         # 2026-11-19 (the lead, after SaberLeomon's: the same late glide on Garurumon's root; agent M)
         "MGRU": {0x28: (240.0, 10), 0x29: (340.0, 11)},
         "RAID": {0x28: (240.0, 10), 0x29: (340.0, 11)}}
# per stem, per slot (agent Z, 2026-11-22): the SHOVE's distance moves the root only on ticks where the whole body is at
# least `gap` above the stance's own lowest point (the shove's ease-out increments kept on those ticks, scaled to its
# full distance), still from the landing on: no paw slides along the floor while he travels
AIR = {"MGRU": {0x29: dict(gap=4.0)}}
# per stem: (jaw bone, degrees open at the peak, timing keys): a cry on the impact, shut again as he steadies
JAW = {"SABR": (3, 24.0, [(0, 0.0), (2, 0.75), (4, 1.0), (9, 0.7), (18, 0.0)])}


def shove(units, ticks, t):
    """The shove's distance at tick t: fast on the impact, easing out to a stop at `ticks`."""
    u = min(1.0, t / ticks)
    return units * (1.0 - (1.0 - u) ** 2.5)


def mesh_of(base):
    """Per bone: its mesh vertices in its own frame (None: no mesh)."""
    out = []
    for o, _ in base.skel:
        if o < 0:
            out.append(None)
            continue
        ob = base.mmd.tmd.objects[o]
        out.append(np.array([struct.unpack_from("<3h", base.mmd.tmd.vpool, (ob["v_index"] + j) * 8)
                             for j in range(ob["nv"])], float) if ob["nv"] else None)
    return out


def world(r, verts, bones=None):
    return np.concatenate([v @ r.R[b].T + r.T[b] for b, v in enumerate(verts)
                           if v is not None and (bones is None or b in bones)])


def pivot_of(base, rig, feet, pitch, verts, slot):
    """The point the body tips about: the floor under the feet bones' origins, under their foremost (pitch > 0) /
    hindmost floor contact ("toe"), or one bone's origin ("bone"); rig["pivot"] may name the mode per slot."""
    mode = rig.get("pivot", "origin")
    if isinstance(mode, dict):   # per slot
        mode = mode.get(slot, "origin")
    if mode == "bone":
        return base.T[feet[0]].copy()
    if mode == "toe":
        w = world(base, verts, feet)
        ground = w[w[:, 1] >= w[:, 1].max() - 15.0]
        return (0.0, 0.0, ground[:, 2].min() if pitch > 0 else ground[:, 2].max())
    return (0.0, 0.0, sum(base.T[f][2] for f in feet) / len(feet))


def stance_scale(base):
    """Per bone 1..n-1: the battle stance's own scale [sx, sy, sz] (4096 = 1); None when no bone is scaled."""
    vals = A.play(base.mmd.anim.anims[base.mmd.anim.table[0x21]], base.n, ticks=1, keep_root=True)[-1]
    sc = [[float(x) for x in v[0:3]] for v in vals[1:]]
    return sc if any(abs(x - 4096) > 1 for b in sc for x in b) else None


def frame_scaled(r):
    """Rig.frame() for a build whose bones carry scale (Rig's matrices include it; Rig.frame() then folds it into the
    angles and offsets): per bone the turn without the scale and the offset in the parent's own scaled frame, as the
    engine composes them (world = parent * (RotMatrix * scale, offset))."""
    out = []
    for b in range(1, len(r.skel)):
        p = r.skel[b][1]
        Rp, Tp = (np.eye(3), np.zeros(3)) if p <= 0 else (r.R[p], r.T[p])
        inv = np.linalg.inv(Rp)
        m = inv @ r.R[b]
        rl, tl = m / np.linalg.norm(m, axis=0), inv @ (r.T[b] - Tp)
        ry = math.asin(max(-1.0, min(1.0, rl[0][2])))
        if abs(math.cos(ry)) > 1e-6:
            rx, rz = math.atan2(-rl[1][2], rl[2][2]), math.atan2(-rl[0][1], rl[0][0])
        else:
            rx, rz = math.atan2(rl[2][1], rl[1][1]), 0.0
        f = A.TURN / (2 * math.pi)
        out.append([rx * f, ry * f, rz * f] + [float(v) for v in tl])
    return out


def pose(base, rig, pitch, pivot, head, legs, k, more=(), lift=0.0):
    """The stance tipped by k x pitch about the pivot, the head turned k x head more, the lifted legs turned back
    toward hanging by half the tip; then the other turns (each bone about its own origin) and the lift (units up,
    already timed)."""
    r = base.copy()
    q = axis_rot(X, k * pitch)
    for b in rig["body"]:
        turn(r, b, q, pivot)
    if "neck" in rig:
        r.rotate(rig["neck"], axis_rot(X, k * head))
    for bones, about in rig.get("head", ()):
        qh = axis_rot(X, k * head)
        if about is None:
            for b in bones:
                r.rotate(b, qh)
        else:
            p = r.T[about].copy()
            for b in bones:
                turn(r, b, qh, p)
    for b in legs:
        r.rotate(b, axis_rot(X, -0.5 * k * pitch))
    for bones, axis, deg in more:
        for b in bones:
            r.rotate(b, axis_rot(axis, k * deg))
    if lift:
        r.translate((0.0, -lift, 0.0))
    return r


def main():
    a = sys.argv[1:]
    if len(a) != 2:
        sys.exit("usage: dw1_mgru_hits.py <built species dir: work/out/species/MGRU, RAID, SABR, CRAB or DOLP> "
                 "<out dir>")
    base = Rig(a[0], slot=0x21, tick=0)
    if base.stem not in RIGS:
        sys.exit(f"{base.stem}: no bones listed (RIGS: {', '.join(RIGS)})")
    rig = RIGS[base.stem]
    who = WHO[base.stem]
    verts = mesh_of(base)
    stance_low = world(base, verts)[:, 1].max()
    scale = stance_scale(base)   # Dolphmon's DW2 clips scale his root's parts 1.15 in every slot
    for hit in HITS[base.stem]:
        slot, name, ticks, pitch, feet, head, legs, keys = hit[:8]
        more, lift = (hit[8], hit[9]) if len(hit) > 8 else ((), 0.0)
        built = base.mmd.anim.anims[base.mmd.anim.table[slot]]
        if int.from_bytes(built[:2], "little") & 0x7FFF != ticks:
            sys.exit(f"{base.stem} slot {slot:#04x}: the build's slot has "
                     f"{int.from_bytes(built[:2], 'little') & 0x7FFF} frames, the table says {ticks} (the template's)")
        pivot = pivot_of(base, rig, rig[feet], pitch, verts, slot)
        up, up_keys = lift if isinstance(lift, tuple) else (lift, keys)   # a hop on its own timing, or with the tip
        rigs = [pose(base, rig, pitch, pivot, head, rig[legs] if legs else (), hermite(keys, t), more,
                     up * hermite(up_keys, t)) for t in range(ticks)]
        jaw = JAW.get(base.stem)
        if jaw:   # about the jaw's own x axis (its hinge), after the head's turns
            for t, r in enumerate(rigs):
                r.rotate(jaw[0], axis_rot(r.R[jaw[0]][:, 0], jaw[1] * hermite(jaw[2], t)))
        frames = [frame_scaled(r) if scale else r.frame() for r in rigs]
        low = max(world(r, verts)[:, 1].max() for r in rigs)
        doc = {"_comment": (f"{who}'s {name} (slot {slot:#04x}; dw1_mgru_hits.py): a recoil from his battle "
                            "stance, for dw1_new_species.py --slot-frames. Per tick, per bone 1..n-1 of the build's "
                            "skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; offset from the parent "
                            "bone). No root track: the template slot's own knock-back (same length)."),
               "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": False,
               "frames": [[[round(v, 1) for v in b] for b in f] for f in frames]}
        keys_ = ("_comment", "stem", "bone_count", "skeleton", "loop")
        if scale:
            doc["_comment"] += (" scale: per bone [sx, sy, sz] (4096 = 1), every tick: the build's own (its DW2 clips "
                                "scale bones in every slot); a builder without it plays him unscaled (smaller).")
            doc["scale"] = [[round(v) for v in b] for b in scale]
            keys_ += ("scale",)
        sh = SHOVE.get(base.stem, {}).get(slot)
        if sh:
            sign = 1.0 if slot == 0x28 else -1.0   # the stance faces -z: a front hit shoves him back (+z)
            doc["_comment"] = doc["_comment"].replace(
                "No root track: the template slot's own knock-back (same length).",
                f"root: bone 0 per tick [rx, ry, rz, x, y, z]: a shove of {sh[0]:.0f} on the impact, easing out to a "
                f"stop on tick {sh[1]}, then still (the template's knock-back glided on to the end).")
            doc["root"] = [[0, 0, 0, 0, 0, round(sign * shove(sh[0], sh[1], t), 1) + 0.0] for t in range(ticks)]
            air = AIR.get(base.stem, {}).get(slot)
            if air:   # only while airborne (AIR): the increments of the ticks he is off the floor, scaled to the whole
                lows = [world(r, verts)[:, 1].max() for r in rigs]
                up = [t > 0 and lows[t] < stance_low - air["gap"] for t in range(ticks)]
                inc = [shove(1.0, sh[1], t) - shove(1.0, sh[1], t - 1) if up[t] else 0.0 for t in range(ticks)]
                tot = sum(inc) or 1.0
                z, root = 0.0, []
                for t in range(ticks):
                    z += sh[0] * inc[t] / tot
                    root.append([0, 0, 0, 0, 0, round(sign * z, 1) + 0.0])
                doc["root"] = root
                doc["_comment"] = doc["_comment"].replace(
                    f"a shove of {sh[0]:.0f} on the impact, easing out to a stop on tick {sh[1]}, then still",
                    f"a shove of {sh[0]:.0f} that moves him only while no paw touches the floor (ticks "
                    f"{[t for t in range(ticks) if up[t]]}), then still")
                print(f"   airborne ticks {[t for t in range(ticks) if up[t]]}; root per tick "
                      f"{[round(b[5] - a[5]) for a, b in zip(root, root[1:])][:12]}")
            keys_ += ("root",)
        if jaw:
            doc["_comment"] += f" The jaw (bone {jaw[0]}) opens {jaw[1]:.0f} degrees on the impact."
        lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in keys_),
                 ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]),
                 ' ]', '}']
        out = Path(a[1]) / f"{base.stem.lower()}_{name}.frames.json"
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{out}: {ticks} ticks, peak {pitch:+.0f} degrees about the {feet.replace('_', ' ')}; deepest point "
              f"{low:.0f} (y down; the stance {stance_low:.0f})")


if __name__ == "__main__":
    main()
