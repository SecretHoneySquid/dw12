# SaberLeomon's Howling Blaster (tech 64, his slot 0x3A; 2026-11-19, agent O): a frames file for species.json
# "slot_frames", from his battle stance (0x21's first frame of the built MMD, dw1_roof_anims.Rig).
#   py -3.11 -P -E sabr_howling.py <built species dir: work/out/species/SABR> <out dir>
# The user (2026-11-19, the review GIF): "Howling blaster looks very underwealming". The DW2 cast clip it had kept him
# crouched through the fire tick and reared him up with the head to the sky while the breath streamed out ahead.
# Timing (the slot keeps Garurumon's 49 ticks, his sound cues and his still root): the move's effect script
# (EFEDAT.EFE block 64, efe_disasm.py) sounds on its start, then from its tick 21 to 41 spawns a breath puff a tick at
# the head's anchor (bone 4), heading where he faces; its roar sound goes on 21. Garurumon's own slot (0x39) growls on
# frame 3 and roars on 21. So:
#   1-9   wind-up: the hind quarters crouch, the chest drops and the head lowers to the target, the fore paws step out
#         and forward into a brace;
#   10-17 the inhale: chest and head drawn back and up, jaw parting, the tail raised;
#   17-23 the thrust: chest and head driven forward and down onto the target, the jaw thrown wide (the roar, frame 21);
#   22-40 the blast held: braced low, head forward, jaw wide, the body shaking with it, pushed back a little;
#   41-44 the recoil: head and chest snap up and back, the jaw shuts;
#   45-49 settle into the battle stance (frame 49 = the stance, which 0x21 starts from).
# His lower jaw is bone 3 (on the head 23, hinged at its origin, +x opens). No root track (Garurumon's is still).
# Paws are planted by IK (front 5-6-7, hind 16-17-18) and keep their own turn, so they don't slide or sink.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dw1_mgru_hits import mesh_of, world  # noqa: E402
from dw1_roof_anims import Rig, axis_rot  # noqa: E402
from dw1_warg_anims import hermite  # noqa: E402

X = (1.0, 0.0, 0.0)
TICKS = 49
TORSO, HIPS, NECK, HEAD, JAW = 1, 11, 2, 23, 3
TAIL = (12, 13, 14)
FRONT = ((5, 6, 7), (8, 9, 10))       # shoulder, elbow, paw (+x left, -x right)
HIND = ((16, 17, 18), (20, 21, 22))   # knee, hock, foot (the thighs 15 / 19 ride on the hips)


def k(keys, t):
    return hermite(keys, t)


# keys (tick, value); tick = frame - 1. Angles in degrees (+ turns the front / nose down), offsets in units (y down,
# the stance faces -z: - is toward the target)
# his sabre fangs and mane reach almost to the floor in the stance, so the head never goes lower than there: the
# crouch is in the hind quarters, the chest drops a little, and the thrust is a lunge with the neck stretched out
CROUCH = [(0, 0), (3, 2), (8, 8), (13, 4), (16, 0), (19, 6), (22, 11), (24, 12), (39, 10), (43, 4), (46, 1), (48, 0)]
HIP_Y = [(0, 0), (3, 4), (8, 26), (13, 18), (16, 10), (19, 17), (22, 23), (24, 24), (39, 22), (43, 8), (46, 2), (48, 0)]
SHIFT = [(0, 0), (8, 8), (15, 28), (16, 28), (19, -18), (20, -34), (22, -50), (24, -54), (39, -40), (41, -26),
         (43, 6), (46, 3), (48, 0)]
HIP_SHIFT = 0.35
CHEST = [(0, 0), (8, -2), (15, -14), (16, -15), (19, -5), (21, 2), (23, 4), (39, 3), (42, -5), (45, -2), (48, 0)]
NECK_K = [(0, 0), (8, -4), (15, -16), (16, -18), (19, -10), (21, -5), (23, -5), (39, -6), (42, -11), (45, -3),
          (48, 0)]
HEAD_K = [(0, 0), (8, -2), (15, -22), (16, -24), (19, -15), (21, -10), (23, -9), (39, -8), (42, -13), (45, -4),
          (48, 0)]
# the neck stretched toward the target (units along -z; up a third of that), pulled back for the inhale
NECK_EXT = [(0, 0), (8, 0), (15, 8), (16, 10), (19, -14), (20, -24), (22, -36), (24, -40), (39, -32), (42, -10),
            (45, 0), (48, 0)]
JAW_K = [(0, 0), (9, 0), (14, 12), (16, 16), (18, 24), (20, 42), (22, 44), (39, 40), (41, 30), (43, 10), (45, 0),
         (48, 0)]
TAIL_K = [(0, 0), (8, -6), (15, -20), (17, -22), (21, 12), (24, 8), (39, 6), (43, -6), (48, 0)]
# the shake of the blast: degrees on chest / neck / head, a 4-tick wobble, on between these ticks
SHAKE = (1.2, 1.5, 2.0, 4.0, 22, 39)
# the brace: per fore paw (offset x, z; lift; out keys (tick from, tick to), back keys)
BRACE = [((14.0, -24.0), 18.0, (3, 8), (42, 47)),     # left paw (leads in the stance)
         ((-14.0, -60.0), 22.0, (5, 10), (43, 48))]   # right paw (170 behind it in the stance)
# the encoder's precision (dw1_anim.TOL x 6: SABR.json tech_tolerance_factor, his other techs' step)
TOL = {"rot": 36.0, "loc": 6.0}


def step(t, out, back):
    """(share of the step done, lift share) of a paw stepping out over `out` ticks and back over `back`."""
    def half(a, b, x):
        u = min(1.0, max(0.0, (x - a) / (b - a)))
        return u * u * (3 - 2 * u), math.sin(math.pi * u) if 0 < u < 1 else 0.0
    if t <= back[0]:
        return half(*out, t)
    s, lift = half(*back, t)
    return 1.0 - s, lift


def shift_tree(r, b, d):
    for x in r.subtree(b):
        r.T[x] = r.T[x] + np.asarray(d, float)


def turn_tree(r, b, deg, axis=X):
    r.rotate(b, axis_rot(axis, deg))


def plant(r, base, chain, target):
    """IK the chain's end onto the target (the bend kept on its side), the end bone turned back as in the stance."""
    a, b, c = chain
    line = r.T[c] - r.T[a]
    bend = (r.T[b] - r.T[a]) - np.dot(r.T[b] - r.T[a], line) / np.dot(line, line) * line
    r.ik(a, b, c, target, bend)
    r.rotate(c, base.R[c] @ r.R[c].T)


def pose(base, t):
    r = base.copy()
    sh = math.sin(2 * math.pi * t / SHAKE[3]) if SHAKE[4] <= t <= SHAKE[5] else 0.0
    crouch, shift = k(CROUCH, t), k(SHIFT, t)
    shift_tree(r, HIPS, (0.0, k(HIP_Y, t), HIP_SHIFT * shift))
    shift_tree(r, TORSO, (0.0, crouch, shift))
    turn_tree(r, TORSO, k(CHEST, t) + SHAKE[0] * sh)
    ext = k(NECK_EXT, t)
    shift_tree(r, NECK, (0.0, ext / 3.0 if ext < 0 else 0.0, ext))
    turn_tree(r, NECK, k(NECK_K, t) + SHAKE[1] * sh)
    turn_tree(r, HEAD, k(HEAD_K, t) - SHAKE[2] * sh)
    r.rotate(JAW, axis_rot(r.R[JAW][:, 0], k(JAW_K, t)))
    for i, b in enumerate(TAIL):
        turn_tree(r, b, k(TAIL_K, t) * (0.6 if i else 1.0))
    for chain, ((dx, dz), lift, out, back) in zip(FRONT, BRACE):
        s, up = step(t, out, back)
        plant(r, base, chain, base.T[chain[2]] + np.array([dx * s, -lift * up, dz * s]))
    for chain in HIND:
        plant(r, base, chain, base.T[chain[2]])
    return r


def main():
    a = sys.argv[1:]
    if len(a) != 2:
        sys.exit("usage: sabr_howling.py <built species dir: work/out/species/SABR> <out dir>")
    base = Rig(a[0], slot=0x21, tick=0)
    if base.stem != "SABR":
        sys.exit(f"{base.stem}: made for SaberLeomon's bones")
    verts = mesh_of(base)
    rigs = [pose(base, t) for t in range(TICKS)]
    frames = [r.frame() for r in rigs]
    lows = [world(r, verts)[:, 1].max() for r in rigs]
    slip = max(np.linalg.norm(r.T[c[2]] - base.T[c[2]]) for r in rigs[:3] + rigs[-2:] for c in FRONT + HIND)
    end = max(abs(x - y) for f, g in zip(frames[-1], base.frame()) for x, y in zip(f, g))
    doc = {"_comment": ("SaberLeomon's Howling Blaster (slot 0x3A, tech 64; sabr_howling.py): wind-up crouch and "
                        "brace, inhale (chest and head drawn back), the thrust onto the target with the jaw wide on "
                        "frame 21 (the effect's breath streams from its tick 21 to 41), the blast held with a shake, "
                        "a recoil, then the battle stance. For dw1_new_species.py --slot-frames: per tick, per bone "
                        "1..n-1 [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; offset from the parent bone). "
                        "No root track: the template slot's own (Garurumon's 0x39: still); its sound cues on frames 3 "
                        "and 21 (same length)."),
           "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": False,
           "tol": TOL, "frames": [[[round(v, 1) for v in b] for b in f] for f in frames]}
    doc["_comment"] += (" tol: the encoder's precision for this file, his build's tech step (x6 the base): about "
                        "2.2 KB, a splice and a full rebuild encode it alike (his MMD budget is tight).")
    keys_ = ("_comment", "stem", "bone_count", "skeleton", "loop", "tol")
    lines = ['{', *(f' {json.dumps(x)}: {json.dumps(doc[x])},' for x in keys_),
             ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]),
             ' ]', '}']
    out = Path(a[1]) / "sabr_howling_blaster.frames.json"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{out}: {TICKS} ticks; deepest point {max(lows):.0f} (y down; the stance {lows[0]:.0f}) on tick "
          f"{int(np.argmax(lows))}; paws off their spots at the ends {slip:.1f}; last frame vs the stance {end:.1f}")


if __name__ == "__main__":
    main()
