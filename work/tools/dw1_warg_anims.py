# Writes WarGreymon's own movement as frames files for dw1_new_species.py --slot-frames: idles, walks, runs and battle walks posed on his built model's skeleton (bone turns and two-bone leg IK), his legs under him instead of DW2's wide battle stance.
#   python -P -E dw1_warg_anims.py <built species dir> <out dir> [--only NAME,...] [--sleep]
# (--sleep: only the sleep drafts for slot 0x09, SLEEPS below; a plain run leaves them out)
# The species dir must be a build whose idle (slot 0) is DW2's own: work/out/species_ref/WARG (the 10-16 build;
# work/out/species/WARG has these files' idle since 2026-10-28, and posing from it would stack the changes).
# The user, 2026-10-28: "Walking animation of wargraymon is a bit weird looking due to his wide stance", "I feel like
# we should just redo wargraymon with better animations that actually fit him. Perhaps make our own movement?". His
# walks were MetalGreymon's retargeted onto DW2's battle stance (ankles 116 units out from the hips): bow-legged. Here
# a gait is built for his body: ankles about 70 units out, knees forward, the planted foot fixed on the ground against
# the file's own root track (an even speed: the same distance per loop as the template's, so the game moves him as
# fast as before), the pelvis bobbing twice a cycle and swaying over the planted foot, the chest turning against the
# hips, the arms swinging against the legs, the head steady. Poses are built in model space (DW1 axes: x one side,
# y down, he faces -z) from the idle animation's first frame of the built MMD (dw1_roof_anims.Rig), so the files
# match that build's skeleton. numpy.
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
from dw1_roof_anims import Rig, axis_rot, rot_to  # noqa: E402

X, Y, Z = np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])
# WARG's bones (dw1_new_species.py's final skeleton for DW2 0xd5 on MetalGreymon): root-level pelvis 2, chest 5, waist
# plates 18 / 24, loincloth 19; neck 22 -> head 21; back pieces 6 / 7 on the chest; arms: shoulder pad 8 / 13 -> the
# whole arm with its gauntlet 10 / 14 (+x side first); legs: thigh 15 / 20 -> shin 16 / 25 -> foot 23 / 17. Bones without a mesh (1, 3, 4, 9, 11,
# 12) are the tech effects' anchors and follow their parents.
PELVIS, CHEST, NECK, HEAD = 2, 5, 22, 21
WAIST = (2, 18, 24, 19)                     # turn with the pelvis
ARMS = ((8, 10, 1), (13, 14, -1))           # shoulder pad, arm (with the gauntlet), side (+x / -x)
BACK_SHIELD = (6, 7)                        # the Brave Shield's two halves on his back
LEGS = ((15, 16, 23, 1), (20, 25, 17, -1))  # thigh, shin, foot, side
ROOT_LEVEL = None                           # filled from the rig: every bone whose parent is the root

# the stance: ankles this far out from the body's middle; the hips this much lower than in DW2's idle (negative: higher,
# so that legs brought under him bend about as much as in DW2's wide stance, not into a crouch); the chest leaning
# forward this many degrees
ANKLE_OUT = 72.0
HIP_DROP = -22.0
LEAN = 6.0


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def turn(r, b, Q, pivot):
    """Turn bone b and everything under it by Q about a point (Rig.rotate turns about the bone's own origin): the
    root-level parts (waist plates, thighs) about the pelvis."""
    pivot = np.asarray(pivot, float).copy()
    for x in r.subtree(b):
        r.R[x] = Q @ r.R[x]
        r.T[x] = Q @ (r.T[x] - pivot) + pivot


class Gait:
    """One locomotion cycle: `ticks` frames (the loop's last frame equals its first), `dist` units forward per loop
    (the root track), each foot planted for `duty` of the cycle, lifted `lift` at the middle of its swing; the body
    bobs `bob` (twice a cycle), sways `sway` over the planted foot, leans `lean` degrees; the hips turn `yaw`
    degrees with the legs and the chest `twist` against them; the arms swing `arm` degrees (upper arm) with the
    gauntlets bent `elbow` degrees more on the forward swing; `guard` raises both gauntlets in front (battle). A run
    (`flight`) swings its feet on RUN_SWING's path, the heel rising `push` degrees for the toe-off; `phase` (of a
    cycle) delays the whole cycle, landing the feet on the template's footstep sounds."""

    def __init__(self, ticks, dist, duty, lift, bob, sway, lean, yaw, twist, arm, elbow, guard=0.0, crouch=0.0,
                 flight=False, pitch=0.0, lag=0.0, roll=0.0, push=0.0, phase=0.0):
        self.__dict__.update(locals())
        del self.__dict__["self"]


def base_pose(base):
    """DW2's idle frame brought into his walking stance: squared to the front, upright and a little forward, hips
    lower, ankles under him (knees forward), toes forward, arms hanging closer at his sides."""
    r = base.copy()
    # DW2's idle is a fighting stance turned to his right, his left side forward: the hips 23 degrees, the shoulders
    # 31 (his right shoulder plate and arm pulled back and up; it stood up like a raised arm in the toilet's squat).
    # Squared to the way he moves: the body about the pelvis, the chest against the hips, the head kept looking ahead
    # (2026-10-29)
    def yaw_of(a, b):   # degrees the +x end of a -> b is ahead (-z)
        v = r.T[a] - r.T[b]
        return math.degrees(math.atan2(-v[2], v[0]))
    hips = yaw_of(LEGS[0][0], LEGS[1][0])
    chest = yaw_of(ARMS[0][0], ARMS[1][0]) - hips
    pivot = r.T[PELVIS].copy()
    for b in ROOT_LEVEL:
        turn(r, b, axis_rot(Y, -hips), pivot)
    r.rotate(CHEST, axis_rot(Y, -chest))
    r.rotate(NECK, axis_rot(Y, hips + chest))
    # the shoulder plates (the arms' joints on them) mirrored: the stance still held his right one about 12 degrees
    # higher
    (pl, _, _), (pr, _, _) = ARMS
    flip = np.array([-1.0, 1.0, 1.0])
    d = [r.R[b] @ r.tip(b) for b in (pl, pr)]
    want = d[0] / np.linalg.norm(d[0]) + flip * d[1] / np.linalg.norm(d[1])
    r.aim_point(pl, r.tip(pl), want)
    r.aim_point(pr, r.tip(pr), flip * want)
    mid = (r.T[LEGS[0][0]] + r.T[LEGS[1][0]]) / 2
    # pelvis and chest: the body's up (pelvis joint -> neck) brought upright, then leaned forward
    up = r.T[NECK] - r.T[PELVIS]
    want = np.array([0.0, -math.cos(math.radians(LEAN)), -math.sin(math.radians(LEAN))])
    q = rot_to(up, want)
    pivot = r.T[PELVIS].copy()
    for b in ROOT_LEVEL:   # the thighs too: their joints stay on the pelvis (the leg IK turns them after)
        turn(r, b, q, pivot)
    return r, mid


def place_legs(r, base, feet):
    """Ankles onto `feet` (side -> (target, toe pitch in degrees)), the hips at height hip_y, knees bent forward."""
    for th, sh, ft, side in LEGS:
        target, pitch = feet[side]
        r.ik(th, sh, ft, target, np.array([side * 0.15, 0.0, -1.0]))
        # the sole: DW2's idle foot turned to point straight ahead, then pitched (toe-off, swing)
        toe = base.R[ft] @ base.tip(ft)
        flat = np.array([toe[0], 0.0, toe[2]])
        yaw = rot_to(flat, np.array([side * 0.12, 0.0, -1.0]))
        want = axis_rot(X, pitch) @ yaw @ base.R[ft]
        r.rotate(ft, want @ r.R[ft].T)


def hermite(keys, x, m0=0.0, m1=0.0):
    """A smooth curve through [(x, value), ...] that does not stop at each key (keyed() does): cubic Hermite, the
    slopes at the inner keys from their neighbours, m0 / m1 at the ends; flat outside."""
    xs, vs = [k for k, _ in keys], [v for _, v in keys]
    if x <= xs[0]:
        return vs[0]
    if x >= xs[-1]:
        return vs[-1]
    m = [m0] + [(vs[i + 1] - vs[i - 1]) / (xs[i + 1] - xs[i - 1]) for i in range(1, len(xs) - 1)] + [m1]
    i = max(j for j in range(len(xs) - 1) if xs[j] <= x)
    w = xs[i + 1] - xs[i]
    u = (x - xs[i]) / w
    return ((2 * u ** 3 - 3 * u ** 2 + 1) * vs[i] + (u ** 3 - 2 * u ** 2 + u) * w * m[i]
            + (-2 * u ** 3 + 3 * u ** 2) * vs[i + 1] + (u ** 3 - u ** 2) * w * m[i + 1])


# The run's swing (the user, 2026-10-29: "the running animaion is still odd. Legs moves to circular"): the foot rose
# `lift` straight under the hip on a half circle, and his short thigh (119 units to a 185 shin) had to lift the knee
# above the hip for it, a pedal stroke. Now the heel kicks up behind him first, the thigh swings through with the
# shin folded, the shin reaches ahead low and the foot lands moving back at the ground's speed. Over the swing
# (0..1): the ankle's place along the body (times half the stance, + behind; it leaves and lands at the stance's own
# speed), its height (times `lift`, after the toe-off's heel rise) and the foot's pitch (degrees, toe down).
RUN_SWING_Z = [(0.0, 1.0), (0.3, 0.85), (0.55, 0.0), (0.8, -0.95), (1.0, -1.0)]
RUN_SWING_LIFT = [(0.3, 1.0), (0.55, 0.4), (0.8, 0.15), (1.0, 0.0)]
RUN_SWING_PITCH = [(0.3, 45.0), (0.55, 15.0), (0.85, -8.0), (1.0, 0.0)]
TOE = None   # the foot's front tip from the ankle in his stance, (forward, down): filled from the rig


def heel_rise(pitch):
    """How far the ankle rises when the foot pitches `pitch` degrees toe down with its tip kept on the ground."""
    a = math.radians(pitch)
    return TOE[1] * (math.cos(a) - 1) + TOE[0] * math.sin(a)


def run_swing(g, k, half, ground):
    """The run's swing foot at k (0: the toe-off, 1: the landing): (z from the middle, y, pitch)."""
    m = 2 * (1 - g.duty) / g.duty   # the planted foot's speed back, in half stances per swing
    z = half * hermite(RUN_SWING_Z, k, m, m)
    y = ground - hermite([(0.0, heel_rise(g.push) / max(g.lift, 1e-6))] + RUN_SWING_LIFT, k) * g.lift
    return z, y, hermite([(0.0, g.push)] + RUN_SWING_PITCH, k)


def gait_frame(base, g, t):
    """Tick t of the cycle (0..ticks; ticks = the loop's first frame again)."""
    r, mid = base_pose(base)
    p = t / g.ticks - g.phase
    c1 = math.cos(2 * math.pi * p)   # +1: the +x foot just landed in front, the -x one is at the back
    # body: highest over the middle of each stance (twice a cycle), swaying over the planted foot; the run's crouch
    bob = -g.bob * math.cos(4 * math.pi * (p - g.duty / 2))
    if g.flight:   # a run: lowest as the foot takes the weight (mid-stance), highest with both feet off the ground
        bob = -bob
    sway = g.sway * math.sin(2 * math.pi * (p + 0.25 - g.duty / 2))
    r.translate(np.array([sway, HIP_DROP + g.crouch + bob, 0.0]))
    # the run's extra lean (a turn about +x tips the body forward, to -z), rocking `pitch` degrees further forward as
    # each foot takes the weight; then the hips turning with the forward leg and the chest against them
    tilt = g.lean - LEAN + g.pitch * math.cos(4 * math.pi * (p - g.duty / 2))
    if tilt:
        pivot = r.T[PELVIS].copy()
        for b in ROOT_LEVEL:
            if b not in (LEGS[0][0], LEGS[1][0]):
                turn(r, b, axis_rot(X, tilt), pivot)
    # the body rolls `roll` degrees toward the planted foot with the sway (a turn about -z leans to +x), the head
    # rolling back most of it (the eyes stay level)
    roll = g.roll * math.sin(2 * math.pi * (p + 0.25 - g.duty / 2))
    if roll:
        pivot = r.T[PELVIS].copy()
        for b in ROOT_LEVEL:
            if b not in (LEGS[0][0], LEGS[1][0]):
                turn(r, b, axis_rot(Z, -roll), pivot)
    hips = axis_rot(Y, g.yaw * c1)   # the forward leg's hip forward
    pivot = r.T[PELVIS].copy()
    for b in WAIST + (LEGS[0][0], LEGS[1][0]):
        turn(r, b, hips, pivot)
    r.rotate(CHEST, axis_rot(Y, -g.twist * c1))
    # feet: planted for duty (moving back at the root's speed), else swinging forward with a lift
    speed = g.dist / g.ticks
    stance_len = speed * g.duty * g.ticks
    feet = {}
    for th, sh, ft, side in LEGS:
        q = (p + (0.0 if side > 0 else 0.5)) % 1.0          # 0 = this foot lands at the front
        # in model space a planted foot moves back exactly as fast as the root moves him forward: it stays put on the
        # ground (measured from the middle between the hips, which neither the hips' turn nor the sway moves)
        x = mid[0] + side * ANKLE_OUT
        if q < g.duty:
            z = mid[2] - stance_len / 2 + speed * q * g.ticks
            pitch = g.push * smooth((q / g.duty - 0.6) / 0.4)   # the heel rising for the toe-off (a run)
            y = base.T[ft][1] - (heel_rise(pitch) if pitch else 0.0)
        elif g.flight:
            dz, y, pitch = run_swing(g, (q - g.duty) / (1 - g.duty), stance_len / 2, base.T[ft][1])
            z = mid[2] + dz
        else:
            k = (q - g.duty) / (1 - g.duty)
            z = mid[2] + stance_len / 2 - stance_len * smooth(k)
            y = base.T[ft][1] - g.lift * math.sin(math.pi * k)
            pitch = 12.0 * math.sin(math.pi * min(1.0, k * 2)) - 6.0 * math.sin(math.pi * max(0.0, k * 2 - 1))
        feet[side] = (np.array([x, y, z]), pitch)
    place_legs(r, base, feet)
    # arms: hanging at his sides, swinging against the legs (the +x arm forward while the -x foot is in front); a
    # turn about +x moves a hanging arm back, so forward is negative
    for pad, arm, side in ARMS:
        swing = g.arm * side * math.cos(2 * math.pi * (p - g.lag))   # trailing the legs by `lag` of a cycle
        hang_arm(r, arm, side, g.guard)
        r.rotate(arm, axis_rot(X, swing - g.elbow * max(0.0, -swing) / max(g.arm, 1e-6)))
        r.rotate(pad, axis_rot(X, swing * 0.15))
    # head: steady, looking ahead (against the chest's turn, and up against most of the lean)
    r.rotate(NECK, axis_rot(Y, g.twist * 0.8 * c1))
    if tilt:
        r.rotate(NECK, axis_rot(X, -0.7 * tilt))
    if roll:
        r.rotate(NECK, axis_rot(Z, 0.6 * roll))
    return r


def hang_arm(r, arm, side, guard=0.0):
    """The arm (with its gauntlet) hanging down at his side, a little out and forward; `guard` degrees raised in
    front (battle)."""
    r.aim_point(arm, r.tip(arm), np.array([side * 0.3, 0.94, -0.16]))
    if guard:
        r.rotate(arm, axis_rot(X, -guard))


def blend_frames(a, b, w):
    """Frame values a -> b by w, angles (the first three of a bone, 4096 a turn) the short way round."""
    out = []
    for ba, bb in zip(a, b):
        row = []
        for c, (x, y) in enumerate(zip(ba, bb)):
            if c < 3:
                y = x + ((y - x + 2048) % 4096 - 2048)
            row.append(x + (y - x) * w)
        out.append(row)
    return out


def root_track(g):
    return [[0.0, 0.0, 0.0, 0.0, 0.0, -g.dist * t / g.ticks] for t in range(g.ticks + 1)]


def idle_frame(base, t, ticks, guard=0.0, wide=0.0, bounce=0.0):
    """The standing loop: his walking stance, breathing (the chest rises, the shoulders lift), a slow weight shift;
    `guard` raises the gauntlets (battle), `wide` sets the feet further apart, `bounce` a battle bounce."""
    r, mid = base_pose(base)
    p = t / ticks
    b = math.sin(2 * math.pi * p)
    shift = 6.0 * math.sin(2 * math.pi * p + 1.0)
    r.translate(np.array([shift, HIP_DROP + 3.0 * b + bounce * (1 - math.cos(4 * math.pi * p)) / 2, 0.0]))
    r.rotate(CHEST, axis_rot(X, -2.0 * b))
    feet = {}
    for th, sh, ft, side in LEGS:
        feet[side] = (np.array([mid[0] + side * (ANKLE_OUT + wide), base.T[ft][1], r.T[th][2] + (14.0 if side > 0 else -14.0) * (1 if wide else 0)]), 0.0)
    place_legs(r, base, feet)
    for pad, arm, side in ARMS:
        hang_arm(r, arm, side, guard)
        r.rotate(pad, axis_rot(Z, -side * 1.5 * b))   # the shoulders lift with the breath
    r.rotate(NECK, axis_rot(X, 1.5 * b))
    return r


def keyed(keys, t):
    """The value at tick t of a curve given as [(tick, value), ...]: smoothstep between the keys, flat outside."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * smooth((t - t0) / (t1 - t0))
    return keys[-1][1]


# Buster Dive (the user, 2026-10-29: "I think the buster dive can be so much better"): on MetalGreymon's timing, which
# the game's hit, root motion and sounds follow (47 frames: a slow wind-up creeping back to frame 21, the lunge of
# ~500 units forward over frames 22-25, the cry at 25 the hit, a step at 43): a deep crouch with the arms drawn back,
# the launch into a horizontal dive, both gauntlets thrust ahead together, two whole turns of a drill spin about his
# own length through the hit (his Great Tornado), the flip back upright, a landing crouch, up into the battle stance.
DIVE_TICKS = 47
DIVE_CROUCH = [(0, 0), (4, 15), (18, 62), (21, 70), (23, -150), (26, -170), (32, -160), (37, -30), (41, 55), (46, 0)]
DIVE_PITCH = [(0, 0), (4, 6), (18, 26), (21, 30), (23, 78), (32, 82), (36, 30), (41, 18), (46, 0)]
DIVE_SPIN = [(22, 0), (34, 720)]
DIVE_ARMS = [(0, 0), (4, 0), (17, 1), (21, 1), (23, 2), (33, 2), (38, 0)]   # 0 guard, 1 drawn back, 2 thrust ahead
DIVE_LEGS = [(0, 0), (21, 0), (23, 1), (33, 1), (37, 0)]                   # 0 on the ground, 1 trailing straight


DIVE_ROOT = None   # the template's root motion forward (z) per tick of slot 0x32, which the builder keeps: filled from the rig


def dive_frame(base, t):
    r, mid = base_pose(base)
    crouch, pitch = keyed(DIVE_CROUCH, t), keyed(DIVE_PITCH, t)
    spin, arms, legs = keyed(DIVE_SPIN, t), keyed(DIVE_ARMS, t), keyed(DIVE_LEGS, t)
    shake = 3.0 * math.sin(t * 2.6) * smooth((t - 12) / 6) * (1 - smooth((t - 21) / 1.5))   # charging, 12-21
    r.translate(np.array([shake, HIP_DROP + crouch, 0.0]))
    pivot = r.T[PELVIS].copy()
    for b in ROOT_LEVEL:   # the body tipped forward about the hips (the legs aimed below)
        if b not in (LEGS[0][0], LEGS[1][0]):
            turn(r, b, axis_rot(X, pitch), pivot)
    axis = r.T[NECK] - r.T[PELVIS]
    axis /= np.linalg.norm(axis)   # his length, hips to neck: the dive's direction
    # the feet on the ground stay put: where the battle stance has them, against the template's root motion (the
    # wind-up creeps him back 30 units over the planted feet; landing, the feet come down ahead where the stance will
    # have them when the body has moved over them at the end; 2026-10-29, they slid with it and between the stances)
    anchor = DIVE_ROOT[0] if t < 28 else DIVE_ROOT[-1]   # where the feet are on the ground: take-off, landing
    for th, sh, ft, side in LEGS:  # ankles: on the ground under him, or trailing straight out behind the hips
        l1 = np.linalg.norm(base.T[sh] - base.T[th])
        l2 = np.linalg.norm(base.T[ft] - base.T[sh])
        ground = np.array([mid[0] + side * (ANKLE_OUT + 25), base.T[ft][1],
                           r.T[th][2] + (14 if side > 0 else -14) + anchor - DIVE_ROOT[min(t, len(DIVE_ROOT) - 1)]])
        trail = r.T[th] - axis * (l1 + l2) * 0.97 + np.array([side * 18.0, 0, 0])
        target = ground + (trail - ground) * legs
        r.ik(th, sh, ft, target, np.array([side * 0.2, 0.0, -1.0]) * (1 - legs) - axis * legs)
        if legs < 0.5:
            toe = base.R[ft] @ base.tip(ft)
            r.rotate(ft, rot_to(r.R[ft] @ base.tip(ft), np.array([toe[0] * 0.3, toe[1], toe[2]])))
        else:   # the soles trailing, toes pointed
            r.aim_point(ft, base.tip(ft), -axis * 0.6 + np.array([0.0, 0.8, 0.0]) * (1 - legs))
    for pad, arm, side in ARMS:   # guard -> drawn back behind him -> both thrust ahead along his length, closing in
        guard = np.array([side * 0.25, 0.55, -0.8])
        back = np.array([side * 0.45, 0.5, 0.75])
        ahead = axis + np.array([-side * 0.10, 0.0, 0.0])
        if arms <= 1:
            want = guard + (back - guard) * arms
        else:
            want = back + (ahead - back) * (arms - 1)
        r.aim_point(arm, r.tip(arm), want / np.linalg.norm(want))
        r.rotate(pad, axis_rot(X, -12.0 * min(arms, 1.0)))   # the shoulders braced
    r.rotate(NECK, axis_rot(X, -0.6 * pitch))   # looking ahead, not down, as he tips forward
    if spin:   # the drill: everything turned about his length through the middle of his body
        centre = (r.T[PELVIS] + r.T[NECK]) / 2
        q = axis_rot(axis, spin)
        for b in ROOT_LEVEL:
            turn(r, b, q, centre)
    return r


# ---- care, mood and script gestures (the user, 2026-10-28: "sometimes he puts his arms straight up (like when
# pooping), and it looks quite odd"; the care gestures were Andromon's, retargeted, starting and ending in DW2's wide
# stance against the new narrow idle). Each is keyframed body parameters on his walking stance (base_pose), at the
# slot's length in the current build (the game's timings: the food goes at frame 11 of 0x08, the sound cues kept);
# no root motion (a still root track); one-shots eased from and back into the standing idle over 4 frames, loops
# closing on their first frame. Arms are directions of the whole arm (joint -> gauntlet), x times the side (+1 / -1).
HANG = (0.30, 0.94, -0.16)       # at his side
LOW = (-0.20, 0.80, -0.56)       # in front of the hips
BELLY = (-0.55, 0.45, -0.70)     # on the stomach
KNEES = (0.12, 0.86, -0.50)      # on the knees (a squat)
FIST_CHEST = (-0.55, 0.05, -0.83)   # fist in front of the chest
SHIELD = (-0.40, -0.30, -0.87)   # in front of the face
PUMP = (0.12, -0.55, -0.83)      # a fist pump, up and forward (about 33 degrees above level)
PUSH = (0.08, 0.12, -0.99)       # straight ahead at chest height
GUARD = (0.25, 0.55, -0.80)      # the battle guard
OUT = (0.75, 0.62, -0.20)        # out from his side, hanging
DROOP = (0.18, 0.98, 0.05)       # hanging heavily
LIMP = (0.15, 0.98, -0.12)       # limp


def track(spec, t):
    """A gesture parameter at tick t: keys [(tick, value)], or a function of t, or a constant."""
    if callable(spec):
        return spec(t)
    if isinstance(spec, (list, tuple)) and spec and isinstance(spec[0], (list, tuple)):
        return keyed(spec, t)
    return spec


def vkeyed(keys, t):
    """keyed() for direction keys [(tick, (x, y, z))]."""
    return np.array([keyed([(k, v[c]) for k, v in keys], t) for c in range(3)])


def arc(keys):
    """Direction keys [(tick, (x, y, z), ease)] as a function of t, along great circles (agent Z, 2026-11-22): vkeyed()
    blends the components, so a swing between nearly opposite directions passed close to zero length and the arm
    whipped round in the middle tick (Tremor's wind-up and slam: one-tick pops in species_anim_check). ease (into
    each key): "s" smoothstep, "lin", "inP" u ** P (a blow speeding up into the impact), "outP" 1 - (1 - u) ** P."""
    def unit(v):
        v = np.asarray(v, float)
        return v / np.linalg.norm(v)

    def f(t):
        if t <= keys[0][0]:
            return tuple(keys[0][1])
        for (t0, v0, _), (t1, v1, e) in zip(keys, keys[1:]):
            if t <= t1:
                u = (t - t0) / (t1 - t0)
                w = (smooth(u) if e == "s" else u if e == "lin" else u ** float(e[2:]) if e.startswith("in")
                     else 1 - (1 - u) ** float(e[3:]))
                a, b = unit(v0), unit(v1)
                th = math.acos(max(-1.0, min(1.0, float(a @ b))))
                return tuple(a if th < 1e-6 else (math.sin((1 - w) * th) * a + math.sin(w * th) * b) / math.sin(th))
        return tuple(keys[-1][1])
    return f


def osc(amp, period, phase=0.0, base=0.0):
    """A sine of `amp` about `base`, `period` ticks a cycle."""
    return lambda t: base + amp * math.sin(2 * math.pi * (t / period + phase))


def wave(keys, amp, period, t0, t1):
    """Direction keys with a side-to-side wave (x) of `amp` between ticks t0 and t1 (the refusing gauntlet)."""
    def f(t):
        w = smooth((t - t0) / 3) * (1 - smooth((t - t1) / 4))
        return tuple(vkeyed(keys, t) + np.array([amp * math.sin(2 * math.pi * (t - t0) / period) * w, 0.0, 0.0]))
    return f


def jab(side):
    """The fighting stance's jab: from the guard to straight ahead and back, the two arms in turn."""
    def f(t):
        k = max(0.0, side * math.sin(2 * math.pi * t / 29)) ** 3
        return tuple(np.asarray(GUARD) + (np.asarray(PUSH) - np.asarray(GUARD)) * k)
    return f


def aim_arm(r, base, arm, side, direction, face=None):
    """The arm (joint -> gauntlet) along `direction`, then turned about its own length so that the shield on it faces
    `face` (default outward and a little forward) as nearly as it can: aim_point alone leaves that roll to chance,
    and an arm swung in front of him showed its shield edge-on, a thin bar (gestures, 2026-10-29). The shield's face
    is the arm's outward side in DW2's idle (base)."""
    r.aim_point(arm, r.tip(arm), direction)
    axis = r.R[arm] @ r.tip(arm)
    axis /= np.linalg.norm(axis)
    out_local = base.R[arm].T @ np.array([float(side), 0.0, 0.0])   # the face in the arm's own frame
    want = np.array([side * 0.75, 0.0, -0.66]) if face is None else np.asarray(face, float)
    cur = r.R[arm] @ out_local
    cur -= axis * (cur @ axis)
    want = want - axis * (want @ axis)
    if np.linalg.norm(cur) < 1e-6 or np.linalg.norm(want) < 1e-6:
        return
    cur /= np.linalg.norm(cur)
    want /= np.linalg.norm(want)
    ang = math.degrees(math.atan2(np.cross(cur, want) @ axis, cur @ want))
    r.rotate(arm, axis_rot(axis, ang))


def gesture_frame(base, g, t):
    r, mid = base_pose(base)
    P = lambda name, default=0.0: track(g.get(name, default), t)   # noqa: E731
    r.translate(np.array([P("sway"), HIP_DROP + P("crouch"), P("shift")]))
    pivot = r.T[PELVIS].copy()
    q = axis_rot(Y, P("yaw")) @ axis_rot(Z, -P("roll")) @ axis_rot(X, P("lean"))
    for b in ROOT_LEVEL:   # the upper body about the hips (the thighs stay: the legs are placed below)
        if b not in (LEGS[0][0], LEGS[1][0]):
            turn(r, b, q, pivot)
    for th, sh, ft, side in LEGS:   # a foot that moves on the ground glides: move it only while it is lifted
        lift = P("lift_r" if side > 0 else "lift_l")
        fz = P("foot_r" if side > 0 else "foot_l")
        spread = P("spread_r" if side > 0 else "spread_l", g.get("spread", 0.0))
        target = np.array([mid[0] + side * (ANKLE_OUT + spread), base.T[ft][1] - lift, mid[2] + fz])
        r.ik(th, sh, ft, target, np.array([side * (0.15 + P("knees_out")), 0.0, -1.0]))
        toe = base.R[ft] @ base.tip(ft)
        flat = np.array([toe[0], 0.0, toe[2]])
        want = rot_to(flat, np.array([side * 0.12, 0.0, -1.0])) @ base.R[ft]
        r.rotate(ft, want @ r.R[ft].T)
    # the Brave Shield's halves on his back hang down and back from between the shoulders: leaning with the body
    # they swung out level behind him, and from the game's three-quarter camera one read as an arm raised up and back
    # (the toilet's squat; the user, 2026-10-29: "pooping animation still points one arm upwards which breaks the
    # character"). They keep hanging: `tuck` of the lean turned back (0 lying on his front). The shoulder plates too:
    # leaning in to push (36-41 degrees) the near one stood out behind his head edge-on, a bar (the arms are aimed
    # after, so only their joints move with it)
    for b in BACK_SHIELD + (ARMS[0][0], ARMS[1][0]):
        r.rotate(b, axis_rot(X, -P("tuck", 0.8) * P("lean")))
    for pad, arm, side in ARMS:
        keys = g.get("arm_r" if side > 0 else "arm_l", [(0, HANG)])
        v = np.asarray(keys(t), float) if callable(keys) else vkeyed(keys, t)
        v = v * np.array([side, 1.0, 1.0])
        aim_arm(r, base, arm, side, v / np.linalg.norm(v))
        r.rotate(pad, axis_rot(Z, -side * P("shrug")))   # the shoulders up (hunched) or down
    r.rotate(NECK, axis_rot(Y, P("head_yaw")) @ axis_rot(Z, -P("head_roll")) @ axis_rot(X, P("head_pitch")))
    return r


def _toilet_crouch(t):
    strain = 3 * math.sin(t * 2.4) * smooth((t - 16) / 4) * (1 - smooth((t - 31) / 2))
    return keyed([(0, 0), (10, 150), (44, 150), (54, 0)], t) + strain


def _unhappy_shake(t):
    return 18 * math.sin(2 * math.pi * (t - 12) / 14) * smooth((t - 12) / 4) * (1 - smooth((t - 36) / 6))


def _sleepy_head(t):
    return 8 + 26 * smooth(t / 15) * (1 - smooth((t - 15) / 4))


def _step(amp, period, sign):
    return lambda t: max(0.0, sign * amp * math.sin(2 * math.pi * t / period))


GESTURES = {
    # happy (0x05, 61 frames; a cry at 11, steps at 21 / 41): two fist pumps with little hops, a proud nod
    "happy": dict(ticks=61, loop=False,
                  crouch=[(0, 0), (6, 18), (10, -22), (14, 10), (18, 0), (24, 18), (28, -22), (32, 10), (36, 0),
                          (46, 4), (60, 0)],
                  head_pitch=[(0, 0), (9, -14), (16, -6), (27, -14), (34, -6), (44, 12), (50, -4), (60, 0)],
                  arm_r=[(0, HANG), (6, FIST_CHEST), (11, PUMP), (17, FIST_CHEST), (36, FIST_CHEST), (46, LOW), (60, HANG)],
                  arm_l=[(0, HANG), (20, HANG), (24, FIST_CHEST), (29, PUMP), (35, FIST_CHEST), (46, LOW), (60, HANG)],
                  lean=[(0, 0), (11, -6), (29, -6), (44, 4), (60, 0)]),
    # unhappy (0x07, 51): shoulders slump, head drops, a slow shake of the head, arms heavy
    "unhappy": dict(ticks=51, loop=False, crouch=[(0, 0), (10, 14), (40, 14), (50, 0)],
                    lean=[(0, 0), (10, 10), (40, 10), (50, 0)], shrug=[(0, 0), (10, -6), (40, -6), (50, 0)],
                    head_pitch=[(0, 0), (10, 28), (42, 28), (50, 0)], head_yaw=_unhappy_shake,
                    arm_r=[(0, HANG), (10, DROOP), (40, DROOP), (50, HANG)],
                    arm_l=[(0, HANG), (10, DROOP), (40, DROOP), (50, HANG)]),
    # eat (0x08, 41; the food is gone at frame 11, a munch at 20): a lean to the food, the bite at 11, chewing, a nod
    "eat": dict(ticks=41, loop=False, lean=[(0, 0), (8, 26), (11, 30), (15, 6), (34, 4), (40, 0)],
                crouch=[(0, 0), (8, 22), (11, 26), (15, 6), (40, 0)],
                head_pitch=[(0, 0), (8, 30), (10, 38), (12, 18), (15, -4), (18, 8), (21, -4), (24, 8), (27, -4),
                            (30, 6), (36, 10), (40, 0)],
                arm_r=[(0, HANG), (8, LOW), (16, LOW), (24, BELLY), (34, BELLY), (40, HANG)],
                arm_l=[(0, HANG), (8, LOW), (16, LOW), (40, HANG)]),
    # toilet (0x0A, 55; the drop at 32): down into a squat, knees out, gauntlets on the knees, a strain, relief, up
    # (the feet step out one at a time, lifted; they slid out along the ground, 2026-10-29)
    "toilet": dict(ticks=55, loop=False, crouch=_toilet_crouch,
                   spread_r=[(0, 0), (2, 0), (7, 38), (42, 38), (47, 0)],
                   lift_r=[(0, 0), (2, 0), (4.5, 30), (7, 0), (42, 0), (44.5, 30), (47, 0)],
                   spread_l=[(0, 0), (6, 0), (11, 38), (46, 38), (51, 0)],
                   lift_l=[(0, 0), (6, 0), (8.5, 30), (11, 0), (46, 0), (48.5, 30), (51, 0)],
                   knees_out=[(0, 0), (10, 0.9), (44, 0.9), (54, 0)],
                   lean=[(0, 0), (10, 16), (30, 18), (34, 8), (44, 10), (54, 0)],
                   head_pitch=[(0, 0), (10, 4), (30, 12), (34, -14), (40, -6), (54, 0)],
                   arm_r=[(0, HANG), (10, KNEES), (44, KNEES), (54, HANG)],
                   arm_l=[(0, HANG), (10, KNEES), (44, KNEES), (54, HANG)]),
    # praise (0x0B, 27; a cry at 12, a step at 22): chest out, head up, a proud nod, arms out at his sides
    "praise": dict(ticks=27, loop=False, lean=[(0, 0), (6, -10), (18, -10), (26, 0)],
                   crouch=[(0, 0), (5, 10), (9, -12), (13, 0), (26, 0)],
                   head_pitch=[(0, 0), (6, -16), (14, -16), (18, 14), (22, 0), (26, 0)],
                   arm_r=[(0, HANG), (6, OUT), (20, OUT), (26, HANG)], arm_l=[(0, HANG), (6, OUT), (20, OUT), (26, HANG)],
                   shrug=[(0, 0), (6, 6), (20, 6), (26, 0)]),
    # scold (0x0C, 25; a cry at 12): a flinch back behind the gauntlets, then head down, hunched
    "scold": dict(ticks=25, loop=False, shift=[(0, 0), (4, 40), (20, 30), (24, 0)],
                  lean=[(0, 0), (4, -12), (10, 16), (20, 16), (24, 0)], crouch=[(0, 0), (4, 10), (10, 18), (24, 0)],
                  head_pitch=[(0, 0), (4, -16), (10, 30), (20, 30), (24, 0)], shrug=[(0, 0), (4, 8), (20, 8), (24, 0)],
                  arm_r=[(0, HANG), (4, SHIELD), (9, SHIELD), (13, LOW), (20, LOW), (24, HANG)],
                  arm_l=[(0, HANG), (4, SHIELD), (9, SHIELD), (13, LOW), (20, LOW), (24, HANG)]),
    # refuse (0x0D, 41; "no" at 7): head turned away, a wave of the gauntlet, a half step back
    "refuse": dict(ticks=41, loop=False, head_yaw=[(0, 0), (6, 38), (30, 38), (40, 0)],
                   head_pitch=[(0, 0), (6, -8), (30, -8), (40, 0)], yaw=[(0, 0), (6, 12), (30, 12), (40, 0)],
                   shift=[(0, 0), (8, 25), (32, 25), (40, 0)],
                   arm_r=wave([(0, HANG), (6, FIST_CHEST), (30, FIST_CHEST), (40, HANG)], 0.45, 8, 6, 26),
                   arm_l=[(0, HANG), (40, HANG)]),
    # sick (0x0E, 21-frame loop): hunched, both hands on the stomach, a slow sway, head low
    "sick": dict(ticks=21, loop=True, crouch=16, lean=18, shrug=-4, head_pitch=24, roll=osc(5, 21), sway=osc(8, 21),
                 head_roll=osc(-4, 21), arm_r=[(0, BELLY)], arm_l=[(0, BELLY)]),
    # hungry (0x0F, 21 loop): one hand on the stomach, looking down at it, a droop and a sigh
    "hungry": dict(ticks=21, loop=True, crouch=osc(6, 21, 0, 12), lean=osc(4, 21, 0, 12), head_pitch=osc(6, 21, 0.1, 30),
                   shrug=-3, arm_r=[(0, BELLY)], arm_l=[(0, DROOP)]),
    # needs the toilet (0x10, 21 loop): knees in, fidgeting from foot to foot, hands low in front
    # (the feet where the standing idle has them: the game switches between the two as his need comes and goes)
    "toilet_need": dict(ticks=21, loop=True, crouch=12, knees_out=-0.45, sway=osc(10, 10.5),
                        lift_r=_step(22, 10.5, 1), lift_l=_step(22, 10.5, -1),
                        head_pitch=12, head_yaw=osc(10, 21), arm_r=[(0, LOW)], arm_l=[(0, LOW)]),
    # sleepy (0x11, 21 loop): the head sinking and catching itself, arms hanging, a little sway
    "sleepy": dict(ticks=21, loop=True, crouch=8, lean=6, head_pitch=_sleepy_head, roll=osc(3, 21),
                   arm_r=[(0, (0.22, 0.97, -0.05))], arm_l=[(0, (0.22, 0.97, -0.05))]),
    # tired (0x12, 21 loop): heavy breathing, hunched, arms limp
    "tired": dict(ticks=21, loop=True, crouch=osc(9, 21, 0, 22), lean=osc(4, 21, 0.25, 20),
                  head_pitch=osc(6, 21, 0.25, 22), shrug=osc(3, 21, 0.25, -5), arm_r=[(0, LIMP)], arm_l=[(0, LIMP)]),
    # unhappy mood (0x13, 21 loop): arms folded (the gauntlets in front), head low, a small shake
    "unhappy_mood": dict(ticks=21, loop=True, crouch=8, lean=6, head_pitch=22, head_yaw=osc(12, 21),
                         arm_r=[(0, FIST_CHEST)], arm_l=[(0, FIST_CHEST)]),
    # flagged scold (0x19, 11 loop): a head-down sulk, hunched, breathing
    "scold_sulk": dict(ticks=11, loop=True, crouch=osc(3, 11, 0, 16), lean=14, shrug=7,
                       head_pitch=osc(3, 11, 0.25, 30), arm_r=[(0, LOW)], arm_l=[(0, LOW)]),
    # 0x15 (31): getting up from the ground: lying on his front, pushing up, a knee, standing
    "get_up": dict(ticks=31, loop=False, tuck=0.0, ease_in=False, lean=[(0, 84), (8, 80), (15, 45), (22, 14), (30, 0)],
                   crouch=[(0, 300), (8, 260), (15, 170), (22, 60), (30, 0)],
                   head_pitch=[(0, -60), (8, -50), (15, -20), (30, 0)],
                   arm_r=[(0, (0.3, 0.6, -0.75)), (8, (0.2, 0.95, -0.2)), (15, KNEES), (24, HANG), (30, HANG)],
                   arm_l=[(0, (0.3, 0.6, -0.75)), (8, (0.2, 0.95, -0.2)), (15, KNEES), (24, HANG), (30, HANG)],
                   # the feet step, lifted (they slid along the ground, 2026-10-29): the left knee up and forward,
                   # the right foot in under him, the left back beside it
                   foot_l=[(0, 60), (8, 60), (14, -30), (23, -30), (28, 0)],
                   lift_l=[(0, 0), (8, 0), (11, 40), (14, 0), (23, 0), (25.5, 25), (28, 0)],
                   foot_r=[(0, 60), (16, 60), (22, 0)], lift_r=[(0, 0), (16, 0), (19, 40), (22, 0)]),
    # 0x16 (21): the nod, fired up ("get rid of Biyomon!")
    "nod": dict(ticks=21, loop=False, head_pitch=[(0, 0), (4, 22), (8, -6), (11, 20), (15, -4), (20, 0)],
                crouch=[(0, 0), (4, 10), (8, -6), (12, 6), (20, 0)],
                arm_r=[(0, HANG), (5, FIST_CHEST), (9, PUMP), (15, FIST_CHEST), (20, HANG)], arm_l=[(0, HANG), (20, HANG)]),
    # 0x17 (31 loop): dizzy: wobbling, the head circling, a stagger from foot to foot, arms loose
    "dizzy": dict(ticks=31, loop=True, roll=osc(9, 31), sway=osc(26, 31), lean=osc(6, 15.5, 0.2, 8),
                  head_roll=osc(-14, 31, 0.15), head_pitch=osc(10, 15.5, 0.0, 10), head_yaw=osc(12, 31, 0.4),
                  lift_r=_step(26, 31, 1), lift_l=_step(26, 31, -1),
                  arm_r=lambda t: (0.35 + 0.25 * math.sin(2 * math.pi * t / 31), 0.9, -0.2),
                  arm_l=lambda t: (0.35 - 0.25 * math.sin(2 * math.pi * t / 31), 0.9, -0.2)),
    # 0x18 (11 loop): ready, gauntlets up, a light bounce
    "ready": dict(ticks=11, loop=True, crouch=osc(6, 11, 0, 14), lean=8, arm_r=[(0, GUARD)], arm_l=[(0, GUARD)]),
    # 0x1B (23 loop; effort cries at 3 / 14): pushing a boulder: leaning in, arms straight ahead, legs braced, two shoves
    "push": dict(ticks=23, loop=True, lean=osc(5, 11.5, 0, 36), crouch=osc(8, 11.5, 0, 40), shift=-30, foot_r=-50,
                 foot_l=110, spread=6, head_pitch=-22, arm_r=[(0, PUSH)], arm_l=[(0, PUSH)]),
    # 0x1C (29 loop): a fighting stance, jabbing the air left and right
    "jab": dict(ticks=29, loop=True, crouch=18, lean=10, spread=20, foot_r=-30, foot_l=35, yaw=osc(10, 29),
                arm_r=jab(1), arm_l=jab(-1)),
}
GESTURE_SLOTS = {"happy": 0x05, "unhappy": 0x07, "eat": 0x08, "toilet": 0x0A, "praise": 0x0B, "scold": 0x0C,
                 "refuse": 0x0D, "sick": 0x0E, "hungry": 0x0F, "toilet_need": 0x10, "sleepy": 0x11, "tired": 0x12,
                 "unhappy_mood": 0x13, "scold_sulk": 0x19, "get_up": 0x15, "nod": 0x16, "dizzy": 0x17,
                 "ready": 0x18, "push": 0x1B, "jab": 0x1C}

# (slot, name, kind, args): the template's slots and their distances per loop (MetalGreymon: walk / slow walk / run
# and the battle walks 500 / 500 / 1000 / 500 / 1000)
WALK = Gait(ticks=20, dist=500, duty=0.55, lift=55, bob=7, sway=9, lean=6, yaw=6, twist=5, arm=16, elbow=10)
SLOW = Gait(ticks=24, dist=500, duty=0.58, lift=45, bob=6, sway=10, lean=5, yaw=5, twist=4, arm=12, elbow=8)
# the runs: 2.9 steps a second instead of the walk's 2 (14 ticks to 700 units: the template's speed, 1000 per 20),
# footsteps 2 ticks into each step as the template's sounds are re-timed (frames 4 / 14 of 21 -> ticks 2 / 9 of 14)
RUN = Gait(ticks=14, dist=700, duty=0.38, lift=85, bob=10, sway=16, lean=28, yaw=12, twist=10, arm=36, elbow=45,
           crouch=6, flight=True, pitch=4.0, lag=0.06, roll=7.0, push=15, phase=2 / 14)
BATTLE_WALK = Gait(ticks=20, dist=500, duty=0.55, lift=45, bob=6, sway=8, lean=10, yaw=5, twist=4, arm=6, elbow=0,
                   guard=35, crouch=8)
BATTLE_RUN = Gait(ticks=14, dist=700, duty=0.38, lift=75, bob=9, sway=12, lean=26, yaw=9, twist=6, arm=8, elbow=0,
                  guard=35, crouch=8, flight=True, pitch=3.0, lag=0.06, roll=5.0, push=12, phase=2 / 14)
def _recoil(t):
    return 5.0 * math.sin(t * 2.7) * smooth((t - 23) / 1) * (1 - smooth((t - 27) / 2))


# Techs keyframed like the gestures (gesture_frame), starting and ending in the battle stance: its feet (25 wider,
# the +x foot 14 back, the -x one 14 ahead) and guard; the template's length, so its root motion and sounds stay.
# Tremar (the user, 2026-10-31: "Tremor should be a hit to the ground"; it was MetalGreymon's, retargeted, a reach
# low ahead): its EFE (tech 40) starts the quake at frame 23 (tick_0e18: ls32[0] == 23) and the rocks 3 later, the
# cry at 19. A crouch, a leap with the right gauntlet drawn back at shoulder height (about level, not up),
# down onto the left knee driving the gauntlet into the ground at 23, a recoil, the feet stepping back into the
# stance (lifted, and done before the last 4 frames' blend into the stance, which flattened a step into a slide).
# Agent Z (2026-11-22; the user: "fix please" to the leftovers): the right arm swung LOW -> drawn back in 2 ticks of the
# 6 (t14-15, 300-355 units a tick at the gauntlet) and back -> into the ground in 2 (t22-23, 400): four one-tick pops
# in species_anim_check. Now along great circles (arc): the draw-back spread over t11-17, held to 19, the blow speeding
# up over t19-23 (u ** 1.6) into the ground on 23 as before, a small rebound by 25; every other key unchanged.
TECH_GESTURES = {
    "tremor": (0x33, dict(
        ticks=35,
        crouch=[(0, 0), (4, 0), (11, 70), (13, 40), (16, -140), (18, -155), (20, -110), (22, 40), (23, 120),
                (26, 128), (29, 110), (34, 0)],
        lift_r=[(0, 0), (12, 0), (16, 140), (18, 165), (20, 130), (22, 0), (25, 0), (26.5, 45), (28, 0)],
        lift_l=[(0, 0), (12, 0), (16, 140), (18, 165), (20, 130), (22, 0), (28, 0), (29.5, 45), (31, 0)],
        foot_r=[(0, 14), (15, 14), (20, -40), (25, -40), (28, 14)],
        foot_l=[(0, -14), (15, -14), (20, 110), (28, 110), (31, -14)],
        spread_r=[(0, 25), (15, 25), (20, 40), (25, 40), (28, 25)],
        spread_l=[(0, 25), (15, 25), (20, 40), (28, 40), (31, 25)],
        lean=[(0, 0), (4, 0), (11, 14), (16, -8), (19, -12), (23, 42), (28, 38), (34, 0)],
        yaw=[(0, 0), (11, -10), (18, -22), (23, 12), (28, 10), (34, 0)],
        sway=_recoil,
        head_pitch=[(0, 0), (11, 4), (18, -10), (23, -24), (28, -22), (34, 0)],
        arm_r=arc([(0, GUARD, "s"), (4, GUARD, "s"), (11, LOW, "s"), (17, (0.40, -0.15, 0.90), "s"),
                   (19, (0.35, -0.10, 0.93), "s"), (23, (0.05, 0.95, -0.30), "in1.6"), (25, (0.08, 0.88, -0.47), "out2"),
                   (28, (0.05, 0.93, -0.36), "s"), (34, GUARD, "s")]),
        arm_l=[(0, GUARD), (4, GUARD), (11, LOW), (17, (0.45, 0.45, 0.60)), (23, (0.35, 0.75, 0.45)),
               (28, (0.35, 0.75, 0.45)), (34, GUARD)])),
    # Terra Force (the user, 2026-10-31: "Replace powercrane with a really good move"; new_techs.json id 112, on Power
    # Crane's slot and length, 41 frames, its cry at 11): the ball gathers from frame 3 at the effect's anchor 800
    # over his feet (held there until the throw) and is thrown at 26 (fire_frame). Both arms raised to hold it over
    # his head (the move's own pose: the one gesture where his arms go up), the hands on the ball until the throw
    # (it does not follow them), a slight lean back with it growing, the throw forward and down at the opponent, a
    # follow-through; the feet stay in the battle stance throughout.
    "terra_force": (0x34, dict(
        ticks=41,
        spread=25, foot_r=14, foot_l=-14,
        crouch=[(0, 0), (4, 0), (10, -6), (20, 10), (23, 26), (26, 40), (31, 36), (37, 0)],
        lean=[(0, 0), (4, 0), (12, -4), (20, -6), (24, -8), (26, 20), (31, 18), (37, 0)],
        tuck=0.5,
        head_pitch=[(0, 0), (8, -10), (20, -14), (23, -8), (26, -12), (31, -10), (37, 0)],
        shrug=[(0, 0), (12, 6), (23, 8), (26, 0)],
        arm_r=[(0, GUARD), (4, GUARD), (10, (0.45, -0.30, -0.80)), (16, (0.28, -0.86, -0.42)),
               (24, (0.27, -0.88, -0.36)), (26, (0.12, 0.10, -0.99)), (31, (0.15, 0.25, -0.95)), (37, GUARD)],
        arm_l=[(0, GUARD), (4, GUARD), (10, (0.45, -0.30, -0.80)), (16, (0.28, -0.86, -0.42)),
               (24, (0.27, -0.88, -0.36)), (26, (0.12, 0.10, -0.99)), (31, (0.15, 0.25, -0.95)), (37, GUARD)])),
    # Giga Destroyer, his finisher (the user, 2026-11-04, after "Have a look at wargraymons ult. It's not working": the
    # quick fix, MetalGreymon's volley kept; slot 0x36 on MetalGreymon's 51 frames, it was DW2's generic cast clip):
    # EFEDAT tech 0x4F fires two missiles each at ticks 30, 35 and 40 from launchers in front of his chest (bone 2, its
    # place and turn set by g14_battle_patch_sources.py's bone fix). He braces, swings both arms wide and back to
    # bare the chest, leans back into it, and jolts back at each salvo; then the battle stance again.
    "giga_destroyer": (0x36, dict(
        ticks=51,
        spread=25, foot_r=14, foot_l=-14,
        crouch=[(0, 0), (4, 0), (12, 24), (28, 30), (43, 26), (48, 0)],
        lean=lambda t: keyed([(0, 0), (4, 0), (12, -8), (26, -12), (43, -10), (48, 0)], t)
        - sum(6.0 * max(0.0, 1.0 - abs(t - (f + 1)) / 2.0) for f in (30, 35, 40)),
        shrug=[(0, 0), (12, -6), (26, -8), (43, -6), (48, 0)],
        head_pitch=[(0, 0), (10, -8), (26, -4), (43, -4), (48, 0)],
        arm_r=[(0, GUARD), (4, GUARD), (12, (0.80, 0.35, 0.45)), (26, (0.85, 0.15, 0.50)), (43, (0.85, 0.15, 0.50)),
               (48, GUARD)],
        arm_l=[(0, GUARD), (4, GUARD), (12, (0.80, 0.35, 0.45)), (26, (0.85, 0.15, 0.50)), (43, (0.85, 0.15, 0.50)),
               (48, GUARD)])),
}

# ---- sleep (slot 0x09; --sleep, drafts; the user, 2026-11-12: "Sleep animation for WarGreymon is weird"). partner.c
# partnerTickSleep plays 0x0B (praise) to its end, then 0x09 until frameCount-5, fades to black over 40 ticks while
# 0x09 runs on and holds its last frame, and wakes him with the idle 0x00 under the fade-in. His 0x09 was the builder's
# "lie:100" (his idle eased per bone into DW2's knockdown pose on MetalGreymon's timing): he fell backwards stiff as a
# plank, his feet sinking up to 100 units into the floor and skating 340 forward, landed on his back with his legs
# spread, then MetalGreymon's root motion slid him 180 further along the floor on his back (work/out/
# warg_sleep_20261112). Two drafts for the user to choose from, both on a still root (the 0x09 frames file brings its
# own root track: no slide), 51 frames (the builder re-times MetalGreymon's sleepy cry, frame 12 of 41, to 15), from
# the idle's first frame (where 0x0B ends): a yawn and stretch, a slump, down into a squat (his feet are 200 units long:
# a kneel's toe-down turn dug them into the floor), then
#   "side": down onto his hip behind his feet and onto his right side, knees drawn up, the lower arm (one rigid piece
#     with its gauntlet: he has no elbow) on the floor by his head, the upper one along his side, the Brave Shield's
#     halves swung shut behind his back (out like wings, the upper one stood up into the air and the lower one lifted
#     him off the floor). Posed upright (legs by IK, arms, head), then the whole body rolled onto his side about a point
#     on the floor beside the lower foot and set down so that its lowest point touches the floor.
#   "sit": back onto his seat, the feet shuffling forward a little (lifted while they move), knees up, the arms laid
#     over the knees, the head sinking onto his chest; the seat drop solved so that his seat just touches the floor at
#     the end (sit_setup), the hips raised wherever it would go under the floor on the way down.
# Then one slow breath, ending where it started (the game holds the last frame under the fade).
SLEEP_TICKS = 51
SLEEP_LEGS = dict(thigh_low=55.0, thigh_high=72.0, knee=118.0, splay=10.0)   # curled up on his side, in the body frame
SLEEP_ARMS = dict(low=(0.30, -0.80, -0.52), high=(-0.15, 0.85, -0.50))      # lying (x times the side he lies on)
# (the Tamer stands within 2.5 radii, 367 units, in front of him when he lies down (getPartnerTamerCloseness), and
# may stand as close as the two collision boxes allow: 147 + 100; the idle's claws reach 188 forward. Both drafts
# move the body back as he gets down and keep within about 200 of the idle's front)
SLEEP_SHIELD = 12.0
SEAT = (2, 19, 18, 24, 15, 20)   # what he sits on: pelvis, loincloth, waist plates, thighs


def _sleep_breath(t):
    return 0.5 - 0.5 * math.cos(2 * math.pi * min(1.0, max(0.0, (t - 40) / 10)))


_YAWN = dict(   # 0-21: the yawn and stretch (the cry at 15), the slump
    lean=[(0, 0), (3, 0), (12, -10), (16, -6), (22, 12)],
    shrug=[(0, 0), (3, 0), (11, 9), (16, 9), (20, -5)],
    head_pitch=[(0, 0), (3, 0), (11, -24), (15, -26), (21, 24)])
STRETCH = (0.60, 0.72, 0.30)   # the yawn's stretch: out to the sides, down and back, opening the chest
SQUAT = (0.40, 0.78, -0.48)    # squatting: hanging out beside the knees (laid over them the gauntlets reached 296 ahead)
_ARMS_YAWN = [(0, HANG), (3, HANG), (10, STRETCH), (15, STRETCH), (21, DROOP)]
SLEEPS = {
    "side": dict(
        ticks=SLEEP_TICKS, down=-1, floor="touch",
        lean=_YAWN["lean"] + [(26, 16), (36, 22)],
        crouch=[(0, 0), (3, 0), (12, -4), (17, 10), (26, 150)],
        knees_out=[(0, 0), (17, 0), (25, 0.5), (34, 0.0)],
        shrug=_YAWN["shrug"],
        head_pitch=_YAWN["head_pitch"] + [(28, 26), (37, 14)],
        head_roll=[(0, 0), (28, 0), (38, 18)],
        foot_pitch=[(0, 0), (26, 0), (36, 40)],
        curl=[(0, 0), (25, 0), (36, 1)],
        roll=[(0, 0), (25, 0), (36, 86), (40, 82)],
        back=[(0, 0), (24, 0), (34, 60)],                     # down onto the hip behind his feet
        arm_low=_ARMS_YAWN + [(26, SQUAT), (37, "low")],
        arm_high=_ARMS_YAWN + [(26, SQUAT), (37, "high")],
        breath=_sleep_breath),
    "sit": dict(
        ticks=SLEEP_TICKS, down=-1, floor="lift",
        lean=_YAWN["lean"] + [(26, 22), (31, 12), (36, 14), (40, 18)],
        crouch=[(0, 0), (3, 0), (12, -4), (17, 10), (26, 150)],
        seat=[(0, 0), (26, 0), (33, 1)],                      # from the squat down onto his seat (sit_setup)
        back=[(0, 0), (26, 0), (33, 110)],                    # the hips going back behind the feet as he sits
        # the feet shuffle forward and a little out, one after the other, lifted before they move and set down after
        foot_r=[(0, 0), (31, 0), (35, -25)], lift_r=[(0, 0), (30, 0), (32.5, 20), (35.5, 0)],
        spread_r=[(0, 0), (31, 0), (35, 18)],
        foot_l=[(0, 0), (34, 0), (38, -20)], lift_l=[(0, 0), (33, 0), (35.5, 20), (38.5, 0)],
        spread_l=[(0, 0), (34, 0), (38, 18)],
        knees_out=[(0, 0), (17, 0), (25, 0.5), (36, 0.35)],
        shrug=_YAWN["shrug"] + [(36, -3), (40, -7)],
        head_pitch=_YAWN["head_pitch"] + [(27, 18), (33, 8), (40, 38)],
        head_roll=[(0, 0), (33, 0), (41, 9)],
        arm_low=_ARMS_YAWN + [(26, SQUAT), (27, SQUAT), (33, "knee")],
        arm_high=_ARMS_YAWN + [(26, SQUAT), (28, SQUAT), (34, "knee")],
        breath=_sleep_breath),
}
_MESH = {}


def _mesh_low(r, bones=None):
    """The lowest point (largest y) of the meshes of `bones` (default: all) in pose r."""
    low = -1e9
    for b in bones or range(1, len(r.skel)):
        o = r.skel[b][0]
        if o < 0:
            continue
        if b not in _MESH:
            ob = r.mmd.tmd.objects[o]
            _MESH[b] = np.array([struct.unpack_from("<3h", r.mmd.tmd.vpool, (ob["v_index"] + j) * 8)
                                 for j in range(ob["nv"])], float)
        low = max(low, float((_MESH[b] @ r.R[b].T + r.T[b])[:, 1].max()))
    return low


def sit_setup(base, s):
    """The "sit" draft's extra drop (s["drop"]) at seat = 1: lowered until his seat just touches the floor, the feet
    where its last frame has them."""
    s["drop"] = 0.0
    for _ in range(6):
        r = sleep_frame(base, s, s["ticks"] - 1, floor=False)
        s["drop"] -= _mesh_low(r, SEAT)


def sleep_frame(base, s, t, floor=True, rise=0.0):
    """Tick t of the sleep `s` (SLEEPS); `rise`: the hips that much higher (the sitting draft's floor rule)."""
    P = lambda name, default=0.0: track(s.get(name, default), t)   # noqa: E731
    down = s["down"]
    r, mid = base_pose(base)
    feet_z = {th: r.T[th][2] for th, _, _, _ in LEGS}   # the idle has each foot under its hip joint (idle_frame)
    r.translate(np.array([0.0, HIP_DROP + P("crouch") + P("seat") * s.get("drop", 0.0) - rise, P("back")]))
    pivot = r.T[PELVIS].copy()
    breath = P("breath")
    for b in ROOT_LEVEL:   # the upper body leaned about the hips (the thighs: by the leg IK below)
        if b not in (LEGS[0][0], LEGS[1][0]):
            turn(r, b, axis_rot(X, P("lean")), pivot)
    r.rotate(CHEST, axis_rot(X, -2.0 * breath))
    curl = P("curl")
    for th, sh, ft, side in LEGS:
        low = side == down
        l1 = np.linalg.norm(base.T[sh] - base.T[th])
        l2 = np.linalg.norm(base.T[ft] - base.T[sh])
        hip = r.T[th]
        # on the floor where the idle has the feet, or stepped (lifted while they move: no glide)
        r_ = side > 0
        stand = np.array([mid[0] + side * (ANKLE_OUT + P("spread_r" if r_ else "spread_l")),
                          base.T[ft][1] - P("lift_r" if r_ else "lift_l"), feet_z[th] + P("foot_r" if r_ else "foot_l")])
        # curled: the thigh `thigh_*` degrees forward of straight down, the shin folded back `knee` degrees from it
        th_a = math.radians(SLEEP_LEGS["thigh_low" if low else "thigh_high"])
        kn = math.radians(SLEEP_LEGS["knee"])
        d1 = np.array([0.0, math.cos(th_a), -math.sin(th_a)])
        d2 = np.array([0.0, math.cos(th_a - kn), -math.sin(th_a - kn)])
        c = hip + l1 * d1 + l2 * d2 + np.array([side * SLEEP_LEGS["splay"], 0.0, 0.0])
        r.ik(th, sh, ft, stand + (c - stand) * curl, np.array([side * (0.15 + P("knees_out")), 0.0, -1.0]))
        toe = base.R[ft] @ base.tip(ft)
        flat = np.array([toe[0], 0.0, toe[2]])
        want = axis_rot(X, P("foot_pitch")) @ rot_to(flat, np.array([side * 0.12, 0.0, -1.0])) @ base.R[ft]
        r.rotate(ft, want @ r.R[ft].T)
    for b in BACK_SHIELD + (ARMS[0][0], ARMS[1][0]):   # the back shield and shoulder plates hang as standing
        r.rotate(b, axis_rot(X, -0.8 * P("lean")))
    # lying on his side the Brave Shield's halves (out from his shoulders like wings) would stand up into the air on
    # the upper side and lift him off the floor on the lower: swung shut behind his back with the curl, each about
    # the body's up axis like a door, until it points `SLEEP_SHIELD` degrees out from straight back
    up = r.T[NECK] - r.T[PELVIS]
    up /= np.linalg.norm(up)
    for b in BACK_SHIELD:
        tip = r.R[b] @ r.tip(b)
        out = math.degrees(math.atan2(tip[0], tip[2]))   # + toward +x, from straight back (+z)
        sx = 1.0 if out > 0 else -1.0
        r.rotate(b, axis_rot(up, -sx * (abs(out) - SLEEP_SHIELD) * curl * s.get("shield", 1.0)))
    for (pad, arm, side), (_, sh, _, _) in zip(ARMS, LEGS):
        keys = s["arm_low" if side == down else "arm_high"]
        lying = SLEEP_ARMS["low" if side == down else "high"]
        # "knee": laid over the knee (from the arm's joint through a point just above, ahead of and outside the knee:
        # the knees are closer together than the shoulders, and the long gauntlets crossed in front of him)
        knee = r.T[sh] + np.array([side * 45.0, -30.0, -10.0]) - r.T[arm]
        knee = knee / np.linalg.norm(knee) * np.array([side, 1.0, 1.0])
        keys = [(k, lying if v in ("low", "high") else tuple(knee) if v == "knee" else v) for k, v in keys]
        v = vkeyed(keys, t) * np.array([side, 1.0, 1.0])
        aim_arm(r, base, arm, side, v / np.linalg.norm(v))
        lifts = side != down or "roll" not in s   # the breath lifts the shoulders (lying: the upper one)
        r.rotate(pad, axis_rot(Z, -side * (P("shrug") + (2.0 * breath if lifts else 0.0))))
    r.rotate(NECK, axis_rot(Z, down * P("head_roll")) @ axis_rot(X, P("head_pitch")))
    # onto his side: everything turned about a point on the floor under the lower hip, then set down on the floor
    roll = P("roll") + (1.5 * breath if "roll" in s else 0.0)   # lying, the breath rocks him a little
    if roll:
        q = axis_rot(Z, down * roll)   # a turn about +z takes the top of the body to +x (y is down)
        pivot = np.array([mid[0] + down * (ANKLE_OUT + 40.0), 0.0, r.T[PELVIS][2]])
        for b in ROOT_LEVEL:
            turn(r, b, q, pivot)
    if not floor:
        return r
    low = _mesh_low(r)
    if s["floor"] == "touch":   # lying: set down on the floor (standing, the feet are where the idle has them)
        r.translate(np.array([0.0, -low * smooth((t - 18) / 6), 0.0]))
    else:   # sitting: the hips raised until his seat is out of the floor, the feet staying on it
        seat = _mesh_low(r, SEAT)
        if seat > 0.5 and rise < 200:
            return sleep_frame(base, s, t, floor, rise + seat)
    return r


ANIMS = [
    ("buster_dive", 0x32, ("dive", DIVE_TICKS, {})),
    *[(name, slot, ("tech_gesture", name)) for name, (slot, _) in TECH_GESTURES.items()],
    *[(name, slot, ("gesture", name)) for name, slot in GESTURE_SLOTS.items()],
    ("idle", 0x00, ("idle", 40, {})),
    ("battle_idle", 0x21, ("idle", 24, {"guard": 35, "wide": 25, "bounce": 8})),
    ("walk", 0x02, ("gait", WALK)),
    ("slow_walk", 0x03, ("gait", SLOW)),
    ("run", 0x04, ("gait", RUN)),
    ("battle_walk_low", 0x23, ("gait", BATTLE_WALK)),
    ("battle_walk", 0x24, ("gait", BATTLE_RUN)),
]


def setup(base):
    """ROOT_LEVEL, TOE and DIVE_ROOT from the rig."""
    global ROOT_LEVEL, TOE, DIVE_ROOT
    ROOT_LEVEL = [b for b in range(1, len(base.skel)) if base.skel[b][1] == 0]
    blob = base.mmd.anim.anims[base.mmd.anim.table[0x32]]
    DIVE_ROOT = [f[0][8] for f in A.play(blob, base.n, ticks=DIVE_TICKS, keep_root=True)]
    ft = LEGS[0][2]
    ob = base.mmd.tmd.objects[base.skel[ft][0]]
    vs = np.array([struct.unpack_from("<3h", base.mmd.tmd.vpool, (ob["v_index"] + j) * 8) for j in range(ob["nv"])],
                  float) @ base.R[ft].T   # from the ankle, in model space
    tip = vs[np.argmin(vs[:, 2])]          # the most forward point (-z)
    TOE = (-tip[2], tip[1])


def main():
    a = sys.argv[1:]
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    sleep_only = "--sleep" in a
    a = [x for i, x in enumerate(a) if x not in ("--only", "--sleep") and (i == 0 or a[i - 1] != "--only")]
    if len(a) != 2:
        sys.exit("usage: dw1_warg_anims.py <built species dir> <out dir> [--only NAME,...] [--sleep]")
    base = Rig(a[0])
    setup(base)
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    # --sleep: only the sleep drafts (SLEEPS, slot 0x09), never written by a plain run
    anims = [(f"sleep_{name}", 0x09, ("sleep", name)) for name in SLEEPS] if sleep_only else ANIMS
    for name, slot, (kind, *args) in anims:
        if only and name not in only:
            continue
        loop = True
        if kind == "gait":
            g = args[0]
            frames = [gait_frame(base, g, t).frame() for t in range(g.ticks + 1)]
            root, note = root_track(g), f"{g.dist} units forward per {g.ticks}-tick loop"
        elif kind == "gesture":   # a care / mood / script gesture (GESTURES): one-shot or loop, still root
            g = GESTURES[args[0]]
            ticks = g["ticks"]
            frames = [gesture_frame(base, g, t).frame() for t in range(ticks + (1 if g["loop"] else 0))]
            if not g["loop"]:
                stand = idle_frame(base, 0, 40).frame()
                for t in range(4):   # (getting up starts from lying on the ground, not from standing)
                    w = smooth(t / 4)
                    if g.get("ease_in", True):
                        frames[t] = blend_frames(stand, frames[t], w)
                    frames[-1 - t] = blend_frames(stand, frames[-1 - t], w)
            loop = g["loop"]
            root = [[0.0] * 6 for _ in frames]
            note = f"a {ticks}-frame {'loop' if loop else 'gesture'} on his stance"
        elif kind == "sleep":   # lying down to sleep: from the standing idle's first frame (0x0B ends there), held
            g = SLEEPS[args[0]]
            if "seat" in g:
                sit_setup(base, g)
            stand = idle_frame(base, 0, 40).frame()
            frames = [sleep_frame(base, g, t).frame() for t in range(g["ticks"])]
            for t in range(3):
                frames[t] = blend_frames(stand, frames[t], smooth(t / 3))
            loop, root = False, [[0.0] * 6 for _ in frames]
            note = f"a {g['ticks']}-frame lie-down, held (the root still)"
        elif kind == "tech_gesture":   # a technique keyframed like a gesture, eased from / into the battle stance
            g = TECH_GESTURES[args[0]][1]
            stance = idle_frame(base, 0, 24, guard=35, wide=25, bounce=8).frame()
            frames = [gesture_frame(base, g, t).frame() for t in range(g["ticks"])]
            for t in range(4):
                w = smooth(t / 4)
                frames[t] = blend_frames(stance, frames[t], w)
                frames[-1 - t] = blend_frames(stance, frames[-1 - t], w)
            root, loop, note = None, False, f"a {g['ticks']}-frame technique on the template's timing"
        elif kind == "dive":   # a technique: a one-shot of the template's length (its root motion and sounds kept);
            ticks, _ = args    # it starts and ends in the battle stance
            stance = idle_frame(base, 0, 24, guard=35, wide=25, bounce=8).frame()
            frames = [dive_frame(base, t).frame() for t in range(ticks)]
            for t in range(4):   # eased from the battle stance and back into it (frame values, angles the short way)
                w = smooth(t / 4)
                frames[t] = blend_frames(stance, frames[t], w)
                frames[-1 - t] = blend_frames(stance, frames[-1 - t], w)
            root, loop, note = None, False, f"a {ticks}-frame technique on the template's timing"
        else:
            ticks, kw = args
            frames = [idle_frame(base, t % ticks, ticks, **kw).frame() for t in range(ticks + 1)]
            root = [[0.0] * 6 for _ in range(ticks + 1)]   # standing still (the builder needs a root track
            note = f"a {ticks}-tick standing loop"              # when the length differs from the template's)
        if loop:
            frames[-1] = frames[0]   # the loop closes on itself
        doc = {"_comment": (f"WarGreymon's {name} (slot {slot:#04x}; dw1_warg_anims.py): {note}, for dw1_new_species.py "
                            "--slot-frames. Per tick, per bone 1..n-1 of the build's skeleton: [rx, ry, rz, x, y, z] (DW1 "
                            "frame angles, 4096 a turn; offset from the parent bone); root: bone 0 per tick. loop: the "
                            "last frame equals the first."),
               "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": loop,
               "frames": [[[round(v, 1) for v in b] for b in f] for f in frames]}
        if root:
            doc["root"] = [[round(v, 1) for v in r] for r in root]
        keys = ("_comment", "stem", "bone_count", "skeleton", "loop") + (("root",) if root else ())
        lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in keys),
                 ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]), ' ]', '}']
        path = out / f"warg_{name}.frames.json"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{path}: slot {slot:#04x}, {len(frames)} frames, {note}")


if __name__ == "__main__":
    main()
