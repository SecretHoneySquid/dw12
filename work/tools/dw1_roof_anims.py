# Writes Diaboromon's roof animations (File City's plaza, from 9 tower wins) as frames files for dw1_new_species.py --anim-frames: a seamless puppet-sway loop, or (--breathe) a breathing loop in his victory pose that starts on its last frame, posed on his built model's skeleton (bone turns and two-bone IK).
#   python -P -E dw1_roof_anims.py <built species dir, e.g. work/out/species/DIAB> <out .frames.json> [--breathe] [--ticks N]
# The breathing (the user, 2026-10-21: his victory animation froze at its end; "have the idle up and down 'breathing'
# animation while in victory pose"): a 32-tick breath (--ticks) from the victory animation's (slot 0x0B) last frame,
# which is the loop's first and last frame exactly, so the roof scene can switch to it on that tick with no jump.
# The sway (the user's pick of 2026-10-21, draft C of work/out/city_corruption/watcher/v2 without its head snap):
# hunched forward, head and arms hanging limp, swaying side to side as if on strings (40 ticks a sway at 20 ticks a
# second; the head and arms lag the body, the hands bob on the strings at twice the sway), his feet planted, no root
# motion. The loop closes on itself: the file's last frame equals its first. Poses are built in model space (DW1 axes:
# x right, y down, he faces -z) from the idle animation's first frame of the built MMD, so the file matches that build's
# skeleton (dw1_new_species.py checks the bone count and parents). numpy.
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402

Z, X, Y = np.array([0, 0, 1.0]), np.array([1.0, 0, 0]), np.array([0, 1.0, 0])
# DIAB's bones (dw1_new_species.py's final skeleton for diablomon.glb on SkullGreymon): 1 hip, 3 belly, 24 chest,
# 5 head; arms: shoulder plate 6 / 12, upper arm 7 / 13, forearm 8 / 14, hand 9 / 15, claw fan 10 / 16, single claw
# 11 / 17 (+x side first); legs: thigh 20 / 23, shin 21 / 18, foot 22 / 19
HIP, BELLY, CHEST, HEAD = 1, 3, 24, 5
ARMS = ((6, 7, 8, 9, 10, 11, 1), (12, 13, 14, 15, 16, 17, -1))
LEGS = ((20, 21, 22, 1), (23, 18, 19, -1))


def rot_to(a, b):
    """Smallest rotation turning direction a onto b."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v, c = np.cross(a, b), float(np.dot(a, b))
    if c < -0.999999:
        axis = np.cross(a, X) if abs(a[0]) < 0.9 else np.cross(a, Y)
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def axis_rot(axis, deg):
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    a = math.radians(deg)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K


def slerp_dir(a, b, k):
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    th = math.acos(float(np.clip(np.dot(a, b), -1, 1)))
    if th < 1e-6:
        return a
    return (math.sin((1 - k) * th) * a + math.sin(k * th) * b) / math.sin(th)


class Rig:
    """World rotation and origin of every bone of the built model, posed from one tick of one of its animations
    (default: the idle's first frame; tick None: the animation's last tick); turns move a bone and everything under
    it about the bone's own origin."""

    def __init__(self, species_dir, slot=0, tick=0):
        d = Path(species_dir)
        meta = json.loads(next(d.glob("*.json")).read_text())
        self.stem, self.skel, self.n = meta["stem"], [tuple(x) for x in meta["skeleton"]], meta["bone_count"]
        self.mmd = M.Mmd.parse((d / f"{self.stem}.MMD").read_bytes())
        vals = A.play(self.mmd.anim.anims[self.mmd.anim.table[slot]], self.n,
                      ticks=None if tick is None else tick + 1, keep_root=True)[-1]
        self.values = [[float(x) for x in v[3:9]] for v in vals[1:]]   # that tick's frame values, bones 1..n-1
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                              for v in vals[1:]]
        mats = M.world_matrices(self.skel, pose)
        self.R = [np.array(r, float) for r, _ in mats]
        self.T = [np.array(t, float) for _, t in mats]
        self.kids = {b: [c for c, (_, p) in enumerate(self.skel) if p == b] for b in range(len(self.skel))}
        self._tip = {}

    def copy(self):
        c = object.__new__(Rig)
        c.__dict__.update(self.__dict__)
        c.R, c.T = [x.copy() for x in self.R], [x.copy() for x in self.T]
        return c

    def tip(self, b):
        """The bone's mesh centroid in its own frame: the way it points."""
        if b not in self._tip:
            o = self.skel[b][0]
            ob = self.mmd.tmd.objects[o]
            vs = np.array([struct.unpack_from("<3h", self.mmd.tmd.vpool, (ob["v_index"] + j) * 8) for j in range(ob["nv"])],
                          float)
            self._tip[b] = vs.mean(0)
        return self._tip[b]

    def subtree(self, b):
        out, todo = [], [b]
        while todo:
            x = todo.pop()
            out.append(x)
            todo += self.kids[x]
        return out

    def rotate(self, b, Q):
        o = self.T[b].copy()
        for x in self.subtree(b):
            self.R[x] = Q @ self.R[x]
            self.T[x] = Q @ (self.T[x] - o) + o

    def aim(self, b, child, direction):
        self.rotate(b, rot_to(self.T[child] - self.T[b], direction))

    def aim_point(self, b, local_p, direction):
        self.rotate(b, rot_to(self.R[b] @ np.asarray(local_p, float), direction))

    def ik(self, a, b, c, target, pole):
        """Joints a -> b -> c: c on the target (or as near as the chain reaches), b bent toward the pole."""
        s0 = self.T[a].copy()
        l1, l2 = np.linalg.norm(self.T[b] - self.T[a]), np.linalg.norm(self.T[c] - self.T[b])
        d = np.asarray(target, float) - s0
        dist = max(min(np.linalg.norm(d), (l1 + l2) * 0.999), abs(l1 - l2) * 1.001)
        dn = d / np.linalg.norm(d)
        along = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
        h = math.sqrt(max(0.0, l1 * l1 - along * along))
        pv = np.asarray(pole, float) - np.dot(pole, dn) * dn
        pv = pv / (np.linalg.norm(pv) or 1)
        self.aim(a, b, s0 + dn * along + pv * h - s0)
        self.aim(b, c, s0 + dn * dist - self.T[b])

    def translate(self, d):
        self.T = [t + np.asarray(d, float) for t in self.T]

    def frame(self):
        """DW1 frame values per bone 1..n-1: [rx, ry, rz] (RotMatrix angles, 4096 a turn) + offset from the parent."""
        out = []
        for b in range(1, len(self.skel)):
            p = self.skel[b][1]
            Rp, Tp = (np.eye(3), np.zeros(3)) if p <= 0 else (self.R[p], self.T[p])
            rl, tl = Rp.T @ self.R[b], Rp.T @ (self.T[b] - Tp)
            sy = max(-1.0, min(1.0, rl[0][2]))
            ry = math.asin(sy)
            if abs(math.cos(ry)) > 1e-6:
                rx, rz = math.atan2(-rl[1][2], rl[2][2]), math.atan2(-rl[0][1], rl[0][0])
            else:
                rx, rz = math.atan2(rl[2][1], rl[1][1]), 0.0
            f = A.TURN / (2 * math.pi)
            out.append([rx * f, ry * f, rz * f] + [float(v) for v in tl])
        return out


def sway(base, t, period=40.0, ticks=80):
    """One tick of the puppet sway: the body rolls and turns a little side to side on its hips (the legs stay), the
    head and the hanging arms lag it, the hands bob on their strings at twice the sway; a slow drift over the whole
    loop on the head so two sways are not the same."""
    r = base.copy()
    s = math.sin(2 * math.pi * t / period)
    s_lag = math.sin(2 * math.pi * (t - 5) / period)
    drift = math.sin(2 * math.pi * t / ticks)
    # hunched: hip -> chest 24 degrees forward of upright, rolled / turned with the sway (belly: the legs stay)
    lean = math.radians(24)
    r.rotate(HIP, rot_to(r.T[CHEST] - r.T[HIP], [0.0, -math.cos(lean), -math.sin(lean)]))
    r.rotate(BELLY, axis_rot(Z, 9 * s))
    r.rotate(BELLY, axis_rot(Y, 4 * s))
    r.translate(np.array([0.0, -300.0, 55.0]) - r.T[HIP])
    for th, sh, ft, side in LEGS:   # feet planted, knees out
        r.ik(th, sh, ft, np.array([side * 165.0, -14.0, 70.0]), np.array([side * 0.9, -0.1, -0.45]))
        r.R[ft] = base.R[ft].copy()   # soles as in the idle frame (the foot has no children)
    for pl, _, _, _, _, _, side in ARMS:   # shoulder plates sagging a little
        r.rotate(pl, axis_rot(Z, side * 6))
    bob = 18 * math.sin(4 * math.pi * (t - 8) / period)
    for pl, ua, fa, hd, c1, c2, side in ARMS:   # arms hanging, swinging after the body
        r.ik(ua, fa, hd, np.array([side * 175.0 + 70 * s_lag, -95.0 + bob, -250.0]),
             np.array([side * 0.6, -0.3, 0.6]))
        dangle = np.array([0.15 * s_lag, 1.0, -0.15])
        for b in (hd, c1, c2):
            r.aim_point(b, r.tip(b), dangle)
    hang = np.array([0.12 * s_lag + 0.05 * drift, 0.8, -0.58])
    r.aim_point(HEAD, r.tip(HEAD), hang)
    hd_dir = r.R[HEAD] @ r.tip(HEAD)
    r.rotate(HEAD, axis_rot(hd_dir / np.linalg.norm(hd_dir), 14 * s_lag + 6 * drift))
    return r


def breathe(base, t, period=32.0):
    """One tick of breathing in his victory pose (base: the last frame of his victory animation, slot 0x0B): each
    breath the body rises a little on its planted legs, the belly and chest lift back, the shoulder plates and the
    raised arms on them lift, and the head stays nearly level. Every part follows b = sin / 2: the base pose is the
    middle of the breath, so tick 0 is that pose itself, already moving (the switch from the still-moving victory
    animation shows neither a jump nor a stop)."""
    r = base.copy()
    b = math.sin(2 * math.pi * t / period) / 2
    feet = {ft: base.T[ft].copy() for _, _, ft, _ in LEGS}
    r.translate(np.array([0.0, -10.0 * b, 0.0]))   # up (y points down)
    r.rotate(BELLY, axis_rot(X, -2.5 * b))          # back (he faces -z)
    r.rotate(CHEST, axis_rot(X, -1.5 * b))
    for pl, ua, _, _, _, _, side in ARMS:
        r.rotate(pl, axis_rot(Z, -side * 4.0 * b))   # the outer edge up (the sway's sag the other way)
        r.rotate(ua, axis_rot(Z, -side * 2.0 * b))
    r.rotate(HEAD, axis_rot(X, 3.0 * b))
    for th, sh, ft, _ in LEGS:   # feet back where they were, knees bent the way they were
        knee = base.T[sh] - (base.T[th] + base.T[ft]) / 2
        r.ik(th, sh, ft, feet[ft], knee)
        r.R[ft] = base.R[ft].copy()
    return r


def main():
    a = sys.argv[1:]
    kind = "breathe" if "--breathe" in a else "sway"
    ticks = int(a[a.index("--ticks") + 1]) if "--ticks" in a else (32 if kind == "breathe" else 80)
    a = [x for i, x in enumerate(a) if x != "--breathe" and x != "--ticks" and (i == 0 or a[i - 1] != "--ticks")]
    if len(a) < 2:
        sys.exit("usage: dw1_roof_anims.py <built species dir> <out .frames.json> [--breathe] [--ticks N]")
    if kind == "sway":
        base = Rig(a[0])
        frames = [sway(base, t % ticks, ticks=ticks).frame() for t in range(ticks + 1)]   # last = first: closes
        note = "Diaboromon's roof sway"
    else:
        base = Rig(a[0], slot=0x0B, tick=None)
        frames = [breathe(base, t, period=ticks).frame() for t in range(ticks + 1)]
        frames[0] = frames[-1] = base.values   # exactly the victory animation's last frame (no float noise)
        note = "Diaboromon breathing in his victory pose (from the last frame of slot 0x0B, to follow it)"
    doc = {"_comment": (f"{note} (dw1_roof_anims.py): a loop for dw1_new_species.py --anim-frames. Per "
                        "tick, per bone 1..n-1 of the build's skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a "
                        "turn; offset from the parent bone); scale 4096, the root still. loop: the last frame equals the "
                        "first."),
           "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": True,
           "frames": [[[round(v, 1) for v in b] for b in f] for f in frames]}
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in ("_comment", "stem", "bone_count", "skeleton", "loop")),
             ' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]), ' ]', '}']
    Path(a[1]).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{a[1]}: {len(frames)} frames ({ticks}-tick loop), {base.n - 1} bones, {Path(a[1]).stat().st_size} B")


if __name__ == "__main__":
    main()
