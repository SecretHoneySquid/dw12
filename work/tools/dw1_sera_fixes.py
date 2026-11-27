# Writes Seraphimon's (SERA) 2026-11-18 animation fixes as frames files for species_slot_splice.py SLOT=FILE: a new
# happy emote (0x05), a toilet squat (0x0A), a kneel-and-spring gesture (0x15) and his finisher (0x35) as a self-heal
# built on his own descent from the sky (0x1C); posed on the live build's skeleton.
#   python -P -E dw1_sera_fixes.py <built species dir: work/out/species/SERA> <out dir> [--only happy,toilet,kneel,ult]
# The user (2026-11-18, GIFs of his field / care slots): "2 looks like he is jerking off, 6 looks like the sprite is
# breaking 12 is breaking, rest are good" (0x05, 0x0A, 0x15); "0x1C should be utilized in his ult animation imo. he
# jumps up and flashes, and heals himself fully both hp and mp" ("why would he hit himself with his ult? He hsould
# just heal lol"). All three slots were Angemon's retargeted onto his heavier DW2 body:
# - 0x05 (happy): Angemon twirls his staff in front of his hips; Seraphimon has no staff, so his -x hand sawed back
#   and forth in front of his crotch (35-106 units off the middle, 70 below the hip joints) for 87 ticks. Now a cheer:
#   both fists thrown up beside the head, the wings fanned open and beating twice, a light bounce on planted feet,
#   head up, then back down to the idle (49 ticks). From tick 5 to 40 the hands are at the shoulders or above; they
#   rise from and go back to the idle's hands at his sides (nearest wrist to the crotch 130, was 35).
# - 0x0A (toilet): Angemon's squat on his longer legs sank the body to 130 under the floor (feet and shins in it), the
#   front cloth went straight down through the floor and the ten wings swung about and twisted into a jumble. Now a
#   squat posed by IK on his own legs: feet planted a little wider, knees forward and out, hips 95 down, the torso
#   leaning in, hands on the knees, the front cloth swung forward about its top just enough to stay 6 above the
#   floor (clear_cloth), the wings held still and a little raised; two small strains, then up again (41 ticks, the
#   template's length).
# - 0x15 (a script gesture: Angemon gets up from lying face down and springs to his feet): it started sprawled 166
#   under the floor (a 773-unit pop from the idle), the wings swept through the ground and the knees bent backwards
#   in the jump. Now from the idle he drops to one knee (the -x knee on the floor, the +x foot forward), bows his
#   head, then springs up into a small hop, arms and wings flung open, and lands back in the idle (39 ticks). No
#   script plays it for him (a Mega Cup opponent only); the F1 Anims page does.
# - 0x35 (his finisher, Hand of Fate's slot): the heal (game side: g16_heal_finisher_patch_sources.py, no shot, no
#   damage; the flash and the refill at the tick in species.json "finisher_heal"). From the battle stance (0x21's
#   first frame, which the game also holds through the finisher's charge-up) he crouches, springs up along his own
#   0x1C descent played backwards (timed as a thrown ball rises), hovers through 0x1C's float (its top on tick 26:
#   the flash, the heal and his cry, the template slot's one sound cue, put there by the file's "sound_frames"),
#   floats down on 0x1C's descent (faster), lands in its crouch and eases back to the battle stance (71 ticks). The
#   jump is 0.4 of 0x1C's height, ~260 up (its top, 606-649 above the floor, would leave the arena's close cameras: at
#   0.7, ~450 up, the camera behind the partner lost his upper body in game, g11_test 11-18 22:55); parts that 0x1C's
#   landing puts in the floor (39-49) are lifted out.
# Poses are built in model space (DW1 axes: x his left, y down, he faces -z) with dw1_roof_anims.Rig: the legs and
# arms by two-bone IK whose bend plane is the idle's own (so a zero offset is the idle exactly; a leg's turns to
# forward and out as it bends: his idle knees are all but straight, the +x one bent a little back), turns about the hips,
# and blends of local bone turns (quaternion slerp) between whole poses. Each file's deepest point is printed against
# the idle's (his feet stand 11 in the floor at idle). numpy.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mega_walks as W  # noqa: E402
import dw1_mmd as M  # noqa: E402
from dw1_roof_anims import Rig, axis_rot  # noqa: E402
from dw1_warg_anims import hermite, smooth, turn  # noqa: E402

X, Y, Z = np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])
B = None      # the body map with this build's bone ids (W.by_object)
HANDS = None  # side -> hand bone (objects 5 / 9: the fists hang from the forearms)
ULT_HEIGHT = 0.4   # share of 0x1C's height the ult's jump reaches
FLASH_TICK = 26    # the ult's flash and heal (species.json "finisher_heal" "tick" must match; printed)


# ------------------------------------------------------------------ rotations and local poses
def quat(m):
    t = np.trace(m)
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = np.array([0.25 * s, (m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s])
    else:
        i = int(np.argmax([m[0][0], m[1][1], m[2][2]]))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = math.sqrt(max(1e-12, 1.0 + m[i][i] - m[j][j] - m[k][k])) * 2
        q = np.zeros(4)
        q[0] = (m[k][j] - m[j][k]) / s
        q[1 + i] = 0.25 * s
        q[1 + j] = (m[j][i] + m[i][j]) / s
        q[1 + k] = (m[k][i] + m[i][k]) / s
    return q / np.linalg.norm(q)


def mat(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def slerp(qa, qb, w):
    d = float(np.dot(qa, qb))
    if d < 0:
        qb, d = -qb, -d
    if d > 0.9995:
        q = qa + (qb - qa) * w
        return q / np.linalg.norm(q)
    th = math.acos(d)
    return (math.sin((1 - w) * th) * qa + math.sin(w * th) * qb) / math.sin(th)


def unit_cols(m):
    return m / np.linalg.norm(m, axis=0)


def local_of(r):
    """Per bone 1..n-1: (rotation, offset) in the parent's frame (the root's children: in model space)."""
    out = []
    for b in range(1, r.n):
        p = r.skel[b][1]
        Rp, Tp = (np.eye(3), np.zeros(3)) if p <= 0 else (r.R[p], r.T[p])
        out.append((unit_cols(Rp.T @ r.R[b]), Rp.T @ (r.T[b] - Tp)))
    return out


def blend(la, lb, w, bones=None):
    """Local pose la -> lb by w (bones: only these, 1-based ids; the rest keep la)."""
    out = []
    for i, ((Ra, ta), (Rb, tb)) in enumerate(zip(la, lb)):
        if bones is not None and i + 1 not in bones:
            out.append((Ra, ta))
        else:
            out.append((mat(slerp(quat(Ra), quat(Rb), w)), ta + (tb - ta) * w))
    return out


def rig_of(base, loc):
    """A Rig posed from a local pose."""
    r = base.copy()
    done = {0}
    r.R[0], r.T[0] = np.eye(3), np.zeros(3)

    def place(b):
        if b in done:
            return
        p = r.skel[b][1]
        if p > 0:
            place(p)
        Rp, Tp = (np.eye(3), np.zeros(3)) if p <= 0 else (r.R[p], r.T[p])
        Rl, tl = loc[b - 1]
        r.R[b], r.T[b] = Rp @ Rl, Rp @ tl + Tp
        done.add(b)

    for b in range(1, r.n):
        place(b)
    return r


def frame_of(loc):
    """DW1 frame values per bone 1..n-1 (Rig.frame()'s decomposition)."""
    out = []
    f = 4096 / (2 * math.pi)
    for rl, tl in loc:
        ry = math.asin(max(-1.0, min(1.0, rl[0][2])))
        if abs(math.cos(ry)) > 1e-6:
            rx, rz = math.atan2(-rl[1][2], rl[2][2]), math.atan2(-rl[0][1], rl[0][0])
        else:
            rx, rz = math.atan2(rl[2][1], rl[1][1]), 0.0
        out.append([rx * f, ry * f, rz * f] + [float(v) for v in tl])
    return out


def all_ticks(d, slot):
    """A Rig per tick of a slot of the build (as the game plays it, root motion left out)."""
    r0 = Rig(d, slot=slot, tick=0)
    blob = r0.mmd.anim.anims[r0.mmd.anim.table[slot]]
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    out = []
    for vals in A.play(blob, r0.n, ticks=fc + 1, keep_root=True):
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                              for v in vals[1:]]
        mats = M.world_matrices(r0.skel, pose)
        r = r0.copy()
        r.R, r.T = [np.array(m, float) for m, _ in mats], [np.array(t, float) for _, t in mats]
        out.append(r)
    return out


def lowest(r, skip=()):
    return max(W.mesh_points(r, b)[:, 1].max() for b in range(1, r.n)
               if b not in skip and r.skel[b][0] >= 0 and r.mmd.tmd.objects[r.skel[b][0]]["nv"])


# ------------------------------------------------------------------ the parametric pose
class Setup:
    """What the poses need from the idle: the hip joint, each leg's and arm's bend plane (the idle's knee / elbow off
    the line from hip to ankle / shoulder to wrist), each hand's offset from its shoulder."""

    def __init__(self, base):
        self.base = base
        self.hip = base.T[B["LEGS"][0][0]].copy()
        self.knee_pole, self.elbow_pole, self.hand_off = {}, {}, {}
        for th, sh, ft, side in B["LEGS"]:
            self.knee_pole[side] = self.pole(base.T[th], base.T[sh], base.T[ft])
        for ua, fa, side in B["ARMS"]:
            hb = HANDS[side]
            self.elbow_pole[side] = self.pole(base.T[ua], base.T[fa], base.T[hb])
            self.hand_off[side] = base.T[hb] - base.T[ua]

    @staticmethod
    def pole(a, b, c):
        d = (c - a) / np.linalg.norm(c - a)
        v = (b - a) - np.dot(b - a, d) * d
        return v / np.linalg.norm(v)


def pose(S, p):
    """The idle changed by the parameters p (missing = 0): drop (hips down), lift (all up: airborne), sway (x),
    lean / twist (torso degrees about the hips: forward / to his left), head (degrees, + down), feet {side:
    (dx, dy, dz, pitch)} (ankle targets off the idle's; pitch: the sole's turn, + toes down), knee_out {side:
    outward bias of the bend plane, 0-1}, hands {side: (dx, dy, dz)} (the wrist's target off its idle offset from the
    shoulder, in the torso's frame), on_knee (0-1: the wrists' targets moved onto the knees, knee_hands {side:
    (dx, dy, dz)} off the knee joint), elbow_out {side: 0-1}, wings (degrees opened, the lower ones fanned more),
    wing_beat (degrees more on all), cloth (0 rigid with the hips, 1 draped over the forward knee: W.sera_cloth)."""
    base = S.base
    r = base.copy()
    g = p.get
    r.translate(np.array([g("sway", 0.0), g("drop", 0.0) - g("lift", 0.0), 0.0]))
    hip = S.hip + np.array([g("sway", 0.0), g("drop", 0.0) - g("lift", 0.0), 0.0])
    drop, lift = g("drop", 0.0), g("lift", 0.0)
    feet = g("feet") or {}
    for th, sh, ft, side in B["LEGS"]:   # the legs first (the hands may rest on the knees)
        dx, dy, dz, pitch = feet.get(side, (0.0, 0.0, 0.0, 0.0))
        out = (g("knee_out") or {}).get(side, 0.0)
        if not (drop or lift or dx or dy or dz or pitch or out or g("sway", 0.0)):
            continue
        target = base.T[ft] + np.array([dx, dy - lift, dz])
        # the bend plane: the idle's (its knees are all but straight, the +x one bent a little back) turning to
        # forward and out as the leg bends (by 20 units short of its reach)
        reach = np.linalg.norm(base.T[sh] - base.T[th]) + np.linalg.norm(base.T[ft] - base.T[sh])
        k = smooth((reach - np.linalg.norm(target - r.T[th])) / 20.0)
        fwd = np.array([side * (0.35 + out), 0.0, -1.0])
        pole = (1 - k) * S.knee_pole[side] + k * fwd / np.linalg.norm(fwd)
        r.ik(th, sh, ft, target, pole)
        r.rotate(ft, axis_rot(X, pitch) @ base.R[ft] @ r.R[ft].T)   # the sole as at idle, pitched
    torso = B["TORSO"]
    if g("lean", 0.0) or g("twist", 0.0):
        turn(r, torso, axis_rot(Y, g("twist", 0.0)) @ axis_rot(X, g("lean", 0.0)), hip)
    if g("head", 0.0):
        r.rotate(B["HEAD"], axis_rot(X, g("head", 0.0)))
    spread, beat = g("wings", 0.0), g("wing_beat", 0.0)
    if spread or beat:
        for side, wings in zip((1, -1), B["WINGS"]):
            for k, wg in enumerate(wings):   # top wing first: the lower ones open further (a fan)
                r.rotate(wg, axis_rot(Z, -side * (spread * (0.6 + 0.2 * k) + beat * (1.0 - 0.1 * k))))
    rot = r.R[torso] @ base.R[torso].T
    kw = g("on_knee", 0.0)
    for ua, fa, side in B["ARMS"]:
        dh = np.asarray((g("hands") or {}).get(side, (0.0, 0.0, 0.0)), float)
        out = (g("elbow_out") or {}).get(side, 0.0)
        if not dh.any() and not out and not kw:
            continue
        hb = HANDS[side]
        target = r.T[ua] + rot @ (S.hand_off[side] + dh)
        if kw:
            knee = r.T[[leg for leg in B["LEGS"] if leg[3] == side][0][1]]
            target = target + (knee + np.asarray((g("knee_hands") or {}).get(side, (0.0, 0.0, 0.0)), float)
                               - target) * kw
        pole = rot @ (S.elbow_pole[side] + np.array([side * out, 0.0, 0.0]))
        r.ik(ua, fa, hb, target, pole)
    return clear_cloth(r)


def clear_cloth(r, clear=6.0):
    """The front cloth (hanging from the hips) swung forward about its top, as little as keeps it `clear` units above
    the floor (a crouch would put its end in the floor: Angemon's squat did)."""
    chain = B["CLOTH"]
    low = max(W.mesh_points(r, b)[:, 1].max() for b in chain)
    if low <= -clear:
        return r
    top = r.T[chain[0]].copy()

    def swung(phi):
        t = r.copy()
        turn(t, chain[0], axis_rot(X, -phi), top)
        return t, max(W.mesh_points(t, b)[:, 1].max() for b in chain)

    lo, hi = 0.0, 100.0   # bisection on the angle (forward-up): the least that clears
    for _ in range(14):
        mid = (lo + hi) / 2
        if swung(mid)[1] <= -clear:
            hi = mid
        else:
            lo = mid
    return swung(hi)[0]


def keyed(keys, t):
    """Parameters at tick t from [(tick, {params})]: each number eased (smoothstep) between the keys around t,
    vectors per component; a key without a parameter has it 0."""
    for i in range(len(keys) - 1):
        if keys[i][0] <= t <= keys[i + 1][0]:
            (t0, a), (t1, b) = keys[i], keys[i + 1]
            w = smooth((t - t0) / max(1e-9, t1 - t0))
            break
    else:
        (_, a), (_, b), w = keys[-1], keys[-1], 0.0
    def mix(va, vb):
        if isinstance(va, (tuple, list)) or isinstance(vb, (tuple, list)):
            n = len(va if isinstance(va, (tuple, list)) else vb)
            va = va if isinstance(va, (tuple, list)) else (0.0,) * n
            vb = vb if isinstance(vb, (tuple, list)) else (0.0,) * n
            return tuple(x + (y - x) * w for x, y in zip(va, vb))
        return (va or 0.0) + ((vb or 0.0) - (va or 0.0)) * w

    out = {}
    for k in set(a) | set(b):
        va, vb = a.get(k), b.get(k)
        if isinstance(va, dict) or isinstance(vb, dict):
            va, vb = va or {}, vb or {}
            out[k] = {s: mix(va.get(s), vb.get(s)) for s in set(va) | set(vb)}
        else:
            out[k] = mix(va, vb)
    return out


# ------------------------------------------------------------------ the clips
def happy(S):
    """0x05: a cheer. 49 ticks: up by tick 9, two pumps of the fists and beats of the wings with a bounce, down from
    tick 36, the idle again on 48."""
    up = {1: (40.0, -250.0, 30.0), -1: (-45.0, -265.0, -30.0)}    # wrists up beside the head (off their idle)
    pump = {1: (45.0, -215.0, 25.0), -1: (-50.0, -230.0, -35.0)}  # a little lower: the pump's downbeat
    el = {1: 0.6, -1: 0.6}
    keys = [(0, {}),
            (5, dict(drop=12.0, hands={1: (20.0, -120.0, 0.0), -1: (-30.0, -130.0, -20.0)}, wings=8.0, head=-4.0,
                     elbow_out={1: 0.4, -1: 0.4})),
            (9, dict(drop=0.0, hands=up, wings=22.0, wing_beat=6.0, head=-10.0, elbow_out=el)),
            (15, dict(drop=14.0, hands=pump, wings=20.0, wing_beat=-6.0, head=-6.0, elbow_out=el)),
            (21, dict(drop=0.0, hands=up, wings=24.0, wing_beat=8.0, head=-12.0, elbow_out=el)),
            (27, dict(drop=14.0, hands=pump, wings=20.0, wing_beat=-6.0, head=-6.0, elbow_out=el)),
            (33, dict(drop=0.0, hands=up, wings=24.0, wing_beat=8.0, head=-12.0, elbow_out=el)),
            (40, dict(drop=6.0, hands={1: (25.0, -110.0, 5.0), -1: (-30.0, -120.0, -20.0)}, wings=8.0,
                      head=-3.0, elbow_out={1: 0.3, -1: 0.3})),
            (48, {})]
    return [pose(S, keyed(keys, t)) for t in range(49)]


def toilet(S):
    """0x0A: a squat. 41 ticks (the template's): down by tick 9, two strains (16, 25), up from 31, idle on 40."""
    sq = dict(drop=95.0, lean=24.0, head=8.0, feet={1: (24.0, 0.0, -8.0, 0.0), -1: (-24.0, 0.0, -8.0, 0.0)},
              knee_out={1: 0.5, -1: 0.5}, on_knee=1.0, knee_hands={1: (-6.0, -22.0, -18.0), -1: (6.0, -22.0, -18.0)},
              elbow_out={1: 0.6, -1: 0.6}, wings=-6.0, cloth=1.0)
    strain = dict(sq, drop=101.0, lean=27.0, head=14.0, wing_beat=-3.0)
    keys = [(0, {}), (9, sq), (13, sq), (16, strain), (20, sq), (25, strain), (29, sq), (31, sq), (40, {})]
    out = []
    for t in range(41):
        p = keyed(keys, t)
        if 13 <= t <= 29:   # a slight tremble while straining
            p["sway"] = 1.5 * math.sin(math.pi * t)
        out.append(pose(S, p))
    return out


def kneel(S):
    """0x15: to one knee and up in a hop. 35 ticks: kneeling by 10 (the -x knee on the floor), the head bowed,
    gathering (17-19), the spring (19-24: legs straight, arms and wings flung open), in the air 24-29 (its top 26),
    landing in a dip (31) and the idle on 34."""
    # the -x ankle 70 up behind the knee, the toes pitched down onto the floor, the knee pad on it (searched: shin
    # and foot within 5 of the floor)
    kn = dict(drop=110.0, lean=10.0, head=16.0,
              feet={1: (14.0, 0.0, -78.0, 0.0), -1: (10.0, -40.0, 150.0, 20.0)},
              knee_out={1: 0.3, -1: 0.0}, hands={1: (-30.0, 75.0, -95.0), -1: (10.0, 60.0, -40.0)},
              elbow_out={1: 0.5, -1: 0.4}, wings=-8.0)
    gather = dict(kn, drop=113.0, lean=16.0, head=22.0, wings=-12.0)
    air = dict(lift=70.0, head=-10.0, feet={1: (0.0, -10.0, -10.0, 18.0), -1: (0.0, -20.0, 20.0, 22.0)},
               hands={1: (70.0, -230.0, 20.0), -1: (-110.0, -260.0, -70.0)}, elbow_out={1: 0.6, -1: 0.6},
               wings=26.0, wing_beat=10.0)
    land = dict(drop=26.0, lean=6.0, head=4.0, hands={1: (30.0, -120.0, 10.0), -1: (-30.0, -130.0, -20.0)},
                elbow_out={1: 0.4, -1: 0.4}, wings=12.0)
    rising = dict(kn, drop=40.0, lean=4.0, head=0.0, hands={1: (10.0, -10.0, -60.0), -1: (-20.0, -20.0, -50.0)},
                  feet={1: (6.0, 0.0, -30.0, 0.0), -1: (0.0, -24.0, 50.0, 10.0)}, wings=6.0, elbow_out={1: 0.5, -1: 0.5})
    keys = [(0, {}), (10, kn), (15, kn), (18, gather), (21, rising), (24, dict(air, lift=50.0)), (26, air),
            (28, dict(air, lift=55.0)),
            (31, dict(air, lift=10.0, wings=18.0, hands={1: (50.0, -180.0, 15.0), -1: (-70.0, -200.0, -45.0)})),
            (33, land), (38, {})]
    return [pose(S, keyed(keys, t)) for t in range(39)]


def ult(S, d):
    """0x35: the battle stance (0x21's first frame) -> a crouch on its own feet (6) -> 0x1C backwards from its
    touch-down (50) to the end of its float (16), timed so the body rises as a thrown ball does (fast off the ground,
    slowing to the top; 18) -> its float backwards to the float's top (8) and forwards again (16): a hover with its
    top on tick 26 (FLASH_TICK) -> its descent (16-52; 56) -> its landing (52-58; 62) -> the battle stance (70). The airborne part at ULT_HEIGHT of 0x1C's height; lifted out of the floor
    where 0x1C's landing sinks."""
    base = S.base
    stance_rig = Rig(d, slot=0x21, tick=0)
    stance = local_of(stance_rig)
    # the wind-up: the stance crouched 45 on its own feet, leaning in, the fists drawn back, the wings lifted
    crouch = local_of(pose(Setup(stance_rig), dict(drop=45.0, lean=12.0, head=6.0, wings=10.0,
                                                  hands={1: (0.0, 40.0, 45.0), -1: (0.0, 40.0, 45.0)},
                                                  elbow_out={1: 0.3, -1: 0.3})))
    seq = [local_of(r) for r in all_ticks(d, 0x1C)]

    def jump(t):   # 0x1C at a fractional tick: the neighbours blended
        a = min(len(seq) - 2, int(math.floor(t)))
        w = t - a
        return blend(seq[a], seq[a + 1], w) if w > 1e-6 else seq[a]

    idle_low = lowest(base)
    rise_h = [lowest(rig_of(base, seq[k])) for k in range(51)]   # 0x1C's lowest point, ticks 0-50 (y down)

    def rise_src(u):   # the 0x1C tick (50 -> 16, its descent: monotonic) at which its height is a ballistic share
        want = rise_h[50] + (rise_h[16] - rise_h[50]) * (1.0 - (1.0 - u) ** 2)
        for k in range(50, 16, -1):
            if rise_h[k - 1] <= want <= rise_h[k] or rise_h[k - 1] >= want >= rise_h[k]:
                f = (want - rise_h[k]) / (rise_h[k - 1] - rise_h[k]) if rise_h[k - 1] != rise_h[k] else 0.0
                return k - f
        return 16.0

    # segments: (last output tick, 0x1C tick there or None for the stance / the crouch, how it gets there)
    segs = [(0, "stance", None), (6, "crouch", "ease"), (18, 16.0, "rise"), (34, 16.0, "float"), (56, 52.0, "fall"),
            (62, 58.0, "land"), (70, "stance", "ease")]
    named = {"stance": stance, "crouch": crouch}
    out = []
    for t in range(71):
        i = next(k for k in range(1, len(segs)) if t <= segs[k][0])
        (t0, a, _), (t1, b, kind) = segs[i - 1], segs[i]
        u = (t - t0) / (t1 - t0)
        if kind == "ease":            # to / from the stance (or the crouch): a blend of whole poses
            la = named[a] if isinstance(a, str) else jump(a)
            lb = named[b] if isinstance(b, str) else jump(b)
            loc = blend(la, lb, smooth(u))
        elif kind == "rise":          # out of the crouch into 0x1C played backwards from its touch-down (50) to its
            # top (0): quick off the ground, slowing to the top
            loc = blend(crouch, jump(rise_src(u)), smooth(min(1.0, u / 0.45)))
        elif kind == "float":         # 0x1C's float 16 -> 8 (its top) -> 16 at its own pace
            loc = jump(16.0 - 8.0 * (1.0 - abs(2.0 * u - 1.0)))
        elif kind == "fall":          # 0x1C's descent 16 -> 52, eased in
            loc = jump(a + (b - a) * (u * u * (3 - 2 * u) * 0.5 + u * 0.5))
        else:                         # the landing crouch 52 -> 58
            loc = jump(a + (b - a) * u)
        r = rig_of(base, loc)
        low = lowest(r)
        if low < idle_low - 1.0:      # airborne: the height scaled
            up = (idle_low - low) * (1.0 - ULT_HEIGHT)
            r.translate(np.array([0.0, up, 0.0]))
        elif low > idle_low + 1.0:    # sunk (0x1C's landing): lifted out
            r.translate(np.array([0.0, idle_low - low, 0.0]))
        out.append(clear_cloth(r) if t not in (0, 70) else r)
    return out


CLIPS = {   # name: (slot, maker, file, note)
    "happy": (0x05, happy, "sera_happy", "a cheer: fists up beside the head, the wings fanned and beating, a bounce"),
    "toilet": (0x0A, toilet, "sera_toilet", "a squat on planted feet, hands on the knees, two strains"),
    "kneel": (0x15, kneel, "sera_kneel_spring", "down on one knee, then a spring into a small hop, back to the idle"),
    "ult": (0x35, None, "sera_ult_heal", "the self-heal finisher: 0x1C's jump from and back to the battle stance"),
}


def write(path, base, name, slot, note, rigs, extra=None):
    frames = [frame_of(local_of(r)) for r in rigs]
    doc = {"_comment": (f"Seraphimon's {name} (slot {slot:#04x}; dw1_sera_fixes.py): {note}, for species_slot_splice.py "
                        "SLOT=FILE (dw1_new_species.py --slot-frames format). Per tick, per bone 1..n-1 of the build's "
                        "skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; offset from the parent bone); "
                        "root: bone 0 per tick (still). A one-shot."),
           "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": False,
           "tol": {"rot": 2.0, "loc": 0.5},
           "root": [[0.0] * 6 for _ in frames],
           "frames": [[[round(v, 1) for v in b] for b in f] for f in frames]}
    doc.update(extra or {})
    keys = ("_comment", "stem", "bone_count", "skeleton", "loop", "tol", *(extra or {}), "root")
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in keys),
             ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]), ' ]', '}']
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    global B, HANDS
    a = sys.argv[1:]
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    a = [x for i, x in enumerate(a) if x != "--only" and (i == 0 or a[i - 1] != "--only")]
    if len(a) != 2:
        sys.exit("usage: dw1_sera_fixes.py <built species dir: work/out/species/SERA> <out dir> "
                 "[--only happy,toilet,kneel,ult]")
    base = Rig(a[0])
    if base.stem != "SERA":
        sys.exit(f"{base.stem}: not Seraphimon (SERA)")
    B = W.by_object(base.skel, W.SERA_OBJ)
    W.SERA = B
    bone = {o: b for b, (o, _) in enumerate(base.skel) if o >= 0}
    HANDS = {1: bone[5], -1: bone[9]}
    S = Setup(base)
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    idle_low = lowest(base)
    for name, (slot, make, fname, note) in CLIPS.items():
        if only and name not in only:
            continue
        rigs = ult(S, a[0]) if name == "ult" else make(S)
        path = out / f"{fname}.frames.json"
        # the ult: Angemon's finisher cry (the template slot's one sound cue, his own voice bank) on the flash
        write(path, base, name, slot, note, rigs, {"sound_frames": [FLASH_TICK + 1]} if name == "ult" else None)   # stream frames count from 1
        lows = [lowest(r) for r in rigs]
        deep = max(range(len(rigs)), key=lambda t: lows[t])
        hand_hip = min(min(np.linalg.norm(r.T[HANDS[s]] - (r.T[B["LEGS"][0][0]] + np.array([0, 60.0, -40.0])))
                           for s in (1, -1)) for r in rigs[3:-3]) if len(rigs) > 6 else 0.0
        extra = f"; flash and heal on tick {FLASH_TICK}" if name == "ult" else ""
        print(f"{path}: slot {slot:#04x}, {len(rigs)} ticks; deepest {lows[deep]:.0f} on tick {deep} (idle {idle_low:.0f}, "
              f"y down); highest lowest point {min(lows):.0f}; nearest wrist to the crotch (ticks 3..-3) "
              f"{hand_hip:.0f}{extra}")


if __name__ == "__main__":
    main()
