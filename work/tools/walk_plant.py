# Walk loops whose feet glide: the legs given a clean footfall schedule on the built body (agent Z, 2026-11-22; the user:
# "fix please" to the leftovers list; PLAN: "MetalGarurumon's and Magnadramon's feet glide").
#   py -3.11 -P -E work/tools/walk_plant.py STEM [--species-dir DIR] [--out DIR]
# writes work/species/<stem>_<name>.frames.json per GAITS slot for dw1_new_species.py --slot-frames (species.json
# "slot_frames"; the same file for the slots that share the walk: 0x02 / 0x23 and 0x04 / 0x24).
# Measured on the 11-20 20:03 MetalGarurumon (each paw's lowest vertex followed through its spells near the floor,
# root and pose; work/out/leftovers_20261122/notes_z.md): the builder's walks (Garurumon's retargeted, round 2's floor
# pass on his paws) still glide: the paws slide 43 (walk), 23 (slow walk) and 80 (run) units a tick on average while
# on the floor (Garurumon's own 3-15). Two paws plant, the other two scrub (the left hind one +20, +16, -12, -13 a tick
# in its stance while the body moves 15), and the hind paws tap down twice a loop and dash forward 250 units in two
# ticks a few units off the floor. Holding each paw where it touched the floor (an earlier try) left those dashes.
# Magnadramon is left alone: he hovers 64-121 units above the floor on every walk tick, nothing of his touches it.
# How: the built loop is kept bone for bone except the four legs. Each paw gets a step a loop: it touches down on its
# tick (the template's footstep sounds, re-timed by the builder, fall on them), stays on its spot on the floor for
# `duty` of the loop (its spot: under its idle place at the stance's middle tick, moved along z where the sweep
# would overreach the leg (REACH), the root's travel taken out), then swings forward to the next spot in an arc `lift`
# high (higher where the paw would touch the floor), eased; its turn is the idle's while down (flat on the floor) and
# turns AIR_TURN of the way toward the built one in the air. Each leg is re-aimed by two-bone IK (hip -> knee -> ankle, the knee to
# the side it has as built). Root track, length and sound cues are the build's; the loop closes on its first frame.
# Source: the build the builder made (work/out/backup_species_20261122_leftovers/MGRU, the 11-20 20:03 MGRU): a live
# dir that already has these files in its walks would be redone from them.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
from dw1_mgru_hits import mesh_of  # noqa: E402
from dw1_roof_anims import Rig  # noqa: E402
from hit_falls import slerp_rot  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
# MetalGarurumon: legs (hip, knee, paw) fore +x 6-7-8, fore -x 10-11-12, hind +x 16-17-18, hind -x 19-20-21. Walks:
# a lateral-sequence walk (left hind, left fore, right hind, right fore) on the template's footstep ticks (frames 4 / 7
# / 11 / 15 of the walk -> ticks 3 / 6 / 10 / 14; the slow walk's 3 / 8 / 11 / 15); the run a gallop, the hind paws
# together then the fore paws (frames 6 / 7 / 11 / 13). down: per leg the touch-down tick, in the legs' order.
GAITS = {"MGRU": dict(
    legs=[(6, 7, 8), (10, 11, 12), (16, 17, 18), (19, 20, 21)],
    src="work/out/backup_species_20261122_leftovers",
    slots={0x02: dict(name="walk_gait", down=[14, 6, 10, 3], duty=0.68, lift=38.0),
           0x03: dict(name="slow_walk_gait", down=[14, 7, 10, 2], duty=0.66, lift=28.0),
           0x04: dict(name="run_gait", down=[12, 10, 5, 6], duty=0.25, lift=60.0)})}
REACH = 0.96    # a planted paw's sweep is centred so that both its ends stay within this share of the leg's length
AIR_TURN = 0.35  # how far a paw in the air turns from flat toward the built walk's turn (more hung it into the floor)


def posed(base, vals):
    r = base.copy()
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                          for v in vals[1:]]
    mats = M.world_matrices(base.skel, pose)
    r.R = [np.array(m, float) for m, _ in mats]
    r.T = [np.array(t, float) for _, t in mats]
    return r


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def regait(stem, slot, species_dir, out_dir):
    cfg = GAITS[stem]
    g = cfg["slots"][slot]
    d = Path(species_dir) / stem
    base = Rig(d, slot=0x21, tick=0)
    idle = Rig(d, slot=0x00, tick=0)
    verts = mesh_of(base)
    blob = base.mmd.anim.anims[base.mmd.anim.table[slot]]
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, base.n, ticks=fc, keep_root=True)
    if any(abs(x - 4096) > 1 for fr in sim for v in fr[1:] for x in v[0:3]) or any(abs(x) > 0.5 for fr in sim
                                                                               for x in fr[0][3:6]):
        sys.exit(f"{stem} {slot:#04x}: bone scale or a turning root (not handled)")
    P = fc - 1                                   # the loop's period: frame fc is frame 1 again
    root = np.array([fr[0][6:9] for fr in sim], float)
    D = root[P] - root[0]                        # the travel a loop

    def root_at(x):   # the root at a (fractional, unwrapped) tick
        k = math.floor(x / P)
        u = x - k * P
        i = min(int(u), P - 1)
        return root[i] + (root[i + 1] - root[i]) * (u - i) + D * k
    rigs = [posed(base, fr) for fr in sim[:P]]
    orig = [r.copy() for r in rigs]
    ds = g["duty"] * P   # ticks on the floor a loop
    report = []
    for (a, b, c), td in zip(cfg["legs"], g["down"]):
        home = idle.T[c].copy()      # the paw's idle place (root frame) and turn
        R0 = idle.R[c].copy()
        miss, lows = 0.0, []
        sub = [x for x in base.subtree(c) if verts[x] is not None]
        floor = max(float((verts[x] @ idle.R[x].T + idle.T[x])[:, 1].max()) for x in sub) + 0.5   # its idle depth
        # the sweep under the hip: the paw is down while the body moves duty x the loop's travel; centred (along z)
        # so that the far ends stay within REACH of the leg's length at the walk's highest hip (the idle's hind paws
        # stand 100 behind the hips with the legs nearly straight: a sweep about them overreached by 35-43)
        sweep = float(np.hypot(D[0], D[2])) * g["duty"]
        l12 = REACH * (np.linalg.norm(idle.T[b] - idle.T[a]) + np.linalg.norm(idle.T[c] - idle.T[b]))
        hip_y = min(r.T[a][1] for r in orig)
        hmax = math.sqrt(max(1.0, l12 ** 2 - (home[1] - hip_y) ** 2))
        off = home[2] - idle.T[a][2]
        lim = max(0.0, hmax - sweep / 2)
        home[2] = idle.T[a][2] + max(-lim, min(lim, off))
        for t in range(P):
            u = (t - td) % P
            k = math.floor((t - td) / P)          # the step (counted from the one that touches down on td)
            if u < ds:   # down: on its spot (under the idle place at the stance's middle tick)
                w = home + (root_at(td + k * P + ds / 2) - root_at(t))
                w[1] = home[1]
                Rp = R0
            else:        # in the air: from this step's spot to the next one's, in an arc
                s = (u - ds) / (P - ds)
                w0 = home + (root_at(td + k * P + ds / 2) - root_at(t))
                w1 = home + (root_at(td + (k + 1) * P + ds / 2) - root_at(t))
                w = w0 + (w1 - w0) * ease(s)
                w[1] = home[1] - g["lift"] * math.sin(math.pi * s)
                Rp = slerp_rot(R0, orig[t].R[c], AIR_TURN * math.sin(math.pi * s))
            r = rigs[t]
            pole = orig[t].T[b] - (orig[t].T[a] + orig[t].T[c]) / 2
            for _ in range(3):   # a paw in the air that would still touch the floor: its arc raised
                r.ik(a, b, c, w, pole)
                r.rotate(c, Rp @ r.R[c].T)
                low = max(float((verts[x] @ r.R[x].T + r.T[x])[:, 1].max()) for x in sub)
                if u < ds or low <= floor - 4.0:
                    break
                w = w - np.array([0.0, low - floor + 6.0, 0.0])
            miss = max(miss, float(np.linalg.norm(r.T[c] - w)))
            lows.append(max(float((verts[x] @ r.R[x].T + r.T[x])[:, 1].max()) for x in sub) - floor + 0.5)
        report.append(f"paw {c}: down t{td}-{(td + math.ceil(ds) - 1) % P}, out of reach by up to {miss:.1f}, "
                      f"deepest {max(lows):+.1f} beyond its idle depth")
    frames = [r.frame() for r in rigs] + [rigs[0].frame()]
    for t in range(1, len(frames)):   # angles continuous tick to tick
        for i in range(len(frames[t])):
            for ch in range(3):
                p, v = frames[t - 1][i][ch], frames[t][i][ch]
                frames[t][i][ch] = v + round((p - v) / 4096.0) * 4096.0
    for i in range(len(frames[-1])):   # the loop closes on the first frame's own values
        for ch in range(6):
            frames[-1][i][ch] = frames[0][i][ch] + (round((frames[-1][i][ch] - frames[0][i][ch]) / 4096.0) * 4096.0
                                                     if ch < 3 else 0.0)
    rt = [[float(x) for x in fr[0][3:9]] for fr in sim]
    note = (f"{stem} slot {slot:#04x}: the built loop ({fc} frames, {P} ticks, {float(np.hypot(D[0], D[2])):.0f} units a "
            f"loop) with its legs re-stepped (walk_plant.py, agent Z 2026-11-22): each paw down {g['duty']:.0%} of the "
            f"loop on its spot from its footstep tick, then an arc {g['lift']:.0f} high to the next spot; "
            + "; ".join(report) + ". Root track and sound cues as built.")
    doc = {"_comment": note, "stem": stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": True}
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc),
             ' "root": [' + ",".join(json.dumps([round(v, 1) + 0.0 for v in x], separators=(",", ":")) for x in rt) + '],',
             ' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) + 0.0 for v in x] for x in f],
                                                           separators=(",", ":")) for f in frames), ' ]', '}']
    path = Path(out_dir) / f"{stem.lower()}_{g['name']}.frames.json"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{path}: {fc} frames; " + "; ".join(report))
    return path


def main():
    a = sys.argv[1:]
    sd = out = None
    if "--species-dir" in a:
        i = a.index("--species-dir")
        sd = Path(a[i + 1])
        del a[i:i + 2]
    if "--out" in a:
        i = a.index("--out")
        out = Path(a[i + 1])
        del a[i:i + 2]
    if len(a) != 1 or a[0].upper() not in GAITS:
        sys.exit(f"usage: walk_plant.py STEM [--species-dir DIR] [--out DIR]   (STEM: {', '.join(GAITS)})")
    stem = a[0].upper()
    cfg = GAITS[stem]
    for slot in cfg["slots"]:
        regait(stem, slot, sd or ROOT / cfg["src"], out or ROOT / "work/species")


if __name__ == "__main__":
    main()
