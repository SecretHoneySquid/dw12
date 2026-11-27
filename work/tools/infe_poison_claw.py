# Infermon's Poison Claw (tech 0x25, slot 0x32) as a strike with his front-left leg (agent X, 2026-11-20). The user, on
# the built slot (tech_clips 0x25=102: the glTF's ba02@0-20 rear-up, on Kuwagamon's 150-unit lunge): "poison claw on
# infermon looks a bit odd, it doesnt hit with the arm but kind of with the head while the arms go backwards."
#   py -3.11 -P -E work/tools/infe_poison_claw.py make  [--species-dir DIR] [--out FILE]
#   py -3.11 -P -E work/tools/infe_poison_claw.py check [--species-dir DIR] [--out FILE]
# make writes work/species/infe_poison_claw.frames.json (dw1_new_species.py --slot-frames format; species.json INFE
# "slot_frames" 0x32), posed on the build's skeleton from its battle stance (0x21 tick 0; work/out/species/INFE).
# check puts the file through the builder's encoder and mouth pass over the build's own 0x32 (as species_slot_splice.py
# does), plays it as the game would and prints the length, the strike (fastest tick), the claw's place per tick, how
# far the five planted feet slide, the depth under the floor, the largest per-tick turn, the jaw and the size.
#
# The motion (19 ticks = the slot's and Kuwagamon's 0x32; the effect's first hit is frame 6 = tick 5, tech_hits.json
# 0x25, and Kuwagamon's fastest moment is tick 5: the claw lands on tick 5):
# - t0: the battle stance exactly.
# - Wind-up t1-t3: the front-left leg lifts off and rises high beside the head, the femur up, the claw hooked forward
#   over it (poised); the body draws back a little (the root 10 units back), rears 6 degrees, rolls off the lifted leg
#   and turns its left shoulder back.
# - Strike t3-t5: the leg chops forward and down (t4: the claw high in front of the face, 40 % of the way), the claw
#   landing on the floor in front of the face and to his left on tick 5 (the fastest tick), spikes first; the body
#   drops into it (nose down 3.5 degrees, the left shoulder forward, the root 24 units forward).
# - Rake t5-t9: the claw drags 45 units back toward him on the floor, the body following through.
# - Recovery t9-t14: the claw lifts, swings back in an arc and sets down on its own spot of the battle stance on t14;
#   the body settles (the root back to 0) and the battle stance holds exactly from t17.
# - The head stays level: the neck takes back 85 % of the body's turn, the head dips 3 degrees into the strike.
# - The other five feet stay on their spots on the floor (dw1_new_species.foot_ik; their targets are world points
#   minus the root track, so the body's small lunge does not slide them).
# - No root lunge of Kuwagamon's 150 units (the file's own root track: 25 forward at most, back to 0): with all feet
#   planted his legs would have swept back under him (the user's "arms go backwards").
# - The jaw stays at the stance's: the builder's mouth pass ("tech": open on the template's cry, frame 7) opens it.
# numpy.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_new_species as NS  # noqa: E402
import glb_round3_fixes as R3  # noqa: E402
from glb_round1_fixes import Build, Pose, axis_rot, rot_to  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SLOT, TICKS, STRIKE = 0x32, 19, 5
OUT = ROOT / "work/species/infe_poison_claw.frames.json"
X, Y, Z = np.eye(3)
# Bones by mesh object (glTF chr627): body 0 (the spiked capsule, the top bone), neck 1 / 2, skull 3, jaw 4.
INFE_OBJ = {"body": 0, "neck": 1, "neck2": 2, "skull": 3, "jaw": 4}
LEG = "LF"                # the striking leg (his front left: the near side in anim_gif.py's 3/4 and side views)
CLAW_Y = -1.0             # the claw's lowest point on the floor while it is down (the stance feet rest at -0.7 .. -1.5)
CLEAR = 4.0               # the claw at least this far above the floor while it is in the air
SETTLE = 17               # the battle stance exactly from here
# the file's encoder precision (the walks' too, glb_round3_fixes.TOL): at rot 2 / loc 1 the planted feet strayed up to
# 4.2 units and a pad went 2.4 under the floor; at rot 1 / loc 0.5, 2.2 and 1.9 (the source: 0.5 and none)
TOL = {"rot": 1, "loc": 0.5}
PLANT_LIFT = 1.5          # planted pads this far up from t2 to t15 (eased): the encoding's last unit stays above the floor

# curves: (tick, value), cubic Hermite through the keys (no stop at each key); flat outside
K_ROOT_Z = [(0, 0), (1, 3), (2, 8), (3, 10), (4, 5), (5, -18), (6, -24), (8, -24), (10, -22), (13, -10), (15, -2.5),
            (17, 0)]                                                   # + back, - forward (the entity, world)
K_PITCH = [(0, 0), (1, -2), (2, -5), (3, -6), (4, -2), (5, 3), (6, 3.5), (9, 2.5), (12, 1), (15, 0.2), (17, 0)]
K_ROLL = [(0, 0), (1, -1.5), (2, -3.5), (3, -4), (4, -2), (5, 2.5), (6, 3), (9, 2), (12, 0.5), (15, 0), (17, 0)]
K_YAW = [(0, 0), (1, -1.5), (2, -4), (3, -5), (4, -1), (5, 5), (6, 6), (9, 4.5), (12, 1.5), (15, 0.2), (17, 0)]
K_DX = [(0, 0), (1, -3), (2, -8), (3, -10), (4, -7), (5, 2), (6, 3), (9, 2), (12, 0.5), (15, 0), (17, 0)]
K_DY = [(0, 0), (1, -2), (2, -5), (3, -6), (4, -3), (5, 4), (6, 6), (9, 4), (12, 1.5), (15, 0.3), (17, 0)]   # + down
K_HEAD = [(0, 0), (3, -1), (5, 3), (7, 3), (10, 1), (14, 0)]            # extra neck pitch, + nose down
HEAD_KEEP = 0.85          # share of the body's turn the neck takes back
CHOP_T4 = 0.4            # how far along the chop the claw is on tick 4 (the rest on tick 5, the strike)
ARCH_OUT = 0.4            # the claw leg's middle joint: bent along the knee's arch plus this much outward


def hermite(keys, x):
    xs, vs = [k for k, _ in keys], [v for _, v in keys]
    if x <= xs[0]:
        return vs[0]
    if x >= xs[-1]:
        return vs[-1]
    m = [0.0] + [(vs[i + 1] - vs[i - 1]) / (xs[i + 1] - xs[i - 1]) for i in range(1, len(xs) - 1)] + [0.0]
    i = max(j for j in range(len(xs) - 1) if xs[j] <= x)
    w = xs[i + 1] - xs[i]
    u = (x - xs[i]) / w
    return ((2 * u ** 3 - 3 * u ** 2 + 1) * vs[i] + (u ** 3 - 2 * u ** 2 + u) * w * m[i]
            + (-2 * u ** 3 + 3 * u ** 2) * vs[i + 1] + (u ** 3 - u ** 2) * w * m[i + 1])


def deg(x):
    return math.radians(x)


def rpow(Q, f):
    """The turn Q scaled by f (about the same axis)."""
    c = max(-1.0, min(1.0, (np.trace(Q) - 1) / 2))
    ang = math.acos(c)
    if ang < 1e-9:
        return np.eye(3)
    ax = np.array([Q[2, 1] - Q[1, 2], Q[0, 2] - Q[2, 0], Q[1, 0] - Q[0, 1]]) / (2 * math.sin(ang))
    return axis_rot(ax, f * ang)


def bezier(p0, pc, p1, s):
    return (1 - s) ** 2 * p0 + 2 * s * (1 - s) * pc + s * s * p1


def body_turn(t):
    return axis_rot(Y, deg(hermite(K_YAW, t))) @ axis_rot(Z, deg(hermite(K_ROLL, t))) @ axis_rot(X, deg(hermite(K_PITCH, t)))


class Claw:
    """The striking leg's key spots. Positions in model space (the root at the origin) at the battle stance, carried
    by the body's turn and move on each tick (claw_plan); world points (on the floor) are model points plus the root."""

    def __init__(self, b, bidle, legs):
        self.b = b
        (self.hip, self.knee, self.mid), self.foot = legs[LEG]
        ps0 = Pose(b, bidle)
        self.ps0 = ps0
        self.F0 = ps0.T[self.foot].copy()
        self.H0 = ps0.T[self.hip].copy()
        self.L1 = float(np.linalg.norm(ps0.T[self.knee] - self.H0))
        self.body_origin = ps0.T[INFE_OBJ_BONE(b, "body")].copy()
        # key spots (model space at the stance, body frame): lift, top (cocked over the shoulder), over the top
        self.lift = self.F0 + np.array([25.0, -140.0, -15.0])
        self.rise = np.array([280.0, -300.0, -160.0])
        self.top = np.array([300.0, -430.0, -200.0])
        self.over = np.array([280.0, -450.0, -430.0])     # Bezier control of the chop: over the top, then down
        # the strike lands here (world, on the floor; y fitted so the claw's lowest point is CLAW_Y), then rakes back
        self.hit = np.array([150.0, -20.0, -380.0 + root_z(STRIKE)])
        self.rake = np.array([-6.0, 0.0, 45.0])
        # femur directions (body frame): stance, up and out (wind-up), forward (strike)
        self.d0 = (ps0.T[self.knee] - self.H0) / self.L1
        self.d_top = np.array([0.50, -0.85, -0.15])
        self.d_over = np.array([0.55, -0.60, -0.58])
        self.d_hit = np.array([0.45, -0.20, -0.87])
        self.dy = {}   # per tick: the claw's height fix (contact ticks: on the floor; air: above it)


def INFE_OBJ_BONE(b, name):
    return b.by_obj[INFE_OBJ[name]]


def root_z(t):
    return hermite(K_ROOT_Z, t)


def slerp_dir(a, c, s):
    a, c = a / np.linalg.norm(a), c / np.linalg.norm(c)
    w = math.acos(max(-1.0, min(1.0, float(a @ c))))
    if w < 1e-6:
        return a
    return (math.sin((1 - s) * w) * a + math.sin(s * w) * c) / math.sin(w)


def smooth01(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def claw_plan(c, t, Qb, dxy):
    """(femur direction, claw position, pole) in model space on tick t, and whether the claw is down (planted)."""
    def bodyp(p):   # a stance-frame point carried by the body's turn and move
        return Qb @ (p - c.body_origin) + c.body_origin + dxy

    def bodyd(d):
        return Qb @ (d / np.linalg.norm(d))
    rz = root_z(t)
    hit_w = c.hit.copy()                       # world spot of the hit (model at the strike tick + root then)
    rake_w = hit_w + c.rake
    home_w = c.F0.copy()                       # the stance spot (world = model at root 0)
    pole_out = bodyd(np.array([1.0, -0.35, 0.15]))
    if t <= 0:
        return bodyd(c.d0), bodyp(c.F0), pole_out, True
    if t <= 3:                                 # lift and rise to the top
        p = (c.F0, c.lift, c.rise, c.top)[t]
        d = slerp_dir(c.d0, c.d_top, (0.0, 0.25, 0.7, 1.0)[t])
        return bodyd(d), bodyp(p), pole_out, False
    if t == 4:                                 # over the top: CHOP_T4 of the chop
        p_hit_model_at5 = hit_w - np.array([0.0, 0.0, root_z(5)])
        p = bezier(c.top, c.over, p_hit_model_at5, CHOP_T4)
        return bodyd(c.d_over), bodyp(p), pole_out, False
    if t <= 9:                                 # down: the strike, then the rake (world fixed path)
        s = smooth01((t - 5) / 4.0)
        pw = hit_w + s * c.rake
        d = slerp_dir(c.d_hit, c.d_hit + np.array([0.05, 0.0, 0.25]), s)
        return bodyd(d), pw - np.array([0.0, 0.0, rz]), pole_out, True
    if t < 14:                                 # lift, swing back home in an arc
        s = (t - 9) / 5.0
        e = smooth01(s)
        pw = rake_w + (home_w - rake_w) * e
        pw = pw + np.array([0.0, -95.0 * math.sin(math.pi * min(1.0, s * 1.15)), 0.0])
        d = slerp_dir(c.d_hit + np.array([0.05, 0.0, 0.25]), c.d0, e)
        return bodyd(d), pw - np.array([0.0, 0.0, rz]), pole_out, False
    return None, home_w - np.array([0.0, 0.0, rz]), pole_out, True   # planted on its stance spot


def make_rows(b, bidle):
    legs, chains = R3.legs_of(b, bidle)
    c = Claw(b, bidle, legs)
    body, neck = INFE_OBJ_BONE(b, "body"), INFE_OBJ_BONE(b, "neck")
    ps0 = c.ps0
    planted = [(ch, leaf) for ch, leaf in chains if leaf != c.foot]
    claw_chain = next((ch, leaf) for ch, leaf in chains if leaf == c.foot)
    seg0 = ps0.T[c.foot] - ps0.T[c.mid]
    for _ in range(3):                         # the claw's height fitted to the floor in passes
        rows, targets, free_targets = [], [], []
        for t in range(TICKS):
            ps = Pose(b, bidle)
            Qb = body_turn(t)
            dxy = np.array([hermite(K_DX, t), hermite(K_DY, t), 0.0])
            ps.rotate(body, Qb)
            ps.translate(dxy)
            # the head level: the neck takes back most of the body's turn, plus its own small dip
            ps.rotate(neck, axis_rot(X, deg(hermite(K_HEAD, t))) @ rpow(Qb.T, HEAD_KEEP))
            for _, leaf in planted:            # planted pads keep their stance turn in the world
                ps.rotate(leaf, ps0.R[leaf] @ ps.R[leaf].T)
            d, F, pole, down = claw_plan(c, t, Qb, dxy)
            F = F + np.array([0.0, c.dy.get(t, 0.0), 0.0])
            if d is None:                      # planted again: through the foot IK like the others
                ps.rotate(c.foot, ps0.R[c.foot] @ ps.R[c.foot].T)
                free_targets.append(F)
            else:
                ps.rotate(c.hip, rot_to(ps.T[c.knee] - ps.T[c.hip], d))
                # the middle joint bends the way the knee does (one arch, no zigzag), a little outward
                H, K = ps.T[c.hip], ps.T[c.knee]
                dn = (F - H) / np.linalg.norm(F - H)
                arch = (K - H) - ((K - H) @ dn) * dn
                ps.ik2(c.knee, c.mid, c.foot, F, arch / (np.linalg.norm(arch) or 1) + ARCH_OUT * pole)
                seg = ps.T[c.foot] - ps.T[c.mid]
                ps.rotate(c.foot, rot_to(seg0, seg) @ ps0.R[c.foot] @ ps.R[c.foot].T)
                free_targets.append(None)
            rows.append(ps.to_row())
            up = PLANT_LIFT * smooth01(t / 2.0) * (1 - smooth01((t - 15) / 2.0))
            targets.append([ps0.T[leaf] - np.array([0.0, up, root_z(t)]) for _, leaf in planted])
        NS.foot_ik(rows, targets, b.skel, planted, iters=40, damp=8.0, step=0.25)
        # the claw leg on the ticks it is back home: foot IK onto its stance spot
        home = [t for t in range(TICKS) if free_targets[t] is not None]
        if home:
            sub = [rows[t] for t in home]
            NS.foot_ik(sub, [[free_targets[t]] for t in home], b.skel, [claw_chain], iters=40, damp=8.0, step=0.25)
            for t, r in zip(home, sub):
                rows[t] = r
        # the claw's height: on the floor while down, above it in the air
        change = 0.0
        for t in range(1, SETTLE):
            if free_targets[t] is not None:    # back on its stance spot (foot IK)
                continue
            low = Pose(b, rows[t]).lowest([c.foot])[0]   # > 0 under the floor
            want = CLAW_Y if STRIKE <= t <= 9 else min(low, -CLEAR)
            fix = want - low
            if abs(fix) > 0.3:
                c.dy[t] = c.dy.get(t, 0.0) + fix
                change = max(change, abs(fix))
        if change < 0.3:
            break
    A.unwrap_euler(rows)
    for t in range(SETTLE, TICKS):
        rows[t] = [list(v) for v in bidle]
    rows[0] = [list(v) for v in bidle]
    A.unwrap_euler(rows)
    roots = [[0.0, 0.0, 0.0, 0.0, 0.0, round(root_z(t), 1)] for t in range(TICKS)]
    return rows, roots, c


def write(path, b, rows, roots):
    doc = {"_comment": ("Infermon's Poison Claw (slot 0x32, tech 0x25; infe_poison_claw.py, 2026-11-20): a strike with "
                        "his front-left leg. Wind-up t1-t3 (the leg rises high beside the head, the body draws back and "
                        "rears), the chop forward and down landing in front of his face on tick 5 (the effect's hit, "
                        "frame 6), a rake back on the floor t5-t9, the leg back on its spot on t14, the battle stance "
                        "from t17; the head level, the other five feet planted; root: a 25-unit lunge and back (was "
                        "Kuwagamon's 150). For dw1_new_species.py --slot-frames. Per tick, per bone 1..n-1 of the "
                        "build's skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; offset from the parent "
                        "bone); scale 4096. root: per tick bone 0's [rx, ry, rz, x, y, z]."),
           "stem": b.stem, "bone_count": b.n, "skeleton": [list(x) for x in b.skel], "loop": False, "tol": TOL}
    frames = [[[round(v, 1) for v in bb[3:9]] for bb in fr] for fr in rows]
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc)]
    lines += [' "root": [', ",\n".join("  " + json.dumps(r) for r in roots), ' ],']
    lines += [' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{path}: {len(rows)} frames")


def encoded(b, path):
    """(blob, frames) as species_slot_splice.py encodes the file over the build's own slot (mouth pass included)."""
    ta = M.decode_anim(b.blob(SLOT), b.n)
    return NS.slot_frames_blob(str(path), b.n, [tuple(x) for x in b.skel], ta, ta["head"] & 0x7FFF,
                               mouth=b.meta.get("mouth"), slot=SLOT)


def check(b, path):
    bidle = b.slot(0x21)[0][0]
    legs, chains = R3.legs_of(b, bidle)
    (_, _, mid), foot = legs[LEG]
    blob, _ = encoded(b, path)
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, b.n, ticks=fc, keep_root=True)
    rows = [[[float(x) for x in v] for v in fr[1:]] for fr in sim]
    roots = [np.array(fr[0][6:9], float) for fr in sim]
    ps0 = Pose(b, bidle)
    print(f"{path}: encoded {len(blob)} B (the build's 0x32: {len(b.blob(SLOT))} B), {fc} ticks")
    js = [np.array([p for p in Pose(b, r).T]) for r in rows]
    sp = [0.0] + [float(np.linalg.norm(js[t] - js[t - 1], axis=1).sum()) for t in range(1, fc)]
    print("joint travel per tick:", " ".join(f"{x:.0f}" for x in sp), f"-> fastest tick {int(np.argmax(sp))}")
    pts0 = np.concatenate(list(ps0.points().values()))
    worst_slide = {}
    head = INFE_OBJ_BONE(b, "skull")
    print(" t  rootz  claw(x,y,z world)  clawlow  deepest  headmove  feet-slide")
    for t in range(fc):
        ps = Pose(b, rows[t])
        cl = ps.T[foot] + roots[t]
        low = ps.lowest([foot])[0]
        deep = ps.lowest()[0]
        stray = []
        for ch, leaf in chains:
            if leaf == foot:
                continue
            dv = (ps.T[leaf] + roots[t]) - ps0.T[leaf]
            stray.append(float(np.linalg.norm(dv[[0, 2]])))   # along the floor (the 1.5 lift left out)
            worst_slide[leaf] = max(worst_slide.get(leaf, 0.0), stray[-1])
        hm = float(np.linalg.norm((ps.T[head] + roots[t]) - ps0.T[head]))
        print(f"{t:2} {roots[t][2]:6.1f}  ({cl[0]:5.0f},{cl[1]:5.0f},{cl[2]:5.0f})  {low:+6.1f}  {deep:+5.1f}  "
              f"{hm:5.1f}  {max(stray):4.1f}")
    print("planted feet: most a foot slides from its stance spot along the floor (world):",
          {k: round(v, 1) for k, v in worst_slide.items()})
    # largest per-tick turn of any bone (local), degrees
    worst = (0, 0, 0)
    for t in range(1, fc):
        for j in range(b.n - 1):
            Ra = np.array(M.rot_matrix(*rows[t - 1][j][3:6]), float)
            Rb = np.array(M.rot_matrix(*rows[t][j][3:6]), float)
            ang = math.degrees(math.acos(max(-1, min(1, (np.trace(Ra.T @ Rb) - 1) / 2))))
            if ang > worst[0]:
                worst = (ang, t, j + 1)
    print(f"largest local turn in a tick: {worst[0]:.1f} deg (t{worst[1]}, bone {worst[2]})")
    jaw = b.meta["mouth"]["jaw"]
    print("jaw rx per tick:", [round(r[jaw - 1][3]) for r in rows])
    for t in (0, fc - 1):
        d = [(max(abs(x - y) for x, y in zip(v[3:9], w[3:9])), j + 1) for j, (v, w) in enumerate(zip(rows[t], bidle))]
        print(f"tick {t} vs the battle stance: largest channel difference {max(d)[0]:.1f} (bone {max(d)[1]}; the jaw is "
              f"bone {jaw}), the rest within {max(x for x, j in d if j != jaw):.1f}")
    ops = [(o[0], o[1] & 0xFFF, hex(o[2])) for o in M.decode_anim(blob, b.n)["ops"] if o[0] == "sound"]
    print("sound cues (frame, 1 = first):", ops)
    return blob


def main():
    a = sys.argv[1:]
    opt = {}
    for k in ("--species-dir", "--out"):
        if k in a:
            i = a.index(k)
            opt[k] = a[i + 1]
            del a[i:i + 2]
    if not a or a[0] not in ("make", "check"):
        sys.exit("usage: infe_poison_claw.py make|check [--species-dir DIR] [--out FILE]")
    b = Build(Path(opt.get("--species-dir", ROOT / "work/out/species")) / "INFE")
    out = Path(opt.get("--out", OUT))
    fc = b.slot(SLOT)[2]
    if fc != TICKS:
        sys.exit(f"slot {SLOT:#04x} has {fc} ticks here, not {TICKS}")
    if a[0] == "make":
        bidle = b.slot(0x21)[0][0]
        rows, roots, _ = make_rows(b, bidle)
        write(out, b, rows, roots)
    else:
        check(b, out)


if __name__ == "__main__":
    main()
