# Reads a skinned binary glTF (a model the user supplies) as a DW1 species source: drops outline shells, merges its joints into a DW1-sized skeleton, cuts the mesh into rigid parts (one per kept joint) and samples its animation clips as DW1 bone tracks.
#   python glb_skin.py <model.glb> [--bones N]      prints the joints kept, the clips and the rest-pose size
# Used by dw1_new_species.py (a .glb in place of the DW2 data folder). DW1 axes: x right, y down, facing -z; glTF: y up,
# facing +z, so points turn 180 degrees about x (a rotation, nothing is mirrored). The model is data: only parsed here
# (numpy, Pillow for its texture), never run.
import io
import json
import math
import re
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402

KINDS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
TYPES = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8, 5122: np.int16, 5120: np.int8}
OUTLINE = "MTR_line01"         # the inverted-hull outline shell of these rips: untextured, drawn black
FPS = 30                       # clips are sampled at this rate (the builder resamples to the template's frame counts)
FLIP = np.diag([1.0, -1.0, -1.0])
SHRINK = 0.15                  # smallest bone scale (its children then need at most 1 / 0.15 = 6.7x, under DW1's 8x)
GROW = 7.5                     # largest bone scale over its parent's
EYE_PUSH = 2.0                 # each eye moved out of its socket (DW1 units), see Source._parts
EYE_RIM = None                 # opt-in (--eye-rim R): faces within R eye radii in front of an eye's centre link first
EYE_RIM_DEPTH = 0.5            # ... and further than this many eye radii in front of its centre (0: the socket walls
#                                beside the eye hid it; 0.5 halved Infermon's pop-out, hiding 5 of 600 eye pixels)
FACING_BY_NORMALS = False      # True: the old facing rule (by vertex normals), for comparisons only
DECIMATE = {}                  # mesh_decimate options (tests may loosen its rules)
TOP_MERGE = 0.03                # the top joint merges into a child closer than this share of the height
MIN_PART_TRIS, MIN_PART_SHARE = 12, 0.1   # decimation keeps at least min(all, max(12, 10 %)) of a bone's triangles
SMALL_PART, SMALL_PART_SHARE = 64, None   # opt-in (--part-floor): bones of at most 64 triangles keep this share


def quat_matrix(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def slerp(a, b, f):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = float(np.dot(a, b))
    if d < 0:
        b, d = -b, -d
    if d > 0.9995:
        q = a + (b - a) * f
    else:
        th = math.acos(d)
        q = (math.sin((1 - f) * th) * a + math.sin(f * th) * b) / math.sin(th)
    return q / np.linalg.norm(q)


class Glb:
    def __init__(self, path):
        b = Path(path).read_bytes()
        if b[:4] != b"glTF" or struct.unpack_from("<I", b, 4)[0] != 2:
            sys.exit(f"{path}: not a binary glTF 2")
        off, chunks = 12, {}
        while off + 8 <= len(b):
            n, kind = struct.unpack_from("<I4s", b, off)
            chunks[kind] = b[off + 8:off + 8 + n]
            off += 8 + n
        self.js, self.bin = json.loads(chunks[b"JSON"]), chunks.get(b"BIN\x00", b"")
        self.nodes = self.js["nodes"]
        self.parent = {c: i for i, nd in enumerate(self.nodes) for c in nd.get("children", [])}
        self.order = []   # nodes, parents first
        for r in self.js["scenes"][self.js.get("scene", 0)]["nodes"]:
            self._walk(r)

    def _walk(self, i):
        self.order.append(i)
        for c in self.nodes[i].get("children", []):
            self._walk(c)

    def view(self, i):
        bv = self.js["bufferViews"][i]
        return self.bin[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]

    def accessor(self, i):
        a = self.js["accessors"][i]
        width, dt = KINDS[a["type"]], np.dtype(TYPES[a["componentType"]])
        bv = self.js["bufferViews"][a["bufferView"]]
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", 0) or width * dt.itemsize
        raw = np.frombuffer(self.bin, np.uint8, offset=start, count=stride * (a["count"] - 1) + width * dt.itemsize)
        rows = np.lib.stride_tricks.as_strided(raw, (a["count"], width * dt.itemsize), (stride, 1))
        out = np.frombuffer(rows.copy().tobytes(), dt).reshape(a["count"], width)
        if a.get("normalized"):
            return out.astype(np.float64) / float(np.iinfo(dt).max)
        return out if dt.kind in "ui" else out.astype(np.float64)

    def local(self, i, over=None):
        n = self.nodes[i]
        o = (over or {}).get(i, {})
        if "matrix" in n and not o:
            return np.array(n["matrix"], np.float64).reshape(4, 4).T
        m = np.eye(4)
        m[:3, :3] = quat_matrix(o.get("rotation", n.get("rotation", [0, 0, 0, 1]))) @ np.diag(
            o.get("scale", n.get("scale", [1, 1, 1])))
        m[:3, 3] = o.get("translation", n.get("translation", [0, 0, 0]))
        return m

    def globals(self, over=None):
        g = {}
        for i in self.order:
            p = self.parent.get(i)
            g[i] = (g[p] if p is not None else np.eye(4)) @ self.local(i, over)
        return g

    def clips(self):
        out = []
        for a in self.js.get("animations", []):
            chans = []
            for c in a["channels"]:
                s = a["samplers"][c["sampler"]]
                times = self.accessor(s["input"]).ravel()
                vals = self.accessor(s["output"])
                if s.get("interpolation") == "CUBICSPLINE":   # (in-tangent, value, out-tangent) per key: keep the values
                    vals = vals.reshape(len(times), 3, -1)[:, 1]
                chans.append((c["target"]["node"], c["target"]["path"], times, vals, s.get("interpolation", "LINEAR")))
            name = a.get("name", f"clip{len(out)}").split("|")[-1]
            out.append({"name": name, "duration": max(float(c[2][-1]) for c in chans), "channels": chans})
        return out

    @staticmethod
    def sample(clip, t):
        over = {}
        for node, path, times, vals, interp in clip["channels"]:
            if path not in ("translation", "rotation", "scale"):
                continue
            k = int(np.searchsorted(times, t, side="right")) - 1
            if k < 0:
                v = vals[0]
            elif k >= len(times) - 1 or interp == "STEP":
                v = vals[min(k, len(times) - 1)]
            else:
                f = (t - times[k]) / max(times[k + 1] - times[k], 1e-9)
                v = slerp(vals[k], vals[k + 1], f) if path == "rotation" else vals[k] + (vals[k + 1] - vals[k]) * f
            over.setdefault(node, {})[path] = np.asarray(v, float)
        return over


def skinned_mesh(g):
    """Textured skinned triangles (outline shells and untextured parts dropped): pos, normals, uv (mesh space), joint
    node ids (N,4), weights (N,4), triangles, and the skin's inverse bind matrices by node id."""
    js = g.js
    pos, nrm, uv, jn, wt, tris = [], [], [], [], [], []
    ibm = {}
    for i, nd in enumerate(g.nodes):
        if "mesh" not in nd or "skin" not in nd:
            continue
        skin = js["skins"][nd["skin"]]
        joints = skin["joints"]
        mats = g.accessor(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
        ibm.update({j: m for j, m in zip(joints, mats)})
        for prim in js["meshes"][nd["mesh"]]["primitives"]:
            at = prim["attributes"]
            mat = js["materials"][prim["material"]] if "material" in prim else {}
            if mat.get("name") == OUTLINE or "TEXCOORD_0" not in at or prim.get("mode", 4) != 4:
                continue
            base = sum(len(p) for p in pos)
            p = g.accessor(at["POSITION"])
            pos.append(p)
            nrm.append(g.accessor(at["NORMAL"]) if "NORMAL" in at else np.zeros_like(p))
            uv.append(g.accessor(at["TEXCOORD_0"]))
            jn.append(np.asarray(joints)[g.accessor(at["JOINTS_0"]).astype(np.int64)])
            wt.append(g.accessor(at["WEIGHTS_0"]).astype(np.float64))
            idx = g.accessor(prim["indices"]).ravel().astype(np.int64) if "indices" in prim else np.arange(len(p))
            tris.append(idx[:len(idx) // 3 * 3].reshape(-1, 3) + base)
    if not pos:
        sys.exit("no textured skinned triangles")
    w = np.concatenate(wt)
    w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
    return {"pos": np.concatenate(pos), "nrm": np.concatenate(nrm), "uv": np.concatenate(uv),
            "joints": np.concatenate(jn), "weights": w, "tris": np.concatenate(tris), "ibm": ibm}


def keep_joints(g, mesh, cap, clips):
    """The joints that become DW1 bones (at most `cap`): every joint that carries skin weight; then, until `cap`
    remain, the one whose geometry would stray least from where the glTF puts it if it moved rigidly with its kept
    parent instead (sampled over the clips, measured from the idle pose) is merged into that parent, left and right
    together. (Merging by skin weight alone merged Infermon's elbows and knees, which bend in every clip.) Returns
    (kept nodes in tree order, map node -> kept node that takes its weight)."""
    infl = {}
    for j, w in zip(mesh["joints"].ravel(), mesh["weights"].ravel()):
        infl[int(j)] = infl.get(int(j), 0.0) + float(w)
    kept = [j for j in g.order if infl.get(j, 0) > 1e-3]

    def up(j, s):   # nearest ancestor in s (or None)
        p = g.parent.get(j)
        while p is not None and p not in s:
            p = g.parent.get(p)
        return p
    top = kept[0]

    def mirror(j):   # the other side's joint: J_kata1_L_011 <-> J_kata1_R_021 (names without the running number)
        base = re.sub(r"_\d+$", "", g.nodes[j].get("name", ""))
        other = re.sub(r"_L(?=\d*$)|_R(?=\d*$)", lambda m: "_R" if m.group(0) == "_L" else "_L", base)
        return next((k for k in kept if k != j and re.sub(r"_\d+$", "", g.nodes[k].get("name", "")) == other), None)

    # each joint's vertices (largest weight) at the idle pose, and every joint's motion from the idle pose per frame
    idle = next((c for c in clips if c["name"].endswith("bn01")), clips[0] if clips else None)
    g0 = g.globals(g.sample(idle, 0.0)) if idle else g.globals()
    frames = [g.globals(g.sample(c, c["duration"] * f / 7)) for c in clips if c["duration"] < 10 for f in range(8)]
    main = mesh["joints"][np.arange(len(mesh["joints"])), mesh["weights"].argmax(1)].astype(int)
    pos = np.c_[mesh["pos"], np.ones(len(mesh["pos"]))]
    at_idle = {}
    for j in kept:
        sel = main == j
        if sel.any():
            at_idle[j] = (pos[sel] @ (g0[j] @ mesh["ibm"][j]).T)   # rows: idle positions (homogeneous)
    inv0 = {j: np.linalg.inv(g0[j]) for j in g.order}
    group = {j: [j] for j in kept}   # kept joint -> original joints whose vertices it carries

    def cost(j, p):   # largest stray of j's vertices (and those it carries) moving with p instead of j
        pts = [at_idle[x] for x in group[j] if x in at_idle]
        if not pts:
            return 0.0
        pts = np.concatenate(pts)
        worst = 0.0
        for gl in frames:
            mj, mp = gl[j] @ inv0[j], gl[p] @ inv0[p]
            worst = max(worst, float(np.abs(pts @ (mj - mp).T)[:, :3].max()))
        return worst
    kp = {j: up(j, set(kept)) for j in kept}   # each kept joint's kept parent (the glTF tree, changed by merges)
    alias = {}                                 # a top joint merged into its child -> that child

    def merge(x, into):
        group[into] += group.pop(x)
        for c in kept:
            if kp[c] == x and c != into:
                kp[c] = into
        kept.remove(x)
    # the top body joint and a kept child at about the same place are one body: a seam between them cuts the body
    # through its middle and every tilt of the child opens it (Infermon's centre and belly, 6 units apart: gaps of
    # 50-97 units in its emotes, user playtest). The top merges into that child, which becomes the top.
    pts = np.concatenate(list(at_idle.values()))[:, :3] if at_idle else np.zeros((1, 3))
    size = float(np.ptp(pts[:, 1])) or 1.0
    while True:
        near = [c for c in kept if kp[c] == top and
                np.linalg.norm(g0[c][:3, 3] - g0[top][:3, 3]) < TOP_MERGE * size]
        if not near:
            break
        c = min(near, key=lambda c: np.linalg.norm(g0[c][:3, 3] - g0[top][:3, 3]))
        kp[c] = None
        merge(top, c)
        alias[top] = c
        top = c
    while len(kept) > cap:
        j = min((k for k in kept if k != top and kp[k] is not None), key=lambda k: cost(k, kp[k]))
        for x in [j] + ([m] if (m := mirror(j)) is not None else []):   # both sides go together
            if x in kept:
                merge(x, kp[x])
    s = set(kept)

    def owner(j):   # the kept joint that carries j's vertices
        while j is not None and j not in s:
            j = alias[j] if j in alias else g.parent.get(j)
        return j if j is not None else top
    to = {j: owner(j) for j in set(int(x) for x in mesh["joints"].ravel()) | s}
    order = []   # depth first, children in tree order (parents before children, as the glTF tree's own order)

    def visit(j):
        order.append(j)
        for c in kept:
            if kp[c] == j:
                visit(c)
    for r in [j for j in kept if kp[j] is None]:
        visit(r)
    return order, to, {j: kp[j] for j in order}


class Source:
    """A GLB as dw1_new_species.py reads a DW2 Digimon: .n bones, .parents(), .bones (rigid parts: verts in DW2-scaled
    units, normals x4096, triangles with uv and palette row), .track(clip index) -> per-frame DW1 bone rows."""

    def __init__(self, path, cap, height, tris=None, palettes=None):
        self.g = Glb(path)
        self.name = Path(path).stem.capitalize()
        mesh0 = skinned_mesh(self.g)
        want = cap
        for _ in range(4):   # a kept joint can end up with no triangles (no DW1 part): keep more joints and redo
            self._build(mesh0, want, height, tris)
            if self.n >= cap or want >= len({int(j) for j in mesh0["joints"].ravel()}):
                break
            want += cap - self.n
        self.bones = self._parts(palettes)

    def _hinge_bones(self, mesh, acc, gl0):
        """Each triangle's bone, cut at hinge planes: walking down the kept tree from the shallowest bone the
        triangle's corners are weighted to, it moves into a child bone when its centre lies past the plane through
        the child's joint, square to the parent-to-child direction. Seams then lie at the joints, so a bend pivots
        about the seam instead of tearing a segment open (by weight alone, Infermon's foot part took the lower third
        of its leg: a seam 60 units from the joint, user playtest)."""
        g = self.g
        pos = np.c_[mesh["pos"], np.ones(len(mesh["pos"]))]
        idle = np.zeros((len(pos), 3))   # full skinning at the idle pose, glTF space
        for c in range(mesh["joints"].shape[1]):
            for j in np.unique(mesh["joints"][:, c]):
                sel = mesh["joints"][:, c] == j
                idle[sel] += mesh["weights"][sel, c:c + 1] * (pos[sel] @ (gl0[int(j)] @ mesh["ibm"][int(j)]).T)[:, :3]
        piv = np.array([gl0[j][:3, 3] for j in self.kept])
        parent = []
        for j in self.kept:
            p = self._kept_parent(j)
            parent.append(self.kept.index(p) if p is not None else -1)
        depth = []
        for k in range(len(self.kept)):
            n, p = 0, parent[k]
            while p >= 0:
                n, p = n + 1, parent[p]
            depth.append(n)
        # each bone's outgoing direction: towards its own vertices (the most weight), else its children's joints
        main = acc.argmax(1)
        out_dir = []
        for k in range(len(self.kept)):
            own = idle[main == k]
            kids = [piv[c] for c in range(len(self.kept)) if parent[c] == k]
            tgt = own.mean(0) if len(own) else (np.mean(kids, 0) if kids else piv[k])
            out_dir.append(tgt - piv[k])

        def unit(v):
            n = np.linalg.norm(v)
            return v / n if n > 1e-9 else None
        # the cut at child k's joint: square to the bisector of the incoming and outgoing directions (a folded joint
        # like Diaboromon's knees bends its shin back past a cut square to the thigh)
        normal = []
        for k in range(len(self.kept)):
            p = parent[k]
            din = unit(piv[k] - piv[p]) if p >= 0 else None
            dout = unit(out_dir[k])
            normal.append(None if din is None or dout is None else unit(din + dout))
        out = []
        for t in mesh["tris"]:
            w = acc[t].sum(0)
            cand = [k for k in np.nonzero(w > 0.05 * w.sum())[0]]
            centre = idle[t].mean(0)
            cur = min(cand, key=lambda k: (depth[k], -w[k]))
            while True:
                def anc(k):   # nearest candidate ancestor
                    p = parent[k]
                    while p >= 0 and p not in cand:
                        p = parent[p]
                    return p
                kids = [k for k in cand if anc(k) == cur]
                past = []
                for k in kids:
                    if normal[k] is None:   # joints at one place (centre and belly), or folded flat: by weight
                        if w[k] >= w[cur]:
                            past.append(k)
                    elif np.dot(centre - piv[k], normal[k]) > 0:
                        past.append(k)
                if not past:
                    break
                cur = max(past, key=lambda k: w[k])
            out.append(int(cur))
        return out

    def _build(self, mesh, cap, height, tris):
        g = self.g
        self.kept, to, self.kparent = keep_joints(g, mesh, cap, g.clips())
        kidx = {j: k for k, j in enumerate(self.kept)}
        # the vertex's bone: the kept joint with the most weight once merged joints hand theirs up
        acc = np.zeros((len(mesh["pos"]), len(self.kept)))
        for c in range(mesh["joints"].shape[1]):
            np.add.at(acc, (np.arange(len(acc)), [kidx[to[int(j)]] for j in mesh["joints"][:, c]]), mesh["weights"][:, c])
        vbone = acc.argmax(1)
        self.input_tris = len(mesh["tris"])
        if tris and len(mesh["tris"]) > tris:   # fewer triangles (mesh_decimate.py): the DW1 bones are the groups
            import mesh_decimate as MD   # (never merged across), texture detail weighs what to keep
            tex = np.asarray(self.texture_image())
            w = MD.texture_weights(mesh["uv"], mesh["tris"], tex)
            # every bone keeps a share of its triangles: Diaboromon's smooth hand plates went from 44 triangles to 4
            # and the claws sat on a sliver (user playtest); weights cannot protect them (a flat part costs nothing to
            # collapse), so the decimation stops at each bone's floor
            tgroup = np.array([np.bincount(vbone[t]).argmax() for t in mesh["tris"]])
            n_in = np.bincount(tgroup, minlength=len(self.kept))
            floor = np.minimum(n_in, np.maximum(MIN_PART_TRIS, MIN_PART_SHARE * n_in)).astype(int)
            if SMALL_PART_SHARE:   # small detailed parts (Infermon's foot cups: a ring with spikes, 47-51 triangles,
                # went to 9-12 and lay flat, the spikes hanging loose; user playtest): the big body gives them up
                small = n_in <= SMALL_PART
                floor[small] = np.maximum(floor[small], np.round(SMALL_PART_SHARE * n_in[small])).astype(int)
            d = MD.decimate(mesh["pos"], mesh["tris"], tris, uv=mesh["uv"], groups=vbone, normals=mesh["nrm"],
                            weights=w, min_group_tris={g_: int(f) for g_, f in enumerate(floor)}, **DECIMATE)
            src = d["source"]
            mesh = {**mesh, "pos": d["pos"], "uv": d["uv"], "nrm": d["normals"] if d.get("normals") is not None
                    else mesh["nrm"][src], "tris": d["tris"], "joints": mesh["joints"][src], "weights": mesh["weights"][src]}
            vbone, acc = np.asarray(d["groups"]), acc[src]
        self.clip_list = g.clips()
        rest = g.globals()
        idle = self.clip_index("bn01")
        w0 = g.globals(g.sample(self.clip_list[idle], 0.0)) if idle is not None else rest
        # scale at the idle pose lives in the parts' vertices (a clip-long constant like Infermon's 1.5 then costs no
        # scale channels); the DW1 bones carry only scale relative to it
        self.rest_scale = {j: np.linalg.norm(w0[j][:3, :3], axis=0) for j in self.kept}
        tb = self._hinge_bones(mesh, acc, w0)
        used = sorted(set(tb))
        if len(used) < len(self.kept):   # a kept joint whose triangles all went to others: no bone (DW1 bones are parts)
            tb = [used.index(b) for b in tb]
            self.kept = [self.kept[i] for i in used]
            self.rest_scale = {j: self.rest_scale[j] for j in self.kept}
        self.mesh, self.tri_bone = mesh, np.array(tb)
        # size: the idle (or first) clip's first frame, glTF units; DW1 gets `height` units from top to bottom
        pts = []
        for k, j in enumerate(self.kept):
            sel = mesh["tris"][self.tri_bone == k].ravel()
            if len(sel):
                v = np.c_[mesh["pos"][sel], np.ones(len(sel))] @ (w0[j] @ mesh["ibm"][j]).T
                pts.append(v[:, :3])
        pts = np.concatenate(pts)
        self.k = height / max(pts[:, 1].max() - min(0.0, pts[:, 1].min()), 1e-9)
        self.n = len(self.kept)
        kidx = {j: k for k, j in enumerate(self.kept)}   # again: empty bones may have gone
        self._parents = [kidx[p] if (p := self._kept_parent(j)) is not None else -1 for j in self.kept]

    def _kept_parent(self, j):
        """The nearest kept ancestor in keep_joints' tree (a joint dropped later, without triangles, is skipped)."""
        s = set(self.kept)
        p = self.kparent.get(j)
        while p is not None and p not in s:
            p = self.kparent.get(p)
        return p

    def parents(self):
        return self._parents

    def clip_index(self, name):
        return next((i for i, c in enumerate(self.clip_list) if c["name"].endswith(name)), None)

    def _bone_frame(self, j, gl):
        """DW1 world matrix (3x3 rotation, translation in DW1 units) of kept joint j for glTF globals gl: axes turned,
        scale divided by the rest scale (it lives in the parts' vertices)."""
        a = FLIP @ gl[j][:3, :3] @ FLIP / self.rest_scale[j]
        return a, FLIP @ gl[j][:3, 3] * self.k

    def idle_pose(self):
        """Every vertex where the glTF's own skinning puts it at the idle clip's first frame (all its joints, by
        weight), and its normal: DW1 axes and units."""
        g, mesh = self.g, self.mesh
        idle = self.clip_index("bn01")
        gl = g.globals(g.sample(self.clip_list[idle], 0.0)) if idle is not None else g.globals()
        pos = np.c_[mesh["pos"], np.ones(len(mesh["pos"]))]
        p, n = np.zeros((len(pos), 3)), np.zeros((len(pos), 3))
        for c in range(mesh["joints"].shape[1]):
            for j in np.unique(mesh["joints"][:, c]):
                sel = mesh["joints"][:, c] == j
                m = gl[int(j)] @ mesh["ibm"][int(j)]
                w = mesh["weights"][sel, c:c + 1]
                p[sel] += w * (pos[sel] @ m.T)[:, :3]
                n[sel] += w * (mesh["nrm"][sel] @ np.linalg.inv(m[:3, :3]))
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        return (p @ FLIP.T) * self.k, n @ FLIP.T, gl

    def _parts(self, palettes):
        # Each vertex is placed where the skinning puts it at the idle pose, then fixed to its bone's frame there.
        # (Through its bone's inverse bind matrix instead, the geometry of merged joints sat in the bind pose:
        # Infermon's elbows and knees straight while the next bone hung from the bent knee, its eyes elsewhere.)
        mesh = self.mesh
        world_p, world_n, gl0 = self.idle_pose()
        # eyes (geometry of joints named *eye*) inside sockets vanish in the PS1's painter's sort (no depth buffer;
        # 16-unit depth buckets, the first-linked primitive of a bucket drawn last): each eye moves EYE_PUSH units as
        # a whole along its average facing, and is linked first in its part. (Pushed along each vertex's own normal,
        # the small round eyes swelled and stuck out of the face: user playtest.)
        main = mesh["joints"][np.arange(len(mesh["joints"])), mesh["weights"].argmax(1)]
        eye_v = np.array(["eye" in self.g.nodes[int(j)].get("name", "").lower() for j in main])
        world_p = world_p.copy()
        eyes = []   # (centre, facing, radius) of each eye after the push
        for j in np.unique(main[eye_v]):
            sel = main == j
            d = world_n[sel].sum(0)
            if np.linalg.norm(d) > 1e-9:
                world_p[sel] += d / np.linalg.norm(d) * EYE_PUSH
                c = world_p[sel].mean(0)
                eyes.append((c, d / np.linalg.norm(d), np.linalg.norm(world_p[sel] - c, axis=1).max()))

        def link_rank(t):   # eyes link first (drawn last in their depth bucket), and with EYE_RIM the mask faces in
            # front of an eye's centre before them: drawn over the eye they show it through the socket only, where
            # drawn under it the eye stuck out over the rim from the side (user playtest: eyes popping out)
            v = mesh["tris"][t]
            if eye_v[v].all():
                return 1
            if EYE_RIM:
                m = world_p[v].mean(0)
                for c, d, r in eyes:
                    if np.linalg.norm(m - c) < EYE_RIM * r and np.dot(m - c, d) > EYE_RIM_DEPTH * r:
                        return 0
            return 2
        bones = []
        for k, j in enumerate(self.kept):
            a0, t0 = self._bone_frame(j, gl0)
            ia = np.linalg.inv(a0)
            tris = np.nonzero(self.tri_bone == k)[0]
            tris = sorted(tris, key=link_rank)   # eyes first (stable), see link_rank
            local, verts, norms, prims = {}, [], [], []
            for t in tris:
                corners = []
                for v in mesh["tris"][t]:
                    if v not in local:
                        local[v] = len(verts)
                        verts.append(tuple(float(c) * A.SCALE for c in ia @ (world_p[v] - t0)))
                        n = a0.T @ world_n[v]
                        n = n / (np.linalg.norm(n) or 1)
                        norms.append(tuple(int(round(c * 4096)) for c in n))
                    corners.append(local[v])
                # DW1 draws a triangle only when cross(v1 - v0, v2 - v0) . normal < 0 (dw1_species_rigid.py); glTF's
                # front faces wind the other way (the axis turn is a rotation), so every triangle is reversed. The
                # winding decides, not the vertex normals: decimation leaves some thin-part triangles whose carried
                # normals point inwards (Infermon 23 of 599, none before), and turning those by their normals hid
                # leg sides from outside: legs paper-thin or gone from some angles (user playtest). A triangle whose
                # normals disagree with its winding also gets the other side (the source may be double-sided there).
                p = [np.array(verts[c]) for c in corners]
                nsum = sum(np.array(norms[c], float) for c in corners)
                agree = np.dot(np.cross(p[1] - p[0], p[2] - p[0]), nsum) > 0
                if FACING_BY_NORMALS:   # the old rule, kept for comparisons
                    c = [corners[0], corners[2], corners[1]] if agree else list(corners)
                    prims.append({"v": c, "n": list(c), "tri": int(t), "clut": 0})
                    continue
                prims.append({"v": [corners[0], corners[2], corners[1]], "n": [corners[0], corners[2], corners[1]],
                              "tri": int(t), "clut": 0})
                if not agree:
                    prims.append({"v": list(corners), "n": list(corners), "tri": int(t), "clut": 0})
            inv = {c: v for v, c in local.items()}
            for p in prims:   # texel coordinates in the 256 x 128 slot
                p["uv"] = []
                for c in p["v"]:
                    u, v = mesh["uv"][inv[c]]
                    p["uv"].append((int(min(255, max(0, round(u * 256 - 0.5)))), int(min(127, max(0, round(v * 128 - 0.5))))))
                if palettes is not None:
                    p["clut"] = int(palettes[p["tri"]])
            bones.append({"verts": verts, "norms": norms, "quads": [], "tris": prims})
        return bones

    def track(self, clip, frames=None):
        """Per frame (FPS), per kept bone: [sx, sy, sz (4096 = 1), rx, ry, rz (DW1 units), tx, ty, tz (DW1 units)]
        relative to its parent bone (bone 0, the DW1 root, sits at the origin); Euler angles made continuous.
        Every bone but the top one keeps its idle offset from its parent: a joint merged away between them (an elbow)
        still bends in the glTF, which would move the child off the rigid parent's end (a gap of up to 140 units in
        Infermon's legs, user playtest); the parts then stay joined and the merged joint does not bend."""
        if clip is not None and not hasattr(self, "_idle_t"):
            self._idle_t = None
            idle = self.clip_index("bn01")
            self._idle_t = [r[6:9] for r in self.track(idle, 2)[0]] if idle is not None else None
        c = self.clip_list[clip]
        n = frames or max(2, int(round(c["duration"] * FPS)) + 1)
        out = []
        for f in range(n):
            gl = self.g.globals(self.g.sample(c, c["duration"] * f / (n - 1)))
            world = []
            for k, j in enumerate(self.kept):   # DW1 scale words are s16 at 4096 = 1 (under 8x): a bone shrunk to
                a, t = self._bone_frame(j, gl)   # nothing (Infermon pulls its legs in to 2 %, the feet grow 50x back)
                s = np.linalg.norm(a, axis=0)    # stops at SHRINK, and no bone gets over GROW x its parent's scale
                p = self._parents[k] if hasattr(self, "_parents") else -1
                top = GROW * float(np.linalg.norm(world[p][0], axis=0).min()) if p >= 0 else 1 / SHRINK
                world.append((a * (np.clip(s, SHRINK, top) / np.maximum(s, 1e-9)), t))
            row = []
            for k in range(self.n):
                a, t = world[k]
                p = self._parents[k]
                if p >= 0:
                    pa, pt = world[p]
                    ia = np.linalg.inv(pa)
                    a, t = ia @ a, ia @ (t - pt)
                    if self._idle_t is not None:
                        t = np.array(self._idle_t[k], float)
                row.append(A.decompose_f(a.tolist(), [float(x) for x in t]))
            out.append(row)
        A.unwrap_euler(out)
        return out

    def joint_positions(self, clip, joints, frames=None):
        """Per frame (as track): DW1 world positions (DW1 units) of kept bones `joints` (indices into .kept), where
        the glTF's own animation puts them (dw1_new_species.foot_ik plants the converted feet there)."""
        c = self.clip_list[clip]
        n = frames or max(2, int(round(c["duration"] * FPS)) + 1)
        out = []
        for f in range(n):
            gl = self.g.globals(self.g.sample(c, c["duration"] * f / (n - 1)))
            out.append([self._bone_frame(self.kept[k], gl)[1] for k in joints])
        return out

    def ground(self, clip, frames=None):
        """Per frame (as track): the lowest point of the glTF's own skinning (all joints, by weight), DW1 units below
        the origin (y down). The rigid parts reach lower or higher once merged joints stop bending (dw1_new_species
        moves the body to match this)."""
        c, mesh = self.clip_list[clip], self.mesh
        n = frames or max(2, int(round(c["duration"] * FPS)) + 1)
        pos = np.c_[mesh["pos"], np.ones(len(mesh["pos"]))]
        out = []
        for f in range(n):
            gl = self.g.globals(self.g.sample(c, c["duration"] * f / (n - 1)))
            y = np.zeros(len(pos))
            for k in range(mesh["joints"].shape[1]):
                for j in np.unique(mesh["joints"][:, k]):
                    sel = mesh["joints"][:, k] == j
                    y[sel] += mesh["weights"][sel, k] * (pos[sel] @ (gl[int(j)] @ mesh["ibm"][int(j)])[1])
            out.append(float(-y.min() * self.k))
        return out

    def strike(self, clip):
        """Where in a clip (0..1) its joints move fastest: the strike of an attack."""
        if not hasattr(self, "_strikes"):
            self._strikes = {}
        if clip not in self._strikes:
            self._strikes[clip] = self._strike(clip)
        return self._strikes[clip]

    def _strike(self, clip):
        c = self.clip_list[clip]
        n = max(2, int(round(c["duration"] * FPS)) + 1)
        pts = np.array([[self.g.globals(self.g.sample(c, c["duration"] * f / (n - 1)))[j][:3, 3] for j in self.kept]
                        for f in range(n)])
        speed = np.linalg.norm(np.diff(pts, axis=0), axis=2).sum(1)
        return (int(speed.argmax()) + 1) / (n - 1)

    def texture(self, base_tim, build=None):
        """The DW1 texture slot (a Tim like the template's: 256 x 128, 4-bit, 16 CLUT rows) and {row: row}; sets every
        triangle's palette row. build(img, tri_uvs) -> {index, words, tri_palette} (tex_palettes.py); without it, one
        16-colour palette by median cut."""
        import tim as T
        img = np.asarray(self.texture_image().resize((256, 128), Image.LANCZOS), np.float64)
        prims = [p for b in self.bones for p in b["tris"]]
        uv = self.mesh["uv"]
        tri_uvs = [[(float(u) * 256, float(v) * 128) for u, v in uv[self.mesh["tris"][p["tri"]]]] for p in prims]
        if build:
            r = build(img.astype(np.uint8), tri_uvs)
            index, words, rows = np.asarray(r["index"]), r["words"], r["tri_palette"]
        else:
            import dw1_species_rigid as R
            px = img.reshape(-1, 3)
            pal = R.median_cut(px, 16)
            index = R.nearest(px, pal)[0].reshape(128, 256)
            words, rows = [[R.to5(c) for c in pal] + [0x8000] * (16 - len(pal))], [0] * len(prims)
        for p, r in zip(prims, rows):
            p["clut"] = int(r)
        flat = index.ravel().astype(np.uint8)
        image = bytes(int(flat[i]) | (int(flat[i + 1]) << 4) for i in range(0, len(flat), 2))
        words = [list(w) for w in words] + [list(words[0])] * (16 - len(words))
        clut = b"".join(struct.pack("<16H", *w) for w in words)
        return T.Tim(0, base_tim.image_rect, image, base_tim.clut_rect[:2] + (16, 16), clut, base_tim.flag_bits), \
            {r: r for r in range(16)}

    def texture_image(self):
        js = self.g.js
        for m in js["materials"]:
            pbr = m.get("pbrMetallicRoughness", {})
            if m.get("name") != OUTLINE and "baseColorTexture" in pbr:
                src = js["textures"][pbr["baseColorTexture"]["index"]]["source"]
                return Image.open(io.BytesIO(self.g.view(js["images"][src]["bufferView"]))).convert("RGB")
        sys.exit("no base-colour texture")


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit("usage: glb_skin.py <model.glb> [--bones N]")
    cap = int(a[a.index("--bones") + 1]) if "--bones" in a else 27
    s = Source(a[0], cap, 300)
    names = [s.g.nodes[j].get("name", "?") for j in s.kept]
    print(f"{s.name}: {len(s.mesh['tris'])} triangles, {s.n} bones (cap {cap}), k {s.k:.1f} DW1 units per glTF unit")
    for k, (nm, p) in enumerate(zip(names, s.parents())):
        print(f"  {k + 1:2} {nm:22} parent {p + 1:2}  {len(s.bones[k]['tris']):4} triangles")
    for i, c in enumerate(s.clip_list):
        print(f"  clip {i:2} {c['name']:10} {c['duration']:.2f} s")


if __name__ == "__main__":
    main()
