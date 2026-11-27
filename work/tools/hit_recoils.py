# Hit reactions (0x28 front / 0x29 back) as a recoil from the battle stance, for the four-legged species whose template
# hits break them (agent P, 2026-11-19): Gazimon (on Gabumon) and Gizamon (on Betamon). Frames files for
# dw1_new_species.py --slot-frames (species.json "slot_frames").
#   py -3.11 -P -E work/tools/hit_recoils.py <built species dir: work/out/species/GAZI or GIZA> <out dir>
# The user (2026-11-19, on the Rookies' review GIFs): "gizamon hit front is broken. gazimon hit front, hit back, faint,
# are broken". Gabumon's hits tumbled Gazimon onto his back, belly up, legs in the air and parts under the floor, then
# popped him back; Betamon's front hit threw Gizamon up and back with his legs folded into his body, and the templates'
# knock-backs slide them 380-415 units over the whole slot. Built as dw1_mgru_hits.py builds MetalGarurumon's (its
# helpers: the stance tipped about the toe that leads the tip, the head tossed with it, the lifted legs hanging, a
# shove of its own on the impact that eases out and stops, then still), nothing taken from the template's motion:
# front hit: front up about the hind toes; back hit: the rump up about the front toes; settled back into the battle
# stance well before the end (the battle idle follows). The template slot's length is kept (its sound cues stay in
# step). Prints each file's deepest point per tick against the stance's (nothing under the floor).
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dw1_mgru_hits import X, Y, frame_scaled, mesh_of, pivot_of, pose, shove, stance_scale, world  # noqa: E402
from dw1_roof_anims import Rig, axis_rot  # noqa: E402
from dw1_warg_anims import hermite  # noqa: E402

Z = (0.0, 0.0, 1.0)
# bones per build (battle stance: y down, facing -z): body = the root-level parts turned together (everything rides on
# them), neck / head groups turned more, the legs and feet (pivots), pivot "toe"
RIGS = {
    # chest 24 (head 1: jaw 2, ears 4 / 5; fore legs 6-7-8 (+x) / 9-10-11), hips 12 (tail 13-14-15, hind legs
    # 16-17-18-19 (+x) / 20-21-22-23)
    "GAZI": dict(body=(24, 12), neck=1, front_legs=(6, 9), hind_legs=(16, 20),
                 front_feet=(8, 11), hind_feet=(19, 23), pivot="toe"),
    # everything hangs from the root: body 16, head 17 (jaw 18), fore legs 12-13 (-x) / 14-15, hind legs 2-3-4 (-x) /
    # 6-8-9, tail 10-11
    "GIZA": dict(body=(16, 17, 2, 6, 10, 12, 14), head=[((17,), 17)], front_legs=(12, 14), hind_legs=(2, 6),
                 front_feet=(13, 15), hind_feet=(4, 9), pivot="toe"),
}
# per hit: (slot, name, ticks, body pitch at the peak (degrees; + tips the front down), pivot feet, head extra, lifted
#  legs, timing keys (tick, share of the peak)[, more turns at the peak [(bones, axis, degrees)], lift])
HITS = {
    "GAZI": [   # Gabumon's lengths (41 / 41); the ears flung back with the head (front) / forward (back)
        (0x28, "hit_front", 41, -16.0, "hind_feet", -14.0, "front_legs",
         [(0, 0.0), (2, 0.6), (4, 1.0), (10, 0.85), (20, 0.15), (28, 0.0)],
         [((4, 5), X, -25.0), ((13,), X, 12.0)]),
        (0x29, "hit_back", 41, 13.0, "front_feet", -12.0, "hind_legs",
         [(0, 0.0), (4, 1.0), (10, 0.8), (22, 0.1), (30, 0.0)],
         [((4, 5), X, 20.0), ((13,), X, -15.0)]),
    ],
    "GIZA": [   # Betamon's length (47); the head thrown up, the tail swung down
        (0x28, "hit_front", 47, -15.0, "hind_feet", -18.0, "front_legs",
         [(0, 0.0), (2, 0.6), (4, 1.0), (10, 0.85), (22, 0.15), (30, 0.0)],
         [((10,), X, 10.0)]),
    ],
}
WHO = {"GAZI": "Gazimon", "GIZA": "Gizamon"}
# per stem, per slot: (units, ticks) of the shove (0x28 back, +z; 0x29 forward, -z): about 0.45 of the height
SHOVE = {"GAZI": {0x28: (150.0, 9), 0x29: (150.0, 9)}, "GIZA": {0x28: (110.0, 8)}}


def main():
    a = sys.argv[1:]
    if len(a) != 2:
        sys.exit("usage: hit_recoils.py <built species dir: work/out/species/GAZI or GIZA> <out dir>")
    base = Rig(a[0], slot=0x21, tick=0)
    if base.stem not in RIGS:
        sys.exit(f"{base.stem}: no bones listed (RIGS: {', '.join(RIGS)})")
    rig, who = RIGS[base.stem], WHO[base.stem]
    verts = mesh_of(base)
    stance_low = world(base, verts)[:, 1].max()
    scale = stance_scale(base)
    for hit in HITS[base.stem]:
        slot, name, ticks, pitch, feet, head, legs, keys = hit[:8]
        more, lift = (hit[8] if len(hit) > 8 else ()), (hit[9] if len(hit) > 9 else 0.0)
        built = base.mmd.anim.anims[base.mmd.anim.table[slot]]
        if int.from_bytes(built[:2], "little") & 0x7FFF != ticks:
            sys.exit(f"{base.stem} slot {slot:#04x}: the build's slot has "
                     f"{int.from_bytes(built[:2], 'little') & 0x7FFF} frames, the table says {ticks} (the template's)")
        pivot = pivot_of(base, rig, rig[feet], pitch, verts, slot)
        rigs = [pose(base, rig, pitch, pivot, head, rig[legs] if legs else (), hermite(keys, t), more,
                     lift * hermite(keys, t)) for t in range(ticks)]
        frames = [frame_scaled(r) if scale else r.frame() for r in rigs]
        lows = [world(r, verts)[:, 1].max() - stance_low for r in rigs]
        units, n_sh = SHOVE[base.stem][slot]
        sign = 1.0 if slot == 0x28 else -1.0   # the stance faces -z: a front hit shoves him back (+z)
        doc = {"_comment": (f"{who}'s {name} (slot {slot:#04x}; hit_recoils.py): a recoil from his battle stance "
                            f"(tipped {abs(pitch):.0f} degrees {'back about the hind' if pitch < 0 else 'forward about the front'} "
                            f"toes, the head tossed, the lifted legs hanging, settled back by tick {keys[-1][0]}), for "
                            "dw1_new_species.py --slot-frames. Per tick, per bone 1..n-1 of the build's skeleton: "
                            "[rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; offset from the parent bone). root: "
                            f"bone 0 per tick: a shove of {units:.0f} on the impact, easing out to a stop on tick {n_sh}, "
                            "then still (the template's knock-back slid him on to the end)."),
               "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": False,
               "root": [[0, 0, 0, 0, 0, round(sign * shove(units, n_sh, t), 1) + 0.0] for t in range(ticks)],
               "frames": [[[round(v, 1) for v in b] for b in f] for f in frames]}
        keys_ = ["_comment", "stem", "bone_count", "skeleton", "loop"]
        if scale:
            doc["scale"] = [[round(v) for v in b] for b in scale]
            keys_.append("scale")
        lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in keys_),
                 ' "root": [' + ",".join(json.dumps(r, separators=(",", ":")) for r in doc["root"]) + '],',
                 ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]),
                 ' ]', '}']
        out = Path(a[1]) / f"{base.stem.lower()}_{name}.frames.json"
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{out}: {ticks} ticks, peak {pitch:+.0f} degrees about the {feet.replace('_', ' ')}; under the stance's "
              f"lowest point per tick (y down, + = under): max {max(lows):.1f} at tick {int(np.argmax(lows))}")


if __name__ == "__main__":
    main()
