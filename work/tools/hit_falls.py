# Hit reactions (0x28 front / 0x29 back) that knock the Digimon down and get it back up inside the slot, in the style of
# its retail template (agent S, 2026-11-19). The user: "I feel like some of the hit back and front arent really
# falling down. A clean hit should always make the digimon fall, or? That's how it is in the original game." -> "Like
# the original": where the template's hit knocks it down, ours falls and gets back up within the slot.
#   py -3.11 -P -E work/tools/hit_falls.py make STEM [SLOT ...] [--species-dir DIR] [--out DIR]
#   py -3.11 -P -E work/tools/hit_falls.py deglide STEM [SLOT] [--species-dir DIR] [--out DIR]   (TRIC / GIZA 0x29)
#   py -3.11 -P -E work/tools/hit_falls.py deprop STEM [--species-dir DIR] [--out DIR]   (GOMA 0x2B / 0x2C, agent Y)
#   py -3.11 -P -E work/tools/hit_falls.py smooth STEM [SLOT] [--species-dir DIR] [--out DIR]   (VEEM 0x28, agent Z)
# (agent U, 2026-11-19: the POPFIX slots (VEEM 0x29, MUSH, FLOR / KIWI / APEM 0x29, WARG, DIAB / DIAX 0x29) are made
# without the pops T's checker found; see "no pops" below and notes_u.md in work/out/hits_original_20261119.)
# (agent Y, 2026-11-20: the FLOAT slots (MGRU 0x28, INFE 0x28) no longer rest on a blade tip / long limbs high above
# the floor; written as <stem>_fall_front_grounded.frames.json; see FLOAT and knock_air() below and
# work/out/float_20261120/notes_y.md. `make MGRU 0x28` / `make INFE 0x28` reproduce them.)
# Writes work/species/<stem>_fall_front.frames.json (0x28) / <stem>_fall_back.frames.json (0x29) for
# dw1_new_species.py --slot-frames (species.json "slot_frames"), made from the build's battle stance (0x21 tick 0).
#
# Retail [V, renders of the retail MMDs, side views, root x/z taken out]: nearly every template's 0x28 throws it back
# onto its back and 0x29 forward onto its belly, it lies a few ticks and gets up into the stance by the slot's end
# (Agumon 0x28 down t9-t30, up t33; 0x29 down t9-t30, up t36). Exceptions: Betamon 0x29 (a flinch), Monochromon (rears
# up in both), Garurumon 0x29 (sits back), Elecmon 0x28 (a flip in the air, on his feet by t15). Several flip over
# (Agumon / Gabumon / Penguinmon / Biyomon): ours fall without flipping (the user: no backflips, a flip over is not ok).
#
# How a fall is made (nothing retargeted from the template; the template's slot length is kept, the slot is gameplay):
# - the whole body is one rigid piece turned by the topple angle about the pelvis and put down where it rests: its
#   lowest supporting point (trunk and head, and the legs when they carry it) exactly on the floor, never under it;
#   lifted on top of that while it is knocked off its feet;
# - the legs are re-aimed every tick by two-bone IK at their foot targets: thrown up while airborne, then planted
#   on the floor at the stance's own foot spots from the landing on (knees up when on the back; legs stretched back
#   and the toes on the floor when on the belly), so the get-up ends on the stance's feet without a slide;
# - arms, head, tail, wings: turned by the impact (flung) and then resting; any of them that would go under the floor
#   is lifted about its own joint just enough (smoothed over neighbouring ticks so it never pops);
# - the root track: the knock-back only while airborne (a fast start easing to a stop on the landing tick), then
#   still: no glide once down, none in the get-up;
# - get-up: from the back, sit up about the seat, lean forward over the planted feet, rise into the stance; from the
#   belly, push up and fold the legs under, rise into the stance; the last ticks are the battle stance exactly.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dw1_mgru_hits import frame_scaled, mesh_of, stance_scale  # noqa: E402
from dw1_roof_anims import Rig, axis_rot, rot_to  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
X = np.array((1.0, 0.0, 0.0))
Y = np.array((0.0, 1.0, 0.0))
Z = np.array((0.0, 0.0, 1.0))


def pchip(keys, x):
    """Monotone cubic through [(x, value), ...] (no overshoot between keys; flat outside)."""
    xs, vs = [k for k, _ in keys], [float(v) for _, v in keys]
    if x <= xs[0]:
        return vs[0]
    if x >= xs[-1]:
        return vs[-1]
    n = len(xs)
    d = [(vs[i + 1] - vs[i]) / (xs[i + 1] - xs[i]) for i in range(n - 1)]
    m = [d[0]] + [0.0 if d[i - 1] * d[i] <= 0 else
                  3 * (xs[i + 1] - xs[i - 1]) / ((2 * xs[i + 1] - xs[i] - xs[i - 1]) / d[i - 1] +
                                                  (xs[i + 1] + xs[i] - 2 * xs[i - 1]) / d[i]) for i in range(1, n - 1)] + [d[-1]]
    m[0] = m[-1] = 0.0
    i = max(j for j in range(n - 1) if xs[j] <= x)
    w = xs[i + 1] - xs[i]
    u = (x - xs[i]) / w
    return ((2 * u ** 3 - 3 * u ** 2 + 1) * vs[i] + (u ** 3 - 2 * u ** 2 + u) * w * m[i]
            + (-2 * u ** 3 + 3 * u ** 2) * vs[i + 1] + (u ** 3 - u ** 2) * w * m[i + 1])


def ease_out(units, t0, t1, t):
    """A knock-back: fast from t0, easing to a stop at t1, then still."""
    if t <= t0:
        return 0.0
    u = min(1.0, (t - t0) / max(1, t1 - t0))
    return units * (1.0 - (1.0 - u) ** 2.2)


class Body:
    """The build's battle stance and what the fall needs of it."""

    def __init__(self, d, rig):
        self.base = Rig(d, slot=0x21, tick=0)
        self.rig = rig
        b = self.base
        self.verts = mesh_of(b)
        self.scale = stance_scale(b)
        w = self.world(b)
        low = float(w[:, 1].max())   # y down: the stance's lowest point is the floor ...
        self.top = float(w[:, 1].min())
        self.H = low - self.top
        self.hover = low < -20.0      # ... unless it hovers (Candlemon, DemiDevimon): then the ground, y 0
        # a stance standing in the ground (Gazimon's front feet 21 under y 0, Seraphimon's 11): lying, he rests on it
        self.floor = 0.0 if self.hover else min(low, 0.0)
        self.legs = [tuple(x) for x in rig.get("legs", ())]
        self.leg_set = {x for a, _, _ in self.legs for x in b.subtree(a)}
        self.foot_set = {x for _, _, c in self.legs for x in b.subtree(c)}
        self.set_slot(None)
        self.hips = b.T[rig["pelvis"]].copy() if "pelvis" in rig else np.mean([b.T[a] for a, _, _ in self.legs], 0)
        self.feet0 = [b.T[c].copy() for _, _, c in self.legs]
        self.leg_len = np.mean([np.linalg.norm(b.T[bb] - b.T[a]) + np.linalg.norm(b.T[c] - b.T[bb])
                                for a, bb, c in self.legs]) if self.legs else self.H * 0.3
        self.roots = [x for x in range(1, b.n) if b.skel[x][1] == 0]

    def set_slot(self, slot):
        """Soft parts for this slot: rig "soft" plus "soft_back" (0x29, e.g. the head held up off the floor on the
        belly) / "soft_front" (0x28); the support is the rest outside the legs."""
        b, rig = self.base, self.rig
        extra = rig.get("soft_front", ()) if slot == 0x28 else rig.get("soft_back", ()) if slot == 0x29 else ()
        self.soft = list(rig.get("soft", ())) + list(extra)
        if slot is not None:   # feet not standing flat (in the air; on the belly toes back): lifted out about the ankles
            self.soft += [c for _, _, c in self.legs]
        self.soft_set = {x for s in self.soft for x in b.subtree(s)}
        self.support = [x for x in range(1, b.n) if x not in self.leg_set and x not in self.soft_set]

    def under(self, r, bones):
        """How far any of these bones goes under the floor, each measured against the floor or its own stance depth
        (whichever is lower: a foot standing in the ground in the stance may stand there again)."""
        if not hasattr(self, "_own"):
            self._own = {x: self.low(self.base, {x}) for x in range(1, self.base.n) if self.verts[x] is not None}
        return max([self.low(r, {x}) - max(self.floor, self._own[x]) for x in bones if x in self._own] or [-1e9])

    def stance_low(self, b):
        """How deep bone b's subtree goes in the stance (y down): parts that rest on the floor there may again."""
        sub = set(self.base.subtree(b))
        return self.low(self.base, sub) if any(self.verts[x] is not None for x in sub) else -1e9

    def world(self, r, bones=None):
        return np.concatenate([v @ r.R[b].T + r.T[b] for b, v in enumerate(self.verts)
                               if v is not None and (bones is None or b in bones)])

    def low(self, r, bones):
        pts = [v @ r.R[b].T + r.T[b] for b, v in enumerate(self.verts) if v is not None and b in bones]
        return max(float(p[:, 1].max()) for p in pts) if pts else -1e9


def rigid(r, body, Q, P):
    """Every bone turned by Q about the stance pelvis and the pelvis put at P."""
    h = body.hips
    for x in range(1, r.n):
        r.R[x] = Q @ r.R[x]
        r.T[x] = Q @ (r.T[x] - h) + P


def turn_sub(r, b, Q, about=None):
    o = r.T[b].copy() if about is None else np.asarray(about, float)
    for x in r.subtree(b):
        r.R[x] = Q @ r.R[x]
        r.T[x] = Q @ (r.T[x] - o) + o


def lift_out(r, body, b, axis, floor, signs=(1.0, -1.0), max_deg=170.0, step=3.0):
    """The smallest turn of bone b's subtree about its own joint (about `axis`, the signs tried in order) that brings
    it above the floor (or no deeper than it stands in the stance: claws and flippers resting on it): (degrees,
    sign); (0, None) when it is clear."""
    sub = set(r.subtree(b))
    floor = max(floor, body.stance_low(b))
    if body.low(r, sub) <= floor + 0.5:
        return 0.0, None
    for s in signs:
        for deg in np.arange(step, max_deg + step, step):
            q = r.copy()
            turn_sub(q, b, axis_rot(axis, s * deg))
            if body.low(q, sub) <= floor + 0.5:
                return s * deg, s
    return signs[0] * max_deg, signs[0]


# ---------------------------------------------------------------- the fall

def fall(body, spec, slot, L):
    """Per tick (Rig, root z) of a fall: 0x28 onto the back, 0x29 onto the belly."""
    b, rig = body.base, body.rig
    back = slot == 0x28
    body.set_slot(slot)
    # agent U ("clear"): parts kept this many units above the floor (not planted feet): the encoder's error at the
    # file's tol would otherwise put them under it
    if not hasattr(body, "floor0"):
        body.floor0 = body.floor
    body.floor = body.floor0 - spec.get("clear", 0.0)
    # "pitch": onto the back / belly (bipeds, fliers); "roll": onto the side (four-legged bodies: their back is out
    # of reach without a flip over); "flop": the legs give way and the belly drops to the floor (four-legged, 0x29)
    mode = rig.get("mode", {}).get(slot, "pitch")
    side = rig.get("roll_side", 1.0)

    def Qof(a):
        return axis_rot(Z, side * a) if mode == "roll" else axis_rot(X, sgn * a)
    sgn = -1.0 if back else 1.0   # topple about X: - tips the top back (+z), + forward
    H, floor = body.H, body.floor
    # timing (ticks): impact peak, landing, get-up start, sitting / kneeling, crouch, stance
    tl = spec.get("land", 8)
    t_st = L - spec.get("hold", 3)              # the stance from here on
    t_cr = t_st - spec.get("rise", 5)           # crouched over the planted feet
    t_sit = t_cr - spec.get("sit", 5)           # sitting up / pushed up
    t_up = t_sit - spec.get("roll", 5)          # leaves the lying pose
    if t_up < tl + 3:
        raise SystemExit(f"slot {slot:#04x}: {L} ticks are too few for this timing")
    # pelvis height: the stance, off the floor (clamped to rest on it), crouch, stance; lift: knocked up
    hy0 = body.hips[1]
    # crouched: the hips lowered toward the ankles, no closer than the legs can fold (two-bone reach)
    ank_y = float(np.mean([f[1] for f in body.feet0])) if body.legs else floor
    d0 = ank_y - hy0
    dmin = max([abs(np.linalg.norm(b.T[kb] - b.T[a]) - np.linalg.norm(b.T[c] - b.T[kb])) * 1.25 + 4.0
                for a, kb, c in body.legs] or [0.0])
    crouch_y = ank_y - (dmin + spec.get("crouch", 0.45) * max(0.0, d0 - dmin))
    key_y = [(0, hy0), (2, hy0), (tl - 2, floor + 60), (t_sit, floor + 60), (t_cr, crouch_y), (t_st, hy0)]
    lift_h = spec.get("hop", 0.16) * H
    lift = [(0, 0), (1, 0.45 * lift_h), (3, lift_h), (5, 0.8 * lift_h), (tl, 0), (tl + 1, 0.05 * H), (tl + 2, 0)]
    # pelvis forward / back in the root's frame: lying behind the stance's feet (back: they are planted in front
    # of the seat, knees up) or ahead of them (belly: the legs stretched back to them)
    fz = float(np.mean([f[2] for f in body.feet0])) if body.legs else body.hips[2]
    lie_z = fz + (spec.get("seat", 0.75) * body.leg_len if back else -spec.get("reach", 0.9) * body.leg_len)
    # kneeling up off the belly the pelvis stays ahead of the feet (passing low over them, the legs could not fold:
    # the thighs swung 150 degrees in a tick)
    kneel_z = fz - spec.get("kneel_ahead", 0.35) * body.leg_len

    def express(r, f, p, s):
        """The impact (f), resting (s) and pushing (p) turns of arms, head and tail, in the stance's frame."""
        for chain in rig.get("arms", ()):
            # flung forward and up (front hit: thrown back) or back (back hit); pushing behind / in front in the get-up
            fl = rig.get("arm_fling", 70.0) * f * (-1.0 if back else 1.0)
            ps = rig.get("arm_push", 35.0) * p if back else -rig.get("arm_push_f", 75.0) * p   # belly: at the floor
            rs = rig.get("arm_rest", 25.0) * s * (1.0 if back else 1.0)
            turn_sub(r, chain[0], axis_rot(X, fl + ps + rs))
            if back:   # resting on the back: the arms out to the sides on the floor
                side = 1.0 if b.T[chain[0]][0] >= body.hips[0] else -1.0
                turn_sub(r, chain[0], axis_rot(Z, -side * rig.get("arm_out", 35.0) * s))
            for e in chain[1:2]:   # the elbow bends with the fling
                turn_sub(r, e, axis_rot(X, -0.4 * abs(fl)))
        if rig.get("head"):
            hd = rig.get("head_whip", 22.0) * f * (1.0 if back else -1.0)                 + rig.get("head_rest", 12.0) * s * (1.0 if back else -1.0)
            for h in rig["head"]:
                turn_sub(r, h, axis_rot(X, hd / len(rig["head"])))
        for tb in rig.get("tail", ()):
            turn_sub(r, tb, axis_rot(X, rig.get("tail_whip", 20.0) * f * (1.0 if back else -1.0)
                                     + rig.get("tail_rest", 0.0) * s * (1.0 if back else -1.0)))
            if back and rig.get("tail_side"):   # on the back the tail lies out to one side along the floor
                turn_sub(r, tb, axis_rot(Y, rig["tail_side"] * s))

    def rest_y_of(r_expressed, Q, hz):
        tmp = r_expressed.copy()
        rigid(tmp, body, Q, np.array([body.hips[0], 0.0, hz]))
        return floor - body.low(tmp, set(body.support))   # pelvis y (y down) that puts the trunk on the floor

    # the lying angle: the one that brings the pelvis lowest (flat on the back / belly), near 90 degrees
    lie = spec.get("lie")
    if lie is None:
        rx = b.copy()
        express(rx, 0.0, 0.0, 1.0)
        sup = set(body.support)

        def lowness(a):   # the support's centroid height when lying at angle a, plus a little for leaving 90
            Q_ = Qof(a)
            tmp = rx.copy()
            rigid(tmp, body, Q_, np.array([body.hips[0], rest_y_of(rx, Q_, lie_z), lie_z]))
            return floor - float(body.world(tmp, sup)[:, 1].mean()) + 0.002 * H * abs(a - 90)
        lie = min(range(70, 120, 2), key=lowness) if mode == "pitch" else rig.get("roll_deg", 110.0) if mode == "roll" else 12.0
    body.lie = getattr(body, "lie", {})
    body.lie[slot] = lie
    theta = [(0, 0), (2, 18), (4, 40), (tl - 1, lie - 4), (tl, lie), (tl + 2, lie - 6), (tl + 4, lie),
             (t_up, lie), (t_sit, spec.get("sit_deg", 42.0) if back else spec.get("kneel_deg", 50.0)),
             (t_cr, -spec.get("lean", 14.0) if back else spec.get("lean_f", 18.0)), (t_st, 0)]
    pz = [(0, body.hips[2]), (2, body.hips[2] + (0.06 if back else -0.06) * H), (tl, lie_z), (t_up, lie_z),
          (t_sit, lie_z if back else kneel_z), (t_cr, fz + spec.get("over", 0.15) * body.leg_len), (t_st, body.hips[2])]
    if mode != "pitch":   # rolled onto the side / dropped on the belly where it stands; rolled back / risen
        theta = [(0, 0), (2, 0.3 * lie), (4, 0.6 * lie), (tl - 1, lie - 4), (tl, lie), (tl + 2, lie - 5),
                 (tl + 4, lie), (t_up, lie), (t_sit, 0.45 * lie), (t_cr, 0), (t_st, 0)]
        pz = [(0, body.hips[2]), (t_st, body.hips[2])]
    # limb weights: fling on the impact, resting after the landing, push in the get-up
    fling = [(0, 0), (2, 0.8), (4, 1.0), (tl, 0.5), (tl + 3, 0.0)]
    push = [(t_up, 0), (t_sit, 1.0), (t_cr, 0.6), (t_st, 0)]
    rest = [(tl - 2, 0), (tl + 2, 1.0), (t_up, 1.0), (t_sit, 0.3), (t_cr, 0.0)]
    # legs: thrown off the floor on the impact (FK swing), planted from the landing on
    planted = [(0, 1.0), (3, 0.0), (tl, 0.0), (tl + 4, 1.0)] if mode == "pitch" else         [(0, 1.0), (3, 0.0), (t_sit, 0.0), (t_cr, 1.0)] if mode == "roll" else [(0, 1.0), (2, 0.0), (tl - 2, 1.0)]
    swing = [(0, 0), (2, 0.6), (4, 1.0), (tl, 1.0), (tl + 4, 0.0)]
    flat_b = [(0, 1.0), (1, 0.0), (t_sit, 0.0), (t_cr, 1.0)]   # belly: feet flat again over the get-up
    # knock-back: 0.6 x the height, no more than the template's own (MetalGreymon's 0x28 ends 100 from its spot)
    knock = min(spec.get("knock", 0.6) * H, spec.get("knock_cap", 1e9)) * (1.0 if back else -1.0)

    out, topple = [], []
    prev_knee, prev_leg = {}, {}
    for t in range(L):
        th = pchip(theta, t)
        Q = Qof(th)
        topple.append(Q)
        r = b.copy()
        f, p, s = pchip(fling, t), pchip(push, t), pchip(rest, t)
        express(r, f, p, s)
        # the whole body: toppled, pelvis at its place, resting on the floor (never under it) or lifted
        hz = pchip(pz, t)
        py = min(pchip(key_y, t), rest_y_of(r, Q, hz)) - pchip(lift, t)
        rigid(r, body, Q, np.array([body.hips[0], py, hz]))
        # legs: FK swing off the floor, IK to the planted targets
        w_pl = pchip(planted, t)
        sw = pchip(swing, t)
        # agent U ("lift_first"): the trunk / the pushing hands put on the floor BEFORE the legs are solved, so
        # the planted feet are not carried up with the body (the push lifted them 60-100 units in the air)
        lift_first = spec.get("lift_first", False)
        if lift_first:
            u0 = body.under(r, set(body.support))
            if not back and p > 0 and spec.get("push_lift", 1.0) > 0:
                arms = {x for chain in rig.get("arms", ()) for x in r.subtree(chain[0])}
                if arms:
                    u0 = max(u0, min(spec.get("push_cap", 1e9),
                                     (body.low(r, arms) - floor) * min(1.0, 1.6 * p) * spec.get("push_lift", 1.0)))
            # agent U ("fold_lift"): a planted leg cannot fold closer than its two-bone reach allows: the pelvis is
            # raised instead (the foot target used to be pushed off its spot, the knee splaying 150 degrees a tick)
            if spec.get("fold_lift") and w_pl > 0.0:
                for i, (a, kb, c) in enumerate(body.legs):
                    l1_, l2_ = np.linalg.norm(b.T[kb] - b.T[a]), np.linalg.norm(b.T[c] - b.T[kb])
                    dmin_ = abs(l1_ - l2_) + 0.35 * min(l1_, l2_)
                    need = dmin_ + spec.get("fold_margin", 0.2) * (l1_ + l2_ - dmin_)
                    hip = r.T[a] - np.array([0.0, u0 if u0 > 0.5 else 0.0, 0.0])
                    tg = body.feet0[i]
                    hd = float(np.hypot(hip[0] - tg[0], hip[2] - tg[2]))
                    dy = math.sqrt(max(0.0, need * need - hd * hd))
                    u0 = max(u0, (hip[1] - (tg[1] - dy)) * min(1.0, w_pl) + (u0 if u0 > 0.5 else 0.0))
            if u0 > 0.5:
                r.translate((0.0, -u0, 0.0))

        def solve_legs():
            for i, (a, kb, c) in enumerate(body.legs):
                fk = r.copy()
                # thrown: hips flexed (feet forward-up, back fall) or extended (feet back-up, belly fall), knees bent
                ls, kn = (50.0, 40.0) if mode == "pitch" else (12.0, 12.0)   # rolled / flopped: a small scramble
                turn_sub(fk, a, axis_rot(Q @ X, sgn * rig.get("leg_swing", ls) * sw))
                turn_sub(fk, kb, axis_rot(Q @ X, rig.get("knee_bend", kn) * sw))
                target_fk = fk.T[c]
                target_pl = body.feet0[i].copy()
                tgt = (1 - w_pl) * target_fk + w_pl * target_pl
                # never closer to the hip than the leg can fold (a two-bone chain with the target at its root swings)
                l1_, l2_ = np.linalg.norm(b.T[kb] - b.T[a]), np.linalg.norm(b.T[c] - b.T[kb])
                dmin_ = abs(l1_ - l2_) + 0.35 * min(l1_, l2_)
                dv = tgt - r.T[a]
                if np.linalg.norm(dv) < dmin_:
                    dv = dv / (np.linalg.norm(dv) or 1.0) if np.linalg.norm(dv) > 1e-6 else Q @ Y
                    tgt = r.T[a] + dv * dmin_
                pole = Q @ (b.T[kb] - (b.T[a] + b.T[c]) / 2)
                if mode != "pitch":
                    pass
                elif back:   # on the back the knees point up
                    pole = (1 - s) * pole + s * np.array([0.0, -1.0, -0.3])
                elif spec.get("belly_pole") != "stance":   # on the belly the knees point down-forward (agent U:
                    # "stance" keeps the stance's own knee side, toppled: Kiwimon's legs bend backward)
                    pole = (1 - s) * pole + s * np.array([0.0, 1.0, -0.3])
                # the knee keeps to the side it was on the tick before (a pole passing the leg's line flipped it 150-174
                # degrees in one tick: agent T's checker), turning toward the designed side over a few ticks
                ax_ = tgt - r.T[a]
                ax_ = ax_ / (np.linalg.norm(ax_) or 1.0)
                flat_ = lambda v: v - np.dot(v, ax_) * ax_  # noqa: E731
                pd = flat_(np.asarray(pole, float))
                pd = pd / (np.linalg.norm(pd) or 1.0)
                if i in prev_knee:
                    pp = flat_(prev_knee[i])
                    if np.linalg.norm(pp) > 1e-6:
                        pp = pp / np.linalg.norm(pp)
                        pd = pp + 0.35 * pd
                # start from the leg as it was on the tick before (moved to the hip): the IK's aims stay small turns
                # (from the stance a leg thrown up asks for ~180 degrees, whose axis is arbitrary: the twist flipped)
                w_st = min(1.0, max(0.0, (t - t_cr) / max(1, t_st - t_cr)))   # rising into the stance: its own twist
                if spec.get("twist_early"):   # agent U: the stance-started twist from soon after the landing on (the
                    # carried twist had gathered ~200 degrees, unwound in the 5-tick rise: 50-60 degrees a tick)
                    w_st = pchip([(tl + spec.get("tw0", 3), 0.0), (tl + spec.get("tw1", 11), 1.0)], t)
                fresh = r.copy() if w_st > 0 else None
                if i in prev_leg:
                    for x, (Rx, dx) in prev_leg[i].items():
                        r.R[x] = Rx.copy()
                        r.T[x] = r.T[a] + dx
                r.ik(a, kb, c, tgt, pd)
                if fresh is not None:   # the same joints solved from the stance's leg: only the twist differs, eased in
                    fresh.ik(a, kb, c, tgt, pd)
                    for x in r.subtree(a):
                        r.R[x] = slerp_rot(orthonormal(r.R[x]), orthonormal(fresh.R[x]), w_st)
                        r.T[x] = (1 - w_st) * r.T[x] + w_st * fresh.T[x]
                prev_knee[i] = r.T[kb] - (r.T[a] + r.T[c]) / 2
                # the foot: carried with the leg in the air (and on the belly, toes back), flat on the floor when planted
                cur = r.R[c].copy()
                m = slerp_rot(cur, b.R[c], w_pl if back or mode != "pitch" else pchip(flat_b, t))
                r.rotate(c, m @ cur.T)
        solve_legs()
        if lift_first:   # knees (or feet in the air) under the floor: the body up, the feet re-planted
            for _ in range(3):
                u1 = body.under(r, (body.leg_set - body.foot_set)
                                | (body.foot_set if mode != "pitch" and w_pl < 0.99 else set()))
                if u1 <= 0.5:
                    break
                r.translate((0.0, -u1, 0.0))
                solve_legs()
        for i, (a, _, _) in enumerate(body.legs):   # this tick's legs, for the next tick's IK
            prev_leg[i] = {x: (orthonormal(r.R[x]), r.T[x] - r.T[a]) for x in r.subtree(a)}
        # safety: nothing of the support or legs under the floor (planted feet excepted: they stand on it; on the
        # belly the feet are lifted out afterwards)
        under = body.under(r, set(body.support) | (body.leg_set - body.foot_set)
                           | (body.foot_set if mode != "pitch" and w_pl < 0.99 else set()))
        if not back and p > 0:   # pushing up off the belly: the hands on the floor carry the chest (by the push)
            arms = {x for chain in rig.get("arms", ()) for x in r.subtree(chain[0])}
            if arms:
                under = max(under, (body.low(r, arms) - floor) * min(1.0, 1.6 * p))
        if under > 0.5 and not lift_first:
            r.translate((0.0, -under, 0.0))
        if spec.get("stop_slope"):   # agent U: still landing with a little speed left (at least stop_slope units a
            # tick: more than the encoder's loc tolerance), so its linear segments cannot creep on past the landing
            a_ = min(1.0, spec["stop_slope"] * tl / max(1.0, abs(knock)))
            u_ = min(1.0, t / tl)
            out.append((r, knock * ((1 - a_) * (1 - (1 - u_) ** 2.2) + a_ * u_)))
        else:
            out.append((r, ease_out(knock, 0, tl, t)))
    # agent U: no bone turning more than ~40 degrees in a tick, no one-tick vertex spike (smoothing where needed)
    pinned = {0} | set(range(t_st, L))
    if spec.get("despike"):
        out = despike(body, out, pinned, lim=spec.get("lim", 36.0))
    # soft parts: lifted out of the floor about their joints, smoothed so they never pop
    feet = {c for _, _, c in body.legs}
    hold = t_st   # from here on the stance exactly
    for s_ in body.soft:
        # every soft part follows one smooth path of turns about one axis (its own pitch or z, or the body's long
        # axis; either way round): per tick the depth under the floor of each angle on a grid, then the path that
        # keeps it out of the floor with the least turning and no more than MAX_STEP a tick (dynamic programming),
        # 0 on the first tick and in the stance hold; feet only while not standing flat
        live = [0 < t < hold and not (s_ in feet and pchip(planted if back or mode != "pitch" else flat_b, t) > 0.99)
                for t in range(L)]
        if not any(live):
            continue
        thr = max(floor, body.stance_low(s_)) + 0.5
        sub = sorted(set(body.base.subtree(s_)))
        best = None
        for ax in ("x", "z", "y"):
            pen = np.zeros((L, len(GRID)))
            for t, (r, _) in enumerate(out):
                if not live[t]:
                    continue
                u = axis_of(r, s_, ax, topple[t])
                u = u / np.linalg.norm(u)
                o = r.T[s_]
                V = np.concatenate([body.verts[x] @ r.R[x].T + r.T[x] for x in sub if body.verts[x] is not None]) - o
                cw = np.cross(u, V)[:, 1]
                uw = V @ u
                c, sn = np.cos(np.radians(GRID)), np.sin(np.radians(GRID))
                y = V[:, 1:2] * c + cw[:, None] * sn + u[1] * uw[:, None] * (1 - c) + o[1]
                pen[t] = np.maximum(0.0, y.max(0) - thr)
            path, cost = smooth_path(pen, live)
            if best is None or cost < best[0]:
                best = (cost, ax, path)
        _, ax, path = best
        for t, (r, _) in enumerate(out):
            if live[t] and abs(path[t]) > 0.1:
                turn_sub(r, s_, axis_rot(axis_of(r, s_, ax, topple[t]), path[t]))
    if spec.get("despike"):   # the soft parts' lifts and the smoothing, again, until both hold
        for _ in range(spec.get("rounds", 2)):
            out = despike(body, out, pinned, lim=spec.get("lim2", 38.0))
            out = repair_floor(body, out, pinned, body.legs)
        out = despike(body, out, pinned, lim=spec.get("lim2", 38.0))
    if spec.get("knock_air"):
        out = knock_air(body, out, knock, tl, spec)
    return out


def knock_air(body, out, knock, tl, spec):
    """Agent Y (2026-11-20): the knock-back moves the root only on ticks where nothing touches the floor (the lowest
    point more than spec["air_gap"] above it), in the ease-out's proportions, no faster than spec["air_speed"] x the
    height a tick, so no foot or side slides along the floor while it travels (a roll or flop has paws on the floor
    through most of its topple, and the root used to run on regardless). The distance is the knock-back or what the
    airborne ticks carry at that speed, whichever is less; still from the last airborne tick on."""
    gap = spec.get("air_gap", 3.0)
    lows = [body.floor - body.low(r, set(range(1, r.n))) for r, _ in out]   # height of the lowest point (y down)
    air = [0 < t <= tl and lows[t] > gap for t in range(len(out))]
    # the move from tick t-1 into an airborne tick t (taking off or flying: nothing on the floor at t)
    inc = [(ease_out(1.0, 0, tl, t) - ease_out(1.0, 0, tl, t - 1)) if air[t] else 0.0 for t in range(len(out))]
    tot = sum(inc)
    if tot <= 0:
        return [(r, 0.0) for r, _ in out]
    cap = spec.get("air_speed", 0.12) * body.H
    dist = min(abs(knock), cap * sum(air) * 0.75)
    step = [dist * x / tot for x in inc]
    over = max(step) / cap if max(step) > cap else 1.0
    step = [s / over for s in step]   # (only when the ease-out's first airborne tick asks for more than the cap)
    z, res = 0.0, []
    sgn_ = 1.0 if knock >= 0 else -1.0
    for t, (r, _) in enumerate(out):
        z += step[t]
        res.append((r, sgn_ * z))
    print(f"   knock_air: airborne ticks {[t for t in range(len(out)) if air[t]]}, root {sgn_ * z:+.0f} "
          f"(knock-back {knock:+.0f}), lowest point per tick {[round(x) for x in lows[:tl + 3]]}")
    return res


GRID = np.arange(-150.0, 151.0, 5.0)
MAX_STEP = 35.0   # degrees a soft part may turn from one tick to the next


def smooth_path(pen, live):
    """Per tick one angle of GRID: the least (depth under the floor x 1000 + |angle| x 0.1 + turn x 0.2) path, the
    turn between ticks at most MAX_STEP, 0 where the part is not live. (path, cost)."""
    L, n = pen.shape
    zero = int(np.argmin(np.abs(GRID)))
    unit = 1000.0 * pen + 0.1 * np.abs(GRID)[None, :]
    D = np.abs(GRID[:, None] - GRID[None, :])
    trans = np.where(D <= MAX_STEP + 1e-6, 0.2 * D, np.inf)
    cost = np.full(n, np.inf)
    cost[zero] = 0.0
    back = np.zeros((L, n), int)
    for t in range(1, L):
        tot = cost[:, None] + trans
        back[t] = np.argmin(tot, 0)
        cost = tot[back[t], np.arange(n)] + (unit[t] if live[t] else np.where(np.arange(n) == zero, 0.0, np.inf))
    k = zero if not live[-1] else int(np.argmin(cost))
    total = float(cost[k])
    path = [0.0] * L
    for t in range(L - 1, 0, -1):
        path[t] = float(GRID[k])
        k = back[t][k]
    return path, total


def axis_of(r, b, ax, Q):
    """A lift axis: the bone's own x (pitch) or z, or the body's long axis (y: swings a part out to the side)."""
    return r.R[b] @ X if ax == "x" else r.R[b] @ Z if ax == "z" else Q @ Y


def orthonormal(R_):
    """The nearest rotation (carried from tick to tick, a matrix drifts)."""
    U, _, Vt = np.linalg.svd(R_)
    return U @ Vt


def slerp_rot(A_, B_, k):
    """Rotation matrices A -> B by k (shortest way)."""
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


# ---------------------------------------------------------------- no pops (agent U, 2026-11-19)
# After T's rebuild the checker found limbs whipping 100-174 degrees in one tick and one-tick vertex spikes in
# some falls. Slots whose spec says "despike": the sequence is taken to local turns (quaternions) and the root
# parts' offsets, and smoothed (1-2-1, Jacobi) only where a bone turns more than `lim` degrees in a tick or a tick
# is a vertex spike (species_anim_check's test, a little stricter), never on the pinned ticks (the first, and
# the stance hold); then the floor is re-cleared (legs by IK, the rest by a smoothed lift of the whole body).

def m2q(R):
    U, _, Vt = np.linalg.svd(R)
    R = U @ Vt
    t = np.trace(R)
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = [0.25 * s, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s]
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        q = [(R[2, 1] - R[1, 2]) / s, 0.25 * s, (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s]
    elif R[1, 1] > R[2, 2]:
        s = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        q = [(R[0, 2] - R[2, 0]) / s, (R[0, 1] + R[1, 0]) / s, 0.25 * s, (R[1, 2] + R[2, 1]) / s]
    else:
        s = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        q = [(R[1, 0] - R[0, 1]) / s, (R[0, 2] + R[2, 0]) / s, (R[1, 2] + R[2, 1]) / s, 0.25 * s]
    q = np.array(q)
    return q / np.linalg.norm(q)


def q2m(q):
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def qang(a, b):
    return math.degrees(2 * math.acos(min(1.0, abs(float(np.dot(a, b))))))


def order_of(skel):
    order, placed = [], {-1}
    while len(order) < len(skel):
        for b, (_, p) in enumerate(skel):
            if b not in order and p in placed:
                order.append(b)
                placed.add(b)
    return order


class Local:
    """The sequence as local quaternions / offsets per tick per bone (1..n-1)."""

    def __init__(self, seq):
        r0 = seq[0][0]
        self.n, self.skel = r0.n, r0.skel
        self.order = order_of(self.skel)
        self.q = np.zeros((len(seq), self.n, 4))
        self.p = np.zeros((len(seq), self.n, 3))
        for t, (r, _) in enumerate(seq):
            for b in range(1, self.n):
                par = self.skel[b][1]
                Rp, Tp = (np.eye(3), np.zeros(3)) if par <= 0 else (r.R[par], r.T[par])
                self.q[t, b] = m2q(Rp.T @ r.R[b])
                self.p[t, b] = Rp.T @ (r.T[b] - Tp)
        for t in range(1, len(seq)):   # one sign, tick to tick
            for b in range(1, self.n):
                if np.dot(self.q[t, b], self.q[t - 1, b]) < 0:
                    self.q[t, b] *= -1

    def rig(self, template, t):
        r = template.copy()
        R, T = [None] * self.n, [None] * self.n
        R[0], T[0] = template.R[0].copy(), template.T[0].copy()
        for b in self.order:
            if b == 0:
                continue
            par = self.skel[b][1]
            Rp, Tp = (np.eye(3), np.zeros(3)) if par <= 0 else (R[par], T[par])
            R[b] = Rp @ q2m(self.q[t, b])
            T[b] = Rp @ self.p[t, b] + Tp
        r.R, r.T = R, T
        return r

    def steps(self):
        L = len(self.q)
        st = np.zeros((L, self.n))
        for t in range(1, L):
            for b in range(1, self.n):
                st[t, b] = qang(self.q[t - 1, b], self.q[t, b])
        return st


def vert_steps(body, rigs):
    vs = [body.world(r) for r in rigs]
    h = vs[0][:, 1].max() - vs[0][:, 1].min()
    return np.r_[0.0, [np.linalg.norm(vs[t] - vs[t - 1], axis=1).max() / h for t in range(1, len(vs))]]


def spikes_of(steps, k=3.5, abs_=0.055):
    out = []
    for t in range(1, len(steps)):
        nbh = np.r_[steps[max(1, t - 3):t], steps[t + 1:t + 4]]
        ref = float(np.median(nbh)) if len(nbh) else 0.0
        if steps[t] > abs_ and steps[t] > k * max(ref, 0.004):
            out.append(t)
    return out


def smooth_ticks(loc, ticks, bones, pinned, trans_bones=()):
    """One Jacobi pass of (1, 2, 1) / 4 smoothing at the given ticks for the given bones."""
    L = len(loc.q)
    q2, p2 = loc.q.copy(), loc.p.copy()
    for t in ticks:
        if t in pinned or t <= 0 or t >= L - 1:
            continue
        for b in bones:
            a, c = loc.q[t - 1, b], loc.q[t + 1, b]
            m = loc.q[t, b]
            a = a if np.dot(a, m) >= 0 else -a
            c = c if np.dot(c, m) >= 0 else -c
            v = a + 2 * m + c
            q2[t, b] = v / np.linalg.norm(v)
        for b in trans_bones:
            p2[t, b] = (loc.p[t - 1, b] + 2 * loc.p[t, b] + loc.p[t + 1, b]) / 4
    loc.q, loc.p = q2, p2


def despike(body, seq, pinned, lim=36.0, spike_k=3.5, iters=600, log=print, keep=None):  # noqa: C901
    """seq: [(Rig, root z)] -> the same with no local turn over `lim` a tick and no vertex spike."""
    loc = Local(seq)
    L, n = len(seq), loc.n
    roots = [b for b in range(1, n) if loc.skel[b][1] <= 0]
    keep = set(keep or ())
    it = 0
    widen = {}
    while it < iters:
        it += 1
        st = loc.steps()
        bad = [(t, b) for t in range(1, L) for b in range(1, n) if st[t, b] > lim and b not in keep]
        rigs = [loc.rig(seq[0][0], t) for t in range(L)] if it % 4 == 1 or not bad else None
        sp = spikes_of(vert_steps(body, rigs), spike_k) if rigs is not None else []
        if not bad and not sp:
            break
        for t, b in bad:
            w = widen.get((t, b), 0)
            widen[(t, b)] = w + 1
            ww = 1 + w // 25
            smooth_ticks(loc, range(t - ww, t + ww), [b], pinned)
        for t in sp:
            w = widen.get((t, -1), 0)
            widen[(t, -1)] = w + 1
            ww = 2 + w // 6
            smooth_ticks(loc, range(t - ww, t + ww), [b for b in range(1, n) if b not in keep], pinned, roots)
    st = loc.steps()
    rigs = [loc.rig(seq[0][0], t) for t in range(L)]
    sp = spikes_of(vert_steps(body, rigs), spike_k)
    log(f"   despike: {it} passes, max local step {st.max():.1f} (t{np.unravel_index(st.argmax(), st.shape)}), "
        f"vertex spikes {sp}")
    return [(r, z) for r, (_, z) in zip(rigs, seq)]


def repair_floor(body, seq, pinned, legs, tol=0.5, log=print):
    """Parts under the floor again after smoothing: a leg whose part is under gets its ankle raised by that much
    (two-bone IK, the knee on its current side, the foot keeping its turn); whatever is still under lifts the whole
    body by a smoothed amount."""
    L = len(seq)
    out = [(r.copy(), z) for r, z in seq]
    all_b = set(range(1, out[0][0].n))
    for t in range(L):
        if t in pinned:
            continue
        r = out[t][0]
        for a, kb, c in legs:
            sub = set(r.subtree(a))
            for _ in range(4):
                d = body.under(r, sub)
                if d <= tol:
                    break
                Rf = r.R[c].copy()
                tgt = r.T[c] - np.array([0.0, d + 0.3, 0.0])
                pole = r.T[kb] - (r.T[a] + r.T[c]) / 2
                r.ik(a, kb, c, tgt, pole)
                r.rotate(c, Rf @ r.R[c].T)
    U = np.array([max(0.0, body.under(r, all_b) - tol) if t not in pinned else 0.0 for t, (r, _) in enumerate(out)])
    if U.max() > 0:
        D = np.array([U[max(0, t - 1):t + 2].max() for t in range(L)])
        S_ = D.copy()
        for t in range(1, L - 1):
            S_[t] = max(D[t], (D[t - 1] + 2 * D[t] + D[t + 1]) / 4)
        for t in range(L):
            if S_[t] > 0 and t not in pinned:
                out[t][0].translate((0.0, -(S_[t] + 0.2), 0.0))
        log(f"   repair: body lifted up to {S_.max():.1f} (ticks {[t for t in range(L) if S_[t] > 0]})")
    return out


# ---------------------------------------------------------------- per species

RIGS = {
    # Veemon (Agumon's 41 / 41): belly 1, chest 13 (head 14 + jaw 21, arms 15-16-17 / 20-18-19), legs 2-5-6 / 7-8-9,
    # tail 10-11-12
    "VEEM": dict(legs=[(2, 5, 6), (7, 8, 9)], arms=[(15, 16, 17), (20, 18, 19)], head=[14], tail=[10], tail_side=65.0,
                 soft=[15, 20], soft_back=[14, 11]),
    # Flamedramon (Tyrannomon's 51 / 41): pelvis 1, legs 2-4-5-6 / 7-8-9-10 (thigh, knee, hock, foot), tail 11-12-13,
    # chest 14 (head 15 + jaw 20, arms 16-17 / 18-19)
    "FLAM": dict(legs=[(2, 4, 6), (7, 8, 10)], arms=[(16, 17), (18, 19)], head=[15], tail=[11], tail_side=60.0,
                 soft=[16, 18], soft_back=[15, 12]),
    # Apemon (Ogremon's 39 / 41): body 1 (head 16, arms 2-4-5 / 6-18-8), pelvis 9 (legs 11-17-12 / 13-14-15)
    "APEM": dict(legs=[(11, 17, 12), (13, 14, 15)], arms=[(2, 4, 5), (6, 18, 8)], head=[16],
                 soft=[2, 6]),
    # WarGreymon (MetalGreymon's 41 / 41): hips 2 (plates 18 / 24 / 19), chest 5 (head 22-21, wings 6 / 7, arms
    # 8-10 / 13-14), legs 15-16-23 / 20-25-17
    "WARG": dict(legs=[(15, 16, 23), (20, 25, 17)], arms=[(8, 10), (13, 14)], head=[22],
                 soft=[8, 13], soft_back=[22, 6, 7]),
    # Seraphimon (Angemon's 35 / 41): torso 2 (head 3, arms 4-5-7 / 8-10-11, wings 12-16 / 17-21), front cloth
    # 22-23-24-25, legs 28-29-30 / 31-26-27
    "SERA": dict(legs=[(28, 29, 30), (31, 26, 27)], arms=[(4, 5, 7), (8, 10, 11)], head=[3],
                 soft=[4, 8, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22], soft_back=[3]),
    # Floramon (Palmon's 41 / 51): body 1 - upper 2 (head 21, arms 4-6-7 / 9-10-11), tail 20-13, legs 14-15-16 /
    # 17-18-19
    "FLOR": dict(legs=[(14, 15, 16), (17, 18, 19)], arms=[(4, 6, 7), (9, 10, 11)], head=[21], tail=[20],
                 tail_side=60.0, soft=[4, 9], soft_back=[21, 13]),
    # Diaboromon (SkullGreymon's 41 / 41; DIAX is the same build at 1.5x): pelvis 1, chest 3 (neck and head 24 with
    # its face 5, long arms 6-7-8-9 / 12-13-14-15 whose claws reach the floor: 24 is the whole hunched upper body,
    # support, not a head), legs 23-18-19 / 20-21-22
    "DIAB": dict(legs=[(23, 18, 19), (20, 21, 22)], arms=[(6, 7, 8), (12, 13, 14)], head=[5], head_whip=10.0,
                 soft=[6, 12]),
    # Mushroomon (Palmon's 41 / 51): body 17 (cap 18, arms 1-2-4 / 6-7-8), legs 9-10-11-12 / 13-14-15-16
    "MUSH": dict(legs=[(9, 11, 12), (13, 15, 16)], arms=[(1, 2, 4), (6, 7, 8)], head=[18], soft=[1, 6]),
    # Kiwimon (Kokatorimon's 35 / 35): body 11 (head and beak 14, jaw 12), rump feathers 13, legs 2-3-5(-6) / 7-8-9
    "KIWI": dict(legs=[(2, 3, 5), (7, 8, 9)], head=[14], tail=[13], soft=[], soft_back=[14]),
    # Candlemon (Biyomon's 53 / 35; hovers 91 over the ground): wax body 2 (flame 13, arms 4-5-6 / 7-8-9), body 12,
    # base 10-11
    "CAND": dict(pelvis=12, arms=[(4, 5, 6), (7, 8, 9)], head=[13], soft=[4, 7, 13]),
    # DemiDevimon (Patamon's 51 / 35; hovers 121 over the ground): body 1, legs 2-4-14 / 5-6-7 hanging, wings 10 /
    # 11 (and 8 / 9), ears 12 / 13
    "DEMI": dict(pelvis=1, soft=[2, 5, 8, 9, 10, 11, 12, 13], head=[]),
    # Keramon (Patamon's 51 / 35): base 1 - torso and head 2 (jaw 4, feelers 5-6-7 / 8-9-10), claws 11-... / 17-...
    # reaching forward, stalk 28-23 with its claw foot 26-27 (and 24-25)
    "KERA": dict(legs=[(28, 23, 26)], arms=[(11, 12, 13), (17, 18, 19)], head=[], soft=[5, 8, 11, 17, 24],
                 arm_push_f=20.0),
    # four-legged bodies: 0x28 rolls onto the side ("roll"; onto the back would take a flip over), 0x29 drops onto the
    # belly with the legs folding under ("flop"); legs planted at the stance's feet whenever they carry him.
    # Gazimon (Gabumon's 41 / 41): chest 24 (head 1, ears 4 / 5, fore legs 6-7-8 / 9-10-11), hips 12 (tail 13-14-15,
    # hind legs 16-17-18-19 / 20-21-22-23)
    "GAZI": dict(legs=[(6, 7, 8), (9, 10, 11), (16, 17, 19), (20, 21, 23)], head=[1], tail=[13], soft=[4, 5, 13],
                 mode={0x28: "roll", 0x29: "flop"}),
    # Gizamon (Betamon's 47; 0x29 stays the template's flinch): body 16, head 17, fore legs 12-13 / 14-15 (two
    # bones: hanging, soft), hind legs 2-3-4 / 6-8-9, tail 10-11
    "GIZA": dict(legs=[(2, 3, 4), (6, 8, 9)], head=[17], tail=[10], soft=[12, 14, 10], mode={0x28: "roll"},
                 roll_deg=135.0),   # squat, legs splayed: rolled on over the side, most of the way onto the back
    # Tapirmon (Elecmon's 25 / 41; Elecmon's 0x28 flip is not copied): rump 1, front body 12 (head 13: trunk 14, ears
    # 15 / 16; fore legs 17-18 / 19-20, two bones, soft), hind legs 2-3-4(-5-6) / 7-8-9(-10-11)
    "TAPI": dict(legs=[(2, 3, 4), (7, 8, 9)], head=[13], soft=[17, 19, 15, 16], mode={0x28: "roll", 0x29: "flop"}),
    # MetalGarurumon / SaberLeomon / Raidramon (Garurumon's 41; their 0x29 stays the shove recoil)
    "MGRU": dict(legs=[(6, 7, 8), (10, 11, 12), (16, 17, 18), (19, 20, 21)], head=[3], tail=[22], soft=[22],
                 mode={0x28: "roll"}),
    "SABR": dict(legs=[(5, 6, 7), (8, 9, 10), (15, 16, 18), (19, 20, 22)], head=[2], tail=[12], soft=[12],
                 mode={0x28: "roll"}),
    "RAID": dict(legs=[(17, 18, 20), (21, 22, 24), (2, 3, 6), (7, 8, 10)], head=[15], tail=[11], soft=[11],
                 mode={0x28: "roll"}),
    # Gomamon (Penguinmon's 41 / 55; a seal lying on his belly): rear body 1 (tail 2, rear flippers 3 / 5), front
    # body 6 (front flippers 7-8 / 9-10, head 13 with its hair 11 / 12): rolled onto the side / nose down, tail up
    "GOMA": dict(pelvis=6, arms=[(7, 8), (9, 10)], head=[13], tail=[2], soft=[3, 5, 2, 7, 9, 11, 12],
                 mode={0x28: "roll"}),
    # Dolphmon (Whamon's 41 / 47; floats, his root parts scaled 1.15): body 12 - rear 11 - tail 4-5-6, head 3, snout 9
    # (jaw 10), fins 7 / 8: rolled onto his side on the floor / dropped onto his belly
    "DOLP": dict(pelvis=12, head=[], tail=[4], soft=[4, 7, 8], mode={0x28: "roll", 0x29: "flop"}),
    # Magnadramon (Megadramon's 41 / 41; an upright serpent hovering 78 over the ground): body 2 - neck 3-5-31 (head),
    # arms 7-33-32 / 10-11-34, wings 12 / 13 / 28 / 29, lower body 15 (tail 18-19-20-21, small legs 22-23-24 /
    # 25-26-27)
    "MAGN": dict(pelvis=15, arms=[(7, 33, 32), (10, 11, 34)], head=[3], tail=[18],
                 soft=[7, 10, 12, 13, 28, 29, 18, 22, 25], soft_back=[3]),
    # Infermon (Kuwagamon's 45 / 43; six long limbs to the floor): body 32 (head 2-4-5, 33), limbs 6-..-10, 11-..-14,
    # 15-..-19, 20-..-23, 24-..-27, 28-..-31: rolled onto the side / the limbs give way and the body drops
    "INFE": dict(legs=[(6, 8, 10), (11, 13, 14), (15, 17, 19), (20, 22, 23), (24, 26, 27), (28, 30, 31)],
                 head=[2], soft=[33], mode={0x28: "roll", 0x29: "flop"}),
}
RIGS["DIAX"] = RIGS["DIAB"]
SPECS = {stem: {0x28: dict(), 0x29: dict()} for stem in RIGS}
for _st in ("GIZA", "MGRU", "SABR", "RAID"):
    del SPECS[_st][0x29]
# Elecmon's 25-tick front hit: down on tick 6, a short lie, up by tick 23
SPECS["TAPI"][0x28] = dict(land=6, roll=3, sit=4, rise=4, hold=2)
SPECS["GOMA"][0x29] = dict(lie=35.0)   # nose down onto the floor, tail up (he already lies on his belly)
NAMES = {0x28: "fall_front", 0x29: "fall_back"}
# encoder precision of the fall files ("tol", in place of the build's) for the PS1-budget builds a fall would push
# over 100,352 B (each fall is ~2-3.7 KB against the recoils' ~0.8-1.2 KB): 40 rot units (3.5 degrees) / 6 loc in a
# fast fall, so the builder need not coarsen every other slot of the species; the rest keep the build's own
TOL = {stem: {"rot": 40, "loc": 6} for stem in ("GAZI", "GIZA", "TAPI", "DEMI", "FLAM", "DOLP")}
TOL.update({"VEEM": {"rot": 56, "loc": 9}, "RAID": {"rot": 56, "loc": 9}, "SABR": {"rot": 48, "loc": 8}})   # tightest
# agent U (2026-11-19): the slots T's checker found popping after the rebuild (limbs 100-174 degrees in a tick, vertex
# spikes on the belly landing) are made with these on top of S's spec (fall() / despike() say what each does):
# lift_first (the trunk / hands on the floor before the legs are solved: the push had carried the planted feet 60-100
# up), fold_lift (the pelvis raised where a planted leg cannot fold so close), push_lift 0 (the hands no longer lift
# the body: they are lifted out of the floor as soft parts), twist_early (the stance-started leg twist from tl+3..tl+11:
# the carried twist had gathered ~200 degrees, unwound in the rise), despike (smoothing where a bone turns over 36-38
# degrees a tick or a tick spikes; floor re-cleared), comp (where the encoded slot puts a part more than comp_to under
# the floor, the body is lifted there: the encoder's error at the file's tol), stop_slope (the knock-back lands with a
# little speed left, so the encoder's root segments cannot creep past the landing: no glide once down).
POPFIX = dict(lift_first=True, twist_early=True, fold_lift=True, push_lift=0, despike=True, comp=True, stop_slope=2.0)
for _st, _sl, _more in (("VEEM", 0x29, dict(clear=3.0, comp_to=4.5, stop_slope=13.0)), ("MUSH", 0x28, {}),
                        ("MUSH", 0x29, {}), ("FLOR", 0x29, dict(fold_margin=0.5)),
                        ("KIWI", 0x29, dict(belly_pole="stance")),   # his legs bend backward (a bird's)
                        ("APEM", 0x29, dict(comp_to=4.0, stop_slope=3.5)), ("WARG", 0x28, {}), ("WARG", 0x29, {}),
                        ("DIAB", 0x29, {}), ("DIAX", 0x29, {})):
    SPECS[_st][_sl] = {**SPECS[_st][_sl], **POPFIX, **_more}
# per slot "tol" (before TOL): the PS1-budget builds with little room left (VEEM 100 B, APEM 48 B after T's rebuild)
TOL_SLOT = {("VEEM", 0x29): {"rot": 44, "loc": 6}, ("APEM", 0x29): {"rot": 10, "loc": 2}}
# agent Y (2026-11-20), the user (in-game screenshot of MetalGarurumon in the arena): "metalgarurumon flies in the air
# when hit. fix and look for it in other digimon". The side roll rests the body's lowest SUPPORT point on the floor,
# and the support is everything outside the legs and the soft parts. MGRU's back blades (bones 14 / 15, 290 long, up
# and out from the shoulders) were support: rolled 110 degrees the near blade points straight down, so he lay on its
# tip with the trunk 304 above the floor (0.58 x his height; standing it is 166) for ticks 8-24 [V, the built slot].
# Infermon's six long limbs did the same in his roll: the near ones went under the floor and the safety lift held his
# body 247 up on them (0.65 x; standing 78). Per (stem, slot): "rig" overrides RIGS for that slot (soft_front: the
# blades become soft parts, turned about their own joint out of the floor so the side of the chest rests on it; mode:
# INFE's front hit drops onto the belly like his back hit, pushed back), "spec" adds to SPECS (hop: MGRU's knock-off
# lift, 0.25 x the height so all four paws leave the floor for ticks 1-3; knock_air: the root moves only on airborne
# ticks, see knock_air()), "name" is the file's (a new name, so the 11-19 file stays as it was).
# work/out/float_20261120/notes_y.md
FLOAT = {
    ("MGRU", 0x28): dict(rig=dict(soft_front=[14, 15]), spec=dict(hop=0.25, knock_air=True), name="fall_front_grounded",
                         note="Agent Y (2026-11-20, 'metalgarurumon flies in the air when hit'): the back blades 14 / 15 "
                              "are soft parts, so he lies on the side of his chest, not on a blade tip (FLOAT)."),
    ("INFE", 0x28): dict(rig=dict(mode={0x28: "flop", 0x29: "flop"}), spec=dict(knock_air=True),
                         name="fall_front_grounded",
                         note="Agent Y (2026-11-20, 'metalgarurumon flies in the air when hit. ... look for it in other "
                              "digimon'): his limbs give way and the body drops onto the floor, pushed back (the roll "
                              "held him 247 up on his near limbs; FLOAT)."),
}


def write(path, body, seq, slot, note):
    b = body.base
    frames = [frame_scaled(r) if body.scale else r.frame() for r, _ in seq]
    # the last ticks are the stance exactly
    st = [list(v) for v in b.values]
    n_hold = 0
    for t in range(len(seq) - 1, -1, -1):
        gap = max(abs(((x - y) + 2048) % 4096 - 2048) if c < 3 else abs(x - y)
                  for f_, s_ in zip(frames[t], st) for c, (x, y) in enumerate(zip(f_, s_)))
        if gap > 2.0:
            break
        n_hold += 1
    for t in range(len(seq) - max(1, n_hold), len(seq)):
        frames[t] = [list(v) for v in st]
    frames[0] = [list(v) for v in st]   # the first tick is the stance exactly (no pop from the battle idle)
    for t in range(1, len(frames)):   # angles continuous tick to tick
        for i in range(len(frames[t])):
            for c in range(3):
                p, v = frames[t - 1][i][c], frames[t][i][c]
                frames[t][i][c] = v + round((p - v) / 4096.0) * 4096.0
    # the last frame must be the stance's own values (not one turn off)
    for i in range(len(frames[-1])):
        for c in range(3):
            frames[-1][i][c] = st[i][c] + round((frames[-1][i][c] - st[i][c]) / 4096.0) * 4096.0
    doc = {"_comment": note, "stem": b.stem, "bone_count": b.n, "skeleton": [list(x) for x in b.skel], "loop": False}
    if (b.stem, slot) in TOL_SLOT or b.stem in TOL:
        doc["tol"] = TOL_SLOT.get((b.stem, slot)) or TOL[b.stem]
    if body.scale:
        doc["scale"] = [[round(v) for v in x] for x in body.scale]
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc),
             ' "root": [' + ",".join(json.dumps([0, 0, 0, 0, 0, round(z, 1) + 0.0], separators=(",", ":"))
                                     for _, z in seq) + '],',
             ' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) + 0.0 for v in x] for x in f],
                                                           separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def report(body, seq):
    """The deepest point under the floor over the slot, beyond what the stance itself puts there."""
    lows = [body.under(r, set(range(1, r.n))) for r, _ in seq]
    return max(lows), int(np.argmax(lows))


def template_travel(base, stem, slot, species_dir):
    """How far the template's own slot leaves it from its spot at the end (its root track's last offset)."""
    import dw1_anim as A
    import dw1_mmd as M
    meta = json.loads((Path(species_dir) / stem / f"{stem}.json").read_text())
    tstem, tnb, _ = M.load_types(ROOT / "games/dw1")[meta["template"]]
    tm = M.Mmd.parse(M.mmd_path(ROOT / "work/dw1/disks/us", meta["template"], tstem).read_bytes())
    blob = tm.anim.anims[tm.anim.table[slot]]
    fr = A.play(blob, tnb, keep_root=True)[-1]
    return float(math.hypot(fr[0][6], fr[0][8]))


def make(stem, slots, species_dir, out_dir):
    rig = RIGS[stem]
    body = Body(Path(species_dir) / stem, rig)
    for slot in slots:
        L = int.from_bytes(body.base.mmd.anim.anims[body.base.mmd.anim.table[slot]][:2], "little") & 0x7FFF
        spec = dict(SPECS[stem][slot])
        fl = FLOAT.get((stem, slot), {})
        spec.update(fl.get("spec", {}))
        body.rig = {**rig, **fl.get("rig", {})}   # agent Y: this slot's rig overrides (FLOAT)
        spec.setdefault("knock_cap", template_travel(body.base, stem, slot, species_dir))
        seq = fall(body, spec, slot, L)
        body.rig = rig
        body.floor = getattr(body, "floor0", body.floor)   # (a "clear" margin is for the making only)
        path = Path(out_dir) / f"{stem.lower()}_{fl.get('name', NAMES[slot])}.frames.json"
        note = (f"{stem} {NAMES[slot].replace('_', ' ')} (slot {slot:#04x}, {L} ticks = the template's; hit_falls.py): "
                f"knocked {'back onto the back' if slot == 0x28 else 'forward onto the belly'}, down on tick "
                f"{spec.get('land', 8)}, up into the battle stance by the end. root: the knock-back while airborne, "
                "then still.")
        if spec.get("despike"):
            note += (" Pops removed (agent U, 2026-11-19): no bone turns more than ~38 degrees a tick, no one-tick "
                     "vertex spike, nothing under the floor as the game plays it (POPFIX).")
        if fl.get("note"):
            note += " " + fl["note"]
        write(path, body, seq, slot, note)
        if spec.get("comp"):
            compensate(body, stem, slot, seq, path, note, spec, species_dir, L)
        under, at = report(body, seq)   # (the frames as written, before the encoder)
        print(f"{path}: {L} ticks, deepest point {under:+.1f} under the floor at tick {at} (y down)")


def encoded_depths(body, stem, slot, path, species_dir):
    """(blob, per tick the deepest point under the floor beyond each bone's own stance depth) of the frames file as
    the game plays it: the builder's encoder and mouth pass at the build's tolerance factor (or the file's tol)."""
    import dw1_anim as A
    import dw1_mmd as M
    import dw1_new_species as NS
    meta = json.loads((Path(species_dir) / stem / f"{stem}.json").read_text())
    tstem, tnb, _ = M.load_types(ROOT / "games/dw1")[meta["template"]]
    tm = M.Mmd.parse(M.mmd_path(ROOT / "work/dw1/disks/us", meta["template"], tstem).read_bytes())
    ta = M.decode_anim(tm.anim.anims[tm.anim.table[slot]], tnb)
    b = body.base
    saved = dict(A.TOL)
    for k in A.TOL:
        A.TOL[k] = saved[k] * meta.get("tolerance_factor", 1)
    try:
        blob, _ = NS.slot_frames_blob(path, b.n, [list(x) for x in b.skel], ta, ta["head"] & 0x7FFF,
                                      mouth=meta.get("mouth"), slot=slot)
    finally:
        A.TOL.update(saved)
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    deps = []
    for fr in A.play(blob, b.n, ticks=fc, keep_root=True):
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                              for v in fr[1:]]
        mats = M.world_matrices(b.skel, pose)
        r = b.copy()
        r.R = [np.array(x, float) for x, _ in mats]
        r.T = [np.array(t, float) for _, t in mats]
        deps.append(body.under(r, set(range(1, b.n))))
    return blob, np.array(deps)


def compensate(body, stem, slot, seq, path, note, spec, species_dir, L):
    """Where the encoded slot puts a part more than comp_to under the floor (the encoder's error along a limb at the
    file's tol), the whole body is lifted by the excess on those ticks (dilated a tick, smoothed), and again until it
    holds; the first tick and the stance hold are left alone."""
    pinned = {0} | set(range(L - spec.get("hold", 3), L))
    goal = spec.get("comp_to", 3.0)
    total = np.zeros(L)
    for _ in range(spec.get("comp_iters", 8)):
        blob, dep = encoded_depths(body, stem, slot, path, species_dir)
        if dep.max() <= goal + 0.3:
            break
        U_ = np.array([0.0 if t in pinned else max(0.0, dep[t] - goal + 0.5) for t in range(L)])
        D = np.array([U_[max(0, t - 1):t + 2].max() for t in range(L)])
        S_ = D.copy()
        for t in range(1, L - 1):
            S_[t] = max(D[t], (D[t - 1] + 2 * D[t] + D[t + 1]) / 4)
        for t in range(L):
            if t not in pinned and S_[t] > 0:
                seq[t][0].translate((0.0, -S_[t], 0.0))
                total[t] += S_[t]
        write(path, body, seq, slot, note)
    print(f"   encoded: {len(blob)} B, deepest {dep.max():.1f} under the floor at tick {int(dep.argmax())}; body lifted "
          f"for it up to {total.max():.1f}")


# ---------------------------------------------------------------- no-glide versions of kept hits

# The hits whose class already matches the template's but whose template knock-back glides (the lead, 2026-11-19):
# TRIC 0x29 (Monochromon's rear-up stagger: 652 units, touching down mid-travel and creeping 125 with the feet
# planted) and GIZA 0x29 (Betamon's flinch: 150 units in one tick, a skid, a 15-unit creep there and back). The
# built body motion is kept tick for tick; the root gets a shove of its own (P's / O's rule: 0.45 x the stance
# height, fast on the impact and stopping early) that advances only on ticks where the body is off the floor (the
# template's own hops), so the feet never slide; still from the last early hop on. The jaw goes back to the stance's
# (the build's jaw already carries the mouth pass; a rebuild applies it to the file).
DEGLIDE = {"TRIC": {0x29: dict(units=0.45, stop=12)}, "GIZA": {0x29: dict(units=0.45, stop=12)}}
DEGLIDE_TOL = {"TRIC": None, "GIZA": None}   # filled per the size check (None: the build's own precision)


def deglide(stem, slot, species_dir, out_dir):
    import dw1_anim as A
    d = Path(species_dir) / stem
    base = Rig(d, slot=0x21, tick=0)
    meta = json.loads((d / f"{stem}.json").read_text())
    jaw = (meta.get("mouth") or {}).get("jaw")
    body = Body(d, {"legs": [], "pelvis": 1})
    blob = base.mmd.anim.anims[base.mmd.anim.table[slot]]
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, base.n, ticks=fc, keep_root=True)
    floor = body.floor
    lows = []
    for fr in sim:   # the lowest point per tick, with the template's own root height
        r = base.copy()
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                             for v in fr[1:]]
        import dw1_mmd as M
        mats = M.world_matrices(base.skel, pose)
        r.R = [np.array(x, float) for x, _ in mats]
        r.T = [np.array(t, float) + np.array([0.0, fr[0][7], 0.0]) for _, t in mats]
        lows.append(body.low(r, set(range(1, base.n))) - floor)
    spec = DEGLIDE[stem][slot]
    units = spec["units"] * body.H * (1.0 if slot == 0x28 else -1.0)
    air = [t <= spec["stop"] and lows[t] < -4.0 for t in range(fc)]
    # the shove's ease-out increments, kept only on airborne ticks, scaled to the full distance
    inc = [ease_out(1.0, 0, spec["stop"], t + 1) - ease_out(1.0, 0, spec["stop"], t) if air[t] else 0.0
           for t in range(fc)]
    tot = sum(inc) or 1.0
    root, z = [], 0.0
    for t in range(fc):
        root.append(z)
        z += units * inc[t] / tot
    frames = [[list(v[3:9]) for v in fr[1:]] for fr in sim]
    st = [list(v) for v in base.values]
    if jaw:
        for f in frames:
            f[jaw - 1] = list(st[jaw - 1])
    doc = {"_comment": (f"{stem} slot {slot:#04x} without the glide (hit_falls.py deglide): the built body motion tick "
                        f"for tick ({fc} ticks = the template's), the jaw at the stance's (the mouth pass opens it), "
                        f"root: a shove of {abs(units):.0f} that moves only while he is off the floor (ticks "
                        f"{[t for t in range(fc) if air[t]]}), then still."),
           "stem": stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": False}
    if DEGLIDE_TOL.get(stem):
        doc["tol"] = DEGLIDE_TOL[stem]
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc),
             ' "root": [' + ",".join(json.dumps([0, 0, 0, 0, 0, round(z_, 1) + 0.0], separators=(",", ":"))
                                     for z_ in root) + '],',
             ' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) + 0.0 for v in x] for x in f],
                                                           separators=(",", ":")) for f in frames), ' ]', '}']
    path = Path(out_dir) / f"{stem.lower()}_hit_back_noglide.frames.json"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{path}: {fc} ticks, shove {abs(units):.0f} on airborne ticks {[t for t in range(fc) if air[t]]}, "
          f"root still from tick {max([t for t in range(fc) if air[t]] or [0]) + 1}")


# ---------------------------------------------------------------- built faints / get-ups resting on a prop (agent Y)

# Agent Y (2026-11-20; the user: "metalgarurumon flies in the air when hit. fix and look for it in other digimon"):
# the audit (work/out/float_20261120/notes_y.md) found one more body held up off the floor by a part while it lies
# still: Gomamon's faint 0x2B (DW2's knock-down, the builder's ground clamp) lies on his back on the tip of his head's
# mane and his tail, the trunk 67 above the floor (0.29 x his height) on ticks 15-24, and his get-up 0x2C starts from
# that pose (ticks 0-7). `deprop STEM` plays the built slots as one timeline (the get-up's first tick is the faint's
# last), lowers the body where a soft part holds it up (the support's lowest point to `margin` above the floor; spread
# over a tick each side and smoothed, never pushing the support under), turns each soft part about its own joint out
# of the floor along one smooth path (the falls' grid and dynamic programme, at most MAX_STEP a tick), and writes the
# slots as frames files with their own root tracks, the slots' lengths kept. The faint's first tick and the get-up's
# stance end are left as they are.
DEPROP = {"GOMA": dict(slots=(0x2B, 0x2C), soft=[13, 2], pelvis=6, margin=2.0, on=12.0, tol={"rot": 3, "loc": 0.5},
                       names={0x2B: "faint_grounded", 0x2C: "getup_grounded"})}


def deprop(stem, species_dir, out_dir):  # noqa: C901
    import dw1_anim as A
    import dw1_mmd as M
    cfg = DEPROP[stem]
    d = Path(species_dir) / stem
    body = Body(d, {"legs": [], "pelvis": cfg["pelvis"], "soft": cfg["soft"]})
    body.set_slot(None)
    b = body.base
    meta = json.loads((d / f"{stem}.json").read_text())
    jaw = (meta.get("mouth") or {}).get("jaw")
    poses, orig, roots, scales, lens = [], [], [], [], []
    for slot in cfg["slots"]:
        blob = b.mmd.anim.anims[b.mmd.anim.table[slot]]
        fc = int.from_bytes(blob[:2], "little") & 0x7FFF
        lens.append(fc)
        for fr in A.play(blob, b.n, ticks=fc, keep_root=True):
            pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                                  for v in fr[1:]]
            mats = M.world_matrices(b.skel, pose)
            r = b.copy()
            r.R = [np.array(x, float) for x, _ in mats]
            r.T = [np.array(t, float) for _, t in mats]
            poses.append(r)
            orig.append([[float(x) for x in v[3:9]] for v in fr[1:]])
            roots.append([float(x) for x in fr[0][3:9]])
            scales.append([[float(x) for x in v[0:3]] for v in fr[1:]])
    n = len(poses)
    seam = lens[0] - 1   # the faint's last tick; the get-up's first is seam + 1
    pinned = {0} | set(range(n - 3, n))
    floor, H = body.floor, body.H
    sup, allb = set(body.support), set(range(1, b.n))
    on = cfg.get("on", max(6.0, 0.02 * H))   # "on the floor": the lowest point within this of it
    gap_sup = [floor - body.low(r, sup) for r in poses]
    # held: lying STILL on a soft part (the lowest point on the floor and in a soft part; the pelvis turned at most
    # 4 degrees and the support's height changed at most 0.03 x the height since the tick before), so the falling
    # and rising ticks (the slots' own hops and rolls) keep their motion; lowered there, eased in / out over two
    # ticks each side (1/2, 1/4), never pushing the support under the floor
    need = [0.0] * n
    for t, r in enumerate(poses):
        if t in pinned:
            continue
        lows = {x: body.low(r, {x}) for x in allb if body.verts[x] is not None}
        lb = max(lows, key=lows.get)
        q = poses[t - 1]
        turn = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(orthonormal(q.R[cfg["pelvis"]]).T
                                                                    @ orthonormal(r.R[cfg["pelvis"]])) - 1) / 2))))
        still = turn <= 4.0 and abs(gap_sup[t] - gap_sup[t - 1]) <= 0.03 * H
        if floor - lows[lb] < on and lb in body.soft_set and still:
            need[t] = max(0.0, gap_sup[t] - cfg["margin"])
    S_ = list(need)
    for t in range(n):
        if need[t] == 0.0:
            near = [need[t + k] * f for k, f in ((-1, 0.5), (1, 0.5), (-2, 0.25), (2, 0.25)) if 0 <= t + k < n]
            S_[t] = max(near + [0.0])
    S_ = [0.0 if t in pinned else min(S_[t], max(0.0, gap_sup[t] - 0.5)) for t in range(n)]
    S_[seam] = S_[seam + 1] = max(S_[seam], S_[seam + 1])
    for t, r in enumerate(poses):
        if S_[t] > 0:
            r.translate((0.0, S_[t], 0.0))   # y down: the body lowered onto the floor
    print(f"{stem}: lowered by up to {max(S_):.1f} (ticks {[t for t in range(n) if S_[t] > 0.5]}; the get-up from "
          f"tick {seam + 1})")
    live = [t not in pinned for t in range(n)]
    for s_ in cfg["soft"]:
        thr = max(floor, body.stance_low(s_)) + 0.5
        sub = sorted(set(b.subtree(s_)))
        best = None
        for ax in ("x", "z", "y"):
            pen = np.zeros((n, len(GRID)))
            for t, r in enumerate(poses):
                if not live[t]:
                    continue
                u = axis_of(r, s_, ax, r.R[cfg["pelvis"]])
                u = u / np.linalg.norm(u)
                o = r.T[s_]
                V = np.concatenate([body.verts[x] @ r.R[x].T + r.T[x] for x in sub if body.verts[x] is not None]) - o
                cw = np.cross(u, V)[:, 1]
                uw = V @ u
                c, sn = np.cos(np.radians(GRID)), np.sin(np.radians(GRID))
                y = V[:, 1:2] * c + cw[:, None] * sn + u[1] * uw[:, None] * (1 - c) + o[1]
                pen[t] = np.maximum(0.0, y.max(0) - thr)
            path, cost = smooth_path(pen, live)
            if best is None or cost < best[0]:
                best = (cost, ax, path)
        _, ax, path = best
        path[seam + 1] = path[seam]
        for t, r in enumerate(poses):
            if live[t] and abs(path[t]) > 0.1:
                turn_sub(r, s_, axis_rot(axis_of(r, s_, ax, r.R[cfg["pelvis"]]), path[t]))
        print(f"   soft {s_}: about its {ax}, turned up to {max(abs(x) for x in path):.0f} degrees "
              f"(ticks {[t for t in range(n) if abs(path[t]) > 0.1]})")
    poses[seam + 1] = poses[seam].copy()   # the game switches from the faint's last pose to the get-up's first
    st0 = [list(v) for v in b.values]
    has_scale = any(abs(x - 4096) > 1 for s in scales for v in s for x in v)
    out = []
    for t, r in enumerate(poses):
        # (a slot that scales bones (Gomamon's faint: up to 5 %): its matrices carry the scale; frame_scaled takes it
        # out of the angles and offsets, and the file gets it back per tick as "scale_frames")
        fr = frame_scaled(r) if body.scale or has_scale else r.frame()
        row = []
        for i, (new, old) in enumerate(zip(fr, orig[t])):
            new = [old[c] + (((new[c] - old[c]) + 2048) % 4096 - 2048) if c < 3 else new[c] for c in range(6)]
            row.append(old if max(abs(x - y) for x, y in zip(new, old)) < 0.5 else new)
        if jaw:
            row[jaw - 1] = list(st0[jaw - 1])   # the mouth pass opens it, as a rebuild does
        out.append(row)
    k = 0
    for slot, fc in zip(cfg["slots"], lens):
        part = out[k:k + fc]
        doc = {"_comment": (f"{stem} slot {slot:#04x} as built ({fc} ticks), resting on the floor instead of on a "
                            f"soft part (hit_falls.py deprop, agent Y 2026-11-20): body lowered by up to "
                            f"{max(S_[k:k + fc]):.0f}, parts {cfg['soft']} turned about their joints out of the "
                            "floor; root track as built. work/out/float_20261120/notes_y.md"),
               "stem": stem, "bone_count": b.n, "skeleton": [list(x) for x in b.skel], "loop": False}
        if has_scale:
            doc["scale_frames"] = [[[round(x) for x in v] for v in s] for s in scales[k:k + fc]]
        if cfg.get("tol"):   # finer than the build's: these frames were decoded from an encoded slot once already
            doc["tol"] = cfg["tol"]
        lines = ['{', *(f' {json.dumps(kk)}: {json.dumps(doc[kk])},' for kk in doc),
                 ' "root": [' + ",".join(json.dumps([round(x, 1) + 0.0 for x in rt], separators=(",", ":"))
                                         for rt in roots[k:k + fc]) + '],',
                 ' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) + 0.0 for v in x] for x in f],
                                                               separators=(",", ":")) for f in part), ' ]', '}']
        path = Path(out_dir) / f"{stem.lower()}_{cfg['names'][slot]}.frames.json"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{path}: {fc} ticks")
        k += fc


# ---------------------------------------------------------------- legs eased across a pop in a kept fall (agent Z)

# Agent Z (2026-11-22; the user: "fix please" to the leftovers list): Veemon's 0x28 (S's 11-19 file, which the
# current make no longer reproduces: S changed the leg IK after it) snapped both legs in one tick three times: thrown
# up on the impact (t3, 75 degrees), from thrown to lying on the landing (t10-11, 122-126), and from stretched out in
# front to folded under him as he gets up (t29-31, bone 8 132 degrees: the hips drop past the legs' fold reach).
# `smooth STEM SLOT` keeps the file's body tick for tick and, inside each window (a, b), turns the leg bones (RIGS
# legs) from their pose on tick a to their pose on tick b along the shortest way (local quaternions, smoothstep); where
# that puts anything under the floor the whole body is lifted by a smooth bump (cos^2 over `lift_w` ticks each side,
# never under the need), then the encoded slot is checked and lifted where it still sinks more than comp_to (as the
# POPFIX "comp"). The first tick and the stance hold stay as they are. Size: Veemon has 68 B left on the PS1 budget;
# the eased legs need fewer keys (2,152 -> about 2,000 B). work/out/leftovers_20261122/notes_z.md
SMOOTH = {("VEEM", 0x28): dict(src="work/species/veem_fall_front.frames.json", windows=[(1, 5), (7, 14), (25, 34)],
                               lift_w=4, comp_to=4.5, hold=3, name="fall_front_smooth")}


def smooth(stem, slot, species_dir, out_dir):
    import dw1_mmd as M
    cfg = SMOOTH[(stem, slot)]
    doc = json.loads((ROOT / cfg["src"]).read_text(encoding="utf-8"))
    body = Body(Path(species_dir) / stem, RIGS[stem])
    body.set_slot(slot)
    b = body.base
    seq = []
    for F, rt in zip(doc["frames"], doc["root"]):
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[0:3]), tuple(v[3:6]), (4096, 4096, 4096))
                                                              for v in F]
        mats = M.world_matrices(b.skel, pose)
        r = b.copy()
        r.R = [np.array(x, float) for x, _ in mats]
        r.T = [np.array(t, float) for _, t in mats]
        seq.append((r, float(rt[5])))
    L = len(seq)
    loc = Local(seq)
    before = loc.steps()

    def slerp_q(q0, q1, w):
        if np.dot(q0, q1) < 0:
            q1 = -q1
        th = math.acos(min(1.0, float(np.dot(q0, q1))))
        return q0 if th < 1e-6 else (math.sin((1 - w) * th) * q0 + math.sin(w * th) * q1) / math.sin(th)
    for a_, b_ in cfg["windows"]:
        for t in range(a_ + 1, b_):
            u = (t - a_) / (b_ - a_)
            for x in sorted(body.leg_set):
                loc.q[t, x] = slerp_q(loc.q[a_, x], loc.q[b_, x], u * u * (3 - 2 * u))
    seq = [(loc.rig(seq[0][0], t), seq[t][1]) for t in range(L)]
    pinned = {0} | set(range(L - cfg["hold"], L))
    need = [0.0 if t in pinned else max(0.0, body.under(r, set(range(1, r.n))) - 0.5) for t, (r, _) in enumerate(seq)]
    w_ = cfg["lift_w"]
    lift = [0.0 if t in pinned else max(need[k] * math.cos(min(1.0, abs(t - k) / w_) * math.pi / 2) ** 2
                                        for k in range(L)) for t in range(L)]
    for t, (r, _) in enumerate(seq):
        if lift[t] > 0:
            r.translate((0.0, -lift[t], 0.0))
    after = Local(seq).steps()
    print(f"{stem} {slot:#04x}: legs eased over {cfg['windows']}; largest turn a tick {before.max():.0f} -> "
          f"{after.max():.0f} degrees; body lifted up to {max(lift):.1f} (ticks {[t for t in range(L) if lift[t] > 0.5]})")
    note = (doc["_comment"] + f" Agent Z (2026-11-22, hit_falls.py smooth): the legs eased over ticks "
            f"{', '.join(f'{a_}-{b_}' for a_, b_ in cfg['windows'])} (they snapped up to {before.max():.0f} degrees in a "
            f"tick: thrown up, landing, folding under him in the get-up), now at most {after.max():.0f}; the body "
            "otherwise tick for tick.")
    path = Path(out_dir) / f"{stem.lower()}_{cfg['name']}.frames.json"
    write(path, body, seq, slot, note)
    compensate(body, stem, slot, seq, path, note, {"comp_to": cfg["comp_to"], "hold": cfg["hold"]}, species_dir, L)
    under, at = report(body, seq)
    print(f"{path}: {L} ticks, deepest point {under:+.1f} under the floor at tick {at} (y down)")


def main():
    a = sys.argv[1:]
    sd = ROOT / "work/out/species"
    out = ROOT / "work/species"
    if "--species-dir" in a:
        i = a.index("--species-dir")
        sd = Path(a[i + 1])
        del a[i:i + 2]
    if "--out" in a:
        i = a.index("--out")
        out = Path(a[i + 1])
        del a[i:i + 2]
    if a and a[0] == "make":
        stem = a[1].upper()
        slots = [int(x, 0) for x in a[2:]] or sorted(SPECS[stem])
        make(stem, slots, sd, out)
        return
    if a and a[0] == "deglide":
        stem = a[1].upper()
        for slot in [int(x, 0) for x in a[2:]] or sorted(DEGLIDE[stem]):
            deglide(stem, slot, sd, out)
        return
    if a and a[0] == "deprop":   # agent Y: a built faint + get-up resting on a prop (DEPROP)
        deprop(a[1].upper(), sd, out)
        return
    if a and a[0] == "smooth":   # agent Z: a kept fall's legs eased across its pops (SMOOTH)
        stem = a[1].upper()
        for slot in [int(x, 0) for x in a[2:]] or sorted(s for st, s in SMOOTH if st == stem):
            smooth(stem, slot, sd, out)
        return
    sys.exit("usage: hit_falls.py make STEM [SLOT ...] | deglide STEM [SLOT] | deprop STEM | smooth STEM [SLOT] "
             "[--species-dir DIR] [--out DIR]")


if __name__ == "__main__":
    main()
