# Writes MetalGarurumon's and Raidramon's hit reactions (slots 0x28 / 0x29) as frames files for dw1_new_species.py --slot-frames: a recoil from the battle stance.
#   python -P -E dw1_mgru_hits.py <built species dir: work/out/species/MGRU or RAID> <out dir>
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
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dw1_roof_anims import Rig, axis_rot  # noqa: E402
from dw1_warg_anims import hermite, turn  # noqa: E402

X = (1.0, 0.0, 0.0)
# bones per build (battle stance: y down, facing -z): body = the root's children, neck = turned for the head toss,
# front / hind legs = the shoulders / thighs, front / hind feet = the pivots
RIGS = {
    # rump, chest (neck, head, front legs, blades), hind legs, tail
    "MGRU": dict(body=(1, 2, 16, 19, 22), neck=3, front_legs=(6, 10), hind_legs=(16, 19),
                 front_feet=(8, 12), hind_feet=(18, 21)),
    # rump plate, hind legs, tail, chest (neck 15 -> head 25, front legs 17 / 21)
    "RAID": dict(body=(1, 2, 7, 11, 14), neck=15, front_legs=(17, 21), hind_legs=(2, 7),
                 front_feet=(20, 24), hind_feet=(6, 10)),
}

# (slot, name, ticks, body pitch at the peak (degrees; + tips the front down), pivot feet, head extra, lifted legs,
#  timing keys (tick, share of the peak))
HITS = [
    (0x28, "hit_front", 41, -20.0, "hind_feet", -14.0, "front_legs",
     [(0, 0.0), (3, 1.0), (9, 0.85), (22, 0.15), (30, 0.0)]),
    (0x29, "hit_back", 61, 14.0, "front_feet", 12.0, "hind_legs",
     [(0, 0.0), (4, 1.0), (12, 0.8), (32, 0.1), (42, 0.0)]),
]


def pose(base, rig, pitch, feet, head, legs, k):
    """The stance tipped by k x pitch about the ground under `feet`, the head turned k x head more, the lifted legs
    turned back toward hanging by half the tip."""
    r = base.copy()
    z = sum(r.T[f][2] for f in feet) / len(feet)
    pivot = (0.0, 0.0, z)
    q = axis_rot(X, k * pitch)
    for b in rig["body"]:
        turn(r, b, q, pivot)
    r.rotate(rig["neck"], axis_rot(X, k * head))
    for b in legs:
        r.rotate(b, axis_rot(X, -0.5 * k * pitch))
    return r.frame()


def main():
    a = sys.argv[1:]
    if len(a) != 2:
        sys.exit("usage: dw1_mgru_hits.py <built species dir: work/out/species/MGRU or RAID> <out dir>")
    base = Rig(a[0], slot=0x21, tick=0)
    if base.stem not in RIGS:
        sys.exit(f"{base.stem}: no bones listed (RIGS: {', '.join(RIGS)})")
    rig = RIGS[base.stem]
    who = {"MGRU": "MetalGarurumon", "RAID": "Raidramon"}[base.stem]
    for slot, name, ticks, pitch, feet, head, legs, keys in HITS:
        frames = [pose(base, rig, pitch, rig[feet], head, rig[legs], hermite(keys, t)) for t in range(ticks)]
        doc = {"_comment": (f"{who}'s {name} (slot {slot:#04x}; dw1_mgru_hits.py): a recoil from his battle "
                            "stance, for dw1_new_species.py --slot-frames. Per tick, per bone 1..n-1 of the build's "
                            "skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; offset from the parent "
                            "bone). No root track: the template slot's own knock-back (same length)."),
               "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": False,
               "frames": [[[round(v, 1) for v in b] for b in f] for f in frames]}
        keys_ = ("_comment", "stem", "bone_count", "skeleton", "loop")
        lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in keys_),
                 ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]),
                 ' ]', '}']
        out = Path(a[1]) / f"{base.stem.lower()}_{name}.frames.json"
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{out}: {ticks} ticks, peak {pitch:+.0f} degrees about the {feet.replace('_', ' ')}")


if __name__ == "__main__":
    main()
