# Writes the 2026-11-16 round-2 animation fixes of KERA, INFE, DIAB, DIAX (frames files for dw1_new_species.py --slot-frames, shipped by species_slot_splice.py SLOT=FILE) and KURA (patched animation streams in a donor MMD, shipped by species_slot_splice.py SLOT); posed on the live build's own skeleton from its own slots.
#   python -P -E glb_round2_fixes.py <live species dir> <out dir> [--bd01 <scratch build dir> --bd01-slot 0xNN] [--only NAME,...]
# The audit of 2026-11-15 (work/out/anim_audit_20261115) and the user's "go" for round 2 (2026-11-16):
# - KERA walk 0x02 (= slow battle walk 0x23, one stored copy), slow walk 0x03 and run 0x04 (= 0x24): Patamon's waddle
#   mapped onto both toe fans alike glided with almost still legs, on Patamon's lurching root (90 units in one tick,
#   then 30 back). The glTF has no legs: J_hippo / J_shokushu* is one stalk ending in one splayed claw foot whose toes
#   come in two fans (stepping the fans in turn was tried: they are clusters of toes round the claw, nothing stayed
#   planted), and its br01 is a forward-leaning glide. Now a hop on the one stalk-leg: while down the claw foot keeps
#   its place and turn on the ground exactly (the stalk aims at it, the body rides at the stalk's length above it); in
#   the air the body arcs, the stalk swings the foot forward under it, the toes curl; arms, head and feelers swing with
#   the bounce. 2 / 2 / 3 hops a loop on a root track at an even pace, the same distance a loop. The loop closes.
# - INFE Poison Powder (tech 0x20, slot 0x2E + its list position): the fa01 capsule segment idled still for 20 ticks,
#   then tucked the legs away by scale in one tick (a frames file has no scale). Now a crouch, a rear with a shudder,
#   the powder puff on the template's strike tick (a thrust forward, the jaw open), a fading shudder and the battle
#   idle again; the six feet planted (dw1_new_species.foot_ik), no scale.
# - DIAB / DIAX hit from the front 0x28: SkullGreymon's reel retargeted started and ended 110 units off the battle
#   idle, snapped 170 units on tick 2 and flung him up, flipped upright. Now the glTF's own flinch bd01 at its own
#   speed (a scratch build's slot: --bd01 DIR --bd01-slot SLOT), then the battle idle's own breathing to the slot's
#   length (ending on its first frame); claws out of the floor (glb_round1_fixes.ground_limbs); both ends on the
#   corrected battle idle. The hit from behind 0x29 keeps its motion, eased out of and back into the battle idle (it
#   started 200 units off it).
# - KURA (rigid, Botamon's animations as they are) 0x13 unhappy, 0x18 script loop, 0x19 flagged scold, and its tech 0x2E
#   (also the offense training): tipped on its rim, the skirt went 27-37 under the floor. Now bone 1 lifted each tick so the rim rests on the floor: its records
#   before the hold are rewritten as exact per-tick values (the stream's eye texture changes, hold loop and the rest
#   kept); written as a donor MMD (KURA.MMD in the out dir) for species_slot_splice.py SLOT. The rigid builder copies
#   Botamon's animations again on a rebuild: run this and the splice again after one.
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
import glb_round1_fixes as R1  # noqa: E402
from glb_round1_fixes import Build, Pose, axis_rot, blend, ease, pin, rot_to, smooth_up  # noqa: E402

CLEAR = R1.CLEAR
X, Y, Z = np.eye(3)


def write_frames(path, build, rows, roots, loop, note, slot):
    """As glb_round1_fixes.write_frames, the comment naming this tool; roots None: no root track (the slot's own)."""
    for fr in rows:
        for b in fr:
            if any(abs(s - 4096) > 1 for s in b[:3]):
                raise SystemExit(f"{path}: a frame with scale (a frames file has none)")
    doc = {"_comment": (f"{note} (glb_round2_fixes.py, slot {slot:#04x}): for dw1_new_species.py --slot-frames. Per tick, "
                        "per bone 1..n-1 of the build's skeleton: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; "
                        "offset from the parent bone); scale 4096." + (" root: per tick bone 0's [rx, ry, rz, x, y, z]."
                                                                        if roots else "")),
           "stem": build.stem, "bone_count": build.n, "skeleton": [list(x) for x in build.skel], "loop": bool(loop)}
    frames = [[[round(v, 1) for v in b[3:9]] for b in fr] for fr in rows]
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc)]
    if roots:
        lines += [' "root": [', ",\n".join("  " + json.dumps([round(v, 1) for v in r]) for r in roots), ' ],']
    lines += [' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{path}: {len(rows)} frames{' (loop)' if loop else ''}")


def deg(x):
    return math.radians(x)


# ---------------------------------------------------------------- Keramon's gait
# Bones of the build by mesh object (glTF chr626: J_hippo / J_shokushu* a stalk ending in one splayed claw foot whose
# toes come in two fans, J_ude / hiji / te the arms, J_atama the head, J_paipu the feelers): body 0, head 1, feelers
# 3 / 6, arms (shoulder, elbow) 9-10 / 15-16, stalk 21, claw foot 22, the toe fans' roots 23 / 25.
KERA_OBJ = {"body": 0, "head": 1, "feelers": (3, 6), "arms": ((9, 10), (15, 16)), "stalk": 21, "foot": 22,
            "toes": (23, 25)}

# per slot: hops per loop, share of a hop the foot is down, flight height (units), lean (degrees forward), arm swing,
# head droop and nod (degrees), toe curl in the air (degrees)
KERA_GAITS = {
    0x02: dict(hops=2, duty=0.30, peak=22.0, lean=8.0, arm=14.0, droop=0.0, nod=10.0, curl=18.0),
    0x03: dict(hops=2, duty=0.34, peak=8.0, lean=4.0, arm=6.0, droop=10.0, nod=7.0, curl=10.0),
    0x04: dict(hops=3, duty=0.22, peak=30.0, lean=16.0, arm=12.0, droop=0.0, nod=10.0, curl=24.0),
}


def kera_bones(b):
    o = b.by_obj
    return {"body": o[KERA_OBJ["body"]], "head": o[KERA_OBJ["head"]], "feelers": [o[x] for x in KERA_OBJ["feelers"]],
            "arms": [tuple(o[x] for x in arm) for arm in KERA_OBJ["arms"]], "stalk": o[KERA_OBJ["stalk"]],
            "foot": o[KERA_OBJ["foot"]], "toes": [o[x] for x in KERA_OBJ["toes"]]}


def kera_gait(b, slot, travel, base, **g):
    """(frames 0..n with the last equal to the first, root track): Keramon hopping on its one stalk-leg over a loop of
    n = the slot's frame count - 1 ticks, the root moving `travel` units forward (-z) at an even pace. While down the
    claw foot keeps its place and turn on the ground (exactly: the stalk aims at it and the body rides at the stalk's
    length above it, a short vault); in the air the body arcs, the stalk swings the foot forward under it and the
    toes curl. Frame 0 is mid-stance (the stalk upright, nearest the idle)."""
    kb = kera_bones(b)
    n = b.slot(slot)[2] - 1
    H, duty = g["hops"], g["duty"]
    v = travel / n                                     # units a tick
    per = n / H                                        # ticks a hop
    sweep = v * duty * per                             # the planted foot passes under the hip by this much
    ps0 = Pose(b, base)
    stalk, foot = kb["stalk"], kb["foot"]
    L = float(np.linalg.norm(ps0.T[foot] - ps0.T[stalk]))
    Rf = ps0.R[foot].copy()                            # the claw foot as it rests in the idle
    low = max(float(((b.verts[j] @ ps0.R[j].T + ps0.T[j]) - ps0.T[foot])[:, 1].max())
              for j in b.subtree(foot) if j in b.verts)
    yF = -CLEAR - low                                  # the foot joint's height standing on the floor
    dx = float(ps0.T[foot][0] - ps0.T[stalk][0])       # the idle's sideways set of the foot, kept
    reach = math.sqrt(L * L - dx * dx)
    half = sweep / 2
    if half > 0.8 * reach:
        raise SystemExit(f"slot {slot:#04x}: a stride of {sweep:.0f} is too long for the stalk ({reach:.0f})")
    y_td = yF - math.sqrt(reach * reach - half * half)   # the hip's height at touch-down and lift-off
    # the toe fans curl about the horizontal axis across each fan's outward direction, the way that lifts the tips
    curl_axes = []
    for j in kb["toes"]:
        c = np.concatenate([b.verts[x] @ ps0.R[x].T + ps0.T[x] for x in b.subtree(j) if x in b.verts]).mean(0)
        o = c - ps0.T[foot]
        o[1] = 0
        k = np.cross(o / (np.linalg.norm(o) or 1), Y)
        test = Pose(b, base)
        before = np.concatenate(list(test.points(b.subtree(j)).values()))[:, 1].mean()
        test.rotate(j, axis_rot(k, deg(10)))
        after = np.concatenate(list(test.points(b.subtree(j)).values()))[:, 1].mean()
        curl_axes.append(k if after < before else -k)
    rows, roots = [], []
    for t in range(n):
        h = (t / per + duty / 2) % 1.0                 # hop phase: 0 touch-down, duty lift-off
        sway = math.sin(2 * math.pi * t / n)
        ps = Pose(b, base)
        Q = axis_rot(Y, deg(3.0) * sway) @ axis_rot(Z, deg(2.0) * sway) @ \
            axis_rot(X, -deg(g["lean"] + 2.0 * math.cos(2 * math.pi * h)))
        ps.rotate(kb["body"], Q)
        hip = ps.T[stalk].copy()
        if h < duty:                                   # down: the foot fixed on the ground
            s = h / duty
            dz = -half + sweep * s
            y_hip = yF - math.sqrt(max(1.0, reach * reach - dz * dz))
            P = np.array([hip[0] + dx, yF, hip[2] + dz])
            R_foot, curl = Rf, 0.0
        else:                                          # up: an arc, the foot swung forward under the hip
            s = (h - duty) / (1 - duty)
            dz = half - sweep * ease(s)
            # the arc, but at least high enough that the foot, swung under the hip at the stalk's length, clears the floor
            y_hip = min(y_td - g["peak"] * 4 * s * (1 - s),
                        yF - 5.0 * math.sin(math.pi * s) - math.sqrt(max(1.0, reach * reach - dz * dz)))
            P = np.array([hip[0] + dx, y_hip + math.sqrt(max(1.0, reach * reach - dz * dz)), hip[2] + dz])
            curl = math.sin(math.pi * s)
            R_foot = axis_rot(X, -deg(0.4 * g["curl"] * curl)) @ Rf
        ps.translate(Y * (y_hip - hip[1]))
        ps.rotate(stalk, rot_to(ps.T[foot] - ps.T[stalk], P - ps.T[stalk]))
        ps.rotate(foot, R_foot @ ps.R[foot].T)
        for j, k in zip(kb["toes"], curl_axes):
            if curl:
                ps.rotate(j, axis_rot(k, deg(g["curl"] * curl)))
        # arms: back while the foot pushes, forward in the air; head and feelers nod behind the bounce
        for k, (sh, el) in enumerate(kb["arms"]):
            a = g["arm"] * math.sin(2 * math.pi * (h - duty) + (0.25 if k else 0.0))
            ps.rotate(sh, axis_rot(X, -deg(a)))
            ps.rotate(el, axis_rot(X, -deg(0.4 * a)))
        ps.rotate(kb["head"], axis_rot(X, deg(g["droop"] + g["nod"] * math.cos(2 * math.pi * h - 1.2))))
        for k, f in enumerate(kb["feelers"]):
            ps.rotate(f, axis_rot(X, deg(8.0 * math.cos(2 * math.pi * h - 2.2))) @
                      axis_rot(Z, deg(4.0 * (1 if k == 0 else -1) * sway)))
        rows.append(ps.to_row())
        roots.append([0.0, 0.0, 0.0, 0.0, 0.0, -travel * t / n])
    A.unwrap_euler(rows)
    rows.append([list(v) for v in rows[0]])
    roots.append([0.0, 0.0, 0.0, 0.0, 0.0, -travel])
    return rows, roots


# ---------------------------------------------------------------- Infermon's Poison Powder
# Bones by mesh object (glTF chr627): body 0 (the spiked capsule, the top bone), neck 1 / 2, skull 3, jaw 4.
INFE_OBJ = {"body": 0, "neck": 1, "neck2": 2, "skull": 3, "jaw": 4}


def infe_powder(b, bidle, fc, strike):
    """Poison Powder from the battle idle and back into it (fc ticks, the powder puffed on tick `strike`): a crouch,
    a rear with a shudder that rattles the spikes, the puff (a thrust forward and down, the jaw open), a fading
    shudder, the battle idle. The six feet stay where the battle idle has them (dw1_new_species.foot_ik)."""
    o = b.by_obj
    body, neck, neck2, jaw = o[INFE_OBJ["body"]], o[INFE_OBJ["neck"]], o[INFE_OBJ["neck2"]], o[INFE_OBJ["jaw"]]
    chains = NS.foot_chains(b.skel, bidle)
    ps0 = Pose(b, bidle)
    feet = [ps0.T[leaf].copy() for _, leaf in chains]
    k0, k1 = 3, strike - 9                    # crouch; rear and shudder
    p0, p1 = strike - 2, strike + 4           # the puff (its peak 2 ticks after the strike tick)
    e0 = fc - 9                               # back into the idle from here
    rows, targets = [], []
    for t in range(fc):
        crouch = ease((t - k0) / (k1 - k0)) * (1 - ease((t - k1) / 5.0))   # down, then up into the rear
        rear = ease((t - k1 + 2) / 6.0) * (1 - ease((t - p0) / 4.0))
        puff = ease((t - p0) / 4.0) * (1 - ease((t - p1) / (e0 - p1)))
        shake_amp = ease((t - k1 + 3) / 4.0) * (1 - ease((t - e0 + 4) / 4.0)) * (1.0 if t < p0 else 0.6)
        settle = ease((t - e0) / (fc - 1 - e0))
        shake = math.sin(2 * math.pi * (t - k1) / 3.5) * shake_amp
        ps = Pose(b, bidle)
        # body (a turn about x by a positive angle tips the front down: y points down, the front is -z): down 22 in
        # the crouch, nose down 6; up 14 rearing, nose up 10; the puff thrusts 22 forward, nose down 8
        dy = 22.0 * crouch - 14.0 * rear - 4.0 * puff
        dz = -22.0 * puff
        pitch = 6.0 * crouch - 10.0 * rear + 8.0 * puff
        Q = axis_rot(Z, deg(9.0 * shake)) @ axis_rot(Y, deg(4.0 * shake)) @ axis_rot(X, deg(pitch))
        ps.rotate(body, Q)
        ps.translate(np.array([0.0, dy, dz]))
        # neck drawn back while rearing, thrust out at the puff; the jaw opens on the puff
        ps.rotate(neck, axis_rot(X, deg(-10.0 * rear + 14.0 * puff)) @ axis_rot(Y, deg(-6.0 * shake)))
        ps.rotate(neck2, axis_rot(X, deg(-6.0 * rear + 8.0 * puff)))
        ps.rotate(jaw, axis_rot(X, deg(28.0 * ease((t - p0) / 3.0) * (1 - ease((t - p1 - 1) / 5.0)))))
        row = ps.to_row()
        if settle > 0:
            row = blend(row, bidle, settle)
        rows.append(row)
        targets.append(feet)
    NS.foot_ik(rows, targets, b.skel, chains, iters=40, damp=8.0, step=0.25)
    R1.lift_only(b, rows)
    rows[0], rows[-1] = [list(v) for v in bidle], [list(v) for v in bidle]
    pin(rows, bidle, bidle, 3)
    A.unwrap_euler(rows)
    return rows


# ---------------------------------------------------------------- Diaboromon's hits

def diab_hit_front(b, clip, bidle, idle_loop, fc, arms, legs, body):
    """The glTF's flinch bd01 (clip: its frames at its own speed) from the battle idle, then the battle idle's own
    loop to the slot's length fc, ending on its first frame (idle_loop: a closed loop, its last frame its first)."""
    m = len(idle_loop) - 1
    off = (m - (fc - 1)) % m                  # the idle frame on tick 0 of the tail, so tick fc-1 lands on frame 0
    nc = len(clip)
    rows = []
    for t in range(fc):
        idle_t = idle_loop[(t + off) % m]
        c = clip[min(t, nc - 1)]
        rows.append(blend(c, idle_t, ease((t - (nc - 7)) / 7.0)))
    pin(rows, bidle, None, 4)
    R1.ground_limbs(b, rows, False, arms, legs, body)
    rows[0], rows[-1] = [list(v) for v in bidle], [list(v) for v in idle_loop[0]]
    A.unwrap_euler(rows)
    return rows


def diab_eased(b, rows, bidle, k_in, k_out, arms, legs, body):
    """A hit kept as it is, eased out of the battle idle over its first k_in ticks and back into it over its last
    k_out; claws out of the floor again; both ends the battle idle exactly."""
    pin(rows, bidle, None, k_in)
    pin(rows, None, bidle, k_out)
    R1.ground_limbs(b, rows, False, arms, legs, body)
    rows[0], rows[-1] = [list(v) for v in bidle], [list(v) for v in bidle]
    A.unwrap_euler(rows)
    return rows


# ---------------------------------------------------------------- Kuramon: bone 1 lifted in the stream itself

def kura_lift(b, slot, bone=1, ch=7):
    """(patched blob, lift per tick): the slot's animation with bone `bone` raised each tick so its lowest point is on
    the floor (never lowered). Its records before a forever hold (or the end) are rewritten as one-tick steps of the
    exact per-tick values; every other op (eye texture changes, sounds, the hold loop, other bones) stays. Checked by
    playing both: every channel equal but the lift."""
    blob = b.blob(slot)
    a = M.decode_anim(blob, b.n)
    fc = a["head"] & 0x7FFF
    per_bone = 9 if a["head"] & 0x8000 else 6
    ops = a["ops"]
    li = next((i for i, op in enumerate(ops) if op[0] == "loop" and (op[1] & 0xFF) == 0xFF), None)
    body_key = next((i for i in range(li + 1, len(ops)) if ops[i][0] == "key"), None) if li is not None else None
    F = (ops[body_key][1] & 0xFFF) - 1 if body_key is not None else fc - 1   # frames 1..F are played once, in order
    sim = A.play(blob, b.n, ticks=3 * fc, keep_root=True)
    rows = [[[float(x) for x in v] for v in fr[1:]] for fr in sim]
    lift = [max(0, round(Pose(b, r).lowest()[0])) for r in rows]
    if body_key is not None and (len(set(lift[F:])) > 1 or any(fr[bone] != sim[F][bone] for fr in sim[F:])):
        raise SystemExit(f"slot {slot:#04x}: the loop after frame {F} does not hold still")
    if lift[0]:
        raise SystemExit(f"slot {slot:#04x}: under the floor on its first tick (the initial pose would need the lift)")
    mine = 0x8000 | bone
    chans = {ch} | {c for op in ops if op[0] == "key" and (op[1] & 0xFFF) <= F + 1
                    for ins, _, _ in op[2] if ins & 0x3F == bone for c in range(9) if ins & (0x4000 >> c)}
    chans = sorted(chans)
    for c in chans:
        mine |= 0x4000 >> c

    def val(t, c):
        return sim[t][bone][c] - (lift[t] if c == ch else 0)

    def u16(x):
        return int(x) & 0xFFFF

    want = {}                                  # frame f's record sets the step applied on tick f
    prev = [0] * len(chans)
    for f in range(1, F + 1):
        d = [int(val(f, c) - val(f - 1, c)) for c in chans]
        if d != prev or f == 1:
            want[f] = d
        prev = d
    new_ops = []
    placed = set()
    last_key_at = {}
    for i, op in enumerate(ops):
        if op[0] == "key" and (op[1] & 0xFFF) <= F:
            last_key_at[op[1] & 0xFFF] = i
    frame = 0
    for i, op in enumerate(ops):
        if op[0] != "loop":                    # every op but the loop start carries its frame in the low 12 bits
            frame = op[1] & 0xFFF
        # a frame with no key op of its own gets one before the first op of a later frame
        for g in sorted(want):
            if g not in placed and g < frame and g not in last_key_at:
                new_ops.append(("key", g, [(mine, 1, tuple(u16(x) for x in want[g]))]))
                placed.add(g)
        if op[0] == "key":
            recs = list(op[2])
            if frame <= F or i == body_key:
                recs = [r for r in recs if r[0] & 0x3F != bone]
            if i == body_key:                  # the hold: every rewritten channel still
                recs.append((mine, 1, tuple(0 for _ in chans)))
            if frame <= F and last_key_at.get(frame) == i and frame in want:
                recs.append((mine, 1, tuple(u16(x) for x in want[frame])))
                placed.add(frame)
            new_ops.append(("key", op[1], recs))
        else:
            new_ops.append(op)
    for g in sorted(set(want) - placed):       # past the stream's last op
        new_ops.append(("key", g, [(mine, 1, tuple(u16(x) for x in want[g]))]))
        placed.add(g)
    if set(want) - placed:
        raise SystemExit(f"slot {slot:#04x}: records for frames {sorted(set(want) - placed)} not placed")
    a2 = dict(a, ops=new_ops)
    new = M.encode_anim(a2)
    sim2 = A.play(new, b.n, ticks=3 * fc, keep_root=True)
    assert len(sim2) == len(sim)
    for t, (p, q) in enumerate(zip(sim, sim2)):
        for j in range(b.n):
            for c in range(9):
                want_v = p[j][c] - (lift[t] if (j, c) == (bone, ch) else 0)
                if q[j][c] != want_v:
                    raise SystemExit(f"slot {slot:#04x}: tick {t} bone {j} channel {c}: {q[j][c]} != {want_v}")
    other = [op for op in ops if op[0] != "key"]
    if other != [op for op in new_ops if op[0] != "key"]:
        raise SystemExit(f"slot {slot:#04x}: non-key ops changed")
    return new, lift


# ---------------------------------------------------------------- main

def main():
    a = sys.argv[1:]
    opts = {}
    for k in ("--bd01", "--bd01-slot", "--only"):
        if k in a:
            i = a.index(k)
            opts[k] = a[i + 1]
            del a[i:i + 2]
    if len(a) != 2:
        sys.exit("usage: glb_round2_fixes.py <live species dir> <out dir> [--bd01 DIR --bd01-slot SLOT] [--only NAME,...]")
    only = set(opts["--only"].split(",")) if "--only" in opts else None
    b = Build(a[0])
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    stem = b.stem.lower()
    made = {}

    def want(name):
        return only is None or name in only

    def emit(name, slots, rows, roots, loop, note):
        p = out / f"{stem}_{name}.frames.json"
        write_frames(p, b, rows, roots, loop, note, slots[0])
        ys = [Pose(b, r).lowest()[0] for r in rows]
        print(f"   {name}: lowest point {max(ys):+.0f} (+ = under the floor), highest lowest point {min(ys):+.0f}")
        for s in slots:
            made[f"{s:#04x}"] = str(p)

    if b.stem == "KERA":
        idle = b.slot(0)[0][0]
        shared = {}
        for s in (0x02, 0x03, 0x04, 0x23, 0x24):
            shared.setdefault(b.mmd.anim.table[s], []).append(s)
        names = {0x02: "walk", 0x03: "slow_walk", 0x04: "run"}
        for lead, gait in KERA_GAITS.items():
            name = names[lead]
            if not want(name):
                continue
            slots = sorted(shared[b.mmd.anim.table[lead]])
            travel = -b.slot(lead)[1][-1][5]
            rows, roots = kera_gait(b, lead, travel, idle, **gait)
            emit(name, slots, rows, roots, True,
                 f"Keramon's {name.replace('_', ' ')} (slot{'s' if len(slots) > 1 else ''} "
                 f"{', '.join(f'{s:#04x}' for s in slots)}): {gait['hops']} hops a loop on its one stalk-leg, the claw "
                 f"foot planted while down (it keeps its place and turn on the ground), the root {travel:.0f} units a loop "
                 "at an even pace (was Patamon's lurch: the feet glided), the stalk swinging the foot forward in the air, "
                 "the toes curling, the arms, head and feelers swinging with the bounce")

    if b.stem == "INFE" and want("poison_powder"):
        techs = [int(t) for t in b.meta["techs"]]
        slot = 0x2E + techs.index(0x20)
        fc = b.slot(slot)[2]
        bidle = b.slot(0x21)[0][0]
        strike = 21
        rows = infe_powder(b, bidle, fc, strike)
        emit("poison_powder", [slot], rows, None, False,
             f"Infermon's Poison Powder (slot {slot:#04x}): a crouch, a rear with a shudder, the puff on tick {strike} (a "
             "thrust forward, the jaw open), a fading shudder, the battle idle; the feet planted, no scale (was the fa01 "
             "capsule: 20 ticks still, then the legs tucked away by scale in one tick)")

    if b.stem in ("DIAB", "DIAX"):
        arms, legs, body = R1.diab_bones(b)
        bidle = b.slot(0x21)[0][0]
        idle_loop = b.slot(0x21)[0]
        if not R1.cycle(idle_loop, True)[1]:
            sys.exit("the battle idle is not a closed loop")
        if want("hit_front"):
            if "--bd01" not in opts:
                sys.exit("the hit from the front needs --bd01 <scratch build dir> --bd01-slot <slot>")
            g = Build(opts["--bd01"])
            if g.skel != b.skel or g.mmd.tmd.build() != b.mmd.tmd.build():
                sys.exit(f"{opts['--bd01']}: not a build of the same model")
            clip = g.slot(int(opts["--bd01-slot"], 0))[0]
            fc = b.slot(0x28)[2]
            rows = diab_hit_front(b, clip, bidle, idle_loop, fc, arms, legs, body)
            emit("hit_front_bd01", [0x28], rows, None, False,
                 f"{b.meta['name']}'s hit from the front (0x28): the glTF's own flinch bd01 at its speed ({len(clip)} ticks, "
                 f"a scratch build's slot {opts['--bd01-slot']}), from the battle idle, then the battle idle's own loop to "
                 f"tick {fc - 1}, ending on its first frame; claws out of the floor (was SkullGreymon's reel: 110 units off "
                 "the idle at both ends, a 170-unit snap on tick 2, flung up and flipped upright)")
        if want("hit_back"):
            rows = b.slot(0x29)[0]
            diab_eased(b, rows, bidle, 4, 8, arms, legs, body)
            emit("hit_back_eased", [0x29], rows, None, False,
                 f"{b.meta['name']}'s hit from behind (0x29): as before (round 1's, claws out of the floor), eased out of "
                 "the battle idle over 4 ticks and back into it over 8 (it started 200 units off it)")

    if b.stem == "KURA" and want("skirt"):
        blobs, table = list(b.mmd.anim.anims), list(b.mmd.anim.table)
        for s in (0x13, 0x18, 0x19, 0x2E):
            new, lift = kura_lift(b, s)
            print(f"   {s:#04x}: lifted up to {max(lift)} units (ticks {sum(1 for x in lift[:b.slot(s)[2]] if x)} of "
                  f"{b.slot(s)[2]}); {len(b.blob(s))} -> {len(new)} B")
            blobs.append(new)
            table[s] = len(blobs) - 1
            made[f"{s:#04x}"] = "donor"
        used = sorted({t for t in table if t is not None})
        used.remove(table[0])
        used.insert(0, table[0])
        renum = {o: i for i, o in enumerate(used)}
        data = M.Mmd(b.mmd.tmd, M.AnimBlock([None if t is None else renum[t] for t in table],
                                            [blobs[o] for o in used])).build()
        (out / f"{b.stem}.MMD").write_bytes(data)
        print(f"{out / (b.stem + '.MMD')}: donor for species_slot_splice.py (slots {', '.join(sorted(made))}), {len(data)} B")
    (out / f"{stem}_slots.json").write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8")
    print(f"{out / f'{stem}_slots.json'}: " + ",".join(f"{s}={Path(p).name}" for s, p in sorted(made.items())))


if __name__ == "__main__":
    main()
