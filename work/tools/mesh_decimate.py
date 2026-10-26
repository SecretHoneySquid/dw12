# Attribute-aware triangle decimation (Garland-Heckbert quadrics, endpoint edge collapses that keep UV seams, open borders and bone-group borders); CLI decimates a skinned glTF and renders a before/after preview.
#   python mesh_decimate.py <model.glb> <target triangles> <out.png> [--detail 16] [--<decimate option> value|none ...]
# The CLI drops the inverted-hull outline ("MTR_line01"), poses the mesh by its skin's rest pose, gives each vertex the
# joint with its largest weight as its group, weights triangles by texture detail (texture_weights), decimates and
# writes front / side views (before | after | after with edges) to out.png (a bare file name goes to
# work/out/decimate/). The model is data: only parsed here (numpy, PIL), never run.
import heapq
import io
import json
import struct
import sys
from pathlib import Path

import numpy as np

TYPES = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8, 5122: np.int16, 5120: np.int8}
BORDER, SEAM, GROUP, COMPLEX = 1, 2, 4, 8   # kinds of special edge (an edge whose line must be kept)
FREE, CHAIN, LOCKED, STUCK = 0, 1, 2, 3     # a vertex: collapses anywhere / along its 2 special edges / at a penalty / never


def _weld(pos, uv, groups, normals, hard_angle, tol):
    """Input vertices -> position vertices (same place within tol and same group: the topology) and wedges (also the
    same UV and, if hard_angle is set, a normal within hard_angle degrees: the corners a seam splits)."""
    q = np.round((pos - pos.min(0)) / tol).astype(np.int64)
    pid = np.unique(np.c_[q, groups], axis=0, return_inverse=True)[1].ravel()
    key = pid[:, None] if uv is None else np.c_[pid, np.round(uv * 1e7).astype(np.int64)]
    wid = np.unique(key, axis=0, return_inverse=True)[1].ravel()
    if normals is not None and hard_angle is not None:
        nn = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-30)
        cos, reps, new = np.cos(np.radians(hard_angle)), {}, np.empty(len(pos), np.int64)
        for i in range(len(pos)):
            for k, rep in reps.setdefault(wid[i], []):
                if nn[i] @ rep >= cos:
                    new[i] = k
                    break
            else:
                new[i] = i                                 # a new wedge; ids are compacted below
                reps[wid[i]].append((i, nn[i]))
        wid = np.unique(new, return_inverse=True)[1].ravel()
    return pid, wid


def _plane_quadrics(a, n, w):
    """Garland-Heckbert quadric (4x4, weight w) of the plane through a (k, 3) with unit normal n."""
    pl = np.c_[n, -(n * a).sum(1)]
    return w[:, None, None] * pl[:, :, None] * pl[:, None, :]


def _uv_quadrics(a, b, c, sa, sb, sc, w, scale):
    """Hoppe's attribute quadric (6x6 over x = (p, u, v, 1), weight w) per triangle: the squared difference between
    a corner's UV (times scale) and the triangle's own linear UV map evaluated at p."""
    n = np.cross(b - a, c - a)
    m = np.stack([b - a, c - a, n], 1)
    rhs = np.stack([sb - sa, sc - sa, np.zeros_like(sa)], 1)   # (k, 3, 2)
    with np.errstate(all="ignore"):
        g = np.linalg.solve(m + np.eye(3) * 1e-30, rhs)        # (k, 3, 2): UV gradient, in the plane
    g[~np.isfinite(g)] = 0
    q = np.zeros((len(a), 6, 6))
    for k in range(2):
        r = np.zeros((len(a), 6))
        r[:, :3], r[:, 3 + k], r[:, 5] = g[:, :, k], -1, sa[:, k] - (g[:, :, k] * a).sum(1)
        r *= scale
        q += w[:, None, None] * r[:, :, None] * r[:, None, :]
    return q


def decimate(pos, tris, target, uv=None, groups=None, normals=None, weights=None, uv_weight=1.0, border_weight=16.0,
             crease_angle=40.0, hard_angle=45.0, min_cos=0.2, relax=10.0, area_weighted=True, facing=(0.0, -0.5),
             min_group_tris=None):
    """Collapse edges of a triangle mesh until it has <= target triangles (or nothing more may collapse).
    pos (N, 3), tris (M, 3), uv (N, 2) / groups (N,) / normals (N, 3) or None. Every collapse moves one vertex onto a
    neighbour (positions, UVs, normals are never invented), so the result is a subset of the input vertices:
    dict(pos, uv, normals, groups, tris, source) where source[i] is the input vertex output vertex i came from.
    Vertices of different groups never merge. Open borders, UV seams, hard edges (normals > hard_angle apart) and
    group borders are 'special' edges, held by constraint planes: a vertex on one slides along it; moving a vertex
    off its line, or one where lines meet or end, costs relax times its error (relax=inf: never). Collapses that flip
    a face (cosine < min_cos) or its UVs, would need a UV corner from across a seam, or break the topology (link
    condition, non-manifold spots) are refused. Creases sharper than crease_angle get constraint planes too.
    weights (M,): optional importance per input triangle (texture_weights() makes some). area_weighted: each face's
    plane counts by its area (classic Garland-Heckbert), else once. facing (needs normals; None: off): also refuse a
    face whose cosine to its corners' input normals would drop below this (from above it), against slow drift; a
    tuple is tried in order, the next value only once the previous one leaves nothing to collapse.
    min_group_tris: {group: n}: no collapse takes a group below n triangles (a triangle counts for the group most of
    its corners have); weights cannot protect a flat part, whose collapses cost nothing."""
    pos, tris = np.asarray(pos, np.float64), np.asarray(tris, np.int64).reshape(-1, 3)
    uv = None if uv is None else np.asarray(uv, np.float64)
    normals = None if normals is None else np.asarray(normals, np.float64)
    n = len(pos)
    groups = np.zeros(n, np.int64) if groups is None else np.asarray(groups).astype(np.int64)
    lo, hi = pos.min(0), pos.max(0)
    unit = (pos - (lo + hi) / 2) / max(np.linalg.norm(hi - lo), 1e-30)   # errors are measured at diagonal = 1
    pid, wid = _weld(unit, uv, groups, normals, hard_angle, 1e-6)
    nw, npos = wid.max() + 1, pid.max() + 1
    src = np.full(nw, n)
    np.minimum.at(src, wid, np.arange(n))       # each wedge's first input vertex
    wp = pid[src]                               # wedge -> position vertex
    pp = np.zeros((npos, 3))
    pp[wp] = unit[src]
    pg = np.zeros(npos, np.int64)
    pg[wp] = groups[src]
    wuv = uv[src] if uv is not None else None
    wnor = normals[src] if normals is not None else None

    T = wid[tris]
    tp = wp[T]
    keep = (tp[:, 0] != tp[:, 1]) & (tp[:, 1] != tp[:, 2]) & (tp[:, 2] != tp[:, 0])
    T = T[keep]
    fw = np.ones(len(T)) if weights is None else np.asarray(weights, np.float64)[keep]
    a, b, c = (pp[wp[T[:, k]]] for k in range(3))
    fn = np.cross(b - a, c - a)
    fa = np.linalg.norm(fn, axis=1)
    fn /= np.maximum(fa, 1e-30)[:, None]
    if area_weighted:
        fw = fw * fa / 2
    K = np.zeros((npos, 4, 4))
    kq = _plane_quadrics(a, fn, fw)
    A = None
    if wuv is not None:
        A = np.zeros((nw, 6, 6))
        aq = _uv_quadrics(a, b, c, *(wuv[T[:, k]] for k in range(3)), fw, uv_weight)
    for k in range(3):
        np.add.at(K, wp[T[:, k]], kq)
        if A is not None:
            np.add.at(A, T[:, k], aq)

    # mutable topology, as Python lists for speed of small lookups
    T = T.tolist()
    wpl = wp.tolist()
    TP = [[wpl[w] for w in t] for t in T]
    pgl = pg.tolist()
    vt = [set() for _ in range(npos)]
    for t, ps in enumerate(TP):
        for p in ps:
            vt[p].add(t)
    pw = [set() for _ in range(npos)]
    for w, p in enumerate(wpl):
        if vt[p]:
            pw[p].add(w)
    alive_t = [True] * len(T)
    tgrp = [int(np.bincount(groups[np.asarray(t)]).argmax()) for t in tris[keep]]   # each kept triangle's group
    gfloor = dict(min_group_tris or {})
    gcount = {}
    for g_ in tgrp:
        gcount[g_] = gcount.get(g_, 0) + 1
    alive_p = [bool(s) for s in vt]
    H = np.c_[pp, np.ones(npos)]                       # homogeneous positions
    X = np.c_[pp[wp], wuv, np.ones(nw)] if A is not None else None   # (p, u, v, 1) per wedge

    def corner(t, p):
        return TP[t].index(p)

    def nbrs(x):
        return {p for t in vt[x] for p in TP[t]} - {x}

    def special(x):
        """{neighbour: signature} for x's special edges, or None when x must stay (non-manifold etc.)."""
        out, nb, border = {}, nbrs(x), False
        for y in nb:
            ts = vt[x] & vt[y]
            if pgl[y] != pgl[x]:
                if len(ts) != 2:
                    return None
                continue
            m = BORDER if len(ts) == 1 else COMPLEX if len(ts) > 2 else 0
            if m == COMPLEX:
                return None
            if m == 0:
                t1, t2 = ts
                if T[t1][corner(t1, x)] != T[t2][corner(t2, x)] or T[t1][corner(t1, y)] != T[t2][corner(t2, y)]:
                    m = SEAM
            other = frozenset(pgl[p] for t in ts for p in TP[t]) - {pgl[x]}
            if other:
                m |= GROUP
            if m:
                out[y] = (m, other)
                border |= bool(m & BORDER)
        if len(nb) != len(vt[x]) + border:              # not one disc / one half-disc around x
            return None
        return out

    def classify(x):
        s = special(x)
        if s is None:
            return STUCK, ()
        if s and (len(s) != 2 or len(set(s.values())) != 1):
            return LOCKED, ()
        return (CHAIN, tuple(s)) if s else (FREE, ())

    kind = [classify(x) if alive_p[x] else (STUCK, ()) for x in range(npos)]

    # constraint planes (through the edge, upright on its faces) keep borders, seams, group borders and creases
    edges, crease = {}, np.cos(np.radians(crease_angle))
    for t, ps in enumerate(TP):
        for k in range(3):
            edges.setdefault(frozenset((ps[k], ps[k - 1])), []).append(t)
    for (x, y), ts in edges.items():
        if pgl[x] != pgl[y]:
            continue
        line = len(ts) != 2 or any(pgl[p] != pgl[x] for t in ts for p in TP[t])
        if not line:
            t1, t2 = ts
            line = (T[t1][corner(t1, x)] != T[t2][corner(t2, x)] or T[t1][corner(t1, y)] != T[t2][corner(t2, y)]
                    or fn[t1] @ fn[t2] < crease)
        if line:
            e = pp[y] - pp[x]
            for t in ts:
                m = np.cross(e, fn[t])
                m /= max(np.linalg.norm(m), 1e-30)
                pl = np.r_[m, -m @ pp[x]]
                q = border_weight * (e @ e if area_weighted else 1.0) * np.outer(pl, pl)
                K[x] += q
                K[y] += q

    def cost(u, v):
        h = H[v]
        e = h @ (K[u] + K[v]) @ h
        if A is not None:
            wm = {T[t][corner(t, u)]: T[t][corner(t, v)] for t in vt[u] & vt[v]}
            for wu, wv in wm.items():
                e += X[wv] @ A[wu] @ X[wv]
            for wv in pw[v]:
                e += X[wv] @ A[wv] @ X[wv]
        return e

    def allowed(u, v):
        return pgl[u] == pgl[v] and kind[u][0] != STUCK and (relax != np.inf or not penalised(u, v))

    def penalised(u, v):
        k, targets = kind[u]
        return k == LOCKED or (k == CHAIN and v not in targets)

    def entry(u, v):
        f = penalised(u, v)
        return cost(u, v) * (relax if f else 1.0), u, v, ver[u], ver[v], f

    def collapse(u, v):
        """Move u onto v if that keeps the mesh valid; True when done."""
        shared = vt[u] & vt[v]
        if not shared:
            return False
        if gfloor:
            lose = {}
            for t in shared:
                lose[tgrp[t]] = lose.get(tgrp[t], 0) + 1
            if any(gcount[g_] - n < gfloor.get(g_, 0) for g_, n in lose.items()):
                return False                               # a group at its floor
        if nbrs(u) & nbrs(v) != {p for t in shared for p in TP[t]} - {u, v}:   # link condition
            return False
        wm = {}
        for t in shared:
            if wm.setdefault(T[t][corner(t, u)], T[t][corner(t, v)]) != T[t][corner(t, v)]:
                return False
        moved = list(vt[u] - shared)
        ks = [corner(t, u) for t in moved]
        if any(T[t][k] not in wm for t, k in zip(moved, ks)):
            return False                                   # u's corner would lose its UV side (crossing a seam)
        faces = {frozenset(TP[t]) for t in vt[v] - shared}
        for t in moved:
            f = frozenset(v if p == u else p for p in TP[t])
            if f in faces:
                return False                               # a face twice (a closed piece folding flat)
            faces.add(f)
        if moved:
            ids = np.array([TP[t] for t in moved])
            p0 = pp[ids]
            p1 = p0.copy()
            p1[np.arange(len(moved)), ks] = pp[v]
            n0 = np.cross(p0[:, 1] - p0[:, 0], p0[:, 2] - p0[:, 0])
            n1 = np.cross(p1[:, 1] - p1[:, 0], p1[:, 2] - p1[:, 0])
            l0, l1 = np.linalg.norm(n0, axis=1), np.linalg.norm(n1, axis=1)
            if np.any(l1 < 1e-12) or np.any((n0 * n1).sum(1) < min_cos * l0 * l1):
                return False                               # degenerate or flipped face
            if lim is not None and wnor is not None:       # turning away from its corners' own normals
                c0 = wnor[np.array([T[t] for t in moved])].sum(1)
                c1 = c0 - wnor[[T[t][k] for t, k in zip(moved, ks)]] + wnor[[wm[T[t][k]] for t, k in zip(moved, ks)]]
                lim0 = lim * l0 * np.linalg.norm(c0, axis=1)
                lim1 = lim * l1 * np.linalg.norm(c1, axis=1)
                if np.any(((n1 * c1).sum(1) < lim1) & ((n0 * c0).sum(1) >= lim0)):
                    return False
            if wuv is not None:
                w0 = wuv[np.array([T[t] for t in moved])]
                w1 = w0.copy()
                w1[np.arange(len(moved)), ks] = wuv[[wm[T[t][k]] for t, k in zip(moved, ks)]]
                s0 = np.cross(w0[:, 1] - w0[:, 0], w0[:, 2] - w0[:, 0])
                s1 = np.cross(w1[:, 1] - w1[:, 0], w1[:, 2] - w1[:, 0])
                if np.any((np.abs(s0) > 1e-12) & (s0 * s1 <= 0)):
                    return False                           # texture would fold over
        for t in shared:
            alive_t[t] = False
            gcount[tgrp[t]] -= 1
            for p in TP[t]:
                vt[p].discard(t)
        for t, k in zip(moved, ks):
            TP[t][k] = v
            T[t][k] = wm[T[t][k]]
            vt[v].add(t)
        K[v] += K[u]
        if A is not None:
            for wu, wv in wm.items():
                A[wv] += A[wu]
        vt[u], pw[u], alive_p[u] = set(), set(), False
        return len(shared)

    ver = [0] * npos
    count = sum(alive_t)
    levels = list(facing) if isinstance(facing, (tuple, list)) else [facing]
    lim = levels.pop(0)
    while count > target:   # a pass; when its queue runs dry, refused collapses get another chance in the next
        heap = [entry(u, v) for u in range(npos) if alive_p[u] for v in nbrs(u) if allowed(u, v)]
        heapq.heapify(heap)
        done = 0
        while heap and count > target:
            _, u, v, su, sv, f = heapq.heappop(heap)
            if not (alive_p[u] and alive_p[v] and ver[u] == su and ver[v] == sv and allowed(u, v)):
                continue
            if f != penalised(u, v):                       # u's kind changed since this was queued
                heapq.heappush(heap, entry(u, v))
                continue
            r = collapse(u, v)
            if not r:
                continue
            count -= r
            done += 1
            ver[v] += 1
            ring = nbrs(v)
            for x in ring | {v}:
                kind[x] = classify(x)
            for x in ring:
                for p, q in ((v, x), (x, v)):
                    if allowed(p, q):
                        heapq.heappush(heap, entry(p, q))
        if not done:
            if not levels:
                break
            lim = levels.pop(0)

    live = np.array([t for t, ok in zip(T, alive_t) if ok], np.int64).reshape(-1, 3)
    used, inv = np.unique(live, return_inverse=True)
    source = src[used]
    return {"pos": pos[source], "uv": None if uv is None else uv[source],
            "normals": None if normals is None else normals[source], "groups": groups[source],
            "tris": inv.reshape(-1, 3), "source": source}


def _quat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load_skinned_glb(path, drop_material="MTR_line01"):
    """A binary glTF's mesh primitives (except those whose material is drop_material) posed by their skin at the nodes'
    rest transforms: dict(pos, uv, normals, joints, weights (N,4), tris, groups = skin joint with the largest
    weight, tex = first base-colour image as an (h, w, 3) uint8 array)."""
    from PIL import Image
    b = Path(path).read_bytes()
    if b[:4] != b"glTF":
        raise SystemExit(f"{path}: not a binary glTF")
    off, chunks = 12, {}
    while off + 8 <= len(b):
        n, kind = struct.unpack_from("<I4s", b, off)
        chunks[kind] = b[off + 8:off + 8 + n]
        off += 8 + n
    js, binary = json.loads(chunks[b"JSON"]), chunks.get(b"BIN\x00", b"")

    def accessor(i):
        a = js["accessors"][i]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        dt = np.dtype(TYPES[a["componentType"]])
        bv = js["bufferViews"][a["bufferView"]]
        start, row = bv.get("byteOffset", 0) + a.get("byteOffset", 0), width * dt.itemsize
        stride = bv.get("byteStride", 0) or row
        raw = np.frombuffer(binary, np.uint8, stride * (a["count"] - 1) + row, start)
        rows = np.lib.stride_tricks.as_strided(raw, (a["count"], row), (stride, 1))
        out = np.frombuffer(rows.copy().tobytes(), dt).reshape(a["count"], width)
        if a.get("normalized"):
            return out.astype(np.float64) / np.iinfo(dt).max
        return out.astype(np.float64) if dt.kind == "f" else out.astype(np.int64)

    def local(n):
        if "matrix" in n:
            return np.array(n["matrix"], np.float64).reshape(4, 4).T
        m = np.eye(4)
        m[:3, :3] = _quat(n.get("rotation", [0, 0, 0, 1])) @ np.diag(n.get("scale", [1, 1, 1]))
        m[:3, 3] = n.get("translation", [0, 0, 0])
        return m

    world = {}

    def walk(i, parent):
        world[i] = parent @ local(js["nodes"][i])
        for c in js["nodes"][i].get("children", []):
            walk(c, world[i])

    for r in js["scenes"][js.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    out = {k: [] for k in ("pos", "uv", "normals", "joints", "weights", "tris")}
    count = 0
    for i, node in enumerate(js["nodes"]):
        if "mesh" not in node or i not in world:
            continue
        if "skin" in node:   # glTF: a skinned mesh ignores its node's transform; joints place it
            skin = js["skins"][node["skin"]]
            ibm = accessor(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
            mats = np.array([world[j] @ ibm[k] for k, j in enumerate(skin["joints"])])
        for prim in js["meshes"][node["mesh"]]["primitives"]:
            mat = js["materials"][prim["material"]] if "material" in prim else {}
            if prim.get("mode", 4) != 4 or mat.get("name") == drop_material:
                continue
            at = prim["attributes"]
            p = accessor(at["POSITION"])
            nor = accessor(at["NORMAL"]) if "NORMAL" in at else np.zeros_like(p)
            if "skin" in node:
                jo, we = accessor(at["JOINTS_0"]), accessor(at["WEIGHTS_0"])
                we = we / np.maximum(we.sum(1, keepdims=True), 1e-12)
                m = np.einsum("nk,nkij->nij", we, mats[jo])
            else:
                jo, we = np.zeros((len(p), 4), np.int64), np.c_[np.ones(len(p)), np.zeros((len(p), 3))]
                m = np.broadcast_to(world[i], (len(p), 4, 4))
            out["pos"].append(np.einsum("nij,nj->ni", m[:, :3, :3], p) + m[:, :3, 3])
            nor = np.einsum("nij,nj->ni", np.linalg.inv(m[:, :3, :3]).transpose(0, 2, 1), nor)
            out["normals"].append(nor / np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-12))
            out["uv"].append(accessor(at["TEXCOORD_0"]) if "TEXCOORD_0" in at else np.zeros((len(p), 2)))
            out["joints"].append(jo)
            out["weights"].append(we)
            idx = accessor(prim["indices"]).ravel() if "indices" in prim else np.arange(len(p))
            out["tris"].append(idx[:len(idx) // 3 * 3].reshape(-1, 3) + count)
            count += len(p)
    model = {k: np.concatenate(v) for k, v in out.items()}
    model["groups"] = model["joints"][np.arange(count), model["weights"].argmax(1)]
    tex = None
    for m in js.get("materials", []):
        t = m.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        if t is not None:
            im = js["images"][js["textures"][t["index"]]["source"]]
            bv = js["bufferViews"][im["bufferView"]]
            data = binary[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
            tex = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))
            break
    model["tex"] = tex
    return model


def texture_weights(uv, tris, tex, detail=16.0):
    """Importance per triangle from its texture: 1 + detail * (colour spread / 0.1)^2, the spread (RGB standard
    deviation, 0..1) over 15 texels sampled inside its UV triangle, so eyes, mouths and markings cost more to lose."""
    g = np.array([(i / 4, j / 4) for i in range(5) for j in range(5 - i)])
    uvs = np.einsum("sk,tkc->tsc", np.c_[1 - g.sum(1), g], np.asarray(uv, np.float64)[tris])
    th, tw = tex.shape[:2]
    col = tex[(uvs[..., 1] % 1 * th).astype(int).clip(0, th - 1), (uvs[..., 0] % 1 * tw).astype(int).clip(0, tw - 1)]
    return 1 + detail * (col.astype(np.float64).std(1).mean(1) / 25.5) ** 2


def render(pos, tris, uv, tex, view, box, size=400, ss=2, wire=False):
    """Orthographic, z-buffered picture (size x size RGB uint8) of a mesh: texture colour (nearest texel) times a
    flat sun term; view 'front' (from +z) or 'side' (from +x); box (a0, b0, a1, b1) frames it in model units."""
    sa, sb, dep = {"front": (pos[:, 0], pos[:, 1], -pos[:, 2]), "side": (-pos[:, 2], pos[:, 1], -pos[:, 0])}[view]
    a0, b0, a1, b1 = box
    k = size * ss / max(a1 - a0, b1 - b0)
    w = size * ss
    sx, sy = (sa - a0) * k + (w - (a1 - a0) * k) / 2, (b1 - sb) * k + (w - (b1 - b0) * k) / 2
    zbuf, tid = np.full((w, w), np.inf), np.full((w, w), -1)
    bar = np.zeros((w, w, 3))
    for t, (i, j, m) in enumerate(tris):
        xs, ys = sx[[i, j, m]], sy[[i, j, m]]
        x0, x1 = max(int(np.floor(xs.min())), 0), min(int(np.ceil(xs.max())), w - 1)
        y0, y1 = max(int(np.floor(ys.min())), 0), min(int(np.ceil(ys.max())), w - 1)
        area = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
        if x0 > x1 or y0 > y1 or abs(area) < 1e-9:
            continue
        py, px = np.mgrid[y0:y1 + 1, x0:x1 + 1] + 0.5
        l0 = ((xs[1] - px) * (ys[2] - py) - (xs[2] - px) * (ys[1] - py)) / area
        l1 = ((xs[2] - px) * (ys[0] - py) - (xs[0] - px) * (ys[2] - py)) / area
        l2 = 1 - l0 - l1
        z = l0 * dep[i] + l1 * dep[j] + l2 * dep[m]
        on = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6) & (z < zbuf[y0:y1 + 1, x0:x1 + 1])
        zbuf[y0:y1 + 1, x0:x1 + 1][on] = z[on]
        tid[y0:y1 + 1, x0:x1 + 1][on] = t
        bar[y0:y1 + 1, x0:x1 + 1][on] = np.stack([l0, l1, l2], -1)[on]
    img = np.full((w, w, 3), 96.0)
    hit = tid >= 0
    t = tid[hit]
    tv = tris[t]
    fn = np.cross(pos[tris[:, 1]] - pos[tris[:, 0]], pos[tris[:, 2]] - pos[tris[:, 0]])
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-30)
    sun = np.array([-0.4, 0.6, 0.7]) if view == "front" else np.array([0.7, 0.6, -0.4])
    lit = 0.45 + 0.55 * np.abs(fn[t] @ (sun / np.linalg.norm(sun)))
    col = np.full((len(t), 3), 200.0)
    if uv is not None and tex is not None:
        u = (bar[hit][:, :, None] * uv[tv]).sum(1)
        th, tw = tex.shape[:2]
        col = tex[(u[:, 1] % 1 * th).astype(int).clip(0, th - 1), (u[:, 0] % 1 * tw).astype(int).clip(0, tw - 1)]
    img[hit] = col * lit[:, None]
    if wire:   # pixels within ~0.7 px of a visible triangle's edge
        e = np.stack([np.hypot(sx[tris[:, (q + 1) % 3]] - sx[tris[:, (q + 2) % 3]],
                               sy[tris[:, (q + 1) % 3]] - sy[tris[:, (q + 2) % 3]]) for q in range(3)], 1)
        ar = np.abs((sx[tris[:, 1]] - sx[tris[:, 0]]) * (sy[tris[:, 2]] - sy[tris[:, 0]]) -
                    (sx[tris[:, 2]] - sx[tris[:, 0]]) * (sy[tris[:, 1]] - sy[tris[:, 0]]))
        d = (bar[hit] * ar[t, None] / np.maximum(e[t], 1e-9)).min(1)
        img[hit] = np.where((d < 0.7 * ss)[:, None], [20, 20, 20], img[hit])
    img = img.reshape(size, ss, size, ss, 3).mean((1, 3))
    return img.clip(0, 255).astype(np.uint8)


def preview(before, after, tex, out, labels):
    """2 x 3 panels: front / side rows; before, after, after with its edges."""
    from PIL import Image, ImageDraw
    p = before["pos"]
    boxes = {"front": (p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()),
             "side": (-p[:, 2].max(), p[:, 1].min(), -p[:, 2].min(), p[:, 1].max())}
    pad = {v: (b[0] - 0.03 * (b[2] - b[0]), b[1] - 0.03 * (b[3] - b[1]), b[2] + 0.03 * (b[2] - b[0]),
               b[3] + 0.03 * (b[3] - b[1])) for v, b in boxes.items()}
    rows = []
    for v in ("front", "side"):
        rows.append(np.concatenate([render(before["pos"], before["tris"], before["uv"], tex, v, pad[v]),
                                    render(after["pos"], after["tris"], after["uv"], tex, v, pad[v]),
                                    render(after["pos"], after["tris"], after["uv"], tex, v, pad[v], wire=True)], 1))
    im = Image.fromarray(np.concatenate(rows, 0))
    d = ImageDraw.Draw(im)
    for k, s in enumerate(labels):
        d.text((6 + 400 * k, 4), s, fill=(255, 255, 255))
    im.save(out)


def main():
    import time
    a = sys.argv[1:]
    kw = {"detail": 16.0}
    while len(a) > 3 and a[-2].startswith("--"):   # trailing --name value pairs: --detail, or decimate() options
        kw[a[-2][2:].replace("-", "_")] = None if a[-1].lower() == "none" else float(a[-1])
        a = a[:-2]
    if len(a) != 3:
        raise SystemExit("usage: mesh_decimate.py <model.glb> <target triangles> <out.png> [--detail 16] [--relax 10 ...]")
    detail = kw.pop("detail")
    out = Path(a[2])
    if str(out.parent) in ("", "."):
        out = Path(__file__).resolve().parents[1] / "out" / "decimate" / out.name
    out.parent.mkdir(parents=True, exist_ok=True)
    m = load_skinned_glb(a[0])
    t0 = time.perf_counter()
    w = texture_weights(m["uv"], m["tris"], m["tex"], detail) if m["tex"] is not None and detail else None
    r = decimate(m["pos"], m["tris"], int(a[1]), m["uv"], m["groups"], m["normals"], weights=w, **kw)
    dt = time.perf_counter() - t0
    print(f"{Path(a[0]).name}: {len(m['tris'])} -> {len(r['tris'])} triangles (target {a[1]}), "
          f"{len(m['pos'])} -> {len(r['pos'])} vertices, {dt:.1f} s")
    preview(m, r, m["tex"], out, [f"before: {len(m['tris'])} tris", f"after: {len(r['tris'])} tris", "after, edges"])
    print("wrote", out)


if __name__ == "__main__":
    main()
