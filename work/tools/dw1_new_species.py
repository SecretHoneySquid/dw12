# Build a new DW1 species from a DW2 Digimon with its own skeleton: MMD (mesh + converted animations), ALLTIM slot, and a meta JSON for the source patcher.
#   python dw1_new_species.py <dw2 extracted dir> <dw2 id> <dw1 disks/us> <dw1 decomp root> <template type> <STEM> <moveset.json> <out dir> [g4_proposal.json]
#   With a G4 proposal that lists this species, its tech list comes from there (one animation slot per tech).
#   A skinned glTF instead of DW2 (glb_skin.py; needs numpy, so run with -P -E): <model.glb> in place of the DW2 folder
#   and a clip map in place of the DW2 id ("0=bn01,10=bv01,...": DW2 animation id = clip name ending), plus
#   --name NAME, --size F (height = the template's x F), --tris N (decimate to about N triangles: mesh_decimate.py) and
#   --bones N (at most N bones from its joints; fewer bones, smaller animations), --part-floor F (parts of at most 64
#   triangles keep that share of them when decimating), --max-mmd N (model budget in bytes, up to NATIVE_MAX_MMD: the
#   native port loads partner models past the PS1's 100,352-byte buffer; such a species needs the native exe),
#   --eye-rim R (mask faces within R eye radii in front of an eye draw over it: glb_skin.EYE_RIM), --eye-push D (DW1
#   units each eye moves out of its socket, default glb_skin.EYE_PUSH), --foot-ik (ground-touching limbs turned so
#   the feet follow the glTF's own: foot_ik), --recolour LO:HI:HUE[:SAT[:VAL]],... (palette colours in a hue range
#   turned to another hue: recolour_clut).
#   --held-pose SLOT=FILE (repeatable; build_species_batch.py passes species.json "held_poses"): an empty animation
#   slot gets a held pose, an eased move from the idle's first frame into FILE's pose (work/species/*_pose.json: per
#   bone of this build's skeleton, DW1 frame angles and offsets), held at the end (held_pose_blob). Its animation goes
#   after all the others, so every other slot keeps its bytes and its place in the table.
#   --anim-frames SLOT=FILE (repeatable; build_species_batch.py passes species.json "anim_frames"): an empty animation
#   slot gets a baked animation, FILE's bone values per tick (work/species/*.frames.json, written for this build's
#   skeleton by a generator such as dw1_roof_anims.py), a forever loop when FILE says "loop" (its last frame equals its
#   first); it goes after all the others (and after the held poses), so every other slot keeps its bytes.
#   --slot-frames SLOT=FILE (repeatable; build_species_batch.py passes species.json "slot_frames"): a template slot's
#   animation replaced by FILE's baked one (same format, written by a generator such as dw1_warg_anims.py), with the
#   slot's sound cues re-timed to it and FILE's own root track (or the template's, for a file of the same length);
#   a baked idle (slot 0) also gives the size data (height, radius).
#   --slot-same SLOT=SRC (repeatable; build_species_batch.py passes species.json "slot_same"): SLOT plays the very
#   animation built for the earlier slot SRC (one stored copy).
#   --max-bones N (build_species_batch.py passes species.json "max_bones"): a partner skeleton of up to N bones, at most
#   NATIVE_PARTNER_BONES (the native port's partner arrays, native_build.py; the PS1 has room for 34), for the tech
#   anchors of a skeleton that is already near the limit; such a species needs the native exe.
#   --anchor-bones 1,... (build_species_batch.py passes species.json "anchor_bones"): more template bone ids that get a
#   tech anchor (an invisible bone oriented like the template's at idle), besides the ones in the effects' anchor
#   lists: bones a tech's script reads by number for their turn (getSourceBoneTransform: Hand of Fate aims its fist
#   by bone 1; on Seraphimon's DW2 torso it flew off 111 degrees to his side and never hit; efe_source_bones.py lists
#   them). "K@root" hangs anchor K from the body's root (at the matched bone's idle place) instead of the matched bone:
#   it then turns with the way he faces, not with a limb (Seraphimon's nearest bone to Angemon's pelvis is a thigh).
#   Renumbers the skeleton: frames files made for the old one must be made again.
#   --techs 0x11,0x2f,... (build_species_batch.py passes species.json "techs"): this species' own tech list (in this
#   order: animation slot 0x2E + i plays techs[i]) in place of its G4 proposal entry's, which another type may share
#   (DIAX, the final boss, has its own while the partner Diaboromon DIAB keeps the proposal's).
#   --tech-clips "0x2b=60,0x09=105/spin=1,..." (glTF species; build_species_batch.py passes species.json "tech_clips"):
#   the clip (an id of the clip map) each tech plays, instead of the three attack clips spread by timing; each such
#   tech keeps its own template animation's length and strike (no sharing with techs on other clips). "/spin=N" turns
#   the body N times about the vertical while it plays; "/strike=K" lands the clip's frame K (30 fps, from the
#   segment's start) on the strike instead of its fastest moment. A clip map entry may be a segment: "105=fa01@280-350" (30 fps
#   frames of the glTF clip, both ends included; eased in from and back to idle when it starts or ends mid-motion).
#   --slot-tol 0x1c=3,... (build_species_batch.py passes species.json "slot_tol"): those slots' encoder tolerance N
#   times coarser than the build's step (bytes for the PS1 budget from slots nobody would notice).
#   --mouth JSON (build_species_batch.py passes species.json "mouth"): the jaw moves in every slot by what the Digimon
#   does there (species_mouth.py: shut at rest and asleep, bites when eating, open on its cries...), also in
#   --slot-frames files; the build JSON keeps the resolved record ("mouth") for species_slot_splice.py.
import json
import math
import re
import struct
import sys
from itertools import permutations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_evo_data  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_skin_from_dw2 as S  # noqa: E402
import dw2_model as D  # noqa: E402
import species_mouth as MO  # noqa: E402
import tim as T  # noqa: E402

MAX_MMD = 0x18800  # PARTNER_MODEL_BUFFER (100,352 B = 49 sectors, so a whole-sector read never overflows it)
NATIVE_MAX_MMD = 0x80000   # the native port's room (game/model_room.c NATIVE_MODEL_ROOM): --max-mmd up to this
PARTNER_BONES = 34
NATIVE_PARTNER_BONES = 40   # the native port's PARTNER_POSITION_DATA / PARTNER_MOMENTUM_DATA (native_build.py): --max-bones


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
    """Keep a complex template stream's control flow, root motion and sounds; drop all body-bone records and the
    template's texture copies (its eye and mouth frames are not in the new species' texture)."""
    ops = []
    for op in a["ops"]:
        if op[0] == "key":
            ops.append(("key", op[1], [r for r in op[2] if r[0] & 0x3F == 0]))
        elif op[0] != "texmove":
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


def tech_timing_sources(techs, tmoves, move_data):
    """Template tech-list position whose animation timing each tech uses: its own position when the template has
    the tech, else the template tech of the same specialty with the nearest power (else nearest power overall).
    Effects are timed to the animation, so a tech keeps the template's own timing wherever there is one."""
    out = []
    for t in techs:
        if t in tmoves:
            out.append(tmoves.index(t))
            continue
        same = [i for i, m in enumerate(tmoves) if move_data[m]["special"] == move_data[t]["special"]] or list(range(len(tmoves)))
        out.append(min(same, key=lambda i: abs(move_data[tmoves[i]]["power"] - move_data[t]["power"])))
    return out


SPECIALTIES = ["Fire", "Battle", "Air", "Earth", "Ice", "Mech", "Filth"]


def load_new_techs(proposal_path):
    """dw12 techs from new_techs.json beside the proposal: {id: tech} with dw2_cast from out/dw2_skills.json."""
    path = Path(proposal_path).with_name("new_techs.json") if proposal_path else None
    if not path or not path.exists():
        return {}
    skills = {s["id"]: s for s in json.loads((path.parents[1] / "out/dw2_skills.json").read_text())}
    techs = {t["id"]: t for t in json.loads(path.read_text(encoding="utf-8"))["techs"]}
    for t in techs.values():
        t["dw2_cast"] = skills[t["dw2"]]["cast"]
    return techs


def load_move_data(dw1):
    """MOVE_DATA (src/main/item.c): per tech id {power, special}."""
    src = dw1_evo_data.us_only((Path(dw1) / "src/main/item.c").read_text(encoding="utf-8"))
    body = src[src.index("Move MOVE_DATA["):]
    body = body[body.index("{") + 1:body.index("\n};")]
    rows = re.findall(r"\{([^{}]*)\}", body)
    return [{"power": int(v[1], 16), "special": int(v[5], 16)} for v in (re.findall(r"0x[0-9a-fA-F]+", r) for r in rows)]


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


def rigid_body_mapping(base, tskel, skel):
    """Limb mapping plus: every unmapped root-level new bone follows the template's main body bone (the bone with the
    largest subtree), so lunges, leans and falls transfer to body plans whose limbs don't match the template's."""
    kids = [[] for _ in tskel]
    for k in range(1, len(tskel)):
        kids[tskel[k][1]].append(k)

    def size(k):
        return 1 + sum(size(c) for c in kids[k])

    body = max(range(1, len(tskel)), key=lambda k: (size(k), -k))
    return [m if (m is not None or j == 0 or skel[j][1] != 0) else (body, body) for j, m in enumerate(base)]


def structural_mapping(tj, nj, tskel, skel, tverts, nverts, neck=False):
    """Body-plan mapping for skeletons the limb finder misreads (e.g. a penguin's beak taken for arms, a bat's
    loose wing bones): head = largest mesh in the top 55 % of the body; arms = side branches outside the head and
    legs (flippers, wings, arms), paired by side; legs as in _limbs; unmapped root-level bones follow the
    template's main body bone."""
    th = max(-p[1] for p in tj) or 1
    nh = max(-p[1] for p in nj) or 1
    tjn = [[c / th for c in p] for p in tj]
    njn = [[c / nh for c in p] for p in nj]

    def kids_of(skeleton):
        out = [[] for _ in skeleton]
        for j in range(1, len(skeleton)):
            out[skeleton[j][1]].append(j)
        return out

    def subtree(kids, j):
        out, stack = set(), [j]
        while stack:
            k = stack.pop()
            out.add(k)
            stack += kids[k]
        return out

    def plan(skeleton, joints, verts):
        kids = kids_of(skeleton)
        top = [j for j in range(1, len(skeleton)) if verts[j] > 0 and joints[j][1] < -0.45]
        head = max(top, key=lambda j: verts[j]) if top else None
        legs, _, _ = _limbs(skeleton, joints)
        in_legs = {b for c in legs for b in c}
        in_head = subtree(kids, head) if head else set()
        arms = []
        for b in range(1, len(skeleton)):
            if b in in_head or b in in_legs or verts[b] == 0:
                continue
            par = skeleton[b][1]
            if par in in_head or par in in_legs:
                continue
            if par > 0 and verts[par] > 0 and len(kids[par]) < 2:
                continue   # inside a chain, not its start
            chain = [b]
            while True:
                nxt = [c for c in kids[chain[-1]] if c not in in_head and c not in in_legs]
                if not nxt:
                    break
                chain.append(max(nxt, key=lambda c: len(subtree(kids, c))))
            if abs(joints[chain[-1]][0]) > 0.1:
                arms.append(chain)
        return head, legs, arms, kids

    thead, tlegs, tarms, tkids = plan(tskel, tjn, tverts)
    nhead, nlegs, narms, _ = plan(skel, njn, nverts)
    pairs = _pair(nlegs, tlegs, njn, tjn) + _pair(narms, tarms, njn, tjn)
    mapping = [None] * len(skel)
    for nc, tc in pairs:
        nf, tf = _chain_frac(nc, njn), _chain_frac(tc, tjn)
        for j, f in zip(nc, nf):
            k = max(i for i in range(len(tc)) if tf[i] <= f + 1e-6)
            mapping[j] = tc[min(k, len(tc) - 1)]
    body = max(range(1, len(tskel)), key=lambda k: (len(subtree(tkids, k)), -k))

    def neck_chain(skeleton, verts, head):
        """Meshed bones from the body up to the head (top-down), e.g. chest -> neck -> head."""
        chain, j = [head], head
        while skeleton[j][1] > 0:
            j = skeleton[j][1]
            if verts[j] > 0:
                chain.append(j)
        return chain[::-1]

    if thead and nhead and not neck:
        mapping[nhead] = (thead, body) if skel[nhead][1] == 0 else thead
    elif thead and nhead:
        # the whole neck chain carries the template's head motion (a raised or lowered head bends the neck)
        nc, tc = neck_chain(skel, nverts, nhead), neck_chain(tskel, tverts, thead)
        nf, tf = _chain_frac(nc, njn), _chain_frac(tc, tjn)
        for j, f in zip(nc, nf):
            if mapping[j] is not None and j != nhead:
                continue   # already a limb bone
            k = tc[min(max(i for i in range(len(tc)) if tf[i] <= f + 1e-6), len(tc) - 1)]
            mapping[j] = (k, body) if skel[j][1] == 0 else k
    for j in range(1, len(skel)):
        if mapping[j] is None and skel[j][1] == 0:
            mapping[j] = (body, body)
    return mapping


def head_bone(skeleton, joints, verts):
    """Largest mesh whose joint is in the top 55 % of the body (same rule as structural_mapping)."""
    h = max(-p[1] for p in joints) or 1
    top = [j for j in range(1, len(skeleton)) if verts[j] > 0 and joints[j][1] / h < -0.45]
    return max(top, key=lambda j: verts[j]) if top else None


def torso_bone(verts, head):
    """Largest mesh other than the head."""
    cands = [j for j in range(1, len(verts)) if verts[j] > 0 and j != head]
    return max(cands, key=lambda j: verts[j]) if cands else None


def head_travel(frames_world, head, centroid, torso):
    """Largest travel of the head mesh centre measured in the torso's frame, as a share of height: a nod, a raised
    or lowered head; the whole body lunging or bobbing with the head along does not count."""
    h = max(-p[1] for _, p in frames_world[0]) or 1

    def pt(w):
        r, t = w[head]
        q = [sum(r[i][k] * centroid[k] for k in range(3)) + t[i] for i in range(3)]
        if torso is None:
            return q
        rt, tt = w[torso]
        return _app(_inv(rt), [a - b for a, b in zip(q, tt)])

    p0 = pt(frames_world[0])
    return max(sum((a - b) ** 2 for a, b in zip(pt(w), p0)) ** 0.5 for w in frames_world) / h


def travel(frames_world):
    """Largest joint displacement from the first sampled frame, as a share of the first frame's height."""
    h = max(-p[1] for _, p in frames_world[0]) or 1
    return max(max(sum((a[1][i] - b[1][i]) ** 2 for i in range(3)) ** 0.5 for a, b in zip(w, frames_world[0]))
               for w in frames_world) / h


def _scaled_rotation(d, s):
    """Rotation matrix d with its angle scaled by s (same axis); s = 1 returns d."""
    if s == 1.0:
        return d
    c = max(-1.0, min(1.0, (d[0][0] + d[1][1] + d[2][2] - 1) / 2))
    ang = math.acos(c)
    if ang < 1e-6:
        return d
    k = 2 * math.sin(ang)
    ax = [(d[2][1] - d[1][2]) / k, (d[0][2] - d[2][0]) / k, (d[1][0] - d[0][1]) / k]
    a = ang * s
    ca, sa, t = math.cos(a), math.sin(a), 1 - math.cos(a)
    x, y, z = ax
    return [[t * x * x + ca, t * x * y - sa * z, t * x * z + sa * y],
            [t * x * y + sa * z, t * y * y + ca, t * y * z - sa * x],
            [t * x * z - sa * y, t * y * z + sa * x, t * z * z + ca]]


def leg_chains(skel, feet):
    """New-skeleton bones from each foot up to (not including) the bones shared by all feet (the body)."""
    def anc(j):
        out = []
        while j:
            out.append(j)
            j = skel[j][1]
        return out
    chains = [anc(f) for f in feet]
    shared = set(chains[0]).intersection(*chains[1:]) if chains else set()
    return {j for c in chains for j in c if j not in shared}


def foot_travel(worlds, feet):
    """Mean forward (z) travel range of the given foot bones over the frames' world matrices."""
    return sum(max(w[f][1][2] for w in worlds) - min(w[f][1][2] for w in worlds) for f in feet) / max(1, len(feet))


def retarget(tblob, tbones, tskel, t_idle_w, skel, n_idle_w, n_idle_local, mapping, ratio, hub, feet, ticks,
             hop=1.0, return_source=False, fit_stride=False):
    """Template animation -> new-skeleton track: each mapped new bone gets its template bone's world-space
    rotation change from idle (W = D * W_idle); unmapped bones keep their idle local rotation. Root-level bones
    also follow the template bone's world translation change (scaled), so the body bobs and the feet step.
    fit_stride (locomotion): the body moves at the template's speed, so when the new legs step further than the
    template's feet travel, the leg chains' rotation changes are scaled down until the strides match (else the
    planted feet skate)."""
    if return_source:
        sim, timeline = A.play(tblob, tbones, ticks=ticks, keep_root=True, return_timeline=True)
    else:
        sim = A.play(tblob, tbones, ticks=ticks, keep_root=True)
    legs = leg_chains(skel, feet[0]) if fit_stride and feet[0] and feet[1] else set()
    out = _retarget_frames(sim, tskel, t_idle_w, skel, n_idle_w, n_idle_local, mapping, ratio, hub, feet, hop, set(), 1.0)
    if legs:
        want = foot_travel([M.world_matrices(tskel, pose_of(vals)) for vals in sim], feet[1])
        stride = 1.0
        for _ in range(3):          # angle scaling is not exactly proportional to stride: refine a few times
            got = foot_travel([M.world_matrices(skel, pose_of([[0] * 9] + frame)) for frame in out], feet[0])
            if want <= 0 or got <= 1.03 * want:
                break
            stride = max(0.4, stride * want / got)
            out = _retarget_frames(sim, tskel, t_idle_w, skel, n_idle_w, n_idle_local, mapping, ratio, hub, feet, hop,
                                   legs, stride)
    A.unwrap_euler(out)
    return (out, sim, timeline) if return_source else out


def _retarget_frames(sim, tskel, t_idle_w, skel, n_idle_w, n_idle_local, mapping, ratio, hub, feet, hop, legs, stride):
    out = []
    for vals in sim:
        tw = M.world_matrices(tskel, pose_of(vals))
        rot = [None] * len(skel)
        rot[0] = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]

        def world_rot(j):
            if rot[j] is None:
                k = mapping[j][0] if isinstance(mapping[j], tuple) else mapping[j]
                if k is not None:
                    d = _mul(tw[k][0], _inv(t_idle_w[k][0]))
                    if j in legs:
                        d = _scaled_rotation(d, stride)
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
            if par == 0 and isinstance(mapping[j], tuple):
                # attached to template bone k: the joint moves as a point rigidly fixed to k (lean, turn and bob),
                # so a root-level head or body part stays on the body instead of copying a long neck's travel
                k = mapping[j][1]
                d = _mul(tw[k][0], _inv(t_idle_w[k][0]))
                rel = [a / ratio - c for a, c in zip(loc, t_idle_w[k][1])]
                loc = [ratio * (x + c) for x, c in zip(_app(d, rel), tw[k][1])]
            elif par == 0:  # root-level bones: their template bone's translation, or the body (leg hub) bob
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
    return out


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


def recolour_clut(clut, spec):
    """--recolour LO:HI:HUE[:SAT[:VAL]],...: palette colours whose hue (degrees) is in LO..HI, and that are not grey
    (saturation over 0.08), turned to HUE, their saturation and value scaled by SAT / VAL; the STP bit and the
    transparent black kept. DW2 colours MetalGarurumon purple (the user, 2026-10-31: "recolour him blue")."""
    import colorsys
    rules = [[float(v) for v in r.split(":")] + [1.0, 1.0][len(r.split(":")) - 3:] for r in spec.split(",")]
    words = list(struct.unpack(f"<{len(clut) // 2}H", clut))
    for i, c in enumerate(words):
        if c & 0x7FFF == 0:
            continue
        r, g, b = (c & 31) / 31, ((c >> 5) & 31) / 31, ((c >> 10) & 31) / 31
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        for lo, hi, to, sat, val in rules:
            if s > 0.08 and lo <= h * 360 <= hi:
                r, g, b = colorsys.hsv_to_rgb(to / 360, min(1.0, s * sat), min(1.0, v * val))
                q = [max(0, min(31, round(x * 31))) for x in (r, g, b)]
                if q == [0, 0, 0]:
                    q = [0, 0, 1]   # pure black would turn transparent
                words[i] = (c & 0x8000) | q[0] | q[1] << 5 | q[2] << 10
                break
    return struct.pack(f"<{len(words)}H", *words)


def opt_take(a, name, default=None):
    """Remove '--name value' from the argument list and return the value."""
    if name not in a:
        return default
    k = a.index(name)
    v = a[k + 1]
    del a[k:k + 2]
    return v


def _quat(m):
    """Unit quaternion (w, x, y, z) of a 3x3 rotation matrix."""
    t = m[0][0] + m[1][1] + m[2][2]
    if t > 0:
        s = math.sqrt(t + 1) * 2
        return ((s / 4), (m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s)
    i = max(range(3), key=lambda k: m[k][k])
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(1 + m[i][i] - m[j][j] - m[k][k]) * 2
    q = [0.0] * 4
    q[0] = (m[k][j] - m[j][k]) / s
    q[1 + i] = s / 4
    q[1 + j] = (m[j][i] + m[i][j]) / s
    q[1 + k] = (m[k][i] + m[i][k]) / s
    return tuple(q)


def _slerp_angles(a, b, t, prev):
    """DW1 frame angles (RotMatrix x, y, z; 4096 = a turn) a fraction t of the way from a to b along the shortest
    rotation, each angle unwrapped to lie near `prev`."""
    qa, qb = _quat(M.rot_matrix(*a)), _quat(M.rot_matrix(*b))
    d = sum(x * y for x, y in zip(qa, qb))
    if d < 0:
        qb, d = tuple(-x for x in qb), -d
    if d > 0.9995:
        q = [x + (y - x) * t for x, y in zip(qa, qb)]
    else:
        th = math.acos(d)
        q = [(math.sin((1 - t) * th) * x + math.sin(t * th) * y) / math.sin(th) for x, y in zip(qa, qb)]
    n = math.sqrt(sum(x * x for x in q))
    w, x, y, z = (v / n for v in q)
    m = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    ry = math.asin(max(-1.0, min(1.0, m[0][2])))
    if abs(math.cos(ry)) > 1e-6:
        rx, rz = math.atan2(-m[1][2], m[2][2]), math.atan2(-m[0][1], m[0][0])
    else:
        rx, rz = math.atan2(m[2][1], m[1][1]), 0.0
    out = [v * A.TURN / (2 * math.pi) for v in (rx, ry, rz)]
    return [v + round((p - v) / A.TURN) * A.TURN for v, p in zip(out, prev)]


def _smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _pose_between(a, b, w, prev_rot):
    """One bone's 9 values a fraction w of the way from a to b: scale and offset linear, the turn along the shortest
    rotation (quaternion slerp), its angles unwrapped next to prev_rot."""
    rot = _slerp_angles(a[3:6], b[3:6], w, prev_rot) if w > 0 else \
        [v + round((p - v) / A.TURN) * A.TURN for v, p in zip(a[3:6], prev_rot)]
    return [x + (y - x) * w for x, y in zip(a[:3], b[:3])] + rot + [x + (y - x) * w for x, y in zip(a[6:9], b[6:9])]


def ease_from(frames, home, n, linear=False):
    """In place: the first n frames start at `home` (one pose, per bone 9 values) and ease (smoothstep) into the
    clip: frame 0 is home, frame n the clip's own. Angles are made continuous afterwards (A.unwrap_euler)."""
    n = min(n, len(frames) - 1)
    if n < 1:
        return
    prev = [list(b[3:6]) for b in home]
    for f in range(n):
        w = f / n if linear else _smooth(f / n)
        row = [_pose_between(h, c, w, p) for h, c, p in zip(home, frames[f], prev)]
        prev = [r[3:6] for r in row]
        frames[f] = row
    A.unwrap_euler(frames)


def ease_to(frames, home, start, linear=False):
    """In place: from frame `start` on, the clip eases (smoothstep) into `home`, which the last frame reaches."""
    n = len(frames) - 1 - start
    if n < 1:
        return
    base = [[list(b) for b in fr] for fr in frames[start:]]
    prev = [list(b[3:6]) for b in frames[start]]
    for k in range(1, n + 1):
        w = k / n if linear else _smooth(k / n)
        row = [_pose_between(c, h, w, p) for c, h, p in zip(base[k], home, prev)]
        prev = [r[3:6] for r in row]
        frames[start + k] = row
    A.unwrap_euler(frames)


def back_to_start(frames, n_back):
    """A forever loop that returns: n_back frames easing (smoothstep, slerp) from the last frame back to the first,
    the last of them the first frame itself, so the cycle closes and the gesture plays again from its start."""
    first, last = frames[0], frames[-1]
    prev = [list(b[3:6]) for b in last]
    for k in range(1, n_back + 1):
        w = _smooth(k / n_back)
        row = [_pose_between(c, h, w, p) for c, h, p in zip(last, first, prev)]
        prev = [r[3:6] for r in row]
        frames.append(row)
    A.unwrap_euler(frames)


def loop_section(ta):
    """(start frame, end frame) of a stream's forever loop: the endloop at frame Le jumps back to frame Ls, so a cycle
    is Le - Ls ticks and starts on tick Ls - 1; None without a forever loop."""
    if not any(o[0] == "loop" and o[1] & 0xFF == 0xFF for o in ta["ops"]):
        return None
    ends = [o for o in ta["ops"] if o[0] == "endloop"]
    return (ends[-1][2], ends[-1][1] & 0xFFF) if ends else None


def held_pose_blob(idle_blob, n_final, final_skel, path):
    """(blob, frames) of a held pose (--held-pose): from the idle animation's first frame, eased (smoothstep; each
    bone turns along its shortest rotation, quaternion slerp) into the pose of `path` over its ease_frames, then that
    pose for hold_frames; a one-shot, so DW1 keeps the last frame when it ends. No root motion, no scale."""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if spec["bone_count"] != n_final or spec["skeleton"] != json.loads(json.dumps(final_skel)):
        sys.exit(f"{path}: made for another skeleton (bone count or parents differ from this build's)")
    by_bone = {b["bone"]: b["rot"] + b["loc"] for b in spec["bones"]}
    if sorted(by_bone) != list(range(1, n_final)):
        sys.exit(f"{path}: needs bones 1..{n_final - 1} once each")
    start = A.play(idle_blob, n_final, ticks=1)[0]   # bones 1..n-1: [scale 3, rot 3, loc 3]
    n_ease, n_hold = int(spec.get("ease_frames", 16)), int(spec.get("hold_frames", 24))
    frames, prev = [], [list(s0[3:6]) for s0 in start]
    for f in range(n_ease + n_hold):
        k = min(1.0, f / n_ease)
        k = k * k * (3 - 2 * k)
        row = []
        for b, s0 in enumerate(start, 1):
            end = list(by_bone[b])
            if k >= 1:   # the pose itself, its angles unwrapped next to the last eased frame's
                rot = [v + round((p - v) / A.TURN) * A.TURN for v, p in zip(end[:3], prev[b - 1])]
            else:
                rot = _slerp_angles(s0[3:6], end[:3], k, prev[b - 1])
            prev[b - 1] = rot
            loc = [a0 + (a1 - a0) * k for a0, a1 in zip(s0[6:9], end[3:6])]
            row.append([4096, 4096, 4096] + rot + loc)
        frames.append(row)
    return A.encode(frames, False, len(frames), False), frames


def anim_frames_blob(n_final, final_skel, path):
    """(blob, frames, loop) of a baked animation (--anim-frames): the bone values per tick of `path` ([rx, ry, rz, x, y,
    z] per bone 1..n-1), angles made continuous (A.unwrap_euler), a loop closed on its first frame (A.close_loop), as
    one stream (A.encode). No root motion, no scale."""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if spec["bone_count"] != n_final or spec["skeleton"] != json.loads(json.dumps(final_skel)):
        sys.exit(f"{path}: made for another skeleton (bone count or parents differ from this build's)")
    frames = [[[4096.0, 4096.0, 4096.0] + [float(v) for v in b] for b in f] for f in spec["frames"]]
    if len(frames) < 2 or any(len(f) != n_final - 1 or any(len(b) != 9 for b in f) for f in frames):
        sys.exit(f"{path}: needs at least 2 frames of {n_final - 1} bones x 6 values")
    loop = bool(spec.get("loop"))
    A.unwrap_euler(frames)
    if loop:
        A.close_loop(frames)
    return A.encode(frames, False, len(frames), loop), frames, loop


def slot_frames_blob(path, n_final, final_skel, ta, fc, mouth=None, slot=None):
    """(blob, frames) of --slot-frames: a template slot's animation replaced by the bone values per tick of `path` (the
    --anim-frames file format; its "loop" decides), the template slot's sound cues re-timed to the file's length, root
    motion from the file's "root" (per tick [rx, ry, rz, x, y, z] of bone 0: in a loop the last tick's offset is what
    the entity moves each cycle, as the template walks do) or, for a file of the template slot's own length, the
    template's root records. Scale: the file's "scale" (per bone 1..n-1 [sx, sy, sz], 4096 = 1, the same every tick:
    a build whose own clips scale bones, Dolphmon's root parts 1.15), its "scale_frames" (per tick, per bone 1..n-1
    [sx, sy, sz]: a slot whose clip scales bones as it plays, Veemon's Fire Tower stretching his forearms 20 %) or
    none. With `mouth` (species_mouth.resolve's
    record), the jaw gets the slot's mouth motion (species_mouth.apply; the file's jaw counts from its first frame, as a retarget's: frames files carry the idle's jaw)."""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if spec["bone_count"] != n_final or spec["skeleton"] != json.loads(json.dumps(final_skel)):
        sys.exit(f"{path}: made for another skeleton (bone count or parents differ from this build's)")
    sc = spec.get("scale") or [[4096.0] * 3] * (n_final - 1)   # per bone [sx, sy, sz], every tick (4096 = 1)
    if len(sc) != n_final - 1 or any(len(b) != 3 for b in sc):
        sys.exit(f"{path}: \"scale\" needs {n_final - 1} bones x 3 values")
    sc_t = spec.get("scale_frames") or [sc] * len(spec["frames"])   # per tick, per bone [sx, sy, sz]
    if spec.get("scale") and spec.get("scale_frames"):
        sys.exit(f"{path}: \"scale\" or \"scale_frames\", not both")
    if len(sc_t) != len(spec["frames"]) or any(len(s) != n_final - 1 or any(len(b) != 3 for b in s) for s in sc_t):
        sys.exit(f"{path}: \"scale_frames\" needs one row per frame of {n_final - 1} bones x 3 values")
    frames = [[[float(v) for v in s[i]] + [float(v) for v in b] for i, b in enumerate(f)]
              for f, s in zip(spec["frames"], sc_t)]
    if len(frames) < 2 or any(len(f) != n_final - 1 or any(len(b) != 9 for b in f) for f in frames):
        sys.exit(f"{path}: needs at least 2 frames of {n_final - 1} bones x 6 values")
    has_scale = any(abs(v - 4096) > A.TOL["scale"] for s in sc_t for b in s for v in b)
    n, loop = len(frames), bool(spec.get("loop"))
    A.unwrap_euler(frames)
    if loop:
        A.close_loop(frames)
    roots, sounds = template_parts(ta)
    extra = []
    # "sound_frames" (optional, one frame per template cue, in order): the file's own frames for the cues instead
    # (Seraphimon's self-heal finisher, dw1_sera_fixes.py, 2026-11-18: his cry on the flash, not where the template's
    # strike falls in proportion)
    own = spec.get("sound_frames")
    if own is not None and len(own) != len(sounds):
        sys.exit(f"{path}: \"sound_frames\" has {len(own)} frames for the template slot's {len(sounds)} sound cues")
    for k, (f, op) in enumerate(sounds):   # footsteps and cries at the same point of the motion
        g = max(1, min(n, round((f - 1) * (n - 1) / max(1, fc - 1)) + 1)) if own is None else max(1, min(n, int(own[k])))
        extra.append((g, (op[0], (op[1] & 0xF000) | g, *op[2:])))
    root_track = None
    if spec.get("root"):
        if len(spec["root"]) != n:
            sys.exit(f"{path}: the root track needs one row per frame ({n})")
        root_track, roots = [[4096.0, 4096.0, 4096.0] + [float(v) for v in r] for r in spec["root"]], []
    elif n != fc:
        sys.exit(f"{path}: {n} frames where the template slot has {fc}: give it a root track")
    # "tol" (optional, e.g. {"rot": 1, "loc": 0.5}): this file's encoder precision instead of the build's. Infermon's
    # insect walks (glb_round3_fixes.py, 2026-11-18): at the default (rot 6 a channel) the error added up along his
    # four-joint legs and the planted feet slid up to 9 units and sank 4; at rot 1 / loc 0.5 they hold within 2-3
    if mouth is not None and slot is not None:
        MO.apply(frames, mouth, slot, extra, loop, own=False, final_skel=final_skel)
    saved = dict(A.TOL)
    A.TOL.update({k: float(v) for k, v in (spec.get("tol") or {}).items() if k in A.TOL})
    try:
        return A.encode(frames, has_scale, n, loop, root_records=roots, extra_ops=extra, root_track=root_track), frames
    finally:
        A.TOL.update(saved)


DW2_RATE = 1.5     # DW2 clips play 1.5 of their frames per DW1 frame at their own pace (as GLB_RATE)
PIN_TICKS = 6      # a get-up's ground lift eases in from its first frame / out to its last over this many ticks
TIMING_SLACK = 3   # glTF techs share one animation when their template strikes differ by at most this many frames (0.15 s)


GLB_RATE = 1.5     # glTF clips are sampled at 30 fps, DW1 animations run at 20 frames a second
MAX_SQUEEZE = 2.0  # at most this much faster than the clip's own speed before its wind-up is cut instead (the end: x1.5)


def _blend(a, b, w, log_scale=False):
    """Bone rows a -> b by w, angles the short way round. log_scale (the --tech-clips path): scales blend
    geometrically (Infermon tucks its legs by shrinking the upper legs to 2 % and growing the feet back: blended
    linearly, the feet swelled to giant spikes halfway) and rotations by quaternion slerp (per-channel Euler blending
    near +-90 degrees of y, where x and z swing wildly between frames, flipped a leg 150 degrees for a frame in
    Infermon's Spinning Shot)."""
    out = []
    for ra, rb in zip(a, b):
        row = []
        for c in range(9):
            x = ra[c]
            if 3 <= c < 6:
                x += round((rb[c] - x) / A.TURN) * A.TURN
            if c < 3 and log_scale and x > 0 and rb[c] > 0:
                row.append(x * (rb[c] / x) ** w)
                continue
            row.append(x + (rb[c] - x) * w)
        if log_scale:
            row[3:6] = _slerp_angles(ra[3:6], rb[3:6], w, ra[3:6])
        out.append(row)
    return out


def depop(frames, parents, limit=2.0):
    """Per frame of a glTF track (Source.track rows, its own bone order and parents), the frame to use: one where a
    bone's scale times its parents' passes `limit` takes the nearest frame without (the later one on a tie). The glTF
    tucks Infermon's legs in one key with the upper legs still at 0.8 and the feet already 10.8x (fa01 frame 319,
    likewise ba01 / ba02): a frame of giant spiked feet, worse once retimed."""
    bad = []
    for fr in frames:
        w = []
        for k, row in enumerate(fr):
            p = parents[k]
            w.append(sum(row[0:3]) / 3 / 4096 * (w[p] if p >= 0 else 1.0))
        bad.append(max(w) > limit)
    good = [f for f, b in enumerate(bad) if not b]
    if not good:
        return list(range(len(frames)))
    return [min(good, key=lambda g: (abs(g - f), g < f)) if b else f for f, b in enumerate(bad)]


def _axis_angle(axis, ang):
    """Rotation matrix about a unit axis (Rodrigues)."""
    x, y, z = axis
    c, s, t = math.cos(ang), math.sin(ang), 1 - math.cos(ang)
    return [[t * x * x + c, t * x * y - s * z, t * x * z + s * y],
            [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
            [t * x * z - s * y, t * y * z + s * x, t * z * z + c]]


def _unit(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / n for c in v]


def spin_track(frames, skel, rest=None, spin=0.0, roll=0.0, flip=0.0, during=None, level=False):
    """In place, on the body (each bone hanging from the root; its parts follow): `spin` turns about the vertical and
    `roll` turns about the body's own long axis (its idle forward, -z, as it points in that frame), `flip` forward
    somersaults about its side axis (nose down first; Kuwagamon's own Spinning Shot tumbles so), all eased
    (smoothstep, no jolt at either end) over output frames `during` = (first, last), 1-based (default 10 % to 80 %).
    level: the body's pitch is taken out (its long axis brought to the horizontal) over the same frames, ramped in and
    out over a quarter of them each side: spun about the vertical, a body pitched nose-up wobbles like a falling top and
    passes end-on to a high camera (Infermon's ba02 capsule; user: "spinning shot seems broken").
    R' = Ry(spin) Raxis(roll) L R, t' = Ry(spin) t (roll and level turn the body about its own origin)."""
    n = len(frames)
    lo, hi = ((during[0] - 1) / max(1, n - 1), (during[1] - 1) / max(1, n - 1)) if during else (0.1, 0.8)
    for f, fr in enumerate(frames):
        u = min(1.0, max(0.0, (f / max(1, n - 1) - lo) / max(1e-9, hi - lo)))
        k = u * u * (3 - 2 * u)
        w = min(1.0, min(u, 1 - u) / 0.25) if 0 < u < 1 else 0.0   # level weight, ramped at both ends
        w = w * w * (3 - 2 * w)
        c, s = math.cos(2 * math.pi * spin * k), math.sin(2 * math.pi * spin * k)
        yaw = [[c, 0, s], [0, 1, 0], [-s, 0, c]]
        for b in range(1, len(skel)):
            if skel[b][1] != 0:
                continue
            row = fr[b - 1]
            r = M.rot_matrix(*row[3:6])
            rs = [[r[i][j] * row[j] / 4096 for j in range(3)] for i in range(3)]   # DW1: RotMatrix, then column scale
            turn = yaw
            if level or roll or flip:
                r0 = M.rot_matrix(*rest[b - 1][3:6]) if rest else [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
                fwd_local = [-r0[2][p] for p in range(3)]   # world -z (the front) at idle, in the bone's own frame
                fw = _unit(_app(r, fwd_local))
                extra = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
                if level and w > 0 and abs(fw[1]) > 1e-6:
                    fh = _unit([fw[0], 0.0, fw[2]])
                    axis = [fw[1] * fh[2] - fw[2] * fh[1], fw[2] * fh[0] - fw[0] * fh[2], fw[0] * fh[1] - fw[1] * fh[0]]
                    ang = math.acos(max(-1.0, min(1.0, sum(p * q for p, q in zip(fw, fh)))))
                    extra = _axis_angle(_unit(axis), ang * w)
                    fw = _unit(_app(extra, fw))
                if roll:
                    extra = _mul(_axis_angle(fw, 2 * math.pi * roll * k), extra)
                if flip:   # about fw x down (DW1 y down): the nose turns downwards
                    side = _unit([-fw[2], 0.0, fw[0]])
                    extra = _mul(_axis_angle(side, 2 * math.pi * flip * k), extra)
                turn = _mul(yaw, extra)
            fr[b - 1] = A.decompose_f(_mul(turn, rs), _app(yaw, row[6:9]))
    A.unwrap_euler(frames)


def warp_track(track, n_out, src_mark, out_mark, rest=None, ease_in=False, ease_out=False, log_scale=False):
    """track (frames of bone rows, GLB_RATE per output frame at natural speed) re-timed to n_out frames, piecewise
    linear: frame src_mark of the source lands on frame out_mark of the output (an attack's strike on its hit), the
    parts before and after stretched evenly. A wind-up that would play more than MAX_SQUEEZE x too fast starts later
    (eased in from `rest`, the idle pose), a follow-through more than 1.5 x that ends early (eased back to `rest`).
    ease_in / ease_out: always ease in from / back to `rest` (a clip segment that starts mid-motion, a held end pose),
    their scales geometrically; log_scale: scales between source frames geometrically too."""
    n_in = len(track)
    src_mark = min(max(src_mark, 0.0), n_in - 1.0)
    out_mark = min(max(out_mark, 0.0), n_out - 1.0)
    start, end = 0.0, n_in - 1.0
    top = GLB_RATE * MAX_SQUEEZE
    if out_mark > 0 and src_mark / out_mark > top:
        start = src_mark - out_mark * top
    tail = n_out - 1 - out_mark
    if tail > 0 and (n_in - 1 - src_mark) / tail > top * 1.5:
        end = src_mark + tail * top * 1.5
    res = []
    for k in range(n_out):
        if k <= out_mark:
            pos = start + (src_mark - start) * (k / out_mark) if out_mark > 0 else src_mark
        else:
            pos = src_mark + (end - src_mark) * (k - out_mark) / max(1e-9, tail)
        i0 = min(int(pos), n_in - 1)
        i1 = min(i0 + 1, n_in - 1)
        w = pos - i0
        if log_scale:   # scales geometrically between source frames (a leg tuck within one frame swelled the feet)
            res.append(_blend(track[i0], track[i1], w, log_scale=True))
        else:
            res.append([[av + (bv - av) * w for av, bv in zip(ab, bb)] for ab, bb in zip(track[i0], track[i1])])
    if rest is not None and (start > 0 or ease_in):
        n = max(1, min(5 if ease_in else 3, int(out_mark) // 2))
        for k in range(n):
            res[k] = _blend(rest, res[k], k / n, log_scale=ease_in)
    if rest is not None and (end < n_in - 1 or ease_out):
        n = max(1, min(6 if ease_out else 4, int(tail) // 2))
        for j in range(n):
            k = n_out - n + j
            res[k] = _blend(res[k], rest, (j + 1) / n, log_scale=ease_out)
    if log_scale or ease_in or ease_out:   # slerped frames take the Euler solution nearest the frame before
        A.unwrap_euler(res)
    return res


def foot_chains(skel, rows0):
    """Ground-touching limbs: each leaf part in the lowest fifth of the joints' height range at rows0 (a frame of
    bones 1..n-1), with the single-child chain above it up to (not including) the bone it branches from."""
    kids = {b: [c for c in range(1, len(skel)) if skel[c][1] == b] for b in range(len(skel))}
    ys = [t[1] for _, t in M.world_matrices(skel, pose_of([[0] * 9] + rows0))]
    top, low = min(ys[1:]), max(ys[1:])
    out = []
    for leaf in range(1, len(skel)):
        if kids[leaf] or skel[leaf][0] < 0 or ys[leaf] < top + 0.8 * (low - top):
            continue
        chain, j = [], skel[leaf][1]
        while j > 0 and len(kids[j]) == 1:
            chain.insert(0, j)
            j = skel[j][1]
        if len(chain) >= 2:
            out.append((chain, leaf))
    return out


def foot_ik(rows, targets, skel, chains, iters=8, damp=15.0, step=0.35):
    """In place, a glTF clip's frames (bones 1..n-1): each ground-touching limb's joints turn (damped least squares,
    spread along the chain) until its foot joint is where the glTF's own animation puts it (targets: per frame, one
    DW1 position per chain); the foot keeps its world orientation. Joints merged away (Infermon's knees and inner
    arm joints) no longer bend, so the rigid limbs could not follow the body's sway: standing still, the feet slid
    8-38 units back and forth where the glTF's stay within 2 (user playtest: the idle foot shuffle looked broken)."""
    import numpy as np

    def orth(r):
        r = np.array(r, float)
        return r / np.maximum(np.linalg.norm(r, axis=0), 1e-9)

    def axis_angle(v):
        a = np.linalg.norm(v)
        if a < 1e-9:
            return np.eye(3)
        k = v / a
        kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        return np.eye(3) + np.sin(a) * kx + (1 - np.cos(a)) * kx @ kx

    for fr, tg in zip(rows, targets):
        w0 = M.world_matrices(skel, pose_of([[0] * 9] + fr))
        keep = {leaf: orth(w0[leaf][0]) for _, leaf in chains}
        for _ in range(iters):
            w = M.world_matrices(skel, pose_of([[0] * 9] + fr))
            moved = False
            for (chain, leaf), t in zip(chains, tg):
                e = np.array(w[leaf][1], float)
                err = np.asarray(t, float) - e
                if np.linalg.norm(err) < 0.5:
                    continue
                moved = True
                cols = [np.cross(ax, e - np.array(w[j][1], float)) for j in chain for ax in np.eye(3)]
                jac = np.array(cols).T
                d = jac.T @ np.linalg.solve(jac @ jac.T + damp ** 2 * np.eye(3), err)
                for i, j in enumerate(chain):
                    v = d[3 * i:3 * i + 3]
                    if np.linalg.norm(v) > step:
                        v = v * step / np.linalg.norm(v)
                    q = orth(w[skel[j][1]][0])
                    r_local = np.array(M.rot_matrix(*fr[j - 1][3:6]), float)
                    fr[j - 1][3:6] = A.decompose_f((q.T @ axis_angle(v) @ q @ r_local).tolist(), (0, 0, 0))[3:6]
            if not moved:
                break
        w = M.world_matrices(skel, pose_of([[0] * 9] + fr))
        for _, leaf in chains:   # the foot as it was turned in the world (its own cup and spikes keep their angle)
            q = orth(w[skel[leaf][1]][0])
            fr[leaf - 1][3:6] = A.decompose_f((q.T @ keep[leaf]).tolist(), (0, 0, 0))[3:6]
    A.unwrap_euler(rows)


PLANT_BAND, PLANT_EASE = 0.35, 0   # plant_feet: a foot is down in the lowest share of its lift; edges ease over
# frames (Infermon: 0.35 and none left 1.8 units of slide a frame against the body's 20; 0.2 and 2 frames, 9)


def plant_feet(rows, root, skel, chains, band=None, reach=30.0, ease=None):
    """In place, a looping walk (rows: frames 0..n-1 of bones 1..n-1, the last equal to the first; root: the root
    motion's position per frame): each foot that touches the ground (its lowest point within `reach` of the lowest
    foot's) stays on one spot of the ground while it is down (in the lowest `band` of its own lift), through
    foot_ik, easing in and out over `ease` frames. The body moves at the template's speed, which the glTF's run
    does not match (Infermon's feet slid 12-15 units a frame against the body's 20; user playtest: gliding)."""
    import numpy as np
    band = PLANT_BAND if band is None else band
    ease = PLANT_EASE if ease is None else ease
    n = len(rows) - 1
    if n < 4:
        return
    travel = np.array(root[n], float) - np.array(root[0], float)
    pos = np.array([[t for _, t in M.world_matrices(skel, pose_of([[0] * 9] + fr))] for fr in rows[:n]], float)
    ys = pos[:, [leaf for _, leaf in chains], 1]          # y down: larger is lower
    floor = ys.max()
    targets = [[pos[f, leaf].copy() for _, leaf in chains] for f in range(n)]
    for c, (_, leaf) in enumerate(chains):
        y = ys[:, c]
        if y.max() < floor - reach or np.ptp(y) < 1:
            continue
        down = y >= y.max() - band * np.ptp(y)
        if down.all():
            continue
        start = int(np.argmin(down))                      # walk the cycle from a frame where this foot is up
        f = 0
        while f < n:
            i = (start + f) % n
            if not down[i]:
                f += 1
                continue
            run = []
            while f < n and down[(start + f) % n]:
                run.append(start + f)
                f += 1
            world = [pos[u % n, leaf] + np.array(root[u % n], float) + (u // n) * travel for u in run]
            spot = np.mean(world, axis=0)
            for k, u in enumerate(run):
                w = min(1.0, (k + 1) / (ease + 1), (len(run) - k) / (ease + 1))
                want = spot - np.array(root[u % n], float) - (u // n) * travel
                t = targets[u % n][c]
                t[0] += w * (want[0] - t[0])
                t[2] += w * (want[2] - t[2])
    foot_ik(rows[:n], targets, skel, chains, iters=8)
    rows[n] = [list(b) for b in rows[0]]


def ground_fix(rows, want, skel, bones):
    """In place, a glTF clip's frames (bones 1..n-1): the root-level bones move up or down so the rigid parts'
    lowest point is where the glTF's own skinning puts it (want: per frame, DW1 units below the origin, y down).
    Joints merged away no longer bend, so the rigid legs reached past the ground: Infermon's run sank 66-94 units
    into the floor while its skinned clip keeps the feet on it (user playtest: gliding)."""
    import numpy as np
    verts = {o: np.array(bones[o]["verts"], float) / A.SCALE for o, _ in skel if o >= 0 and bones[o]["verts"]}
    tops = [j for j in range(1, len(skel)) if skel[j][1] == 0]
    for fr, w in zip(rows, want):
        mats = M.world_matrices(skel, pose_of([[0] * 9] + fr))
        low = max(float((verts[o] @ np.array(r[1], float)).max()) + t[1]
                  for (o, _), (r, t) in zip(skel, mats) if o in verts)
        for j in tops:
            fr[j - 1][7] -= low - w


# --- round-2 floor pass (2026-11-16, DW2 species: moveset "floor_dw2"). Pure Python: the DW2 path runs with -I.
# The audit (work/out/anim_audit_20261115) found care gestures, walks, sleeps and hits with parts 35-260 units under
# the floor (Gomamon's sad gesture, Raidramon's front paws in every walk, Triceramon's block). Per frame, as
# glb_round1_fixes.py does for the glTF species: a body part under the floor lifts the body; a limb's part under it
# lifts the limb (two-bone IK straight up, the knee keeping its bend side and the foot its turn; a one- or two-bone
# limb swings up about its root); what is left lifts the body. The amounts are smoothed over time (a short running
# maximum, then a blur; around the cycle in a loop), and a one-shot's first or last frame that was on the floor stays
# exactly as it was (it is the idle the game switches from or to).
_UP = (0.0, -1.0, 0.0)   # DW1: y points down
KNEE_MIN = 45.0   # FloorPass: the tightest knee fold (degrees between thigh and shin) its IK makes
FLOOR_CLEAR = 3.0  # FloorPass: parts may reach this far under the floor (DW1 units): a toe dipping a few units is left be
FOLD_MARGIN = 20.0  # FloorPass: the knee folds its coherent way unless the other way is this many degrees shorter
SWING_IK = 50.0   # FloorPass: the largest swing (degrees) of a leg's hip-to-foot line its IK makes
SWING_MAX = 35.0  # FloorPass: the largest swing (degrees) of a one- or two-bone limb; the body lifts the rest
# FloorPass on an opted-in technique slot (moveset floor_dw2 "techs_by_dw2"): smooth_need's (reach, blur): a lift
# that follows the need tick by tick with a 3-tick blur; the walks' (2, 2) floated Veemon's jump kick (0x35) 30 units
# over the floor for 4 ticks after its landing
TECH_FLOOR_SMOOTH = (0, 1)


def hull_points(verts, n_dirs=96):
    """The vertices that are farthest along some of n_dirs directions (a golden spiral): the lowest point of a part
    in any pose is one of them to within about 1.5 % of the part's size, at a tenth of the work."""
    if len(verts) <= 24:
        return [list(v) for v in verts]
    keep = set()
    for i in range(n_dirs):
        y = 1 - 2 * (i + 0.5) / n_dirs
        r = math.sqrt(max(0.0, 1 - y * y))
        a = i * math.pi * (3 - math.sqrt(5))
        d = (r * math.cos(a), y, r * math.sin(a))
        keep.add(max(range(len(verts)), key=lambda k: d[0] * verts[k][0] + d[1] * verts[k][1] + d[2] * verts[k][2]))
    return [list(verts[k]) for k in sorted(keep)]


def _orth(r):
    """A 3x3 matrix's columns normalised (the turn without the scale)."""
    n = [math.sqrt(sum(r[i][c] ** 2 for i in range(3))) or 1.0 for c in range(3)]
    return [[r[i][c] / n[c] for c in range(3)] for i in range(3)]


def _tr(m):
    return [[m[j][i] for j in range(3)] for i in range(3)]


def _rot_between(a, b):
    """The shortest rotation taking direction a to direction b."""
    a, b = _unit(a), _unit(b)
    v = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
    s = math.sqrt(sum(x * x for x in v))
    c = sum(x * y for x, y in zip(a, b))
    if s < 1e-9:
        if c > 0:
            return [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]
        ax = _unit([0.0, -a[2], a[1]] if abs(a[0]) < 0.9 else [-a[1], a[0], 0.0])
        return _axis_angle(ax, math.pi)
    return _axis_angle([x / s for x in v], math.atan2(s, c))


def smooth_need(vals, loop, reach=2, blur=2):
    """A running maximum over +-reach frames, then a box blur over +-blur (around the cycle in a loop): a lift that
    starts a little before it is needed and fades a little after (glb_round1_fixes.smooth_up)."""
    n = len(vals)
    if n == 0:
        return vals
    idx = (lambda i: i % n) if loop else (lambda i: min(n - 1, max(0, i)))
    mx = [max(vals[idx(i + k)] for k in range(-reach, reach + 1)) for i in range(n)]
    return [sum(mx[idx(i + k)] for k in range(-blur, blur + 1)) / (2 * blur + 1) for i in range(n)]


class FloorPass:
    """The floor pass over one species' frames (real bones 1..n-1, DW1 units, y down)."""

    def __init__(self, skel, mesh_pts, limbs, floor, idle_row):
        self.skel, self.n = skel, len(skel)
        self.kids = {b: [c for c in range(1, self.n) if skel[c][1] == b] for b in range(self.n)}
        self.pts = {j: hull_points(v) for j, v in mesh_pts.items()}
        self.floor = floor
        self.tops = [j for j in range(1, self.n) if skel[j][1] == 0]
        self.limbs = []
        taken = set()
        w0 = M.world_matrices(skel, pose_of([[0] * 9] + idle_row)) if limbs else None
        for chain in limbs:
            sub = [b for b in self.subtree(chain[0]) if b not in taken]
            if not sub:
                continue
            taken |= set(sub)
            # the knee: the inner joint with the sharpest bend at idle (the IK's middle joint)
            def bend(k):
                a, b, c = (w0[chain[0]][1], w0[chain[k]][1], w0[chain[-1]][1])
                u, v = _unit([x - y for x, y in zip(a, b)]), _unit([x - y for x, y in zip(c, b)])
                return sum(x * y for x, y in zip(u, v))   # cos of the angle at the joint: larger = more bent
            knee = max(range(1, len(chain) - 1), key=bend) if len(chain) >= 3 else None
            vend = None
            if len(chain) == 2 and chain[1] in self.pts:
                # a two-bone leg (upper leg, then a lower leg with the paw on it): a knee IK whose foot is the paw's
                # lowest point at idle (swung about the hip, a hanging leg moved 50-80 units for a lift of 10: Tapirmon)
                r1, t1 = w0[chain[1]]
                vp = max(self.pts[chain[1]], key=lambda q: sum(r1[1][k] * q[k] for k in range(3)) + t1[1])
                pv_ = self.end_point(w0, chain, vp)
                l1_, l2_ = math.dist(w0[chain[0]][1], t1), math.dist(t1, pv_)
                drop = [x - y for x, y in zip(pv_, w0[chain[0]][1])]
                # only a leg that hangs (its paw well below its hip) with a real lower leg; a flipper lying flat
                # (Gomamon's) swings instead
                if l2_ >= 0.4 * l1_ and drop[1] > 0.7 * math.sqrt(drop[0] ** 2 + drop[2] ** 2):
                    vend, knee = vp, 1
            pa = w0[chain[0]][1]
            pc = self.end_point(w0, chain, vend)
            pole = [b - (x + y) / 2 for b, x, y in zip(w0[chain[knee]][1], pa, pc)] if knee else [0.0, 0.0, -1.0]
            # the knee folds no tighter than KNEE_MIN degrees (or 70 % of its idle angle): folded flat, the IK
            # solution swung the shin round between frames (Triceramon's run); what is left lifts the body
            fold = math.radians(KNEE_MIN)
            if knee:
                u = _unit([x - y for x, y in zip(pa, w0[chain[knee]][1])])
                v = _unit([x - y for x, y in zip(pc, w0[chain[knee]][1])])
                fold = min(fold, 0.7 * math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(u, v))))))
            # the knee's hinge: its idle fold axis in the frame of the knee bone's parent (the way it bends)
            hinge = None
            if knee:
                kb = chain[knee]
                u0 = [x - y for x, y in zip(pa, w0[kb][1])]
                v0 = [x - y for x, y in zip(pc, w0[kb][1])]
                n0 = _unit([u0[1] * v0[2] - u0[2] * v0[1], u0[2] * v0[0] - u0[0] * v0[2], u0[0] * v0[1] - u0[1] * v0[0]])
                rp = _orth(w0[skel[kb][1]][0])
                hinge = [sum(rp[k][i] * n0[k] for k in range(3)) for i in range(3)]
                dn0 = _unit([x - y for x, y in zip(pc, pa)])
                side_v = [n0[1] * dn0[2] - n0[2] * dn0[1], n0[2] * dn0[0] - n0[0] * dn0[2], n0[0] * dn0[1] - n0[1] * dn0[0]]
                side = 1.0 if sum(x * y for x, y in zip(side_v, pole)) >= 0 else -1.0
            self.limbs.append({"chain": chain, "parts": [b for b in sub if b in self.pts], "knee": knee,
                               "pole": pole, "fold": fold, "hinge": hinge, "side": side if knee else 1.0, "vend": vend})
        self.body = [j for j in self.pts if j not in taken]

    @staticmethod
    def end_point(w, chain, vend):
        """The limb's foot: its last joint, or for a two-bone leg the paw's point vend (in the last bone's frame)."""
        if vend is None:
            return list(w[chain[-1]][1])
        r, t = w[chain[-1]]
        return [sum(r[i][k] * vend[k] for k in range(3)) + t[i] for i in range(3)]

    def subtree(self, b):
        out, todo = [], [b]
        while todo:
            x = todo.pop()
            out.append(x)
            todo += self.kids[x]
        return out

    def world(self, row):
        return M.world_matrices(self.skel, pose_of([[0] * 9] + row))

    def gap(self, row_a, row_b):
        """The largest distance between the same mesh point in two frames."""
        wa, wb = self.world(row_a), self.world(row_b)
        best = 0.0
        for j, pts in self.pts.items():
            (ra, ta), (rb, tb) = wa[j], wb[j]
            for q in pts:
                pa_ = [ra[i][0] * q[0] + ra[i][1] * q[1] + ra[i][2] * q[2] + ta[i] for i in range(3)]
                pb_ = [rb[i][0] * q[0] + rb[i][1] * q[1] + rb[i][2] * q[2] + tb[i] for i in range(3)]
                best = max(best, math.dist(pa_, pb_))
        return best

    def low(self, row, parts=None, w=None, root=None):
        """The lowest point (largest y) of the parts in this frame, with the root's turn and height (root: (3x3, y))."""
        w = w or self.world(row)
        rr, ry = root if root else (None, 0.0)
        best = -1e9
        for j in (self.pts if parts is None else parts):
            r, t = w[j]
            if rr is None:
                ya, ty = r[1], t[1]
            else:   # world y: row 1 of the root's turn applied to the body point, plus the root's height
                ya = [sum(rr[1][k] * r[k][c] for k in range(3)) for c in range(3)]
                ty = sum(rr[1][k] * t[k] for k in range(3))
            for v in self.pts[j]:
                y = ya[0] * v[0] + ya[1] * v[1] + ya[2] * v[2] + ty
                if y > best:
                    best = y
        return best + ry

    def turn(self, row, w, j, d):
        """Bone j (and everything under it) turned by the world rotation d about its own origin."""
        q = _orth(w[self.skel[j][1]][0])
        new = _mul(_mul(_mul(_tr(q), d), q), M.rot_matrix(*row[j - 1][3:6]))
        row[j - 1][3:6] = _near_angles(A.decompose_f(new, (0, 0, 0))[3:6], row[j - 1][3:6])

    def limb_dir(self, row, limb):
        """The limb's bend direction in this frame, unnormalised (its length says how sure it is): the knee's side
        of the hip-foot line for a two-bone IK, or the hinge axis (horizontal, at right angles to where the limb's
        parts lie from its root) for a one- or two-bone limb."""
        w = self.world(row)
        chain, knee = limb["chain"], limb["knee"]
        pa = w[chain[0]][1]
        if knee is not None:
            pb, pc = w[chain[knee]][1], w[chain[-1]][1]
            return [x - (y + z) / 2 for x, y, z in zip(pb, pa, pc)]
        pts = [[r[i][0] * v[0] + r[i][1] * v[1] + r[i][2] * v[2] + t[i] for i in range(3)]
               for j in limb["parts"] for r, t in (w[j],) for v in self.pts[j]]
        c = [sum(p[i] for p in pts) / len(pts) - pa[i] for i in range(3)]
        rh = [c[0], 0.0, c[2]]
        return [rh[1] * _UP[2] - rh[2] * _UP[1], rh[2] * _UP[0] - rh[0] * _UP[2], rh[0] * _UP[1] - rh[1] * _UP[0]]

    def knee_axes(self, frames, limb, n, loop):
        """Per frame, the knee's fold axis in its parent bone's frame: the knee's own plane (hip-to-knee x
        knee-to-foot) where it is clearly bent, carried forward and backward through the frames where it is nearly
        straight (there the plane is noise and flipped Raidramon's hocks and Triceramon's shins between frames), its
        sign kept continuous; a leg straight throughout folds about its idle hinge."""
        chain, kb = limb["chain"], limb["chain"][limb["knee"]]
        own, wt = [], []
        for f in range(n):
            w = self.world(frames[f])
            pa, pb, pc = w[chain[0]][1], w[kb][1], self.end_point(w, chain, limb["vend"])
            u = [x - y for x, y in zip(pa, pb)]
            v = [x - y for x, y in zip(pc, pb)]
            cr = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
            sin0 = math.sqrt(sum(x * x for x in cr)) / max(1e-9, math.dist(pa, pb) * math.dist(pb, pc))
            rp = _orth(w[self.skel[kb][1]][0])
            nl = _unit([sum(rp[k][i] * cr[k] for k in range(3)) for i in range(3)])
            own.append(nl)
            wt.append(_smooth((sin0 - 0.15) / 0.35))
        start = max(range(n), key=lambda f: wt[f])
        if wt[start] <= 0:
            return [list(limb["hinge"])] * n

        def sweep(order):
            ref, out = list(own[start]), {}
            for f in order:
                nf = own[f] if sum(x * y for x, y in zip(own[f], ref)) >= 0 else [-x for x in own[f]]
                ref = _unit([wt[f] * x + (1 - wt[f]) * y for x, y in zip(nf, ref)])
                out[f] = ref
            return out
        if loop:   # around the cycle twice from the clearest frame (the second lap is kept)
            fwd = sweep([(start + i) % n for i in range(2 * n)])
            bwd = sweep([(start - i) % n for i in range(2 * n)])
        else:
            fwd = sweep(list(range(start, -1, -1)) + list(range(n)))
            bwd = sweep(list(range(start, n)) + list(range(n - 1, -1, -1)))
        out = []
        for f in range(n):
            a_, b_ = fwd[f], bwd[f]
            if sum(x * y for x, y in zip(a_, b_)) < 0:
                b_ = [-x for x in b_]
            out.append(_unit([x + y for x, y in zip(a_, b_)]))
        return out

    def lift_limb(self, row, limb, dy, root, bend, ref=None):
        """In place: the limb's lowest point raised by dy (DW1 units) in the world. bend: the (smoothed) limb_dir."""
        chain, knee = limb["chain"], limb["knee"]
        up = [0.0, -dy, 0.0]
        if root is not None:   # the lift in the body's frame (the root may be tipped)
            up = [sum(root[0][k][i] * up[k] for k in range(3)) for i in range(3)]
        w = self.world(row)
        if knee is not None:
            # the knee folds about `bend` (its fold axis in the knee's parent bone's frame, made coherent over time by
            # run) until hip and foot are as far apart as the target needs, then the hip swings the foot onto the
            # target (shortest arc); the foot keeps its world turn
            a, b, c = chain[0], chain[knee], chain[-1]
            keep = _orth(w[c][0])
            pa, pb, pc = w[a][1], w[b][1], self.end_point(w, chain, limb["vend"])
            l1, l2 = math.dist(pa, pb), math.dist(pb, pc)
            fold = math.sqrt(l1 * l1 + l2 * l2 - 2 * l1 * l2 * math.cos(limb["fold"]))
            pf = [x - y for x, y in zip(pc, pa)]

            def reach_ok(k):   # the foot raised by k of the lift: still out of the folded leg's reach, swing modest
                t = [x + k * u_ for x, u_ in zip(pf, up)]
                cs = sum(x * y for x, y in zip(_unit(pf), _unit(t)))
                return math.sqrt(sum(x * x for x in t)) >= fold * 1.02 and cs >= math.cos(math.radians(SWING_IK))
            kk = 1.0
            if not reach_ok(1.0):   # a lift the leg cannot make (short legs, a foot near the hip) is left to the body
                lo_k, hi_k = 0.0, 1.0
                for _ in range(12):
                    mid = (lo_k + hi_k) / 2
                    lo_k, hi_k = (mid, hi_k) if reach_ok(mid) else (lo_k, mid)
                kk = lo_k
            tgt = [x + kk * u_ for x, u_ in zip(pc, up)]
            want = max(min(math.dist(pa, tgt), (l1 + l2) * 0.999), fold, abs(l1 - l2) * 1.001 + 1e-6)
            u = [x - y for x, y in zip(pa, pb)]
            v = [x - y for x, y in zip(pc, pb)]
            rp = _orth(w[self.skel[b][1]][0])
            nrm = _unit([sum(rp[i][k] * bend[k] for k in range(3)) for i in range(3)])

            def apart(phi):   # hip-foot distance with the shin turned phi about the fold axis
                r = _axis_angle(nrm, phi)
                return math.dist(u, [sum(r[i][k] * v[k] for k in range(3)) for i in range(3)])
            # the turn about the axis that brings hip and foot `want` apart, searched both ways (5-degree steps, then
            # bisection): a negative turn folds the knee the way the axis says (through a straight leg if the knee
            # bends the other way now); that way is kept unless the other is more than FOLD_MARGIN degrees shorter
            # (a small lift on a knee bent the other way otherwise folded it right round: Kiwimon's hit, 140 degrees)
            d0 = apart(0.0)

            def solve(sgn):
                lo_p, prev = 0.0, d0
                best = (abs(d0 - want), 0.0)
                for step in range(1, 37):
                    phi = sgn * math.radians(5 * step)
                    cur = apart(phi)
                    best = min(best, (abs(cur - want), phi))
                    if (cur - want) * (prev - want) <= 0:
                        hi = phi
                        for _ in range(14):
                            mid = (lo_p + hi) / 2
                            if (apart(mid) - want) * (apart(lo_p) - want) <= 0:
                                hi = mid
                            else:
                                lo_p = mid
                        return hi, True
                    lo_p, prev = phi, cur
                return best[1], False
            def attempt(phi):   # the frame with the knee turned phi and the hip swung onto the target
                trial = [list(v_) for v_ in row]
                wt = w
                if abs(phi) > 1e-6:
                    self.turn(trial, wt, b, _axis_angle(nrm, phi))
                    wt = self.world(trial)
                pc2 = self.end_point(wt, chain, limb["vend"])
                self.turn(trial, wt, a, _rot_between([x - y for x, y in zip(pc2, pa)], [x - y for x, y in zip(tgt, pa)]))
                return trial
            if abs(want - d0) < 1e-6:
                cands = [attempt(0.0)]
            else:
                sols = [solve(-1.0), solve(1.0)]
                good = [ph for ph, ok in sols if ok] or [min(sols, key=lambda t_: abs(apart(t_[0]) - want))[0]]
                cands = [attempt(ph) for ph in good]
            # of the two ways to fold, the one whose hip and knee turns are nearest those of the frame before (as
            # corrected; the source's own where the lift starts): no knee or elbow flips sides between frames (a
            # knee position alone did not tell them apart on Floramon's short forearm)
            refr = ref if ref is not None else row

            def turn_gap(t_):
                g = 0.0
                for j in (a, b):
                    ra_, rb_ = M.rot_matrix(*t_[j - 1][3:6]), M.rot_matrix(*refr[j - 1][3:6])
                    tr_ = sum(ra_[i][k] * rb_[i][k] for i in range(3) for k in range(3))
                    g += math.acos(max(-1.0, min(1.0, (tr_ - 1) / 2)))
                return g
            row[:] = min(cands, key=turn_gap)
            w = self.world(row)
            if limb["vend"] is None:   # the foot keeps its world turn (a paw on the lower leg turns with it)
                self.turn(row, w, c, _mul(keep, _tr(_orth(w[c][0]))))
            return
        # one bone: the limb swings up about its root, on the (smoothed) hinge axis, where it lies well off the
        # vertical (a hanging part would swing far for a small lift: the body lifts it instead)
        if math.sqrt(sum(x * x for x in bend)) < 1e-6:
            return
        pts = [[r[i][0] * q[0] + r[i][1] * q[1] + r[i][2] * q[2] + t[i] for i in range(3)]
               for j in limb["parts"] for r, t in (w[j],) for q in self.pts[j]]
        cen = [sum(q[i] for q in pts) / len(pts) - w[chain[0]][1][i] for i in range(3)]
        if math.sqrt(cen[0] ** 2 + cen[2] ** 2) < 0.6 * abs(cen[1]):
            return
        k = _unit(bend)
        base = [list(v) for v in row]
        want = self.low(row, limb["parts"], w) - dy
        lo_a, hi_a = 0.0, math.radians(SWING_MAX)
        for _ in range(12):   # the smallest swing that gets the lowest point up by dy (bisection)
            mid = (lo_a + hi_a) / 2
            trial = [list(v) for v in base]
            self.turn(trial, w, chain[0], _axis_angle(k, mid))
            if self.low(trial, limb["parts"]) <= want:
                hi_a = mid
            else:
                lo_a = mid
        self.turn(row, w, chain[0], _axis_angle(k, hi_a))

    def run(self, frames, loop, roots=None, clear=FLOOR_CLEAR, pin_start=True, pin_end=True, smooth=(2, 2)):
        """In place. roots: per frame (the root's turn 3x3, its height) or None. A loop's frames are treated as a
        cycle (a closed loop's last frame is put back to its first). smooth: smooth_need's (reach, blur)."""
        n_all = len(frames)
        closed = loop and n_all > 2 and max(abs(x - y) for b0, b1 in zip(frames[0], frames[-1])
                                            for x, y in zip(b0, b1)) < 1.0
        n = n_all - 1 if closed else n_all
        roots = roots or [None] * n_all
        lim = self.floor + clear

        def need_of(parts):
            raw = [max(0.0, self.low(frames[f], parts, root=roots[f]) - lim) for f in range(n)]
            sm = smooth_need(raw, loop, *smooth)
            if loop and pin_start and raw[0] <= 0:   # a loop that starts on the home pose keeps its first frame
                for d_ in range(min(3, n)):
                    for g in {d_, (n - d_) % n}:
                        sm[g] = raw[g] + (sm[g] - raw[g]) * _smooth(d_ / 3)
            if not loop:   # a first / last frame on the floor stays as it was (the idle the game switches from / to)
                k = 3
                for f in range(min(k, n)):
                    if pin_start and raw[0] <= 0:
                        sm[f] = raw[f] + (sm[f] - raw[f]) * _smooth(f / k)
                    if pin_end and raw[n - 1] <= 0:
                        g = n - 1 - f
                        sm[g] = raw[g] + (sm[g] - raw[g]) * _smooth(f / k)
            return sm

        def lift_body(need):
            for f in range(n):
                if need[f] > 1e-3:
                    s = roots[f][0][1][1] if roots[f] else 1.0
                    for j in self.tops:
                        frames[f][j - 1][7] -= need[f] / max(0.3, s)

        moved = False
        need = need_of(self.body)
        if max(need, default=0) > 1e-3:
            lift_body(need)
            moved = True
        for limb in self.limbs:
            need = need_of(limb["parts"])
            if max(need, default=0) <= 0.05:
                continue
            # the bend side / hinge axis per frame, summed over +-3 frames (each weighted by its own length) with a
            # little of the idle's: a nearly straight leg's knee side, or a hanging limb's axis, no longer flips
            raw = [self.limb_dir(frames[f], limb) for f in range(n)]
            base = limb["pole"] if limb["knee"] is not None else [0.0, 0.0, 0.0]
            idx = (lambda i: i % n) if loop else (lambda i: min(n - 1, max(0, i)))
            bends = [[sum(raw[idx(f + k)][i] for k in range(-3, 4)) / 7 + 0.05 * base[i] for i in range(3)]
                     for f in range(n)]
            if limb["knee"] is not None:
                bends = self.knee_axes(frames, limb, n, loop)
            # frames in order (a loop from its least lifted frame, once round), each knee placed near the one before
            order = list(range(n)) if not loop else [(min(range(n), key=lambda g: need[g]) + i) % n for i in range(n)]
            kb_ = limb["chain"][limb["knee"]] if limb["knee"] is not None else None
            ref = None   # the frame before, as corrected (None where it was not lifted)
            for f in order:
                if need[f] > 0.05:
                    self.lift_limb(frames[f], limb, need[f], roots[f], bends[f], ref)
                    moved = True
                    ref = [list(v_) for v_ in frames[f]]
                else:
                    ref = None
        need = need_of(None)
        if max(need, default=0) > 1e-3:
            lift_body(need)
            moved = True
        if moved:
            A.unwrap_euler(frames)
            if closed:
                frames[-1] = [list(b) for b in frames[0]]
        return moved


def _near_angles(rot, prev):
    """Euler angles (DW1 units) as the solution and whole turns nearest prev (R = Rx Ry Rz has two solutions)."""
    half = A.TURN / 2
    best = None
    for cand in (list(rot), [rot[0] + half, half - rot[1], rot[2] + half]):
        un = [v - round((v - p) / A.TURN) * A.TURN for v, p in zip(cand, prev)]
        d = sum(abs(v - p) for v, p in zip(un, prev))
        if best is None or d < best[0]:
            best = (d, un)
    return best[1]


def template_height(tmmd, tskel, tbones):
    """Top of the template's bind pose above the ground (DW1 y is down)."""
    w = M.world_matrices(tskel, M.bind_pose(tmmd.anim.anims[tmmd.anim.table[0]], tbones))
    top = 0
    for (obj, _), (r, t) in zip(tskel, w):
        if obj >= 0:
            o = tmmd.tmd.objects[obj]
            for i in range(o["nv"]):
                v = struct.unpack_from("<3h", tmmd.tmd.vpool, (o["v_index"] + i) * 8)
                top = max(top, -(sum(r[1][k] * v[k] for k in range(3)) + t[1]))
    return top


def main():
    a = sys.argv[1:]
    size = float(opt_take(a, "--size", 1.0))   # extra size factor (1.1 = 10 % bigger than DW2's proportions)
    glb_name, glb_tris, glb_bones = opt_take(a, "--name"), opt_take(a, "--tris"), opt_take(a, "--bones")
    glb_floor, glb_eye_rim, glb_eye_push = opt_take(a, "--part-floor"), opt_take(a, "--eye-rim"), opt_take(a, "--eye-push")
    glb_foot_ik = "--foot-ik" in a
    if glb_foot_ik:
        a.remove("--foot-ik")
    # --tech-clips TECH=CLIP[/spin=N][/roll=N][/flip=N][/during=A-B][/level=1][/strike=K],...: per tech id, (clip id,
    # body motion for spin_track, strike frame)
    tech_clip_spec = {}
    for item in (opt_take(a, "--tech-clips") or "").split(","):
        if item:
            t_s, c_s = item.split("=", 1)
            c_s, *mods = c_s.split("/")
            kv = dict(m.split("=", 1) for m in mods)
            known = {"spin", "roll", "flip", "during", "level", "strike"}
            if set(kv) - known:
                sys.exit(f"--tech-clips {item}: unknown option {sorted(set(kv) - known)}")
            motion = {k: float(kv[k]) for k in ("spin", "roll", "flip") if k in kv}
            if "during" in kv:
                motion["during"] = tuple(int(x) for x in kv["during"].split("-"))
            if kv.get("level") == "1":
                motion["level"] = True
            tech_clip_spec[int(t_s, 0)] = (int(c_s, 0), motion, int(kv["strike"]) if "strike" in kv else None)
    held = []   # --held-pose SLOT=FILE, repeatable
    while "--held-pose" in a:
        slot_s, pose_file = opt_take(a, "--held-pose").split("=", 1)
        held.append((int(slot_s, 0), Path(pose_file)))
    baked = []   # --anim-frames SLOT=FILE, repeatable
    while "--anim-frames" in a:
        slot_s, frames_file = opt_take(a, "--anim-frames").split("=", 1)
        baked.append((int(slot_s, 0), Path(frames_file)))
    if len({s for s, _ in held + baked}) != len(held + baked):
        sys.exit("--held-pose / --anim-frames: one slot twice")
    slot_frames = {}   # --slot-frames SLOT=FILE, repeatable: a baked animation in place of a template slot's
    while "--slot-frames" in a:
        slot_s, frames_file = opt_take(a, "--slot-frames").split("=", 1)
        slot_frames[int(slot_s, 0)] = Path(frames_file)
    slot_same = {}   # --slot-same SLOT=SRC, repeatable: SLOT plays the animation built for the earlier slot SRC
    while "--slot-same" in a:
        slot_s, src_s = opt_take(a, "--slot-same").split("=", 1)
        slot_same[int(slot_s, 0)] = int(src_s, 0)
    if any(src >= slot for slot, src in slot_same.items()):
        sys.exit("--slot-same SLOT=SRC: SRC must come before SLOT")
    global MAX_MMD, PARTNER_BONES   # --max-mmd N, --max-bones N: a bigger model budget or skeleton, native port only
    max_mmd = opt_take(a, "--max-mmd")
    max_bones = opt_take(a, "--max-bones")
    recolour = opt_take(a, "--recolour")
    mouth_cfg = json.loads(opt_take(a, "--mouth") or "null")   # species.json "mouth" (species_mouth.py)
    # --slot-tol 0x1c=3,...: that slot's encoder tolerance times N on top of the build's step (species.json "slot_tol":
    # room in the PS1 budget from a slot nobody would notice)
    slot_tol = {int(k, 0): float(v) for k, v in (x.split("=") for x in (opt_take(a, "--slot-tol") or "").split(",") if x)}
    techs_override = opt_take(a, "--techs")
    anchor_spec = [x.split("@") for x in (opt_take(a, "--anchor-bones") or "").split(",") if x]
    anchor_extra = {int(x[0], 0) for x in anchor_spec}
    anchor_on_root = {int(x[0], 0) for x in anchor_spec if x[1:] == ["root"]}
    if max_mmd:
        MAX_MMD = min(int(max_mmd, 0), NATIVE_MAX_MMD)
    if max_bones:
        PARTNER_BONES = min(int(max_bones, 0), NATIVE_PARTNER_BONES)
    if len(a) not in (8, 9):
        sys.exit(__doc__ or "usage: see header")
    glb = a[0].lower().endswith(".glb")
    if not glb:
        A.SCALE /= size
    xdir, disk, dw1, tmpl, stem, moveset_path, out = a[0], a[2], a[3], int(a[4], 0), a[5].upper(), a[6], Path(a[7])
    did = None if glb else int(a[1], 0)
    key = stem if glb else f"{did:#x}"   # the moveset's per-species entries ("slots_by_dw2" etc.): DW2 id or stem
    moveset = json.loads(Path(moveset_path).read_text())
    proposal_path = a[8] if len(a) > 8 else None
    proposal = json.loads(Path(proposal_path).read_text(encoding="utf-8")) if proposal_path else {"new": []}

    dw1_types = M.load_types(dw1)
    tstem, tbones, tskel_name = dw1_types[tmpl]
    tmmd = M.Mmd.parse(M.mmd_path(disk, tmpl, tstem).read_bytes())
    alltim = (Path(disk) / "CHDAT/ALLTIM.TIM").read_bytes()
    base_tim, _ = T.read_alltim_slot(alltim, tmpl)

    if glb:   # a skinned glTF: its joints cut down so the bones plus the tech anchors fit the partner limit
        import glb_skin as GS
        clips = {int(x.split("=")[0]): x.split("=")[1] for x in a[1].split(",")}
        n_pins = len({b for b in efe_bones(disk, tmpl) | anchor_extra if 0 < b < tbones})
        cap = PARTNER_BONES - 1 - n_pins
        GS.SMALL_PART_SHARE = float(glb_floor) if glb_floor else None
        GS.EYE_RIM = float(glb_eye_rim) if glb_eye_rim else None
        GS.EYE_PUSH = float(glb_eye_push) if glb_eye_push else GS.EYE_PUSH
        model = GS.Source(xdir, min(cap, int(glb_bones)) if glb_bones else cap,
                          template_height(tmmd, M.load_skeleton(dw1, tskel_name), tbones) * size,
                          tris=int(glb_tris) if glb_tris else None)
        row = (None, glb_name or model.name)
        files = None
    else:
        row = next(r for r in D.load_index(xdir) if r[0] == did)
        if glb_name:   # --name for a DW2 Digimon too: DW2 shortens some ("M?Garurumon", a glyph for "Metal")
            row = (row[0], glb_name) + tuple(row[2:])
        model = D.Model((Path(xdir) / f"{row[2]:03X}.bin").read_bytes())
        files = row[3]
    n_bones = model.n + 1
    if n_bones > PARTNER_BONES:
        sys.exit(f"{row[1]}: {n_bones} bones > partner limit {PARTNER_BONES}")
    par = model.parents()
    natural = [(-1, -1)] + [(i, 0 if p < 0 else p + 1) for i, p in enumerate(par)]

    # --- mesh + texture (same conversion as the Veedramon swap, identity bone order, no joint fixes)
    if glb:
        try:
            import tex_palettes as TP
            build = TP.build
        except ImportError:   # one median-cut palette until tex_palettes.py exists
            build = None
        tim, clut_rows = model.texture(base_tim, build)
    else:
        tim, clut_rows = S.build_texture(model, base_tim)
    if recolour:
        tim.clut = recolour_clut(tim.clut, recolour)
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
    grounding = {}   # the final skeleton, once known: glTF clips are then grounded (ground_fix)

    def track(anim_id):
        if glb and anim_id not in tracks:   # the clip mapped to this DW2 id (none: the idle clip, as for DW2)
            # "name@a-b": frames a..b (30 fps, both included) of the clip; the whole clip is converted, then cut
            name, _, seg = clips[anim_id].partition("@") if anim_id in clips else (None, "", "")
            cut_seg = slice(int(seg.split("-")[0]), int(seg.split("-")[1]) + 1) if seg else slice(None)
            ci = model.clip_index(name) if name else None
            src_rows = None if ci is None else model.track(ci)
            # with --tech-clips, a scale pop takes a clean neighbouring frame (depop); else every frame is its own
            remap = (depop(src_rows, model.parents()) if tech_clip_spec else list(range(len(src_rows)))) if src_rows else []
            rows = None if ci is None else [[list(src_rows[remap[f]][order[k] - 1]) for k in range(1, n_bones)]
                                            for f in range(len(src_rows))]
            n_full = len(rows) if rows else 0
            rows = rows[cut_seg] if rows else rows
            if rows and "skel" in grounding:
                # --foot-ik: the feet where the glTF puts them, then the ground. Not in the clip that walks: the glTF's
                # run plants its feet for DW2's pace, and pinned to it Infermon's slid more (12 units a frame, against
                # 2-10 with its own cycle fitted to the template's root motion, cycles_by_dw2)
                walks = {src for s_, src in moveset.get("slots_by_dw2", {}).get(key, {}).items()
                         if s_ in moveset.get("hop_slots", [])}
                if grounding.get("chains") and anim_id not in walks:
                    tg = model.joint_positions(ci, [order[leaf] - 1 for _, leaf in grounding["chains"]], n_full)
                    tg = [tg[remap[f]] for f in range(n_full)][cut_seg]
                    foot_ik(rows, tg, grounding["skel"], grounding["chains"])
                gr = model.ground(ci, n_full)
                ground_fix(rows, [gr[remap[f]] for f in range(n_full)][cut_seg], grounding["skel"], model.bones)
            tracks[anim_id] = None if ci is None else (rows, anim_id == 0)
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

    pins = {b for b in efe_bones(disk, tmpl) | anchor_extra if b < tbones}  # ids >= boneCount are scan noise (the engine
    # clamps them to 0); anchor_extra: --anchor-bones
    tskel = M.load_skeleton(dw1, tskel_name)
    tj = [t for _, t in M.world_matrices(tskel, M.bind_pose(tmmd.anim.anims[tmmd.anim.table[0]], tbones))]
    order = match_bones(tj, joints(natural, track(0)[0][0]), pins)
    tracks.clear()
    where = {nat: k for k, nat in enumerate(order)}
    skel = [(-1, -1)] + [(natural[order[k]][0], where[natural[order[k]][1]]) for k in range(1, n_bones)]
    if glb and glb_foot_ik:
        grounding["chains"] = foot_chains(skel, track(0)[0][0])
        tracks.clear()   # the idle again, now with its feet and ground fixed
    grounding["skel"] = skel

    # --- retargeting inputs (walk cycles: DW2 battle files have none, so the template's are mapped onto the new rig)
    t_idle_w = M.world_matrices(tskel, M.bind_pose(tmmd.anim.anims[tmmd.anim.table[0]], tbones))
    idle_vals = [[0] * 9] + track(0)[0][0]
    n_idle_pose = pose_of(idle_vals)
    n_idle_w = M.world_matrices(skel, n_idle_pose)
    n_idle_local = [None] + [(M.world_matrices([(-1, -1)], [n_idle_pose[j]])[0][0], n_idle_pose[j][1]) for j in range(1, n_bones)]
    mapping, ratio, hub, limb_pairs = map_to_template([t for _, t in t_idle_w], [t for _, t in n_idle_w], tskel, skel)
    scold_mapping = map_complex_to_template([t for _, t in t_idle_w], [t for _, t in n_idle_w], tskel, skel)
    feet = ([n[-1] for n, _ in limb_pairs["legs"]], sorted({t[-1] for _, t in limb_pairs["legs"]}))

    # --- tech-effect anchors. An EFE entry places an effect at {template bone k, offset}, with the offset in that
    # bone's own frame (BTL_checkTechCompatibility + calculateBoneMatrix). DW2 bones are oriented differently, so on
    # the matched real bone the offset pointed elsewhere (Flamedramon's Spit Fire spawned above its head). Each pinned
    # id k becomes an invisible bone that is a child of the matched real bone (which moves to the end), oriented like
    # template bone k at idle; its pose never changes, so it costs only its header words per animation.
    def unit_cols(r):
        return [[r[i][c] / (sum(r[q][c] ** 2 for q in range(3)) ** 0.5 or 1) for c in range(3)] for i in range(3)]

    anchor_ids = sorted(k for k in pins if k != 0)
    n_real = n_bones
    final_of = list(range(n_real))   # real bone index -> final bone index
    for j, k in enumerate(anchor_ids):
        final_of[k] = n_real + j
    anchors = [(k, final_of[k], A.decompose_f(_mul(_inv(unit_cols(n_idle_w[k][0])), unit_cols(t_idle_w[k][0])), (0, 0, 0)))
               if k not in anchor_on_root else
               (k, 0, A.decompose_f(unit_cols(t_idle_w[k][0]), tuple(n_idle_w[k][1])))   # --anchor-bones K@root
               for k in anchor_ids]
    n_final = n_real + len(anchors)
    if n_final > PARTNER_BONES:
        sys.exit(f"{row[1]}: {n_final} bones with tech anchors > partner limit {PARTNER_BONES}")
    final_skel = [None] * n_final
    final_skel[0] = skel[0]
    for i in range(1, n_real):
        o, p = skel[i]
        final_skel[final_of[i]] = (o, final_of[p])
    for k, parent, _ in anchors:
        final_skel[k] = (-1, parent)

    def finalize(frames):
        """Per-frame bone lists (real bones 1..n-1) -> final order with the constant anchor bones inserted."""
        out = []
        for fr in frames:
            row2 = [None] * (n_final - 1)
            for i in range(1, n_real):
                row2[final_of[i] - 1] = fr[i - 1]
            for k, _, entry in anchors:
                row2[k - 1] = list(entry)
            out.append(row2)
        return out

    # tech slots: new slot first_tech+i plays the template's tech at list position pos ("last" = its finisher);
    # the patcher writes DIGIMON_DATA.moves = [template moves[pos] ...], so the slot <-> tech pairing matches
    first_tech = int(moveset["tech_first_slot"], 0)
    mouth = MO.resolve(mouth_cfg, final_skel, first_tech) if mouth_cfg else None
    tmpl_tech_slots = [s for s in range(first_tech, len(tmmd.anim.table)) if tmmd.anim.table[s] is not None]
    special, tmoves = template_techs(dw1, tmpl)
    if len(tmoves) != len(tmpl_tech_slots):
        sys.exit(f"template has {len(tmoves)} techs but {len(tmpl_tech_slots)} tech anim slots")
    # G4: a proposal entry for this species gives the full tech list; each tech gets its own slot, timed like the
    # template's animation for that tech, with DW2's skill casts cycled (finisher = DW2 anim 80)
    entry = next((n for n in proposal["new"] if n["name"].lower() == row[1].lower()), None)
    # --techs without a proposal entry: an opponent-only Digimon (the Mega Cup's MetalGarurumon, Seraphimon,
    # Magnadramon: not in the proposal, whose every entry goes on the evolution chart) with its own list
    if entry or techs_override:
        techs = [int(t, 16) for t in (techs_override.split(",") if techs_override else entry["techs"])]
        new_techs = load_new_techs(proposal_path)
        move_data = load_move_data(dw1)
        move_data += [{"power": 0, "special": 0}] * (max(new_techs, default=0) + 1 - len(move_data))
        for tid, t in new_techs.items():      # dw12 techs (ids 122+): stats from new_techs.json
            move_data[tid] = {"power": t["stats"]["power"], "special": SPECIALTIES.index(t["stats"]["special"])}
        tech_pos = tech_timing_sources(techs, tmoves, move_data)
        tech_dw2 = [80 if i == len(techs) - 1 else (50, 60, 70)[i % 3] for i in range(len(techs))]
        for i, t in enumerate(techs):          # a DW2 skill brought over plays its own DW2 cast animation
            if t in new_techs:
                tech_dw2[i] = 50 + 10 * new_techs[t]["dw2_cast"]
                # timed like another tech with the same cast animation: the two slots encode identically and are
                # stored once (the model buffer is tight); the effect script times the hit itself
                twin = next((j for j, u in enumerate(techs) if u not in new_techs and tech_dw2[j] == tech_dw2[i]
                             and j != len(techs) - 1), None)
                if twin is not None:
                    tech_pos[i] = tech_pos[twin]
        # "tech_positions_by_dw2": {species: {tech index: template position}}: a timing source pinned (WarGreymon's
        # Terra Force slots kept Power Crane's and Giga Destroyer's sound cues and timing when spliced in; a rebuild
        # would have twinned them to his first tech's)
        for i_s, p in moveset.get("tech_positions_by_dw2", {}).get(key, {}).items():
            tech_pos[int(i_s)] = int(p)
    else:
        tech_pos = resolve_tech_positions(moveset["techs"], special, tmoves)
        techs = [tmoves[p] for p in tech_pos]
        tech_dw2 = [t["dw2"] for t in moveset["techs"]]
    tech_strike = {}   # glTF species: tech index -> (frames, strike frame index) of the template animation it uses
    if glb:
        # A tech's damage comes from its effect script, which starts with the animation, on a frame of its own
        # (work/species/tech_hits.json: measured in game, the same for every Digimon within a frame or two). A glTF
        # has a few attack clips for many techs: each is warped so its strike (its fastest moment) lands on the
        # template animation's fastest moment before that hit (build_anims; without a measured hit, before the last
        # 15 %, where animations snap back to idle). Techs whose strikes are within TIMING_SLACK frames share one
        # timing (the first one's length) and one clip, so they encode identically and are stored once (as G6's
        # twins). (Before, techs on one clip shared the first one's timing: Infermon struck up to 0.6 s after the
        # damage; user playtest.)
        import anim_strike
        hits_path = Path(proposal_path).with_name("tech_hits.json") if proposal_path else None
        hits = {int(k, 16): v for k, v in json.loads(hits_path.read_text(encoding="utf-8")).items()
                if not k.startswith("_")} if hits_path and hits_path.exists() else {}
        prof = {p: anim_strike.profile(tmmd, tskel, tbones, first_tech + p) for p in set(tech_pos)}
        clip_strikes = {}

        def clip_strike(c):   # (source frames, strike frame) of a clip as the DW1 bones move
            if c not in clip_strikes:
                trk_c = track(c)[0]
                js = [[t for _, t in M.world_matrices(skel, pose_of([[0] * 9] + fr))] for fr in trk_c]
                sp = [0.0] + [sum(sum((a - b) ** 2 for a, b in zip(p1, p0)) ** 0.5 for p1, p0 in zip(js[f], js[f - 1]))
                              for f in range(1, len(js))]
                clip_strikes[c] = (len(trk_c), max(range(len(sp)), key=sp.__getitem__))
            return clip_strikes[c]

        def clip_fit(c, n_t, s_t):   # how far a clip's natural timing (1.5 source frames per DW1 frame) is from it
            n_in, k = clip_strike(c)
            pre = math.log(max(k / GLB_RATE, 0.5) / max(s_t, 0.5))
            post = math.log(max((n_in - 1 - k) / GLB_RATE, 0.5) / max(n_t - 1 - s_t, 0.5))
            return abs(pre) + 0.5 * abs(post)
        for i, t in enumerate(techs):
            v = prof[tech_pos[i]]
            upto = min(len(v), hits[t]) if t in hits else max(1, int(len(v) * 0.85))
            tech_strike[i] = (len(v), int(v[:upto].argmax()))
        groups = []   # [leader index, leader position, clip, body motion (None: picked by timing), strike override]
        clips_cycle = [c for c in (50, 60, 70) if c in clips] or [80]
        lead_of, spin_of, strike_of = {}, {}, {}
        for t, (c, _, _) in tech_clip_spec.items():
            if c not in clips:
                sys.exit(f"--tech-clips: tech {t:#x} plays clip id {c}, which the clip map does not have")
        for i in range(len(techs) - 1):   # the finisher keeps its own clip and timing
            if techs[i] in tech_clip_spec:
                # a chosen clip (--tech-clips): the tech keeps its own template animation's length and strike. Picked
                # by timing alone, 7 of Infermon's 10 techs shared one animation (one clip at one length; user
                # playtest: "the same fighting emote no matter what move"); identical results are still stored once
                g = [i, tech_pos[i], *tech_clip_spec[techs[i]]]
            else:
                g = next((g for g in groups if g[3] is None and abs(tech_strike[g[0]][1] - tech_strike[i][1]) <= TIMING_SLACK),
                         None)
                if g is None:   # the attack clip whose own wind-up and follow-through fit this timing best
                    n_t, s_t = tech_strike[i]
                    g = [i, tech_pos[i], min(clips_cycle, key=lambda c: clip_fit(c, n_t, s_t)), None, None]
                    groups.append(g)
            lead_of[i] = g[0]
            tech_pos[i], tech_dw2[i], spin_of[i], strike_of[i] = g[1], g[2], g[3] or {}, g[4]
        fin = len(techs) - 1
        lead_of[fin] = fin
        tech_dw2[fin], spin_of[fin], strike_of[fin] = tech_clip_spec.get(techs[fin], (tech_dw2[fin], {}, None))
    retarget_complex_slots = {int(slot, 0) for slot in moveset.get("retarget_complex_slots", [])}
    retarget_complex_loop_slots = {int(slot, 0) for slot in moveset.get("retarget_complex_loop_slots", [])}
    retarget_special_slots = {int(slot, 0) for slot in moveset.get("retarget_special_slots", [])}
    def slot_sources(template):
        sources = {int(target, 0): int(source, 0)
                   for target, source in moveset.get("template_slot_sources_by_template", {}).get(str(template), {}).items()}
        sources.update({int(target, 0): int(source, 0)
                        for target, source in moveset.get("template_slot_sources_by_dw2", {}).get(key, {}).items()})
        return sources

    def tmpl_verts(t_mmd, t_skel):
        return [t_mmd.tmd.objects[o]["nv"] if o >= 0 else 0 for o, _ in t_skel]

    new_verts = [len(model.bones[o]["verts"]) if o >= 0 else 0 for o, _ in skel]

    def centroid_new(j):
        vs = model.bones[skel[j][0]]["verts"]
        return [sum(v[k] for v in vs) / len(vs) / A.SCALE for k in range(3)]

    def centroid_tmpl(t_mmd, t_skel, j):
        o = t_mmd.tmd.objects[t_skel[j][0]]
        vs = [struct.unpack_from("<3h", t_mmd.tmd.vpool, (o["v_index"] + i) * 8) for i in range(o["nv"])]
        return [sum(v[k] for v in vs) / len(vs) for k in range(3)]

    n_head = head_bone(skel, [t for _, t in n_idle_w], new_verts)
    n_head_c = centroid_new(n_head) if n_head else None
    n_torso = torso_bone(new_verts, n_head)
    anim_contexts = {
        tmpl: {"mmd": tmmd, "bones": tbones, "skeleton": tskel, "idle_w": t_idle_w,
               "mapping": mapping, "special_mapping": scold_mapping, "ratio": ratio,
               "rigid_mapping": rigid_body_mapping(mapping, tskel, skel),
               "head": head_bone(tskel, [t for _, t in t_idle_w], tmpl_verts(tmmd, tskel)),
               "structural_mapping": structural_mapping([t for _, t in t_idle_w], [t for _, t in n_idle_w], tskel, skel,
                                                        tmpl_verts(tmmd, tskel), new_verts),
               "neck_mapping": structural_mapping([t for _, t in t_idle_w], [t for _, t in n_idle_w], tskel, skel,
                                                  tmpl_verts(tmmd, tskel), new_verts, neck=True),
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
                "rigid_mapping": rigid_body_mapping(template_mapping, template_skeleton, skel),
                "head": head_bone(template_skeleton, [t for _, t in idle_world], tmpl_verts(mmd, template_skeleton)),
                "structural_mapping": structural_mapping([t for _, t in idle_world], [t for _, t in n_idle_w],
                                                         template_skeleton, skel, tmpl_verts(mmd, template_skeleton),
                                                         new_verts),
                "neck_mapping": structural_mapping([t for _, t in idle_world], [t for _, t in n_idle_w],
                                                   template_skeleton, skel, tmpl_verts(mmd, template_skeleton),
                                                   new_verts, neck=True),
                "hub": template_hub, "feet": template_feet, "slot_sources": slot_sources(template),
            }
        return anim_contexts[template]

    slot_donors = {int(slot, 0): (int(template, 0) if isinstance(template, str) else int(template))
                   for slot, template in moveset.get("template_slot_donors_by_dw2", {}).get(key, {}).items()}
    base_tol = dict(A.TOL)

    retarget_cache, mapping_choice = {}, {}

    def target_travel(frames):
        step = max(1, len(frames) // 10)
        ws = [M.world_matrices(skel, pose_of([[0] * 9] + fr)) for fr in frames[::step]]
        return travel(ws), (head_travel(ws, n_head, n_head_c, n_torso) if n_head else None)

    def template_travel(ctx, blob, ticks):
        sim = A.play(blob, ctx["bones"], ticks=ticks, keep_root=True)
        step = max(1, len(sim) // 10)
        ws = [M.world_matrices(ctx["skeleton"], pose_of(v)) for v in sim[::step]]
        hd = ctx["head"]
        if hd is None:
            return travel(ws), None
        if "head_c" not in ctx:
            ctx["head_c"] = centroid_tmpl(ctx["mmd"], ctx["skeleton"], hd)
            ctx["torso"] = torso_bone(tmpl_verts(ctx["mmd"], ctx["skeleton"]), hd)
        return travel(ws), head_travel(ws, hd, ctx["head_c"], ctx["torso"])

    def lie_down(dw2_anim, ctx, source_blob, fc, idle_frames):
        """A "lie:N" slot (sleep, 0x09): the idle until the template starts lying down, an eased move into DW2 anim N's
        last pose (100: a knockdown that ends lying) while the template goes down, then held. The whole knockdown
        squeezed into the template's sleep fell flat on the first frame and sat up again midway (user: "sleep
        animations on new digimon are sometimes weird", 2026-11-01). The window: where the template body's mean joint
        height passes 10 % and 90 % of its drop; a template that hardly lies down (Betamon, Megadramon) gives 35-70 %."""
        sim = A.play(source_blob, ctx["bones"], ticks=fc, keep_root=False)
        worlds = [M.world_matrices(ctx["skeleton"], pose_of([[0] * 9] + fr)) for fr in sim]
        hs = [sum(-p[1] for _, p in w[1:]) / (len(w) - 1) for w in worlds]
        top = max(-p[1] for _, p in worlds[0]) or 1
        drop = hs[0] - min(hs)
        if drop > 0.05 * top:
            t0 = next(i for i, h in enumerate(hs) if hs[0] - h > 0.1 * drop)
            t1 = next(i for i, h in enumerate(hs) if hs[0] - h >= 0.9 * drop)
        else:
            t0, t1 = round(0.35 * fc), round(0.7 * fc)
        t1 = min(max(t1, t0 + 8), fc - 6)
        t0 = max(0, min(t0, t1 - 4))
        pose = track(dw2_anim)[0][-1]
        out, prev = [], None
        for f in range(fc):
            base = idle_frames[min(f, t0) % len(idle_frames)]
            x = min(1.0, max(0.0, (f - t0) / (t1 - t0)))
            w = x * x * (3 - 2 * x)
            prev = prev or [b0[3:6] for b0 in base]
            row2 = []
            for j, (b0, p) in enumerate(zip(base, pose)):
                # each bone turns along its shortest rotation (quaternion slerp): the three angles eased one by one
                # spun Gazimon, Crabmon and Magnadramon through upside-down poses on the way down
                rot = _slerp_angles(b0[3:6], p[3:6], w, prev[j]) if w > 0 else list(b0[3:6])
                prev[j] = rot
                row2.append([a0 + (a1 - a0) * w for a0, a1 in zip(b0[:3], p[:3])] + rot
                            + [a0 + (a1 - a0) * w for a0, a1 in zip(b0[6:9], p[6:9])])
            out.append(row2)
        lie_windows[f"{dw2_anim}"] = [t0, t1, fc]
        return out

    lie_windows = {}

    # --- round-1 animation fixes (2026-11-16), DW2 species only (moveset "slots_dw2", "ease_dw2", "tech_ease_dw2",
    # "complex_loop_back_dw2"; the glTF species keep their path)
    mesh_pts = {j: [[c / A.SCALE for c in v] for v in model.bones[o]["verts"]] for j, (o, _) in enumerate(skel)
                if o >= 0 and model.bones[o]["verts"]}

    def lowest(frame):
        """Lowest point (largest y: DW1 y is down) of the mesh in a pose (real bones 1..n-1), root left out."""
        w = M.world_matrices(skel, pose_of([[0] * 9] + frame))
        return max(max(r[1][0] * v[0] + r[1][1] * v[1] + r[1][2] * v[2] for v in mesh_pts[j]) + w[j][1][1]
                   for j, (r, _) in ((j, w[j]) for j in mesh_pts))

    def ground_clamp(frames, floor, pin=False):
        """In place: a frame whose mesh reaches under `floor` (y down) is lifted (its root-level bones) to rest on it:
        a body lying on the ground, not half in it. pin (a get-up, "rise:N"): its first frame is the faint's last pose
        and its last the battle stance, both already on the floor, so each keeps its own need (none) and the smoothed
        lift eases in / out over PIN_TICKS (it spilled from the rising ticks onto the first frame: the get-ups
        started 14-78 units above the faint's end and floated down, and ended up to 7 above the stance)."""
        need = [max(0.0, lowest(fr) - floor) for fr in frames]
        # a smooth lift (each frame's need widened over 2 frames each side, then averaged): one rest height, few keys
        wide = [max(need[max(0, f - 2):f + 3]) for f in range(len(need))]
        lift = [sum(wide[max(0, f - 2):f + 3]) / len(wide[max(0, f - 2):f + 3]) for f in range(len(wide))]
        if pin:   # the lift is never under the need, so the eased frames stay on (not in) the floor
            for f in range(min(PIN_TICKS, len(lift))):
                for g in {f, len(lift) - 1 - f}:
                    lift[g] = need[g] + (lift[g] - need[g]) * _smooth(f / PIN_TICKS)
        for fr, dy in zip(frames, lift):
            if dy > 0:
                for j in range(1, n_bones):
                    if skel[j][1] == 0:
                        fr[j - 1][7] -= dy

    def drop_window(ctx, source_blob, fc):
        """(t0, t1): the ticks where the template slot's body comes down (its mean joint height passing 10 % and 90 %
        of its drop), as lie_down measures it."""
        sim = A.play(source_blob, ctx["bones"], ticks=fc, keep_root=False)
        worlds = [M.world_matrices(ctx["skeleton"], pose_of([[0] * 9] + fr)) for fr in sim]
        hs = [sum(-p[1] for _, p in w[1:]) / (len(w) - 1) for w in worlds]
        top = max(-p[1] for _, p in worlds[0]) or 1
        drop = hs[0] - min(hs)
        if drop > 0.05 * top:
            t0 = next(i for i, h in enumerate(hs) if hs[0] - h > 0.1 * drop)
            t1 = next(i for i, h in enumerate(hs) if hs[0] - h >= 0.9 * drop)
        else:
            t0, t1 = round(0.35 * fc), round(0.7 * fc)
        t1 = min(max(t1, t0 + 8), fc - 4)
        t0 = max(0, min(t0, t1 - 4))
        return t0, t1

    def fall_down(dw2_anim, ctx, source_blob, fc, home_frames):
        """A "fall:N" slot (the faint, 0x2B): the battle stance until the template's body starts coming down, then
        DW2 anim N (22: knocked to the ground, which ends lying) over the template's drop, eased in from the stance,
        then its last pose held. DW2 anim 100 (lying, as before) started on the ground: a snap from the stance."""
        t0, t1 = drop_window(ctx, source_blob, fc)
        src_frames = track(dw2_anim)[0]
        # at least DW2's own pace where the template's length allows (a fast drop flung wings and limbs a pose a tick)
        n_w = max(t1 - t0 + 1, min(round(len(src_frames) / DW2_RATE), fc - t0 - 2))
        clip = A.resample(src_frames, n_w, False)
        clip = [[list(b) for b in fr] for fr in clip]
        ease_from(clip, home_frames[t0 % len(home_frames)], max(2, round(0.45 * n_w)))
        out = [[list(b) for b in home_frames[f % len(home_frames)]] for f in range(t0)] + clip
        out += [[list(b) for b in clip[-1]] for _ in range(fc - len(out))]
        A.unwrap_euler(out)
        lie_windows[f"fall:{dw2_anim}"] = [t0, t0 + n_w - 1, fc]
        return out

    def rise_up(dw2_anim, fc, start_pose, home):
        """A "rise:N" slot (get up / revive, 0x2C): DW2 anim N (90: getting back up, from lying to standing) over the
        template's length, starting from the faint's last pose and ending exactly in the battle stance (the death
        scene holds its first frame; a beaten enemy runs off after it). Was the victory cheer (DW2 10). At least DW2's
        own pace (the template's get-up is often shorter: WarGreymon's 45 DW2 frames in 21 jumped a pose a tick)."""
        src_frames = track(dw2_anim)[0]
        fc = max(fc, round(len(src_frames) / DW2_RATE))
        out = [[list(b) for b in fr] for fr in A.resample(src_frames, fc, False)]
        if start_pose is not None:
            ease_from(out, start_pose, max(2, min(6, fc // 5)))
        ease_to(out, home, fc - 1 - max(3, min(8, fc // 4)))
        return out

    def rise_crouch(fc, start_pose, home, idle_row):
        """A "rise:crouch" get-up (0x2C): from the faint's last pose the body swings up (each bone along its shortest
        turn: from lying on the back, a sit-up) into a crouch (the battle stance lowered by a third of its hip height and
        tipped forward 20 degrees, the legs folded onto the floor by the floor pass), held a moment, then straightens
        into the battle stance, which the last frame is. Flamedramon's DW2 get-up (90) is a kip-up, a leap with a flip
        (the user dislikes backflips)."""
        fp = floor_pass_of(idle_row)
        crouch = [list(b) for b in home]
        w0 = fp.world(crouch)
        hip = -min(w0[j][1][1] for j in fp.tops)
        q_ = _axis_angle([1.0, 0.0, 0.0], math.radians(20))
        for j in fp.tops:
            r_ = M.rot_matrix(*crouch[j - 1][3:6])
            crouch[j - 1][3:6] = _near_angles(A.decompose_f(_mul(q_, r_), (0, 0, 0))[3:6], crouch[j - 1][3:6])
            crouch[j - 1][6:9] = [sum(q_[i][k] * crouch[j - 1][6 + k] for k in range(3)) for i in range(3)]
            crouch[j - 1][7] += hip / 3
        one = [crouch]
        fp.run(one, False, pin_start=False, pin_end=False)
        crouch = one[0]
        if start_pose is None:
            start_pose = crouch
        k1, k2 = max(3, round(0.5 * fc)), max(5, round(0.62 * fc))   # up into the crouch; held; then standing
        out, prev = [], [list(b[3:6]) for b in start_pose]
        for f in range(fc):
            if f <= k1:
                a_, b_, x = start_pose, crouch, f / k1
            elif f <= k2:
                a_, b_, x = crouch, crouch, 1.0
            else:
                a_, b_, x = crouch, home, (f - k2) / max(1, fc - 1 - k2)
            wgt = _smooth(x)
            row = [_pose_between(p0, p1, wgt, pr) for p0, p1, pr in zip(a_, b_, prev)]
            prev = [r[3:6] for r in row]
            out.append(row)
        A.unwrap_euler(out)
        return out

    def strike_tick(frames):
        """(strike, release) of a clip: its fastest moment (summed joint travel) before its last 15 %, and the tick
        of its biggest single joint step in its second half (a DW2 cast throws its arm out late and ends there)."""
        js = [[t for _, t in M.world_matrices(skel, pose_of([[0] * 9] + fr))] for fr in frames]
        steps = [[0.0] * len(js[0])] + [[sum((a - b) ** 2 for a, b in zip(p1, p0)) ** 0.5 for p1, p0 in zip(js[f], js[f - 1])]
                                        for f in range(1, len(js))]
        sp = [sum(st) for st in steps]
        upto = max(2, int(len(sp) * 0.85))
        strike = max(range(upto), key=sp.__getitem__)
        release = max(range(len(sp) // 2, len(sp)), key=lambda f: max(steps[f]))
        return strike, release

    hits_path = Path(proposal_path).with_name("tech_hits.json") if proposal_path else None
    tech_hits = {int(k, 16): v for k, v in json.loads(hits_path.read_text(encoding="utf-8")).items()
                 if not k.startswith("_")} if hits_path and hits_path.exists() else {}
    fix_log = {}
    # MOVE_DATA ranges (1: melee, the attacker's body lands the hit), dw12 techs from new_techs.json
    _src = dw1_evo_data.us_only((Path(dw1) / "src/main/item.c").read_text(encoding="utf-8"))
    _body = _src[_src.index("Move MOVE_DATA["):]
    _body = _body[_body.index("{") + 1:_body.index("\n};")]
    tech_range = {i: int(v[4], 16) for i, v in enumerate(re.findall(r"0x[0-9a-fA-F]+", r) for r in re.findall(r"\{([^{}]*)\}", _body))}
    _nt = Path(proposal_path).with_name("new_techs.json") if proposal_path else None
    if _nt and _nt.exists():
        tech_range.update({t["id"]: t["stats"].get("range", 2) for t in json.loads(_nt.read_text(encoding="utf-8")).get("techs", [])
                           if "stats" in t})

    # --- round-2 floor pass (moveset "floor_dw2": {"skip": [species], "slots_off": {species: [slots]}}; FloorPass)
    floor_cfg = moveset.get("floor_dw2") if not glb else None
    if floor_cfg and key in floor_cfg.get("skip", []):
        floor_cfg = None
    floor_off = {int(x, 0) for x in (floor_cfg or {}).get("slots_off", {}).get(key, [])}
    if floor_cfg and key not in floor_cfg.get("loco", []):   # walks and runs only for the listed species
        floor_off |= {int(x, 0) for x in floor_cfg.get("loco_slots", [])}
    # "techs_by_dw2": {species: [tech slots]}: these technique slots get the floor pass too (always, not only past
    # the template's own sink; techs have none by default): Veemon's 0x2F / 0x35 put a hand / a foot 36 / 47 under
    floor_techs = {int(x, 0) for x in (floor_cfg or {}).get("techs_by_dw2", {}).get(key, [])}
    floor_state, floor_cache = {}, {}

    def fp_top(fp):
        """The idle's height (its top above the origin; y is down)."""
        if "h" not in floor_state:
            w_i = fp.world(fp.idle_row)
            floor_state["h"] = max(-(sum(w_i[j][0][1][k] * q[k] for k in range(3)) + w_i[j][1][1])
                                   for j in fp.pts for q in fp.pts[j])
        return floor_state["h"]

    def floor_pass_of(idle_row):
        """The species' FloorPass (made once, from the idle's first frame: the floor is its lowest point)."""
        if "pass" not in floor_state:
            limbs = [c for c, _ in limb_pairs["legs"]] + [c for c, _ in limb_pairs["arms"]]
            fp = FloorPass(skel, mesh_pts, limbs, 0.0, idle_row)
            fp.floor = max(0.0, fp.low(idle_row))   # the idle's own lowest point (some sit low)
            fp.idle_row = idle_row
            floor_state["pass"] = fp
        return floor_state["pass"]

    def rest_down(ctx, source_blob, fc, idle_frames, opts):
        """A "rest" sleep (0x09): the idle until the template's own sleep starts going down, then over a window of at
        least 40 % of the slot the body settles onto the floor (a hovering body is set down on it), the head droops
        (opts "droop", degrees) and the body tips forward a little (opts "pitch"), then held; the floor pass folds the
        legs under it afterwards. DW2's lying pose ended belly-up for Gizamon and Gomamon (Gomamon stood up on the way,
        Gizamon's slot is 21 ticks): no lying pose blended into, no turn over."""
        fp = floor_pass_of(idle_frames[0])
        t0, t1 = drop_window(ctx, source_blob, fc)
        t1 = min(fc - 6, max(t1, t0 + round(opts.get("span", 0.4) * fc)))
        t0 = max(0, min(t0, t1 - 6))
        rest = [list(b) for b in idle_frames[min(t0, len(idle_frames) - 1)]]
        low_all = fp.low(rest)
        low_body = fp.low(rest, fp.body) if fp.body else low_all
        hover = fp.floor - low_all
        w0 = fp.world(rest)
        top = max(-(sum(w0[j][0][1][k] * q[k] for k in range(3)) + w0[j][1][1]) for j in fp.pts for q in fp.pts[j])
        drop = hover if hover > 0.05 * top else max(0.0, (fp.floor - low_body) * opts.get("sink", 0.85))
        if opts.get("pitch"):   # the body tips forward (nose down) about its lowest point's height
            q_ = _axis_angle([1.0, 0.0, 0.0], math.radians(opts["pitch"]))
            for j in fp.tops:
                r_ = M.rot_matrix(*rest[j - 1][3:6])
                rest[j - 1][3:6] = _near_angles(A.decompose_f(_mul(q_, r_), (0, 0, 0))[3:6], rest[j - 1][3:6])
                rest[j - 1][6:9] = [sum(q_[i][k] * rest[j - 1][6 + k] for k in range(3)) for i in range(3)]
        for j in fp.tops:
            rest[j - 1][7] += drop
        if n_head and opts.get("droop", 25):
            w1 = fp.world(rest)
            fp.turn(rest, w1, n_head, _axis_angle([1.0, 0.0, 0.0], math.radians(opts.get("droop", 25))))
        out, prev = [], None
        for f in range(fc):
            base = idle_frames[min(f, t0) % len(idle_frames)]
            x = min(1.0, max(0.0, (f - t0) / (t1 - t0)))
            wgt = x * x * (3 - 2 * x)
            prev = prev or [b0[3:6] for b0 in base]
            row2 = []
            for j, (b0, p_) in enumerate(zip(base, rest)):
                rot = _slerp_angles(b0[3:6], p_[3:6], wgt, prev[j]) if wgt > 0 else list(b0[3:6])
                prev[j] = rot
                row2.append([a0 + (a1 - a0) * wgt for a0, a1 in zip(b0[:3], p_[:3])] + rot
                            + [a0 + (a1 - a0) * wgt for a0, a1 in zip(b0[6:9], p_[6:9])])
            out.append(row2)
        lie_windows["rest"] = [t0, t1, fc, round(drop)]
        return out

    def gait_walk(fc, opts, idle_frames):
        """A "gait" walk (0x02-0x04, 0x23, 0x24, 0x1b; the template's length, root motion and footsteps): the idle cycle
        with each limb rowing fore and aft about the vertical (opts "amp" degrees), lifted on the way forward ("lift"
        degrees), left and right in turn ("sync"=1: together), "strokes" strokes a loop; a limb on the body's middle
        line (a tail) wags up and down ("tail" degrees); the body rises a little with each stroke ("bob", share of
        height). Gomamon on Penguinmon's waddle glided with nearly still flippers (audit 2026-11-15)."""
        fp = floor_pass_of(idle_frames[0])
        base = A.resample([[list(b) for b in fr] for fr in idle_frames], fc, True)
        w0 = fp.world(idle_frames[0])
        top = max(-(sum(w0[j][0][1][k] * q[k] for k in range(3)) + w0[j][1][1]) for j in fp.pts for q in fp.pts[j])
        strokes, sync = opts.get("strokes", 1.0), opts.get("sync", 0.0)
        amp, lift, tail = (math.radians(opts.get(k_, d_)) for k_, d_ in (("amp", 25), ("lift", 20), ("tail", 15)))
        bob = opts.get("bob", 0.03) * top

        def centre(w, limb):
            pts = [[r[i][0] * q[0] + r[i][1] * q[1] + r[i][2] * q[2] + t[i] for i in range(3)]
                   for j in limb["parts"] for r, t in (w[j],) for q in fp.pts[j]]
            return [sum(q[i] for q in pts) / len(pts) for i in range(3)]
        body_z = sum(w0[j][1][2] for j in fp.body) / max(1, len(fp.body))
        plan = []
        for limb in fp.limbs:
            r0, c0 = w0[limb["chain"][0]][1], centre(w0, limb)
            d = [x - y for x, y in zip(c0, r0)]
            mid = abs(c0[0]) < 0.25 * max(1e-6, math.sqrt(sum(x * x for x in d))) and abs(r0[0]) < 0.25 * top
            side = 1.0 if c0[0] >= 0 else -1.0
            front = c0[2] < body_z
            ph = (0.0 if side > 0 else math.pi) if not sync else 0.0
            if not front:
                ph += math.pi
            plan.append((limb, mid, side, ph))
        out = []
        for f in range(fc):
            phi = 2 * math.pi * strokes * f / max(1, fc - 1)
            row = [list(b) for b in base[f]]
            for limb, mid, side, ph in plan:
                a_ = limb["chain"][0]
                w = fp.world(row)
                if mid:
                    fp.turn(row, w, a_, _axis_angle([1.0, 0.0, 0.0], tail * math.sin(phi + ph)))
                    continue
                fp.turn(row, w, a_, _axis_angle([0.0, 1.0, 0.0], side * amp * math.cos(phi + ph)))
                up_ = max(0.0, -math.sin(phi + ph))
                if up_ > 0:
                    w = fp.world(row)
                    c1, r1 = centre(w, limb), w[a_][1]
                    dh = [c1[0] - r1[0], 0.0, c1[2] - r1[2]]
                    k_ = _unit([dh[1] * _UP[2] - dh[2] * _UP[1], dh[2] * _UP[0] - dh[0] * _UP[2], dh[0] * _UP[1] - dh[1] * _UP[0]])
                    fp.turn(row, w, a_, _axis_angle(k_, lift * up_ * up_ * (3 - 2 * up_)))
            rise = bob * (1 - math.cos(2 * phi)) / 2 if not sync else bob * (1 - math.cos(phi)) / 2
            for j in fp.tops:
                row[j - 1][7] -= rise
            out.append(row)
        A.unwrap_euler(out)
        out[-1] = [list(b) for b in out[0]]
        return out

    def floor_roots(slot, source_blob, ctx, n_frames, root_track, root_records, output_frames, fc):
        """Per frame (the root's turn, its height in the world) as the game moves the entity (the checker's model):
        None when the slot has no root motion."""
        if root_track is not None:
            vals = [list(r) for r in root_track[:n_frames]]
        elif root_records and output_frames == fc:
            vals = [list(v[0]) for v in A.play(source_blob, ctx["bones"], ticks=n_frames, keep_root=True)]
        else:
            return None
        if len(vals) < n_frames:
            vals += [vals[-1]] * (n_frames - len(vals))
        if all(abs(v[3]) + abs(v[4]) + abs(v[5]) < 1e-6 and abs(v[7] - vals[0][7]) < 1e-6 for v in vals):
            return None
        out, y = [], 0.0
        for f, v in enumerate(vals):
            re = _orth(M.rot_matrix(*v[3:6]))
            step = [a - b for a, b in zip(v[6:9], vals[f - 1][6:9])] if f else [0.0, 0.0, 0.0]
            y += sum(re[1][k] * step[k] for k in range(3))
            out.append((re, y))
        return out

    tsink_cache = {}

    def template_sink(ctx, blob, ticks):
        """(how far the template's own slot reaches under the floor, the template's idle height): DW1 units, its mesh,
        root motion included, as the checker measures it."""
        k = (id(ctx), blob, ticks)
        if k not in tsink_cache:
            if "floor_tpl" not in ctx:
                tsk, tm = ctx["skeleton"], ctx["mmd"].tmd
                pts = {}
                for j, (o, _) in enumerate(tsk):
                    if 0 <= o < len(tm.objects) and tm.objects[o]["nv"]:
                        ob = tm.objects[o]
                        pts[j] = [list(struct.unpack_from("<3h", tm.vpool, (ob["v_index"] + i) * 8)) for i in range(ob["nv"])]
                ctx["floor_tpl"] = FloorPass(tsk, pts, [], 0.0, None)
            tfp = ctx["floor_tpl"]
            if "floor_h" not in ctx:   # the template's idle height (its top above the origin)
                i0 = [list(b_) for b_ in A.play(ctx["mmd"].anim.anims[ctx["mmd"].anim.table[0]], ctx["bones"], ticks=1)[0]]
                w_t = tfp.world(i0)
                ctx["floor_h"] = max(-(sum(w_t[j][0][1][q] * v_[q] for q in range(3)) + w_t[j][1][1])
                                     for j in tfp.pts for v_ in tfp.pts[j])
            sim = A.play(blob, ctx["bones"], ticks=ticks, keep_root=True)
            vals = [list(v[0]) for v in sim]
            low, y = -1e9, 0.0
            for f, v in enumerate(sim):
                re = _orth(M.rot_matrix(*vals[f][3:6]))
                step = [a_ - b_ for a_, b_ in zip(vals[f][6:9], vals[f - 1][6:9])] if f else [0.0, 0.0, 0.0]
                y += sum(re[1][q] * step[q] for q in range(3))
                low = max(low, tfp.low([list(b_) for b_ in v[1:]], root=(re, y)))
            tsink_cache[k] = (max(0.0, low), ctx["floor_h"])
        return tsink_cache[k]

    def build_anims(factor, tech_factor):
        blobs, index_of, table, report = [], {}, [], {"loop": 0, "oneshot": 0, "complex": 0}
        worst = {"rot": 0, "loc": 0, "scale": 0}
        idle = None
        idle_frames = None   # the built idle's frames (real bone order), for "lie:N" slots
        battle_frames = None   # the built battle stance 0x21 (real bone order): home of the battle slots' eases
        fall_last = None   # the faint's last pose (real bone order): where the get-up starts
        mouth_memo = {}   # pre-mouth frames -> the mouth class of the first slot that played them
        # a --slot-same slot may also follow the last tech slot (one more table entry, no blob): Diaboromon's
        # unused copy of Dark Shot left by the 11-18 Dynamite Kick shift (DIAB 0x3B = 0x3A, DIAX 0x3C = 0x3B)
        for slot in range(max([first_tech + len(tech_pos)] + [s + 1 for s in slot_same])):
            if slot in slot_same:   # one blob for both slots (WarGreymon's finisher plays his Terra Force)
                table.append(table[slot_same[slot]])
                continue
            if slot >= first_tech + len(tech_pos):
                sys.exit(f"--slot-same: slot {slot:#04x} lies past the last tech slot "
                         f"({first_tech + len(tech_pos) - 1:#04x}) without a --slot-same of its own")
            for k in A.TOL:   # precision: tech animations give way first, idle/walk/care keep `factor`; --slot-tol
                # (species.json "slot_tol") coarser still for slots hardly anyone sees (Veemon's curling aim)
                A.TOL[k] = base_tol[k] * (tech_factor if slot >= first_tech else factor) * slot_tol.get(slot, 1.0)
            if slot >= first_tech:
                ctx = anim_context(tmpl)
                ti = tmmd.anim.table[first_tech + tech_pos[slot - first_tech]]
                src = tech_dw2[slot - first_tech]
                # "tech_template_by_dw2": {species: [tech ids]}: these techs retarget the template's own animation of
                # the move instead of a DW2 cast clip (WarGreymon's Buster Dive dove; DW2's clip stood and swiped)
                if f"{techs[slot - first_tech]:#04x}" in moveset.get("tech_template_by_dw2", {}).get(key, []):
                    src = "template"
            else:
                src = moveset["slots"].get(f"{slot:#04x}", moveset["default"])
                if not glb:   # DW2 species only ("slots_dw2"): the faint and the get-up from DW2's own clips
                    src = moveset.get("slots_dw2", {}).get(f"{slot:#04x}", src)
                # per-species override ("slots_by_dw2": {dw2 id: {slot: source}}), e.g. a DW2 clip instead of the template
                src = moveset.get("slots_by_dw2", {}).get(key, {}).get(f"{slot:#04x}", src)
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
            if slot in slot_frames:   # a baked animation in place of this slot's (WarGreymon's own walks, idles...)
                blob, baked_frames = slot_frames_blob(slot_frames[slot], n_final, final_skel, ta, fc, mouth=mouth, slot=slot)
                if mouth is not None:
                    fix_log.setdefault(f"{slot:#04x}", {})["mouth"] = MO.LAST
                if slot == 0:   # the idle's first frame, in the real bone order (the size data below)
                    idle = [baked_frames[0][final_of[i] - 1] for i in range(1, n_real)]
                    idle_frames = [[fr[final_of[i] - 1] for i in range(1, n_real)] for fr in baked_frames]
                if slot == 0x21:   # the battle stance, for the battle slots' eases
                    battle_frames = [[list(fr[final_of[i] - 1]) for i in range(1, n_real)] for fr in baked_frames]
                if slot < first_tech:
                    err = A.max_error(blob, baked_frames, n_final)
                    for k in worst:
                        worst[k] = max(worst[k], err[k])
                if blob not in index_of:
                    index_of[blob] = len(blobs)
                    blobs.append(blob)
                table.append(index_of[blob])
                continue
            retarget_complex = src == "template" and slot in retarget_complex_slots
            retarget_complex_loop = retarget_complex and slot in retarget_complex_loop_slots
            retarget_special = src == "template" and slot in retarget_special_slots
            has_forever_loop = any(op[0] == "loop" and op[1] & 0xFF == 0xFF for op in ta["ops"])
            expand_finite_complex = (retarget_complex and kind == "complex" and not retarget_complex_loop
                                     and not has_forever_loop)
            # "static" (or an unselected complex template stream) holds the source's first pose.
            # A species' own clip in a complex template slot plays at its own length instead (it was held as one
            # pose: Infermon's happy gesture, unhappy mood, training and scold loops, Diaboromon's unhappy gesture
            # stood frozen; user playtest): looping where the template loops forever, else once; no root motion
            own_clip = glb and isinstance(src, int) and kind == "complex" and slot < first_tech
            fall_rise = isinstance(src, str) and src.split(":")[0] in ("fall", "rise")
            static = src == "static" or (kind == "complex" and not retarget_complex and not own_clip and not fall_rise)
            root_records, extra_ops = template_parts(ta)
            root_track, output_frames = None, fc
            if own_clip:
                kind = "loop" if f"{slot:#04x}" in moveset.get("retarget_complex_loop_slots", []) else "oneshot"
                output_frames = max(2, round((len(track(src)[0]) - 1) / GLB_RATE) + 1)
                root_records = []
                extra_ops = [(f, op) for f, op in extra_ops if f <= output_frames]
            if src == "template" and not static and slot in retarget_cache:
                tgt, output_frames, root_track, root_records, extra_ops = retarget_cache[slot]
            elif src == "template" and not static:
                configured = "special" if retarget_special else "plain"
                # per-species forced mapping ("mapping_by_dw2": {dw2 id: {slot: name}}): no automatic choice
                forced = moveset.get("mapping_by_dw2", {}).get(key, {}).get(f"{slot:#04x}")
                # damp airborne phases only in locomotion (a bounding run); hit reactions keep the template's knock-up
                locomotion = f"{slot:#04x}" in moveset.get("hop_slots", [])
                hop = moveset.get("hop", 1.0) if locomotion else 1.0
                # stride fitting (see retarget) only for species that opt in: it changes walks already approved
                fit_stride = locomotion and key in moveset.get("fit_stride_by_dw2", [])
                # mappings to try: the configured one; if its motion is far from the template's (under 50 % or over
                # 160 %), also the others, keeping the one closest to the template (locomotion keeps the limb mapping)
                # preference order; the first candidate whose motion is within 50-160 % of the template's wins, else
                # the closest. (Root-level parts letting go of the body, "free" mode, tore DemiDevimon apart: not used.)
                # "head_check_by_dw2" species (moveset) also try the neck-chain mapping first and must match the
                # template's head motion (measured against the torso); off by default, since the head reading is
                # unreliable on some body plans and would reshuffle species already confirmed in game
                hc = moveset.get("head_check_by_dw2", {})   # list: whole species; dict: species -> list of slots
                head_check = (key in hc) if isinstance(hc, list) else                     (f"{slot:#04x}" in hc.get(key, []) or hc.get(key) == "all")
                alternatives = ("neck", "structural", "plain", "special", "rigid") if head_check else \
                    ("structural", "plain", "special", "rigid")
                order = [configured] + ([m for m in alternatives if m != configured] if not locomotion else [])
                if forced:
                    order = [forced]
                best, want = None, None
                for name in order:
                    free = lambda m: [x[0] if isinstance(x, tuple) else x for x in m]  # noqa: E731
                    anim_mapping = {"plain": ctx["mapping"], "special": ctx["special_mapping"],
                                    "rigid": ctx["rigid_mapping"], "structural": ctx["structural_mapping"],
                                    "rigid_free": free(ctx["rigid_mapping"]),
                                    "structural_free": free(ctx["structural_mapping"]),
                                    "neck": ctx["neck_mapping"]}[name]
                    root_records_c, extra_ops_c, root_track_c, output_frames_c = root_records, extra_ops, None, fc
                    if expand_finite_complex:
                        tgt_c, source_sim, timeline = retarget(
                            source_blob, ctx["bones"], ctx["skeleton"], ctx["idle_w"], skel, n_idle_w, n_idle_local,
                            anim_mapping, ctx["ratio"], ctx["hub"], ctx["feet"], None,
                            hop, return_source=True, fit_stride=fit_stride)
                        output_frames_c = len(tgt_c)
                        root_track_c = [frame[0] for frame in source_sim]
                        root_records_c = []
                        extra_ops_c = []
                        for op in ta["ops"]:
                            if op[0] == "sound":
                                source_frame = op[1] & 0x0FFF
                                for i, visited in enumerate(timeline):
                                    if visited == source_frame:
                                        extra_ops_c.append((i + 1, (op[0], (op[1] & 0xF000) | (i + 1), *op[2:])))
                    elif retarget_complex_loop and not glb and moveset.get("complex_loop_back_dw2") and loop_section(ta):
                        # A template's forever loop with an intro (0x13 unhappy, 0x17 / 0x18 script loops, 0x19
                        # flagged scold): most move into a pose (frames 1..Ls-1) and hold it (a 1-2 tick loop), so the
                        # whole stream looped from frame 1 started each cycle from the held pose and the gesture
                        # tipped further every cycle (the game keeps the pose at the loop jump, anim.c): Veemon
                        # tumbled (2026-11-15, in game). close_loop's ramp cancelled the move instead (nearly still).
                        # Now: the intro and one cycle of the template's loop (at least its own length), then an eased
                        # return to the first frame, so every cycle plays the gesture and ends where it began.
                        # A loop from frame 1 (no intro) keeps just its cycle, which the template closes.
                        ls_, le_ = loop_section(ta)
                        period, cyc0 = max(1, le_ - ls_), max(0, ls_ - 1)
                        n_t = period + 1 if cyc0 == 0 else max(fc, cyc0 + period + 1, cyc0 + 7)
                        n_back = 0 if cyc0 == 0 else max(6, min(12, round(0.8 * cyc0)))
                        tgt_c, source_sim, timeline = retarget(
                            source_blob, ctx["bones"], ctx["skeleton"], ctx["idle_w"], skel, n_idle_w, n_idle_local,
                            anim_mapping, ctx["ratio"], ctx["hub"], ctx["feet"], n_t,
                            hop, return_source=True, fit_stride=fit_stride)
                        tgt_c = [[list(b) for b in fr] for fr in tgt_c]
                        root_track_c = [list(frame[0]) for frame in source_sim]
                        if n_back:
                            back_to_start(tgt_c, n_back)
                            r_last, r_first, prev = root_track_c[-1], root_track_c[0], list(root_track_c[-1][3:6])
                            for k in range(1, n_back + 1):   # the root turns and steps back too: no travel a cycle
                                w = _smooth(k / n_back)
                                root_track_c.append(_pose_between(r_last, r_first, w, prev))
                                prev = root_track_c[-1][3:6]
                        output_frames_c = len(tgt_c)
                        root_records_c = []
                        extra_ops_c, seen = [], set()
                        for op in ta["ops"]:
                            if op[0] == "sound":
                                source_frame = op[1] & 0x0FFF
                                for i, visited in enumerate(timeline):
                                    if visited == source_frame and (source_frame, op[2]) not in seen:
                                        seen.add((source_frame, op[2]))
                                        extra_ops_c.append((i + 1, (op[0], (op[1] & 0xF000) | (i + 1), *op[2:])))
                        fix_log[f"{slot:#04x}"] = {"loop": "there_and_back" if n_back else "cycle", "intro": cyc0,
                                                   "period": period, "ticks": n_t, "back": n_back}
                    else:
                        tgt_c = retarget(source_blob, ctx["bones"], ctx["skeleton"], ctx["idle_w"], skel,
                                         n_idle_w, n_idle_local, anim_mapping, ctx["ratio"], ctx["hub"],
                                         ctx["feet"], fc, hop, fit_stride=fit_stride)
                    if want is None:
                        want = template_travel(ctx, source_blob, len(tgt_c))
                    got = target_travel(tgt_c)
                    r = (got[0] or 1e-6) / (want[0] or 1e-6)
                    # the head counts separately when the template moves it noticeably (a nod, a raised head):
                    # a body lunge alone must not pass for an emote whose point is the head
                    rh = (got[1] or 1e-6) / want[1] if head_check and (want[1] or 0) > 0.05 and got[1] is not None else None
                    score = abs(math.log(r)) + (abs(math.log(rh)) if rh else 0)
                    ok = 0.5 <= r <= 1.6 and (rh is None or 0.5 <= rh <= 1.6)
                    if best is None or score < best[0] or ok:
                        best = (score, name, r, (tgt_c, output_frames_c, root_track_c, root_records_c, extra_ops_c), rh)
                    if ok:
                        break
                _, chosen, chosen_ratio, result, head_ratio = best
                mapping_choice[f"{slot:#04x}"] = {"mapping": chosen, "motion_vs_template": round(chosen_ratio, 2),
                                                  "head_vs_template": round(head_ratio, 2) if head_ratio else None}
                retarget_cache[slot] = result
                tgt, output_frames, root_track, root_records, extra_ops = result
            elif isinstance(src, str) and src.split("/")[0] == "gait":
                # "gait[/amp=A][/lift=L][/tail=T][/bob=B][/strokes=N][/sync=1]": gait_walk (template root and sounds)
                opts = {k_: float(v_) for k_, v_ in (o_.split("=") for o_ in src.split("/")[1:])}
                tgt = gait_walk(fc, opts, idle_frames)
                fix_log[f"{slot:#04x}"] = {"gait": opts}
            elif isinstance(src, str) and src.split("/")[0] == "rest":
                # "rest[/droop=D][/pitch=P][/sink=S][/span=W]": rest_down
                opts = {k_: float(v_) for k_, v_ in (o_.split("=") for o_ in src.split("/")[1:])}
                tgt = rest_down(ctx, source_blob, fc, idle_frames, opts)
            elif isinstance(src, str) and src.startswith("lie:"):
                tgt = lie_down(int(src[4:]), ctx, source_blob, fc, idle_frames)
            elif fall_rise:
                home_frames = battle_frames or idle_frames
                floor = max(2.0, lowest(idle_frames[0]))
                if src.startswith("fall:"):
                    tgt = fall_down(int(src[5:]), ctx, source_blob, fc, home_frames)
                else:
                    if src == "rise:crouch":
                        tgt = rise_crouch(fc, fall_last, home_frames[0], idle_frames[0])
                    else:
                        tgt = rise_up(int(src[5:]), fc, fall_last, home_frames[0])
                    if len(tgt) != fc:   # at DW2's pace: longer than the template's, so its root keys go (in place)
                        output_frames, root_records = len(tgt), []
                ground_clamp(tgt, floor, pin=src.startswith("rise:"))
                fix_log[f"{slot:#04x}"] = {"source": src, "floor": round(floor, 1), "frames": len(tgt)}
            else:
                trk, _ = track(0 if src in ("static", "template") else src)
                if glb and slot >= first_tech and kind != "loop" and isinstance(src, int) and src in clips:
                    # the clip's strike onto the template's strike frame (wind-up and follow-through each stretched)
                    n_t, s_t = tech_strike[lead_of[slot - first_tech]]
                    s_g = clip_strike(src)[1]   # the clip's strike as the DW1 bones move (the glTF's joints stretch)
                    if strike_of.get(slot - first_tech) is not None:   # --tech-clips /strike=K: the clip's frame K
                        s_g = strike_of[slot - first_tech]
                    # a chosen clip eases in from idle and back to it (a segment starts mid-motion; Infermon's bs01
                    # ends reared up, and the next animation snapped back from there)
                    chosen = techs[slot - first_tech] in tech_clip_spec
                    tgt = warp_track(trk, fc, s_g, s_t * (fc - 1) / max(1, n_t - 1), rest=track(0)[0][0],
                                     ease_in=chosen, ease_out=chosen, log_scale=chosen)
                    if spin_of.get(slot - first_tech):
                        spin_track(tgt, skel, rest=track(0)[0][0], **spin_of[slot - first_tech])
                else:
                    if glb and kind == "loop" and len(trk) > 2 and max(
                            abs(x - y) for b0, b1 in zip(trk[0], trk[-1]) for x, y in zip(b0, b1)) < 1:
                        trk = trk[:-1]   # a glTF loop ends on its first pose: shown twice, every cycle stalled a frame
                        # steps per template loop ("cycles_by_dw2"): the body moves at the template's speed, so one
                        # run cycle per loop left the planted feet far slower than the ground (Infermon glided)
                        trk = trk * moveset.get("cycles_by_dw2", {}).get(key, {}).get(f"{slot:#04x}", 1)
                    tgt = A.resample(trk, output_frames, kind == "loop")
                    walks = {s_ for s_, v in moveset.get("slots_by_dw2", {}).get(key, {}).items()
                             if s_ in moveset.get("hop_slots", [])}
                    if glb and kind == "loop" and grounding.get("chains") and src in {
                            moveset["slots_by_dw2"][key][s_] for s_ in walks}:
                        # a walk (or the treadmill run, the same clip): feet planted against the root motion
                        rsim = A.play(source_blob, ctx["bones"], ticks=output_frames, keep_root=True)
                        plant_feet(tgt, [v[0][6:9] for v in rsim], skel, grounding["chains"])
                override = f"{slot:#04x}" in moveset.get("slots_by_dw2", {}).get(key, {})
                n_in = moveset.get("blend_in", 0) if override and isinstance(src, int) and slot < first_tech else 0
                if n_in and not static and kind != "loop":
                    # a DW2 clip can start mid-motion: ease in from the idle pose (angles taken the short way round).
                    # Not in a loop: DW1 replays it from frame 1, so the eased frames came back every cycle and the
                    # cycle no longer closed (Infermon's walk drifted 320 units a cycle: gliding; user playtest)
                    rest = track(0)[0][0]
                    for f in range(min(n_in, len(tgt))):
                        w = f / n_in
                        for b, (bone, r) in enumerate(zip(tgt[f], rest)):
                            for c in range(9):
                                a0 = r[c]
                                if 3 <= c < 6:
                                    a0 += round((bone[c] - a0) / A.TURN) * A.TURN
                                bone[c] = a0 + (bone[c] - a0) * w
            if f"{slot:#04x}" in moveset.get("flap_by_dw2", {}).get(key, []) and src == "template" and not static:
                # loose parts (root-level meshes the limb mapping leaves out: DemiDevimon's wings and horns) move as
                # in the species' own idle, kept on the body, one idle cycle per loop: in the template's walks they
                # held one pose (DemiDevimon's wings stayed spread when running; user playtest 2026-10-28)
                loose = [j for j in range(1, n_bones) if skel[j][1] == 0 and new_verts[j] and ctx["mapping"][j] is None]
                body = max(loose, key=lambda j: new_verts[j])
                parts = [j for j in loose if j != body]
                own = A.resample(track(0)[0], len(tgt), kind == "loop")
                tgt = [[list(b) for b in fr] for fr in tgt]   # not the cached retarget's frames
                for fr, ow in zip(tgt, own):
                    rbo, rbt = M.rot_matrix(*ow[body - 1][3:6]), M.rot_matrix(*fr[body - 1][3:6])
                    for j in parts:
                        rp = M.rot_matrix(*ow[j - 1][3:6])
                        d = [ow[j - 1][6 + k] - ow[body - 1][6 + k] for k in range(3)]
                        # the part in the idle body's frame (rbo transposed), then on the walk's body (rbt)
                        rel = [[sum(rbo[k][i] * rp[k][c] for k in range(3)) for c in range(3)] for i in range(3)]
                        off = [sum(rbo[k][i] * d[k] for k in range(3)) for i in range(3)]
                        r = [[sum(rbt[i][k] * rel[k][c] for k in range(3)) for c in range(3)] for i in range(3)]
                        t = [fr[body - 1][6 + i] + sum(rbt[i][k] * off[k] for k in range(3)) for i in range(3)]
                        fr[j - 1][3:9] = A.decompose_f(r, t)[3:9]
                A.unwrap_euler(tgt)
                mapping_choice[f"{slot:#04x}"]["flap_parts"] = parts
            jaw = moveset.get("jaw_by_dw2", {}).get(key)

            def jaw_bone(jaw):   # the jaw's real bone index
                if "jaw_object" in jaw:
                    return next(i for i, (o, _) in enumerate(skel) if o == jaw["jaw_object"])
                return final_of.index(jaw["jaw"]) if jaw["jaw"] in final_of else jaw["jaw"]

            if jaw and slot < first_tech and src == "template" and not static and donor == tmpl:
                # the jaw opens as the template's does ("jaw_by_dw2": {species: {"jaw_object": the jaw's mesh object (or
                # "jaw": its final bone id, which tech-anchor pins can move), "template_jaw": template bone id, "shut":
                # its turn on the head when shut}}): the limb mappings leave a DW2 jaw out, so
                # it held the idle's opening in every template slot (Magnadramon "never moves her mouth", the user,
                # 2026-11-01; Megadramon's jaw opens 50-64 degrees to eat and scold). Per tick, the template jaw's turn
                # against its idle (in its head's frame) is carried into the new head's frame through both heads' idle
                # orientations, from the shut mouth (the user: "close mouth more often, like when sleeping etc").
                nj = jaw_bone(jaw)
                nh, tj = skel[nj][1], jaw["template_jaw"]
                th = ctx["skeleton"][tj][1]
                # without a "shut" turn, not where the chosen mapping moves the jaw already (a head-aware one: the
                # scold opened it twice); with one, the mapping's own jaw turn is replaced
                moved = max(abs(fr[nj - 1][c] - tgt[0][nj - 1][c]) for fr in tgt for c in range(3, 6)) > A.TURN / 180
                if "shut" in jaw or not moved:
                    t_rows = A.play(source_blob, ctx["bones"], ticks=fc, keep_root=False)
                    t_idle = A.play(ctx["mmd"].anim.anims[ctx["mmd"].anim.table[0]], ctx["bones"], ticks=1,
                                    keep_root=False)[0]
                    l0 = M.rot_matrix(*t_idle[tj - 1][3:6])
                    ht, hn = unit_cols(t_idle_w[th][0]), unit_cols(n_idle_w[nh][0])
                    tgt = [[list(b) for b in fr] for fr in tgt]   # not the cached retarget's frames
                    for i, fr in enumerate(tgt):
                        src_i = round(i * (len(t_rows) - 1) / max(1, len(tgt) - 1))
                        d_h = _mul(M.rot_matrix(*t_rows[src_i][tj - 1][3:6]), _inv(l0))   # the jaw's turn, head frame
                        d_n = _mul(_mul(_inv(hn), _mul(_mul(ht, d_h), _inv(ht))), hn)
                        rest = M.rot_matrix(*(jaw["shut"] if "shut" in jaw else fr[nj - 1][3:6]))
                        fr[nj - 1][3:6] = A.decompose_f(_mul(d_n, rest), (0, 0, 0))[3:6]
                    A.unwrap_euler(tgt)
                    mapping_choice.setdefault(f"{slot:#04x}", {})["jaw"] = [nj, tj]
            calm = jaw.get("calm") if jaw else None
            if calm and slot < first_tech and isinstance(src, int) and f"{slot:#04x}" in calm["slots"] and not static:
                # a DW2 clip of the species' own whose mouth gapes throughout (Magnadramon's idle: its most closed tick
                # still open), shut, keeping `keep` of its own jaw motion ("jaw_by_dw2" "calm": {"slots", "keep"})
                nj = jaw_bone(jaw)
                tgt = [[list(b) for b in fr] for fr in tgt]
                prev = list(jaw["shut"])
                for fr in tgt:
                    prev = _slerp_angles(jaw["shut"], fr[nj - 1][3:6], calm["keep"], prev)
                    fr[nj - 1][3:6] = list(prev)
                A.unwrap_euler(tgt)
                mapping_choice.setdefault(f"{slot:#04x}", {})["jaw_calm"] = calm["keep"]
            cut = moveset.get("cut_by_dw2", {}).get(key, {}).get(f"{slot:#04x}")
            if cut is not None and not static:
                # keep frames before `cut`, then ease back to the idle pose and hold it (e.g. drop a template's
                # backflip); the template's root motion after the cut is dropped too
                rest, ease = track(0)[0][0], 6
                start = [list(b) for b in tgt[min(cut, len(tgt) - 1)]]
                for f in range(cut, len(tgt)):
                    w = min(1.0, (f - cut + 1) / ease)
                    row2 = []
                    for b0, r in zip(start, rest):
                        bone = []
                        for c in range(9):
                            a1 = r[c]
                            if 3 <= c < 6:
                                a1 += round((b0[c] - a1) / A.TURN) * A.TURN
                            bone.append(b0[c] + (a1 - b0[c]) * w)
                        row2.append(bone)
                    tgt[f] = row2
                root_records = [(f, r) for f, r in root_records if f <= cut]
                root_track = None if root_track is None else root_track[:cut] + [root_track[cut - 1]] * (len(root_track) - cut)
            # extra sound cues ("sounds_by_dw2": {species: {slot: [[frame, "0x333"], ...]}}, bank << 8 | note as in
            # anim.c's sound op): a voice where the slot's donor had none (DemiDevimon's refuse and unhappy gesture)
            added = moveset.get("sounds_by_dw2", {}).get(key, {}).get(f"{slot:#04x}", [])
            if added and not static:
                extra_ops = list(extra_ops) + [(f, ("sound", 0x4000 | f, int(v, 0))) for f, v in added]
            looped = kind == "loop" or (kind == "complex" and retarget_complex_loop)
            if not glb and not static and slot != 0x21 and idle_frames is not None:
                # eases into / out of the home pose (the idle in the field, the battle stance 0x21 in battle): a DW2
                # clip starts and ends where DW2 has it, so the game snapped from the idle into the praise cheer
                # (0x0B, also the victory 0x2A) and from every tech's last pose back to the stance
                home = (battle_frames if slot >= 0x21 and battle_frames else idle_frames)[0]
                ease = moveset.get("ease_dw2", {}).get(f"{slot:#04x}")
                tech_ease = moveset.get("tech_ease_dw2") if slot >= first_tech and kind != "loop" else None
                # "ease_template_dw2": {species: [slots]}: a retargeted template slot eased too (Apemon's victory:
                # Ogremon's club-raising cheer, which ends in Ogremon's stance)
                own_src = isinstance(src, int) or f"{slot:#04x}" in moveset.get("ease_template_dw2", {}).get(key, [])
                if (ease and own_src) or tech_ease:
                    tgt = [[list(b) for b in fr] for fr in tgt]   # not the cached retarget's frames
                    n = len(tgt)
                if ease and own_src:
                    ease_from(tgt, home, ease[0])
                    ease_to(tgt, home, n - 1 - ease[1])
                    fix_log[f"{slot:#04x}"] = {"ease": ease}
                elif tech_ease:
                    # after the strike (the clip's fastest moment) and the measured hit (tech_hits.json), the frame
                    # count kept: the effect script times the damage, the battle waits for the end
                    k = slot - first_tech
                    strike, release = strike_tick(tgt)
                    hit = tech_hits.get(techs[k]) if k < len(techs) else None
                    if k < len(techs) and tech_range.get(techs[k], 2) != 1:
                        hit = None   # a projectile lands after the cast is over: only a melee hit holds the pose
                    k_out = max(4, min(tech_ease["out"], round(0.3 * n)))
                    start = max(n - 1 - k_out, strike + 2, release + 1, hit or 0)
                    start = min(start, n - 4)
                    k_in = min(tech_ease["in"], strike - 2)
                    if k_in >= 2:
                        ease_from(tgt, home, k_in, linear=tech_ease.get("linear", False))
                    ease_to(tgt, home, start, linear=tech_ease.get("linear", False))
                    fix_log[f"{slot:#04x}"] = {"strike": strike, "release": release, "hit": hit, "ease_in": max(0, k_in),
                                               "ease_out_from": start, "frames": n}
            if looped and not static:
                # a forever loop must end where it starts (A.close_loop): retargeted condition and training loops
                # (0x13 unhappy, 0x17-0x19) drifted 25-370 units a cycle, as the game plays them until the mood changes
                A.close_loop(tgt)
            if floor_cfg and not static and slot not in (0, 0x21) and (slot < first_tech or slot in floor_techs) \
                    and slot not in floor_off and idle_frames is not None:
                # nothing under the floor (FloorPass): the same result for every tolerance step, so made once
                if slot not in floor_cache:
                    fp = floor_pass_of(idle_frames[0])
                    work = [[list(b) for b in fr] for fr in tgt]
                    roots = floor_roots(slot, source_blob, ctx, len(work), root_track, root_records, output_frames, fc)
                    before = max(fp.low(fr, root=r) for fr, r in zip(work, roots or [None] * len(work)))
                    # "vs_template": only where it sinks deeper than the template's own slot does (scaled, with the
                    # checker's margin): retail Tyrannomon's hits sink 177 too, and every byte counts in the PS1 budget
                    deep = True
                    if floor_cfg.get("vs_template") and slot not in {int(x, 0) for x in floor_cfg.get("always", [])} \
                            and slot not in floor_techs:
                        fp_top(fp)
                        # the species template's own slot (as the checker compares; not a donor's), scaled by height
                        tctx = anim_context(tmpl)
                        ti_t = tmmd.anim.table[slot] if slot < len(tmmd.anim.table) else None
                        if ti_t is not None:
                            t_sink, t_h = template_sink(tctx, tmmd.anim.anims[ti_t], len(work))
                            deep = before > t_sink * floor_state["h"] / t_h + max(8.0, 0.03 * floor_state["h"])
                    # a first / last frame is kept as it was only where it is the home pose the game switches from /
                    # to (a sleep's or a hit's lying end is not: its lift faded out over the last ticks, a 143-degree turn)
                    home_row = (battle_frames if slot >= 0x21 and battle_frames else idle_frames)[0]
                    # a get-up ("rise:N") starts on the faint's last pose, which the game switches from: kept too
                    rise = fall_rise and src.startswith("rise:")
                    # an opted-in tech (fast motion) lifts tick by tick (TECH_FLOOR_SMOOTH)
                    moved = fp.run(work, looped, roots, smooth=TECH_FLOOR_SMOOTH if slot in floor_techs else (2, 2),
                                   pin_start=rise or fp.gap(work[0], home_row) < 0.05 * fp_top(fp),
                                   pin_end=fp.gap(work[-1], home_row) < 0.05 * fp_top(fp)) if deep else False
                    after = max(fp.low(fr, root=r) for fr, r in zip(work, roots or [None] * len(work)))
                    floor_cache[slot] = (work, [round(before - fp.floor), round(after - fp.floor)]) if moved else None
                if floor_cache[slot] is not None:
                    tgt = [[list(b) for b in fr] for fr in floor_cache[slot][0]]
                    # under the floor before / after (units below the idle's lowest point)
                    fix_log.setdefault(f"{slot:#04x}", {})["floor_pass"] = floor_cache[slot][1]
            real_first = tgt[0]
            if slot == 0:
                idle_frames = [[list(b) for b in fr] for fr in tgt]
            if slot == 0x21:
                battle_frames = [[list(b) for b in fr] for fr in tgt]
            if slot == 0x2B:
                fall_last = [list(b) for b in tgt[-1]]
            tgt = finalize(tgt)
            if mouth is not None:   # the jaw by what the Digimon does in this slot (species_mouth.py)
                own_clip_src = (isinstance(src, int) or fall_rise) and not static
                # a slot playing the same frames as an earlier one (the template's sad and scold, its condition loops
                # and the stun...) takes that one's mouth class: they stay one stored animation
                same = hash((static, looped, own_clip_src, tuple(round(v, 2) for fr in tgt for b in fr for v in b)))
                fix_log.setdefault(f"{slot:#04x}", {})["mouth"] = MO.apply(
                    tgt, mouth, slot, extra_ops, looped and not static, own=own_clip_src, final_skel=final_skel,
                    cls=mouth_memo.setdefault(same, MO.classify(mouth, slot)),
                    existing_ok=own_clip_src or (src == "template" and not static and bool(mouth.get("template_jaw"))))
            has_scale = any(abs(v - 4096) > A.TOL["scale"] for fr in tgt for b in fr for v in b[:3])
            if static:
                first = [[int(round(v)) for v in b] for b in tgt[0]]
                words = [(v + 65536) % 65536 for b in first for v in (b if has_scale else b[3:])]
                blob = static_variant(ta, words, has_scale)
            else:
                # Flatten selected complex streams. Only explicitly marked complex loops repeat forever;
                # condition emotes and scolds are one-shots so DW1 can return the partner to idle afterward.
                blob = A.encode(tgt, has_scale, output_frames, looped, root_records=root_records,
                                extra_ops=extra_ops, root_track=root_track)
                if slot < first_tech:   # reported error = body animations; tech precision is reported as its factor
                    err = A.max_error(blob, tgt, n_final)
                    for k in worst:
                        worst[k] = max(worst[k], err[k])
            if slot == 0:
                idle = real_first
            if blob not in index_of:
                index_of[blob] = len(blobs)
                blobs.append(blob)
            table.append(index_of[blob])
        if not glb:
            # "share_dw2": {slot: other}: where the template plays one animation in both slots (DW1's get-up 0x15 is
            # its 0x2C on most bodies), the slot plays the other's build too (one blob; the get-up from the faint)
            for x_s, y_s in moveset.get("share_dw2", {}).items():
                x, y = int(x_s, 0), int(y_s, 0)
                tt = tmmd.anim.table
                if (max(x, y) < len(table) and table[y] is not None and table[x] is not None
                        and x not in slot_frames and y not in slot_frames and tt[x] is not None and tt[x] == tt[y]):
                    table[x] = table[y]
                    fix_log[f"{x:#04x}"] = {"shares": f"{y:#04x}"}
            used = sorted({t for t in table if t is not None})
            if len(used) < len(blobs):
                renum = {old: new for new, old in enumerate(used)}
                blobs = [blobs[i] for i in used]
                table = [None if t is None else renum[t] for t in table]
        for slot, pose_file in held:   # held poses last: the other slots keep their bytes and table entries
            if slot >= len(table) or table[slot] is not None:
                sys.exit(f"--held-pose: slot {slot:#04x} is not an empty slot of this species")
            for k in A.TOL:
                A.TOL[k] = base_tol[k] * factor
            blob, frames = held_pose_blob(blobs[table[0]], n_final, final_skel, pose_file)
            err = A.max_error(blob, frames, n_final)
            for k in worst:
                worst[k] = max(worst[k], err[k])
            blobs.append(blob)
            table[slot] = len(blobs) - 1
        for slot, frames_file in baked:   # baked animations last of all: the other slots keep their bytes and entries
            if slot >= len(table) or table[slot] is not None:
                sys.exit(f"--anim-frames: slot {slot:#04x} is not an empty slot of this species")
            for k in A.TOL:
                A.TOL[k] = base_tol[k] * factor
            blob, frames, _ = anim_frames_blob(n_final, final_skel, frames_file)
            err = A.max_error(blob, frames, n_final)
            for k in worst:
                worst[k] = max(worst[k], err[k])
            blobs.append(blob)
            table[slot] = len(blobs) - 1
        return blobs, table, report, worst, idle

    steps = [(1, t) for t in (1, 1.5, 2, 3, 4, 6, 8)] + [(f, 8) for f in (1.5, 2, 2.5, 3, 4, 5, 6)] + [(6, 10), (6, 12)]
    for factor, tech_factor in steps:
        blobs, table, report, worst, idle_pose = build_anims(factor, tech_factor)
        mmd = M.Mmd(tmd, M.AnimBlock(table, blobs))
        data = mmd.build()
        if len(data) <= MAX_MMD:
            break
    for k in A.TOL:
        A.TOL[k] = base_tol[k]
    again = M.Mmd.parse(data)
    assert again.build() == data
    for blob in again.anim.anims:
        M.decode_anim(blob, n_final)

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
    meta = {"stem": stem, "name": row[1], "dw2_id": did, "template": tmpl, "bone_count": n_final, "skeleton": final_skel,
            "tech_anchors": [{"bone": k, "parent": parent} for k, parent, _ in anchors],
            "retarget_choice": mapping_choice, "lie_windows": lie_windows, "anim_fixes": fix_log,
            "height": height, "radius": radius, "mmd_size": len(data), "anim_slots": sum(1 for x in table if x is not None),
            "unique_anims": len(blobs), "palettes": len(clut_rows), "tolerance_factor": factor,
            "tech_tolerance_factor": tech_factor, "techs": techs, "tech_dw2": tech_dw2,
            "tech_positions": tech_pos, "efe_bones": sorted(pins), "bone_order": order,
            "condition_fx": [0, -(height + 24), 0, 0],
            "retarget_map": mapping, "retarget_complex_map": scold_mapping,
            "retarget_limbs": limb_pairs}  # status bubble: SVECTOR offset on bone 0 (pad = bone), above the head
    if mouth is not None:   # the resolved jaw record (species_slot_splice.py gives spliced frames files the same mouth)
        meta["mouth"] = mouth
    if held:
        meta["held_poses"] = {f"{slot:#04x}": p.name for slot, p in held}
    if baked:
        meta["anim_frames"] = {f"{slot:#04x}": p.name for slot, p in baked}
    if tech_clip_spec:   # the chosen clips by tech, as given (clip ids of the clip map; spin turns; strike frame)
        meta["tech_clips"] = {f"{t:#04x}": list(v) for t, v in tech_clip_spec.items()}
    (out / f"{stem}.json").write_text(json.dumps(meta, indent=1))
    M.export_obj(mmd, tim, skel, M.world_matrices(skel, pose), out / "preview", f"{stem.lower()}_idle")
    print(f"{row[1]} -> {stem}: {n_bones} bones, TMD {len(tmd.build())} B, {meta['anim_slots']} slots / {len(blobs)} unique anims "
          f"({report}), MMD {len(data)} B{'  ** OVER ' + str(MAX_MMD) if len(data) > MAX_MMD else ''} at tolerance x{factor} "
          f"(techs x{tech_factor}, {len(techs)} techs); "
          f"height {height} radius {radius} (template {tstem}); encode error rot {worst['rot']:.1f} loc {worst['loc']:.2f}"
          + "".join(f"; held pose {slot:#04x} from {p.name}" for slot, p in held)
          + "".join(f"; baked animation {slot:#04x} from {p.name}" for slot, p in baked))


if __name__ == "__main__":
    main()
