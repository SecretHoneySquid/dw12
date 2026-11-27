# Faint (0x2B) without the glide, Flamedramon's get-up (0x2C) after WarGreymon's, and an audit of both (agent P, 2026-11-19).
#   py -3.11 -P -E work/tools/getup_faint_fixes.py audit [--species-dir DIR] [--slots 0x2B,0x2C] STEM [STEM ...]
#   py -3.11 -P -E work/tools/getup_faint_fixes.py faint STEM OUT.frames.json [--species-dir DIR] [--knock UNITS]
#   py -3.11 -P -E work/tools/getup_faint_fixes.py getup STEM DONOR FAINT.frames.json OUT.frames.json [--species-dir DIR]
#   py -3.11 -P -E work/tools/getup_faint_fixes.py keep STEM SLOT OUT.frames.json [--from FAINT.frames.json --ease N
#                                                 [--snap N]]
#   py -3.11 -P -E work/tools/getup_faint_fixes.py collapse STEM FAINT_OUT.frames.json GETUP_OUT.frames.json
# The user (2026-11-19, on the Champions' review GIFs): "flamedramons get up is very bad. he should be like wargraymon.
# he also glides when he faints. apemon alsop glides when faints."
# Why the faint glides [V, renders of the 11-18 builds]: dw1_new_species.fall_down plays DW2's knock-down (22) over the
# template's drop window, but the slot keeps the template's root records tick for tick (Tyrannomon's 0x2B takes the
# root 230 units along z over ticks 0-22; Flamedramon's body is down on tick 12, so the last 130 units slide him along
# the floor lying on his back; Ogremon's 260 over 0-27 slide Apemon 113 after he is down at tick 15, and 25 with his
# feet planted before he leaves the floor).
# audit: per slot, the landing tick (the body's centroid height within 8 % of its drop from its end value, the mesh on
# the floor), the root travel and the slide of the floor contacts (median ground-plane step of the vertices within 6
# units of the floor on two ticks running, summed) before / after it.
# faint: a frames file of the built 0x2B with the body motion kept tick for tick (decoded from the MMD) and a root
# track of its own: the same knock-back (the template's distance and direction) between take-off (the last tick with
# the feet on the floor) and the landing tick, quick out of the hit and easing into the landing, then still.
# getup: the donor's built 0x2C (WarGreymon's own DW2 get-up, 90: sit up, legs up, a spring onto the feet) carried
# onto the species' skeleton (each mapped part turns in the world as the donor's does from its battle stance; the
# hips' path scaled by the hip heights, moved from where the faint leaves them to the stance during the spring), eased
# in from the faint's last pose (the frames file given), feet planted on landing (foot_ik), ending exactly in the
# battle stance 0x21's first frame. No root motion (the body gets up where it lies).
# keep: a built slot as a frames file, as the game plays it (body and root per tick), optionally eased in from another
# frames file's last pose over N ticks. A get-up ("rise:N") starts from the faint the builder made just before it
# (fall_last); with the faint taken from a frames file the builder has no faint pose to start it from, so the get-up
# goes with it as a frames file (Apemon's as built; Gazimon's re-eased from his new faint).
# numpy + PIL (anim_sheet.Model). Writes only the files named; species dirs are read.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import anim_sheet as S  # noqa: E402
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SPECIES = ROOT / "work/out/species"
CONTACT = 6.0   # a vertex within this many units of the floor touches it


def opt(a, name, default=None):
    if name in a:
        i = a.index(name)
        v = a[i + 1]
        del a[i:i + 2]
        return v
    return default


OVERRIDE = {}   # (stem, slot) -> frames file: audit plays it (encoded as the builder would) in place of the build's


def slot_sim(model, slot):
    """Per tick [s3, r3, l3] for bones 0..n-1 (bone 0 = root motion) as the game plays the slot."""
    blob = model.mmd.anim.anims[model.mmd.anim.table[slot]]
    if (model.stem, slot) in OVERRIDE:
        import anim_gif   # the builder's encoder against the template's slot
        blob = anim_gif.frames_blob(model, OVERRIDE[(model.stem, slot)], slot)
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    return A.play(blob, model.n, ticks=fc, keep_root=True)


def verts_of(model, fr, root=None):
    pose = [(v[3:6], v[6:9]) for v in fr[1:]]
    return np.concatenate(model.world(pose, fr[0][6:9] if root is None else root))


def floor_of(model):
    """The battle stance's lowest point (y down): the floor."""
    return float(verts_of(model, slot_sim(model, 0x21)[0], (0, 0, 0))[:, 1].max())


def contact_slide(vs, floor, t0, t1):
    """Per tick t0 < t <= t1: the median ground-plane step of the vertices touching the floor at t-1 and t."""
    out = []
    for t in range(t0 + 1, t1 + 1):
        m = (vs[t - 1][:, 1] >= floor - CONTACT) & (vs[t][:, 1] >= floor - CONTACT)
        if m.sum() < 1:
            out.append(0.0)
            continue
        d = np.hypot(vs[t][m, 0] - vs[t - 1][m, 0], vs[t][m, 2] - vs[t - 1][m, 2])
        out.append(float(np.median(d)))
    return out


def landing(vs, floor):
    """The faint's landing tick: from it on, the centroid height stays within 8 % of the drop of its last value and
    the mesh's lowest point is on the floor (within 12)."""
    h = [-v[:, 1].mean() for v in vs]
    drop = max(1.0, h[0] - h[-1])
    t = len(vs) - 1
    while t > 0 and abs(h[t - 1] - h[-1]) <= max(3.0, 0.08 * drop) and vs[t - 1][:, 1].max() >= floor - 12:
        t -= 1
    return t, h


def takeoff(vs, floor, land):
    """The last tick before the landing on which the stance's floor contacts (the feet) still touch the floor."""
    feet = vs[0][:, 1] >= floor - CONTACT
    t = 0
    while t + 1 < land and (vs[t + 1][feet, 1] >= floor - CONTACT).any():
        t += 1
    return t


def audit(a):
    sdir = Path(opt(a, "--species-dir", SPECIES))
    slots = [int(x, 0) for x in opt(a, "--slots", "0x2B,0x2C").split(",")]
    while "--frames" in a:   # --frames STEM:SLOT=FILE, repeatable
        spec = opt(a, "--frames")
        who, _, path = spec.partition("=")
        st, _, sl = who.partition(":")
        OVERRIDE[(st.upper(), int(sl, 0))] = path
    rows = []
    for stem in a:
        model = S.Model(sdir / stem)
        floor = floor_of(model)
        stance = verts_of(model, slot_sim(model, 0x21)[0], (0, 0, 0))
        h_st = -stance[:, 1].min()
        for slot in slots:
            if slot >= len(model.mmd.anim.table) or model.mmd.anim.table[slot] is None:
                continue
            sim = slot_sim(model, slot)
            vs = [verts_of(model, fr) for fr in sim]
            rt = [np.array(fr[0][6:9], float) for fr in sim]
            sl = contact_slide(vs, floor, 0, len(vs) - 1)
            row = {"stem": stem, "slot": f"{slot:#04x}", "ticks": len(sim), "height": round(h_st),
                   "root_total": round(float(np.hypot(*(rt[-1] - rt[0])[[0, 2]])))}
            if slot == 0x2B:
                land, h = landing(vs, floor)
                off = takeoff(vs, floor, land)
                row.update(land=land, takeoff=off,
                           root_after=round(float(np.hypot(*(rt[-1] - rt[land])[[0, 2]]))),
                           slide_after=round(sum(sl[land:]), 1),
                           body_after=round(float(np.hypot(*(vs[-1].mean(0) - vs[land].mean(0))[[0, 2]]))),
                           root_planted=round(float(np.hypot(*(rt[off] - rt[0])[[0, 2]]))),
                           slide_planted=round(sum(sl[:off]), 1))
            else:
                row.update(slide=round(sum(sl), 1), slide_max_tick=round(max(sl) if sl else 0.0, 1),
                           end_vs_stance=round(float(np.abs(vs[-1] - rt[-1] * [1, 0, 1] - stance).max()), 1))
                if slot == 0x2C:
                    f_end = verts_of(model, slot_sim(model, 0x2B)[-1], (0, 0, 0))
                    row["start_vs_faint"] = round(float(np.abs(vs[0] - rt[0] * [1, 0, 1] - f_end).max()), 1)
            rows.append(row)
            print(json.dumps(row))
    return rows


def body_rows(sim):
    """The frames file's rows of a played slot: per tick, per bone 1..n-1 [rx, ry, rz, x, y, z]; and the bones'
    scale ([sx, sy, sz] per bone, 4096 = 1) when the slot scales any (the same every tick), else None."""
    rows = [[[float(v) for v in b[3:9]] for b in fr[1:]] for fr in sim]
    sc = [[float(v) for v in b[0:3]] for b in sim[0][1:]]
    if any(abs(v - 4096) > 1 for b in sc for v in b):
        if any(abs(x - y) > 1 for fr in sim for b, s in zip(fr[1:], sc) for x, y in zip(b[0:3], s)):
            sys.exit("the slot's scale changes over time: not kept by a frames file")
        return rows, sc
    return rows, None


def write_frames(path, doc, keys):
    """A frames file laid out one tick a line (as the other tools write them)."""
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in keys if k in doc)]
    if "root" in doc:
        lines.append(' "root": [' + ",".join(json.dumps(r, separators=(",", ":")) for r in doc["root"]) + '],')
    lines += [' "frames": [', ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in doc["frames"]), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def shove_at(u):
    """Share of the knock-back done at u (0..1 of the flight): out of the hit at speed, easing into the landing."""
    u = min(1.0, max(0.0, u))
    return 1.0 - (1.0 - u) ** 2


KNOCK = 0.45   # the faint's knock-back: at most this share of the battle stance's height


def faint(a):
    """The built faint with its body motion kept and a root track of its own (see the head of the file)."""
    sdir = Path(opt(a, "--species-dir", SPECIES))
    knock = opt(a, "--knock")   # units (0: the body goes down where it stands); default: the template's, capped
    stem, out = a[0], Path(a[1])
    model = S.Model(sdir / stem)
    sim = slot_sim(model, 0x2B)
    floor = floor_of(model)
    vs = [verts_of(model, fr) for fr in sim]
    land, _ = landing(vs, floor)
    off = takeoff(vs, floor, land)
    stance = verts_of(model, slot_sim(model, 0x21)[0], (0, 0, 0))
    height = -stance[:, 1].min()
    old = np.array([fr[0][6:9] for fr in sim], float)
    d_old = old[-1] - old[0]
    # backward (+z: the stance faces -z), away from the hitter: the templates' knock-backs went the way their own
    # bodies fell (Tyrannomon's and Ogremon's forward, 230 / 260 along -z), while DW2's knock-down 22 puts Flamedramon
    # and Apemon on their backs: they flew toward the hitter, landing on their backs
    dist = min(float(np.hypot(d_old[0], d_old[2])), KNOCK * height) if knock is None else float(knock)
    unit = np.array([0.0, 0.0, 1.0])
    root = []
    for t in range(len(sim)):
        k = 0.0 if t <= off else shove_at((t - off) / max(1, land - off))
        p = unit * dist * k
        root.append([0.0, 0.0, 0.0, round(float(p[0]), 1) + 0.0, 0.0, round(float(p[2]), 1) + 0.0])
    rows, sc = body_rows(sim)
    doc = {"_comment": (f"{stem}'s faint (slot 0x2B; getup_faint_fixes.py faint, from the build of "
                        f"{(sdir / stem / (stem + '.MMD')).stat().st_mtime_ns // 10**9}): the built body motion tick for "
                        f"tick, with a root track of its own: a knock-back of {dist:.0f} units backward (+z, away from the hitter), "
                        f"from take-off (tick {off}) to the landing (tick {land}), then still (the template's root went "
                        f"{np.hypot(d_old[0], d_old[2]):.0f} along ({d_old[0]:.0f}, {d_old[2]:.0f}) to tick "
                        f"{int(np.nonzero(np.abs(old - old[-1]).sum(1) > 0.5)[0].max(initial=-1)) + 1}, sliding him on "
                        f"the floor). Per tick, per bone 1..n-1: [rx, ry, rz, x, y, z]; root: bone 0 per tick."),
           "stem": stem, "bone_count": model.n, "skeleton": [list(x) for x in model.skel], "loop": False,
           "land": land, "takeoff": off, "frames": [[[round(v, 1) for v in b] for b in f] for f in rows],
           "root": root}
    if sc:
        doc["scale"] = sc
    write_frames(out, doc, ("_comment", "stem", "bone_count", "skeleton", "loop", "land", "takeoff", "scale"))
    print(f"{out}: {len(rows)} ticks, take-off {off}, landing {land}, knock-back {dist:.0f} along "
          f"({unit[0]:.2f}, {unit[2]:.2f}) (template {np.hypot(d_old[0], d_old[2]):.0f} along ({d_old[0]:.0f}, "
          f"{d_old[2]:.0f})), height {height:.0f}")


# getup: per (species, donor): the species' bone -> the donor's bone whose turn (from its battle stance) it takes; the
# pelvises (their path, and the frame the root-level parts ride in); the leg roots (the hips' height ratio scales the
# path); the feet planted from the landing (IK chain, foot bone); the donor's spring (the ticks the body is in the
# air: where the hips move from where the faint left them to over the feet). Bones not listed keep their stance
# turn on their parent (root-level ones ride on the pelvis), eased from the faint's.
GETUP = {
    ("FLAM", "WARG"): {
        # hips 1, torso 14 (head 15, arms 16-17 (+x) / 18-19), legs 7-8-9-10 (+x) / 2-4-5-6, tail 11-13, 20 under
        # the head; WarGreymon: belt 2, torso 5 (neck 22 -> head 21, arms 8-10 (+x) / 13-14), legs 15-16-23 (+x) /
        # 20-25-17
        "bones": {1: 2, 14: 5, 16: 8, 17: 10, 18: 13, 19: 14,
                  7: 15, 8: 16, 9: 16, 10: 23, 2: 20, 4: 25, 5: 25, 6: 17},
        "pelvis": (1, 2), "legroot": (7, 15),
        "feet": [((7, 8, 9), 10), ((2, 4, 5), 6)],
        "spring": (9, 13), "land": 14, "ease_in": 5, "ease_out": 6,
        # turned up about their own origins (in this order) wherever they reach under the floor: the tail rides on
        # the hips and dug in as he curled up and after the landing, his big helmet as WarGreymon's head tipped back,
        # his gauntlets where WarGreymon's hands push on the floor
        "swing": [11, 15, 18, 16],
    },
}


def mats(skel, rows9):
    """World (R, T) per bone of one tick (rows: bones 1..n-1, 9 values), numpy."""
    import dw1_new_species as NS
    w = M.world_matrices(skel, NS.pose_of([[0] * 9] + rows9))
    return [np.array(r, float) for r, _ in w], [np.array(t, float) for _, t in w]


def lowest(model, rows9):
    pose = [(b[3:6], b[6:9]) for b in rows9]
    return float(np.concatenate(model.world(pose, (0, 0, 0)))[:, 1].max())


def sub_low(model, r, bones):
    """(lowest y (y down), that vertex) of the meshes of `bones` in Rig r's pose."""
    best = (-1e9, None)
    for b in bones:
        o = model.skel[b][0]
        if o < 0 or not len(model.verts[o]):
            continue
        w = model.verts[o] @ r.R[b].T + r.T[b]
        i = int(np.argmax(w[:, 1]))
        if w[i, 1] > best[0]:
            best = (float(w[i, 1]), w[i])
    return best


def swing_clear(model, r, b, floor):
    """Turn bone b (and what hangs on it) up about its origin, the least that keeps its meshes on the floor."""
    from dw1_roof_anims import axis_rot
    sub = r.subtree(b)
    y, v = sub_low(model, r, sub)
    if v is None or y <= floor + 1.0:
        return 0.0
    lever = v - r.T[b]
    axis = np.cross(lever, [0.0, -1.0, 0.0])
    if np.linalg.norm(axis) < 1e-6:
        return 0.0
    axis = axis / np.linalg.norm(axis)
    lo, hi = 0.0, 120.0
    for _ in range(18):
        mid = (lo + hi) / 2
        t_ = r.copy()
        t_.rotate(b, axis_rot(axis, mid))
        if sub_low(model, t_, sub)[0] > floor + 1.0:
            lo = mid
        else:
            hi = mid
    r.rotate(b, axis_rot(axis, hi))
    return hi


def turn_between(ra, rb, w):
    """World rotation a fraction w of the way from ra to rb (slerp)."""
    import dw1_new_species as NS
    a_ = A.decompose_f(ra.tolist(), (0, 0, 0))[3:6]
    b_ = A.decompose_f(rb.tolist(), (0, 0, 0))[3:6]
    return np.array(M.rot_matrix(*NS._slerp_angles(a_, b_, w, a_)), float)


def getup(a):
    """The donor's built get-up on the species' skeleton (see the head of the file)."""
    import dw1_new_species as NS
    from dw1_roof_anims import Rig
    sdir = Path(opt(a, "--species-dir", SPECIES))
    no_lift = "--no-lift" in a   # diagnostics: the frames before the floor lift
    if no_lift:
        a.remove("--no-lift")
    stem, donor, faint_file, out = a[0].upper(), a[1].upper(), Path(a[2]), Path(a[3])
    cfg = GETUP[(stem, donor)]
    tm, dm = S.Model(sdir / stem), S.Model(sdir / donor)
    home_t = Rig(sdir / stem, slot=0x21, tick=0)
    home_d = Rig(sdir / donor, slot=0x21, tick=0)
    home9 = [[4096.0] * 3 + v for v in home_t.values]
    dsim = slot_sim(dm, 0x2C)
    if any(abs(v) > 0.5 for fr in dsim for v in fr[0][6:9]):
        sys.exit(f"{donor} 0x2C moves its root: not handled")
    n = len(dsim)
    spec = json.loads(faint_file.read_text(encoding="utf-8"))
    if spec["bone_count"] != tm.n:
        sys.exit(f"{faint_file}: another skeleton")
    start9 = [[4096.0] * 3 + [float(v) for v in b] for b in spec["frames"][-1]]   # the faint's last pose
    _, t_start = mats(tm.skel, start9)
    pt, pd = cfg["pelvis"]
    s = home_t.T[cfg["legroot"][0]][1] / home_d.T[cfg["legroot"][1]][1]   # hip heights (y down: both negative)
    d_w = [mats(dm.skel, [list(map(float, b)) for b in fr[1:]]) for fr in dsim]
    sp0, sp1 = cfg["spring"]
    c0 = t_start[pt] - (home_t.T[pt] + s * (d_w[0][1][pd] - home_d.T[pd]))
    floor = lowest(tm, home9)
    swings = {}
    frames = []
    for t in range(n):
        Rd, Td = d_w[t]
        dpel = Rd[pd] @ home_d.R[pd].T
        c = c0 * (1.0 - NS._smooth((t - sp0) / max(1, sp1 - sp0)))
        P = home_t.T[pt] + s * (Td[pd] - home_d.T[pd]) + c
        r = home_t.copy()
        done = set()

        def place(j):
            if j in done:
                return
            p = tm.skel[j][1]
            if p > 0:
                place(p)
            if j in cfg["bones"]:
                m = cfg["bones"][j]
                r.R[j] = Rd[m] @ home_d.R[m].T @ home_t.R[j]
            elif p > 0:
                r.R[j] = r.R[p] @ home_t.R[p].T @ home_t.R[j]
            else:
                r.R[j] = dpel @ home_t.R[j]
            if p > 0:
                r.T[j] = r.T[p] + r.R[p] @ (home_t.R[p].T @ (home_t.T[j] - home_t.T[p]))
            else:
                r.T[j] = P + dpel @ (home_t.T[j] - home_t.T[pt])
            done.add(j)

        for j in range(1, tm.n):
            place(j)
        if t >= cfg["land"]:   # the planted feet flat, as in the stance
            w = min(1.0, (t - cfg["land"] + 1) / 2)
            for _, leaf in cfg["feet"]:
                r.R[leaf] = turn_between(r.R[leaf], home_t.R[leaf], w)
        frames.append([[4096.0] * 3 + v for v in r.frame()])
    A.unwrap_euler(frames)
    NS.ease_from(frames, start9, cfg["ease_in"])
    NS.ease_to(frames, home9, n - 1 - cfg["ease_out"])
    # the feet planted where the stance has them, from the landing on (blended in over 2 ticks)
    land = cfg["land"]
    chains = [(list(ch), leaf) for ch, leaf in cfg["feet"]]
    targets = []
    for t in range(land, n):
        _, T_ = mats(tm.skel, frames[t])
        w = min(1.0, (t - land + 1) / 2)
        targets.append([list((1 - w) * T_[leaf] + w * home_t.T[leaf]) for _, leaf in chains])
    tail = frames[land:]
    NS.foot_ik(tail, targets, tm.skel, chains)
    frames[land:] = tail
    # parts that reach under the floor turned up (after the eases: an eased tick is a blend of two poses)
    for t in range(1, n - 1):
        r = home_t.copy()
        r.R, r.T = mats(tm.skel, frames[t])
        for b in cfg.get("swing", []):
            swings.setdefault(b, []).append(round(swing_clear(tm, r, b, floor), 1))
        frames[t] = [[4096.0] * 3 + v for v in r.frame()]
    frames[-1] = [list(b) for b in home9]
    A.unwrap_euler(frames)
    # nothing under the floor: the body (root-level bones) lifted where its lowest point goes under the stance's
    need = [max(0.0, lowest(tm, fr) - floor - 1.0) for fr in frames]
    wide = [max(need[max(0, f - 1):f + 2]) for f in range(n)]
    lift = [sum(wide[max(0, f - 1):f + 2]) / len(wide[max(0, f - 1):f + 2]) for f in range(n)]
    lift[0] = lift[-1] = 0.0
    if no_lift:
        lift = [0.0] * n
    for fr, dy in zip(frames, lift):
        for j in range(1, tm.n):
            if tm.skel[j][1] == 0:
                fr[j - 1][7] -= dy
    lows = [lowest(tm, fr) - floor for fr in frames]
    rows = [[[round(v, 1) for v in b[3:9]] for b in fr] for fr in frames]
    doc = {"_comment": (f"{stem}'s get-up (slots 0x2C and 0x15; getup_faint_fixes.py getup {stem} {donor}): "
                        f"{donor}'s built 0x2C (its own DW2 get-up: sit up, legs up, a spring onto the feet; no flip) "
                        f"on this skeleton, each mapped part turning in the world as the donor's does from its battle "
                        f"stance, the hips' path scaled {s:.2f}, starting from the faint's last pose "
                        f"({faint_file.name}, eased over {cfg['ease_in']} ticks; the hips move to over the feet in "
                        f"the spring, ticks {sp0}-{sp1}), feet planted from tick {land}, ending in the battle stance "
                        f"0x21's first frame (its last {cfg['ease_out']} ticks eased). No root motion. Per tick, per "
                        f"bone 1..n-1: [rx, ry, rz, x, y, z]; root: bone 0 per tick."),
           "stem": stem, "bone_count": tm.n, "skeleton": [list(x) for x in tm.skel], "loop": False,
           "frames": rows, "root": [[0.0] * 6 for _ in range(n)]}
    write_frames(out, doc, ("_comment", "stem", "bone_count", "skeleton", "loop"))
    print("swings (degrees per tick): " + "; ".join(f"{b}: {v}" for b, v in swings.items()))
    print(f"{out}: {n} ticks; lift {max(lift):.1f}; lowest under the floor per tick "
          f"{[round(v) for v in lows]} (y down; + = under)")


# collapse: a four-legged species' faint and get-up made from its battle stance (Gazimon: DW2's knock-down put him on his
# back, legs in the air and splayed; the user, 2026-11-19: "gazimon ... faint, are broken"): the hit tips him back
# (head tossed, ears thrown back), the legs give and he rolls over onto his side, the body lowered onto the floor,
# the head and the upper legs drooping onto it, every part that would reach under the floor turned up about its own
# joint; a short knock-back during the fall only, then still. The get-up plays it back the other way (the head
# lifts, he rolls up onto his feet), then eases into the stance; no root motion.
COLLAPSE = {
    "GAZI": {
        # chest 24 (head 1: jaw 2, ears 4 / 5; fore legs 6 / 9), hips 12 (tail 13, hind legs 16 / 20)
        "body": (24, 12), "center": 24, "head": 1, "ears": (4, 5), "tail": 13,
        "legs": (6, 9, 16, 20), "up_legs": (6, 16), "hind_feet": (19, 23),
        "roll": -84.0,        # degrees about z: - puts his -x side down (his belly and legs toward +x)
        "ticks": 21, "impact": 3, "down": 11, "knock": 70.0, "shift": 0.45,
        "getup_ticks": 26, "getup_rise": (3, 17),
    },
}


def settle_down(model, r, b, floor, cap):
    """Turn bone b (and what hangs on it) down about its origin until its meshes reach the floor, at most cap degrees."""
    from dw1_roof_anims import axis_rot
    sub = r.subtree(b)
    y, _ = sub_low(model, r, sub)
    if y >= floor - 0.5:
        return 0.0
    pts = np.concatenate([model.verts[model.skel[x][0]] @ r.R[x].T + r.T[x] for x in sub
                          if model.skel[x][0] >= 0 and len(model.verts[model.skel[x][0]])])
    lever = pts.mean(0) - r.T[b]
    axis = np.cross(lever, [0.0, 1.0, 0.0])
    if np.linalg.norm(axis) < 1e-6:
        return 0.0
    axis = axis / np.linalg.norm(axis)
    t_ = r.copy()
    t_.rotate(b, axis_rot(axis, cap))
    if sub_low(model, t_, sub)[0] < floor:
        r.rotate(b, axis_rot(axis, cap))
        return cap
    lo, hi = 0.0, cap
    for _ in range(16):
        mid = (lo + hi) / 2
        t_ = r.copy()
        t_.rotate(b, axis_rot(axis, mid))
        if sub_low(model, t_, sub)[0] < floor:
            lo = mid
        else:
            hi = mid
    r.rotate(b, axis_rot(axis, lo))
    return lo


def collapse_pose(model, base, cfg, floor, w, k_imp, k_head, k_ear, pivot, drop, shift, rest=None, k_flop=None):
    """One pose: the stance tipped by the impact (k_imp), rolled w of the way over, lowered, drooped (k_head). floor:
    the stance's lowest point (nothing goes deeper); rest: where lying parts settle (y 0, the ground, where the stance
    stands in it)."""
    rest = floor if rest is None else rest
    floor = floor + (rest - floor) * min(1.0, 1.5 * w)   # the stance's own depth while on his feet, the ground lying
    from dw1_roof_anims import axis_rot
    from dw1_warg_anims import turn
    r = base.copy()
    for e in cfg["ears"]:   # thrown back with the hit, folded along the neck while he lies
        r.rotate(e, axis_rot(r.R[cfg["head"]][:, 0], -45.0 * k_ear))
    q = axis_rot((1.0, 0.0, 0.0), -8.0 * k_imp)
    for b in cfg["body"]:
        turn(r, b, q, pivot)
    r.rotate(cfg["head"], axis_rot((1.0, 0.0, 0.0), -15.0 * k_imp))
    c = r.T[cfg["center"]].copy()
    q = axis_rot((0.0, 0.0, 1.0), cfg["roll"] * w)
    for b in cfg["body"]:
        turn(r, b, q, c)
    r.translate((shift * w, drop * w, 0.0))
    for b in cfg["legs"]:
        swing_clear(model, r, b, floor)
    if w > 0.5:   # the upper legs and the head come to rest on the floor (or on the legs under them)
        for b in cfg["up_legs"]:
            settle_down(model, r, b, rest, 30.0 * min(1.0, (w - 0.5) / 0.5))
    if k_head > 0:
        settle_down(model, r, cfg["head"], rest, 40.0 * k_head)
    k_flop = k_head if k_flop is None else k_flop
    if k_flop > 0:
        for e in cfg["ears"]:   # the ears flop onto the floor (the upper one stood up like a mast)
            settle_down(model, r, e, rest, 80.0 * k_flop)
    for b in (cfg["tail"],) + tuple(cfg["ears"]) + (cfg["head"],):
        swing_clear(model, r, b, floor)
    if cfg["tail"] and w > 0.5:
        settle_down(model, r, cfg["tail"], rest, 25.0 * min(1.0, (w - 0.5) / 0.5))
    y, _ = sub_low(model, r, range(1, model.n))
    if y > floor + 0.5:   # still under: the whole body up
        r.translate((0.0, floor - y, 0.0))
    return r


def collapse(a):
    """Faint and get-up frames files for a four-legged species (see COLLAPSE)."""
    from dw1_roof_anims import Rig
    from dw1_mgru_hits import mesh_of, pivot_of
    from dw1_warg_anims import hermite
    import dw1_new_species as NS
    sdir = Path(opt(a, "--species-dir", SPECIES))
    stem, faint_out, getup_out = a[0].upper(), Path(a[1]), Path(a[2])
    cfg = COLLAPSE[stem]
    model = S.Model(sdir / stem)
    base = Rig(sdir / stem, slot=0x21, tick=0)
    floor = sub_low(model, base, range(1, model.n))[0]
    rest = min(floor, 0.0)   # lying, on the ground (Gazimon's stance claws stand 4 in it)
    pivot = pivot_of(base, {"pivot": "toe"}, cfg["hind_feet"], -8.0, mesh_of(base), 0x2B)
    h_c = -base.T[cfg["center"]][1]
    # where the rolled body rests: lowered until its trunk (body parts and head, not the limbs) is on the floor
    full = collapse_pose(model, base, cfg, 1e9, 1.0, 0.0, 0.0, 1.0, pivot, 0.0, 0.0)
    trunk = [b for b in range(1, model.n) if b in cfg["body"] or b == cfg["head"]]
    drop = rest - sub_low(model, full, trunk)[0]
    shift = (1.0 if cfg["roll"] > 0 else -1.0) * cfg["shift"] * h_c
    n, t_imp, t_down = cfg["ticks"], cfg["impact"], cfg["down"]
    poses = []
    for t in range(n):
        u = min(1.0, max(0.0, (t - t_imp) / (t_down - t_imp)))
        w = 1.0 - math.cos(u * math.pi / 2)   # gravity: slow off the feet, fastest as he lands
        k_imp = hermite([(0, 0.0), (2, 1.0), (5, 0.6), (t_down, 0.0)], t)
        k_head = hermite([(t_down - 2, 0.0), (t_down + 3, 1.0)], t)
        k_ear = hermite([(0, 0.0), (3, 1.0)], t)
        poses.append(collapse_pose(model, base, cfg, floor, w, k_imp, k_head, k_ear, pivot, drop, shift, rest))
    rows = [r.frame() for r in poses]
    knock = cfg["knock"]
    root = [[0.0, 0.0, 0.0, 0.0, 0.0, round(knock * shove_at(max(0.0, t - 1) / (t_down - 1)), 1) + 0.0]
            for t in range(n)]
    lows = [round(sub_low(model, r, range(1, model.n))[0], 1) for r in poses]
    doc = {"_comment": (f"{stem}'s faint (slot 0x2B; getup_faint_fixes.py collapse): from his battle stance the hit tips "
                        f"him back (head tossed, ears thrown back), his legs give and he rolls over onto his side "
                        f"({abs(cfg['roll']):.0f} degrees), down on the floor on tick {t_down}, the head and upper legs "
                        f"drooping onto it, still to the end; root: a knock-back of {knock:.0f} (+z, back) during the "
                        f"fall only. Per tick, per bone 1..n-1: [rx, ry, rz, x, y, z]; root: bone 0 per tick."),
           "stem": stem, "bone_count": model.n, "skeleton": [list(x) for x in model.skel], "loop": False,
           "land": t_down, "frames": [[[round(v, 1) for v in b] for b in f] for f in rows], "root": root}
    write_frames(faint_out, doc, ("_comment", "stem", "bone_count", "skeleton", "loop", "land"))
    print(f"{faint_out}: {n} ticks, down on tick {t_down}, drop {drop:.0f}, shift {shift:.0f}; lowest point per tick "
          f"(y down, + = under the ground; the stance's {floor:.1f}) {lows}")
    # the get-up: the fall played back (no impact), from the faint's last pose, then into the stance
    m, (r0, r1) = cfg["getup_ticks"], cfg["getup_rise"]
    home9 = [[4096.0] * 3 + v for v in base.values]
    gp = []
    for t in range(m):
        u = min(1.0, max(0.0, (t - r0) / (r1 - r0)))
        w = 1.0 - NS._smooth(u)
        k_head = 1.0 - hermite([(0, 0.0), (r0 + 2, 1.0)], t)
        k_ear = 1.0 - hermite([(r1 - 4, 0.0), (r1 + 2, 1.0)], t)
        gp.append(collapse_pose(model, base, cfg, floor, w, 0.0, k_head, k_ear, pivot, drop, shift, rest,
                                k_flop=max(k_head, w)))
    grows = [[[4096.0] * 3 + v for v in r.frame()] for r in gp]
    A.unwrap_euler(grows)
    last = [[4096.0] * 3 + [float(v) for v in b] for b in rows[-1]]
    NS.ease_from(grows, last, 2)
    NS.ease_to(grows, home9, r1)
    grows[-1] = [list(b) for b in home9]
    glows = [round(lowest(model, fr), 1) for fr in grows]
    gdoc = {"_comment": (f"{stem}'s get-up (slots 0x2C and 0x15; getup_faint_fixes.py collapse): from the faint's last "
                         f"pose ({faint_out.name}) the head lifts, he rolls back up onto his feet (ticks {r0}-{r1}), "
                         f"the ears come up, into the battle stance 0x21's first frame; no root motion. Per tick, per "
                         f"bone 1..n-1: [rx, ry, rz, x, y, z]; root: bone 0 per tick."),
            "stem": stem, "bone_count": model.n, "skeleton": [list(x) for x in model.skel], "loop": False,
            "frames": [[[round(v, 1) for v in b[3:9]] for b in f] for f in grows], "root": [[0.0] * 6 for _ in range(m)]}
    write_frames(getup_out, gdoc, ("_comment", "stem", "bone_count", "skeleton", "loop"))
    print(f"{getup_out}: {m} ticks; lowest vs the floor per tick {glows}")


def keep(a):
    import dw1_new_species as NS
    sdir = Path(opt(a, "--species-dir", SPECIES))
    src = opt(a, "--from")
    ease = int(opt(a, "--ease", 6))
    snap = int(opt(a, "--snap", 0))   # the first SNAP ticks lowered back onto the floor where they float
    stem, slot, out = a[0].upper(), int(a[1], 0), Path(a[2])
    model = S.Model(sdir / stem)
    sim = slot_sim(model, slot)
    rows, sc = body_rows(sim)
    frames = [[[4096.0] * 3 + b for b in fr] for fr in rows]
    note = ""
    if src:
        spec = json.loads(Path(src).read_text(encoding="utf-8"))
        start = [[4096.0] * 3 + [float(v) for v in b] for b in spec["frames"][-1]]
        NS.ease_from(frames, start, ease)
        note = f", eased in over {ease} ticks from the last pose of {Path(src).name}"
        if snap:
            # the builder's ground clamp lifts a whole get-up by its deepest moment, spread over the frames round it:
            # DW2's get-ups dip in their first ticks, so frame 0 started 30-78 above the faint's last pose and
            # floated down (Gizamon 76). Lying, the body stays on the floor of the faint's last pose.
            fl = lowest(model, start)
            for t in range(min(len(frames), snap + 2)):
                k = 1.0 if t < snap else (snap + 2 - t) / 3
                dy = (fl - lowest(model, frames[t])) * k
                if dy > 0:
                    for j in range(1, model.n):
                        if model.skel[j][1] == 0:
                            frames[t][j - 1][7] += dy
            note += f", its first {snap} ticks set down on that floor"
    root = [[round(float(v), 1) + 0.0 for v in fr[0][3:9]] for fr in sim]
    doc = {"_comment": (f"{stem}'s slot {slot:#04x} as built (getup_faint_fixes.py keep, from the build of "
                        f"{(sdir / stem / (stem + '.MMD')).stat().st_mtime_ns // 10**9}){note}: per tick, per bone "
                        f"1..n-1 [rx, ry, rz, x, y, z]; root: bone 0 per tick as the game plays it."),
           "stem": stem, "bone_count": model.n, "skeleton": [list(x) for x in model.skel], "loop": False,
           "frames": [[[round(v, 1) for v in b[3:9]] for b in f] for f in frames], "root": root}
    if sc:
        doc["scale"] = sc
    write_frames(out, doc, ("_comment", "stem", "bone_count", "skeleton", "loop", "scale"))
    print(f"{out}: {len(frames)} ticks{note}")


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__ or "usage: getup_faint_fixes.py audit|faint|getup ...")
    cmd = a.pop(0)
    if cmd == "audit":
        audit(a)
    elif cmd == "faint":
        faint(a)
    elif cmd == "getup":
        getup(a)
    elif cmd == "keep":
        keep(a)
    elif cmd == "collapse":
        collapse(a)
    else:
        sys.exit(f"unknown command {cmd}")


if __name__ == "__main__":
    main()
