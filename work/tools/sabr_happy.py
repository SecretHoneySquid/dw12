# SaberLeomon's happy emote (slot 0x05), made on his own skeleton (agent AH, 2026-11-25). The user, playing g11_play
# (11-24 build), with a screenshot of him by the Tamer fishing at Dragon Eye Lake: "do you see how high saberleomon is
# in the air". Notes: work/out/sabr_float_20261125/notes_ah.md.
#   py -3.11 -P -E work/tools/sabr_happy.py make  [--species-dir DIR] [--source-dir DIR] [--out-dir DIR]
#   py -3.11 -P -E work/tools/sabr_happy.py check [--species-dir DIR] [--source-dir DIR] [--out-dir DIR]
# make writes work/species/sabr_happy_wag.frames.json (dw1_new_species.py --slot-frames format; species.json SABR
# "slot_frames" 0x05). A re-run reproduces it byte for byte: it depends only on his battle stance (0x21 tick 0) and
# mesh in --species-dir (default work/out/species/SABR) and on slot 0x05 as built before (--source-dir, default the
# backup work/out/backup_20261125_fishfloat/SABR: its root records (none: he stays on his spot), its two sound cues
# (frames 10 / 14) and the mouth pass ("happy": the jaw opens), which must stay).
# check puts the file through the builder's encoder and mouth pass over that slot (as species_slot_splice.py and a
# rebuild do), plays it as the game does (dw1_anim.play, a tick a frame) and prints, before and after, per tick: the
# four paws' soles over the floor, the trunk's, the mane's lowest point and the lowest part, and the size.
#
# What was wrong [V]: 0x05 was DW2's clip retargeted ("special" mapping, SABR.json retarget_choice) and the build's
# floor pass lifted it 49 so its lowest point, the mane, met the floor. Ticks 10-31: the left fore paw on the floor,
# the right fore paw 31-53 up, the hind paws 15-66 up (hips 133-154 over the floor, 98 standing); ticks 32-46 all four
# paws up (fore 1-18 / 58-81, hind 58-86): his body rested on the mane, nose to the floor, rump and paws in the air.
# The field plays 0x05 whenever he idles happy (partner.c: no condition, happiness >= 31): in game by the Tamer
# fishing his hind paws hung 38 to over 80 over the floor on ticks 30-46, the mane on it (log_drawn,
# work/native/game/test_hooks_game.c): the user's screenshot.
# Garurumon's own 0x05 (the template) keeps his hind paws on the floor every tick and all four from tick 12 (the fore
# paws up to 68 on ticks 6-11), tail up and wagging: in game four paws -1..-6 every logged tick of 14-50.
#
# Now: a happy tail-wag on four planted paws, Garurumon's length (51 ticks) and cues. He dips into a little play bow
# (chest down 26, nose up, rump up), bounces twice on his fore paws (both lift 18 / 16 and land on the cues, ticks
# 9 / 13), holds the bow wagging his raised tail (three wags, the hips swaying with it), tilts his head side to side
# with the jaw open (the mouth pass), pats the floor once with each fore paw (lifted 24, set down on its spot), shakes
# his mane and rises back into the stance (from tick 46; the last tick the stance itself). The hind paws never leave their
# stance spots; the fore paws only for the bounces and pats; the mane never lower than standing.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_mmd as M  # noqa: E402
import sabr_run_hit as H  # noqa: E402
from dw1_roof_anims import axis_rot  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SPECIES = ROOT / "work/out/species/SABR"
SOURCE = ROOT / "work/out/backup_20261125_fishfloat/SABR"
OUT = ROOT / "work/species"
NAME = "sabr_happy_wag.frames.json"
SLOT = 0x05
X, Y, Z = H.X, H.Y, H.Z
TORSO, HIPS, NECK, HEAD, TAIL = H.TORSO, H.HIPS, H.NECK, H.HEAD, H.TAIL
LEN = 51
TOL = {"rot": 24.0, "loc": 3.0}
hk = H.hk

# Keys (tick, value). y down, he faces -z. Degrees: + pitch nose up, + yaw to his right, + roll leaning right.
BOW = [(0, 0), (3, 0.55), (6, 1), (38, 1), (42, 0.7), (45, 0.15), (46, 0)]   # share of the bow
CHEST_DOWN, CHEST_PITCH, HIPS_PITCH = 26.0, -5.0, -3.0     # at the full bow: chest lowered, nose down, rump up
HOP = [(7, 0), (8.5, 16), (9.5, 18), (10.5, 8), (11.5, 0), (12.3, 0), (13, 14), (13.8, 16), (14.8, 6), (15.8, 0)]
PAT_L = [(17, 0), (19, 18), (20.5, 24), (22, 10), (23, 0)]   # left fore paw lifted (up, and 0.4 of it ahead)
PAT_R = [(26, 0), (28, 18), (29.5, 24), (31, 10), (32, 0)]
NECK_UP = [(0, 0), (4, 10), (8, 16), (38, 16), (43, 4), (46, 0)]   # neck + head nose up (looking up at the Tamer)
NOD = [(7, 0), (9, -8), (11, 0), (13, -7), (15, 0)]                # the head dips on each landing
TILT = [(15, 0), (19, 12), (24, -12), (29, 12), (34, -10), (37, 0)]   # head roll, side to side
SHAKE = (37.0, 44.0, 9.0, 2.5)                                      # mane shake: from, to, degrees, period (ticks)
TAIL_UP = [(0, 0), (5, 30), (38, 30), (43, 10), (46, 0)]            # the tail raised (degrees)
WAG = [(0, 0), (5, 1), (37, 1), (42, 0)]                            # share of the wag
WAG_AMP, WAG_P = (14.0, 18.0, 20.0), 10.0                           # per tail bone (degrees); period (ticks)
HIPS_SWAY = 4.0                                                     # hips yaw with the wag (degrees)
COMP_ROUNDS = 6


def tail_axis(r, i):
    b = TAIL[i]
    kid = TAIL[i + 1] if i + 1 < len(TAIL) else None
    d = (r.T[kid] - r.T[b]) if kid is not None else r.R[b] @ r.tip(b)
    ax = np.cross(d / np.linalg.norm(d), X)
    return ax / np.linalg.norm(ax)


def wag_at(t, lag=0.0):
    return hk(WAG, t) * math.sin(2 * math.pi * (t - 5.0 - lag) / WAG_P)


def happy_frames(body, comp=None):
    comp = comp or {}
    st, V = body.stance, body.verts
    fore = [c for _, c in H.FORE]                # (shoulder, elbow, paw)
    hind = [c[1:] for _, c in H.HIND]           # (knee, hock, ankle)
    rigs = []
    for t in range(LEN):
        r = st.copy()
        bow = hk(BOW, t)
        hop = hk(HOP, t)
        # trunk: the chest down (less while it bounces up) and nose down about its joint; the rump up; the hips sway
        r.rotate(TORSO, axis_rot(X, -CHEST_PITCH * bow))
        for x in r.subtree(TORSO):
            r.T[x] = r.T[x] + np.array([0.0, CHEST_DOWN * bow - hop, 0.0])
        r.rotate(HIPS, axis_rot(Y, HIPS_SWAY * wag_at(t, 1.5)) @ axis_rot(X, -HIPS_PITCH * bow))
        # head: up toward the Tamer, a nod on each landing, tilts, a mane shake
        a, b_, d, per = SHAKE
        shake = d * math.sin(2 * math.pi * (t - a) / per) * math.sin(math.pi * (t - a) / (b_ - a)) if a <= t <= b_ else 0.0
        up = hk(NECK_UP, t) + hk(NOD, t) - CHEST_PITCH * bow
        tilt = hk(TILT, t)
        for bone, share in ((NECK, 0.4), (HEAD, 0.6)):
            r.rotate(bone, axis_rot(Y, share * shake) @ axis_rot(Z, -share * tilt) @ axis_rot(X, -share * up))
        # tail: raised, wagging side to side (each bone a little later)
        for i, bone in enumerate(TAIL):
            r.rotate(bone, axis_rot(tail_axis(r, i), WAG_AMP[i] * wag_at(t, 1.2 * i))
                     @ axis_rot(X, hk(TAIL_UP, t) * (1.0 if i == 0 else 0.25)))
        # legs: hind paws on their stance spots; fore paws there too, lifted for the bounces and the pats
        for chain in fore:
            sa, el, paw = chain
            lift = hop + hk(PAT_L if paw == 7 else PAT_R, t)
            tgt = st.T[paw] + np.array([0.0, -lift, -0.4 * hk(PAT_L if paw == 7 else PAT_R, t)])
            tgt = tgt - np.array([0.0, comp.get((t, paw), 0.0), 0.0])
            if bow > 1e-6 or lift > 1e-6 or (t, paw) in comp:   # (else the stance's own leg: no IK error at the ends)
                r.ik(sa, el, paw, tgt, st.T[el] - (st.T[sa] + st.T[paw]) / 2)
                r.rotate(paw, st.R[paw] @ r.R[paw].T)
        for kn, ho, an in hind:
            tgt = st.T[an] - np.array([0.0, comp.get((t, an), 0.0), 0.0])
            if bow > 1e-6 or abs(wag_at(t, 1.5)) > 1e-6 or (t, an) in comp:
                r.ik(kn, ho, an, tgt, st.T[ho] - (st.T[kn] + st.T[an]) / 2)
                r.rotate(an, st.R[an] @ r.R[an].T)
        # the mane no lower than standing: the neck lifts the head (nose up, 1 degree at a time)
        k = 0
        while H.low_of(r, V, r.subtree(NECK)) + comp.get((t, NECK), 0.0) > body.head_stance and k < 30:
            r.rotate(NECK, axis_rot(X, -1.0))
            k += 1
        rigs.append(r)
    return rigs


def write(path, body, rigs, comment):
    st = body.stance
    frames = [r.frame() for r in rigs]
    stance = [list(v) for v in st.values]
    frames[0] = [list(v) for v in stance]
    for t in range(1, len(frames)):   # angles continuous tick to tick
        for i in range(len(frames[t])):
            for c in range(3):
                p, v = frames[t - 1][i][c], frames[t][i][c]
                frames[t][i][c] = v + round((p - v) / 4096.0) * 4096.0
    for t in range(len(frames) - 1, len(frames)):   # the last tick: the stance's own values (the idle follows)
        for i in range(len(frames[t])):
            for c in range(6):
                frames[t][i][c] = stance[i][c] + (round((frames[t][i][c] - stance[i][c]) / 4096.0) * 4096.0
                                                  if c < 3 else 0.0)
    doc = {"_comment": comment, "stem": st.stem, "bone_count": st.n, "skeleton": [list(x) for x in st.skel],
           "loop": False, "tol": TOL}
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc),
             ' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) + 0.0 for v in x] for x in f],
                                                           separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


COMMENT = ("SaberLeomon's happy emote (slot 0x05, 51 ticks = Garurumon's; sabr_happy.py, agent AH 2026-11-25; the "
           "user, with a screenshot by the Tamer fishing: 'do you see how high saberleomon is in the air'): a tail-wag "
           "on four planted paws: a little play bow (chest down, rump up, nose up at the Tamer), two bounces on the "
           "fore paws on the cues (ticks 9 / 13), three wags of the raised tail with the hips swaying, head tilts with "
           "the jaw open, a pat of each fore paw, a mane shake, back into the stance. As built (DW2's clip lifted 49 by "
           "the floor pass) he rested on his mane with the hind paws up to 86 in the air.")


def make(body, out, source):
    path = Path(out) / NAME
    V, st = body.verts, body.stance
    floors = {b: max(0.0, float((V[b] @ st.R[b].T + st.T[b])[:, 1].max())) + 0.5 for b in H.PAWS}
    floors[NECK] = max(0.0, body.head_stance) + 0.5
    rigs, comp = happy_frames(body), {}
    for rnd in range(COMP_ROUNDS + 1):   # the encoder's error: a paw / the mane deeper than standing: target raised
        write(path, body, rigs, COMMENT)
        blob, _ = H.encoded(path, SLOT, source)
        worst = 0.0
        for t, (r, root) in enumerate(H.played(body, blob)):
            for c in list(H.PAWS) + [NECK]:
                ex = H.low_of(r, V, r.subtree(c) if c == NECK else [c]) + root[1] - floors[c]
                if ex > 0.0:
                    comp[(t, c)] = comp.get((t, c), 0.0) + ex + 0.5
                    worst = max(worst, ex)
        if worst <= 0.0 or rnd == COMP_ROUNDS:
            break
        rigs = happy_frames(body, comp)
    print(f"{path.name}: slot 0x05, {LEN} frames; {rnd} encoder-error rounds, still under by up to {worst:.1f}; "
          f"{len(blob)} B")
    return path


NAMES = {1: "chest", 11: "hips", 23: "head/mane", 2: "neck", 3: "jaw", 12: "tail", 13: "tail", 14: "tail tuft",
         5: "L shoulder", 6: "L forearm", 7: "L fore paw", 8: "R shoulder", 9: "R forearm", 10: "R fore paw",
         15: "L haunch", 16: "L thigh", 17: "L shin", 18: "L hind paw", 19: "R haunch", 20: "R thigh", 21: "R shin",
         22: "R hind paw"}


def table(body, blob, tag):
    V = body.verts
    seq = H.played(body, blob)
    print(f"== {tag}: {len(seq)} ticks, {len(blob)} B")
    print("   tick | paws' soles over the floor: L fore, R fore, L hind, R hind | chest, hips | mane | lowest (part)")
    rows = []
    for t, (r, root) in enumerate(seq):
        low = {b: -(float((V[b] @ r.R[b].T + r.T[b])[:, 1].max()) + root[1]) for b in range(1, r.n) if V[b] is not None}
        mane = -(H.low_of(r, V, r.subtree(NECK)) + root[1])
        lb = min(low, key=low.get)
        paws = [low[b] for b in H.PAWS]
        rows.append((paws, low[lb]))
        print(f"   t{t:2d} | {paws[0]:5.0f} {paws[1]:5.0f} {paws[2]:5.0f} {paws[3]:5.0f} | {low[1]:4.0f} {low[11]:4.0f} | "
              f"{mane:5.1f} | {low[lb]:5.1f} ({NAMES.get(lb, lb)})")
    hind_up = max(max(p[2], p[3]) for p, _ in rows)
    all_up = [t for t, (p, _) in enumerate(rows) if min(p) > 20]
    print(f"   hind paws up to {hind_up:.0f}; ticks with all four paws 20+ up: {len(all_up)}; lowest point "
          f"{min(lo for _, lo in rows):.1f}..{max(lo for _, lo in rows):.1f} over the floor")


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("make", "check"):
        sys.exit(__doc__ or "usage: sabr_happy.py make|check [--species-dir DIR] [--source-dir DIR] [--out-dir DIR]")
    opt = lambda k, d: Path(a[a.index(k) + 1]) if k in a else d   # noqa: E731
    species, source, out = opt("--species-dir", SPECIES), opt("--source-dir", SOURCE), opt("--out-dir", OUT)
    body = H.Body(species)
    if a[0] == "make":
        make(body, out, source)
        return
    mmd = M.Mmd.parse((source / "SABR.MMD").read_bytes())
    table(body, mmd.anim.anims[mmd.anim.table[SLOT]], f"0x05 as built before ({source})")
    blob, _ = H.encoded(out / NAME, SLOT, source)
    table(body, blob, f"0x05 {NAME} (encoded as the builder does)")


if __name__ == "__main__":
    main()
