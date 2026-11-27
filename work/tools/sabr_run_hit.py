# SaberLeomon's walk, run, front hit and daze loop, made on his own skeleton (agent AF, 2026-11-24). The user, playing
# g11_play (11-22): "saberleomon run looks a bit stale from above", "the hit animation of saberleomon doesnt look like a
# hit", "and the walk isnt good of saberleomon", "he lands on his side sometimes when hit, just like the issue we had
# with metalgarurumon", "his body floats when poisoned". Notes: work/out/sabr_run_hits_20261124/notes_af.md.
#   py -3.11 -P -E work/tools/sabr_run_hit.py make  [--species-dir DIR] [--source-dir DIR] [--out-dir DIR] [SLOT ...]
#   py -3.11 -P -E work/tools/sabr_run_hit.py check [--species-dir DIR] [--source-dir DIR] [--out-dir DIR] [SLOT ...]
# make (default slots 0x04 0x02 0x28 0x0E) writes work/species/sabr_gallop / sabr_walk_cat / sabr_hit_rear_fall /
# sabr_stun_grounded .frames.json (dw1_new_species.py --slot-frames format; species.json SABR "slot_frames" 0x04 / 0x24,
# 0x02 / 0x23, 0x28, 0x0E; "slot_same" 0x03 = 0x02 and 0x0F-0x12 / 0x22 = 0x0E). `make 0x03` writes a weary walk of
# its own (sabr_slow_walk_cat, ~2.1 KB) that is NOT used: it does not fit the PS1 buffer. A re-run reproduces them
# byte for byte: they depend only on the
# battle stance (0x21 tick 0) and the mesh of --species-dir (default work/out/species/SABR; the primitives the model
# still has: the shoulder blades species_mesh_drop.py removed are left out) and on the root records and sound cues
# of the slots as built before (--source-dir, default the backup work/out/backup_species_20261124_sabr_run/SABR,
# which must stay).
# check puts each file through the builder's encoder and mouth pass over the slot as built before (as a rebuild and
# species_slot_splice.py do), plays it as the game would and prints before / after: size, the deepest point, each
# paw's slide while on the floor, the trunk's, head's and tail's turns, the bob, and (hit) the knock-back and pose.
#
# What was wrong [V, measured on the 11-22 g11_play build's slots, identical in the 11-23 / 11-24 dirs]:
# - The walks and the run were DW2's own SaberLeomon clips retargeted "plain" (SABR.json retarget_choice): only the
#   leg bones and a root bob moved. Chest, hips, neck, head and tail held exactly one pose every tick (0.0 degrees of
#   yaw, pitch or roll in all three loops), so from above the trunk, the big mane and the tail were one rigid plank
#   that bobbed. The paws went up to 78 (run) / 84 (walk) / 87 (slow walk) units under the floor and the mane 59; the
#   run's body sank 61 below the stance (hunched, short legs). Paws slid 26-77 units a tick while on the floor.
# - The front hit (0x28, hit_falls.py "roll"): from the stance he tipped over sideways onto his side on ticks 1-5 and
#   lay still to tick 24, propped on a shoulder-blade tip with the trunk ~205 over the floor (hovering 117-150 up once
#   the blades were dropped). No recoil: nothing snapped back, nothing showed where the blow came from. In game every
#   hit on him was 0x28 (183 of 183, agent AE's Mega Cup runs: STD_handleHitReaction plays 0x28 when the attacker is
#   within 90 degrees of his facing, 0x29 from behind).
# - The stun / condition loop (0x22 = 0x0E-0x12): the mane on the floor, the rump up, the hind paws 138-174 in the air.
#
# The gaits (posed in model space: x his left, y down, he faces -z; bones turned about their joints, legs by
# two-bone IK, dw1_roof_anims.Rig): his stance squared up first (the battle stance is turned 7-9 degrees to his
# right with the left fore paw leading; every trunk / neck / head / tail bone keeps its pitch, loses its yaw and
# roll: his meshes are mirror-symmetric in their own frames, so that is straight ahead), paws turned straight ahead
# and flat. Each loop keeps the slot's length, root records (the game moves him by them: walk 240 units a 16-tick
# loop, run 610 a 14-tick loop) and footstep sounds: every paw touches down on the tick of its sound (as Garurumon's,
# agent Z's walk_plant.py order) and stays on its spot on the floor (root motion taken out) until it lifts.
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

ROOT = Path(__file__).resolve().parents[2]
SPECIES = ROOT / "work/out/species/SABR"
SOURCE = ROOT / "work/out/backup_species_20261124_sabr_run/SABR"
OUT = ROOT / "work/species"
X, Y, Z = np.eye(3)
TORSO, HIPS, NECK, HEAD, JAW = 1, 11, 2, 23, 3
TAIL = (12, 13, 14)
FORE = ((1, (5, 6, 7)), (-1, (8, 9, 10)))            # side (+1 his left, +x), (shoulder, elbow, wrist / paw)
HIND = ((1, (15, 16, 17, 18)), (-1, (19, 20, 21, 22)))   # (haunch, knee, hock, ankle / foot); IK on knee-hock-ankle
PAWS = (7, 10, 18, 22)
SQUARED = (TORSO, NECK, HEAD, HIPS) + TAIL
MARGIN = 1.5      # a planted paw's lowest point this far above the floor (the encoder's error must not sink it)
HEAD_MARGIN = 4.0  # the mane's lowest point no closer to the floor than this (it reaches to 2.4 above it standing)


# ----------------------------------------------------------------------------------------------------- the body
def used_mesh(rig):
    """Per bone: the vertices its primitives use, in its own frame (None: no mesh). The shoulder blades
    species_mesh_drop.py removed leave their tip vertices in the pool unused: left out here."""
    out = []
    for o, _ in rig.skel:
        if o < 0:
            out.append(None)
            continue
        ob = rig.mmd.tmd.objects[o]
        idx = sorted({i for p in M.decode_prims(ob["prims"]) for i in p["verts"]})
        out.append(np.array([struct.unpack_from("<3h", rig.mmd.tmd.vpool, (ob["v_index"] + j) * 8) for j in idx], float)
                   if idx else None)
    return out


def square_R(R):
    """The rotation with R's pitch (its local -z's climb) and no yaw or roll."""
    f = R @ np.array([0.0, 0.0, -1.0])
    p = math.atan2(-f[1], math.hypot(f[0], f[2]))
    c1 = np.array([0.0, math.cos(p), -math.sin(p)])     # local +y (down) in the world
    c2 = np.array([0.0, math.sin(p), math.cos(p)])      # local +z (back)
    return np.column_stack([np.cross(c1, c2), c1, c2])


def low_of(r, verts, bones):
    return max(float((verts[b] @ r.R[b].T + r.T[b])[:, 1].max()) for b in bones if verts[b] is not None)


class Body:
    def __init__(self, species_dir):
        self.stance = Rig(species_dir, slot=0x21, tick=0)
        st = self.stance
        if st.stem != "SABR":
            sys.exit(f"{st.stem}: made for SaberLeomon's bones")
        self.verts = used_mesh(st)
        sq = st.copy()
        for b in SQUARED:
            sq.rotate(b, square_R(sq.R[b]) @ sq.R[b].T)
        self.sq = sq
        # planted paws: straight ahead (the stance's turn without its yaw) and flat (the turn about x / z, within 20
        # degrees, that rests the most of the sole on the floor); joint height so the sole is MARGIN above the floor
        self.plant_R, self.drop = {}, {}
        for b in PAWS:
            R0 = square_yaw(sq.R[b])
            v = self.verts[b]

            def flat(pq):
                R = axis_rot(X, pq[0]) @ axis_rot(Z, pq[1]) @ R0
                y = np.sort((v @ R.T)[:, 1])[::-1][:6]
                return float((y[0] - y).mean()) + 0.01 * (abs(pq[0]) + abs(pq[1]))
            best = min(((p, q) for p in range(-20, 21, 2) for q in range(-20, 21, 2)), key=flat)
            R = axis_rot(X, best[0]) @ axis_rot(Z, best[1]) @ R0
            self.plant_R[b] = R
            self.drop[b] = float((v @ R.T)[:, 1].max())
        self.head_low = low_of(sq, self.verts, sq.subtree(NECK))
        # the battle stance's own paws: how far each sole hangs under its joint
        self.drop_stance = {b: float((self.verts[b] @ st.R[b].T)[:, 1].max()) for b in PAWS}
        self.head_stance = low_of(st, self.verts, st.subtree(NECK))   # the mane's lowest point standing (-1.8)


def square_yaw(R):
    f = R @ np.array([0.0, 0.0, -1.0])
    return axis_rot(Y, -math.degrees(math.atan2(-f[0], -f[2]))) @ R


def slot_parts(source, slot):
    """(frame count, root x / y / z per tick, sound ticks) of the slot as built before (--source-dir)."""
    meta = json.loads((source / "SABR.json").read_text())
    mmd = M.Mmd.parse((source / "SABR.MMD").read_bytes())
    blob = mmd.anim.anims[mmd.anim.table[slot]]
    a = M.decode_anim(blob, meta["bone_count"])
    fc = a["head"] & 0x7FFF
    sim = A.play(blob, meta["bone_count"], ticks=fc, keep_root=True)
    root = np.array([fr[0][6:9] for fr in sim], float)
    sounds = [(o[1] & 0xFFF) - 1 for o in a["ops"] if o[0] == "sound"]   # frame f plays on tick f - 1
    return fc, root, sounds


# ------------------------------------------------------------------------------------------- periodic curves
def loop_curve(keys, t, P):
    """A smooth periodic curve through [(tick, value), ...] (period P ticks): Catmull-Rom on the wrapped keys."""
    ks = sorted(((k % P), v) for k, v in keys)
    if len(ks) == 1:
        return ks[0][1]
    ext = [(k - P, v) for k, v in ks] + ks + [(k + P, v) for k, v in ks]
    x = t % P
    i = max(j for j in range(1, len(ext) - 2) if ext[j][0] <= x)
    (x0, v0), (x1, v1), (x2, v2), (x3, v3) = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
    m1 = (v2 - v0) / (x2 - x0) * (x2 - x1)
    m2 = (v3 - v1) / (x3 - x1) * (x2 - x1)
    u = (x - x1) / (x2 - x1)
    return ((2 * u ** 3 - 3 * u ** 2 + 1) * v1 + (u ** 3 - 2 * u ** 2 + u) * m1
            + (-2 * u ** 3 + 3 * u ** 2) * v2 + (u ** 3 - u ** 2) * m2)


def wave(amp, peak, t, P):
    """amp at tick `peak`, -amp half a loop later."""
    return amp * math.cos(2 * math.pi * (t - peak) / P)


def smooth01(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


# ----------------------------------------------------------------------------------------------------- gaits
# Per gait (the slot it replaces): touch-down tick and time on the floor per paw (fore / hind, side), the paws' home
# spots (x out from the middle, z ahead (-) of the shoulder / knee joint) and swing (lift, a reach past the landing
# spot, how far the paw first carries on backward, the curl of the paw), and the body's periodic keys:
# cy / hy chest / hips up-down (+ down), cz / hz forward-back (+ back), cp / hp pitch (+ nose up: hips nose up =
# rump down), yaw (+ to his right) and roll (+ leaning to his right) as waves (amplitude, tick of the peak); head
# and neck keys and how much of the chest's turn they take back; the tail's sideways wave down its three bones.
GAITS = {
    # The run (0x04; 0x24 the battle run plays the same stored animation): a big cat's rotary gallop on Garurumon's
    # timing. His root surges 85 a tick on ticks 6-10 and drags 24-29 on 10-14: the hind paws land on 5 / 6 (the
    # sounds of frames 6 / 7) and push him into an extended flight (fore paws reaching far ahead, hind paws kicked
    # out behind, spine straight, nose up), the fore paws land on 10 / 12 (frames 11 / 13) and take the weight (chest
    # down, spine flexing), push off, and he flies gathered (all four paws under him, back arched) to the hind paws'
    # landing. The shoulders and the hips swing against each other once a loop, the trunk banks, the mane bobs a
    # beat behind the chest, the tail streams and swings with the follow-through of a whip.
    0x04: dict(name="gallop", raise_c=22.0, raise_h=4.0,
               feet={("F", -1): (10.0, 2.6), ("F", 1): (12.0, 2.9), ("H", 1): (5.0, 2.0), ("H", -1): (6.0, 1.7)},
               fore=dict(x=74.0, z=-30.0, lift=66.0, reach=32.0, kick=8.0, curl=14.0, ext=-12.0, pole=(0.2, -0.1, 1.0)),
               hind=dict(x=58.0, z=25.0, lift=54.0, reach=24.0, kick=16.0, curl=10.0, ext=-6.0, pole=(0.15, -0.6, 1.0)),
               cy=[(0, 6), (1.5, -11), (3, -20), (4.5, -14), (5.5, -6), (7, -14), (8.5, -22), (10, -8), (11.3, 8),
                   (12.5, 14), (13.5, 11)],
               hy=[(0, -8), (1.5, -14), (3, -17), (4.5, -6), (5.5, 8), (6.5, 14), (7.5, 3), (8.5, -8), (10, -14),
                   (11.5, -17), (12.5, -14), (13.5, -11)],
               cz=[(0, 4), (3, 8), (5, 4), (7, -6), (8.5, -12), (10, -10), (12, -4), (13, 2)],
               hz=[(0, -4), (3, -8), (5, -6), (6.5, 2), (7.7, 10), (8.5, 12), (10, 8), (12, 2), (13, -1)],
               cp=[(0, -2), (2, -5), (4, -3), (5.5, 2), (7, 6), (8.5, 5), (10, 0), (11.5, -6), (13, -4)],
               hp=[(0, -2), (2, 4), (4, 6), (5.5, 4), (7, 0), (8.5, -6), (10, -6), (11.5, -6), (13, -4)],
               cyaw=(8.0, 11.5), hyaw=(-8.0, 11.5), croll=(4.0, 11.5), hroll=(-3.5, 11.0),
               head=dict(yaw_keep=0.35, pitch_keep=0.4, roll_keep=0.5, yaw=(4.0, 1.0),
                         pitch=[(0, 3), (2, 10), (4, 5), (6, -3), (8, -6), (10, -3), (11.5, -13), (13, -5)]),
               tail=dict(amp=(8.0, 11.0, 14.0), lag=(1.5, 3.0, 4.5), peak=11.0,
                         pitch=[(0, 4), (3, 8), (6, 0), (8.5, -8), (11, -4)])),
    # The walk (0x02; 0x23 the battle walk plays the same stored animation): a lion's heavy, rolling walk, one paw
    # at a time (right hind, right fore, left hind, left fore on ticks 3 / 6 / 10 / 14, the sounds of frames 4 / 7 /
    # 11 / 15), each on the floor 62% of the loop. The shoulder over the planted fore paw rises and the chest rolls
    # off the swinging one; shoulders and hips swing side to side a quarter loop apart (a wave down the spine); the
    # head hangs a little low, swings back against the shoulders and nods on each fore step; the tail sways lazily.
    0x02: dict(name="walk_cat", raise_c=4.0, raise_h=0.0,
               feet={("H", -1): (3.0, 9.9), ("F", -1): (6.0, 9.9), ("H", 1): (10.0, 9.9), ("F", 1): (14.0, 9.9)},
               fore=dict(x=80.0, z=-22.0, lift=40.0, reach=12.0, kick=4.0, curl=10.0, ext=-6.0, pole=(0.2, -0.1, 1.0)),
               hind=dict(x=60.0, z=20.0, lift=32.0, reach=8.0, kick=6.0, curl=6.0, ext=-4.0, pole=(0.15, -0.6, 1.0)),
               cy=[(3, -4), (7, 3), (11, -4), (15, 3)],
               hy=[(0, -3), (3.5, 3), (8, -3), (11.5, 3)],
               cz=[(0, 0)], hz=[(0, 0)],
               cp=[(3, 1.5), (7, -1.5), (11, 1.5), (15, -1.5)],
               hp=[(0, -1), (4, 1), (8, -1), (12, 1)],
               cyaw=(5.0, 11.0), hyaw=(5.0, 8.0), croll=(-4.0, 3.0), hroll=(-3.0, 0.0),
               head=dict(yaw_keep=0.7, pitch_keep=0.6, roll_keep=0.7, yaw=(2.5, 13.0),
                         pitch=[(0, -4), (3, -2), (7, -7), (11, -2), (15, -7)]),
               tail=dict(amp=(5.0, 7.0, 9.0), lag=(2.0, 4.0, 6.0), peak=8.0,
                         pitch=[(0, 2), (4, -2), (8, 2), (12, -2)])),
    # The slow walk (0x03; partner.c walks with it when he is tired, hurt, sick or sleepy): the same lion walk, heavier
    # and wearier: the head hung lower and nodding deeper, more roll, lower steps, the tail low and slow (right hind,
    # right fore, left hind, left fore on 2 / 7 / 10 / 14: frames 3 / 8 / 11 / 15).
    0x03: dict(name="slow_walk_cat", raise_c=0.0, raise_h=0.0,
               feet={("H", -1): (2.0, 10.4), ("F", -1): (7.0, 10.4), ("H", 1): (10.0, 10.4), ("F", 1): (14.0, 10.4)},
               fore=dict(x=82.0, z=-22.0, lift=30.0, reach=8.0, kick=2.0, curl=8.0, ext=-5.0, pole=(0.2, -0.1, 1.0)),
               hind=dict(x=60.0, z=20.0, lift=24.0, reach=6.0, kick=4.0, curl=5.0, ext=-3.0, pole=(0.15, -0.6, 1.0)),
               cy=[(3, -3), (8, 5), (11, -3), (15, 5)],
               hy=[(0, -2), (3, 4), (8, -2), (11, 4)],
               cz=[(0, 0)], hz=[(0, 0)],
               cp=[(3, 1), (8, -2), (11, 1), (15, -2)],
               hp=[(0, -1), (4, 1), (8, -1), (12, 1)],
               cyaw=(4.0, 12.0), hyaw=(4.0, 7.0), croll=(-5.5, 3.5), hroll=(-4.0, 0.0),
               head=dict(yaw_keep=0.75, pitch_keep=0.6, roll_keep=0.6, yaw=(2.0, 13.0),
                         pitch=[(0, -10), (3, -8), (8, -14), (11, -8), (15, -14)]),
               tail=dict(amp=(3.0, 5.0, 6.0), lag=(2.5, 5.0, 7.5), peak=8.0, base=-10.0,
                         pitch=[(0, 1), (8, -1)])),
}


class Gait:
    def __init__(self, body, slot, g, source):
        self.body, self.slot, self.g = body, slot, g
        self.fc, root, self.sounds = slot_parts(source, slot)
        self.P = self.fc - 1                     # frame fc is frame 1 again
        self.root = root[:, [0, 2]]              # x, z per tick (no root y in these slots)
        self.D = self.root[self.P] - self.root[0]

    def root_at(self, t):
        k = math.floor(t / self.P)
        u = t - k * self.P
        i = min(int(u), self.P - 1)
        return self.root[i] + (self.root[i + 1] - self.root[i]) * (u - i) + self.D * k

    def speed_at(self, t):   # ground speed (units a tick, + forward) at tick t
        return float(-(self.root_at(t + 0.25)[1] - self.root_at(t - 0.25)[1]) * 2.0)


def pose_trunk(r, g, t, P):
    """Chest and hips (with everything on them) moved and turned about their own joints."""
    cy, hy = loop_curve(g["cy"], t, P) - g["raise_c"], loop_curve(g["hy"], t, P) - g["raise_h"]
    cz, hz = loop_curve(g["cz"], t, P), loop_curve(g["hz"], t, P)
    cp, hp = loop_curve(g["cp"], t, P), loop_curve(g["hp"], t, P)
    cyaw, hyaw = wave(*g["cyaw"], t, P), wave(*g["hyaw"], t, P)
    croll, hroll = wave(*g["croll"], t, P), wave(*g["hroll"], t, P)
    for b, dy, dz, pitch, yaw, roll in ((TORSO, cy, cz, cp, cyaw, croll), (HIPS, hy, hz, hp, hyaw, hroll)):
        Q = axis_rot(Y, yaw) @ axis_rot(Z, -roll) @ axis_rot(X, -pitch)
        r.rotate(b, Q)
        for x in r.subtree(b):
            r.T[x] = r.T[x] + np.array([0.0, dy, dz])
    return dict(cp=cp, hp=hp, cyaw=cyaw, hyaw=hyaw, croll=croll, hroll=hroll)


def pose_head(r, g, t, P, tr):
    h = g["head"]
    yaw = -h["yaw_keep"] * tr["cyaw"] + wave(*h["yaw"], t, P)
    pitch = -h["pitch_keep"] * tr["cp"] + loop_curve(h["pitch"], t, P)
    roll = -h["roll_keep"] * tr["croll"]
    # 40% of it in the neck (the head swings on it), the rest in the head
    for b, share in ((NECK, 0.4), (HEAD, 0.6)):
        r.rotate(b, axis_rot(Y, share * yaw) @ axis_rot(Z, -share * roll) @ axis_rot(X, -share * pitch))


def pose_tail(r, g, t, P, tr):
    tl = g["tail"]
    pitch = loop_curve(tl["pitch"], t, P) + tl.get("base", 0.0)
    for i, b in enumerate(TAIL):
        kid = TAIL[i + 1] if i + 1 < len(TAIL) else None
        d = (r.T[kid] - r.T[b]) if kid is not None else r.R[b] @ r.tip(b)
        side_axis = np.cross(d / np.linalg.norm(d), X)
        side_axis /= np.linalg.norm(side_axis)
        swing = wave(tl["amp"][i], tl["peak"] + tl["lag"][i], t, P)
        r.rotate(b, axis_rot(side_axis, swing) @ axis_rot(X, -pitch * (0.5 if i else 1.0)))


def leg_target(gt, key, home, t, P, cfg):
    """(target of the paw joint in the root frame, the paw's curl (degrees, + toes down), on the floor?)."""
    td, stay = gt.g["feet"][key]
    sweep_v = gt.root_at(td) - gt.root_at(td + stay)              # (x, z) the root moves while it is down
    land = home - np.array([sweep_v[0], 0.0, sweep_v[1]]) * 0.5     # touch-down spot: half the sweep ahead of home
    u = (t - td) % P
    k = math.floor((t - td) / P)
    if u < stay:   # on the floor, still in the world
        w = gt.root_at(td + k * P) - gt.root_at(t)
        return land + np.array([w[0], 0.0, w[1]]), 0.0, True
    sw = P - stay
    s = (u - stay) / sw
    a = land + np.array([sweep_v[0], 0.0, sweep_v[1]])               # where it lifts (root frame at lift-off)
    b = land                                                          # where it lands
    v0 = gt.speed_at(td + stay + k * P) * sw                          # backward speed at lift-off / touch-down
    v1 = gt.speed_at(td + (k + 1) * P) * sw
    zk = [(0.0, a[2]), (0.18, a[2] + cfg["kick"]), (0.72, b[2] - cfg["reach"]), (1.0, b[2])]
    z = hermite(zk, s, v0 * 0.5, v1 * 0.6)
    x = a[0] + (b[0] - a[0]) * smooth01(s)
    lift = cfg["lift"] * hermite([(0.0, 0.0), (0.3, 1.0), (0.65, 0.55), (1.0, 0.0)], s, 2.5, -1.2)
    curl = hermite([(0.0, 0.0), (0.3, cfg["curl"]), (0.65, cfg["curl"] * 0.4), (0.88, cfg["ext"]), (1.0, 0.0)], s)
    return np.array([x, home[1] - lift, z]), curl, False


def gait_frames(body, gt, comp=None):
    g, P, sq = gt.g, gt.P, body.sq
    comp = comp or {}
    # homes (root frame, the squared stance raised by the gait): fore under the shoulder, hind under the knee
    homes = {}
    for side, (sh, el, pw) in FORE:
        homes[("F", side)] = np.array([side * g["fore"]["x"], -body.drop[pw] - MARGIN, sq.T[sh][2] + g["fore"]["z"]])
    for side, (hc, kn, hk, an) in HIND:
        homes[("H", side)] = np.array([side * g["hind"]["x"], -body.drop[an] - MARGIN, sq.T[kn][2] + g["hind"]["z"]])
    rigs, info = [], []
    for t in range(P):
        r = sq.copy()
        tr = pose_trunk(r, g, t, P)
        pose_head(r, g, t, P, tr)
        pose_tail(r, g, t, P, tr)
        down = {}
        for kind, legs in (("F", FORE), ("H", HIND)):
            cfg = g["fore" if kind == "F" else "hind"]
            for side, chain in legs:
                a, b, c = chain if kind == "F" else chain[1:]
                tgt, curl, on = leg_target(gt, (kind, side), homes[(kind, side)], t, P, cfg)
                tgt = tgt - np.array([0.0, comp.get((t, c), 0.0), 0.0])
                pole = np.array([side * cfg["pole"][0], cfg["pole"][1], cfg["pole"][2]])
                Rp = axis_rot(X, curl) @ body.plant_R[c]
                for _ in range(4):   # a paw in the air that would touch the floor: raised (toe pivot on lift-off)
                    r.ik(a, b, c, tgt, pole)
                    r.rotate(c, Rp @ r.R[c].T)
                    low = low_of(r, body.verts, [c])
                    if on or low <= -MARGIN:
                        break
                    tgt = tgt - np.array([0.0, low + MARGIN + 0.5, 0.0])
                down[(kind, side)] = (on, float(np.linalg.norm(r.T[c] - tgt)))
        # the mane never lower than standing (minus a margin): the neck lifts it
        low = low_of(r, body.verts, r.subtree(NECK)) + comp.get((t, NECK), 0.0)
        if low > -HEAD_MARGIN:
            for x in r.subtree(NECK):
                r.T[x] = r.T[x] + np.array([0.0, -HEAD_MARGIN - low, 0.0])
        rigs.append(r)
        info.append(down)
    return rigs, info


def write_loop(path, body, rigs, comment, tol):
    frames = [r.frame() for r in rigs] + [rigs[0].frame()]
    for t in range(1, len(frames)):   # angles continuous tick to tick
        for i in range(len(frames[t])):
            for c in range(3):
                p, v = frames[t - 1][i][c], frames[t][i][c]
                frames[t][i][c] = v + round((p - v) / 4096.0) * 4096.0
    for i in range(len(frames[-1])):   # the loop closes on the first frame's own values
        for c in range(6):
            frames[-1][i][c] = frames[0][i][c] + (round((frames[-1][i][c] - frames[0][i][c]) / 4096.0) * 4096.0
                                                   if c < 3 else 0.0)
    st = body.stance
    doc = {"_comment": comment, "stem": st.stem, "bone_count": st.n, "skeleton": [list(x) for x in st.skel],
           "loop": True, "tol": tol}
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc),
             ' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) + 0.0 for v in x] for x in f],
                                                           separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


GAIT_TOL = {0x04: {"rot": 24.0, "loc": 3.0}, 0x02: {"rot": 24.0, "loc": 3.0}, 0x03: {"rot": 24.0, "loc": 3.0}}


def make_gait(body, slot, source, out):
    g = GAITS[slot]
    gt = Gait(body, slot, g, source)
    rigs, info = gait_frames(body, gt)
    feet = ", ".join(f"{'fore' if k[0] == 'F' else 'hind'} {'left' if k[1] > 0 else 'right'} down on tick {v[0]:g} "
                     f"for {v[1]:g}" for k, v in sorted(g["feet"].items(), key=lambda kv: kv[1][0]))
    comment = (f"SaberLeomon's {g['name'].replace('_', ' ')} (slot {slot:#04x}; sabr_run_hit.py, agent AF 2026-11-24): "
               f"{gt.fc} frames (a {gt.P}-tick loop, Garurumon's length: the builder keeps his root records, "
               f"{abs(gt.D[1]):.0f} units a loop, and footstep sounds on ticks {gt.sounds}); {feet}; planted paws "
               "still on the floor. Posed from his squared battle stance: spine, head and tail move every tick.")
    path = Path(out) / f"sabr_{g['name']}.frames.json"
    # the encoder's error (GAIT_TOL) can put a planted paw or the mane a few units under the floor: encoded as the
    # builder does, played, and where a paw / the mane ends up under the floor its target is raised by that much (+0.5)
    # and the file made again (COMP_ROUNDS times at most)
    comp = {}
    for rnd in range(COMP_ROUNDS + 1):
        write_loop(path, body, rigs, comment, GAIT_TOL[slot])
        blob, _ = encoded(path, slot, source)
        seq = played(body, blob)
        worst = 0.0
        for t in range(gt.P):
            r, root = seq[t]
            for c in PAWS:
                ex = low_of(r, body.verts, [c]) + root[1]
                if ex > 0.0:
                    comp[(t, c)] = comp.get((t, c), 0.0) + ex + 0.5
                    worst = max(worst, ex)
            ex = low_of(r, body.verts, r.subtree(NECK)) + root[1]
            if ex > 0.0:
                comp[(t, NECK)] = comp.get((t, NECK), 0.0) + ex + 0.5
                worst = max(worst, ex)
        if worst <= 0.0 or rnd == COMP_ROUNDS:
            break
        rigs, info = gait_frames(body, gt, comp)
    miss = max(m for d in info for _, m in d.values())
    print(f"{path.name}: slot {slot:#04x}, {gt.fc} frames, sounds on ticks {gt.sounds}; IK miss up to {miss:.1f}; "
          f"{rnd} encoder-error rounds, still under the floor by up to {worst:.1f}; {len(blob)} B")
    return path


COMP_ROUNDS = 6


# ------------------------------------------------------------------------------------------------- the front hit
# 0x28: he plays it whenever a blow lands from in front (STD_handleHitReaction: the attacker within 90 degrees of his
# facing), which in a fight is nearly every blow. 41 ticks, Garurumon's length. Garurumon's own front hit rears up and
# goes over onto his side; agent S's roll copied the side fall, and on SaberLeomon it lay propped on a shoulder blade
# with his trunk ~205 over the floor (the user: "he lands on his side sometimes when hit, just like the issue we had
# with metalgarurumon"; without the blades it would hover 117-150 up). So no side roll here: the recoil is on the
# first tick (the head snaps back with the jaw open (the mouth pass, class "hit"), the chest rears, the fore paws fly
# up, the tail lashes, the root is shoved back), then the blow drops him flat onto his belly (tick 6), legs splayed
# out on the floor, chin up (no faceplant: the mane, a disc 320 across, rests its lower edge on the floor), tipped a
# touch onto his left side; a bounce, a dazed head shake where he lies, then he pushes up (fore legs first) and
# shakes his mane back into the battle stance.
# Keys: (tick, value); y down; + roll tips him onto his left side; + rear lifts the chest (degrees, about the hips).
H_LEN = 41
H_REAR = [(0, 0), (1, 18), (2, 31), (3, 34), (4, 22), (5, 6), (6, -5), (7, -2), (9, -3), (16, -3), (18, 3), (21, 6),
          (24, 3), (27, 0)]
H_ROLL = [(0, 0), (3, 1), (5, 4), (6, 6), (7, 4), (9, 5), (16, 4), (19, 2), (22, 0)]
H_KNOCK = [0.0, 52.0, 98.0, 136.0, 164.0, 184.0, 196.0]   # root z (+ back) until he lands (tick 6); then still
H_LIFT = [(0, 0), (1, 5), (2, 9), (3, 5), (4, 0)]          # the shove lifts him a little on his hind paws
H_BOUNCE = [(6, 0), (7.3, 9), (8.6, 0)]
H_NECK = [(0, 0), (1, 24), (2, 32), (3, 27), (5, 8), (6, 18), (8, 30), (12, 26), (16, 30), (20, 20), (24, 6), (28, 0),
          (30, 0), (32, -7), (34, 3), (36, -2), (37, 0)]                # + nose up (snapped back by the blow)
H_HEAD = [(0, 0), (1, 16), (2, 22), (3, 17), (5, 2), (6, -6), (8, 4), (12, 2), (16, 4), (20, 0)]
H_FACE_UP = [(0, 0), (6, 0), (9, 10), (16, 8), (20, 0)]   # head yaw to his right (a dazed look aside)
H_SHAKES = [(10.0, 18.0, 10.0, 4.0), (30.0, 36.0, 10.0, 3.0)]   # (from, to, degrees, period) head shakes: dazed, mane
H_TAIL = [(0, 0), (1, 22), (2, 30), (4, 14), (6, -10), (8, -14), (10, -4), (14, -8), (18, -2), (22, 0)]   # + lashed up
# the paws (his own frame, before the roll: x out, y up (-), z ahead (-)), as offsets from their stance spots: flung
# up in front on the blow, splayed out on the floor while he lies (the body drops ~66: y -66 puts them on it), drawn in
# under him to push up, then on their stance spots as he rises (the body lowered by H_DROP)
H_FORE_PAW = [(0, (0, 0, 0)), (1, (0, -45, -25)), (2, (0, -95, -50)), (3, (0, -110, -50)), (4, (20, -95, -70)),
              (5, (55, -75, -75)), (6, (70, -66, -70)), (16, (70, -66, -60)), (18, (30, -66, -20)), (20, (0, -62, 0))]
H_HIND_PAW = [(0, (0, 0, 0)), (3, (0, 0, 0)), (4, (10, -15, 20)), (5, (35, -45, 50)), (6, (60, -66, 70)),
              (16, (60, -66, 60)), (19, (30, -66, 20)), (21, (0, -62, 0))]
H_DOWN_IN = [(0, 0)]                   # (the side roll's tucked under-side legs: not used by the belly drop)
H_PLANT = [(19, 0.0), (22, 1.0)]       # from here the paws are on their stance spots in the world
H_DROP = [(17, 200.0), (19, 64.0), (21, 56.0), (24, 38.0), (27, 17.0), (30, 4.0), (32, 0.0)]   # body height (+ lower)
H_SOUNDS = [7, 26]   # the template's two cues (frames): the landing thud on tick 6, the second as Garurumon's
H_TOL = {"rot": 48.0, "loc": 6.0}


def hk(keys, t):
    return hermite(keys, t)


def rigid_all(r, Q, P):
    for x in range(r.n):
        r.R[x] = Q @ r.R[x]
        r.T[x] = Q @ (r.T[x] - P) + P


def clear_limb(r, verts, top, floors, step=3.0, max_deg=60.0):
    """Turn a limb (its top bone and everything under it) about the z axis through its own joint, one way or the
    other, until none of its bones is deeper under the floor than `floors` allows it (per bone); returns the signed
    angle used (0: nothing was under, or neither way cleared it within max_deg: then it is left as it was)."""
    sub = [b for b in r.subtree(top) if verts[b] is not None]

    def excess():
        return max(low_of(r, verts, [b]) - floors[b] for b in sub)
    if excess() <= 0:
        return 0.0
    keep = {x: (r.R[x].copy(), r.T[x].copy()) for x in r.subtree(top)}
    for sign in (1.0, -1.0):
        a = 0.0
        while excess() > 0 and a < max_deg:
            r.rotate(top, axis_rot(Z, sign * step))
            a += step
        if excess() <= 0:
            return sign * a
        for x, (R_, T_) in keep.items():
            r.R[x], r.T[x] = R_.copy(), T_.copy()
    return 0.0


def slerp_rot(A_, B_, k):
    if k <= 0:
        return A_
    if k >= 1:
        return B_
    D = B_ @ A_.T
    ang = math.acos(max(-1.0, min(1.0, (np.trace(D) - 1) / 2)))
    if ang < 1e-6:
        return A_
    ax = np.array([D[2, 1] - D[1, 2], D[0, 2] - D[2, 0], D[1, 0] - D[0, 1]]) / (2 * math.sin(ang))
    return axis_rot(ax, math.degrees(ang) * k) @ A_


def keyed3(keys, t):
    return np.array([hermite([(k, v[i]) for k, v in keys], t) for i in range(3)])


def hit_front(body, plan=None, comp=None):
    st = body.stance
    V = body.verts
    P = st.T[HIPS].copy()
    chains = [(c, "F") for _, c in FORE] + [(c[1:], "H") for _, c in HIND]
    lower = {7: 5, 10: 8, 18: 16, 22: 20}         # the part of each leg turned out of the floor (from this joint)
    upper = [5, 8, 15, 19]                        # shoulders and haunches: body, he may lie on them
    sdepth = {b: float((V[b] @ st.R[b].T + st.T[b])[:, 1].max()) for b in range(st.n) if V[b] is not None}
    floors = {b: max(0.0, d) + 0.5 for b, d in sdepth.items()}   # no deeper than in his stance
    support = [TORSO, HIPS] + upper
    head_sub = st.subtree(NECK)
    rigs, roots, lifts = [], [], {}
    for t in range(H_LEN):
        r = st.copy()
        # expression, in his own frame
        shake = sum(d * math.sin(2 * math.pi * (t - a) / per) * math.sin(math.pi * (t - a) / (b - a))
                    for a, b, d, per in H_SHAKES if a <= t <= b)
        face = hk(H_FACE_UP, t) + shake
        r.rotate(NECK, axis_rot(Y, 0.4 * face) @ axis_rot(X, -hk(H_NECK, t)))
        r.rotate(HEAD, axis_rot(Y, 0.6 * face) @ axis_rot(X, -hk(H_HEAD, t)))
        r.rotate(TAIL[0], axis_rot(X, hk(H_TAIL, t)))
        r.rotate(TAIL[1], axis_rot(X, 0.6 * hk(H_TAIL, t - 1)))
        Q = axis_rot(Z, hk(H_ROLL, t)) @ axis_rot(X, -hk(H_REAR, t))
        w = hk(H_PLANT, t)
        drop = hk(H_DROP, t) if w > 0 else 0.0
        # legs by IK in his own frame (they turn with the body below); planted: their stance spots in the world
        for chain, kind in chains:
            a_, b_, c_ = chain
            off = keyed3(H_FORE_PAW if kind == "F" else H_HIND_PAW, t)
            side = 1.0 if st.T[c_][0] > 0 else -1.0
            tgt = st.T[c_] + np.array([side * off[0] + (hk(H_DOWN_IN, t) if side > 0 else 0.0), off[1], off[2]])
            if w > 0:
                tgt = tgt + (st.T[c_] - np.array([0.0, drop, 0.0]) - tgt) * w
            tgt = tgt - np.array([0.0, (comp or {}).get((t, c_), 0.0), 0.0])
            if t > 0 and not (kind == "H" and t <= 3):
                r.ik(a_, b_, c_, tgt, st.T[b_] - (st.T[a_] + st.T[c_]) / 2)
                r.rotate(c_, st.R[c_] @ r.R[c_].T)
        # the whole body reared / rolled about the hips, then set on the floor (on the hind paws while reared;
        # lying, on its side; getting up, lowered by H_DROP until he stands)
        rigid_all(r, Q, P)
        if t <= 4:
            sup = [x for x in range(1, r.n) if x not in (5, 6, 7, 8, 9, 10) + TAIL]
            dy = -low_of(r, V, sup) - hk(H_LIFT, t)
        else:   # (rolling back up, from tick 17 to 20 more and more on whatever is lowest: the paws tuck under him)
            allb = [x for x in range(1, r.n) if x not in TAIL and x not in head_sub]
            k = smooth01((t - 16) / 3.0)
            dy = min(-(1 - k) * low_of(r, V, support) - k * low_of(r, V, allb) - hk(H_BOUNCE, t), hk(H_DROP, t))
        r.translate(np.array([0.0, dy - (comp or {}).get(t, 0.0), 0.0]))
        # what of a leg is under the floor (deeper than in his stance) turned up out of it about its knee / elbow
        # (made twice: first to find the turns each tick needs, then with those turns smoothed over the ticks around
        # (the largest of three, then a 1-2-1 blur: never less than the tick needs), so a leg does not jump)
        if 0 < t < H_LEN - 3:
            for c_, j in lower.items():
                if plan is not None and plan.get((t, j)):
                    r.rotate(j, axis_rot(Z, plan[(t, j)]))
                lifts[(t, j)] = clear_limb(r, V, j, floors) + (plan.get((t, j), 0.0) if plan else 0.0)
        # the mane: on the floor at most (the neck lifts the head)
        low = low_of(r, V, head_sub)
        if low > 0.0:
            for x in head_sub:
                r.T[x] = r.T[x] + np.array([0.0, -low, 0.0])
        rigs.append(r)
        roots.append(H_KNOCK[min(t, len(H_KNOCK) - 1)])
    return rigs, roots, lifts


def smoothed_plan(lifts):
    out = {}
    for j in sorted({j for _, j in lifts}):
        a = {t: v for (t, jj), v in lifts.items() if jj == j}
        ts = sorted(a)
        mf = {t: max((a.get(k, 0.0) for k in (t - 1, t, t + 1)), key=abs) for t in ts}
        for t in ts:
            out[(t, j)] = 0.25 * mf.get(t - 1, 0.0) + 0.5 * mf[t] + 0.25 * mf.get(t + 1, 0.0)
    return out


def write_hit(path, body, rigs, roots, comment):
    st = body.stance
    frames = [r.frame() for r in rigs]
    stance = [list(v) for v in st.values]
    frames[0] = [list(v) for v in stance]
    for t in range(1, len(frames)):   # angles continuous tick to tick
        for i in range(len(frames[t])):
            for c in range(3):
                p, v = frames[t - 1][i][c], frames[t][i][c]
                frames[t][i][c] = v + round((p - v) / 4096.0) * 4096.0
    for t in range(len(frames) - 3, len(frames)):   # the last ticks: the battle stance's own values
        for i in range(len(frames[t])):
            for c in range(6):
                frames[t][i][c] = stance[i][c] + (round((frames[t][i][c] - stance[i][c]) / 4096.0) * 4096.0
                                                  if c < 3 else 0.0)
    doc = {"_comment": comment, "stem": st.stem, "bone_count": st.n, "skeleton": [list(x) for x in st.skel],
           "loop": False, "tol": H_TOL, "sound_frames": H_SOUNDS}
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc),
             ' "root": [' + ",".join(json.dumps([0, 0, 0, 0, 0, round(z, 1) + 0.0], separators=(",", ":"))
                                     for z in roots) + '],',
             ' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) + 0.0 for v in x] for x in f],
                                                           separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_hit(body, out, source):
    _, _, need = hit_front(body)
    plan = smoothed_plan(need)
    rigs, roots, lifts = hit_front(body, plan)
    comment = ("SaberLeomon's front hit (slot 0x28, 41 ticks = Garurumon's; sabr_run_hit.py, agent AF 2026-11-24; the "
               "user: 'the hit animation of saberleomon doesnt look like a hit', 'he lands on his side sometimes when "
               "hit, just like the issue we had with metalgarurumon'): the blow rears him up on tick 1 (head snapped "
               "back, jaw open, fore paws up, tail lashed, shoved back), drops him flat onto his belly on tick 6 (legs "
               "splayed on the floor, chin up, the trunk on the floor), a bounce and a dazed head shake, then he pushes "
               "up (fore legs first) and shakes his mane into the battle stance (from tick 38). root: the knock-back "
               "(196) only until he lands, then still.")
    path = Path(out) / "sabr_hit_rear_fall.frames.json"
    # the encoder's error at H_TOL can put a part under the floor (deeper than in his stance): where it does, the
    # whole body is lifted by that much (+0.5) on that tick and the file made again (as hit_falls.py's "comp")
    V, st = body.verts, body.stance
    floors = {b: max(0.0, float((V[b] @ st.R[b].T + st.T[b])[:, 1].max())) + 0.5 for b in range(st.n)
              if V[b] is not None}
    comp = {}
    for rnd in range(COMP_ROUNDS + 1):
        write_hit(path, body, rigs, roots, comment)
        blob, _ = encoded(path, 0x28, source)
        worst = 0.0
        for t, (r, root) in enumerate(played(body, blob)):
            if not 0 < t < H_LEN - 3:
                continue
            for c in PAWS:   # a paw: its own target raised
                ex = low_of(r, V, [c]) + root[1] - floors[c]
                if ex > 0.0:
                    comp[(t, c)] = comp.get((t, c), 0.0) + ex + 0.5
                    worst = max(worst, ex)
            ex = max(low_of(r, V, [b]) + root[1] - floors[b] for b in floors if b not in PAWS)
            if ex > 0.0:     # anything else: the whole body
                comp[t] = comp.get(t, 0.0) + ex + 0.5
                worst = max(worst, ex)
        if worst <= 0.0 or rnd == COMP_ROUNDS:
            break
        rigs, roots, lifts = hit_front(body, plan, comp)
    lift_b = max([v for k, v in comp.items() if not isinstance(k, tuple)] or [0.0])
    lift_p = max([v for k, v in comp.items() if isinstance(k, tuple)] or [0.0])
    print(f"{path.name}: slot 0x28, {len(rigs)} frames; legs turned out of the floor up to "
          f"{max(abs(v) for v in lifts.values()) if lifts else 0:.0f} degrees; {rnd} encoder-error rounds, still under "
          f"by up to {worst:.1f} (body lifted up to {lift_b:.1f}, a paw up to {lift_p:.1f}); {len(blob)} B")
    return path


# --------------------------------------------------------------------------------------------- the stun loop
# 0x22: the battle plays it while he is stunned (STD_tickStunState) and when he is flattened; the field's condition
# loops 0x0E-0x12 play the same stored animation. As built (DW2's dazed clip, retargeted) his mane lay on the floor
# and his rump stood up with the hind paws 138-174 units in the air and the trunk 205-209 over the floor, every tick
# (the user, with an arena screenshot: "his body floats when poisoned"; the pose is this loop's [I]). Turning that
# pose back about the fore paws still left the trunk 171-185 up, so it is made anew from his battle stance: a dazed
# sway, all four paws planted on their stance spots, the body sagging and rolling slowly side to side, the head
# lolling against it and nodding, the tail hanging and swaying. Same length (17 frames), root records and sounds; the
# mouth pass opens the jaw as before (species.json: slot_frames 0x0E, slot_same 0x0F-0x12 / 0x22 = 0x0E: one stored
# animation, as built, with 0x0E's panting mouth, as built).
STUN = dict(sag=10.0, cyaw=(4.0, 4.0), hyaw=(-3.0, 5.0), croll=(5.0, 4.0), hroll=(3.5, 6.0), bob=(3.0, 2.0),
            head_yaw=(14.0, 12.0), head_roll=(9.0, 12.0), nod=(5.0, 3.0), neck=-6.0, tail_pitch=-14.0,
            tail=(5.0, 8.0, 10.0), tail_lag=(2.0, 4.0, 6.0))
STUN_TOL = {"rot": 24.0, "loc": 3.0}


def stun_frames(body, source, comp=None):
    comp = comp or {}
    fc, _, _ = slot_parts(source, 0x22)
    P = fc - 1
    st, V, g = body.stance, body.verts, STUN
    paws = [(c, None) for _, c in FORE] + [(c[1:], None) for _, c in HIND]
    rigs = []
    for t in range(P):
        r = st.copy()
        bob = wave(g["bob"][0], g["bob"][1], 2 * t, P)        # twice a loop
        for bone, yaw, roll in ((TORSO, g["cyaw"], g["croll"]), (HIPS, g["hyaw"], g["hroll"])):
            r.rotate(bone, axis_rot(Y, wave(*yaw, t, P)) @ axis_rot(Z, -wave(*roll, t, P)))
            for x in r.subtree(bone):
                r.T[x] = r.T[x] + np.array([0.0, g["sag"] + bob, 0.0])
        hy, hr = wave(*g["head_yaw"], t, P), wave(*g["head_roll"], t, P)
        nod = wave(g["nod"][0], g["nod"][1], 2 * t, P)
        for bone, share in ((NECK, 0.4), (HEAD, 0.6)):
            r.rotate(bone, axis_rot(Y, share * hy) @ axis_rot(Z, -share * hr) @ axis_rot(X, -share * (g["neck"] + nod)))
        for i, bone in enumerate(TAIL):
            kid = TAIL[i + 1] if i + 1 < len(TAIL) else None
            d = (r.T[kid] - r.T[bone]) if kid is not None else r.R[bone] @ r.tip(bone)
            ax = np.cross(d / np.linalg.norm(d), X)
            ax /= np.linalg.norm(ax)
            r.rotate(bone, axis_rot(ax, wave(g["tail"][i], 4.0 + g["tail_lag"][i], t, P))
                     @ axis_rot(X, -g["tail_pitch"] * (1.0 if i == 0 else 0.3)))
        for (a_, b_, c_), _ in paws:   # paws planted on their stance spots
            tgt = st.T[c_] - np.array([0.0, comp.get((t, c_), 0.0), 0.0])
            r.ik(a_, b_, c_, tgt, st.T[b_] - (st.T[a_] + st.T[c_]) / 2)
            r.rotate(c_, st.R[c_] @ r.R[c_].T)
        low = low_of(r, V, r.subtree(NECK)) + comp.get((t, NECK), 0.0)   # the mane no lower than standing
        if low > body.head_stance:
            for x in r.subtree(NECK):
                r.T[x] = r.T[x] + np.array([0.0, body.head_stance - low, 0.0])
        rigs.append(r)
    return rigs, 0.0, P


def make_stun(body, out, source):
    rigs, theta, P = stun_frames(body, source)
    comment = (f"SaberLeomon's stun loop (slot 0x22, also the field's condition loops 0x0E-0x12; sabr_run_hit.py, agent "
               f"AF 2026-11-24; the user: 'his body floats when poisoned'): {P + 1} frames from his battle stance, a "
               "dazed sway (body sagging and rolling, head lolling and nodding, tail hanging), all four paws planted on "
               "their stance spots (as built the hind paws hung 138-174 in the air, the trunk 205 up).")
    path = Path(out) / "sabr_stun_grounded.frames.json"
    # the encoder's error: a paw / the mane deeper than standing gets its target raised by that much (+0.5), again
    V, st = body.verts, body.stance
    floors = {b: max(0.0, float((V[b] @ st.R[b].T + st.T[b])[:, 1].max())) + 0.5 for b in PAWS}
    floors[NECK] = max(0.0, body.head_stance) + 0.5
    comp = {}
    for rnd in range(COMP_ROUNDS + 1):
        write_loop(path, body, rigs, comment, STUN_TOL)
        blob, _ = encoded(path, 0x0E, source)   # (stored once for 0x0E-0x12 and 0x22: 0x0E's, with its mouth)
        worst = 0.0
        for t, (r, root) in enumerate(played(body, blob)[:P]):
            for c in list(PAWS) + [NECK]:
                ex = low_of(r, V, r.subtree(c) if c == NECK else [c]) + root[1] - floors[c]
                if ex > 0.0:
                    comp[(t, c)] = comp.get((t, c), 0.0) + ex + 0.5
                    worst = max(worst, ex)
        if worst <= 0.0 or rnd == COMP_ROUNDS:
            break
        rigs, _, P = stun_frames(body, source, comp)
    print(f"{path.name}: slots 0x0E-0x12 / 0x22 (one stored animation), {P + 1} frames; {len(blob)} B")
    return path


# ------------------------------------------------------------------------------------------------ encode / check
def encoded(path, slot, source):
    """(blob, frames) as species_slot_splice.py and a rebuild encode the file: over the slot as built before (its
    template root records and sound cues; --source-dir), with the build's mouth pass."""
    import dw1_new_species as NS
    meta = json.loads((source / "SABR.json").read_text())
    mmd = M.Mmd.parse((source / "SABR.MMD").read_bytes())
    ta = M.decode_anim(mmd.anim.anims[mmd.anim.table[slot]], meta["bone_count"])
    return NS.slot_frames_blob(str(path), meta["bone_count"], [tuple(x) for x in meta["skeleton"]], ta,
                               ta["head"] & 0x7FFF, mouth=meta.get("mouth"), slot=slot)


def ypr(R):
    f = R @ np.array([0.0, 0.0, -1.0])
    u = R @ np.array([0.0, -1.0, 0.0])
    side = np.cross(f, np.array([0.0, -1.0, 0.0]))
    side /= np.linalg.norm(side) or 1.0
    return (math.degrees(math.atan2(-f[0], -f[2])), math.degrees(math.atan2(-f[1], math.hypot(f[0], f[2]))),
            math.degrees(math.asin(max(-1.0, min(1.0, float(u @ side))))))


def played(body, blob):
    """Per tick of a blob played as the game plays it: (world rigs, root) with the root's x / y / z."""
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, body.stance.n, ticks=fc, keep_root=True)
    out = []
    for fr in sim:
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                              for v in fr[1:]]
        mats = M.world_matrices(body.stance.skel, pose)
        r = body.stance.copy()
        r.R = [np.array(m, float) for m, _ in mats]
        r.T = [np.array(x, float) for _, x in mats]
        out.append((r, np.array(fr[0][6:9], float)))
    return out


PAW_OF = {("F", 1): 7, ("F", -1): 10, ("H", 1): 18, ("H", -1): 22}


def planted_ticks(slot, P):
    """Per paw, the ticks a gait file has it planted (its touch-down tick to its lift-off)."""
    return {PAW_OF[k]: {t for t in range(P) if (t - td) % P < stay} for k, (td, stay) in GAITS[slot]["feet"].items()}


def gait_report(body, blob, tag, plan=None):
    """plan: per paw, the ticks it is planted (a new file); without it a paw counts as down while its lowest point is
    within 4 units of the floor (the slots as built)."""
    seq = played(body, blob)
    n = len(seq) - 1 if len(seq) > 2 else len(seq)   # a loop: the last frame is the first again
    V = body.verts
    lows = [low_of(r, V, range(1, r.n)) + 0.0 for r, _ in seq[:n]]
    paws = {}
    for b in PAWS:
        pts = []
        for r, root in seq:
            w = V[b] @ r.R[b].T + r.T[b] + root
            pts.append((float(w[:, 1].max()), r.T[b] + root))
        down = sorted(plan[b]) if plan else [t for t in range(n) if pts[t][0] >= -4.0]
        slide = []
        for t in range(1, len(pts)):
            if (t % n) in down and (t - 1) in down:
                d = pts[t][1] - pts[t - 1][1]
                slide.append(math.hypot(d[0], d[2]))
        hts = [-pts[t][0] for t in down]
        paws[b] = (slide, down, max(p[0] for p in pts), hts)
    rows = []
    st = body.stance
    for r, root in seq[:n]:
        rows.append([*ypr(r.R[TORSO] @ st.R[TORSO].T), *ypr(r.R[HIPS] @ st.R[HIPS].T), *ypr(r.R[HEAD] @ st.R[HEAD].T),
                     *ypr(r.R[TAIL[2]] @ st.R[TAIL[2]].T), r.T[TORSO][1] + root[1], r.T[HEAD][1] + root[1]])
    a = np.array(rows)
    flex = a[:, 0] - a[:, 3]
    tip = [float((r.R[TAIL[2]] @ r.tip(TAIL[2]) + r.T[TAIL[2]])[0]) for r, _ in seq[:n]]
    print(f"  {tag}: {len(blob)} B, {len(seq)} frames; deepest {max(lows):+.1f} on tick {int(np.argmax(lows))} (y down, + under)")
    print(f"    turn ranges (deg): chest yaw {np.ptp(a[:, 0]):.1f} pitch {np.ptp(a[:, 1]):.1f} roll {np.ptp(a[:, 2]):.1f}; "
          f"hips yaw {np.ptp(a[:, 3]):.1f} pitch {np.ptp(a[:, 4]):.1f} roll {np.ptp(a[:, 5]):.1f}; spine flex (chest - "
          f"hips yaw) {np.ptp(flex):.1f}; head yaw {np.ptp(a[:, 6]):.1f} pitch {np.ptp(a[:, 7]):.1f} roll {np.ptp(a[:, 8]):.1f}; "
          f"tail tip sideways {np.ptp(tip):.0f} units; chest bob {np.ptp(a[:, 12]):.0f}, head bob {np.ptp(a[:, 13]):.0f}")
    for b in PAWS:
        slide, down, deep, hts = paws[b]
        print(f"    paw {b}: {'planted' if plan else 'on the floor'} ticks {down}; slide {np.mean(slide) if slide else 0:.1f} "
              f"mean / {max(slide) if slide else 0:.1f} max a tick; sole {min(hts) if hts else 0:.1f}..{max(hts) if hts else 0:.1f} "
              f"above the floor then; deepest {deep:+.1f}")
    return lows


def hit_report(body, blob, tag):
    seq = played(body, blob)
    V = body.verts
    st = body.stance
    sdepth = {b: float((V[b] @ st.R[b].T + st.T[b])[:, 1].max()) for b in range(st.n) if V[b] is not None}
    under = [max(low_of(r, V, [b]) - max(0.0, sdepth[b]) for b in sdepth) for r, _ in seq]
    lowest = [low_of(r, V, range(1, r.n)) for r, _ in seq]
    trunk = [low_of(r, V, [TORSO, HIPS]) - low_of(r, V, range(1, r.n)) for r, _ in seq]
    turns = []
    for (a, _), (b, _) in zip(seq, seq[1:]):
        turns.append(max(math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(a.R[x].T @ b.R[x]) - 1) / 2))))
                         for x in range(1, a.n)))
    roots = [float(root[2]) for _, root in seq]
    hd = [ypr(r.R[HEAD] @ st.R[HEAD].T)[1] for r, _ in seq]
    ch = [ypr(r.R[TORSO] @ st.R[TORSO].T) for r, _ in seq]
    print(f"  {tag}: {len(blob)} B, {len(seq)} frames; deepest beyond the stance's own {max(under):+.1f} (tick "
          f"{int(np.argmax(under))}); largest one-tick turn {max(turns):.1f} deg (tick {int(np.argmax(turns)) + 1})")
    print("    root z   " + " ".join(f"{v:.0f}" for v in roots))
    print("    lowest   " + " ".join(f"{v:.0f}" for v in lowest))
    print("    trunk over lowest " + " ".join(f"{v:.0f}" for v in trunk))
    print("    head pitch " + " ".join(f"{v:.0f}" for v in hd))
    print("    chest pitch/roll " + " ".join(f"{p:.0f}/{rl:.0f}" for _, p, rl in ch))
    print("    turn/tick " + " ".join(f"{v:.0f}" for v in turns))


def main():
    a = sys.argv[1:]
    opt = {}
    for key in ("--species-dir", "--source-dir", "--out-dir"):
        if key in a:
            i = a.index(key)
            opt[key] = a[i + 1]
            del a[i:i + 2]
    if not a or a[0] not in ("make", "check"):
        sys.exit("usage: sabr_run_hit.py make|check [--species-dir DIR] [--source-dir DIR] [--out-dir DIR] [SLOT ...]")
    species = Path(opt.get("--species-dir", SPECIES))
    source = Path(opt.get("--source-dir", SOURCE))
    out = Path(opt.get("--out-dir", OUT))
    body = Body(species)
    slots = [int(x, 0) for x in a[1:]] or [0x04, 0x02, 0x28, 0x0E]   # (0x03: see GAITS; it plays 0x02, slot_same)
    if a[0] == "make":
        for slot in slots:
            if slot in GAITS:
                make_gait(body, slot, source, out)
            elif slot == 0x28:
                make_hit(body, out, source)
            elif slot in (0x22, 0x0E):
                make_stun(body, out, source)
    else:
        mmd = M.Mmd.parse((source / "SABR.MMD").read_bytes())
        for slot in slots:
            name = GAITS[slot]["name"] if slot in GAITS else {0x28: "hit_rear_fall", 0x22: "stun_grounded",
                                                               0x0E: "stun_grounded"}[slot]
            path = out / f"sabr_{name}.frames.json"
            blob, _ = encoded(path, slot, source)
            old = mmd.anim.anims[mmd.anim.table[slot]]
            print(f"{path.name} slot {slot:#04x}:")
            if slot in GAITS:
                gait_report(body, old, "before")
                fc = int.from_bytes(blob[:2], "little") & 0x7FFF
                gait_report(body, blob, "after ", planted_ticks(slot, fc - 1))
            else:
                hit_report(body, old, "before")
                hit_report(body, blob, "after ")


if __name__ == "__main__":
    main()
