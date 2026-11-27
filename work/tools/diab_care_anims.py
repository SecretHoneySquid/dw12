# Writes Diaboromon's (DIAB) care / field animations of 2026-11-18 as frames files for dw1_new_species.py --slot-frames
# (shipped by species_slot_splice.py SLOT=FILE): eat 0x08, sleep 0x09, brains training 0x16, the curling throw 0x1D;
# posed on the live build's own skeleton from its own idle (0x00) and curling aim (0x1C).
#   python -P -E diab_care_anims.py <live species dir> <out dir> [--only eat,sleep,brains,curl]
# The user (2026-11-18, after GIFs of his field / care slots): "eatingg doesnt look like eating, sleep should put him
# hands under his head to make it comfy and turn his head :), brians looks weird, 0x1d is just him gliding around?"
# - 0x08 eat (partner.c partnerTickFeedItem): the food is drawn at the Tamer's hand (game_menu.c renderFeedingItem) in
#   front of him and taken away on animFrame 11 of slot 8 (about tick 10). He leans in, neck stretched, and snaps it up
#   with his mask on tick ~10, pulls back, then chomps (the slot's cue on tick 21) and chews with head and neck bobs (no
#   jaw in this rig), a second chomp, swallows, and settles back into the idle's first frame. Claws and feet stay planted.
#   Retail eats (SkullGreymon, Greymon, MetalGreymon, Agumon): a bite around tick 10-11, then 2-3 chews with head bobs.
# - 0x09 sleep (partnerTickSleep: plays to frameCount - 5, then fades to black over 40 frames and holds the last frame):
#   from the idle he sinks onto his belly, legs folding out to the sides, draws both arms in and crosses the hands under
#   his chin, then lays his head on them like a pillow, turned and tipped to one side; a last settle, then still from
#   tick SLEEP_STILL (frameCount - 5 is well after). No root motion (the old one, SkullGreymon's, slid him 130 back).
# - 0x16 brains (trn_brain.c: restarted every 35 ticks for up to 1200): from the idle he lifts his right claw to his chin,
#   tilts his head and gives small nods while he thinks (the slot's cue on tick 14), then the claw goes back to the
#   floor; 35 frames, the first and the last the idle's first frame, so the restarts join. (Before: SkullGreymon's
#   arm-tuck retargeted onto his long arm swung it behind his back, claws pointing backwards, for 20 ticks.)
# - 0x1D curling throw (kar.c KAR_beginThrow; the held stone is drawn at his root location - 80 x, so the root track
#   carries it): the template's root track is kept (back 200 by tick 30, held, a lunge forward on 36-39, a slide with
#   a sway to tick 60, back to the start on 70). The pose rides it: from the aim pose 0x1C (held, unchanged) he sinks
#   into a crouch and draws back, right claw low by the stone, coils (cue 29), lunges and slides forward low, the weight
#   on the front (right claw pushing the stone, left arm out for balance, legs trailing), lets go, then rises and comes
#   back into the idle. (Before: one frozen pose for all 71 ticks while the root track slid him about: a glide.)
# Every file: nothing under the floor (glb_round1_fixes.ground_limbs / lift); the slots that start or end on the idle
# start / end on its first frame exactly.
# numpy.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import glb_round1_fixes as R1  # noqa: E402
from glb_round1_fixes import Build, Pose, axis_rot, ease  # noqa: E402

CLEAR = R1.CLEAR
X, Y, Z = np.eye(3)
UP = np.array([0.0, -1.0, 0.0])

# Bones of the build (glb_round1_fixes.diab_bones, by mesh object); +x is his left.
HIP, BELLY, CHEST, HEAD = 1, 3, 24, 5
ARM = {"L": (6, 7, 8, 9, 10, 11), "R": (12, 13, 14, 15, 16, 17)}   # plate, upper, fore, hand, claw fan, single claw
LEG = {"L": (20, 21, 22), "R": (23, 18, 19)}                       # thigh, shin, foot


def rad(d):
    return math.radians(d)


def turn(yaw=0.0, pitch=0.0, roll=0.0):
    """A turn in the body's frame, degrees: yaw + = the front (-z) toward his left (+x), pitch + = the front down,
    roll + = the top toward his left."""
    return axis_rot(Y, -rad(yaw)) @ axis_rot(X, rad(pitch)) @ axis_rot(Z, rad(roll))


def smooth(x):
    return ease(x)


def env(t, a, b):
    """0 before tick a, eased up to 1 at tick b."""
    return ease((t - a) / (b - a)) if b > a else float(t >= a)


def bump(t, c, w):
    """A smooth bump: 1 at tick c, 0 at c +- w."""
    x = abs(t - c) / w
    return 0.5 * (1 + math.cos(math.pi * x)) if x < 1 else 0.0


def kf(t, keys):
    """A channel through (tick, value) keys, eased between neighbours (values may be tuples)."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            w = ease((t - t0) / (t1 - t0)) if t1 > t0 else 1.0
            if isinstance(v0, (tuple, list)):
                return tuple(a + (b - a) * w for a, b in zip(v0, v1))
            return v0 + (v1 - v0) * w
    return keys[-1][1]


class Rig:
    """The build and its reference frames (the idle's first frame), with a poser: trunk turns and offsets, the
    head, and each limb planted or placed by two-bone IK."""

    def __init__(self, b):
        self.b = b
        self.idle = [list(v) for v in b.slot(0)[0][0]]
        ps = Pose(b, self.idle)
        self.ps0 = ps
        self.hand0 = {s: (ps.T[ARM[s][3]].copy(), ps.R[ARM[s][3]].copy()) for s in "LR"}
        self.foot0 = {s: (ps.T[LEG[s][2]].copy(), ps.R[LEG[s][2]].copy()) for s in "LR"}

    def pose(self, base=None, hip=(0, 0, 0), move=(0, 0, 0), belly=(0, 0, 0), chest=(0, 0, 0), head=(0, 0, 0),
             hands=None, feet=None, plates=None, wrist=None, claws=None, knee_up=0.0):
        """One frame from `base` (the idle): hip / belly / chest / head = (yaw, pitch, roll) degrees in the body's frame,
        each about its own joint (the trunk's turns carry on to the parts above); move = the trunk's offset (x, y, z);
        hands / feet: per side None (planted where the base has it, its turn kept) or (position, turn matrix or None)
        in model space; wrist: per side an extra (yaw, pitch, roll) of the hand in the body's frame; claws: per side
        a curl (degrees) of the claw fan and single claw; plates: per side a shoulder plate turn (yaw, pitch, roll)."""
        b = self.b
        ps = Pose(b, base or self.idle)
        ref = Pose(b, base or self.idle)
        hands, feet = hands or {}, feet or {}
        B = turn(*hip)
        ps.rotate(HIP, B)
        ps.translate(np.asarray(move, float))
        Qb = B @ turn(*belly) @ B.T
        ps.rotate(BELLY, Qb)
        B = B @ turn(*belly)
        Qc = B @ turn(*chest) @ B.T
        ps.rotate(CHEST, Qc)
        B = B @ turn(*chest)
        ps.rotate(HEAD, B @ turn(*head) @ B.T)
        self.body = B
        for s, (plate, up, fore, hand, fan, single) in ARM.items():
            if plates and plates.get(s):
                ps.rotate(plate, B @ turn(*plates[s]) @ B.T)
            tgt = hands.get(s)
            pos, rot = (ref.T[hand].copy(), ref.R[hand].copy()) if tgt is None else tgt
            if rot is None:
                rot = B @ ref.R[hand]
            if wrist and wrist.get(s):
                rot = B @ turn(*wrist[s]) @ B.T @ rot
            pole = ref.T[fore] - (ref.T[up] + ref.T[hand]) / 2
            pole = B @ pole if tgt is not None else pole
            ps.ik2(up, fore, hand, pos, pole)
            ps.rotate(hand, rot @ ps.R[hand].T)
            if claws and claws.get(s):
                ax = ps.R[hand] @ X
                ps.rotate(fan, axis_rot(ax, rad(claws[s])))
                ps.rotate(single, axis_rot(ax, rad(claws[s])))
        for s, (thigh, shin, foot) in LEG.items():
            tgt = feet.get(s)
            pos, rot = (ref.T[foot].copy(), ref.R[foot].copy()) if tgt is None else tgt
            if rot is None:
                rot = ref.R[foot]
            pole = ref.T[shin] - (ref.T[thigh] + ref.T[foot]) / 2
            pole = pole / (np.linalg.norm(pole) or 1) + UP * knee_up   # knee_up: the knees bend up (folded legs)
            ps.ik2(thigh, shin, foot, pos, pole)
            ps.rotate(foot, rot @ ps.R[foot].T)
        return ps.to_row()


def lowest(b, row, bones=None):
    return Pose(b, row).lowest(bones)[0]


def settle_on_floor(b, rows, keep=()):
    """In place: each frame's lowest point brought onto the floor (lifted out of it or lowered from the air), except
    the frames in `keep`."""
    for f, r in enumerate(rows):
        if f in keep:
            continue
        d = lowest(b, r) + CLEAR
        for j in b.tops:
            r[j - 1][7] -= d
    return rows


def no_sink(b, rows, keep=()):
    """In place: claws and feet out of the floor by IK, then any frame still under it lifted (glb_round1_fixes)."""
    arms, legs, body = R1.diab_bones(b)
    saved = {f: [list(v) for v in rows[f]] for f in keep}
    R1.ground_limbs(b, rows, False, arms, legs, body)
    for f, r in saved.items():
        rows[f] = r
    for f, r in enumerate(rows):
        if f in keep:
            continue
        d = lowest(b, r) + CLEAR
        if d > 0:
            for j in b.tops:
                r[j - 1][7] -= d
    return rows


ICE_TAIL = 18   # Ice Statue: the return after the strike (tick 17, the cue) is re-timed from this tick on


def even_tail(b, rows, t0):
    """The frames from t0 on re-timed so that the motion (largest vertex step) runs at an even pace, eased at both
    ends: a clip that holds still and then snaps back keeps its path and its length but moves steadily."""
    pts = [np.concatenate(list(Pose(b, r).points().values())) for r in rows[t0:]]
    d = np.r_[0.0, np.cumsum([np.abs(pts[i] - pts[i - 1]).max() for i in range(1, len(pts))])]
    n = len(pts) - 1
    out = [list(map(list, r)) for r in rows[:t0]]
    for i in range(n + 1):
        goal = d[-1] * ease(i / n)
        k = min(n - 1, int(np.searchsorted(d, goal, side="right")) - 1)
        k = max(0, k)
        w = 0.0 if d[k + 1] <= d[k] else (goal - d[k]) / (d[k + 1] - d[k])
        out.append(R1.blend(rows[t0 + k], rows[t0 + k + 1], min(1.0, max(0.0, w))))
    return out


# ---------------------------------------------------------------- 0x08 eat

EAT_FC = 51   # the template's length (the cue, a chomp, stays on tick 21)
# (tick, value) keys. move: the trunk's offset (x, y down, z: - = forward); pitches + = the front down (degrees)
EAT = {
    "move": [(0, (0, 0, 0)), (7, (0, 30, -92)), (9, (0, 40, -124)), (11, (0, 30, -96)), (14, (0, 10, -34)),
             (19, (0, 12, -34)), (21, (0, 20, -40)), (24, (0, 12, -34)), (28, (0, 12, -34)), (30, (0, 20, -40)),
             (33, (0, 12, -32)), (37, (0, 0, -22)), (40, (0, -6, -14)), (45, (0, -2, -4)), (50, (0, 0, 0))],
    "hip": [(0, 0), (7, 5), (9, 6), (14, 2), (37, 2), (40, -2), (46, 0), (50, 0)],
    "belly": [(0, 0), (7, 5), (9, 6), (14, 3), (37, 3), (40, 0), (50, 0)],
    "chest": [(0, 0), (7, 10), (9, 15), (11, 9), (14, 2), (19, 4), (21, 8), (24, 3), (28, 4), (30, 8), (33, 3),
              (37, -3), (40, -6), (45, -1), (50, 0)],
    # the head: dips to the food, snaps it up (9), tosses it back (14), chomps on 21 and 30 with chews between,
    # swallows (37-40), back
    "head": [(0, (0, 0, 0)), (7, (0, 20, 0)), (9, (0, 34, 0)), (11, (0, 8, 0)), (14, (0, -16, 0)),
             (17, (4, 12, 6)), (19, (2, 0, -4)), (21, (0, 26, 0)), (24, (-4, 2, -6)), (26, (-3, 14, 5)),
             (28, (0, 0, 0)), (30, (2, 26, -5)), (33, (3, 2, 5)), (35, (0, 12, 0)), (37, (0, -12, 0)),
             (40, (0, -14, 0)), (45, (0, -3, 0)), (50, (0, 0, 0))],
}


def make_eat(rig):
    rows = []
    for t in range(EAT_FC):
        rows.append(rig.pose(move=kf(t, EAT["move"]), hip=(0, kf(t, EAT["hip"]), 0), belly=(0, kf(t, EAT["belly"]), 0),
                             chest=(0, kf(t, EAT["chest"]), 0), head=kf(t, EAT["head"])))
    rows[0] = [list(v) for v in rig.idle]
    rows[-1] = [list(v) for v in rig.idle]
    return rows


# ---------------------------------------------------------------- 0x16 brains

BRAINS_FC = 35   # trn_brain.c restarts the slot every 35 ticks: the first and the last frame are the idle's first
BRAINS = dict(hand=(-26.0, -184.0, -224.0), hand_turn=(-40.0, -52.0, 10.0), claws=-25.0)


def brains_hold(rig, t, w, k=None):
    """The thinking pose at weight w (0 = the idle): his right claw under his chin, the head bowed and tilted; t adds
    the small nods, chin taps and the tilt that come and go while he holds it."""
    k = {**BRAINS, **(k or {})}
    p0, r0 = rig.hand0["R"]
    tgt = np.array(k["hand"], float)
    tap = UP * (8.0 * (bump(t, 16, 2) + bump(t, 21, 2)))
    arc = UP * 70.0 * math.sin(math.pi * w) * (1.0 if w < 1 else 0.0)
    pos = p0 + (tgt - p0) * w + arc + tap * w
    rot = turn(*(v * w for v in k["hand_turn"])) @ r0
    nod = 7.0 * (bump(t, 14, 2.5) + bump(t, 19, 2.5) + bump(t, 24, 2.5))
    tilt = 12.0 * env(t, 9, 14) * (1 - env(t, 25, 29))
    head = (-10.0 * w, (6.0 + nod) * w, tilt * w)
    return rig.pose(move=(14.0 * w, -6.0 * w, 8.0 * w), hip=(0, -2.0 * w, -2.0 * w), chest=(-5.0 * w, -4.0 * w, 0),
                    head=head, hands={"R": (pos, rot)}, claws={"R": k["claws"] * w})


def make_brains(rig, k=None):
    rows = []
    for t in range(BRAINS_FC):
        w = env(t, 0, 8) * (1 - env(t, 26, 34))
        rows.append(brains_hold(rig, t, w, k))
    rows[0] = [list(v) for v in rig.idle]
    rows[-1] = [list(v) for v in rig.idle]
    return rows


# ---------------------------------------------------------------- 0x1D curling throw

CURL_FC = 71   # the template's length and root track (kept: the stone is drawn at his root location - 80 x)
CURL_IN = 7    # ticks from the aim pose (0x1C) into the crouch
# keys in model space (the root track moves all of it): x + = his left, y + = down, z - = forward
CURL = {
    "move": [(0, (0, 60, 0)), (6, (0, 105, 10)), (20, (0, 115, 20)), (30, (0, 140, 40)), (35, (0, 145, 45)),
             (38, (0, 130, -90)), (40, (0, 126, -110)), (45, (0, 122, -120)), (52, (0, 118, -110)),
             (57, (0, 105, -90)), (64, (0, 45, -30)), (70, (0, 0, 0))],
    "hip": [(0, (0, 4, 0)), (30, (0, 8, 0)), (36, (0, 9, 0)), (40, (0, 10, 0)), (44, (0, 10, -4)),
            (48, (0, 10, -6)), (52, (0, 9, 0)), (57, (0, 7, 5)), (60, (0, 5, 5)), (65, (0, 3, 0)), (70, (0, 0, 0))],
    "belly": [(0, 4), (30, 6), (40, 8), (55, 6), (70, 0)],
    "chest": [(0, 8), (28, 12), (34, 15), (40, 16), (50, 15), (58, 9), (70, 0)],
    "head": [(0, (0, -10, 0)), (30, (0, -4, 0)), (34, (0, 4, 0)), (40, (0, -18, 0)), (50, (0, -20, 0)),
             (58, (0, -8, 0)), (70, (0, 0, 0))],
    # the right claw down by the stone, then pushing it forward (release 45, the slot's cue), follow-through
    "R": [(0, (-140, -60, -60)), (6, (-120, -40, -40)), (28, (-110, -40, -10)), (34, (-110, -40, 20)),
          (38, (-90, -40, -250)), (41, (-80, -40, -330)), (45, (-70, -45, -380)), (48, (-80, -90, -380)),
          (55, (-140, -80, -320)), (62, (-230, -60, -200)), (70, None)],
    "R_turn": [(0, (30, 0, 0)), (34, (30, 0, 0)), (41, (20, -10, 0)), (45, (20, -25, 0)), (55, (10, -10, 0)),
               (70, (0, 0, 0))],
    "R_claws": [(0, 10), (44, 10), (46, -25), (55, -10), (70, 0)],
    # the left arm reaches out to the side for balance in the slide
    "L": [(0, (250, -60, -150)), (28, (260, -60, -120)), (34, (260, -60, -100)), (38, (330, -110, -160)),
          (45, (360, -140, -170)), (55, (330, -110, -160)), (62, (280, -70, -130)), (70, None)],
    "L_turn": [(0, (0, 0, 0)), (38, (0, 0, 0)), (45, (-20, -20, -20)), (55, (-10, -10, -10)), (70, (0, 0, 0))],
    # feet: braced in the crouch, then the left under the body and the right trailing far back in the slide
    "Lf": [(0, (110, -19, 150)), (30, (120, -19, 160)), (36, (120, -19, 160)), (40, (130, -19, 70)),
           (55, (130, -19, 60)), (62, (110, -19, 110)), (70, None)],
    "Rf": [(0, (-140, -19, 80)), (30, (-150, -19, 100)), (36, (-150, -19, 110)), (40, (-170, -19, 330)),
           (55, (-170, -19, 330)), (62, (-150, -19, 180)), (70, None)],
}


def _keys(keys, ref):
    """Position keys with None = the idle's place (ref)."""
    return [(t, tuple(ref) if v is None else v) for t, v in keys]


def make_curl(rig, aim):
    k = CURL
    hand_l, hand_r = rig.hand0["L"], rig.hand0["R"]
    foot_l, foot_r = rig.foot0["L"], rig.foot0["R"]
    rows = []
    for t in range(CURL_FC):
        hands = {"L": (np.array(kf(t, _keys(k["L"], hand_l[0]))), turn(*kf(t, k["L_turn"])) @ hand_l[1]),
                 "R": (np.array(kf(t, _keys(k["R"], hand_r[0]))), turn(*kf(t, k["R_turn"])) @ hand_r[1])}
        feet = {"L": (np.array(kf(t, _keys(k["Lf"], foot_l[0]))), foot_l[1]),
                "R": (np.array(kf(t, _keys(k["Rf"], foot_r[0]))), foot_r[1])}
        row = rig.pose(move=kf(t, k["move"]), hip=kf(t, k["hip"]), belly=(0, kf(t, k["belly"]), 0),
                       chest=(0, kf(t, k["chest"]), 0), head=kf(t, k["head"]), hands=hands, feet=feet,
                       claws={"R": kf(t, k["R_claws"])})
        if t < CURL_IN:   # out of the aim pose (0x1C, held before this slot: frame 0 is it exactly)
            row = R1.blend(aim, row, ease(t / CURL_IN))
        rows.append(row)
    rows[0] = [list(v) for v in aim]
    rows[-1] = [list(v) for v in rig.idle]
    return rows


# ---------------------------------------------------------------- 0x09 sleep

SLEEP_FC = 46       # frames (the game fades from frameCount - 5 = 41)
SLEEP_STILL = 34    # still from this tick


SLEEP = dict(drop=180.0, hip=(0.0, -9.0, 0.0), belly=(0.0, 2.0, 0.0), chest=(0.0, 3.0, 0.0), head=(36.0, -2.0, 24.0),
             feet_out=60.0, feet_back=40.0, knee_up=1.0, hand_x=34.0, hand_y=-40.0, hand_dz=-95.0, hand_turn=78.0,
             stack=-15.0)


def sleep_pose(rig, w_body=1.0, w_arms=1.0, w_head=1.0, breath=0.0, **k):
    """Lying on his belly (the hips on the floor, the chest a little up on the folded arms), the hands crossed under
    the chin, the head laid on them turned to his left and tipped onto its cheek. w_*: how far each part has gone
    from the idle (0-1); k: SLEEP's values."""
    k = {**SLEEP, **k}
    ps0 = rig.ps0
    hip = tuple(v * w_body for v in k["hip"])
    belly = tuple(v * w_body for v in k["belly"])
    chest = tuple(v * w_body for v in k["chest"])
    chest = (chest[0], chest[1] - breath, chest[2])
    head = tuple(v * w_head for v in k["head"])
    feet = {}
    for s, sx in (("L", 1.0), ("R", -1.0)):   # out to the sides and a little back: the legs fold out like a lizard's
        p0, r0 = rig.foot0[s]
        feet[s] = (p0 + np.array([sx * k["feet_out"], 0.0, k["feet_back"]]) * w_body, r0)
    hands = {}
    hz = ps0.T[HEAD][2] + k["hand_dz"]
    for s, sx, dy in (("L", 1.0, 0.0), ("R", -1.0, k["stack"])):   # crossed under the chin, claws pointing across
        p0, r0 = rig.hand0[s]
        tgt = np.array([sx * k["hand_x"], k["hand_y"] + dy, hz])
        arc = UP * 45.0 * math.sin(math.pi * w_arms)   # lifted on the way (no claw dragged over the floor)
        hands[s] = (p0 + (tgt - p0) * w_arms + arc, axis_rot(Y, sx * rad(k["hand_turn"]) * w_arms) @ r0)
    return rig.pose(hip=hip, move=(0.0, k["drop"] * w_body, 0.0), belly=belly, chest=chest, head=head, hands=hands,
                    feet=feet, knee_up=k["knee_up"] * w_body)


def make_sleep(rig):
    rows = []
    for t in range(SLEEP_FC):
        wb = env(t, 2, 24)
        wa = env(t, 8, 28)
        wh = env(t, 16, SLEEP_STILL - 2)
        br = 2.0 * bump(t, SLEEP_STILL - 3, 3)
        rows.append(sleep_pose(rig, wb, wa, wh, br))
    rows[0] = [list(v) for v in rig.idle]
    return rows


# ---------------------------------------------------------------- output

def write_frames(path, build, rows, roots, loop, note, slot, tol=None):
    """As glb_round3_fixes.write_frames, the comment naming this tool; roots None: no root track (the slot's own:
    the splice keeps the live slot's root records, a rebuild the template's); tol: the encoder precision."""
    for fr in rows:
        for x in fr:
            if any(abs(s - 4096) > 1 for s in x[:3]):
                raise SystemExit(f"{path}: a frame with scale (a frames file has none)")
    doc = {"_comment": (f"{note} (diab_care_anims.py, slot {slot:#04x}): for dw1_new_species.py --slot-frames. Per tick, "
                        "per bone 1..n-1 of the build's skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; "
                        "offset from the parent bone); scale 4096." + (" root: per tick bone 0's [rx, ry, rz, x, y, z]."
                                                                        if roots else "")),
           "stem": build.stem, "bone_count": build.n, "skeleton": [list(x) for x in build.skel], "loop": bool(loop)}
    if tol:
        doc["tol"] = tol
    frames = [[[round(v, 1) for v in x[3:9]] for x in fr] for fr in rows]
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc)]
    if roots:
        lines += [' "root": [', ",\n".join("  " + json.dumps([round(v, 1) for v in r]) for r in roots), ' ],']
    lines += [' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    ys = [lowest(build, r) for r in rows]
    print(f"{path}: {len(rows)} frames{' (loop)' if loop else ''}, lowest point {max(ys):+.1f} (+ = under the floor)")


def main():
    a = sys.argv[1:]
    opt = {}
    for key in ("--only", "--ice", "--ice-slot"):
        if key in a:
            i = a.index(key)
            opt[key] = a[i + 1]
            del a[i:i + 2]
    only = set(opt["--only"].split(",")) if "--only" in opt else None
    if len(a) != 2:
        sys.exit("usage: diab_care_anims.py <live species dir> <out dir> [--only eat,sleep,brains,curl,ice] "
                 "[--ice <scratch build dir> --ice-slot 0xNN]")
    b = Build(a[0])
    if b.stem not in ("DIAB", "DIAX") or (b.stem == "DIAX" and only != {"ice"}):
        sys.exit(f"{b.stem}: this tool poses Diaboromon (DIAB; the boss DIAX only --only ice)")
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    rig = Rig(b)
    made = {}

    def want(n):
        return only is None or n in only

    if "--ice" in opt and want("ice"):
        # Ice Statue without the whole-body spin (the user, 2026-11-18: "ice statue spin looks goofy"): the glTF's
        # bg01 (clip 101) as a scratch build of the builder makes it with tech_clips 0x11=101 (was 0x11=101/spin=1)
        # (--ice DIR: that build; --ice-slot: its Ice Statue slot), the return after the thrust spread evenly over the
        # ticks after the strike (the clip snapped back up to 146 units a tick), its claws kept out of the floor and
        # both ends on the live build's (corrected) battle idle, as round 1 did for the other slots; the live slot's
        # length, so the sound cues (cast 5, strike 17) stay where they are
        g = Build(opt["--ice"])
        slot = int(opt["--ice-slot"], 0)
        live = 0x2E + [int(t) for t in b.meta["techs"]].index(17)   # Ice Statue's slot in the live build's list
        if g.skel != b.skel or g.mmd.tmd.build() != b.mmd.tmd.build():
            sys.exit(f"{opt['--ice']}: not a build of the same model")
        rows, _, fc, _ = g.slot(slot)
        if fc != b.slot(live)[2]:
            sys.exit(f"{opt['--ice']}: slot {slot:#04x} has {fc} frames, the live Ice Statue ({live:#04x}) {b.slot(live)[2]}")
        rows = even_tail(b, rows, ICE_TAIL)
        bidle = [list(v) for v in b.slot(0x21)[0][0]]
        no_sink(b, rows)
        R1.pin(rows, bidle, bidle, 4)
        rows[0], rows[-1] = [list(v) for v in bidle], [list(v) for v in bidle]
        no_sink(b, rows, keep=(0, len(rows) - 1))
        p = out / f"{b.stem.lower()}_ice_statue.frames.json"
        write_frames(p, b, rows, None, False, f"{b.meta['name']}'s Ice Statue (tech 17) without the spin", live)
        made[f"{live:#04x}"] = str(p)
    if want("eat"):
        rows = make_eat(rig)
        no_sink(b, rows, keep=(0, len(rows) - 1))
        p = out / "diab_eat_bites.frames.json"
        write_frames(p, b, rows, [[0.0] * 6] * len(rows), False, "Diaboromon's eat", 0x08)
        made["0x08"] = str(p)
    if want("brains"):
        rows = make_brains(rig)
        no_sink(b, rows, keep=(0, len(rows) - 1))
        p = out / "diab_brains_chin.frames.json"
        write_frames(p, b, rows, [[0.0] * 6] * len(rows), False, "Diaboromon's brains training", 0x16)
        made["0x16"] = str(p)
    if want("sleep"):
        rows = make_sleep(rig)
        no_sink(b, rows, keep=(0,))
        p = out / "diab_sleep_pillow.frames.json"
        write_frames(p, b, rows, [[0.0] * 6] * len(rows), False, "Diaboromon's sleep", 0x09)
        made["0x09"] = str(p)
    if want("curl"):
        aim = [list(v) for v in b.slot(0x1C)[0][0]]
        rows = make_curl(rig, aim)
        no_sink(b, rows, keep=(0, len(rows) - 1))
        p = out / "diab_curl_throw.frames.json"
        # no root track: the slot's own root records stay (the splice keeps the live slot's, a rebuild SkullGreymon's:
        # the same track)
        write_frames(p, b, rows, None, False, "Diaboromon's curling throw", 0x1D)
        made["0x1d"] = str(p)
    lst = out / f"{b.stem.lower()}_care_slots.json"
    lst.write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8")
    print(f"{lst}: " + ",".join(f"{s}={Path(p).name}" for s, p in sorted(made.items())))


if __name__ == "__main__":
    main()
