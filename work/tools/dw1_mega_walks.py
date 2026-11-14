# Writes the Megas' own movement as frames files for dw1_new_species.py --slot-frames: Seraphimon an upright, calm walk in Angemon's manner (and his battle stands); Diaboromon a four-limbed crawl on his long arms (and the movie's sprawl for his run); Magnadramon's sleep curled up on the ground; posed on the built model's skeleton (bone turns and two-bone IK).
#   python -P -E dw1_mega_walks.py <built species dir: work/out/species/SERA, DIAB, DIAX or MAGN> <out dir> [--only NAME,...]
# The user, 2026-11-01: "Let's rebuild seraphimon and diaboromons walk from scratch like we did war graymon. Figure out
# the vibe they should be walking with then execute. Diaboromon showld be crawly scary and seraphimon could basically
# just be like angemon". Their walks were the templates' retargeted: Angemon's on Seraphimon (short steps, the feet
# gliding 37-74 units a step), SkullGreymon's hunched gait on Diaboromon's thin splayed legs. Each loop moves him the
# template's distance at the template's speed (the root track: the game moves the fighter by it), the planted feet
# (and Diaboromon's planted claws) fixed on the ground against it, the footfalls on the template's footstep sounds
# (the builder re-times the cues to the file's length). Poses are built in model space (DW1 axes: x one side, y down,
# he faces -z) from the idle animation's first frame of the built MMD (dw1_roof_anims.Rig), so the files match that
# build's skeleton; DIAX (the final boss, the same model at 1.5x) gets its own files from its own build. numpy.
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_mmd as M  # noqa: E402
from dw1_roof_anims import Rig, axis_rot, rot_to, slerp_dir  # noqa: E402
from dw1_warg_anims import hermite, smooth, turn  # noqa: E402

X, Y, Z = np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])


def yaw_of(r, a, b):
    """Degrees the +x end of the line b -> a is ahead (-z)."""
    v = r.T[a] - r.T[b]
    return math.degrees(math.atan2(-v[2], v[0]))


# Bones are named by their mesh piece (the TMD object), which a rebuild keeps while it may renumber the bones (tech
# anchors take the template's ids: Seraphimon's bone 1 became one on 2026-11-01); by_object() turns them into ids.
# ---- Seraphimon (SERA, on Angemon), objects: torso 0 (the head 1, both arms and the ten wings hang from it); the legs
# and the front cloth hang from the root: thigh 24 / 27 (both joints at the middle of the hips) -> shin 25 / 28 ->
# foot 26 / 29; arms: upper arm 2 / 6 -> elbow 3 / 7 -> forearm 4 / 8 -> hand 5 / 9 (+x side first); wings 10-14 (+x)
# and 15-19 (-x), each one piece on the torso; cloth 20 -> 21 -> 22 -> 23 in front of the legs.
SERA_OBJ = dict(TORSO=0, HEAD=1, ARMS=((2, 4, 1), (6, 8, -1)), WINGS=((10, 11, 12, 13, 14), (15, 16, 17, 18, 19)),
                CLOTH=(20, 21, 22, 23), LEGS=((24, 25, 26, 1), (27, 28, 29, -1)))
SERA = None   # the same with bone ids: by_object()


class SeraWalk:
    """One loop of `ticks` frames moving `dist` units: each foot planted for `duty` of it, lifted `lift`; the body
    `bob`s twice a loop, `sway`s over the planted foot, leans `lean` degrees; the torso turns `twist` degrees against
    the legs, the arms swing `arm` degrees (forearms bent `elbow` more on the forward swing), the wings flutter
    `wing` degrees; a run (`flight`) has both feet off the ground between steps. `phase`: the +x foot lands there
    (the template's first footstep sound)."""

    def __init__(self, ticks, dist, duty, lift, bob, sway, lean, twist, arm, elbow, wing, phase, flight=False,
                 guard=0.0, crouch=0.0):
        self.__dict__.update(locals())
        del self.__dict__["self"]


ANKLE_OUT = 44.0    # his ankles this far out from the middle (DW2's idle: 58 / 30, one foot ahead of the other)
HIP_DROP = 22.0     # the body this much lower than the idle's (straight, his legs reach 236 of their 248 units)
SERA_LEAN = 4.0


def sera_base(base):
    """The idle's first frame squared to the way he walks (DW2's idle turns his shoulders 21 degrees), upright and a
    little forward, the head with them."""
    r = base.copy()
    B = SERA
    (ua, _, _), (ub, _, _) = B["ARMS"]
    q = axis_rot(Y, -yaw_of(r, ua, ub))
    r.rotate(B["TORSO"], q)
    # the torso's up (its joint -> the head's joint) brought to SERA_LEAN degrees forward of upright
    up = r.T[B["HEAD"]] - r.T[B["TORSO"]]
    want = np.array([0.0, -math.cos(math.radians(SERA_LEAN)), -math.sin(math.radians(SERA_LEAN))])
    r.rotate(B["TORSO"], rot_to(np.array([0.0, up[1], up[2]]), want))
    return r


def sera_frame(base, g, t):
    B = SERA
    r = sera_base(base)
    p = t / g.ticks - g.phase
    c1 = math.cos(2 * math.pi * p)   # +1: the +x foot just landed in front
    bob = -g.bob * math.cos(4 * math.pi * (p - g.duty / 2))
    if g.flight:
        bob = -bob
    sway = g.sway * math.sin(2 * math.pi * (p + 0.25 - g.duty / 2))
    r.translate(np.array([sway, HIP_DROP + g.crouch + bob, 0.0]))
    hip = r.T[B["LEGS"][0][0]].copy()
    if g.lean != SERA_LEAN:
        turn(r, B["TORSO"], axis_rot(X, g.lean - SERA_LEAN), hip)
    r.rotate(B["TORSO"], axis_rot(Y, -g.twist * c1))   # the shoulders against the legs
    speed = g.dist / g.ticks
    stance = speed * g.duty * g.ticks
    feet = {}
    for th, sh, ft, side in B["LEGS"]:
        q = (p + (0.0 if side > 0 else 0.5)) % 1.0     # 0: this foot lands in front
        x = side * ANKLE_OUT
        ground = base.T[ft][1]
        if q < g.duty:
            z = hip[2] - stance / 2 + speed * q * g.ticks
            y, pitch = ground, 0.0
        else:
            k = (q - g.duty) / (1 - g.duty)
            z = hip[2] + stance / 2 - stance * smooth(k)
            y = ground - g.lift * math.sin(math.pi * k)
            pitch = 14.0 * math.sin(math.pi * min(1.0, k * 2)) - 8.0 * math.sin(math.pi * max(0.0, k * 2 - 1))
        feet[side] = (np.array([x, y, z]), pitch)
    for th, sh, ft, side in B["LEGS"]:
        target, pitch = feet[side]
        r.ik(th, sh, ft, target, np.array([side * 0.12, 0.0, -1.0]))
        r.rotate(ft, axis_rot(X, pitch) @ base.R[ft] @ r.R[ft].T)   # the sole as in the idle, pitched
    # arms swinging against the legs (the +x arm forward with the -x foot); a turn about +x swings a hanging arm back
    for ua, fa, side in B["ARMS"]:
        swing = g.arm * side * c1
        r.rotate(ua, axis_rot(Z, side * 6.0))   # a little out from the armour's sides
        if g.guard:
            r.rotate(ua, axis_rot(X, -g.guard))
        r.rotate(ua, axis_rot(X, swing))
        r.rotate(fa, axis_rot(X, -g.elbow * max(0.0, -swing) / max(g.arm, 1e-6)))
    # the wings: a slow flutter, twice a loop, each pair a little after the one above it
    for side, wings in zip((1, -1), B["WINGS"]):
        for k, w in enumerate(wings):
            a = g.wing * math.sin(4 * math.pi * p - 0.5 * k)
            r.rotate(w, axis_rot(Z, -side * a))
    # the head steady: against the torso's turn and lean
    r.rotate(B["HEAD"], axis_rot(Y, g.twist * 0.8 * c1))
    r.rotate(B["HEAD"], axis_rot(X, -0.6 * (g.lean - SERA_LEAN)))
    sera_cloth(r, base, p, sway / max(g.sway, 1.0))
    return r


def sera_cloth(r, base, p, side):
    """The front cloth hangs in front of the legs: over the forward thigh, the lower pieces trailing a little and
    swinging twice a loop (p), `side` (-1..1) of a sway."""
    B = SERA
    knee = min((r.T[sh] for _, sh, _, _ in B["LEGS"]), key=lambda v: v[2])
    top = r.T[B["CLOTH"][0]]
    lead = math.degrees(math.atan2(-(knee[2] - top[2]), knee[1] - top[1]))
    base_a = math.degrees(math.atan2(-(base.T[B["CLOTH"][1]][2] - base.T[B["CLOTH"][0]][2]),
                                     base.T[B["CLOTH"][1]][1] - base.T[B["CLOTH"][0]][1]))
    a = max(base_a, lead + 8.0)
    chain = B["CLOTH"]
    for k, b in enumerate(chain):
        ang = math.radians(a - 5.0 * k - 3.0 * math.sin(2 * math.pi * (2 * p - 0.1 * k)))
        d = np.array([-0.045 * side, math.cos(ang), -math.sin(ang)])
        if k + 1 < len(chain):
            r.aim(b, chain[k + 1], d)
        else:
            r.aim_point(b, r.tip(b), d)


def sera_stand(base, t, ticks, dazed):
    """A standing loop in battle (t of `ticks`): the ready stance of his battle walk (fists up, knees bent, the +x
    foot ahead), bouncing lightly twice a loop, the wings breathing; or `dazed` (the stun loop 0x22): bent forward,
    swaying and rolling side to side, the head hanging and lagging the sway, arms hanging, the wings sagging. Angemon's
    own 0x21 / 0x22 loop frames 1-17 of 21: the builder took that for a complex slot and held a still pose there, so
    Seraphimon froze whenever he stood between moves (the user, 2026-11-01: "he sometimes microfreezes")."""
    B = SERA
    r = sera_base(base)
    p = t / ticks
    w = math.sin(2 * math.pi * p)
    if dazed:
        crouch, lean, sway, roll = 24.0, 22.0, 16.0 * w, 6.0 * w
    else:
        crouch, lean, sway, roll = 14.0 + 7.0 * (0.5 - 0.5 * math.cos(4 * math.pi * p)), 9.0, 3.0 * w, 0.0
    r.translate(np.array([sway, HIP_DROP + crouch, 0.0]))
    hip = r.T[B["LEGS"][0][0]].copy()
    turn(r, B["TORSO"], axis_rot(X, lean - SERA_LEAN), hip)
    if roll:
        turn(r, B["TORSO"], axis_rot(Z, -roll), hip)
    for th, sh, ft, side in B["LEGS"]:   # feet planted: apart, the +x one ahead
        target = np.array([side * (ANKLE_OUT + (26.0 if dazed else 18.0)), base.T[ft][1],
                           hip[2] + (-45.0 if side > 0 else 55.0)])
        r.ik(th, sh, ft, target, np.array([side * 0.2, 0.0, -1.0]))
        r.rotate(ft, base.R[ft] @ r.R[ft].T)
    for ua, fa, side in B["ARMS"]:
        r.rotate(ua, axis_rot(Z, side * 6.0))
        if dazed:   # hanging, swinging after the sway
            r.rotate(ua, axis_rot(Z, side * -4.0 + 5.0 * math.sin(2 * math.pi * (p - 0.12))))
        else:       # the guard, breathing with the bounce
            r.rotate(ua, axis_rot(X, -40.0 - 3.0 * math.cos(4 * math.pi * p)))
            r.rotate(fa, axis_rot(X, -22.0))
    for side, wings in zip((1, -1), B["WINGS"]):
        for k, wg in enumerate(wings):
            a = (-10.0 + 2.0 * math.sin(2 * math.pi * p - 0.4 * k)) if dazed else 2.0 * math.sin(4 * math.pi * p - 0.5 * k)
            r.rotate(wg, axis_rot(Z, -side * a))
    r.rotate(B["HEAD"], axis_rot(X, -0.7 * (lean - SERA_LEAN) + (20.0 if dazed else 0.0)))
    if dazed:
        r.rotate(B["HEAD"], axis_rot(Z, 9.0 * math.sin(2 * math.pi * (p - 0.15))))
    sera_cloth(r, base, p, w)
    return r


# Angemon's slots: 17 frames each (16 ticks a loop); walk 340, slow walk 260, run 600 units; the footstep sounds on
# frames 3 / 11 (walks) and 4 / 12 (runs): the +x foot lands 2 or 3 ticks in.
SERA_GAITS = [
    ("walk", 0x02, SeraWalk(16, 340, 0.62, 34, 5, 6, 4, 4, 16, 14, 2.5, 2 / 16)),
    ("slow_walk", 0x03, SeraWalk(16, 260, 0.66, 26, 4, 5, 3, 3, 11, 10, 2.0, 2 / 16)),
    ("run", 0x04, SeraWalk(16, 600, 0.42, 60, 9, 7, 12, 6, 26, 30, 5.0, 3 / 16, flight=True, crouch=10)),
    ("battle_walk_low", 0x23, SeraWalk(16, 340, 0.64, 26, 4, 5, 8, 3, 8, 14, 2.0, 2 / 16, guard=30, crouch=8)),
    ("battle_walk", 0x24, SeraWalk(16, 600, 0.42, 56, 8, 6, 12, 5, 12, 20, 4.0, 3 / 16, flight=True, guard=40,
                                   crouch=12)),
]


# ---- Diaboromon (DIAB / DIAX, glTF on SkullGreymon): hip 1 (the root-level bone) -> belly 3 -> chest 24 -> head 5 and
# the shoulder plates 6 / 12; arms: plate 6 / 12 -> upper arm 7 / 13 -> forearm 8 / 14 -> hand 9 / 15 -> claw fan
# 10 / 16 and single claw 11 / 17 (+x side first); legs: thigh 20 / 23 -> shin 21 / 18 -> foot 22 / 19. Bones 2 / 4
# (no mesh) are the techs' anchors. His idle is already a crouch on four points: the claws rest on the ground ahead,
# the legs folded under him, knees out.
DIAB_OBJ = dict(HIP=0, BELLY=1, CHEST=2, HEAD=3, ARMS=((4, 5, 6, 7, 8, 9, 1), (10, 11, 12, 13, 14, 15, -1)),
                LEGS=((19, 20, 21, 1), (16, 17, 18, -1)))
DIAB = None   # with bone ids: by_object()


# ---- Magnadramon (MAGN, on Megadramon), objects: body 0 -> neck 1 -> 2 -> head 3 -> jaw 4; arms 5 -> 6 -> hand 7 (+x)
# and 8 -> 9 -> 10; belly 11 -> hips 14 -> tail 17 -> 18 -> 19 -> 20, legs 21 -> 22 -> foot 23 (+x) and 24 -> 25 -> 26;
# wings: small ones 12 / 15 (+x), 13 / 16 (-x) on the belly and hips, the big ones 28 (+x) / 27 (-x) on the root.
MAGN_OBJ = dict(BODY=0, NECK=(1, 2), HEAD=3, JAW=4, ARMS=((5, 6, 7, 1), (8, 9, 10, -1)), TORSO=(0, 11, 14), HIPS=14,
                TAIL=(17, 18, 19, 20), LEGS=((21, 22, 23, 1), (24, 25, 26, -1)),
                FOLD=((12, 1), (15, 1), (28, 1), (13, -1), (16, -1), (27, -1)))
MAGN = None   # with bone ids: by_object()


def by_object(skel, spec):
    """A body map of mesh objects -> the same map of this build's bone ids (sides, +1 / -1, kept)."""
    bone = {o: b for b, (o, _) in enumerate(skel) if o >= 0}

    def conv(v, side_last):
        if isinstance(v, int):
            return bone[v]
        n = len(v) - (1 if side_last else 0)
        return tuple(conv(x, False) for x in v[:n]) + (tuple(v[n:]) if side_last else ())

    return {k: (bone[v] if isinstance(v, int) else tuple(conv(x, k in ("ARMS", "LEGS", "FOLD")) for x in v)
                if k in ("ARMS", "LEGS", "WINGS", "FOLD") else conv(v, False)) for k, v in spec.items()}


class Crawl:
    """One loop of `ticks` frames moving `dist` units. Each limb is planted for `duty` of the loop; `order` gives
    when each lands (fraction of the loop: right hind, right fore, left hind, left fore; +x is right): a walk's
    lateral sequence or a trot's diagonal pairs. Claws lift `claw_lift` (the elbows rising above the shoulders),
    feet `foot_lift`; the body `bob`s at each footfall, sinks `crouch`, its spine snakes `snake` degrees toward the
    reaching arm and rolls `roll` degrees off the lifted one; the head stays locked ahead with a `twitch` of a turn
    once a loop; `limp` (0..1) drags the left claw; `surge`: the body pushes ahead over each landing limb and hangs
    back between them (a stalking stop-and-go; the planted limbs stay put). A `sprawl` (the run, after the movie's
    crawl: the user, 2026-11-01, with a still from Our War Game: "the running one I want to be more like this") is
    dict(pitch, hand_fwd, hand_out, foot_back, foot_out, hip_snake): the body sunk by `crouch` and tipped `pitch`
    degrees nose down about the hips until the spine is level, the head held up to look ahead, the claws planted
    `hand_fwd` ahead of the shoulders and `hand_out` further out, the feet `foot_back` behind the hips (trailing
    nearly straight at push-off) and `foot_out` out, elbows and knees splayed to the sides, the hips swinging
    `hip_snake` degrees against the shoulders (a lizard's S). `phase`: the right hind foot lands there (the template's first
    footstep sound)."""

    def __init__(self, ticks, dist, duty, order, claw_lift, foot_lift, bob, crouch, snake, roll, twitch, phase,
                 reach=1.0, limp=0.0, head_low=0.0, surge=0.0, sprawl=None, claw_curl=40.0):
        self.__dict__.update(locals())
        del self.__dict__["self"]


WALK_ORDER = (0.0, 0.25, 0.5, 0.75)    # right hind, right fore, left hind, left fore: a lizard's walk
TROT_ORDER = (0.0, 0.5, 0.5, 0.0)      # diagonal pairs: right hind with left fore


def diab_setup(base):
    """Sizes of his body from the rig: the scale against DIAB's build (DIAX is 1.5x) and the claws' and feet's
    places on the ground under him in the idle, made symmetric."""
    B = DIAB
    (pa, ua, fa, ha, _, _, _), (pb, ub, fb, hb, _, _, _) = B["ARMS"]
    (ta, sa, fta, _), (tb, sb, ftb, _) = B["LEGS"]
    s = (base.T[ta][1] + base.T[tb][1]) / 2 / -243.5
    hand = np.array([(base.T[ha][0] - base.T[hb][0]) / 2, (base.T[ha][1] + base.T[hb][1]) / 2,
                     (base.T[ha][2] + base.T[hb][2]) / 2])
    foot = np.array([(base.T[fta][0] - base.T[ftb][0]) / 2, (base.T[fta][1] + base.T[ftb][1]) / 2,
                     (base.T[fta][2] + base.T[ftb][2]) / 2])
    return dict(scale=s, hand=hand, foot=foot)


def diab_posture(base, g, dims):
    """The gait's still posture (sunk, and for a sprawl tipped about the hips): where its shoulders and hips are, for
    the limbs' places on the ground (fixed against the root, so the planted ones stay put while the body moves)."""
    B = DIAB
    r = base.copy()
    r.translate(np.array([0.0, g.crouch * dims["scale"], 0.0]))
    if g.sprawl:
        turn(r, B["HIP"], axis_rot(X, g.sprawl["pitch"]), r.T[B["HIP"]].copy())
    return {b: r.T[b].copy() for b in [a[1] for a in B["ARMS"]] + [l[0] for l in B["LEGS"]]}


def diab_frame(base, g, t, dims):
    B = DIAB
    s = dims["scale"]
    sp = g.sprawl
    rest = diab_posture(base, g, dims)
    r = base.copy()
    p = t / g.ticks - g.phase
    rh, rf, lh, lf = g.order
    when = {("hind", 1): rh, ("fore", 1): rf, ("hind", -1): lh, ("fore", -1): lf}
    speed = g.dist / g.ticks
    stance = speed * g.duty * g.ticks

    def limb(kind, side):
        """(q, planted, k): where the limb is in its own cycle (0: lands in front)."""
        q = (p - when[kind, side]) % 1.0
        return q, q < g.duty, (q - g.duty) / (1 - g.duty) if q >= g.duty else q / g.duty

    # body: lowest as each limb lands (four bumps a loop for a walk, two for a trot), sunk, rolling off the lifted
    # claw, the spine snaking toward the reaching arm
    beats = 4 if g.order == WALK_ORDER else 2
    bob = g.bob * s * (0.5 - 0.5 * math.cos(2 * math.pi * beats * p))
    surge = g.surge * s * math.sin(2 * math.pi * beats * p)
    r.translate(np.array([0.0, g.crouch * s + bob, -surge]))
    hip = r.T[B["HIP"]].copy()
    fore_r, fore_l = limb("fore", 1), limb("fore", -1)
    lift_r = 0.0 if fore_r[1] else math.sin(math.pi * fore_r[2])
    lift_l = 0.0 if fore_l[1] else math.sin(math.pi * fore_l[2])
    roll = g.roll * (lift_l - lift_r)          # the body leans away from the lifted claw (a turn about -z: to +x)
    snake = g.snake * math.sin(2 * math.pi * (p - rf + 0.25))
    if sp:   # tipped level, the hips swinging against the shoulders
        turn(r, B["HIP"], axis_rot(X, sp["pitch"]), hip)
        turn(r, B["HIP"], axis_rot(Y, sp["hip_snake"] * math.sin(2 * math.pi * (p - rf + 0.25))), hip)
    turn(r, B["HIP"], axis_rot(Z, -roll * 0.4), hip)
    r.rotate(B["BELLY"], axis_rot(Y, -snake * 0.5))
    r.rotate(B["CHEST"], axis_rot(Y, -snake * 0.7))
    r.rotate(B["CHEST"], axis_rot(Z, -roll * 0.6))
    for (pl, ua, fa, hd, fan, claw, side) in B["ARMS"]:   # the shoulders hunch up with the lifted claw
        lift = lift_r if side > 0 else lift_l
        r.rotate(pl, axis_rot(Z, side * 10.0 * lift))
    # claws: planted, they stay on the ground as the body passes over them; lifted, the hand rises high with the elbow
    # above the shoulder (a mantis' fold) and reaches far ahead
    for (pl, ua, fa, hd, fan, claw, side) in B["ARMS"]:
        q, planted, k = limb("fore", side)
        mid = np.array([side * dims["hand"][0], dims["hand"][1], dims["hand"][2] - 40.0 * s])
        if sp:   # far ahead of the sunk shoulders and out to the side
            sh = rest[ua]
            mid = np.array([side * (abs(sh[0]) + sp["hand_out"] * s), dims["hand"][1], sh[2] - sp["hand_fwd"] * s])
        if planted:   # on the ground at the ground's speed
            z = mid[2] - stance / 2 + stance * k
            y, curl = mid[1], 0.0
        else:         # up high, reaching past the landing spot (`reach` of the stance further) and settling onto it
            lift = g.claw_lift * s * (1.0 - 0.6 * g.limp * (side < 0))
            over = stance * (g.reach - 1.0) + 25.0 * s
            z = (mid[2] + stance / 2 - (stance + over) * hermite([(0, 0), (0.35, 0.18), (0.8, 1.0), (1, 1)], k)
                 + over * smooth((k - 0.8) / 0.2))
            y = mid[1] - lift * math.sin(math.pi * min(1.0, k * 1.1)) ** 0.7
            # the claws' tips up as the hand rises and reaches (they would hang through the ground), flat to land
            curl = -g.claw_curl * math.sin(math.pi * min(1.0, k * 1.05)) ** 0.8
        target = np.array([mid[0] + side * 14.0 * (0 if planted else math.sin(math.pi * k)) * s, y, z])
        r.ik(ua, fa, hd, target, np.array([side * 0.9, -0.45, 0.15]) if sp else np.array([side * 0.7, -0.6, 0.45]))
        # the hand keeps the idle's turn (claws ahead, flat on the ground), tipped up while it swings
        r.rotate(hd, base.R[hd] @ r.R[hd].T)
        if curl:
            r.rotate(hd, axis_rot(X, curl))
    # hind feet: knees out like a frog's, the feet stepping under him
    for th, sh, ft, side in B["LEGS"]:
        q, planted, k = limb("hind", side)
        mid = np.array([side * dims["foot"][0] * 0.85, dims["foot"][1], dims["foot"][2] - 20.0 * s])
        if sp:   # trailing behind the hips, out to the side
            mid = np.array([side * (dims["foot"][0] * 0.85 + sp["foot_out"] * s), dims["foot"][1],
                            rest[th][2] + sp["foot_back"] * s])
        if planted:
            z = mid[2] - stance / 2 + stance * k
            y, pitch = mid[1], 0.0
        else:
            z = mid[2] + stance / 2 - stance * smooth(k)
            y = mid[1] - g.foot_lift * s * math.sin(math.pi * k)
            pitch = 25.0 * math.sin(math.pi * min(1.0, k * 2))
        r.ik(th, sh, ft, np.array([mid[0], y, z]),
             np.array([side * 1.0, -0.35, 0.2]) if sp else np.array([side * 0.95, -0.25, -0.1]))
        r.rotate(ft, axis_rot(X, pitch) @ base.R[ft] @ r.R[ft].T)
    # head: low, locked on ahead against the spine's snake and roll, and a sudden twitch of a tilt once a loop
    r.rotate(B["HEAD"], axis_rot(Y, (snake * 1.2)))
    r.rotate(B["HEAD"], axis_rot(Z, roll * 0.8))
    tw = smooth((p % 1.0 - 0.55) / 0.04) * (1 - smooth((p % 1.0 - 0.72) / 0.12))
    r.rotate(B["HEAD"], axis_rot(Z, g.twitch * tw))
    if g.head_low:
        r.rotate(B["HEAD"], axis_rot(X, g.head_low))
    if sp:   # held up against the tip, looking ahead
        r.rotate(B["HEAD"], axis_rot(X, -0.85 * sp["pitch"]))
    return r


# SkullGreymon's slots: walk 25 frames / 500 units, slow walk 29 / 500, run 23 / 1000, the battle walks as the walk
# (low HP) and the run; footstep sounds on frames 3 / 15, 3 / 16 and 5 / 16. The walk: the movie's sprawling crawl
# (the user, 2026-11-01, after trying the sprawl as his run: "Maybe we have the crawling animation for diaboromon
# when he walks then use the running animation for running?"), one limb at a time; the slow walk too, slower and
# heavier with the head hung (partner.c follows with the slow walk instead of the walk whenever he is sleepy, tired,
# hurt or sick, which a kept-awake Mega mostly is: the user, "he doesnt use the crawling when walking"); the low-HP
# battle walk stays the hunched lizard crawl; the run and battle walk a quick diagonal scuttle at the run's speed
# (13 frames, 545 units).
SPRAWL = dict(pitch=22.0, hand_fwd=160.0, hand_out=70.0, foot_back=170.0, foot_out=40.0, hip_snake=9.0)
# Seraphimon's battle stands: (name, slot, dazed, ticks a loop); Angemon's loop 16 frames
SERA_STANDS = [("battle_idle", 0x21, False, 16), ("stun", 0x22, True, 24)]

DIAB_GAITS = [
    ("walk", 0x02, Crawl(24, 500, 0.56, WALK_ORDER, 50, 35, 4, 90, 14, 6, 10, 2 / 24, reach=1.2, surge=10,
                         sprawl=SPRAWL, claw_curl=25.0)),
    ("slow_walk", 0x03, Crawl(28, 500, 0.56, WALK_ORDER, 45, 35, 3, 90, 12, 5, 4, 2 / 28, reach=1.2, surge=6,
                              sprawl=SPRAWL, claw_curl=25.0, head_low=10)),
    ("run", 0x04, Crawl(12, 12 * 1000 / 22, 0.48, TROT_ORDER, 80, 55, 14, 30, 5, 4, 0, 2 / 12, reach=1.1)),
    ("battle_walk_low", 0x23, Crawl(24, 500, 0.74, WALK_ORDER, 60, 30, 12, 26, 9, 9, 22, 2 / 24, limp=0.8,
                                    head_low=8, surge=10)),
    ("battle_walk", 0x24, Crawl(12, 12 * 1000 / 22, 0.48, TROT_ORDER, 80, 55, 14, 34, 5, 4, 0, 2 / 12, reach=1.1)),
]


# Magnadramon's sleep (the user, 2026-11-01: "she has no sleep animation, she sleeps in the air"): Megadramon's own sleep
# rises (his body 250 -> 394 units up), and DW2's knockdown ends on her back (standard_moveset.json). Here she sinks
# until her belly rests on the ground, the body laid level, the legs tucked under her, the forearms in front, the
# neck curled down so the head rests by the hands on its cheek with the mouth shut (standard_moveset.json jaw_by_dw2
# "shut", the closed turn of her DW2 casts), the tail curled round her -x side
# on the ground, the wings drooping. 27 frames (Megadramon's 0x09: partner.c plays it to frameCount-5 and holds):
# the idle for 3, the ease over 3-20, then held.
MAGN_SLEEP_TICKS = 27


def mesh_points(r, b):
    ob = r.mmd.tmd.objects[r.skel[b][0]]
    vs = np.array([struct.unpack_from("<3h", r.mmd.tmd.vpool, (ob["v_index"] + j) * 8) for j in range(ob["nv"])], float)
    return vs @ r.R[b].T + r.T[b]


def lowest(r, bones):
    """The lowest point (largest y: y is down) of the bones' meshes."""
    return max(mesh_points(r, b)[:, 1].max() for b in bones)


def magn_setup(base):
    """What the sleep pose needs from the rig: how far the tilted body sinks to rest on the ground, the feet's and
    hands' heights over their lowest points, the jaw's turn on the head shut (the moveset's jaw_by_dw2 "shut")."""
    B = MAGN
    r = base.copy()
    for b in [x for x in range(1, len(r.skel)) if r.skel[x][1] == 0]:
        turn(r, b, axis_rot(X, 30.0), base.T[B["HIPS"]])
    sink = -lowest(r, B["TORSO"]) + 12.0
    up = {b: lowest(base, [b]) - base.T[b][1] for b in [leg[2] for leg in B["LEGS"]] + [arm[2] for arm in B["ARMS"]]}
    moveset = json.loads((Path(__file__).resolve().parents[1] / "species/standard_moveset.json").read_text(encoding="utf-8"))
    shut = np.array(M.rot_matrix(*moveset["jaw_by_dw2"]["0xeb"]["shut"]), float)
    l0 = base.R[B["HEAD"]].T @ base.R[B["JAW"]]
    d = l0.T @ (shut / np.linalg.norm(shut, axis=0))
    ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(d) - 1) / 2))))
    ax = np.array([d[2][1] - d[1][2], d[0][2] - d[2][0], d[1][0] - d[0][1]])
    return dict(sink=sink, up=up, jaw_axis=ax / (np.linalg.norm(ax) or 1), jaw_angle=ang)


def magn_sleep(base, w, dims):
    """The sleep pose at weight w (0: the idle's first frame, 1: curled up on the ground)."""
    B = MAGN
    r = base.copy()
    hips = base.T[B["HIPS"]].copy()
    for b in [x for x in range(1, len(r.skel)) if r.skel[x][1] == 0]:   # the body (and the big wings) laid level
        turn(r, b, axis_rot(X, 30.0 * w), hips)
    r.translate(np.array([0.0, dims["sink"] * w, 0.0]))
    hips, chest = r.T[B["HIPS"]].copy(), r.T[B["NECK"][0]].copy()
    for th, sh, ft, side in B["LEGS"]:   # tucked under her, knees forward
        final = np.array([side * 55.0, -dims["up"][ft], hips[2] - 10.0])
        r.ik(th, sh, ft, base.T[ft] + (final - base.T[ft]) * w, np.array([side * 0.4, -0.6, -1.0]))
        r.rotate(ft, axis_rot(X, -20.0 * w) @ base.R[ft] @ r.R[ft].T)
    for ua, fa, hd, side in B["ARMS"]:   # the forearms in front of the chest, on the ground
        final = np.array([side * 38.0, -dims["up"][hd], chest[2] - 95.0])
        r.ik(ua, fa, hd, base.T[hd] + (final - base.T[hd]) * w, np.array([side * 1.0, -0.2, 0.5]))
        r.rotate(hd, axis_rot(X, -25.0 * w) @ base.R[hd] @ r.R[hd].T)
    # the neck curled down and to the +x side, the head on its cheek by the hands (lowered until it touches)
    n1, n2 = B["NECK"]
    head, jaw = B["HEAD"], B["JAW"]
    want_rot = axis_rot(Z, 22.0 * w) @ axis_rot(Y, -18.0 * w) @ axis_rot(X, 12.0 * w) @ base.R[head]
    l0 = base.R[head].T @ base.R[jaw]
    target = np.array([30.0, 0.0, chest[2] - 135.0])
    for _ in range(3):
        aim = base.T[head] + (target - base.T[head]) * w
        r.ik(n1, n2, head, aim, np.array([0.3, -1.0, 0.2]))
        r.rotate(head, want_rot @ r.R[head].T)
        r.rotate(jaw, r.R[head] @ l0 @ axis_rot(dims["jaw_axis"], dims["jaw_angle"] * w) @ r.R[jaw].T)   # shut
        target[1] -= lowest(r, [head, jaw]) - 4.0   # the lowest point of the head onto the ground
    # the tail curled round her -x side on the ground: each piece swept further round, down to the ground
    sweep = (25.0, 85.0, 145.0, 200.0)
    tail = B["TAIL"]
    for k, b in enumerate(tail):
        nxt = tail[k + 1] if k + 1 < len(tail) else None
        cur = (r.T[nxt] - r.T[b]) if nxt is not None else r.R[b] @ r.tip(b)
        length = np.linalg.norm(cur)
        a = math.radians(sweep[k])
        dy = min(length * 0.95, max(-length * 0.95, -14.0 - r.T[b][1]))
        hl = math.sqrt(max(0.0, length * length - dy * dy))
        want = np.array([-math.sin(a) * hl, dy, math.cos(a) * hl])
        new = slerp_dir(cur, want, w)
        if nxt is not None:
            r.aim(b, nxt, new)
        else:
            r.aim_point(b, r.tip(b), new)
    for wg, side in B["FOLD"]:   # the wings drooping against her back
        r.rotate(wg, axis_rot(Z, side * 28.0 * w))
    return r


def write_frames(path, base, who, name, slot, note, frames, root, loop=True):
    doc = {"_comment": (f"{who}'s {name} (slot {slot:#04x}; dw1_mega_walks.py): {note}, for dw1_new_species.py "
                        "--slot-frames. Per tick, per bone 1..n-1 of the build's skeleton: [rx, ry, rz, x, y, z] (DW1 "
                        "frame angles, 4096 a turn; offset from the parent bone); root: bone 0 per tick. loop: the "
                        "last frame equals the first."),
           "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": loop,
           "root": [[round(v, 1) for v in r] for r in root],
           "frames": [[[round(v, 1) for v in b] for b in f] for f in frames]}
    keys = ("_comment", "stem", "bone_count", "skeleton", "loop", "root")
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in keys),
             ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]), ' ]', '}']
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    a = sys.argv[1:]
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    a = [x for i, x in enumerate(a) if x != "--only" and (i == 0 or a[i - 1] != "--only")]
    if len(a) != 2:
        sys.exit("usage: dw1_mega_walks.py <built species dir> <out dir> [--only NAME,...]")
    global SERA, DIAB, MAGN
    base = Rig(a[0])
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    if base.stem == "SERA":
        SERA = by_object(base.skel, SERA_OBJ)
        who, gaits = "Seraphimon", SERA_GAITS
        make = lambda g, t: sera_frame(base, g, t)   # noqa: E731
    elif base.stem in ("DIAB", "DIAX"):
        DIAB = by_object(base.skel, DIAB_OBJ)
        dims = diab_setup(base)
        who, gaits = "Diaboromon" + (" (the final boss)" if base.stem == "DIAX" else ""), DIAB_GAITS
        make = lambda g, t: diab_frame(base, g, t, dims)   # noqa: E731
    elif base.stem == "MAGN":
        MAGN = by_object(base.skel, MAGN_OBJ)

        dims = magn_setup(base)
        frames = [magn_sleep(base, smooth((t - 3) / 17), dims).frame() for t in range(MAGN_SLEEP_TICKS)]
        note = f"a {MAGN_SLEEP_TICKS}-frame lie-down, held"
        path = out / "magn_sleep.frames.json"
        write_frames(path, base, "Magnadramon", "sleep", 0x09, note, frames, [[0.0] * 6 for _ in frames], loop=False)
        print(f"{path}: slot 0x09, {len(frames)} frames, {note}")
        return
    else:
        sys.exit(f"{base.stem}: not Seraphimon (SERA), Diaboromon (DIAB / DIAX) or Magnadramon (MAGN)")
    if base.stem == "SERA":
        for name, slot, dazed, ticks in SERA_STANDS:
            if only and name not in only:
                continue
            frames = [sera_stand(base, t, ticks, dazed).frame() for t in range(ticks + 1)]
            frames[-1] = frames[0]
            note = f"a {ticks}-tick standing loop"
            path = out / f"sera_{name}.frames.json"
            write_frames(path, base, who, name, slot, note, frames, [[0.0] * 6 for _ in frames])
            print(f"{path}: slot {slot:#04x}, {len(frames)} frames, {note}")
    for name, slot, g in gaits:
        if only and name not in only:
            continue
        frames = [make(g, t).frame() for t in range(g.ticks + 1)]
        frames[-1] = frames[0]
        root = [[0.0, 0.0, 0.0, 0.0, 0.0, -g.dist * t / g.ticks] for t in range(g.ticks + 1)]
        note = f"{round(g.dist)} units forward per {g.ticks}-tick loop"
        path = out / f"{base.stem.lower()}_{name}.frames.json"
        write_frames(path, base, who, name, slot, note, frames, root)
        print(f"{path}: slot {slot:#04x}, {len(frames)} frames, {note}")


if __name__ == "__main__":
    main()
