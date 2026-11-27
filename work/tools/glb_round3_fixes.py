# Writes the 2026-11-18 round-3 animation fixes of Infermon (INFE): his walks as a real six-legged (insect) gait and a
# sleep with the legs drawn in, as frames files for dw1_new_species.py --slot-frames (shipped by species_slot_splice.py
# SLOT=FILE); posed on the live build's own skeleton from its own idle.
#   python -P -E glb_round3_fixes.py <live species dir> <out dir> [--only walk,slow_walk,run,sleep]
# The user (2026-11-18): "infermons walking animation needs serious work. It looks horrible ... Just copy a real 6
# legged animal movement"; "the sleep animation for infermon is also a bit mid. I[t] should retract his legs and lay on
# the ground". Before: every walk was the glTF's run br01 repeated 2-3 times per Kuwagamon loop with its feet pinned
# to the floor (plant_feet): no gait, and every walk started 0.54 of his height away from the idle.
# - What moves him (games/dw1 main/anim.c applyRootMomentum): bone 0's per-tick root delta, in the field and in battle
#   (0x23 / 0x24 drop the sideways part). So each walk carries its own root track at an even pace at the slot's old
#   speed (20 / 18 / 45 units a tick, the template's), and a stance foot moves back under the body at exactly that
#   speed: it stays on one spot of the floor (no skating). One gait cycle per loop; the loop is as long as the cycle.
# - Walk 0x02 (also the low-HP battle walk 0x23 and the treadmill 0x1b, one stored copy) and run 0x04 (also the battle
#   run / entry 0x24): the alternating tripod (left front + right middle + left hind, then the other three). Walk: 10
#   ticks a cycle, duty 0.6; run: 8 ticks, duty 0.5, a longer stride, the body lower and leaning in.
# - Weak walk 0x03 (sleepy / tired / injured / sick, partner.c setPartnerSlowWalking): a metachronal wave from back to
#   front on each side (the tetrapod pattern: {LH, RF}, {LM, RH}, {LF, RM} swing in turn, four feet always down), 12
#   ticks a cycle, duty 2/3, the body low, the head down.
# - Every gait: swing feet lift in an arc, travel forward and set down ahead (a Hermite path whose speed matches the
#   floor at lift-off and touch-down); the front legs' stance sits further forward, the hind legs' further back; the
#   pads stay level while down and curl a little in the air. The body stays level: a small bob twice a cycle (once per
#   touch-down in the wave), a slight sway and roll toward the standing tripod, a little yaw; the neck turns against
#   the body so the head and mask stay steady; the jaw (his only loose part: no claws or tail bones) works a little.
#   Legs posed by damped-least-squares IK onto the foot targets (dw1_new_species.foot_ik). Loops close (the last frame
#   is the first).
# - Sleep 0x09: from the idle he draws all six legs in, folded against his sides (knee up, the lower leg folded back
#   down, the pad tucked beside the belly), lowering the body as the legs fold until the belly rests on the floor, a
#   small sag, then still. Nothing under the floor.
# numpy.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_new_species as NS  # noqa: E402
import glb_round1_fixes as R1  # noqa: E402
from glb_round1_fixes import Build, Pose, axis_rot, ease  # noqa: E402

CLEAR = R1.CLEAR
TOL = {"rot": 1.0, "loc": 0.5}   # encoder precision of these files (the default rot 6 slid the planted feet 9 units)
LIFT = 1.5                      # stance feet this far up: the encoding's last unit or two stays above the floor
X, Y, Z = np.eye(3)

# Bones by mesh object (glTF chr627): body 0 (the spiked capsule, the top bone), neck 1 / 2, skull 3, jaw 4.
INFE_OBJ = {"body": 0, "neck": 1, "neck2": 2, "skull": 3, "jaw": 4}

# gaits per lead slot. T ticks a cycle (= the loop); duty: share of the cycle a foot is down; pattern; lift: swing
# height (units); reach: the stance centre moved along z for front / middle / hind (negative = forward, DW1 front is
# -z); width: the feet moved out (+) / in (-) from the idle for front / middle / hind (keeps neighbouring pads apart);
# out: swing feet arc out this far; curl: pad curl in the air (degrees); drop: the body this much lower; bob, sway
# (units), roll, yaw, pitch (degrees, pitch + = nose down), head: extra head droop (degrees), jaw (degrees)
GAITS = {
    "walk": dict(slots=(0x02, 0x23, 0x1B), T=10, duty=0.6, pattern="tripod", lift=50.0, reach=(-24.0, 0.0, 20.0),
                 width=(-14.0, 14.0, 0.0), out=6.0, curl=10.0, drop=0.0, bob=3.0, bob_mode="vault", sway=5.0,
                 roll=1.5, yaw=1.5, pitch=0.0, head=0.0, jaw=3.0),
    "slow_walk": dict(slots=(0x03,), T=12, duty=2.0 / 3.0, pattern="wave", lift=34.0, reach=(-16.0, 0.0, 14.0),
                      width=(-14.0, 14.0, 0.0), out=4.0, curl=8.0, drop=14.0, bob=1.5, bob_mode="wave", sway=1.5,
                      roll=0.8, yaw=1.0, pitch=2.5, head=9.0, jaw=1.5),
    "run": dict(slots=(0x04, 0x24), T=8, duty=0.5, pattern="tripod", lift=64.0, reach=(-34.0, 0.0, 26.0),
                width=(-14.0, 14.0, 0.0), out=8.0, curl=14.0, drop=18.0, bob=5.0, bob_mode="bounce", sway=4.0,
                roll=2.0, yaw=2.0, pitch=4.0, head=-2.0, jaw=5.0),
}


def legs_of(b, base):
    """{"LF": (chain, foot), ...} from the build's foot chains: side by the idle foot's x (+x is his left: the glTF's
    +x, its model's left, kept by the y / z flip into DW1's axes), front / middle / hind by its z (front is -z)."""
    chains = NS.foot_chains(b.skel, base)
    ps = Pose(b, base)
    out = {}
    for side, sel in (("L", lambda x: x > 0), ("R", lambda x: x < 0)):
        mine = sorted([c for c in chains if sel(ps.T[c[1]][0])], key=lambda c: ps.T[c[1]][2])
        if len(mine) != 3:
            raise SystemExit(f"{b.stem}: {len(mine)} feet on side {side}, not three")
        for row, c in zip("FMH", mine):
            out[side + row] = c
    return out, chains


def phase_offsets(pattern):
    """Per leg, the cycle phase at tick 0 (phase 0 = touch-down, swing from phase duty to 1)."""
    if pattern == "tripod":   # tripod A (LF, RM, LH) lands on tick 0, tripod B half a cycle later
        return {"LF": 0.0, "RM": 0.0, "LH": 0.0, "RF": 0.5, "LM": 0.5, "RH": 0.5}
    if pattern == "wave":     # swings: {LH, RF} on the first third, {LM, RH} the second, {LF, RM} the last
        return {"LH": 2 / 3, "RF": 2 / 3, "LM": 1 / 3, "RH": 1 / 3, "LF": 0.0, "RM": 0.0}
    raise ValueError(pattern)


def hermite(p0, p1, m0, m1, s):
    s2, s3 = s * s, s * s * s
    return (2 * s3 - 3 * s2 + 1) * p0 + (s3 - 2 * s2 + s) * m0 + (-2 * s3 + 3 * s2) * p1 + (s3 - s2) * m1


def gait(b, base, v, **g):
    """(frames 0..T with the last equal to the first, root track, per-tick foot targets, per-tick down flags): one
    cycle of the gait at v units a tick forward (-z). Model space with the root at the origin: a stance foot moves
    +z at v a tick (still on the floor of the world), a swing foot goes forward along a Hermite curve whose end
    speeds match the floor's, lifted by lift * sin(pi s)."""
    T, duty = g["T"], g["duty"]
    legs, chains = legs_of(b, base)
    order = [next(k for k, c in legs.items() if c[1] == leaf) for _, leaf in chains]   # chain order -> leg name
    off = phase_offsets(g["pattern"])
    o = b.by_obj
    body, neck, jaw = o[INFE_OBJ["body"]], o[INFE_OBJ["neck"]], o[INFE_OBJ["jaw"]]
    ps0 = Pose(b, base)
    S = v * duty * T                                   # stance sweep under the body
    m = v * (1 - duty) * T                             # swing end tangents: the floor's speed in swing time
    home, Rf = {}, {}
    for k, (_, leaf) in legs.items():
        p = ps0.T[leaf].copy()
        r = "FMH".index(k[1])
        sgn = 1.0 if k[0] == "L" else -1.0
        p[0] += sgn * g["width"][r]
        p[2] += g["reach"][r]
        home[k], Rf[k] = p, ps0.R[leaf].copy()
    # stance phase of tripod A's mid-stance (sway and bob are timed from it)
    mid_a = duty / 2
    rows, roots, targets, downs = [], [], [], []
    for t in range(T):
        c = t / T
        # body: sway toward the standing tripod A (its two feet on +x) at A's mid-stance, roll and yaw with it
        sw = math.cos(2 * math.pi * (c - mid_a))
        yw = math.sin(2 * math.pi * (c - mid_a))
        if g["bob_mode"] == "vault":      # highest at each tripod's mid-stance (y down: - is up)
            bob = -g["bob"] * math.cos(4 * math.pi * (c - mid_a))
        elif g["bob_mode"] == "bounce":   # lowest at each mid-stance (a running bounce)
            bob = g["bob"] * math.cos(4 * math.pi * (c - mid_a))
        else:                             # the wave: a dip at each of the three touch-downs
            bob = g["bob"] * math.cos(6 * math.pi * c)
        ps = Pose(b, base)
        Q = axis_rot(Y, math.radians(g["yaw"] * yw)) @ axis_rot(Z, math.radians(-g["roll"] * sw)) @ \
            axis_rot(X, math.radians(g["pitch"]))
        ps.rotate(body, Q)
        ps.translate(np.array([g["sway"] * sw, g["drop"] + bob, 0.0]))
        # the head steady: the neck turns back against the body's turn (most of it), then the droop
        ps.rotate(neck, axis_rot(X, math.radians(g["head"])) @ axis_rot(Y, -math.radians(0.8 * g["yaw"] * yw)) @
                  axis_rot(Z, math.radians(0.8 * g["roll"] * sw)) @ axis_rot(X, -math.radians(0.8 * g["pitch"])))
        ps.rotate(jaw, axis_rot(X, math.radians(g["jaw"] * (0.5 - 0.5 * math.cos(4 * math.pi * c)))))
        tg, dn = [], []
        for k in order:
            leaf = legs[k][1]
            sgn = 1.0 if k[0] == "L" else -1.0
            ph = (c + off[k]) % 1.0
            p = home[k].copy()
            p[1] -= LIFT
            if ph < duty:                                  # down: moves back with the floor
                p[2] += -S / 2 + v * ph * T
                R = Rf[k]
                dn.append(True)
            else:                                          # up: forward along the arc
                s = (ph - duty) / (1 - duty)
                p[2] += hermite(S / 2, -S / 2, m, m, s)
                p[1] -= g["lift"] * math.sin(math.pi * s)
                p[0] += sgn * g["out"] * math.sin(math.pi * s)
                R = axis_rot(Z, sgn * math.radians(g["curl"]) * math.sin(math.pi * s) ** 2) @ Rf[k]
                dn.append(False)
            ps.rotate(leaf, R @ ps.R[leaf].T)              # the pad's turn in the world (kept by foot_ik)
            tg.append(p)
        rows.append(ps.to_row())
        targets.append(tg)
        downs.append(dn)
        roots.append([0.0, 0.0, 0.0, 0.0, 0.0, -v * t])
    NS.foot_ik(rows, targets, b.skel, chains, iters=60, damp=6.0, step=0.25)
    A.unwrap_euler(rows)
    rows.append([list(x) for x in rows[0]])
    roots.append([0.0, 0.0, 0.0, 0.0, 0.0, -v * T])
    return rows, roots, targets, downs, chains


def ik_error(b, rows, targets, chains):
    worst = 0.0
    for r, tg in zip(rows, targets):
        ps = Pose(b, r)
        for (_, leaf), p in zip(chains, tg):
            worst = max(worst, float(np.linalg.norm(ps.T[leaf] - p)))
    return worst


# ---------------------------------------------------------------- the sleep: legs drawn in

SLEEP = dict(start=3, body_end=20, legs=10, fold=14, stagger={"H": 0, "M": 3, "F": 6}, sag=3.0, sag_ticks=6, knee=30.0,
             reach=0.32, z_in={"F": 24.0, "M": 0.0, "H": -24.0}, lift=30.0, head=14.0, curl=8.0, pitch=-2.0)


def infe_tuck(b, base, fc, start, body_end, legs, fold, stagger, sag, sag_ticks, knee, reach, z_in, lift, head, curl,
              pitch):
    """The sleep (fc ticks, tick 0 the idle exactly): from tick `start` to `body_end` the body lowers on bending legs,
    the feet still planted, until the belly is `sag` above the floor; from tick `legs` (while it settles: the belly
    carries him before the last pair lets go, so he never hangs with all six feet up) each pair folds in over `fold`
    ticks, hind legs first, the middle and front ones `stagger` ticks after: the knee rises (the leg's first joint
    turned up about the body's long axis), the pad lifts off in an arc and comes down beside the belly at `reach` of
    its idle reach from the hip (front and hind pads drawn toward the middle), toes curled up a little; the head sinks
    `head` degrees; then a sag onto the floor; then still."""
    leg_start = legs
    legs, chains = legs_of(b, base)
    order = [next(k for k, c in legs.items() if c[1] == leaf) for _, leaf in chains]
    o = b.by_obj
    body, neck = o[INFE_OBJ["body"]], o[INFE_OBJ["neck"]]
    ps0 = Pose(b, base)
    limb = {x for ch, leaf in chains for x in ch + [leaf]}
    trunk = [x for x in b.verts if x not in limb]
    tilt = Pose(b, base)
    tilt.rotate(body, axis_rot(X, math.radians(pitch)))
    drop = -tilt.lowest(trunk)[0] - CLEAR            # the belly onto the floor (with the final pitch)
    end_t = leg_start + max(stagger.values()) + fold
    to = {}
    for k, (ch, leaf) in legs.items():
        p0, hip = ps0.T[leaf].copy(), ps0.T[ch[0]]
        p1 = p0.copy()
        p1[0] = hip[0] + (p0[0] - hip[0]) * reach
        p1[2] = hip[2] + (p0[2] - hip[2]) * reach + z_in[k[1]]
        to[k] = p1

    def leg_w(k, t):
        return ease((t - leg_start - stagger[k[1]]) / fold)

    def frames():
        rows, targets = [], []
        for t in range(fc):
            ws = {k: leg_w(k, t) for k in legs}
            bw = ease((t - start) / (body_end - start))
            ps = Pose(b, base)
            ps.rotate(body, axis_rot(X, math.radians(pitch * bw)))
            ps.translate(np.array([0.0, (drop - sag) * bw + sag * ease((t - end_t) / sag_ticks), 0.0]))
            ps.rotate(neck, axis_rot(X, math.radians(head * ease((t - start - 2) / (end_t - start)))))
            tg = []
            for k in order:
                ch, leaf = legs[k]
                sgn = 1.0 if k[0] == "L" else -1.0
                w = ws[k]
                ps.rotate(ch[0], axis_rot(Z, -sgn * math.radians(knee * w)))     # the knee up
                R = axis_rot(Z, -sgn * math.radians(curl * w)) @ ps0.R[leaf]      # the toes curled up
                ps.rotate(leaf, R @ ps.R[leaf].T)
                p0 = ps0.T[leaf]
                p = p0 + (to[k] - p0) * w
                p[1] -= lift * math.sin(math.pi * w)
                tg.append(p)
            rows.append(ps.to_row())
            targets.append(tg)
        NS.foot_ik(rows, targets, b.skel, chains, iters=80, damp=6.0, step=0.25)
        return rows, targets

    rows, targets = frames()
    # the pads exactly on the floor at rest (the curl and the fold can leave one low or high): move the tucked places
    last = Pose(b, rows[-1])
    for k in order:
        low = last.lowest(b.subtree(legs[k][1]))[0]
        to[k][1] -= low + CLEAR
    rows, targets = frames()
    rows[0] = [list(x) for x in base]
    A.unwrap_euler(rows)
    return rows, targets, chains, drop, end_t


# ---------------------------------------------------------------- output

def write_frames(path, build, rows, roots, loop, note, slot, tol=None):
    """As glb_round2_fixes.write_frames, the comment naming this tool; roots None: no root track (the slot's own);
    tol: the encoder precision for this file (dw1_new_species.slot_frames_blob)."""
    for fr in rows:
        for x in fr:
            if any(abs(s - 4096) > 1 for s in x[:3]):
                raise SystemExit(f"{path}: a frame with scale (a frames file has none)")
    doc = {"_comment": (f"{note} (glb_round3_fixes.py, slot {slot:#04x}): for dw1_new_species.py --slot-frames. Per tick, "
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
    print(f"{path}: {len(rows)} frames{' (loop)' if loop else ''}")


def main():
    a = sys.argv[1:]
    only = None
    if "--only" in a:
        i = a.index("--only")
        only = set(a[i + 1].split(","))
        del a[i:i + 2]
    if len(a) != 2:
        sys.exit("usage: glb_round3_fixes.py <live species dir> <out dir> [--only walk,slow_walk,run,sleep]")
    b = Build(a[0])
    if b.stem != "INFE":
        sys.exit(f"{b.stem}: this tool poses Infermon only")
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    made = {}
    idle = b.slot(0)[0][0]
    names = {"walk": "walk", "slow_walk": "weak walk", "run": "run"}
    for name, g in GAITS.items():
        if only is not None and name not in only:
            continue
        lead = g["slots"][0]
        rows0, roots0, fc0, _ = b.slot(lead)
        v = -roots0[-1][5] / (fc0 - 1)                    # the slot's speed (units a tick): the game's, kept
        rows, roots, targets, downs, chains = gait(b, idle, v, **{k: x for k, x in g.items() if k != "slots"})
        p = out / f"infe_{name}.frames.json"
        T, duty = g["T"], g["duty"]
        write_frames(p, b, rows, roots, True,
                     f"Infermon's {names[name]} (slot{'s' if len(g['slots']) > 1 else ''} "
                     f"{', '.join(f'{s:#04x}' for s in g['slots'])}): "
                     + ("the alternating tripod (left front + right middle + left hind, then the other three)"
                        if g["pattern"] == "tripod" else
                        "a metachronal wave from back to front on each side ({LH, RF}, {LM, RH}, {LF, RM} swing in turn)")
                     + f", {T} ticks a cycle (the loop), duty {duty:.2f}, at {v:.0f} units a tick (the root track, the "
                     f"old speed): the feet sweep {v * duty * T:.0f} back while down, so they stay on the floor; swing "
                     f"feet lift {g['lift']:.0f} in an arc and set down ahead; the body level (bob {g['bob']:.0f}, sway "
                     f"{g['sway']:.0f}), the head steady (was the glTF's run br01 repeated with its feet pinned)", lead, tol=TOL)
        err = ik_error(b, rows[:-1], targets, chains)
        ys = [Pose(b, r).lowest()[0] for r in rows]
        print(f"   {name}: v {v:.1f}/tick, sweep {v * duty * T:.0f}, IK error <= {err:.1f}, lowest point "
              f"{max(ys):+.1f} (+ = under the floor)")
        for s in g["slots"]:
            made[f"{s:#04x}"] = str(p)
    if only is None or "sleep" in only:
        fc = b.slot(0x09)[2]
        rows, targets, chains, drop, end_t = infe_tuck(b, idle, fc, **SLEEP)
        R1.lift_only(b, rows)
        p = out / "infe_sleep_tuck.frames.json"
        # a root track of zeros: without one a rebuild takes the template's root records (Kuwagamon's sleep moves)
        write_frames(p, b, rows, [[0.0] * 6] * fc, False,
                     f"Infermon's sleep (slot 0x09): from the idle his body lowers {drop:.0f} onto the floor on bending "
                     f"legs (ticks {SLEEP['start']}-{SLEEP['body_end']}) and, as it settles, he draws all six legs in "
                     f"against his sides pair by pair (ticks {SLEEP['legs']}-{end_t}, hind legs first), a small sag, "
                     f"still from tick {end_t + SLEEP['sag_ticks']} to the end (the game fades from frameCount - "
                     "5, the eyes close on tick (frameCount + 1) / 2); nothing under the floor (was round 1's lie-down "
                     "with the legs splayed and the feet planted)", 0x09, tol=TOL)
        err = ik_error(b, rows, targets, chains)
        ys = [Pose(b, r).lowest()[0] for r in rows]
        print(f"   sleep: {fc} frames, drop {drop:.0f}, IK error <= {err:.1f}, lowest point {max(ys):+.1f}")
        made["0x09"] = str(p)
    (out / "infe_slots.json").write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8")
    print(f"{out / 'infe_slots.json'}: " + ",".join(f"{s}={Path(p).name}" for s, p in sorted(made.items())))


if __name__ == "__main__":
    main()
