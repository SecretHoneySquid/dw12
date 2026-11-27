# WarGreymon's hit from behind (slot 0x29) as a stumble forward on his feet (agent W, 2026-11-19). The user, on the
# belly fall (hit_falls.py's warg_fall_back): "wargraymon is just too much, no need to faceplant. He can just stutter
# forwards."
#   py -3.11 -P -E work/tools/warg_stumble.py make  [--species-dir DIR] [--out FILE]
#   py -3.11 -P -E work/tools/warg_stumble.py check [--species-dir DIR] [--out FILE]
# make writes work/species/warg_stumble_back.frames.json (for dw1_new_species.py --slot-frames, species.json
# "slot_frames" 0x29), made from the build's battle stance (0x21 tick 0; work/out/species/WARG). check plays the file
# as the game would (the builder's encoder and mouth pass at the file's "tol") and prints the per-tick turns, the
# depth under the floor, how far the planted feet stray, the root, the vertex spikes, the sound cue and
# species_anim_check's verdict for the slot (the blob swapped into a loaded copy of the build, in memory).
#
# The motion (41 ticks = MetalGreymon's 0x29, the slot's length; the hit state lasts until it ends):
# - t0: the battle stance exactly. The impact (t1-t4): the hips are shoved forward over the feet, the chest is thrown
#   forward on top (32 degrees, the hips 10 more), the head lags and comes up, the arms fly back and out, the waist
#   plates and the back shields swing back.
# - Two short, heavy catching steps: the rear (right) foot t3-t8, then the left t8-t13, 100 units each, lifted ~35
#   (feet up before they move: the lift rises faster than the travel, no glide), the hips dipping into each landing
#   and swaying over the standing foot, the arms swinging out for balance.
# - Both feet down from t13 on their battle-stance spots 100 units ahead; the body's way forward is caught: the
#   knees give (dip), the chest comes back up, a small rock back, and he settles into the battle stance (~t33; the
#   stance exactly from t37).
# - root: the knock-back, 100 forward (-z; MetalGreymon's own net travel, template_travel), only while a foot is in
#   the air (t3-t13), still afterwards. The planted feet are fixed in the world (their targets are world points minus
#   the root), so nothing slides.
# - The jaw (bone 21) stays at the stance's: the mouth pass ("hit") opens it on the impact.
# Legs: two-bone IK per tick (thigh 15 / 20 -> shin 16 / 25 -> foot 23 / 17), started from the stance leg each tick,
# the knee bent the way it is in the stance; feet flat as in the stance when planted, a few degrees toe down / toe up
# in the swing, the ankle raised wherever the swinging foot would touch the floor.
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dw1_roof_anims import Rig, axis_rot  # noqa: E402
from dw1_warg_anims import hermite  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
X = np.array((1.0, 0.0, 0.0))
Y = np.array((0.0, 1.0, 0.0))
Z = np.array((0.0, 0.0, 1.0))
SLOT, TICKS = 0x29, 41
OUT = ROOT / "work/species/warg_stumble_back.frames.json"

# WarGreymon's bones (the build's skeleton; dw1_warg_anims.py): root-level pelvis 2, chest 5, waist plates 18 / 24
# (sides) / 19 (front), thighs 15 / 20; on the chest: back shields 6 / 7, shoulder pads 8 / 13 -> arms 10 / 14, neck
# 22 -> head 21 (the jaw of the mouth record); legs thigh -> shin -> foot (+x side first). Meshless anchors 1 3 4 9 11
# 12 follow their parents.
PELVIS, CHEST, NECK, JAW = 2, 5, 22, 21
ROOT_LEVEL = (2, 5, 15, 18, 19, 20, 24)
PADS, ARMS, SHIELDS = (8, 13), (10, 14), (6, 7)
SIDE_PLATES, FRONT_PLATE = (18, 24), 19
LEGS = ((15, 16, 23, 1.0), (20, 25, 17, -1.0))   # thigh, shin, foot, side (+x / -x)

KNOCK = 100.0                      # MetalGreymon's 0x29 net travel (hit_falls.template_travel: 100)
# the steps: (leg index, lift-off tick, landing tick, lift)
STEPS = [(0, 3, 8, 38.0), (1, 8, 13, 34.0)]

# curves (tick, value); hermite (no stop at each key); 0 at t0 and from the settle on
K_PEL_Z = [(0, 0), (2, -12), (4, -30), (8, -62), (12, -98), (15, -112), (18, -110), (22, -97), (28, -101.5),
           (34, -100)]          # the pelvis's way forward in the world (the root's knock-back included)
K_DIP = [(0, 0), (3, 8), (6, 12), (8, 22), (10, 16), (13, 30), (16, 34), (21, 22), (27, 8), (33, 1), (36, 0)]   # down
K_SWAY = [(0, 0), (3, -6), (5.5, -13), (8, 0), (10.5, 12), (13, 5), (17, 0)]          # x: over the standing foot
K_YAW = [(0, 0), (3, 2), (5.5, 5), (8, 0), (10.5, -5), (13, -1), (17, 0)]             # hips (deg about y)
K_PEL_PITCH = [(0, 0), (2, 5), (4, 10), (9, 9), (13, 7), (16, 3), (20, -2), (26, 1), (32, -0.3), (35, 0)]   # + fwd
K_LEAN = [(0, 0), (2, 19), (4, 32), (8, 27), (12, 22), (15, 13), (19, -5), (25, 2.5), (31, -0.5), (35, 0)]  # chest
K_HEAD = [(0, 0), (2, -13), (4, -9), (7, 3), (12, 4), (16, -2), (20, -6), (26, 1), (32, 0)]       # neck (+ down)
# (back: 38, not a draft's 48, whose gauntlet tips whipped 165 units a tick at t2: too light for him)
K_ARM_BACK = [(0, 0), (2, 26), (4, 38), (7, 20), (10, -8), (13, -10), (17, 4), (23, 2), (29, 0)]   # + back
# (out: half of a first draft's 26, whose arms rose near level from the front: a cartoon balance)
K_ARM_OUT = [(0, 0), (2, 5), (4, 8), (8, 10), (11, 12), (14, 9), (19, 3), (26, 0.5), (31, 0)]     # + out
K_SHIELD = [(0, 0), (2, -7), (4, -11), (8, -4), (13, 3), (17, 2), (23, 0)]              # + forward / down
K_PLATE = [(0, 0), (2, 7), (4, 9), (8, 2), (13, -4), (17, -2), (23, 0)]                 # + back (lag)
SETTLE = 37                        # from here on the stance exactly (the last ticks)
# the file's encoder precision ("tol", in place of the build's x1 = rot 6 / loc 1): the error stacking down hips ->
# thigh -> shin -> foot put the planted toes up to 2.1 under the floor and the feet 3.4 off their spots at x1; at rot
# 3 / loc 1 1.2 and 2.0, for ~490 B more (finer tols gain little: the rest is the integer angles' quantization)
TOL = {"rot": 3, "loc": 1}
# MetalGreymon's 0x29 has one cue: the knock-down's landing thud (bank 1 note 5) on frame 12, mid-swing here; put on
# the heavy second footfall instead (frame 14 = tick 13, the left foot down)
SOUND_FRAMES = [14]


def smooth(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def root_z(t):
    """The knock-back: only while a foot is in the air (first lift-off .. last landing), then still."""
    t0, t1 = STEPS[0][1], STEPS[-1][2]
    return -KNOCK * smooth((t - t0) / (t1 - t0))


def turn_about(r, bones, Q, pivot):
    pivot = np.asarray(pivot, float)
    done = set()
    for b in bones:
        for x in r.subtree(b):
            if x in done:
                continue
            done.add(x)
            r.R[x] = Q @ r.R[x]
            r.T[x] = Q @ (r.T[x] - pivot) + pivot


def mesh_low(r, verts, b):
    v = verts[b]
    return float((v @ r.R[b].T + r.T[b])[:, 1].max())


def foot_plan(base, t):
    """Per leg: (world ankle target, toe pitch in degrees (+ toe down), swinging?) at tick t."""
    out = []
    for li, (_, _, c, _) in enumerate(LEGS):
        p = base.T[c].copy()
        steps = [s for s in STEPS if s[0] == li]
        where, pitch, swing = p, 0.0, False
        for _, ta, tb, lift in steps:
            if t >= tb:
                where = p + np.array([0.0, 0.0, -KNOCK])
            elif t > ta:
                u = (t - ta) / (tb - ta)
                s = smooth(u)
                where = p + np.array([0.0, -lift * math.sin(math.pi * u) ** 0.85, -KNOCK * s])
                pitch = 5.0 * math.sin(math.pi * min(1.0, u / 0.6)) if u < 0.6 else -4.0 * math.sin(
                    math.pi * (u - 0.6) / 0.4)
                swing = True
        out.append((where, pitch, swing))
    return out


def pose(base, verts, t):
    """The rig at tick t (model space, the root's offset taken out) and the root's z."""
    rz = root_z(t)
    r = base.copy()
    P0 = base.T[PELVIS].copy()
    # hips: pitched, yawed with the stepping leg, put where the stumble has carried them
    Q = axis_rot(Y, hermite(K_YAW, t)) @ axis_rot(X, hermite(K_PEL_PITCH, t))
    off = np.array([hermite(K_SWAY, t), hermite(K_DIP, t), hermite(K_PEL_Z, t) - rz])
    turn_about(r, ROOT_LEVEL, Q, P0)
    for b in ROOT_LEVEL:
        for x in r.subtree(b):
            r.T[x] = r.T[x] + off
    # the chest thrown forward on top, a little against the hips' yaw
    r.rotate(CHEST, axis_rot(Y, -0.5 * hermite(K_YAW, t)) @ axis_rot(X, hermite(K_LEAN, t)))
    r.rotate(NECK, axis_rot(X, hermite(K_HEAD, t)))
    back, out = hermite(K_ARM_BACK, t), hermite(K_ARM_OUT, t)
    for arm, side in zip(ARMS, (1.0, -1.0)):
        r.rotate(arm, axis_rot(Z, -side * out) @ axis_rot(X, back))
    for pad, side in zip(PADS, (1.0, -1.0)):
        r.rotate(pad, axis_rot(Z, -side * 0.3 * out))
    sh = hermite(K_SHIELD, t)
    for b in SHIELDS:
        r.rotate(b, axis_rot(X, sh))
    pl = hermite(K_PLATE, t)
    r.rotate(FRONT_PLATE, axis_rot(X, pl))
    # legs onto the feet's world spots (minus the root), the knee bent as in the stance
    plan = foot_plan(base, t)
    for (a, b, c, side), (where, pitch, swing) in zip(LEGS, plan):
        target = where - np.array([0.0, 0.0, rz])
        for _ in range(3):
            pole = base.T[b] - (base.T[a] + base.T[c]) / 2
            pole = Q @ pole
            r.ik(a, b, c, target, pole)
            want = axis_rot(X, pitch) @ base.R[c] if swing else base.R[c]   # + toe down, about the ankle
            r.rotate(c, want @ r.R[c].T)
            if not swing:
                break
            low = mesh_low(r, verts, c) + 2.0   # > 0: closer than 2 to the floor (y down)
            if low <= 0.0:
                break
            target = target - np.array([0.0, low, 0.0])
    # the side plates follow their thighs a little (the thigh's swing forward would go through them)
    for plate, (a, _, _, _) in zip(SIDE_PLATES, LEGS):
        Rrel = r.R[a] @ (Q @ base.R[a]).T
        ang = math.degrees(math.atan2(Rrel[2][1], Rrel[1][1]))   # the thigh's pitch about x beyond the hips'
        r.rotate(plate, axis_rot(X, 0.4 * ang + pl))
    return r, rz


def unwrap(frames):
    for t in range(1, len(frames)):
        for b in range(len(frames[t])):
            for c in range(3):
                p, v = frames[t - 1][b][c], frames[t][b][c]
                frames[t][b][c] = v + round((p - v) / 4096.0) * 4096.0
    return frames


def build(species_dir):
    from dw1_mgru_hits import mesh_of
    d = Path(species_dir) / "WARG"
    base = Rig(d, slot=0x21, tick=0)
    built = base.mmd.anim.anims[base.mmd.anim.table[SLOT]]
    if int.from_bytes(built[:2], "little") & 0x7FFF != TICKS:
        sys.exit(f"WARG {SLOT:#04x}: the build's slot is not {TICKS} ticks long")
    verts = mesh_of(base)
    seq = [pose(base, verts, t) for t in range(TICKS)]
    return base, verts, seq


def write(path, base, seq):
    st = [list(v) for v in base.values]
    frames = [r.frame() for r, _ in seq]
    for t in range(len(frames)):
        frames[t][JAW - 1] = list(st[JAW - 1])        # the jaw: the stance's (the mouth pass opens it)
        if t == 0 or t >= SETTLE:
            frames[t] = [list(v) for v in st]
    unwrap(frames)
    for i in range(len(frames[-1])):   # the last frame: the stance's own values, not a turn off
        for c in range(3):
            frames[-1][i][c] = st[i][c] + round((frames[-1][i][c] - st[i][c]) / 4096.0) * 4096.0
    doc = {"_comment": (
        "WarGreymon's hit from behind (slot 0x29, 41 ticks = MetalGreymon's; warg_stumble.py, agent W 2026-11-19): a "
        "stumble forward on his feet, no fall. The impact throws the chest forward over shoved hips, the head lags, the "
        "arms fly back; two short heavy catching steps (right foot t3-t8, left t8-t13, 100 units each), the hips "
        "dipping into each landing; caught on both feet, he rocks back a little and settles into the battle stance "
        f"(the stance exactly from tick {SETTLE}). root: the knock-back, {KNOCK:.0f} forward (MetalGreymon's own), "
        "only while a foot is in the air (t3-t13), then still. The jaw stays at the stance's (the mouth pass opens it). "
        "sound_frames: the template's landing thud on the second footfall (frame 14). tol: rot 3 / loc 1 (the planted "
        "feet hold within ~2). Per tick, per bone 1..n-1: [rx, ry, rz, x, y, z] (DW1 frame angles, 4096 a turn; offset "
        "from the parent); scale 4096."),
           "stem": base.stem, "bone_count": base.n, "skeleton": [list(x) for x in base.skel], "loop": False,
           "tol": TOL, "sound_frames": SOUND_FRAMES}
    lines = ['{', *(f' {json.dumps(k)}: {json.dumps(doc[k])},' for k in doc),
             ' "root": [' + ",".join(json.dumps([0, 0, 0, 0, 0, round(z, 1) + 0.0], separators=(",", ":"))
                                     for _, z in seq) + '],',
             ' "frames": [', ",\n".join("  " + json.dumps([[round(v, 1) + 0.0 for v in x] for x in f],
                                                           separators=(",", ":")) for f in frames), ' ]', '}']
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def make(species_dir, out):
    base, verts, seq = build(species_dir)
    write(out, base, seq)
    # reach: how far each leg is stretched (hip to ankle / thigh + shin) at most
    worst = 0.0
    for r, _ in seq:
        for a, b, c, _ in LEGS:
            l = np.linalg.norm(base.T[b] - base.T[a]) + np.linalg.norm(base.T[c] - base.T[b])
            worst = max(worst, np.linalg.norm(r.T[c] - r.T[a]) / l)
    print(f"{out}: {TICKS} ticks, knock-back {KNOCK:.0f} over ticks {STEPS[0][1]}-{STEPS[-1][2]}; legs stretched at "
          f"most {worst:.3f} of their length")


# ---------------------------------------------------------------- the checks (the slot as the game plays it)

def encoded(species_dir, path):
    """(blob, decoded per-tick values) of the file through the builder's encoder and mouth pass at the build's
    tolerance factor."""
    import dw1_anim as A
    import dw1_mmd as M
    import dw1_new_species as NS
    d = Path(species_dir) / "WARG"
    meta = json.loads((d / "WARG.json").read_text())
    tstem, tnb, _ = M.load_types(ROOT / "games/dw1")[meta["template"]]
    tm = M.Mmd.parse(M.mmd_path(ROOT / "work/dw1/disks/us", meta["template"], tstem).read_bytes())
    ta = M.decode_anim(tm.anim.anims[tm.anim.table[SLOT]], tnb)
    saved = dict(A.TOL)
    for k in A.TOL:
        A.TOL[k] = saved[k] * meta.get("tolerance_factor", 1)
    try:
        blob, _ = NS.slot_frames_blob(path, meta["bone_count"], meta["skeleton"], ta, ta["head"] & 0x7FFF,
                                      mouth=meta.get("mouth"), slot=SLOT)
    finally:
        A.TOL.update(saved)
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    return blob, A.play(blob, meta["bone_count"], ticks=fc, keep_root=True)


def rigs_of(base, sim):
    import dw1_mmd as M
    out = []
    for fr in sim:
        pose_ = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3]))
                                                               for v in fr[1:]]
        mats = M.world_matrices(base.skel, pose_)
        r = base.copy()
        r.R = [np.array(x, float) for x, _ in mats]
        r.T = [np.array(t_, float) for _, t_ in mats]
        out.append((r, np.asarray(fr[0][6:9], float)))
    return out


def local_turns(sim):
    import anim_sheet as S
    prev, worst = None, []
    for fr in sim:
        Rs = [S.rotm(*v[3:6]) for v in fr[1:]]
        if prev is not None:
            worst.append([math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(a.T @ b) - 1) / 2))))
                          for a, b in zip(prev, Rs)])
        prev = Rs
    return np.array(worst)   # [tick - 1, bone - 1]


def anim_check(species_dir, blob):
    """species_anim_check's verdict for slot 0x29 with this blob in place of the build's (in memory)."""
    import species_anim_check as C
    import dw1_mmd as M
    dw1, disk = ROOT / "games/dw1", ROOT / "work/dw1/disks/us"
    model, meta = C.species_model(species_dir, "WARG")
    i = model.mmd.anim.table[SLOT]
    if sum(1 for x in model.mmd.anim.table if x == i) != 1:
        sys.exit("slot 0x29's animation is shared with another slot: swap would change both")
    model.mmd.anim.anims[i] = blob
    model.cache.clear()
    spec = next(s for s in json.loads((ROOT / "work/species/species.json").read_text())["species"]
                if s["stem"] == "WARG")
    types = M.load_types(dw1)
    tmodel = C.retail_model(dw1, disk, types, spec["template"])
    hits_p = ROOT / "work/species/tech_hits.json"
    hits = {int(k, 16): v for k, v in json.loads(hits_p.read_text()).items() if not k.startswith("_")} \
        if hits_p.exists() else {}
    rows = C.check_species(model, tmodel, meta, spec, C.training_table(dw1), hits, C.template_moves(dw1))
    return rows[SLOT]


def check(species_dir, path, verdict=True):
    import hit_falls as HF
    base, verts, _ = build(species_dir)
    blob, sim = encoded(species_dir, path)
    body = HF.Body(Path(species_dir) / "WARG", {"legs": [(a, b, c) for a, b, c, _ in LEGS], "pelvis": PELVIS})
    rigs = rigs_of(base, sim)
    deps = [body.under(r, set(range(1, base.n))) for r, _ in rigs]
    turns = local_turns(sim)
    ti, bi = np.unravel_index(int(turns.argmax()), turns.shape)
    rootz = [float(rt[2]) for _, rt in rigs]
    print(f"{Path(path).name}: encoded {len(blob)} B, {len(sim)} ticks")
    print(f"  max per-tick turn {turns.max():.1f} deg (tick {ti + 1}, bone {bi + 1}); over 40: "
          f"{int((turns > 40).sum())}; over 30: {int((turns > 30).sum())}")
    print(f"  deepest under the floor beyond the stance's own: {max(deps):+.1f} (tick {int(np.argmax(deps))})")
    print(f"  root z: {' '.join(f'{z:.0f}' for z in rootz)}")
    last_move = max([t for t in range(1, len(rootz)) if abs(rootz[t] - rootz[t - 1]) > 0.05] or [0])
    print(f"  root total {rootz[-1]:+.1f}, last moves on tick {last_move}")
    # the feet: world ankle per tick (root included); while a foot is down (its lowest point within 1.5 of the
    # stance's), how far it is from the spot it stands on (the stance's, or that + the knock-back after its step):
    # a slide would grow, the encoder's quantization only jitters; the per-tick sum of the jitter is printed too
    for li, (a, b, c, side) in enumerate(LEGS):
        own = mesh_low(base, verts, c)
        land = max(tb for l_, _, tb, _ in STEPS if l_ == li)
        off, path, lifted, air, prev = 0.0, 0.0, [], [], None
        for t, (r, rt) in enumerate(rigs):
            w = r.T[c] + rt
            low = mesh_low(r, verts, c)
            lifted.append(own - low)
            if low < own - 1.5:
                air.append(t)
                prev = None
                continue
            spot = base.T[c] + (np.array([0.0, 0.0, -KNOCK]) if t >= land else 0.0)
            off = max(off, float(np.hypot(*(w - spot)[[0, 2]])))
            if prev is not None:
                path += float(np.hypot(*(w - prev)[[0, 2]]))
            prev = w
        print(f"  foot {c}: off the floor on ticks {air[0] if air else '-'}..{air[-1] if air else '-'} "
              f"(max lift {max(lifted):.0f}); while down at most {off:.1f} off its spot (jitter summed {path:.1f}); "
              f"travel {float(np.hypot(*((rigs[-1][0].T[c] + rigs[-1][1]) - (rigs[0][0].T[c] + rigs[0][1]))[[0, 2]])):.1f}")
    # one-tick vertex spikes (species_anim_check's / popcheck's test: a step over 6 % of the height and 4x around it)
    vs = [np.concatenate([v @ r.R[b].T + r.T[b] + rt for b, v in enumerate(verts) if v is not None]) for r, rt in rigs]
    h = float(vs[0][:, 1].max() - vs[0][:, 1].min())
    steps = [0.0] + [float(np.linalg.norm(vs[t] - vs[t - 1], axis=1).max()) / h for t in range(1, len(vs))]
    spikes = []
    for t in range(1, len(steps)):
        nbh = steps[max(1, t - 3):t] + steps[t + 1:t + 4]
        ref = float(np.median(nbh)) if nbh else 0.0
        if steps[t] > 0.06 and steps[t] > 4.0 * max(ref, 0.004):
            spikes.append((t, round(steps[t], 3)))
    print(f"  one-tick vertex spikes: {spikes or 'none'} (largest step {max(steps):.3f} of the height)")
    import dw1_mmd as M
    snd = [(o[1] & 0xFFF, (o[2] >> 8) & 0xFF, o[2] & 0xFF) for o in M.decode_anim(blob, base.n)["ops"]
           if o[0] == "sound"]
    print(f"  sound cues (frame, bank, note): {snd}")
    # start / end against the stance
    st = base.values
    gap = lambda fr: max(abs(((v[3 + c] - s[c]) + 2048) % 4096 - 2048) if c < 3 else abs(v[3 + c] - s[c])  # noqa
                         for v, s in zip(fr[1:], st) for c in range(6))
    print(f"  frame 0 / last frame off the 0x21 stance: {gap(sim[0]):.1f} / {gap(sim[-1]):.1f} (jaw included)")
    if verdict:
        row = anim_check(species_dir, blob)
        print(f"  species_anim_check 0x29: {row['status']}")
        for sev, code, text in row["problems"]:
            print(f"    [{['note', 'minor', 'FLAG'][sev]}] ({code}) {text}")
    return blob


def main():
    a = sys.argv[1:]
    sd, out = ROOT / "work/out/species", OUT
    if "--species-dir" in a:
        i = a.index("--species-dir")
        sd = Path(a[i + 1])
        del a[i:i + 2]
    if "--out" in a:
        i = a.index("--out")
        out = Path(a[i + 1])
        del a[i:i + 2]
    if a == ["make"]:
        make(sd, out)
    elif a == ["check"]:
        check(sd, out)
    else:
        sys.exit("usage: warg_stumble.py make|check [--species-dir DIR] [--out FILE]")


if __name__ == "__main__":
    main()
