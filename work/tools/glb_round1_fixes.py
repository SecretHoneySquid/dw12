# Writes the 2026-11-16 round-1 animation fixes of the glTF species (KERA, INFE, DIAB, DIAX) as frames files for dw1_new_species.py --slot-frames (shipped by species_slot_splice.py SLOT=FILE): ground contact, eased starts and ends, a real faint and get-up, Infermon's lie-down; posed on the live build's own skeleton from its own slots.
#   python -P -E glb_round1_fixes.py <live species dir> <out dir> [--getup <scratch build dir> --getup-slot 0xNN] [--only NAME,...]
# The audit of 2026-11-15 (work/out/anim_audit_20261115, visual_d) and the user's go-ahead for round 1 (2026-11-16):
# - DIAB / DIAX: a claw stuck through the floor in the condition loop 0x0E (also 0x0F-0x12 and the low-HP battle idle
#   0x22), the unhappy mood 0x13, the scolds 0x0C / 0x19, 0x15, the treadmill 0x1B, the hit from behind 0x29 and the
#   idle's claw tips. Per frame: a body part (not a limb) under the floor lifts the body; a hand part under the floor
#   lifts the wrist by two-bone IK (straight up: the elbow keeps its bend, the hand its turn, the claws do not slide);
#   a foot likewise by its leg; what is left lifts the body. The amounts are smoothed over time (a short running
#   maximum, then a blur; around the cycle in a loop), so the claws lift ahead of the contact instead of snapping. A slot
#   that starts or ends on the idle starts or ends on the corrected idle. (Tipping the hand up at the wrist first,
#   TIP_HANDS, is off: its axis followed the lowest claw point and slid the claws on the floor, with one-tick pops.)
# - 0x2C (get up: a defeated enemy after every won battle, battle_main.c BTL_handleVictorySequence; a revive item,
#   item.c handleRestore; the death scene with no lives holds its first frame, dooa.c) was the victory cheer, from
#   standing to a cheer pose. Now the glTF's own get-up (bd03, clip 90, sampled at its own speed by a scratch build of
#   the builder: --getup DIR --getup-slot SLOT, the slot that build put it in) from the new faint's last pose to the
#   battle idle; Infermon's (its clips tuck the legs away by scale, which a frames file cannot hold) rises from its
#   lying pose.
# - 0x2B (faint): KERA flashed a lying frame, was launched 265 up and ended 33 under the floor; Infermon was thrown
#   379 up and ended 75 under; Diaboromon jumped 190 up. Now a stagger, then a fall from the battle idle into the
#   knockdown's last (lying) pose, on the floor; Infermon collapses onto its belly, rolled a little, legs splayed.
# - 0x0B (praise, pet, favourite food, doze) and 0x2A (victory) ended far from the idle (the cheer pose): the game
#   then snapped to the idle. Now their last 10 ticks turn into the idle's first frame (Diaboromon, DIAB: 10 added ticks
#   instead, so his roof scene, which switches to slot 0x14 on tick 44 of 0x0B, still sees the cheer pose); Infermon's
#   and Diaboromon's also ease in from the idle.
# - KERA 0x28 (hit from the front) hung 80-250 units in the air for 37 ticks: now a short knock-up, then on the floor.
# - KERA 0x09 (sleep): the feet sank 50 units: lifted. INFE 0x09: the "lie:100" splice shrank the legs and flung the
#   feet apart, ending 75-85 under the floor: now Infermon lowers its body onto the floor, the feet planted and the
#   legs splaying (damped-least-squares IK, dw1_new_species.foot_ik), the head down, then holds still.
# - DIAB / DIAX Muscle Charge: the clip segment was a pop then a slow ease back (frozen); now his victory flex.
# Every file keeps the slot's frame count and root motion unless it says otherwise (then it carries a root track).
# numpy.
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_new_species as NS  # noqa: E402

UP = np.array([0.0, -1.0, 0.0])   # DW1: y points down
TIP_HANDS = False                   # ground_limbs: tip a hand up about the wrist before lifting the arm (see there)
CLEAR = 0.5                         # parts end this far above the floor


def axis_rot(axis, ang):
    axis = np.asarray(axis, float) / (np.linalg.norm(axis) or 1)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * K @ K


def rot_to(a, b):
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v, c = np.cross(a, b), float(np.dot(a, b))
    if c < -0.999999:
        ax = np.cross(a, [1.0, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1.0, 0])
        ax /= np.linalg.norm(ax)
        return 2 * np.outer(ax, ax) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class Build:
    """A built species (MMD + meta JSON): its skeleton, each bone's mesh vertices (model units) and its slots."""

    def __init__(self, d):
        d = Path(d)
        self.dir = d
        self.meta = json.loads(next(p for p in d.glob("*.json")).read_text())
        self.stem, self.n = self.meta["stem"], self.meta["bone_count"]
        self.skel = [tuple(x) for x in self.meta["skeleton"]]
        self.mmd = M.Mmd.parse((d / f"{self.stem}.MMD").read_bytes())
        tmd = self.mmd.tmd
        self.verts = {}
        for b, (o, _) in enumerate(self.skel):
            if o >= 0:
                ob = tmd.objects[o]
                self.verts[b] = np.array([struct.unpack_from("<3h", tmd.vpool, (ob["v_index"] + j) * 8)
                                          for j in range(ob["nv"])], float)
        self.kids = {b: [c for c in range(len(self.skel)) if self.skel[c][1] == b] for b in range(len(self.skel))}
        self.tops = [j for j in range(1, self.n) if self.skel[j][1] == 0]
        self.by_obj = {o: b for b, (o, _) in enumerate(self.skel) if o >= 0}

    def blob(self, slot):
        return self.mmd.anim.anims[self.mmd.anim.table[slot]]

    def slot(self, slot, ticks=None):
        """(rows: per tick, bones 1..n-1 x [s3, r3, l3]; roots: per tick bone 0's [r3, l3]; frame count; forever loop)."""
        b = self.blob(slot)
        fc = int.from_bytes(b[:2], "little") & 0x7FFF
        sim = A.play(b, self.n, ticks=ticks or fc, keep_root=True)
        a = M.decode_anim(b, self.n)
        loop = any(op[0] == "loop" and (op[1] & 0xFF) == 0xFF for op in a["ops"])
        return ([[[float(x) for x in v] for v in fr[1:]] for fr in sim], [[float(x) for x in fr[0][3:9]] for fr in sim],
                fc, loop)

    def subtree(self, b):
        out, todo = [], [b]
        while todo:
            x = todo.pop()
            out.append(x)
            todo += self.kids[x]
        return out


class Pose:
    """One frame of a Build in the world (model space, the root at the origin): edits turn a bone and everything
    under it about the bone's origin; to_row() gives the frame values back (scale 1)."""

    def __init__(self, build, row):
        self.b = build
        self.row = [list(v) for v in row]
        mats = M.world_matrices(build.skel, NS.pose_of([[0] * 9] + self.row))
        self.R = [np.array(r, float) for r, _ in mats]
        self.T = [np.array(t, float) for _, t in mats]

    def points(self, bones=None):
        bones = self.b.verts.keys() if bones is None else bones
        return {j: self.b.verts[j] @ self.R[j].T + self.T[j] for j in bones if j in self.b.verts}

    def lowest(self, bones=None):
        """Largest y (DW1 y down: > 0 is under the floor) of the given bones' vertices, and the point."""
        best = (-1e9, None)
        for j, p in self.points(bones).items():
            i = int(np.argmax(p[:, 1]))
            if p[i, 1] > best[0]:
                best = (float(p[i, 1]), p[i])
        return best

    def rotate(self, bone, Q, origin=None):
        o = self.T[bone].copy() if origin is None else np.asarray(origin, float)
        for x in self.b.subtree(bone):
            self.R[x] = Q @ self.R[x]
            self.T[x] = Q @ (self.T[x] - o) + o

    def translate(self, d):
        d = np.asarray(d, float)
        for j in range(1, self.b.n):
            self.T[j] = self.T[j] + d

    def ik2(self, a, b, c, target, pole):
        """Joints a -> b -> c: c on the target (as near as the chain reaches), b bent toward the pole; c's subtree
        keeps its world turn."""
        keep = self.R[c].copy()
        s0 = self.T[a].copy()
        l1, l2 = np.linalg.norm(self.T[b] - self.T[a]), np.linalg.norm(self.T[c] - self.T[b])
        d = np.asarray(target, float) - s0
        dist = max(min(np.linalg.norm(d), (l1 + l2) * 0.999), abs(l1 - l2) * 1.001)
        dn = d / np.linalg.norm(d)
        along = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
        h = math.sqrt(max(0.0, l1 * l1 - along * along))
        pv = np.asarray(pole, float) - np.dot(pole, dn) * dn
        pv = pv / (np.linalg.norm(pv) or 1)
        self.rotate(a, rot_to(self.T[b] - self.T[a], s0 + dn * along + pv * h - s0))
        self.rotate(b, rot_to(self.T[c] - self.T[b], s0 + dn * dist - self.T[b]))
        self.rotate(c, keep @ self.R[c].T)

    def to_row(self):
        out = []
        for j in range(1, self.b.n):
            p = self.b.skel[j][1]
            Rp, Tp = (np.eye(3), np.zeros(3)) if p <= 0 else (self.R[p], self.T[p])
            v = A.decompose_f((Rp.T @ self.R[j]).tolist(), (Rp.T @ (self.T[j] - Tp)).tolist())
            out.append([4096.0, 4096.0, 4096.0] + [float(x) for x in v[3:9]])
        return out


def blend(a, b, w):
    """Rows a -> b by w: turns by quaternion slerp, offsets linearly (dw1_new_species._blend)."""
    return NS._blend(a, b, w, log_scale=True)


def smooth_up(vals, loop, reach=2, blur=2):
    """A running maximum over +-reach ticks, then a box blur over +-blur (around the cycle in a loop): a correction
    that starts a little before it is needed and fades a little after."""
    n = len(vals)
    if n == 0:
        return vals
    idx = (lambda i: i % n) if loop else (lambda i: min(n - 1, max(0, i)))
    mx = [max(vals[idx(i + k)] for k in range(-reach, reach + 1)) for i in range(n)]
    return [sum(mx[idx(i + k)] for k in range(-blur, blur + 1)) / (2 * blur + 1) for i in range(n)]


def cycle(rows, loop):
    """The frames a loop's corrections run over: a closed loop's last frame repeats its first (it is put back after)."""
    closed = loop and len(rows) > 2 and max(abs(x - y) for b0, b1 in zip(rows[0], rows[-1]) for x, y in zip(b0, b1)) < 1.0
    return (len(rows) - 1 if closed else len(rows)), closed


# ---------------------------------------------------------------- Diaboromon's claws (DIAB / DIAX)
# Bones of dw1_new_species.py's final skeleton for diablomon.glb on SkullGreymon (as dw1_roof_anims.py): 1 hip,
# 3 belly, 24 chest, 5 head; arms: shoulder plate 6 / 12, upper arm 7 / 13, forearm 8 / 14, hand 9 / 15, claw fan
# 10 / 16, single claw 11 / 17; legs: thigh 20 / 23, shin 21 / 18, foot 22 / 19. Checked against the build by mesh
# object (diab_bones).
DIAB_OBJ = {"arms": ((5, 6, 7, (7, 8, 9)), (11, 12, 13, (13, 14, 15))), "legs": ((19, 20, 21), (16, 17, 18))}


def diab_bones(build):
    o = build.by_obj
    arms = [(o[u], o[f], o[h], tuple(o[x] for x in parts)) for u, f, h, parts in DIAB_OBJ["arms"]]
    legs = [tuple(o[x] for x in leg) for leg in DIAB_OBJ["legs"]]
    limb = {b for _, f, h, parts in arms for b in (f, h) + parts} | {b for _, s, f in legs for b in (s, f)}
    limb |= {u for u, _, _, _ in arms}
    body = [b for b in build.verts if b not in limb]
    return arms, legs, body


def hand_tip(pose, hand, parts, depth_now):
    """The turn (radians) about the wrist that brings the hand's parts up to the floor (+CLEAR), and its axis: the
    smallest that does, else the one that gets them highest (at most 50 degrees)."""
    w = pose.T[hand]
    pts = np.concatenate([pose.b.verts[j] @ pose.R[j].T + pose.T[j] for j in parts if j in pose.b.verts])
    p = pts[int(np.argmax(pts[:, 1]))]
    r = p - w
    rh = np.array([r[0], 0.0, r[2]])
    if np.linalg.norm(rh) < 1e-3:
        return 0.0, None
    k = np.cross(rh, UP)
    k /= np.linalg.norm(k)
    best = (depth_now, 0.0)
    for deg in np.arange(1.0, 50.5, 1.0):
        Q = axis_rot(k, math.radians(deg))
        y = float(((pts - w) @ Q.T + w)[:, 1].max())
        if y < best[0]:
            best = (y, math.radians(deg))
        if y <= -CLEAR:
            return math.radians(deg), k
    return best[1], k


def ground_limbs(build, rows, loop, arms, legs, body, lift_body=True):
    """In place: Diaboromon's frames with no part under the floor (see the header)."""
    n, closed = cycle(rows, loop)
    work = rows[:n]
    # 1. the body: a non-limb part under the floor lifts everything
    if lift_body:
        need = [max(0.0, Pose(build, r).lowest(body)[0] + CLEAR) for r in work]
        need = smooth_up(need, loop)
        for r, d in zip(work, need):
            if d > 0:
                for j in build.tops:
                    r[j - 1][7] -= d
    # 2. each hand tips up about the wrist (off: TIP_HANDS; the tip's axis follows the lowest claw point, which hops
    # between the claws, and turned the claws on the floor back and forth: slides and one-tick pops)
    for upper, fore, hand, parts in arms:
        ang, axes = [], []
        for r in (work if TIP_HANDS else []):
            ps = Pose(build, r)
            dep = ps.lowest(parts)[0]
            a, k = hand_tip(ps, hand, parts, dep) if dep > -CLEAR else (0.0, None)
            ang.append(a)
            axes.append(k)
        sm = smooth_up(ang, loop) if ang else [0.0] * n
        for i, r in enumerate(work):
            if sm[i] <= 1e-4:
                continue
            k = axes[i]
            if k is None:   # borrowed from the nearest frame that has one
                near = [j for j in range(n) if axes[j] is not None]
                if not near:
                    continue
                k = axes[min(near, key=lambda j: abs(j - i))]
            ps = Pose(build, r)
            ps.rotate(hand, axis_rot(k, sm[i]))
            work[i] = ps.to_row()
        # 3. the arm lifts the wrist for what the tip did not
        lift = []
        for r in work:
            lift.append(max(0.0, Pose(build, r).lowest(parts)[0] + CLEAR))
        sm = smooth_up(lift, loop)
        for i, r in enumerate(work):
            if sm[i] <= 1e-3:
                continue
            ps = Pose(build, r)
            pole = ps.T[fore] - (ps.T[upper] + ps.T[hand]) / 2
            ps.ik2(upper, fore, hand, ps.T[hand] + UP * sm[i], pole)
            work[i] = ps.to_row()
    # 4. each foot by its leg
    for thigh, shin, foot in legs:
        lift = [max(0.0, Pose(build, r).lowest([shin, foot])[0] + CLEAR) for r in work]
        sm = smooth_up(lift, loop)
        for i, r in enumerate(work):
            if sm[i] <= 1e-3:
                continue
            ps = Pose(build, r)
            pole = ps.T[shin] - (ps.T[thigh] + ps.T[foot]) / 2
            ps.ik2(thigh, shin, foot, ps.T[foot] + UP * sm[i], pole)
            work[i] = ps.to_row()
    # 5. anything left (a part the steps above do not reach) lifts the body (smoothed as the rest)
    need = smooth_up([max(0.0, Pose(build, r).lowest()[0] + CLEAR) for r in work], loop)
    for r, d in zip(work, need):
        if d > 0:
            for j in build.tops:
                r[j - 1][7] -= d
    rows[:n] = work
    A.unwrap_euler(rows)
    if closed:
        rows[-1] = [list(b) for b in rows[0]]
    return rows


def plant_hands(build, rows, loop, arms, legs=None):
    """In place, an idle loop: each wrist (and ankle) held at its mean ground position over the cycle (x, z; its height
    as it is), by two-bone IK, the hand (foot) at its first frame's turn: lifted out of the floor, the claws would
    otherwise slide back and forth on it with the idle's sway (they swayed under it before), and the feet with them."""
    n, closed = cycle(rows, loop)
    for upper, fore, hand in [a[:3] for a in arms] + [tuple(leg) for leg in (legs or [])]:
        poses = [Pose(build, r) for r in rows[:n]]
        mean = np.array([p.T[hand] for p in poses]).mean(0)
        turn = poses[0].R[hand].copy()   # and the hand's turn held too (the claws stay where they rest)
        for i in range(n):
            ps = poses[i]
            t = np.array([mean[0], ps.T[hand][1], mean[2]])
            pole = ps.T[fore] - (ps.T[upper] + ps.T[hand]) / 2
            ps.ik2(upper, fore, hand, t, pole)
            ps.rotate(hand, turn @ ps.R[hand].T)
            rows[i] = ps.to_row()
    A.unwrap_euler(rows)
    if closed:
        rows[-1] = [list(b) for b in rows[0]]
    return rows


# ---------------------------------------------------------------- generic edits

def ground_lock(build, rows, hop=None):
    """In place: each frame's lowest point on the floor (lifted out of it, or brought down from the air: a fall
    happens on the ground). hop: per frame, the height its lowest point may keep above the floor (a knock-up)."""
    for i, r in enumerate(rows):
        y = Pose(build, r).lowest()[0]          # > 0 under the floor, < 0 in the air
        allow = hop[i] if hop is not None else 0.0
        target = -max(CLEAR, min(-y, allow)) if y < -CLEAR else -CLEAR
        d = y - target
        for j in build.tops:
            r[j - 1][7] -= d
    return rows


def lift_only(build, rows, loop=False):
    """In place: lifted where a part is under the floor (smoothed), never lowered."""
    n, closed = cycle(rows, loop)
    need = smooth_up([max(0.0, Pose(build, r).lowest()[0] + CLEAR) for r in rows[:n]], loop)
    for r, d in zip(rows[:n], need):
        for j in build.tops:
            r[j - 1][7] -= d
    if closed:
        rows[-1] = [list(b) for b in rows[0]]
    return rows


def ease_in(rows, start, k):
    """In place: the first k frames turn from `start` into the animation (frame 0 is `start` itself)."""
    for f in range(min(k, len(rows))):
        rows[f] = blend(start, rows[f], ease(f / k))
    return rows


def ease_tail(rows, end, k):
    """The frames plus k more that turn from the last frame into `end` (the last one is `end` itself)."""
    last = rows[-1]
    return rows + [blend(last, end, ease(i / k)) for i in range(1, k + 1)]


def collapse(start, lie, fc, land=None):
    """A faint without the knockdown's flight: from `start` a small stagger (ticks 0-3), a fall that speeds up like a
    drop into the lying pose `lie` (landing on tick `land`, default 55 % of the slot), a small bounce, then still."""
    land = land or round(0.55 * fc)
    rows = []
    for f in range(fc):
        if f <= 3:
            w = 0.08 * f / 3
        elif f <= land:
            x = (f - 3) / (land - 3)
            w = 0.08 + 0.92 * x * x
        else:
            w = 1.0 - (0.06 * math.sin(math.pi * (f - land) / 4) if f - land <= 4 else 0.0)
        rows.append(blend(start, lie, w))
    return rows


def pin(rows, start=None, end=None, k=4):
    """In place: the first frame is `start` exactly and the next k-1 turn from it into the animation; likewise the last
    frame `end` (the game switches animations without blending: the idle's own corrected first frame on both sides
    keeps the switch from snapping)."""
    n = len(rows)
    for f in range(min(k, n)):
        if start is not None:
            rows[f] = blend(start, rows[f], ease(f / k))
    for f in range(min(k, n)):
        if end is not None:
            rows[n - 1 - f] = blend(end, rows[n - 1 - f], ease(f / k))
    return rows


def near(build, a, c, tol=4.0):
    pa = np.concatenate(list(Pose(build, a).points().values()))
    pc = np.concatenate(list(Pose(build, c).points().values()))
    return float(np.abs(pa - pc).max()) <= tol


def retime(rows, n_out):
    """Frames resampled to n_out (turns by slerp)."""
    n = len(rows)
    out = []
    for i in range(n_out):
        x = i * (n - 1) / max(1, n_out - 1)
        f = min(n - 2, int(x))
        out.append(blend(rows[f], rows[f + 1], x - f) if n > 1 else rows[0])
    return out


# ---------------------------------------------------------------- Infermon lying down

def infe_lie(build, idle, drop=None, splay=0.25, head=14.0, roll=0.0):
    """Infermon's lying pose from an idle frame: the body lowered onto its belly (drop: how far; default: until the
    belly is on the floor) and rolled `roll` degrees onto its side, each foot planted where it stood, pushed `splay`
    of the drop out from the body (the legs spread as it settles; damped-least-squares IK, dw1_new_species.foot_ik),
    the head turned down `head` degrees."""
    ps = Pose(build, idle)
    chains = NS.foot_chains(build.skel, idle)
    feet = {leaf: ps.T[leaf].copy() for _, leaf in chains}
    body = build.tops[0]
    limb = {b for ch, leaf in chains for b in ch + [leaf]}
    trunk = [b for b in build.verts if b not in limb]
    if drop is None:
        drop = -ps.lowest(trunk)[0] - CLEAR
    row = [list(v) for v in idle]
    for j in build.tops:
        row[j - 1][7] += drop
    ps2 = Pose(build, row)
    if roll:
        ps2.rotate(body, axis_rot([0, 0, 1.0], math.radians(roll)))
        row = ps2.to_row()
        low = Pose(build, row).lowest(trunk)[0]
        for j in build.tops:
            row[j - 1][7] -= low + CLEAR
        ps2 = Pose(build, row)
    neck = next((c for c in build.kids[body] if c in build.verts and c not in limb), None)
    if neck is not None and head:
        ps2.rotate(neck, axis_rot([1.0, 0, 0], math.radians(head)))   # the front (-z) down
    row = ps2.to_row()
    centre = ps.T[body]
    targets = []
    for _, leaf in chains:
        out = feet[leaf] - centre
        out[1] = 0
        out = out / (np.linalg.norm(out) or 1)
        t = feet[leaf] + out * drop * splay
        targets.append(t)
    rows = [row]
    NS.foot_ik(rows, [targets], build.skel, chains, iters=40, damp=8.0, step=0.25)
    return rows[0], chains, targets


# ---------------------------------------------------------------- output

def write_frames(path, build, rows, roots, loop, note, slot):
    for fr in rows:
        for b in fr:
            if any(abs(s - 4096) > 1 for s in b[:3]):
                raise SystemExit(f"{path}: a frame with scale (a frames file has none)")
    doc = {"_comment": (f"{note} (glb_round1_fixes.py, slot {slot:#04x}): for dw1_new_species.py --slot-frames. Per tick, "
                        "per bone 1..n-1 of the build's skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; "
                        "offset from the parent bone); scale 4096. root: per tick bone 0's [rx, ry, rz, x, y, z]."),
           "stem": build.stem, "bone_count": build.n, "skeleton": [list(x) for x in build.skel], "loop": bool(loop)}
    frames = [[[round(v, 1) for v in b[3:9]] for b in fr] for fr in rows]
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc),
             ' "root": [', ",\n".join("  " + json.dumps([round(v, 1) for v in r]) for r in roots), ' ],',
             ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{path}: {len(rows)} frames{' (loop)' if loop else ''}")


def depth_report(build, rows):
    ys = [Pose(build, r).lowest()[0] for r in rows]
    return f"lowest point {max(ys):+.0f} (+ = under the floor), highest lowest point {min(ys):+.0f}"


# ---------------------------------------------------------------- per species

def main():
    a = sys.argv[1:]
    getup_dir = a[a.index("--getup") + 1] if "--getup" in a else None
    getup_slot = int(a[a.index("--getup-slot") + 1], 0) if "--getup-slot" in a else None
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    a = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] not in ("--getup", "--getup-slot", "--only"))]
    if len(a) != 2:
        sys.exit("usage: glb_round1_fixes.py <live species dir> <out dir> [--getup DIR --getup-slot SLOT] [--only NAME,...]")
    b = Build(a[0])
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    stem = b.stem.lower()
    made = {}

    def want(name):
        return only is None or name in only

    def emit(name, slots, rows, roots, loop, note, keep=()):
        # last: a frame still under the floor (the eased ends blend toward the uncorrected neighbours) is lifted by
        # itself; a one-shot's first and last frames stay as pinned, and the frames in `keep` as they are
        n = len(rows)
        need = [0.0 if f in keep else max(0.0, Pose(b, r).lowest()[0] + CLEAR) for f, r in enumerate(rows)]
        if not loop:
            need[0] = need[-1] = 0.0
        need = smooth_up(need, loop, reach=1, blur=1)
        if not loop:
            need[0] = need[-1] = 0.0
        for f in keep:
            need[f] = 0.0
        for f in range(n):
            if need[f] > 0.5:
                for j in b.tops:
                    rows[f][j - 1][7] -= need[f]
        p = out / f"{stem}_{name}.frames.json"
        write_frames(p, b, rows, roots, loop, note, slots[0])
        print(f"   {name}: {depth_report(b, rows)}")
        for s in slots:
            made[f"{s:#04x}"] = str(p)

    idle = b.slot(0)[0][0]
    bidle = b.slot(0x21)[0][0]

    def same_len_roots(slot, n):
        r = b.slot(slot)[1]
        return r + [r[-1]] * (n - len(r))

    # 0x0B / 0x2A: into the idle (and from it where they start elsewhere). The last k_out frames turn into the idle's
    # first frame, so the sound cues stay where they are; Diaboromon's (DIAB) instead gets them as an added tail: his
    # roof scene switches from 0x0B to the breathing loop 0x14 on tick 44, which must stay the cheer pose (the
    # builder re-times the cues to the longer slot: his cry moves from tick 21 to 26)
    def cheer(slot, start, end, k_in, k_out, extend):
        rows, roots, fc, _ = b.slot(slot)
        d0 = max(abs(x - y) for p, q in zip(rows[0], start) for x, y in zip(p[3:9], q[3:9]))
        if k_in and d0 > 2:
            ease_in(rows, start, k_in)
        if extend:
            rows = ease_tail(rows, end, k_out)
        else:
            n = len(rows)
            for i in range(k_out):
                f = n - k_out + i
                rows[f] = blend(rows[f], end, ease((i + 1) / k_out))
        return rows, same_len_roots(slot, len(rows))

    diab = b.stem in ("DIAB", "DIAX")
    idle_n, bidle_n = idle, bidle   # the idle's first frame as the fixes leave it (Diaboromon's claws lifted)
    if diab:
        arms, legs, body = diab_bones(b)
        r0, _, _, lp = b.slot(0)
        ground_limbs(b, r0, lp, arms, legs, body)
        plant_hands(b, r0, lp, arms, legs)
        idle_n = r0[0]
        bidle_n = idle_n if b.mmd.anim.table[0x21] == b.mmd.anim.table[0] else bidle

    def alone(row):   # one frame corrected by itself (no smoothing from its neighbours)
        if not diab:
            return row
        r = [[list(v) for v in row]]
        ground_limbs(b, r, False, arms, legs, body)
        return r[0]

    shared_0b = b.mmd.anim.table[0x0B] == b.mmd.anim.table[0x2A]
    if want("cheer"):
        rows, roots = cheer(0x0B, idle_n, idle_n, 5, 10, b.stem == "DIAB")
        built = [[list(v) for v in r] for r in rows]
        if diab:
            ground_limbs(b, rows, False, arms, legs, body)
        lift_only(b, rows)
        pin(rows, idle_n, idle_n)
        if diab:
            ground_limbs(b, rows, False, arms, legs, body)
            rows[0], rows[-1] = [list(v) for v in idle_n], [list(v) for v in idle_n]
        keep = ()
        if b.stem == "DIAB":   # the roof scene: ticks 5-44 exactly as built (at most 3 under the floor there)
            keep = range(5, b.slot(0x0B)[2])
            for f in keep:
                rows[f] = built[f]
        emit("praise", [0x0B, 0x2A] if shared_0b else [0x0B], rows, roots, False,
             f"{b.meta['name']}'s praise / pet (slot 0x0B{' and victory 0x2A' if shared_0b else ''}): the cheer, eased "
             "from the idle and back into the idle's first frame " + ("over 10 added ticks (ticks 5-%d as built: the roof "
             "scene's switch to 0x14 on tick 44)" % (b.slot(0x0B)[2] - 1) if b.stem == "DIAB" else "over its last 10 ticks"), keep)
        if not shared_0b:
            rows, roots = cheer(0x2A, bidle_n, bidle_n, 5, 10, False)
            lift_only(b, rows)
            pin(rows, bidle_n, bidle_n)
            emit("victory", [0x2A], rows, roots, False,
                 f"{b.meta['name']}'s victory (slot 0x2A): eased from the battle idle and back into it over its last 10 ticks")

    # 0x2B faint: from the battle idle into the knockdown's last (lying) pose, on the ground
    faint_end = None
    if want("faint") and b.stem != "INFE":
        rows0, roots, fc, _ = b.slot(0x2B)
        lie = [list(map(list, r)) for r in rows0[-1:]]
        if diab:
            ground_limbs(b, lie, False, arms, legs, body)
        ground_lock(b, lie)
        rows = collapse(bidle_n, lie[0], fc)
        if diab:
            ground_limbs(b, rows, False, arms, legs, body)
        ground_lock(b, rows)
        pin(rows, bidle_n, None, 3)
        if diab:
            ground_limbs(b, rows, False, arms, legs, body)
            rows[0] = [list(v) for v in bidle_n]
        faint_end = rows[-1]
        emit("faint", [0x2B], rows, roots, False,
             f"{b.meta['name']}'s faint (0x2B): a stagger, then a fall from the battle idle into the knockdown's last (lying) "
             "pose, landing at 55 % with a small bounce; its lowest point on the floor (the knockdown's flight and the "
             "lying frame it began with are gone)")

    # 0x2C get up: the glTF's bd03 from the faint's last pose to the battle idle
    if want("getup") and b.stem != "INFE":
        if not getup_dir:
            sys.exit("the get-up needs --getup <scratch build dir> --getup-slot <slot>")
        g = Build(getup_dir)
        if g.skel != b.skel or g.mmd.tmd.build() != b.mmd.tmd.build():
            sys.exit(f"{getup_dir}: not a build of the same model")
        rows = g.slot(getup_slot)[0]
        if faint_end is None:
            faint_end = b.slot(0x2B)[0][-1]
        if diab:
            ground_limbs(b, rows, False, arms, legs, body)
        ground_lock(b, rows)
        ease_in(rows, faint_end, 5)
        rows = ease_tail(rows, bidle_n, 6)
        lift_only(b, rows)
        pin(rows, faint_end, bidle_n, 3)
        if diab:
            ground_limbs(b, rows, False, arms, legs, body)
            rows[0], rows[-1] = [list(v) for v in faint_end], [list(v) for v in bidle_n]
        r0 = b.slot(0x2C)[1]   # the template's root motion of the get-up, spread over the new length
        roots = [r0[min(len(r0) - 1, round(i * (len(r0) - 1) / max(1, len(rows) - 1)))] for i in range(len(rows))]
        emit("getup", [0x2C], rows, roots, False,
             f"{b.meta['name']}'s get-up (0x2C): the glTF's own bd03 at its speed (a scratch build's slot {getup_slot:#04x}), "
             "from the faint's last pose, eased into the battle idle; on the floor; the template slot's root motion over its length")

    if b.stem == "KERA":
        if want("hit_front"):
            rows, roots, fc, _ = b.slot(0x28)
            hop = [40.0 * math.sin(math.pi * min(1.0, i / 10)) if i <= 10 else 0.0 for i in range(len(rows))]
            ground_lock(b, rows, hop)
            ease_in(rows, bidle, 2)
            emit("hit_front", [0x28], rows, roots, False,
                 "Keramon's hit from the front (0x28): a short knock-up (at most 40 units, over 10 ticks), then on the floor "
                 "(was 80-250 units up for 37 ticks)")
        if want("sleep"):
            rows, roots, fc, _ = b.slot(0x09)
            lift_only(b, rows)
            pin(rows, idle, None, 3)
            emit("sleep", [0x09], rows, roots, False, "Keramon's sleep (0x09): lifted where a part went under the floor")

    if diab:
        if want("claws"):
            # the condition loop is stored once for 0x0E-0x12 and the low-HP battle idle 0x22; the idle for 0x21
            groups = {}
            for s in (0x00, 0x01, 0x0E, 0x0F, 0x10, 0x11, 0x12, 0x22, 0x13, 0x0C, 0x19, 0x15, 0x1B, 0x29, 0x21,
                      0x05, 0x07, 0x08, 0x09, 0x0A, 0x0D, 0x16, 0x17, 0x18, 0x28):
                if s < len(b.mmd.anim.table) and b.mmd.anim.table[s] is not None:
                    groups.setdefault(b.mmd.anim.table[s], []).append(s)
            names = {0x00: "idle", 0x01: "idle2", 0x0E: "condition", 0x13: "unhappy", 0x0C: "scold", 0x19: "scold_flag",
                     0x15: "trn15", 0x1B: "treadmill", 0x29: "hit_back", 0x07: "unhappy_gesture", 0x08: "eat",
                     0x0A: "toilet", 0x0D: "refuse", 0x05: "happy", 0x09: "sleep", 0x16: "brain", 0x17: "trn17", 0x18: "trn18", 0x28: "hit_front"}
            for blob_i, slots in groups.items():
                lead = min(slots)
                rows, roots, fc, loop = b.slot(lead)
                before = max(Pose(b, r).lowest()[0] for r in rows)
                if before <= 2:
                    continue
                orig = b.slot(lead)[0]
                ground_limbs(b, rows, loop, arms, legs, body)
                if lead in (0x00, 0x01):
                    plant_hands(b, rows, loop, arms, legs)
                at_idle0, at_idle1 = near(b, orig[0], idle), near(b, orig[-1], idle)
                # a slot that starts (ends) on the idle starts (ends) on the corrected idle: its first (last) 6 frames turn
                # from it, a second pass lifts what that blend put back under the floor, and the end frame is the
                # corrected idle exactly (a loop: both ends, so it stays closed). Others keep their own corrected ends.
                s0 = idle_n if at_idle0 else None
                s1 = idle_n if (at_idle1 if not loop else at_idle0) else None
                if s0 is not None or s1 is not None:
                    pin(rows, s0, s1, 6)
                    ground_limbs(b, rows, loop, arms, legs, body)
                    if s0 is not None:
                        rows[0] = [list(v) for v in s0]
                    if s1 is not None:
                        rows[-1] = [list(v) for v in s1]
                emit(f"{names.get(lead, f'slot{lead:02x}')}_ground", sorted(slots), rows, roots, loop,
                     f"{b.meta['name']}'s slot {lead:#04x}" + (f" (also {', '.join(f'{s:#04x}' for s in sorted(slots) if s != lead)})" if len(slots) > 1 else "")
                     + f": no claw or foot under the floor (was {before:.0f} under): hands tipped up, arms and legs lifted by IK")
        if want("muscle"):
            techs = [int(t) for t in b.meta["techs"]]
            if 0x29 in techs:
                slot = 0x2E + techs.index(0x29)
                fc = b.slot(slot)[2]
                rows, _ = cheer(0x0B, bidle_n, bidle_n, 5, 10, False)
                rows = retime(rows, fc)
                ground_limbs(b, rows, False, arms, legs, body)
                pin(rows, bidle_n, bidle_n)
                ground_limbs(b, rows, False, arms, legs, body)
                rows[0], rows[-1] = [list(v) for v in bidle_n], [list(v) for v in bidle_n]
                emit("muscle_charge", [slot], rows, b.slot(slot)[1], False,
                     f"{b.meta['name']}'s Muscle Charge (slot {slot:#04x}): his victory flex (slot 0x0B, eased in and out of the "
                     f"battle idle) at the tech's length (was a pop on the first tick, then still)")

    if b.stem == "INFE":
        lie, chains, targets = infe_lie(b, idle)
        if want("sleep"):
            rows0, roots, fc, _ = b.slot(0x09)
            idle_rows = b.slot(0)[0]
            t0, t1 = 10, 32
            rows = []
            for f in range(fc):
                base = idle_rows[min(f, t0) % len(idle_rows)]
                rows.append(blend(base, lie, ease((f - t0) / (t1 - t0))) if f > t0 else [list(x) for x in base])
            lift_only(b, rows)
            pin(rows, idle, None, 3)
            emit("sleep", [0x09], rows, [[0.0] * 6] * len(rows), False,
                 "Infermon's sleep (0x09): the idle, then (ticks 10-32) the body lowered onto its belly, feet planted and "
                 "the legs splaying, the head down; held still from tick 32 (no scale: the legs stay whole)")
        if want("faint"):
            lie_f, _, _ = infe_lie(b, idle, splay=0.4, head=24.0, roll=14.0)
            rows0, roots, fc, _ = b.slot(0x2B)
            rows = []
            for f in range(fc):   # a stagger back (ticks 0-5), the collapse with a small bounce (5-16), still
                if f <= 5:
                    w = 0.15 * math.sin(math.pi * f / 5)
                    rows.append(blend(bidle, lie_f, w))
                else:
                    x = (f - 5) / 9
                    w = 1.0 if x >= 1 else x * x * (1.8 - 0.8 * x)
                    w = min(w, 1.0) - (0.06 * math.sin(math.pi * (f - 14) / 4) if 14 <= f <= 18 else 0.0)
                    rows.append(blend(bidle, lie_f, min(1.0, w)))
            lift_only(b, rows)
            ground_lock(b, rows)
            pin(rows, bidle, None, 3)
            emit("faint", [0x2B], rows, roots, False,
                 "Infermon's faint (0x2B): a stagger, then it collapses onto its belly, rolled a little onto its side, legs "
                 "splayed and the head down, with a small bounce; on the floor; no scale")
            faint_end = rows[-1]
        if want("getup"):
            fc = 35
            end = faint_end if faint_end is not None else lie
            rows = []
            for f in range(fc):   # a push (ticks 0-6), up (6-24), settle (24-34)
                if f <= 6:
                    w = 0.08 * math.sin(math.pi * f / 12)
                else:
                    w = 0.08 + 0.92 * ease((f - 6) / 18) if f <= 24 else 1.0
                rows.append(blend(end, bidle, min(1.0, w)))
            lift_only(b, rows)
            pin(rows, end, bidle, 3)
            emit("getup", [0x2C], rows, b.slot(0x2C)[1], False,
                 "Infermon's get-up (0x2C): from its lying pose (the faint's last frame) pushed up onto its legs into the "
                 "battle idle; on the floor")
    (out / f"{stem}_slots.json").write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8")
    print(f"{out / f'{stem}_slots.json'}: " + ",".join(f"{s}={Path(p).name}" for s, p in sorted(made.items())))


if __name__ == "__main__":
    main()
