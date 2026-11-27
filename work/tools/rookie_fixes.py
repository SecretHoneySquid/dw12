# Frames files for the Rookies' broken battle animations (the user's review of the 11-18 builds, 2026-11-19; agent Q):
#   "veemon heat laser is very odd. he should produce a wide laser covering the map, so why is he shaking his ass?
#    veemon hit front and back are brokemn. ... Tapirimon hit fron acnd back broken, ... and he glides in almost all
#    techs. demidevimon hit front is broken. keramon hit front and back, hit torso and head are competely normal,
#    doesnt rotate at all which looks very odd that they dont fall down like all other digimon in the game."
#   py -3.11 -P -E work/tools/rookie_fixes.py <built species dir: work/out/species> <out dir: work/species> [JOB ...]
# JOB: veem_hits, veem_laser, tapi_hits, tapi_techs, kera_hits, demi_hit (default: these), giza_techs (only when
# named: Gizamon's tech slot 0x33, the same glide; agent P / M's species), veem_techs / gazi_techs (only when named;
# agent T, 2026-11-19: Fire Tower on Veemon's 0x31 / Gazimon's 0x33, hops that keep the slot's bone scale per tick in
# "scale_frames"). Output names: <stem>_hit_front / _hit_back,
# kera_recoil_front / _back (round 1's kera_hit_front.frames.json is glb_round1_fixes.py's), veem_heat_laser,
# <stem>_tech_<slot>. Each file is for
# dw1_new_species.py --slot-frames (species.json "slot_frames") and is made from that build's own battle stance (0x21's
# first frame) or, for Tapirmon's techs, from the build's own tech slots; a rebuild that changes a skeleton or the
# stance needs this run again (the builder exits on a skeleton mismatch).
#
# Hits (0x28 front, 0x29 back): a recoil from the battle stance in the style of dw1_mgru_hits.py (MetalGarurumon,
# 2026-11-16): thrown back (front) or forward (back) on the impact, a stagger, recovered and settled into the stance
# well before the slot ends, the feet planted (legs re-aimed by IK under a moving pelvis, or the body tipped about
# the toes that stay down), and a short shove on the impact (0.45 x the stance height, as agent P's hit_recoils.py)
# that eases out and stops (the templates' knock-backs glided on with the feet still: Agumon 380 / 300, Elecmon
# 796 / 580, Patamon 280 / 330 with a 200-unit bounce).
# The jaw is left at the stance's: the mouth pass (species_mouth.py, class "hit") opens it on the impact.
#   Veemon (Agumon's 41 / 41 ticks; Agumon's knock-down retargeted tumbled him onto his back with his legs 73 under
#   the floor): pelvis back and down, chest and head thrown back, arms flung forward, legs bent under him (IK).
#   Tapirmon (Elecmon's 25 / 41; Elecmon's flip-over spun his body round with the smoke legs flung over the back):
#   rears up about the hind feet / bucks about the front feet, head tossed, the lifted legs hanging.
#   Keramon (Patamon's 51 / 35; his glTF hits moved only the root): the torso thrown back over his stalk-leg, head
#   snapped back, arms and feelers flung, the stalk leaning, the claw foot planted; from behind the reverse.
#   DemiDevimon (Patamon's 51; Patamon's knock-down threw him 200 up and back and forth): a recoil in the air about
#   his body, wings flung forward, feet swinging, a dip and a bob back up.
# Heat Laser (Veemon's slot 0x32, Agumon's 0x31 timing; DW2 cast clip 60 turned him round and back): EFEDAT.EFE tech 5
#   [efe_disasm]: the effect waits to its frame 21 (anim frame 21), then takes the caster's anchor (Agumon's bone 3 =
#   Veemon's anchor b3 on b20) and starts two screen flashes there (EFECreateFlash: scale 0 -> 7168 over 35 ticks,
#   orange; the second 3 ticks later), and hits every target on its frame 15 (anim frame ~36). Retail: Agumon (31
#   frames) holds his firing pose f10-f26, Greymon / MetalGreymon / Meramon (41) to f33. Veemon: plant, charge (crouch,
#   arms drawn back, chest out, head back; the template's charge cry on frame 6), fire (lunge the chest and head at the
#   target, mouth wide, arms braced out), hold the braced pose with a slow sweep of the upper body across the field
#   through the flash and the hit, recoil, settle into the battle stance. 41 ticks (Greymon's length for the same
#   effect) so the pose lasts to the hit; the cry kept on frame 6 ("sound_frames").
# Tapirmon's techs: DW2 cast clips stood still on Elecmon's root track, which leaps and lunges (Dynamite Kick 522 units,
#   Counter 508, Static Elect 476, Megalo Spark 263, Super Thunder Strike 184): his feet skated it. Each run of travel
#   becomes a hop (the root keeps the template's path while moving, so a melee strike lands where it did; slow drifts
#   with the feet down are dropped), the body arcing up, pitching with the arc, the legs tucked; Elecmon's own jumps
#   set a hop's height; a long run is cut where the template lands. Muscle Charge (35-unit drift) and Wind Cutter (16)
#   are left as built. Their bone scale (0x33: 4.6 % on the legs) is dropped: a frames file holds none.
# Checks printed per file: start / end against the stance, the deepest point (y down) against the stance's; the
# Heat Laser prints where its flash would start. 2026-11-19 log: work/out/rookie_fix_20261119/notes_q.md.
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
from dw1_roof_anims import Rig, axis_rot  # noqa: E402
from dw1_warg_anims import hermite  # noqa: E402

X = np.array((1.0, 0.0, 0.0))
Y = np.array((0.0, 1.0, 0.0))
Z = np.array((0.0, 0.0, 1.0))


# ---------------------------------------------------------------- rig helpers (y down, the stance faces -z)

def turn_set(r, bones, Q, pivot, skip=()):
    """Turn the subtrees of `bones` (each bone once) by Q about `pivot`, leaving the subtrees of `skip` where they are."""
    pivot = np.asarray(pivot, float)
    keep = {x for s in skip for x in r.subtree(s)}
    done = set()
    for b in bones:
        for x in r.subtree(b):
            if x in done or x in keep:
                continue
            done.add(x)
            r.R[x] = Q @ r.R[x]
            r.T[x] = Q @ (r.T[x] - pivot) + pivot


def move_set(r, bones, d, skip=()):
    keep = {x for s in skip for x in r.subtree(s)}
    done = set()
    for b in bones:
        for x in r.subtree(b):
            if x in done or x in keep:
                continue
            done.add(x)
            r.T[x] = r.T[x] + np.asarray(d, float)


def rot(axis, deg):
    return axis_rot(axis, deg)


def plant(r, base, a, b, c):
    """IK a -> b -> c (thigh, shin, foot origins) so the foot's origin is back on its stance place, the knee bent the
    way it is in the stance; the foot (and its toes) back to its stance turn."""
    pole = base.T[b] - (base.T[a] + base.T[c]) / 2
    r.ik(a, b, c, base.T[c], pole)
    r.rotate(c, base.R[c] @ r.R[c].T)


def shove(units, ticks, t):
    """Distance of a knock-back at tick t: fast on the impact, easing out to a stop on `ticks` (dw1_mgru_hits)."""
    u = min(1.0, t / ticks)
    return units * (1.0 - (1.0 - u) ** 2.5)


def mesh(base):
    out = []
    for o, _ in base.skel:
        if o < 0 or not base.mmd.tmd.objects[o]["nv"]:
            out.append(None)
            continue
        ob = base.mmd.tmd.objects[o]
        out.append(np.array([struct.unpack_from("<3h", base.mmd.tmd.vpool, (ob["v_index"] + j) * 8)
                             for j in range(ob["nv"])], float))
    return out


def lowest(r, verts, bones=None):
    """The lowest point's y (y down: > 0 is under the floor)."""
    return max(float((v @ r.R[b].T + r.T[b])[:, 1].max()) for b, v in enumerate(verts)
               if v is not None and (bones is None or b in bones))


def write(path, base, rigs, note, root=None, tol=None, sound_frames=None, frames=None, scale_frames=None):
    """A --slot-frames file: per tick per bone 1..n-1 [rx, ry, rz, x, y, z]; root: per tick bone 0's row;
    scale_frames: per tick per bone 1..n-1 [sx, sy, sz] (4096 = 1), the slot's own bone scale kept (agent T)."""
    frames = frames if frames is not None else [r.frame() for r in rigs]
    doc ={"_comment": f"{note} (rookie_fixes.py): for dw1_new_species.py --slot-frames. Per tick, per bone 1..n-1 of "
                       "the build's skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; offset from the "
                       "parent bone); scale 4096." + (" root: per tick bone 0's [rx, ry, rz, x, y, z] (the knock-back "
                                                      "/ travel)." if root else " No root track: the template slot's "
                                                      "own (same length)."),
           "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": False}
    if tol:
        doc["tol"] = tol
    if sound_frames:
        doc["sound_frames"] = sound_frames
    fr = unwrap([[[round(v, 1) for v in b] for b in f] for f in frames])
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc)]
    if root:
        lines += [' "root": [', ",\n".join("  " + json.dumps([round(v, 1) + 0.0 for v in x]) for x in root), ' ],']
    if scale_frames:
        lines += [' "scale_frames": [', ",\n".join("  " + json.dumps(s, separators=(",", ":")) for s in scale_frames),
                  ' ],']
    lines += [' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in fr), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def unwrap(frames):
    """Angles continuous from tick to tick (no 4096 jumps), each channel."""
    for t in range(1, len(frames)):
        for b in range(len(frames[t])):
            for c in range(3):
                p, v = frames[t - 1][b][c], frames[t][b][c]
                frames[t][b][c] = round(v + round((p - v) / 4096.0) * 4096.0, 1)
    return frames


def report(path, base, rigs, verts, root=None):
    st = base.frame()
    f0, f1 = rigs[0].frame(), rigs[-1].frame()
    gap = lambda f: max(abs(((a - b) + 2048) % 4096 - 2048) if c < 3 else abs(a - b)  # noqa: E731
                        for x, y in zip(f, st) for c, (a, b) in enumerate(zip(x, y)))
    low = [lowest(r, verts) for r in rigs]
    print(f"{Path(path).name}: {len(rigs)} ticks, start / end off the stance {gap(f0):.1f} / {gap(f1):.1f}; lowest "
          f"point {max(low):.1f} at tick {int(np.argmax(low))} (stance {lowest(base, verts):.1f})"
          + (f"; root {root[-1][5]:+.0f} z" if root else ""))


# the knock-back of a hit: 0.45 x the stance height, as agent P's hit_recoils.py / getup_faint_fixes.py (the same cast,
# the same day), fast on the impact and easing out by tick 9-11, then still
SHOVE = {"VEEM": 121.0, "TAPI": 90.0, "KERA": 135.0, "DEMI": 165.0}   # heights 269 / 201 / 301 / 366


# ---------------------------------------------------------------- Veemon (Agumon's skeleton plan)
# b1 hips, b2-b5-b6 / b7-b8-b9 legs (thigh, shin, foot), b10-b11-b12 tail, b13 chest -> b14 head -> b21 jaw,
# b15-b16-b17 right arm, b20-b18-b19 left arm (b20 also carries the tech anchor b3 that Heat Laser's flash reads),
# all of b1 b2 b7 b10 b13 hang from the root.
VEEM_PELVIS = (1, 2, 7, 10, 13)
VEEM_LEGS = ((2, 5, 6), (7, 8, 9))
# timing keys (tick, share of the peak): the impact on tick 4, a stagger (a second, smaller lurch on tick 12), back in
# the stance by tick 30 of 41; the head lags a tick and whips
HIT_KEYS = [(0, 0.0), (2, 0.6), (4, 1.0), (8, 0.72), (12, 0.86), (19, 0.4), (26, 0.07), (30, 0.0)]
HIT_HEAD = [(0, 0.0), (2, 0.35), (5, 1.0), (9, 0.6), (13, 0.85), (20, 0.35), (27, 0.05), (31, 0.0)]


def veem_hit_pose(base, k, kh, front):
    r = base.copy()
    s = -1.0 if front else 1.0   # + tips the top forward (y down, facing -z)
    pel = base.T[1].copy()
    turn_set(r, VEEM_PELVIS, rot(X, s * 9.0 * k), pel)
    move_set(r, VEEM_PELVIS, (0.0, 7.0 * k, (20.0 if front else -16.0) * k))
    for a, b, c in VEEM_LEGS:
        plant(r, base, a, b, c)
    r.rotate(13, rot(X, s * (24.0 if front else 20.0) * k))          # chest thrown back / forward
    r.rotate(14, rot(X, (-16.0 if front else -14.0) * kh))           # head whipped back / lagging up
    arm = (-34.0 if front else 38.0) * kh                           # arms flung forward / back
    r.rotate(15, rot(Z, -14.0 * kh) @ rot(X, arm))
    r.rotate(20, rot(Z, 14.0 * kh) @ rot(X, arm))
    r.rotate(16, rot(X, -18.0 * kh))
    r.rotate(18, rot(X, -18.0 * kh))
    r.rotate(10, rot(X, (12.0 if front else 20.0) * kh))             # tail lifted (flung up from behind)
    r.rotate(11, rot(X, (6.0 if front else 10.0) * kh))
    return r


def veem_hits(d, out):
    base = Rig(d, slot=0x21, tick=0)
    verts = mesh(base)
    paths = []
    for slot, name, front, units in ((0x28, "hit_front", True, SHOVE["VEEM"]), (0x29, "hit_back", False, SHOVE["VEEM"])):
        n = 41
        rigs = [veem_hit_pose(base, hermite(HIT_KEYS, t), hermite(HIT_HEAD, t), front) for t in range(n)]
        sign = 1.0 if front else -1.0
        root = [[0, 0, 0, 0, 0, sign * shove(units, 10, t)] for t in range(n)]
        p = write(Path(out) / f"veem_{name}.frames.json", base, rigs,
                  f"Veemon's {name} (slot {slot:#04x}): thrown {'back' if front else 'forward'} on the impact, a "
                  f"stagger, back in his battle stance by tick 30 of 41, the feet planted (legs by IK under the "
                  f"pelvis), a {units:.0f}-unit shove easing out by tick 10", root=root)
        report(p, base, rigs, verts, root)
        paths.append(p)
    return paths


# Heat Laser: 41 ticks; the curves (tick, weight): charge (crouch, arms drawn back, chest out, head back), fire (chest
# and head lunged at the target, arms braced out, deeper crouch, mouth wide), the sweep of the upper body (-1 his
# right .. +1 his left) while firing, the recoil after the hit (anim frame ~36)
LASER_TICKS = 41
LASER_CHARGE = [(0, 0.0), (3, 0.45), (7, 1.0), (9, 1.0), (11, 0.0)]
LASER_FIRE = [(0, 0.0), (8, 0.0), (11, 1.0), (34, 1.0), (37, 0.0)]
LASER_SWEEP = [(0, 0.0), (10, 0.0), (14, -1.0), (31, 1.0), (35, 0.0)]
LASER_RECOIL = [(0, 0.0), (33, 0.0), (35, 1.0), (37, 0.55), (40, 0.0)]
LASER_JAW = [(0, 0.0), (9, 0.0), (11, 0.9), (34, 0.9), (37, 0.15), (39, 0.0)]
VEEM_JAW, VEEM_WIDE = 21, 440.0          # species_mouth: VEEM's jaw (object 12) opens +rx, 440 = wide
LASER_ANCHOR = (3, (105.0, -157.0, 0.0))  # EFEDAT.EFE tech 5's row for Agumon (type 3): bone 3, offset


def veem_laser_pose(base, c, f, s, rc, j):
    r = base.copy()
    pel = base.T[1].copy()
    turn_set(r, VEEM_PELVIS, rot(X, -6.0 * c + 4.0 * f - 3.0 * rc), pel)
    move_set(r, VEEM_PELVIS, (0.0, 8.0 * c + 12.0 * f, 8.0 * c - 6.0 * f + 6.0 * rc))
    for a, b, cc in VEEM_LEGS:
        plant(r, base, a, b, cc)
    r.rotate(13, rot(Y, 12.0 * s) @ rot(X, -16.0 * c + 10.0 * f - 10.0 * rc))   # chest: out, lunge, sweep, recoil
    r.rotate(14, rot(Y, 5.0 * s) @ rot(X, -14.0 * c - 18.0 * f - 10.0 * rc))     # head level: the mouth at the target
    r.rotate(15, rot(Z, -(8.0 * c + 30.0 * f)) @ rot(X, 40.0 * c + 20.0 * f))   # arms drawn back, then braced out
    r.rotate(20, rot(Z, 8.0 * c + 30.0 * f) @ rot(X, 40.0 * c + 20.0 * f))
    r.rotate(16, rot(X, -30.0 * c - 12.0 * f))
    r.rotate(18, rot(X, -30.0 * c - 12.0 * f))
    r.rotate(10, rot(X, 6.0 * c + 10.0 * f))                                     # tail up for balance
    if j:
        r.rotate(VEEM_JAW, rot(r.R[VEEM_JAW][:, 0], j * VEEM_WIDE * 360.0 / 4096))  # about the jaw's own x (hinge)
    # the flash's anchor (invisible b3, hung from the left shoulder b20) turns with the head instead of the arm: the
    # effect reads it on anim frame 21 and starts the flash there, in front of his mouth as in the stance (the arm's
    # turn would have put it at his right foot)
    a = LASER_ANCHOR[0]
    r.R[a] = (r.R[14] @ base.R[14].T) @ base.R[a]
    return r


def anchor_point(r, bone, off):
    return r.R[bone] @ np.asarray(off, float) + r.T[bone]


def veem_laser(d, out):
    base = Rig(d, slot=0x21, tick=0)
    verts = mesh(base)
    n = LASER_TICKS
    rigs = [veem_laser_pose(base, hermite(LASER_CHARGE, t), hermite(LASER_FIRE, t), hermite(LASER_SWEEP, t),
                            hermite(LASER_RECOIL, t), hermite(LASER_JAW, t)) for t in range(n)]
    root = [[0, 0, 0, 0, 0, 0] for _ in range(n)]
    p = write(Path(out) / "veem_heat_laser.frames.json", base, rigs,
              "Veemon's Heat Laser (slot 0x32, Agumon's 0x31 effect timing: the flash starts on anim frame 21 at the "
              "anchor b3, the hit on ~36): feet planted, a charge (crouch, arms drawn back, chest out, head back) to "
              "tick 9, fire on tick 11 (chest and head lunged at the target, mouth wide, arms braced out), the braced "
              "pose held with a slow sweep of the upper body across the field to tick 34, a recoil, settled into the "
              "battle stance on tick 40. 41 ticks (Greymon's Heat Laser length); the charge cry kept on frame 6",
              root=root, sound_frames=[6])
    report(p, base, rigs, verts, root)
    b, off = LASER_ANCHOR
    for t in (0, 9, 20, 30):
        print(f"  flash point (anchor b{b} + offset) at tick {t}: {np.round(anchor_point(rigs[t], b, off)).astype(int)}"
              f" (stance {np.round(anchor_point(base, b, off)).astype(int)})")
    return [p]


# ---------------------------------------------------------------- Tapirmon (Elecmon's slot plan)
# b1 rear body, b2-b3 / b7-b8 hind (smoke) legs with the smoke trails b4-b5-b6 / b9-b10-b11 on the floor behind them,
# b12 front body -> b13 head (b14 trunk-mouth = jaw, b15 / b16 ears), b17-b18 / b19-b20 front legs; b1 b2 b7 b12 hang
# from the root. dw1_mgru_hits.pose: the body tipped about the toes that stay down, the head tossed, the lifted legs
# hanging.
TAPI_RIG = dict(body=(1, 2, 7, 12), neck=13, front_legs=(17, 19), hind_legs=(2, 7), front_feet=(18, 20),
                hind_feet=(3, 4, 8, 9), pivot="toe")
# (slot, name, ticks, pitch, pivot feet, head, lifted legs, keys, more turns, shove units over ticks)
TAPI_HITS = [
    (0x28, "hit_front", 25, -15.0, "hind_feet", -14.0, "front_legs",
     [(0, 0.0), (2, 0.6), (4, 1.0), (7, 0.78), (10, 0.88), (15, 0.35), (19, 0.05), (21, 0.0)],
     [((15, 16), X, -24.0)], (None, 9)),
    (0x29, "hit_back", 41, 13.0, "front_feet", -12.0, "hind_legs",
     [(0, 0.0), (2, 0.55), (4, 1.0), (9, 0.78), (13, 0.88), (21, 0.35), (28, 0.05), (31, 0.0)],
     [((15, 16), X, 20.0)], (None, 10)),
]


def tapi_hits(d, out):
    import dw1_mgru_hits as H
    base = Rig(d, slot=0x21, tick=0)
    verts = mesh(base)
    paths = []
    for slot, name, n, pitch, feet, head, legs, keys, more, (units, sticks) in TAPI_HITS:
        units = units or SHOVE["TAPI"]
        built = base.mmd.anim.anims[base.mmd.anim.table[slot]]
        if int.from_bytes(built[:2], "little") & 0x7FFF != n:
            sys.exit(f"TAPI {slot:#04x}: the build's slot is not {n} ticks long")
        pivot = H.pivot_of(base, TAPI_RIG, TAPI_RIG[feet], pitch, verts, slot)
        rigs = [H.pose(base, TAPI_RIG, pitch, pivot, head, TAPI_RIG[legs], hermite(keys, t), more) for t in range(n)]
        sign = 1.0 if slot == 0x28 else -1.0
        root = [[0, 0, 0, 0, 0, sign * shove(units, sticks, t)] for t in range(n)]
        p = write(Path(out) / f"tapi_{name}.frames.json", base, rigs,
                  f"Tapirmon's {name} (slot {slot:#04x}): {'rears up about the hind feet' if slot == 0x28 else 'bucks, rump up, about the front feet'} "
                  f"({abs(pitch):.0f} degrees on tick 4), the head tossed, the lifted legs hanging, a stagger, back "
                  f"in the stance by tick {keys[-1][0]} of {n}; a {units:.0f}-unit shove easing out by tick {sticks}",
                  root=root)
        report(p, base, rigs, verts, root)
        paths.append(p)
    return paths


# ---------------------------------------------------------------- Keramon (glTF; Patamon's slot plan)
# b1 body -> b2 head (b4 jaw, feelers b5-b6-b7 / b8-b9-b10), arms b11.. / b17.. (hands reaching down in front), the
# stalk-leg b28 -> b23 claw foot with the toe fans b24-b25 / b26-b27 (the tech anchor b3 on b28); only b1 hangs from
# the root. The torso bends back (front) / forward (back) over the top of the stalk, the stalk leans about the toes
# that stay down, the foot stays planted (the stalk re-aimed at it), a small hop carries the shove.
KERA_FOOT = (23, 24, 25, 26, 27)
KERA_KEYS = {0x28: [(0, 0.0), (2, 0.6), (4, 1.0), (9, 0.74), (13, 0.88), (21, 0.38), (29, 0.06), (33, 0.0)],
             0x29: [(0, 0.0), (2, 0.55), (4, 1.0), (8, 0.74), (12, 0.88), (18, 0.35), (24, 0.05), (27, 0.0)]}
KERA_HOP = [(0, 0.0), (1, 0.55), (3, 1.0), (6, 0.65), (9, 0.0)]
# his battle stance bobs 3-34 units over the floor (tick 0: 11): he lands from the hop with the claw foot down (9 units
# lower) and rises back into the bob as he recovers
KERA_LAND = {0x28: [(0, 0.0), (7, 0.0), (10, 1.0), (24, 1.0), (32, 0.0)],
             0x29: [(0, 0.0), (7, 0.0), (10, 1.0), (20, 1.0), (27, 0.0)]}


def kera_hit_pose(base, k, kh, hop, front, pivot, land=0.0):
    r = base.copy()
    s = -1.0 if front else 1.0
    turn_set(r, [1], rot(X, s * 9.0 * k), pivot)                       # the whole leaning on the stalk
    turn_set(r, [1], rot(X, s * 26.0 * k), r.T[28].copy(), skip=[28])  # the torso bent over the stalk's top
    r.aim(28, 23, base.T[23] - r.T[28])                                # the stalk to the planted foot
    for x in r.subtree(23):
        r.R[x], r.T[x] = base.R[x].copy(), base.T[x].copy()
    r.rotate(2, rot(X, (-20.0 if front else -16.0) * kh))              # head whipped back / lagging up
    for f in (5, 8):                                                   # feelers trailing the head
        r.rotate(f, rot(X, (24.0 if front else -20.0) * kh))
    # arms flung up (his hands hang forward to the floor: swung back they would dig in), wider from behind
    arm, out = (-34.0, 16.0) if front else (-18.0, 28.0)
    r.rotate(11, rot(Z, -out * kh) @ rot(X, arm * kh))
    r.rotate(17, rot(Z, out * kh) @ rot(X, arm * kh))
    if hop or land:
        r.translate((0.0, -hop + 9.0 * land, 0.0))
    return r


def kera_hits(d, out):
    import dw1_mgru_hits as H
    base = Rig(d, slot=0x21, tick=0)
    verts = mesh(base)
    paths = []
    for slot, name, n, front, units, hop in ((0x28, "recoil_front", 51, True, SHOVE["KERA"], 26.0),
                                             (0x29, "recoil_back", 35, False, SHOVE["KERA"], 22.0)):
        built = base.mmd.anim.anims[base.mmd.anim.table[slot]]
        if int.from_bytes(built[:2], "little") & 0x7FFF != n:
            sys.exit(f"KERA {slot:#04x}: the build's slot is not {n} ticks long")
        pivot = H.pivot_of(base, dict(pivot="toe"), KERA_FOOT, -1.0 if front else 1.0, verts, slot)
        keys = KERA_KEYS[slot]
        head = [(t + 1, v) for t, v in keys[1:]]
        head = [keys[0]] + head
        rigs = [kera_hit_pose(base, hermite(keys, t), hermite(head, t), hop * hermite(KERA_HOP, t), front, pivot,
                              hermite(KERA_LAND[slot], t)) for t in range(n)]
        sign = 1.0 if front else -1.0
        root = [[0, 0, 0, 0, 0, sign * shove(units, 9, t)] for t in range(n)]
        p = write(Path(out) / f"kera_{name}.frames.json", base, rigs,
                  f"Keramon's {name} (slot {slot:#04x}): the torso and head thrown {'back' if front else 'forward'} "
                  f"over his stalk-leg on the impact (26 + 9 degrees on tick 4), the head whipped, arms and feelers "
                  f"flung, a stagger, back in the stance by tick {keys[-1][0]} of {n}; the claw foot planted, a "
                  f"{hop:.0f}-unit hop carrying a {units:.0f}-unit shove (eased out by tick 9)", root=root)
        report(p, base, rigs, verts, root)
        paths.append(p)
    return paths


# ---------------------------------------------------------------- DemiDevimon (Patamon's slot plan; he hovers)
# b1 body ball, b2-b4-b14 / b5-b6-b7 legs and claws, b8 / b9 tail tufts, b10 / b11 wings, b12 / b13 ears: all hang
# from the root. A recoil in the air about his body: tipped back, wings swept forward and flapping to catch himself,
# claws swinging forward, ears flung back, a dip and a bob back up.
DEMI_PARTS = (1, 2, 5, 8, 9, 10, 11, 12, 13)
DEMI_KEYS = [(0, 0.0), (2, 0.6), (4, 1.0), (9, 0.74), (13, 0.88), (21, 0.38), (29, 0.06), (33, 0.0)]
DEMI_DIP = [(0, 0.0), (3, 0.6), (6, 1.0), (12, 0.2), (17, -0.35), (24, 0.1), (30, 0.0)]
DEMI_FLAP = [(0, 0.0), (8, 0.0), (11, 1.0), (14, -0.6), (17, 0.9), (20, -0.5), (24, 0.5), (28, -0.2), (32, 0.0)]


def demi_hit_pose(base, k, kh, dip, flap):
    r = base.copy()
    turn_set(r, DEMI_PARTS, rot(X, -24.0 * k), base.T[1].copy())     # tipped back about his body
    for w, sx in ((11, 1.0), (10, -1.0)):                              # wings swept forward, flapping
        r.rotate(w, rot(Z, -sx * 28.0 * flap) @ rot(Y, sx * 32.0 * kh))
    for leg in (2, 5):
        r.rotate(leg, rot(X, -30.0 * kh))                              # claws swing forward
    for e in (12, 13):
        r.rotate(e, rot(X, -22.0 * kh))                                # ears flung back
    for tf in (8, 9):
        r.rotate(tf, rot(X, 18.0 * kh))
    r.translate((0.0, 40.0 * dip, 0.0))                                # a dip (y down) and a bob back up
    return r


def demi_hit(d, out):
    base = Rig(d, slot=0x21, tick=0)
    verts = mesh(base)
    slot, n, units = 0x28, 51, SHOVE["DEMI"]
    built = base.mmd.anim.anims[base.mmd.anim.table[slot]]
    if int.from_bytes(built[:2], "little") & 0x7FFF != n:
        sys.exit(f"DEMI {slot:#04x}: the build's slot is not {n} ticks long")
    head = [DEMI_KEYS[0]] + [(t + 1, v) for t, v in DEMI_KEYS[1:]]
    rigs = [demi_hit_pose(base, hermite(DEMI_KEYS, t), hermite(head, t), hermite(DEMI_DIP, t), hermite(DEMI_FLAP, t))
            for t in range(n)]
    root = [[0, 0, 0, 0, 0, shove(units, 11, t)] for t in range(n)]
    p = write(Path(out) / "demi_hit_front.frames.json", base, rigs,
              "DemiDevimon's hit_front (slot 0x28): a recoil in the air, tipped back 24 degrees about his body on tick "
              "4, wings swept forward then flapping to catch himself, claws swinging, ears flung back, a 40-unit dip "
              f"and a bob, back in his hover by tick 33 of 51; a {units:.0f}-unit shove easing out by tick 11 "
              "(Patamon's knock-down threw him 200 up and back and forth)", root=root)
    report(p, base, rigs, verts, root)
    return [p]


# ---------------------------------------------------------------- Tapirmon's techs: hops where the root travels
TAPI_TECH_SLOTS = (0x2E, 0x2F, 0x31, 0x32, 0x33, 0x35)   # 0x30 Muscle Charge (35-unit drift), 0x34 (16) left as built
MOVE = 2.0        # units a tick: the root travels
DRIFT = 30.0      # a run of travel shorter than this (feet down, no jump in the template) is dropped: he stays put
HOP_TICKS = 9     # a long run is split into hops of about this many ticks, cut where the template is on the ground
MIN_HOP = 5       # ticks
AIR = 8.0         # the template is airborne when its lowest point is this high (scaled to Tapirmon)
# encoder precision of these files (twice the default): at the build's (x1) the six re-encoded slots grew 4.6 KB and
# put the MMD over the PS1 budget; at this 1.3 KB (the hits save 2.7)
TAPI_TECH_TOL = {"rot": 12.0, "loc": 2.0}


def posed(base, vals):
    """The rig in one tick's frame values (bones 1..n-1; the scale dropped: a frames file holds none)."""
    r = base.copy()
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), (4096, 4096, 4096))
                                                          for v in vals[1:]]
    mats = M.world_matrices(base.skel, pose)
    r.R = [np.array(m, float) for m, _ in mats]
    r.T = [np.array(t, float) for _, t in mats]
    return r


def plan_hops(root, up):
    """Hops [(start, end)] (takeoff and landing ticks) over the root's travel; `up` per tick: how high the template
    is (scaled). Runs of travel (gaps of a tick, or where the template stays in the air, bridged); a run under DRIFT
    units with the template on the ground is dropped; a long run is cut into hops of about HOP_TICKS at ticks where the
    template is down (never inside one of its jumps)."""
    n = len(root)
    step = [0.0] + [math.hypot(root[t][0] - root[t - 1][0], root[t][2] - root[t - 1][2]) for t in range(1, n)]
    moving = [s > MOVE for s in step]
    runs, t = [], 1
    while t < n:
        if not moving[t]:
            t += 1
            continue
        a = t
        while t < n and moving[t]:
            t += 1
        runs.append([a, t - 1])
    merged = []
    for r in runs:
        if merged:
            gap = range(merged[-1][1] + 1, r[0])
            if len(gap) <= 1 or all(up[g] >= AIR for g in gap):
                merged[-1][1] = r[1]
                continue
        merged.append(r)
    hops = []
    for a, b in merged:
        dist = sum(step[a:b + 1])
        if dist < DRIFT and max(up[a - 1:b + 1]) < AIR:
            continue
        s, e = a - 1, b
        # first where the template lands from a jump of its own (a hop ends with it), then the longer pieces split by
        # time at ticks where it is down
        pts = [s]
        for c in range(s + 1, e):
            if up[c - 1] >= AIR > up[c] and c - pts[-1] >= MIN_HOP and e - c >= MIN_HOP:
                pts.append(c)
        pts.append(e)
        out = [pts[0]]
        for p0, p1 in zip(pts, pts[1:]):
            k = max(1, round((p1 - p0) / HOP_TICKS))
            for i in range(1, k):
                want = p0 + (p1 - p0) * i / k
                down = [c for c in range(p0 + MIN_HOP, p1 - MIN_HOP + 1) if up[c] < AIR and abs(c - want) <= 3]
                if down:
                    out.append(min(down, key=lambda c: abs(c - want)))
            out.append(p1)
        pts = sorted(set(out))
        # a piece that only shuffles (under DRIFT, the template down) stays put instead of hopping
        hops += [[p, q] for p, q in zip(pts, pts[1:]) if sum(step[p + 1:q + 1]) >= DRIFT or max(up[p:q + 1]) >= AIR]
    for i, h in enumerate(hops):   # at least MIN_HOP ticks: earlier takeoff / later landing where there is room
        lo = hops[i - 1][1] if i else 0
        while h[1] - h[0] < MIN_HOP and h[0] > lo:
            h[0] -= 1
        hi = hops[i + 1][0] if i + 1 < len(hops) else n - 1
        while h[1] - h[0] < MIN_HOP and h[1] < hi:
            h[1] += 1
    return [tuple(h) for h in hops], step


# per species: the tech slots, the parts hanging from the root (lifted and pitched together), the bones whose origins
# average to the pitch's centre, the folds of a hop ((bones, degrees about x at the top of the hop: - swings a hanging
# leg forward)), the encoder precision, and who the template is (for the notes)
HOP_SPECS = {
    "TAPI": dict(name="Tapirmon", slots=TAPI_TECH_SLOTS, body=(1, 2, 7, 12), centre=(1, 12), tol=TAPI_TECH_TOL,
                 folds=[((17, 19), -32.0), ((2, 7), 28.0), ((15, 16), -14.0)], tmpl="Elecmon"),
    # Gizamon (Betamon's plan): b16 body -> b17 head, b2-b3-b4 / b6-b8-b9 hind legs, b12-b13 / b14-b15 front legs,
    # b10-b11 tail; slot 0x33 (tech 12, Betamon's 0x2E timing): Betamon leaps 340 in two ticks (136 high);
    # Gizamon's DW2 clip stood on the floor and slid it
    "GIZA": dict(name="Gizamon", slots=(0x33,), body=(2, 6, 10, 12, 14, 16, 17), centre=(16,), tol=None,
                 folds=[((12, 14), -30.0), ((2, 6), 28.0), ((10,), 10.0)], tmpl="Betamon"),
    # (agent T, 2026-11-19) Fire Tower (tech 0, Agumon's timing) on Veemon's slot 0x31 and Gazimon's 0x33: Agumon
    # leaps ~100 high over ticks 8-19 and hops back at 27-28, the DW2 cast clips stood and slid the 164 units. Their
    # clips scale bones as they play (Veemon's forearms b16 / b18 20 %, Gazimon's front leg b10 52 %), so these keep
    # the slot's own scale per tick ("keep_scale": the file's "scale_frames"; the builder takes it).
    # Veemon (Agumon's plan): b1 hips, b2-b5-b6 / b7-b8-b9 legs, b10 tail, b13 chest, all from the root; a hop folds
    # the thighs up and the shins back, the tail up a little.
    "VEEM": dict(name="Veemon", slots=(0x31,), body=(1, 2, 7, 10, 13), centre=(1, 13), tol=None, keep_scale=True,
                 folds=[((2, 7), -34.0), ((5, 8), 50.0), ((10,), 10.0)], tmpl="Agumon"),
    # Gazimon (four legs, Gabumon's plan): b24 chest (head b1, front legs b6-b7-b8 / b9-b10-b11), b12 hips (tail
    # b13-b15, hind legs b16-b19 / b20-b23); front legs forward, hind legs back, as Tapirmon's
    "GAZI": dict(name="Gazimon", slots=(0x33,), body=(12, 24), centre=(12, 24), tol=None, keep_scale=True,
                 folds=[((6, 9), -30.0), ((16, 20), 28.0), ((13,), 10.0)], tmpl="Agumon",
                 # agent Z (2026-11-22): his clip pressed the front-left paw 28 under the floor after the first hop
                 # (t18-23) and the hind feet 11-14 in the crouch before it (t4-8), beyond the stance's own depth (with
                 # the paws turned by species.json "mesh_turn", species_mesh_turn.py, as the game now draws them):
                 # those legs are lifted by two-bone IK just enough (the foot keeping its turn, the lift eased over
                 # FLOOR_EASE ticks each side); unscaled legs only (b10 is scaled by the clip)
                 floor_legs=[(6, 7, 8), (16, 17, 19), (20, 21, 23), (13, 14, 15)],
                 # (the precision GAZI's build gives its techs, x8: written into the file so that a splice
                 # (species_slot_splice.py, x1) encodes it as a rebuild does; T's file had none and went in by a rebuild)
                 tol_out={"rot": 24.0, "loc": 4.0, "scale": 160.0}),
}
FLOOR_EASE = 2   # ticks a floor_legs lift eases in / out (cos^2), never under the need


def tapi_techs(d, out):
    return hop_techs(d, out, "TAPI")


def giza_techs(d, out):
    return hop_techs(d, out, "GIZA")


def hop_techs(d, out, stem):
    spec = HOP_SPECS[stem]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import species_anim_check as C
    root_dir = Path(__file__).resolve().parents[2]
    base = Rig(d, slot=0x21, tick=0)
    verts = mesh(base)
    meta = json.loads((Path(d) / f"{base.stem}.json").read_text())
    types = M.load_types(root_dir / "games/dw1")
    tm = C.retail_model(root_dir / "games/dw1", root_dir / "work/dw1/disks/us", types, meta["template"])
    ours, _ = C.species_model(Path(d).parent, base.stem)
    scale = ours.height / tm.height
    paths = []
    for slot in spec["slots"]:
        i = slot - 0x2E
        blob = base.mmd.anim.anims[base.mmd.anim.table[slot]]
        n = int.from_bytes(blob[:2], "little") & 0x7FFF
        sim = A.play(blob, base.n, ticks=n, keep_root=True)
        root = [[float(x) for x in fr[0][6:9]] for fr in sim]
        if any(abs(x) > 0.5 for fr in sim for x in fr[0][3:6]):
            sys.exit(f"{stem} {slot:#04x}: the root turns (not handled)")
        tc = tm.clip(0x2E + meta["tech_positions"][i])
        up = [max(0.0, -float(tc["world"][min(t, tc["ticks"] - 1), :, 1].max())) * scale for t in range(n)]
        hops, step = plan_hops(root, up)
        on = set()
        for s, e in hops:
            on |= set(range(s + 1, e + 1))
        new_root, x, z = [], 0.0, 0.0
        for t in range(n):
            if t in on:
                x += root[t][0] - root[t - 1][0]
                z += root[t][2] - root[t - 1][2]
            new_root.append([0.0, 0.0, 0.0, x, 0.0, z])
        lift, pitch, tuck = [0.0] * n, [0.0] * n, [0.0] * n
        desc = []
        for s, e in hops:
            dist = math.hypot(root[e][0] - root[s][0], root[e][2] - root[s][2])
            path = sum(step[s + 1:e + 1])
            H = min(95.0, max(18.0, 0.25 * path, 0.8 * max(up[s:e + 1])))
            back = root[e][2] - root[s][2] > 0     # travelling backward (+z)
            amp = min(12.0, max(2.5, 0.12 * H)) * (-0.5 if back else 1.0)
            fold = min(1.0, (e - s) / 8.0)     # a short hop folds the legs less (no one-tick pops)
            for t in range(s, e + 1):
                u = (t - s) / (e - s)
                lift[t] = max(lift[t], H * 4 * u * (1 - u))
                # the pitch and the leg fold start and stop smoothly (sin^2 envelopes)
                pitch[t] = -amp * math.sin(2 * math.pi * u) * math.sin(math.pi * u)
                tuck[t] = fold * math.sin(math.pi * u) ** 2
            desc.append(f"t{s}-{e} {path:.0f} units, {H:.0f} high")
        dropped = sum(step[t] for t in range(1, n) if t not in on)
        body = spec["body"]
        # a frames file holds no scale: a slot that scales bones a little (Tapirmon's 0x33 stretches his legs 4.6 %
        # over ticks 1-9) loses it; one that scales them a lot (Veemon's Fire Tower forearms 20 %, Gazimon's 52 %)
        # is not for this tool
        sc = max((abs(x - 4096) for fr in sim for v in fr[1:] for x in v[0:3]), default=0.0)
        # "keep_scale" (agent T): the slot's own scale per tick goes into the file ("scale_frames"), as it played
        scale_frames = [[[round(x) for x in v[0:3]] for v in fr[1:]] for fr in sim] if spec.get("keep_scale") else None
        if sc > 300 and scale_frames is None:
            sys.exit(f"{stem} {slot:#04x}: bones scale up to {sc / 40.96:.0f} % in this slot (a frames file holds none)")
        if sc > 1 and scale_frames is None:
            print(f"  {stem} {slot:#04x}: its bone scale (up to {sc / 40.96:.1f} %) dropped")
        rigs = []
        for t in range(n):
            r = posed(base, sim[t])
            if lift[t] or pitch[t] or tuck[t]:
                c = sum(r.T[b] for b in spec["centre"]) / len(spec["centre"])
                turn_set(r, body, rot(X, pitch[t]), c)
                for bones, deg in spec["folds"]:     # front legs reach forward, hind legs trail back
                    for b in bones:
                        r.rotate(b, rot(X, deg * tuck[t]))
                move_set(r, body, (0.0, -lift[t], 0.0))
            rigs.append(r)
        legs_lifted = floor_legs(base, verts, rigs, spec, root_dir) if spec.get("floor_legs") else set()
        frames = [posed(base, fr).frame() if not (lift[t] or pitch[t] or tuck[t] or t in legs_lifted)
                  else rigs[t].frame() for t, fr in enumerate(sim)]
        name = f"{stem.lower()}_tech_{slot:02x}"
        p = write(Path(out) / f"{name}.frames.json", base, rigs,
                  f"{spec['name']}'s technique slot {slot:#04x} (tech {meta['techs'][i]}): the build's own motion (DW2 "
                  f"cast clip on {spec['tmpl']}'s timing) with the travel of {spec['tmpl']}'s root track made into hops: "
                  f"{'; '.join(desc)} (the root keeps the template's path while he is in the air; {dropped:.0f} units "
                  "of drift with the feet down dropped), the body arcing up and pitching with the hop, the legs tucked",
                  root=new_root, frames=frames, tol=spec["tol"] or spec.get("tol_out"), scale_frames=scale_frames)
        low = [lowest(r, verts) for r in rigs]
        print(f"{Path(p).name}: {n} ticks, hops {', '.join(desc) or 'none'}; travel {sum(step):.0f} -> "
              f"{sum(step) - dropped:.0f} (end {root[-1][2]:+.0f} -> {new_root[-1][5]:+.0f}); lowest {max(low):.1f} at "
              f"t{int(np.argmax(low))}")
        paths.append(p)
    return paths


# Keramon's finisher (slot 0x35, tech 0x47; agent Z, 2026-11-22, the user: "fix please" to the leftovers): the builder
# squeezes the glTF's bs01 into Patamon's 21 ticks with the strike on Patamon's frame 10, so he crouched over ticks 1-4,
# held it to 8 and sprang up into the arms-flung pose in one tick (t9: the fastest joint 294 units, 200 the tick after,
# 30 before; two one-tick pops in species_anim_check) and hurried back into the stance at 120 a tick. RETIME re-plays
# the built slot on a new clock (per new tick the old tick it shows, linear between the knots; local turns slerped,
# offsets blended): the same crouch, a coil held a tick longer, the spring spread over ticks 7-9 and speeding up into
# the flung pose on tick 9 (frame 10, as built: the strike where it was), the follow-through as built, an unhurried
# return from tick 14. Length (21), root (none) and the sound cue (frame 11) are kept; the jaw is left at the stance's
# (the mouth pass opens it again). Made from the build the builder made (the 11-19 20:15 KERA: work/out/
# backup_species_20261122_leftovers/KERA), not from a live MMD that already has this file in 0x35:
#   py -3.11 -P -E work/tools/rookie_fixes.py work/out/backup_species_20261122_leftovers work/species kera_finisher
RETIME = {"KERA": dict(slot=0x35, name="kera_finisher", knots=[(0, 0), (4, 4), (7, 8), (8, 8.36), (9, 8.97), (10, 9.63),
                                                              (11, 10.3), (12, 11.2), (13, 12.5), (14, 15), (20, 20)])}


def _q_of(m):
    import hit_falls as HF
    return HF.m2q(np.asarray(m, float))


def retime(d, out, stem):
    import hit_falls as HF
    spec = RETIME[stem]
    base = Rig(d, slot=0x21, tick=0)
    meta = json.loads((Path(d) / f"{base.stem}.json").read_text())
    slot = spec["slot"]
    blob = base.mmd.anim.anims[base.mmd.anim.table[slot]]
    n = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, base.n, ticks=n, keep_root=True)
    if any(abs(x) > 0.5 for fr in sim for x in fr[0][3:9]) or any(abs(x - 4096) > 1 for fr in sim for v in fr[1:]
                                                                    for x in v[0:3]):
        sys.exit(f"{stem} {slot:#04x}: root motion or bone scale in the slot (not handled)")
    ks = spec["knots"]
    if ks[0] != (0, 0) or ks[-1] != (n - 1, n - 1):
        sys.exit(f"{stem} {slot:#04x}: the knots must start at (0, 0) and end at ({n - 1}, {n - 1})")
    quats = [[_q_of(M.rot_matrix(*v[3:6])) for v in fr[1:]] for fr in sim]
    for t in range(1, n):   # one sign tick to tick
        for b in range(base.n - 1):
            if np.dot(quats[t][b], quats[t - 1][b]) < 0:
                quats[t][b] = -quats[t][b]
    jaw = (meta.get("mouth") or {}).get("jaw")
    st = [list(v) for v in Rig(d, slot=0x21, tick=0).values]
    frames, olds = [], []
    for t in range(n):
        o = next(o0 + (o1 - o0) * (t - t0) / (t1 - t0) for (t0, o0), (t1, o1) in zip(ks, ks[1:]) if t0 <= t <= t1)
        i = min(int(o), n - 2)
        f = o - i
        olds.append(round(o, 2))
        row = []
        for b in range(base.n - 1):
            q0, q1 = quats[i][b], quats[i + 1][b]
            th = math.acos(min(1.0, abs(float(np.dot(q0, q1)))))
            q = q0 if th < 1e-6 else (math.sin((1 - f) * th) * q0 + math.sin(f * th) * q1) / math.sin(th)
            rot = A.decompose_f(HF.q2m(q), (0, 0, 0))[3:6]
            loc = [sim[i][b + 1][6 + c] + (sim[i + 1][b + 1][6 + c] - sim[i][b + 1][6 + c]) * f for c in range(3)]
            row.append([float(x) for x in rot] + [float(x) for x in loc])
        if jaw:
            row[jaw - 1] = list(st[jaw - 1])
        frames.append(row)
    frames[0], frames[-1] = [list(v) for v in st], [list(v) for v in st]
    note = (f"{meta.get('name', stem)}'s finisher (slot {slot:#04x}, {n} ticks as built): the built slot (the glTF's "
            f"clip on the template's timing) re-played on a new clock, per tick the built tick shown {olds}: the crouch, "
            "a held coil, the spring spread over ticks 7-9 into the flung pose on tick 9 (frame 10, the strike where it "
            "was), "
            "the follow-through, an unhurried return into the battle stance; the jaw at the stance's (the mouth pass "
            "opens it)")
    p = write(Path(out) / f"{spec['name']}.frames.json", base, None, note, frames=frames)
    print(f"{Path(p).name}: {n} ticks; built ticks shown {olds}")
    return [p]


def kera_finisher(d, out):
    return retime(d, out, "KERA")


def floor_legs(base, verts, rigs, spec, root_dir):
    """In place (agent Z): each spec["floor_legs"] leg (a, b, c) whose foot goes deeper under the floor than in the
    stance is lifted by two-bone IK (c raised, the knee on its side, the foot's turn kept), the lift eased over
    FLOOR_EASE ticks each side; the mesh as the game draws it (species.json "mesh_turn"). Returns the ticks changed."""
    import species_mesh_turn as SMT
    vv = SMT.turn_bone_verts(verts, base.skel, SMT.specs_of(root_dir / "work/species/species.json", base.stem))
    changed = set()
    for a, b, c in spec["floor_legs"]:
        sub = set(base.subtree(c))
        floor = max(0.0, lowest(base, vv, sub)) + 0.5   # the foot's own stance depth (y down)
        need = [max(0.0, lowest(r, vv, sub) - floor) for r in rigs]
        n = len(rigs)
        up = [max(need[k] * math.cos(min(1.0, abs(t - k) / FLOOR_EASE) * math.pi / 2) ** 2 for k in range(n))
              for t in range(n)]
        up[0] = up[-1] = 0.0
        for t, r in enumerate(rigs):
            if up[t] > 0.05:
                for _ in range(3):   # the knee's swing moves the foot's lowest point a little: until it holds
                    Rf = r.R[c].copy()
                    r.ik(a, b, c, r.T[c] - np.array([0.0, up[t], 0.0]), r.T[b] - (r.T[a] + r.T[c]) / 2)
                    r.rotate(c, Rf @ r.R[c].T)
                    up[t] = max(0.0, lowest(r, vv, sub) - floor) if lowest(r, vv, sub) > floor + 0.5 else 0.0
                    if up[t] <= 0.05:
                        break
                changed.add(t)
        print(f"  leg {a}-{b}-{c}: deepest {max(need):.1f} under its stance depth ({floor:.1f}) at t{need.index(max(need))}"
              f" -> {max(max(0.0, lowest(r, vv, sub) - floor) for r in rigs):.1f}; lifted on {sorted(t for t in changed)}")
    return changed


def veem_techs(d, out):
    return hop_techs(d, out, "VEEM")


def gazi_techs(d, out):
    return hop_techs(d, out, "GAZI")


JOBS = {"veem_hits": veem_hits, "veem_laser": veem_laser, "tapi_hits": tapi_hits, "kera_hits": kera_hits,
        "demi_hit": demi_hit, "tapi_techs": tapi_techs, "giza_techs": giza_techs,
        "veem_techs": veem_techs, "gazi_techs": gazi_techs, "kera_finisher": kera_finisher}
ASK = ("giza_techs", "veem_techs", "gazi_techs",   # only when named (made from the builds of 2026-11-19 17:50)
       "kera_finisher")   # (agent Z: from work/out/backup_species_20261122_leftovers, see RETIME)


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__ or "usage: rookie_fixes.py <work/out/species> <work/species> [JOB ...]")
    build, out = Path(a[0]), Path(a[1])
    jobs = a[2:] or [j for j in JOBS if j not in ASK]   # GIZA's, VEEM's / GAZI's techs: ask for them
    for j in jobs:
        stem = j.split("_")[0].upper()
        JOBS[j](build / stem, out)


if __name__ == "__main__":
    main()
