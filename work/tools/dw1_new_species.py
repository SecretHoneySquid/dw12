# Build a new DW1 species from a DW2 Digimon with its own skeleton: MMD (mesh + converted animations), ALLTIM slot, and a meta JSON for the source patcher.
#   python dw1_new_species.py <dw2 extracted dir> <dw2 id> <dw1 disks/us> <dw1 decomp root> <template type> <STEM> <moveset.json> <out dir>
import json
import re
import struct
import sys
from itertools import permutations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_skin_from_dw2 as S  # noqa: E402
import dw2_model as D  # noqa: E402
import tim as T  # noqa: E402

MAX_MMD = 0x18800  # PARTNER_MODEL_BUFFER (100,352 B = 49 sectors, so a whole-sector read never overflows it)
PARTNER_BONES = 34


def classify(a, frame_count):
    ops = a["ops"]
    loops = [o for o in ops if o[0] == "loop"]
    ends = [o for o in ops if o[0] == "endloop"]
    if not loops and not ends:
        return "oneshot"
    if (len(loops) == 1 and ops[0][0] == "loop" and loops[0][1] & 0xFF == 0xFF and len(ends) == 1
            and ops[-1][0] == "endloop" and ends[0][2] == 1 and ends[0][1] & 0xFFF == frame_count):
        return "loop"
    return "complex"


def template_parts(a):
    """Root (bone 0) records and sound ops of a template animation, keyed by frame."""
    roots, sounds = [], []
    for op in a["ops"]:
        f = op[1] & 0xFFF
        if op[0] == "key":
            roots += [(f, [ins, div, *vals]) for ins, div, vals in op[2] if ins & 0x3F == 0]
        elif op[0] == "sound":
            sounds.append((f, op))
    return roots, sounds


def static_variant(a, pose_words, has_scale):
    """Keep a complex template stream's control flow, root motion and sounds; drop all body-bone records."""
    ops = []
    for op in a["ops"]:
        if op[0] == "key":
            ops.append(("key", op[1], [r for r in op[2] if r[0] & 0x3F == 0]))
        else:
            ops.append(op)
    head = (a["head"] & 0x7FFF) | (0x8000 if has_scale else 0)
    return M.encode_anim({"head": head, "pose": pose_words, "ops": ops, "tail": b"\0\0"})


ELEMENT_BASE = {0: 0, 1: 40, 2: 8, 3: 32, 4: 16, 5: 24, 6: 49}   # special[0] -> first tech id (evl.c, after evolving)


def template_techs(dw1, tmpl):
    """(special[0], tech list without 0xFF) of a type's DIGIMON_DATA row (src/main/main.c)."""
    src = (Path(dw1) / "src/main/main.c").read_text(encoding="utf-8")
    body = src[src.index("DigimonPara DIGIMON_DATA["):]
    rows = re.findall(r"DIGIMON_PARA_NAME\(\w+\)\s*(?:0x\w+,\s*){5}\{\s*(0x\w+),.*?\{\s*((?:0x[0-9a-f]{2},\s*){16})\}", body, re.S)
    special, moves = rows[tmpl]
    return int(special, 16), [int(x, 16) for x in re.findall(r"0x\w+", moves) if x != "0xff"]


def resolve_tech_positions(spec, special, moves):
    """Template tech-list positions for the new type's 4 techs. "element" = the first tech in the element range
    that evolution equips (evl.c picks from DIGIMON_DATA.moves in [base, base+8]; none -> slot of 0xFF -> crash);
    "last" = the finisher; numbers are list positions, bumped to the next unused one on a clash."""
    base = ELEMENT_BASE[special]
    out = []
    for t in spec:
        if t["pos"] == "element":
            p = next(i for i, m in enumerate(moves) if base <= m <= base + 8)
        elif t["pos"] == "last":
            p = len(moves) - 1
        else:
            p = t["pos"]
        while p in out:
            p += 1
        out.append(p)
    if not any(base <= moves[p] <= base + 8 for p in out):
        sys.exit(f"tech list {[hex(moves[p]) for p in out]} has no tech in the element range {base}..{base + 8}")
    return out


def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _inv(m):
    (a, b, c), (d, e, f), (g, h, i) = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return [[(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
            [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
            [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]]


def _app(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def pose_of(vals):
    """play() output (bones 0..n-1, keep_root) -> world_matrices pose, with bone 0 (root motion) neutral."""
    return [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in vals[1:]]


def _limbs(skel, joints):
    """Leg chains (foot up to the first branching ancestor) and arm chains (side branches of the bone that leads
    to the head, down to their farthest leaf) of a skeleton, from its structure and idle joint positions
    (normalised by height; y down, -z forward)."""
    n = len(skel)
    kids = [[] for _ in range(n)]
    for j in range(1, n):
        kids[skel[j][1]].append(j)
    leaves = [j for j in range(1, n) if not kids[j]]

    def up(j):
        chain = [j]
        while skel[chain[-1]][1] > 0 and len(kids[skel[chain[-1]][1]]) == 1:
            chain.append(skel[chain[-1]][1])
        return chain[::-1]

    head = min(leaves, key=lambda j: joints[j][1])
    hub, j = None, head
    while skel[j][1] > 0:
        j = skel[j][1]
        if len(kids[j]) >= 3:
            hub = j
            break
    arms = []
    if hub is not None:
        on_head_path, k = set(), head
        while k > 0:
            on_head_path.add(k)
            k = skel[k][1]
        for c in kids[hub]:
            if c in on_head_path:
                continue
            sub, stack = [], [c]
            while stack:
                k = stack.pop()
                sub.append(k)
                stack += kids[k]
            far = max((k for k in sub if not kids[k]), key=lambda k: sum((x - y) ** 2 for x, y in zip(joints[k], joints[c])))
            chain, k = [far], far
            while k != c:
                k = skel[k][1]
                chain.append(k)
            arms.append(chain[::-1])
    # feet: leaves near the lowest point that are not hands; an "arm" that reaches the ground is a front leg
    in_arms = {k for c in arms for k in c}
    low = max(joints[j][1] for j in leaves if j != head)
    feet = [j for j in leaves if j not in in_arms and j != head and joints[j][1] > max(low - 0.2, -0.6)]
    legs = [up(f) for f in feet]
    for c in list(arms):
        if joints[c[-1]][1] > low - 0.08:
            arms.remove(c)
            legs.append(c)
    return legs, arms, kids


def _pair(new_chains, t_chains, joints_n, joints_t):
    """Pair chains by their end joints: same side (x) and front/back (z) where possible, else nearest."""
    out = []
    for c in new_chains:
        e = joints_n[c[-1]]
        best = min(t_chains, key=lambda t: (0 if (joints_t[t[-1]][0] > 0) == (e[0] > 0) else 1,
                                             (joints_t[t[-1]][0] - e[0]) ** 2 + (joints_t[t[-1]][2] - e[2]) ** 2), default=None)
        if best:
            out.append((c, best))
    return out


def _pair_unique(new_chains, t_chains, joints_n, joints_t):
    """Like _pair, but assign each available template chain at most once."""
    if not new_chains or not t_chains:
        return []

    def cost(n, t):
        a, b = joints_n[n[-1]], joints_t[t[-1]]
        side = 0 if (b[0] > 0) == (a[0] > 0) else 4
        return side + (b[0] - a[0]) ** 2 + (b[2] - a[2]) ** 2

    if len(new_chains) <= len(t_chains):
        assign = min(permutations(t_chains, len(new_chains)),
                     key=lambda ts: sum(cost(n, t) for n, t in zip(new_chains, ts)))
        return list(zip(new_chains, assign))
    assign = min(permutations(new_chains, len(t_chains)),
                 key=lambda ns: sum(cost(n, t) for n, t in zip(ns, t_chains)))
    return list(zip(assign, t_chains))


def _chain_frac(chain, joints):
    d = [0.0]
    for a, b in zip(chain, chain[1:]):
        d.append(d[-1] + sum((x - y) ** 2 for x, y in zip(joints[a], joints[b])) ** 0.5)
    return [v / (d[-1] or 1) for v in d]


def map_to_template(tj, nj, tskel, skel, unique=False):
    """For each new bone, the template bone whose world-space motion it copies (None = follows its parent).
    Legs and arms are matched by structure (_limbs); a bone gets the template bone whose segment along the
    paired chain contains it. Also returns the height ratio and the template's leg hub (body bob source)."""
    th = max(-p[1] for p in tj) or 1
    nh = max(-p[1] for p in nj) or 1
    tjn = [[c / th for c in p] for p in tj]
    njn = [[c / nh for c in p] for p in nj]
    t_legs, t_arms, _ = _limbs(tskel, tjn)
    n_legs, n_arms, _ = _limbs(skel, njn)
    # the left/right sides of a biped's feet are often split in x only slightly (stance): pair by x order
    if len(n_legs) == len(t_legs) == 2:
        pairs = list(zip(sorted(n_legs, key=lambda c: njn[c[-1]][0]), sorted(t_legs, key=lambda c: tjn[c[-1]][0])))
    else:
        pairs = (_pair_unique if unique else _pair)(n_legs, t_legs, njn, tjn)
    if len(n_arms) == len(t_arms) == 2:
        pairs += list(zip(sorted(n_arms, key=lambda c: njn[c[-1]][0]), sorted(t_arms, key=lambda c: tjn[c[-1]][0])))
    else:
        pairs += (_pair_unique if unique else _pair)(n_arms, t_arms, njn, tjn)
    mapping = [None] * len(skel)
    for nc, tc in pairs:
        nf, tf = _chain_frac(nc, njn), _chain_frac(tc, tjn)
        for j, f in zip(nc, nf):
            k = max(i for i in range(len(tc)) if tf[i] <= f + 1e-6)
            mapping[j] = tc[min(k, len(tc) - 1)]
    hub = tskel[t_legs[0][0]][1] if t_legs else 0
    return mapping, nh / th, hub, {"legs": [list(p) for p in pairs[:len(n_legs)]], "arms": [list(p) for p in pairs[len(n_legs):]]}


def map_complex_to_template(tj, nj, tskel, skel):
    """Map expressive clips across limbs, the head chain, and remaining body branches."""
    mapping, _, _, _ = map_to_template(tj, nj, tskel, skel, unique=True)
    th = max(-p[1] for p in tj) or 1
    nh = max(-p[1] for p in nj) or 1
    tjn = [[c / th for c in p] for p in tj]
    njn = [[c / nh for c in p] for p in nj]

    def children(skeleton):
        out = [[] for _ in skeleton]
        for j in range(1, len(skeleton)):
            out[skeleton[j][1]].append(j)
        return out

    tkids, nkids = children(tskel), children(skel)

    def head_chain(skeleton, kids, joints):
        leaves = [j for j in range(1, len(skeleton)) if not kids[j]]
        j = min(leaves, key=lambda k: joints[k][1])
        rev = [j]
        while skeleton[j][1] > 0:
            j = skeleton[j][1]
            rev.append(j)
            if len(kids[j]) >= 3:
                break
        return rev[::-1]

    # These chains contain the head and its supporting torso bones, which _limbs excludes.
    nc, tc = head_chain(skel, nkids, njn), head_chain(tskel, tkids, tjn)
    nf, tf = _chain_frac(nc, njn), _chain_frac(tc, tjn)
    for j, f in zip(nc, nf):
        k = max(i for i in range(len(tc)) if tf[i] <= f + 1e-6)
        mapping[j] = tc[min(k, len(tc) - 1)]

    def ancestors(j, skeleton):
        out = []
        while j >= 0:
            out.append(j)
            j = skeleton[j][1]
        return out

    def lca(nodes):
        if not nodes:
            return None
        paths = [set(ancestors(j, tskel)) for j in nodes]
        return next((j for j in ancestors(nodes[0], tskel) if all(j in p for p in paths[1:])), None)

    def below(j, parent):
        while j > 0:
            j = skel[j][1]
            if j == parent:
                return True
        return False

    # Recover unmapped body hubs from the already matched limb descendants (e.g. pelvis above hind legs).
    used = {j for j in mapping if j is not None}
    for j in range(len(skel) - 1, 0, -1):
        if mapping[j] is not None:
            continue
        descendants = {mapping[k] for k in range(1, len(skel))
                       if below(k, j) and mapping[k] is not None}
        if len(descendants) >= 2:
            k = lca(sorted(descendants))
            if k is not None and k > 0 and k not in used:
                mapping[j] = k
                used.add(k)

    # Once hubs match, pair their remaining child branches; this captures tails and intermediate joints.
    queue = [(j, k) for j, k in enumerate(mapping) if j > 0 and k is not None]
    seen = set()
    while queue:
        j, k = queue.pop(0)
        if (j, k) in seen:
            continue
        seen.add((j, k))
        nfree = [c for c in nkids[j] if mapping[c] is None]
        used = {v for v in mapping if v is not None}
        tfree = [c for c in tkids[k] if c not in used]
        pairs = _pair_unique([[c] for c in nfree], [[c] for c in tfree], njn, tjn)
        for nchain, tchain in pairs:
            mapping[nchain[0]] = tchain[0]
            queue.append((nchain[0], tchain[0]))
    return mapping


def retarget(tblob, tbones, tskel, t_idle_w, skel, n_idle_w, n_idle_local, mapping, ratio, hub, feet, ticks,
             hop=1.0, return_source=False):
    """Template animation -> new-skeleton track: each mapped new bone gets its template bone's world-space
    rotation change from idle (W = D * W_idle); unmapped bones keep their idle local rotation. Root-level bones
    also follow the template bone's world translation change (scaled), so the body bobs and the feet step."""
    if return_source:
        sim, timeline = A.play(tblob, tbones, ticks=ticks, keep_root=True, return_timeline=True)
    else:
        sim = A.play(tblob, tbones, ticks=ticks, keep_root=True)
    out = []
    for vals in sim:
        tw = M.world_matrices(tskel, pose_of(vals))
        rot = [None] * len(skel)
        rot[0] = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]

        def world_rot(j):
            if rot[j] is None:
                k = mapping[j]
                if k is not None:
                    d = _mul(tw[k][0], _inv(t_idle_w[k][0]))
                    rot[j] = _mul(d, n_idle_w[j][0])
                else:
                    par = skel[j][1]
                    rot[j] = _mul(world_rot(par), n_idle_local[j][0])
            return rot[j]

        frame = []
        for j in range(1, len(skel)):
            par = skel[j][1]
            local_r = _mul(_inv(world_rot(par)), world_rot(j))
            loc = list(n_idle_local[j][1])
            if par == 0:  # root-level bones: their template bone's translation, or the body (leg hub) bob
                k = mapping[j] if mapping[j] is not None else hub
                loc = [a + ratio * (b - c) for a, b, c in zip(loc, tw[k][1], t_idle_w[k][1])]
            frame.append(A.decompose_f(local_r, loc))
        # ground contact: legs of other proportions lift the feet by a different amount than the template's
        # body drop, so match the lowest foot's height above the idle ground to the template's (scaled)
        if feet[0] and feet[1]:
            nw = M.world_matrices(skel, pose_of([[0] * 9] + frame))
            lift_n = max(n_idle_w[f][1][1] for f in feet[0]) - max(nw[f][1][1] for f in feet[0])
            lift_t = max(t_idle_w[k][1][1] for k in feet[1]) - max(tw[k][1][1] for k in feet[1])
            dy = lift_n - ratio * lift_t * (hop if lift_t > 0 else 1.0)  # hop < 1 damps airborne phases
            for j in range(1, len(skel)):
                if skel[j][1] == 0:
                    frame[j - 1][7] += dy
        out.append(frame)
    A.unwrap_euler(out)
    return (out, sim, timeline) if return_source else out


def efe_bones(disk, tmpl):
    """Bone ids the template's tech effects attach to. Heuristic scan of EFEDAT.EFE for EfeTechBoneOffset lists
    ({s16 type, boneId, x, y, z} x n, ended by a negative type; see BTL_checkTechCompatibility)."""
    b = (Path(disk) / "ETCHI/EFEDAT.EFE").read_bytes()
    found = set()
    for start in range(0, len(b) - 20, 2):
        p, ents = start, []
        while p + 10 <= len(b):
            t, bone, x, y, z = struct.unpack_from("<5h", b, p)
            if t < 0:
                break
            if not (1 <= t < 180 and 0 <= bone < 40 and max(abs(x), abs(y), abs(z)) < 2000):
                ents = None
                break
            ents.append((t, bone))
            p += 10
        if ents and len(ents) >= 2 and struct.unpack_from("<h", b, p)[0] == -1 and len({t for t, _ in ents}) == len(ents):
            found |= {bone for t, bone in ents if t == tmpl}
    return found


def match_bones(tj, nj, pins):
    """order[k] = natural bone index placed at DW1 bone k, so each pinned template bone k gets the new bone nearest
    to it in the idle pose (positions normalised by the highest joint; x weighted so centre bones stay central)."""
    th = max(-p[1] for p in tj) or 1
    nh = max(-p[1] for p in nj) or 1
    order, taken = [0] * len(nj), set()
    for k in sorted(pins - {0}):
        if k >= len(nj):
            sys.exit(f"template tech effects use bone {k}, new skeleton has only {len(nj)} bones")
        want = [c * nh / th for c in tj[k]]
        best = min((i for i in range(1, len(nj)) if i not in taken),
                   key=lambda i: 9 * (nj[i][0] - want[0]) ** 2 + (nj[i][1] - want[1]) ** 2 + (nj[i][2] - want[2]) ** 2)
        order[k] = best
        taken.add(best)
    rest = iter(i for i in range(1, len(nj)) if i not in taken)
    for k in range(1, len(nj)):
        if k not in pins or k == 0:
            order[k] = next(rest)
    return order


def main():
    a = sys.argv[1:]
    if len(a) != 8:
        sys.exit(__doc__ or "usage: see header")
    xdir, did, disk, dw1, tmpl, stem, moveset_path, out = a[0], int(a[1], 0), a[2], a[3], int(a[4], 0), a[5].upper(), a[6], Path(a[7])
    moveset = json.loads(Path(moveset_path).read_text())

    row = next(r for r in D.load_index(xdir) if r[0] == did)
    model = D.Model((Path(xdir) / f"{row[2]:03X}.bin").read_bytes())
    files = row[3]
    n_bones = model.n + 1
    if n_bones > PARTNER_BONES:
        sys.exit(f"{row[1]}: {n_bones} bones > partner limit {PARTNER_BONES}")
    par = model.parents()
    natural = [(-1, -1)] + [(i, 0 if p < 0 else p + 1) for i, p in enumerate(par)]

    dw1_types = M.load_types(dw1)
    tstem, tbones, tskel_name = dw1_types[tmpl]
    tmmd = M.Mmd.parse(M.mmd_path(disk, tmpl, tstem).read_bytes())
    alltim = (Path(disk) / "CHDAT/ALLTIM.TIM").read_bytes()
    base_tim, _ = T.read_alltim_slot(alltim, tmpl)

    # --- mesh + texture (same conversion as the Veedramon swap, identity bone order, no joint fixes)
    tim, clut_rows = S.build_texture(model, base_tim)
    tsb = M.decode_prims(tmmd.tmd.objects[0]["prims"])[0]["tsb"]
    objects, vpool, npool = [], bytearray(), bytearray()
    for bone in model.bones:
        v_index, n_index = len(vpool) // 8, len(npool) // 8
        for v in bone["verts"]:
            vpool += struct.pack("<4h", *[S.s16(c / A.SCALE) for c in v], 0)
        for nrm in bone["norms"]:
            npool += struct.pack("<4h", *nrm, 0)
        prims = b"".join(S.encode_prim(p, clut_rows[p["clut"]], tsb) for p in bone["quads"] + bone["tris"])
        objects.append({"prims": prims, "nprims": len(bone["quads"]) + len(bone["tris"]), "v_index": v_index,
                        "nv": len(bone["verts"]), "n_index": n_index, "nn": len(bone["norms"]), "scale": 0})
    tmd = M.Tmd(tmmd.tmd.tid, tmmd.tmd.flags, objects, bytes(vpool), bytes(npool))

    # --- animations: template timing / root motion / sounds + DW2 body motion
    tracks = {}
    order = list(range(n_bones))

    def track(anim_id):
        if anim_id not in tracks:
            fid = files[anim_id // 10] if anim_id // 10 < len(files) else 0
            af = D.AnimFile((Path(xdir) / f"{fid:03X}.bin").read_bytes(), model.n) if fid else None
            if af is None or anim_id % 10 >= len(af.anims) or af.anims[anim_id % 10] is None:
                tracks[anim_id] = None
            else:
                trk, loops = A.dw2_track(model, af, anim_id % 10)
                tracks[anim_id] = ([[fr[order[k] - 1] for k in range(1, n_bones)] for fr in trk], loops)
        return tracks[anim_id] or tracks.get(0) or track(0)

    # --- bone numbering: tech effects (EFE) attach to template bone ids, so put the matching bones at those ids
    def joints(skel, frame0):
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in frame0]
        return [t for _, t in M.world_matrices(skel, pose)]

    pins = {b for b in efe_bones(disk, tmpl) if b < tbones}  # ids >= boneCount are scan noise (the engine clamps them to 0)
    tskel = M.load_skeleton(dw1, tskel_name)
    tj = [t for _, t in M.world_matrices(tskel, M.bind_pose(tmmd.anim.anims[tmmd.anim.table[0]], tbones))]
    order = match_bones(tj, joints(natural, track(0)[0][0]), pins)
    tracks.clear()
    where = {nat: k for k, nat in enumerate(order)}
    skel = [(-1, -1)] + [(natural[order[k]][0], where[natural[order[k]][1]]) for k in range(1, n_bones)]

    # --- retargeting inputs (walk cycles: DW2 battle files have none, so the template's are mapped onto the new rig)
    t_idle_w = M.world_matrices(tskel, M.bind_pose(tmmd.anim.anims[tmmd.anim.table[0]], tbones))
    idle_vals = [[0] * 9] + track(0)[0][0]
    n_idle_pose = pose_of(idle_vals)
    n_idle_w = M.world_matrices(skel, n_idle_pose)
    n_idle_local = [None] + [(M.world_matrices([(-1, -1)], [n_idle_pose[j]])[0][0], n_idle_pose[j][1]) for j in range(1, n_bones)]
    mapping, ratio, hub, limb_pairs = map_to_template([t for _, t in t_idle_w], [t for _, t in n_idle_w], tskel, skel)
    scold_mapping = map_complex_to_template([t for _, t in t_idle_w], [t for _, t in n_idle_w], tskel, skel)
    feet = ([n[-1] for n, _ in limb_pairs["legs"]], sorted({t[-1] for _, t in limb_pairs["legs"]}))

    # tech slots: new slot first_tech+i plays the template's tech at list position pos ("last" = its finisher);
    # the patcher writes DIGIMON_DATA.moves = [template moves[pos] ...], so the slot <-> tech pairing matches
    first_tech = int(moveset["tech_first_slot"], 0)
    tmpl_tech_slots = [s for s in range(first_tech, len(tmmd.anim.table)) if tmmd.anim.table[s] is not None]
    special, tmoves = template_techs(dw1, tmpl)
    if len(tmoves) != len(tmpl_tech_slots):
        sys.exit(f"template has {len(tmoves)} techs but {len(tmpl_tech_slots)} tech anim slots")
    tech_pos = resolve_tech_positions(moveset["techs"], special, tmoves)
    retarget_complex_slots = {int(slot, 0) for slot in moveset.get("retarget_complex_slots", [])}
    retarget_complex_loop_slots = {int(slot, 0) for slot in moveset.get("retarget_complex_loop_slots", [])}
    retarget_special_slots = {int(slot, 0) for slot in moveset.get("retarget_special_slots", [])}
    def slot_sources(template):
        sources = {int(target, 0): int(source, 0)
                   for target, source in moveset.get("template_slot_sources_by_template", {}).get(str(template), {}).items()}
        sources.update({int(target, 0): int(source, 0)
                        for target, source in moveset.get("template_slot_sources_by_dw2", {}).get(f"{did:#x}", {}).items()})
        return sources

    anim_contexts = {
        tmpl: {"mmd": tmmd, "bones": tbones, "skeleton": tskel, "idle_w": t_idle_w,
               "mapping": mapping, "special_mapping": scold_mapping, "ratio": ratio,
               "hub": hub, "feet": feet, "slot_sources": slot_sources(tmpl)}
    }

    def anim_context(template):
        if template not in anim_contexts:
            stem, bones, skeleton_name = dw1_types[template]
            mmd = M.Mmd.parse(M.mmd_path(disk, template, stem).read_bytes())
            template_skeleton = M.load_skeleton(dw1, skeleton_name)
            idle_world = M.world_matrices(
                template_skeleton, M.bind_pose(mmd.anim.anims[mmd.anim.table[0]], bones))
            template_mapping, template_ratio, template_hub, template_limbs = map_to_template(
                [t for _, t in idle_world], [t for _, t in n_idle_w], template_skeleton, skel)
            template_special = map_complex_to_template(
                [t for _, t in idle_world], [t for _, t in n_idle_w], template_skeleton, skel)
            template_feet = ([n[-1] for n, _ in template_limbs["legs"]],
                              sorted({t[-1] for _, t in template_limbs["legs"]}))
            anim_contexts[template] = {
                "mmd": mmd, "bones": bones, "skeleton": template_skeleton, "idle_w": idle_world,
                "mapping": template_mapping, "special_mapping": template_special, "ratio": template_ratio,
                "hub": template_hub, "feet": template_feet, "slot_sources": slot_sources(template),
            }
        return anim_contexts[template]

    slot_donors = {int(slot, 0): (int(template, 0) if isinstance(template, str) else int(template))
                   for slot, template in moveset.get("template_slot_donors_by_dw2", {}).get(f"{did:#x}", {}).items()}
    base_tol = dict(A.TOL)

    def build_anims(factor):
        for k in A.TOL:
            A.TOL[k] = base_tol[k] * factor
        blobs, index_of, table, report = [], {}, [], {"loop": 0, "oneshot": 0, "complex": 0}
        worst = {"rot": 0, "loc": 0, "scale": 0}
        idle = None
        for slot in range(first_tech + len(tech_pos)):
            if slot >= first_tech:
                ctx = anim_context(tmpl)
                ti = tmmd.anim.table[first_tech + tech_pos[slot - first_tech]]
                src = moveset["techs"][slot - first_tech]["dw2"]
            else:
                src = moveset["slots"].get(f"{slot:#04x}", moveset["default"])
                donor = slot_donors.get(slot, tmpl) if src == "template" else tmpl
                ctx = anim_context(donor)
                source_slot = ctx["slot_sources"].get(slot, slot)
                ti = ctx["mmd"].anim.table[source_slot] if source_slot < len(ctx["mmd"].anim.table) else None
            if ti is None:
                table.append(None)
                continue
            source_blob = ctx["mmd"].anim.anims[ti]
            ta = M.decode_anim(source_blob, ctx["bones"])
            fc = ta["head"] & 0x7FFF
            kind = classify(ta, fc)
            report[kind] += 1
            retarget_complex = src == "template" and slot in retarget_complex_slots
            retarget_complex_loop = retarget_complex and slot in retarget_complex_loop_slots
            retarget_special = src == "template" and slot in retarget_special_slots
            has_forever_loop = any(op[0] == "loop" and op[1] & 0xFF == 0xFF for op in ta["ops"])
            expand_finite_complex = (retarget_complex and kind == "complex" and not retarget_complex_loop
                                     and not has_forever_loop)
            # "static" (or an unselected complex template stream) holds the source's first pose.
            static = src == "static" or (kind == "complex" and not retarget_complex)
            root_records, extra_ops = template_parts(ta)
            root_track, output_frames = None, fc
            if src == "template" and not static:
                anim_mapping = ctx["special_mapping"] if retarget_special else ctx["mapping"]
                if expand_finite_complex:
                    tgt, source_sim, timeline = retarget(
                        source_blob, ctx["bones"], ctx["skeleton"], ctx["idle_w"], skel, n_idle_w, n_idle_local,
                        anim_mapping, ctx["ratio"], ctx["hub"], ctx["feet"], None,
                        moveset.get("hop", 1.0), return_source=True)
                    output_frames = len(tgt)
                    root_track = [frame[0] for frame in source_sim]
                    root_records = []
                    extra_ops = []
                    for op in ta["ops"]:
                        if op[0] == "sound":
                            source_frame = op[1] & 0x0FFF
                            for i, visited in enumerate(timeline):
                                if visited == source_frame:
                                    extra_ops.append((i + 1, (op[0], (op[1] & 0xF000) | (i + 1), *op[2:])))
                else:
                    tgt = retarget(source_blob, ctx["bones"], ctx["skeleton"], ctx["idle_w"], skel,
                                   n_idle_w, n_idle_local, anim_mapping, ctx["ratio"], ctx["hub"],
                                   ctx["feet"], fc, moveset.get("hop", 1.0))
            else:
                trk, _ = track(0 if src in ("static", "template") else src)
                tgt = A.resample(trk, fc, kind == "loop")
            has_scale = any(abs(v - 4096) > A.TOL["scale"] for fr in tgt for b in fr for v in b[:3])
            if static:
                first = [[int(round(v)) for v in b] for b in tgt[0]]
                words = [(v + 65536) % 65536 for b in first for v in (b if has_scale else b[3:])]
                blob = static_variant(ta, words, has_scale)
            else:
                # Flatten selected complex streams. Only explicitly marked complex loops repeat forever;
                # condition emotes and scolds are one-shots so DW1 can return the partner to idle afterward.
                looped = kind == "loop" or (kind == "complex" and retarget_complex_loop)
                blob = A.encode(tgt, has_scale, output_frames, looped, root_records=root_records,
                                extra_ops=extra_ops, root_track=root_track)
                err = A.max_error(blob, tgt, n_bones)
                for k in worst:
                    worst[k] = max(worst[k], err[k])
            if slot == 0:
                idle = tgt[0]
            if blob not in index_of:
                index_of[blob] = len(blobs)
                blobs.append(blob)
            table.append(index_of[blob])
        return blobs, table, report, worst, idle

    for factor in (1, 1.5, 2, 2.5, 3, 4, 5, 6):
        blobs, table, report, worst, idle_pose = build_anims(factor)
        mmd = M.Mmd(tmd, M.AnimBlock(table, blobs))
        data = mmd.build()
        if len(data) <= MAX_MMD:
            break
    again = M.Mmd.parse(data)
    assert again.build() == data
    for blob in again.anim.anims:
        M.decode_anim(blob, n_bones)

    # --- size data for DIGIMON_DATA: bounds of the idle pose (DW1 y is down)
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in idle_pose]
    w = M.world_matrices(skel, pose)
    pts = []
    for (obj, _), (r, t) in zip(skel, w):
        if obj >= 0:
            pts += [[sum(r[a2][k] * v[k] / A.SCALE for k in range(3)) + t[a2] for a2 in range(3)] for v in model.bones[obj]["verts"]]
    height = int(round(max(-p[1] for p in pts)))
    radius = int(round(max((p[0] ** 2 + p[2] ** 2) ** 0.5 for p in pts) * 0.6))

    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}.MMD").write_bytes(data)
    (out / f"{stem}.TIM").write_bytes(T.build_alltim_slot(tim))
    meta = {"stem": stem, "name": row[1], "dw2_id": did, "template": tmpl, "bone_count": n_bones, "skeleton": skel,
            "height": height, "radius": radius, "mmd_size": len(data), "anim_slots": sum(1 for x in table if x is not None),
            "unique_anims": len(blobs), "palettes": len(clut_rows), "tolerance_factor": factor,
            "tech_positions": tech_pos, "efe_bones": sorted(pins), "bone_order": order,
            "condition_fx": [0, -(height + 24), 0, 0],
            "retarget_map": mapping, "retarget_complex_map": scold_mapping,
            "retarget_limbs": limb_pairs}  # status bubble: SVECTOR offset on bone 0 (pad = bone), above the head
    (out / f"{stem}.json").write_text(json.dumps(meta, indent=1))
    M.export_obj(mmd, tim, skel, M.world_matrices(skel, pose), out / "preview", f"{stem.lower()}_idle")
    print(f"{row[1]} -> {stem}: {n_bones} bones, TMD {len(tmd.build())} B, {meta['anim_slots']} slots / {len(blobs)} unique anims "
          f"({report}), MMD {len(data)} B{'  ** OVER ' + str(MAX_MMD) if len(data) > MAX_MMD else ''} at tolerance x{factor}; "
          f"height {height} radius {radius} (template {tstem}); encode error rot {worst['rot']:.1f} loc {worst['loc']:.2f}")


if __name__ == "__main__":
    main()
