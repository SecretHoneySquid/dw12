# SaberLeomon's technique slots on their hits (agent AE, 2026-11-23). The user, playing g11_play (disc 11-22 18:45):
# "saberleomons attack animation is a bit weird and doesnt match hit".
#   py -3.11 -P -E work/tools/sabr_attack.py make  [--species-dir DIR] [--source-dir DIR] [--out-dir DIR]
#   py -3.11 -P -E work/tools/sabr_attack.py check [--species-dir DIR] [--source-dir DIR] [--out-dir DIR]
# make writes the frames files (dw1_new_species.py --slot-frames format; species.json SABR "slot_frames"); a re-run
# reproduces them byte for byte (they depend only on the 0x21 stance of --species-dir and the slots of --source-dir):
# - work/species/sabr_megaton_punch.frames.json (slot 0x2E, tech 0x2E Megaton Punch, melee): a pounce, posed on the
#   build's skeleton from its battle stance (0x21 tick 0 of --species-dir, default work/out/species/SABR); no root of
#   its own, so it moves on Garurumon's Megaton Punch root (85 units on ticks 4-7, 40 more on 10-11, 139 by 16).
# - work/species/sabr_retime_0xNN.frames.json (the cast slots in RETIME): the slot as built 11-19 (decoded from
#   --source-dir, default the backup work/out/backup_species_20261123_sabr/SABR, which must stay) played on a new clock,
#   so its strike lands where the tech's effect fires; the look is kept. sabr_retime_0x30 is also slot 0x39's (SHARED).
# check puts each file through the builder's encoder and mouth pass over the slot as built before (as a rebuild and
# species_slot_splice.py do), plays it as the game would and prints, before and after: the size, the length, the
# fastest tick, the deepest point and the largest one-tick turn, with the per-tick speed, depth and left fore paw.
#
# Why [V, agent AE's hidden g11_test runs, DW1_HIT_LOG, SaberLeomon the partner in a Mega Cup, one slot equipped per
# fight; ticks of 3 VBlanks after the slot starts]: SABR is DW2-based; each tech slot plays one of three DW2 cast clips
# (50 / 60 / 70) resampled evenly onto Garurumon's length for that tech, so its fastest moment fell at a fixed share of
# the length (clip 50 and 70 about 0.7, clip 60 about 0.37), not where the effect fires or lands:
# - Megaton Punch hits on tick 10 (16 of 16 uses); the slot's motion (clip 50 over 31 ticks) peaks on ticks 21-23: a
#   head sway 12 ticks after the damage. Howling Crusher hits on tick 13; its slot is War Cry's (clip 70 over 55 ticks,
#   the twin rule), peak on tick 38. Garurumon's own Megaton Punch rears up and lunges, the head on the target on tick
#   10-11.
# - The casts: see RETIME (Garurumon's own animation of the same tech is the one the effect was made for).
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
from dw1_mgru_hits import mesh_of, world  # noqa: E402
from dw1_roof_anims import Rig, axis_rot  # noqa: E402
from dw1_warg_anims import hermite  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SPECIES = ROOT / "work/out/species/SABR"
SOURCE = ROOT / "work/out/backup_species_20261123_sabr/SABR"
OUT = ROOT / "work/species"
FIRST_TECH = 0x2E
X = (1.0, 0.0, 0.0)
TORSO, HIPS, NECK, HEAD, JAW = 1, 11, 2, 23, 3
TAIL = (12, 13, 14)
FRONT = ((5, 6, 7), (8, 9, 10))       # shoulder, elbow, paw (+x left, -x right); the left paw leads in the stance
HIND = ((16, 17, 18), (20, 21, 22))   # knee, hock, foot (the thighs 15 / 19 ride on the hips)
# the encoder's precision for these files: his build's tech step (dw1_anim.TOL x 6, SABR.json tech_tolerance_factor),
# the other tech slots' and Howling Blaster's (sabr_howling.py); his MMD budget is tight
TOL = {"rot": 36.0, "loc": 6.0}


def k(keys, t):
    return hermite(keys, t)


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


def smooth01(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


# ----------------------------------------------------------------------------------------------- the pounce (melee)
# Keys (tick, value) relative to the contact tick C (the tech's measured first hit): the wind-up from C-10, the paws
# and the open jaw on the target on C, held pressing until C+4, the recovery, the battle stance from C+17.
# y down (+ is down), the stance faces -z (- is toward the target), angles in degrees (+ turns the nose down).
# His sabre fangs and mane reach the floor in the stance, so the head never goes lower than there: the strike is the
# chest dropping out of a rear-up, the neck thrust out toward the target and both fore paws slammed down in front.
P_CHEST = [(-10, 0), (-8, 3), (-6, -6), (-4, -24), (-2, -28), (-1, -8), (0, 9), (2, 8), (4, 5), (8, 1), (12, 0)]
P_CHEST_Y = [(-10, 0), (-8, 12), (-6, 0), (-4, -55), (-2, -70), (-1, -22), (0, 12), (2, 10), (4, 6), (8, 2), (12, 0)]
P_CHEST_Z = [(-10, 0), (-8, 10), (-6, 0), (-4, -10), (-2, -15), (-1, -32), (0, -45), (2, -42), (4, -35), (8, -10),
             (12, 0)]
P_HIP_Y = [(-10, 0), (-8, 18), (-6, 8), (-4, -8), (-2, -4), (0, 10), (2, 8), (6, 3), (10, 0)]
P_NECK = [(-10, 0), (-8, 4), (-4, -10), (-2, -14), (-1, -2), (0, 10), (2, 8), (4, 5), (8, 1), (12, 0)]
P_HEAD = [(-10, 0), (-8, 3), (-4, -12), (-2, -14), (-1, -2), (0, 8), (2, 8), (6, 3), (12, 0)]
P_NECK_EXT = [(-10, 0), (-4, 8), (-2, 10), (-1, -20), (0, -40), (2, -38), (4, -30), (8, -8), (12, 0)]
P_JAW = [(-10, 0), (-6, 6), (-3, 26), (-1, 40), (0, 44), (2, 40), (3, 16), (5, 12), (8, 4), (10, 0)]
P_TAIL = [(-10, 0), (-7, -10), (-3, -22), (-1, 10), (1, 16), (5, 6), (12, 0)]
P_SHAKE = (1.5, 3.0, 0, 3)   # degrees of roll on the chest, period (ticks), on between C+a and C+b: the impact
# fore paws: (lift up, reach forward at the top of the rear-up, forward of its stance spot on the contact,
# lift-off tick, top tick, step-back ticks (from, to) after the contact)
P_PAWS = [(160.0, 60.0, 80.0, -7, -3, (5, 9)),     # left (leads)
          (170.0, 150.0, 170.0, -7, -3, (6, 11))]  # right (170 behind the left in the stance)
P_HIND_JUMP = (-7, -2, 26.0)   # the hind feet leave the floor and land again (relative ticks) with this much lift
P_HIND_STEP = [(5, 9), (7, 11)]   # after the contact each hind foot steps up to its stance spot
HEAD_MARGIN = 12.0


def template_root(slot):
    """The z of Garurumon's root per tick for one of SaberLeomon's slots (the builder copies the template's root records
    when a frames file has the template slot's length and no root of its own)."""
    stem, nb, _ = M.load_types(ROOT / "games/dw1")[22]
    tm = M.Mmd.parse(M.mmd_path(ROOT / "work/dw1/disks/us", 22, stem).read_bytes())
    meta = json.loads((SPECIES / "SABR.json").read_text())
    pos = meta["tech_positions"][slot - FIRST_TECH]
    fr = A.play(tm.anim.anims[tm.anim.table[FIRST_TECH + pos]], nb, keep_root=True)
    return [float(f[0][8]) for f in fr]


def pounce(base, n, c, rootz):
    """Frames of the pounce: n ticks, contact on tick c, the root's z per tick (world)."""
    rigs = []
    head_v = mesh_of(base)
    head_sub = set(base.subtree(NECK))
    head_low = world(base, head_v, head_sub)[:, 1].max()
    paw0 = [base.T[ch[2]].copy() for ch in FRONT]
    hind0 = [base.T[ch[2]].copy() for ch in HIND]
    # where the fore paws come down (root frame on the contact tick), kept on that world spot until they step back
    land = [p + np.array([0.0, 0.0, -fwd]) for p, (_, _, fwd, *_rest) in zip(paw0, P_PAWS)]
    land_w = [p[2] + rootz[c] for p in land]
    jump_from, jump_to, jump_lift = (c + P_HIND_JUMP[0], c + P_HIND_JUMP[1], P_HIND_JUMP[2])
    for t in range(n):
        u = t - c
        r = base.copy()
        shake = P_SHAKE[0] * math.sin(2 * math.pi * (u - P_SHAKE[2]) / P_SHAKE[1]) if P_SHAKE[2] <= u <= P_SHAKE[3] else 0.0
        shift_tree(r, HIPS, (0.0, k(P_HIP_Y, u), 0.3 * k(P_CHEST_Z, u)))
        shift_tree(r, TORSO, (0.0, k(P_CHEST_Y, u), k(P_CHEST_Z, u)))
        turn_tree(r, TORSO, k(P_CHEST, u))
        r.rotate(TORSO, axis_rot((0.0, 0.0, 1.0), shake))
        ext = k(P_NECK_EXT, u)
        shift_tree(r, NECK, (0.0, ext / 3.0 if ext < 0 else 0.0, ext))
        turn_tree(r, NECK, k(P_NECK, u))
        turn_tree(r, HEAD, k(P_HEAD, u))
        r.rotate(JAW, axis_rot(r.R[JAW][:, 0], k(P_JAW, u)))
        for i, b in enumerate(TAIL):
            turn_tree(r, b, k(P_TAIL, u) * (0.6 if i else 1.0))
        # fore paws: up into the rear-up, down onto their landing spots on the contact, pressed there (world), back
        for i, (chain, p0, (up, reach, fwd, t_off, t_top, back)) in enumerate(zip(FRONT, paw0, P_PAWS)):
            hold = np.array([land[i][0], land[i][1], land_w[i] - rootz[t]])
            if u <= t_off:
                tgt = p0
            elif u <= t_top:
                s = smooth01((u - t_off) / (t_top - t_off))
                tgt = p0 + np.array([0.0, -up * s, -reach * s])
            elif u <= 0:
                s = smooth01((u - t_top) / (0 - t_top))
                top = p0 + np.array([0.0, -up, -reach])
                tgt = top + (hold - top) * np.array([1.0, s * s, s])   # down late: it strikes, not floats
            elif u <= back[0]:
                tgt = hold
            else:
                s = smooth01((u - back[0]) / (back[1] - back[0]))
                tgt = hold + (p0 - hold) * s + np.array([0.0, -30.0 * math.sin(math.pi * s), 0.0])
            plant(r, base, chain, tgt)
        # hind feet: planted (world) until the jump, a hop that lands them on their stance spots, planted (world)
        # through the second lunge, then a step up to the stance spots
        for i, (chain, p0) in enumerate(zip(HIND, hind0)):
            st_from, st_to = P_HIND_STEP[i]
            if t <= jump_from:   # on its stance spot in the world (the root may already move)
                tgt = np.array([p0[0], p0[1], p0[2] + rootz[0] - rootz[t]])
            elif t <= jump_to:
                s = smooth01((t - jump_from) / (jump_to - jump_from))
                z0 = p0[2] + rootz[0] - rootz[jump_from]
                tgt = np.array([p0[0], p0[1] - jump_lift * math.sin(math.pi * s), z0 + (p0[2] - z0) * s])
            elif u <= st_from:
                tgt = np.array([p0[0], p0[1], p0[2] + rootz[jump_to] - rootz[t]])
            else:
                s = smooth01((u - st_from) / (st_to - st_from))
                z0 = p0[2] + rootz[jump_to] - rootz[c + st_from]
                tgt = np.array([p0[0], p0[1] - 22.0 * math.sin(math.pi * s), z0 + (p0[2] - z0) * s])
            plant(r, base, chain, tgt)
        # the head (his mane and sabre fangs reach the floor in the stance) no lower than in the stance: the neck lifts
        # it by what it would go under
        # (12 units more from the contact on, eased in and out: the encoder's step at his tech precision lets a
        # head that sits exactly on the stance's depth dip about 15 under)
        limit = head_low - HEAD_MARGIN * smooth01((u + 2) / 3.0) * (1.0 - smooth01((u - 14) / 4.0))
        low = world(r, head_v, head_sub)[:, 1].max()
        if low > limit:
            shift_tree(r, NECK, (0.0, limit - low, 0.0))
        rigs.append(r)
    return rigs


# ------------------------------------------------------------------------------------------------ the cast retimes
# slot: (the strike as built: the clip's fastest tick before its ease back, dw1_new_species.py strike_tick, the
# build's SABR.json anim_fixes "strike"; the tick it goes to). The target is Garurumon's own fastest tick in his
# animation of the tech, which the effect was made for, and never after the tech's first hit. [V] in game (ticks after
# the slot starts): War Cry's buff t9, Giga Freeze's ice lands t41-46 (t33 in Native Forest), Ice Statue's t15-17,
# Ice Needle's t12-17, Fire Tower's pillar t20 (on the target, at any range), Howling Crusher's t13.
# - 0x30 War Cry also plays as 0x39 Howling Crusher (the builder's twin rule: one stored animation; his model file has
#   no room for another, 396 B left of 100,352): on tick 13 it is on Howling Crusher's hit, 4 ticks after War Cry's buff
#   (Garurumon's War Cry peaks 6 after it, on 15).
# - Left as built: 0x33 Winter Blast (the blizzard fills the screen from tick 4, ice falls from 34, the hit 55: no one
#   moment; his fling on 41 falls in the ice), 0x35 Aqua Magic 18 (Garurumon 16), 0x37 Magma Bomb 29 (26), 0x38 Spit
#   Fire 8 (10), 0x2F Buster Dive (the template's dive root, the hit 22-24 as Garurumon's).
RETIME = {0x30: (38, 13),    # War Cry and Howling Crusher (clip 70 over 55 ticks); Garurumon's War Cry 15
          0x31: (32, 18),    # Giga Freeze (clip 50 over 45); Garurumon 18
          0x32: (11, 14),    # Ice Statue (clip 60 over 29); Garurumon 15, the first hit 15
          0x34: (13, 8),     # Ice Needle (clip 50 over 19); Garurumon 8
          0x36: (28, 20)}    # Fire Tower (clip 70 over 41); Garurumon 20, the pillar 20
SHARED = {0x39: 0x30}       # slots that play another's file (species.json slot_frames names the same file)
# a finer encoder step where his tech step let a paw sink further than the built slot did (Giga Freeze's left fore paw
# 32 under the floor at x6, 22 as built; at rot 24 / loc 4, 22: 240 B more)
RETIME_TOL = {0x31: {"rot": 24.0, "loc": 4.0}}
MAX_SQUEEZE = 2.0   # a wind-up at most this much faster (the rest of it is cut, eased in from the stance)
MAX_STRETCH = 1.5   # a follow-through at most this much slower (then the stance is held to the end)
EASE_IN = 5
KEEP = 3          # ticks into the strike played at the source's speed


def decoded(slot):
    """The slot as built before (--source-dir), per tick per bone 1..n-1 [rx, ry, rz, x, y, z], angles unwrapped."""
    meta = json.loads((SOURCE / "SABR.json").read_text())
    mmd = M.Mmd.parse((SOURCE / "SABR.MMD").read_bytes())
    fr = A.play(mmd.anim.anims[mmd.anim.table[slot]], meta["bone_count"])
    if any(abs(v - 4096) > 1 for f in fr for b in f for v in b[:3]):
        sys.exit(f"{slot:#04x}: the built slot scales bones; a retime keeps only angles and offsets")
    out = [[[float(v) for v in b[3:9]] for b in f] for f in fr]
    A.unwrap_euler(out)
    return out


def at(src, s):
    """The source pose at fractional tick s (linear between ticks)."""
    i = min(len(src) - 2, max(0, int(math.floor(s))))
    w = min(1.0, max(0.0, s - i))
    return [[a + (b - a) * w for a, b in zip(ra, rb)] for ra, rb in zip(src[i], src[i + 1])]


def retime(src, strike, target):
    """The source played on a new clock: its strike tick on `target`, the length kept. The last KEEP ticks into the
    strike and the strike itself play at the source's own speed (its fling, the biggest one-tick turns, stays as it
    was); the wind-up before them is played faster (or slower) to fit, and past MAX_SQUEEZE its start is cut and eased
    in from the first frame (the stance). The follow-through plays at most MAX_STRETCH slower; the source's last frame
    (the stance) is then held."""
    n = len(src)
    keep = min(KEEP, target, strike)
    a_src, a_out = strike - keep, target - keep   # where the wind-up ends
    s0 = max(0.0, a_src - MAX_SQUEEZE * a_out)
    tail = min(MAX_STRETCH, (n - 1 - target) / max(1, n - 1 - strike))
    out, clock = [], []
    for u in range(n):
        if u <= a_out:
            s = s0 + (a_src - s0) * u / max(1, a_out) if a_out > 0 else a_src
        elif u <= target:
            s = a_src + (u - a_out)
        else:
            s = min(n - 1.0, strike + (u - target) / tail)
        pose = at(src, s)
        if s0 > 0 and u < EASE_IN:   # the cut wind-up eased in from the stance
            w = smooth01(u / EASE_IN)
            pose = [[a + (b - a) * w for a, b in zip(ra, rb)] for ra, rb in zip(src[0], pose)]
        out.append(pose)
        clock.append(round(s, 2))
    return out, clock


def write_rows(path, base, rows, comment, tol=None):
    doc = {"_comment": comment, "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel],
           "loop": False, "tol": tol or TOL}
    keys_ = ["_comment", "stem", "bone_count", "skeleton", "loop", "tol"]
    lines = ['{', *(f' {json.dumps(x)}: {json.dumps(doc[x])},' for x in keys_)]
    lines += [' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) for v in b] for b in f], separators=(",", ":"))
                                         for f in rows), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_frames(path, base, rigs, comment, root=None, sound_frames=None):
    frames = [r.frame() for r in rigs]
    doc = {"_comment": comment, "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel],
           "loop": False, "tol": TOL}
    keys_ = ["_comment", "stem", "bone_count", "skeleton", "loop", "tol"]
    if sound_frames is not None:
        doc["sound_frames"] = sound_frames
        keys_.append("sound_frames")
    lines = ['{', *(f' {json.dumps(x)}: {json.dumps(doc[x])},' for x in keys_)]
    if root is not None:
        lines += [' "root": [', ",\n".join("  " + json.dumps([0, 0, 0, 0, 0, round(z, 1)], separators=(",", ":"))
                                           for z in root), ' ],']
    lines += [' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) for v in b] for b in f], separators=(",", ":"))
                                       for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return frames


def encoded(path, slot):
    """(blob, frames) as species_slot_splice.py and a rebuild encode the file: over the slot as built before (its
    template sound cues and root records; --source-dir), with the build's mouth pass."""
    import dw1_new_species as NS
    meta = json.loads((SOURCE / "SABR.json").read_text())
    mmd = M.Mmd.parse((SOURCE / "SABR.MMD").read_bytes())
    ta = M.decode_anim(mmd.anim.anims[mmd.anim.table[slot]], meta["bone_count"])
    return NS.slot_frames_blob(str(path), meta["bone_count"], [tuple(x) for x in meta["skeleton"]], ta,
                               ta["head"] & 0x7FFF, mouth=meta.get("mouth"), slot=slot)


def measure(base, blob):
    """Per tick of a blob played as the game plays it: joint travel (root left out; anim_strike.py's measure), the
    world rigs' lowest point (y down: + is under the floor), the fore paws' world places, the root z, the largest
    local turn from the tick before (degrees)."""
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, base.n, ticks=fc, keep_root=True)
    verts = mesh_of(base)
    joints, low, paws, roots, turns, prev = [], [], [], [], [], None
    for fr in sim:
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                              for v in fr[1:]]
        mats = M.world_matrices(base.skel, pose)
        J = np.array([t for _, t in mats], float)
        joints.append(J)
        root = np.array(fr[0][6:9], float)
        roots.append(root[2])
        w = np.concatenate([v @ np.array(R, float).T + np.array(T, float) for (R, T), v in zip(mats, verts)
                            if v is not None]) + root
        low.append(w[:, 1].max())
        paws.append([J[ch[2]] + root for ch in FRONT])
        rows = [np.array(M.rot_matrix(*v[3:6]), float) for v in fr[1:]]
        if prev is not None:
            turns.append(max(math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(a.T @ b) - 1) / 2))))
                             for a, b in zip(prev, rows)))
        prev = rows
    J = np.array(joints)
    sp = np.r_[0.0, np.linalg.norm(np.diff(J, axis=0), axis=2).sum(1)]
    return fc, sp, np.array(low), paws, roots, turns


def main():
    a = sys.argv[1:]
    global SPECIES, SOURCE
    opt = {}
    for key in ("--species-dir", "--source-dir", "--out-dir"):
        if key in a:
            i = a.index(key)
            opt[key] = a[i + 1]
            del a[i:i + 2]
    if not a or a[0] not in ("make", "check"):
        sys.exit(__doc__ if __doc__ else "usage: sabr_attack.py make|check [--species-dir DIR] [--source-dir DIR] [--out-dir DIR]")
    SPECIES = Path(opt.get("--species-dir", SPECIES))
    SOURCE = Path(opt.get("--source-dir", SOURCE))
    out = Path(opt.get("--out-dir", OUT))
    base = Rig(SPECIES, slot=0x21, tick=0)
    if base.stem != "SABR":
        sys.exit(f"{base.stem}: made for SaberLeomon's bones")
    if a[0] == "make":
        mp_root = template_root(0x2E)
        rigs = pounce(base, 31, 10, mp_root)
        write_frames(out / "sabr_megaton_punch.frames.json", base, rigs,
                     "SaberLeomon's Megaton Punch (slot 0x2E, tech 0x2E; sabr_attack.py): a pounce, the fore paws "
                     "and the open jaw on the target on tick 10 (the tech's first hit, measured in game).")
        print("made megaton punch")
        for slot, (strike, target) in RETIME.items():
            rows, clock = retime(decoded(slot), strike, target)
            write_rows(out / f"sabr_retime_{slot:#04x}.frames.json", base, rows,
                       f"SaberLeomon's slot {slot:#04x} as built 11-19 (the DW2 cast clip), on a new clock "
                       f"(sabr_attack.py RETIME): its strike from tick {strike} to tick {target}, Garurumon's for the "
                       f"tech (the effect's timing); the length kept. Source tick per tick: {clock}",
                       tol=RETIME_TOL.get(slot))
            print(f"made retime {slot:#04x}: strike {strike} -> {target}")
    if a[0] == "check":
        for name, slot in [("sabr_megaton_punch", 0x2E)] + [(f"sabr_retime_{x:#04x}", x) for x in RETIME]:
            path = out / f"{name}.frames.json"
            blob, _ = encoded(path, slot)
            old_blob = M.Mmd.parse((SOURCE / "SABR.MMD").read_bytes())
            old_blob = old_blob.anim.anims[old_blob.anim.table[slot]]
            for tag, b in (("before", old_blob), ("after", blob)):
                fc, sp, low, paws, roots, turns = measure(base, b)
                print(f"{name} {slot:#04x} {tag}: {len(b)} B, {fc} ticks, fastest tick {int(sp.argmax())} "
                      f"(top {sorted(int(x) for x in np.argsort(sp)[-3:])}), deepest {low.max():.1f} on tick "
                      f"{int(low.argmax())} (stance {low[0]:.1f}), largest turn {max(turns):.1f} deg")
                print("   speed " + " ".join(f"{v:.0f}" for v in sp))
                print("   low   " + " ".join(f"{v:.0f}" for v in low))
                print("   pawL z " + " ".join(f"{p[0][2]:.0f}" for p in paws))
                print("   pawL y " + " ".join(f"{p[0][1]:.0f}" for p in paws))


if __name__ == "__main__":
    main()
