# Quantise a texture to at most 15 palettes of 16 colours, one palette per triangle and one 4-bit index per texel (a DW1 ALLTIM slot).
#   python tex_palettes.py <model.glb> <out dir>   (previews in <out dir>/<model>/: its texture squashed into the 256 x 128 slot)
# build(img, tri_uvs) first groups the triangles by the colours they sample: k-means whose centres are 16-colour palettes
# (a triangle joins the palette that shows its texels best, unless that splits it off from its neighbours for little
# gain: every texel two palettes share costs SEAM; a palette is refitted on its triangles' texels), then whole patches
# move to a bordering palette where that pays; a palette seeded from the worst-served triangles is added while the error
# is high and it pays. Then the indices and the entries together: palettes are reordered so the colours they share with
# earlier palettes sit at the same index, a texel that triangles of several palettes sample takes the index that suits
# all of them, and an entry is the mean of its texels. Last, triangles may still change to a palette that shows them
# better with those indices. Texels in a triangle's one-texel margin count less (only its edge shows them).
import io
import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from dw1_species_rigid import from5, median_cut, to5  # noqa: E402

GOOD_MEAN, GOOD_P95 = 5.0, 12.0   # stop adding palettes once the error (RGB distance, 0..255 a channel) is below both
MIN_GAIN = 0.005                  # ... or once no new palette cuts the energy (error and seams) by this much
SEEDS = (90, 97, 70)              # a new palette starts from the triangles above this error percentile (tried in turn)
SEAM = 150.0                      # cost (squared RGB distance) of a texel that triangles of two palettes sample
SHARED_WEIGHT = 4.0               # such a texel's weight in its entries' means (a wrong colour there shows as an edge)
MARGIN_WEIGHT = 0.25              # weight of a texel in a triangle's margin (sampled only along its edge)
SLOT_W, SLOT_H = 256, 128
LINE_MATERIAL = "MTR_line01"      # the untextured inverted-hull outline shell of these models


def snap(pal):
    """Float RGB colours -> (BGR555 words, the colours they show): the nearest 5-bit level, encoded by to5 (so black is
    0x8000, never the transparent 0x0000)."""
    words = [to5(np.round(np.clip(c, 0, 255) * 31 / 255) * 8) for c in pal]
    return words, np.array([from5(w) for w in words])


def sqdist(px, pal):
    """Squared RGB distances (pixels x colours)."""
    return np.maximum((px * px).sum(1)[:, None] - 2 * px @ pal.T + (pal * pal).sum(1)[None, :], 0)


def cover(uv, w, h):
    """The texels a triangle (texel-space UVs) samples, flat: those dw1_species_rigid.footprint picks (about a texel of
    margin), weighted 1 where the texel's centre lies inside the triangle, MARGIN_WEIGHT in the margin (only the
    triangle's edge shows those)."""
    (ax, ay), (bx, by), (cx, cy) = uv
    x0, x1 = max(int(min(ax, bx, cx)) - 1, 0), min(int(max(ax, bx, cx)) + 2, w)
    y0, y1 = max(int(min(ay, by, cy)) - 1, 0), min(int(max(ay, by, cy)) + 2, h)
    X, Y = (a.ravel() for a in np.meshgrid(np.arange(x0, x1), np.arange(y0, y1)))
    d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(d) < 1e-9:
        return Y * w + X, np.full(len(X), MARGIN_WEIGHT)
    px, py = X + 0.5, Y + 0.5
    l0 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / d
    l1 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / d
    low = np.minimum(np.minimum(l0, l1), 1 - l0 - l1)
    keep = low >= -1.5 / max(abs(d) ** 0.5, 1)
    return (Y * w + X)[keep], np.where(low[keep] >= 0, 1.0, MARGIN_WEIGHT)


def seed(px):
    """16 starting colours for the pixels px (median cut; repeats when px has fewer colours)."""
    c = np.array(median_cut(px, 16))
    return np.concatenate([c, np.repeat(c[:1], 16 - len(c), 0)])


def fit(px, pal, wt=None, iters=6):
    """Weighted Lloyd iterations of the 16 colours pal on the pixels px (an unused entry moves to the worst pixel);
    snapped."""
    wt, pal = np.ones(len(px)) if wt is None else wt, pal.copy()
    for _ in range(iters):
        d = sqdist(px, pal)
        k = d.argmin(1)
        n = np.bincount(k, wt, 16)
        s = np.stack([np.bincount(k, wt * px[:, c], 16) for c in range(3)], 1)
        pal[n > 0] = s[n > 0] / n[n > 0, None]
        empty = np.flatnonzero(n == 0)
        pal[empty] = px[np.argsort(-d.min(1) * wt)[np.arange(len(empty)) % len(px)]]
    return snap(pal)[1]


def pairs(cat, tri, wf, g, n_pal):
    """The (texel, palette) pairs the triangles sample, each texel once per palette whose triangles use it, with the
    best weight those triangles give it."""
    k, inv = np.unique(cat * n_pal + g[tri], return_inverse=True)
    wt = np.zeros(len(k))
    np.maximum.at(wt, inv, wf)
    return k // n_pal, k % n_pal, wt


def live(g, pals):
    """Drop the palettes no triangle uses (renumbering the rest)."""
    keep = np.unique(g)
    return np.searchsorted(keep, g), np.asarray(pals)[keep]


def seams(cat, wf, starts, tri, g, n_pal):
    """SEAM times the weight of each texel of each triangle (triangles x palettes) that triangles of another palette
    also sample, were the triangle to take that palette. A texel other triangles sample is a seam for every choice
    but one: the single palette those others use, if they use one."""
    gt = g[tri]
    c = np.bincount(cat * n_pal + gt, minlength=(cat.max() + 1) * n_pal).reshape(-1, n_pal)   # palette users per texel
    has = c > 0
    kinds, first, last = has.sum(1), has.argmax(1), n_pal - 1 - has[:, ::-1].argmax(1)
    alone = c[cat, gt] == 1                                   # the triangle is its palette's only user of the texel
    left = kinds[cat] - alone                                  # palettes the other triangles at the texel use
    only = np.where(alone, first[cat] + last[cat] - gt, gt)   # which one, when left == 1
    out = np.repeat(np.add.reduceat(wf * (left >= 1), starts)[:, None], n_pal, 1)
    one = left == 1
    out -= np.bincount(tri[one] * n_pal + only[one], wf[one], len(starts) * n_pal).reshape(-1, n_pal)
    return SEAM * out


def assign(data, cat, wf, starts, tri, g):
    """Each triangle's palette: least error (data: triangles x palettes) plus seams (a few rounds, as the neighbours
    change)."""
    for _ in range(6):
        g_new = (data + seams(cat, wf, starts, tri, g, data.shape[1])).argmin(1)
        if np.array_equal(g_new, g):
            break
        g = g_new
    return g


def energy(e, cat, wf, tri, g):
    """What the grouping minimises: each triangle's weighted error with its palette (e: texels x palettes) plus SEAM
    for each of its texels that another palette's triangles also sample."""
    n, n_pal = e.shape
    gt = g[tri]
    c = np.bincount(cat * n_pal + gt, minlength=n * n_pal).reshape(n, n_pal)   # triangles of each palette at each texel
    return float(((e[cat, gt] + SEAM * ((c.sum(1)[cat] - c[cat, gt]) > 0)) * wf).sum())


def texels(cat, wf, tri, g, k, n):
    """The texels palette k's triangles sample, with the best weight they give them (as pairs)."""
    m = g[tri] == k
    x = np.flatnonzero(np.bincount(cat[m], minlength=n))
    return x, np.where(np.bincount(cat[m], wf[m] == 1, n)[x] > 0, 1.0, MARGIN_WEIGHT)


def lloyd(col, cat, wf, starts, tri, g, pals):
    """Assign the triangles (seam-averse), refit each palette on its triangles' texels; until the groups settle."""
    for _ in range(12):
        e = np.stack([sqdist(col, p).min(1) for p in pals], 1)
        g_new, pals = live(assign(np.add.reduceat(e[cat] * wf[:, None], starts, 0), cat, wf, starts, tri, g), pals)
        pals = [fit(col[x], pals[k], w) for k in range(len(pals)) for x, w in [texels(cat, wf, tri, g_new, k, len(col))]]
        done, g = np.array_equal(g_new, g), g_new
        if done:
            break
    return g, pals


def patches(cat, tri, g, n_tri):
    """A label per triangle: connected sets of same-palette triangles (sampling common texels)."""
    lab, key = np.arange(n_tri), cat * (g.max() + 1) + g[tri]
    while True:
        m = np.full(key.max() + 1, n_tri)
        np.minimum.at(m, key, lab[tri])
        new = np.full(n_tri, n_tri)
        np.minimum.at(new, tri, m[key])
        new = new[new]
        if np.array_equal(new, lab):
            return lab
        lab = new


def absorb(col, cat, wf, tri, g, pals):
    """Move whole patches of a palette to a palette they border when that lowers the energy: the gain comes from
    refitting both palettes (one freed of colours only that patch needs), which moving single triangles never sees."""
    pals, n = list(pals), len(col)
    e = np.stack([sqdist(col, p).min(1) for p in pals], 1)
    best, lab = energy(e, cat, wf, tri, g), patches(cat, tri, g, len(g))
    sizes = np.bincount(lab, minlength=len(g))
    for c in np.flatnonzero(sizes)[np.argsort(sizes[sizes > 0], kind="stable")]:
        mine = lab == c
        p, touched = g[c], np.zeros(n, bool)
        touched[cat[mine[tri]]] = True
        near = np.unique(g[tri[touched[cat]]])
        for q in near[near != p]:
            g2, trial, e2 = np.where(mine, q, g), list(pals), e.copy()
            for k in (p, q):
                x, w = texels(cat, wf, tri, g2, k, n)
                if len(x):
                    trial[k] = fit(col[x], pals[k], w, iters=4)
                    e2[:, k] = sqdist(col, trial[k]).min(1)
            now = energy(e2, cat, wf, tri, g2)
            if now < best:
                g, pals, e, best = g2, trial, e2, now
                break
    return live(g, pals)


def settle(col, cat, wf, starts, tri, g, pals):
    """Lloyd, patch moves, Lloyd again; with the stats (palettes, mean, p95 over the texels inside the triangles) and
    the energy."""
    g, pals = lloyd(col, cat, wf, starts, tri, g, pals)
    g2, pals2 = absorb(col, cat, wf, tri, g, pals)
    if not np.array_equal(g2, g):
        g, pals = lloyd(col, cat, wf, starts, tri, g2, list(pals2))
    e = np.stack([sqdist(col, p).min(1) for p in pals], 1)
    ux, up, uw = pairs(cat, tri, wf, g, len(pals))
    err = np.sqrt(e[ux, up][uw == 1])
    return g, list(pals), e, (len(pals), float(err.mean()), float(np.percentile(err, 95))), energy(e, cat, wf, tri, g)


def group(col, cat, wf, starts, tri, max_palettes):
    """Triangles into palettes (see the header). Returns (row of each triangle, palettes, history of (n, mean, p95))."""
    g, pals, e, now, en = settle(col, cat, wf, starts, tri, np.zeros(len(starts), int), [fit(col, seed(col))])
    history = [now]
    while not (now[1] <= GOOD_MEAN and now[2] <= GOOD_P95) and len(pals) < max_palettes:
        tri_err = np.add.reduceat(e[cat, g[tri]] * wf, starts) / np.add.reduceat(wf, starts)
        for pct in SEEDS:       # the worst-served triangles start a new palette
            worst = tri_err >= np.percentile(tri_err, pct)
            x = np.unique(cat[worst[tri]])
            trial = settle(col, cat, wf, starts, tri, np.where(worst, len(pals), g), pals + [fit(col[x], seed(col[x]))])
            if trial[4] < en * (1 - MIN_GAIN):
                break
        else:
            break               # no new palette pays for its error and seams
        g, pals, e, now, en = trial
        history.append(now)
    return g, pals, history


def match(cost):
    """A permutation perm with a small sum of cost[j, perm[j]]: greedy (rows with most at stake first), then swaps."""
    perm, free = np.zeros(len(cost), int), set(range(len(cost)))
    for j in np.argsort(-(cost.max(1) - cost.min(1)), kind="stable"):
        perm[j] = min(free, key=lambda i: cost[j, i])
        free.remove(perm[j])
    better = True
    while better:
        better = False
        for a in range(len(cost)):
            for b in range(a + 1, len(cost)):
                if cost[a, perm[b]] + cost[b, perm[a]] < cost[a, perm[a]] + cost[b, perm[b]] - 1e-9:
                    perm[a], perm[b], better = perm[b], perm[a], True
    return perm


def align(col, ux, up, uw, pals):
    """Reorder each palette so that the texels it shares with earlier palettes find their colour at the index they
    already have; first indices for every texel."""
    idx = np.full(len(col), -1)
    for p in range(len(pals)):
        x, w = ux[up == p], uw[up == p]
        known = idx[x] >= 0
        if known.any():
            cost = np.zeros((16, 16))      # cost[j, i]: entry i placed at index j
            np.add.at(cost, idx[x[known]], w[known, None] * sqdist(col[x[known]], pals[p]))
            pals[p] = pals[p][match(cost)]
        new = x[~known]
        idx[new] = sqdist(col[new], pals[p]).argmin(1)
    return np.array(pals), idx


def refine(col, ux, up, uw, pals, idx, iters=12):
    """Alternate: each entry = the weighted mean of the texels at its index (an unused one takes its palette's worst
    texel); each texel = the index whose colours suit all the palettes that sample it."""
    n_pal = len(pals)
    wt = uw * np.where(np.bincount(ux, minlength=len(col))[ux] > 1, SHARED_WEIGHT, 1.0)
    for _ in range(iters):
        key = up * 16 + idx[ux]
        n = np.bincount(key, wt, n_pal * 16)
        s = np.stack([np.bincount(key, wt * col[ux, c], n_pal * 16) for c in range(3)], 1)
        flat = pals.reshape(-1, 3).copy()
        flat[n > 0] = s[n > 0] / n[n > 0, None]
        for p in range(n_pal):
            empty, mine = np.flatnonzero(n[p * 16:p * 16 + 16] == 0), up == p
            if len(empty) and mine.any():
                x = ux[mine][np.argsort(-wt[mine] * ((pals[p][idx[ux[mine]]] - col[ux[mine]]) ** 2).sum(1))]
                flat[p * 16 + empty] = col[x[np.arange(len(empty)) % len(x)]]
        pals = snap(flat)[1].reshape(n_pal, 16, 3)
        cost = np.zeros((len(col), 16))
        np.add.at(cost, ux, wt[:, None] * ((pals[up] - col[ux][:, None, :]) ** 2).sum(-1))
        idx = cost.argmin(1)
    return pals, idx


def stats(err):
    return {"mean": round(float(err.mean()), 2), "p95": round(float(np.percentile(err, 95)), 2),
            "max": round(float(err.max()), 2)}


def build(img, tri_uvs, max_palettes=15):
    """img: (h, w, 3) uint8 RGB; tri_uvs: each triangle's 3 (u, v) in texel units of img. Returns dict(index (h, w)
    uint8, palettes [[16 x (r, g, b)]] as the PS1 shows them, words [[16 x BGR555]] (never 0x0000), tri_palette (row
    per triangle), error: RGB distance of each texel as each palette that samples it shows it, over the texels inside
    the triangles ("core") and with their margins ("all"))."""
    h, w, _ = img.shape
    feet = []
    for uv in tri_uvs:
        f = cover(uv, w, h)
        if not len(f[0]):   # wholly outside the image: the nearest texel
            x, y = np.clip(np.mean(uv, 0), 0, [w - 1, h - 1]).astype(int)
            f = (np.array([y * w + x]), np.ones(1))
        feet.append(f)
    lens = np.array([len(f[0]) for f in feet])
    used, cat = np.unique(np.concatenate([f[0] for f in feet]), return_inverse=True)   # cat: texels as indices into used
    wf = np.concatenate([f[1] for f in feet])
    col = img.reshape(-1, 3).astype(np.float64)[used]
    starts = np.concatenate([[0], np.cumsum(lens)[:-1]])
    tri = np.repeat(np.arange(len(feet)), lens)

    g, pals, history = group(col, cat, wf, starts, tri, max_palettes)
    pals, idx = align(col, *pairs(cat, tri, wf, g, len(pals)), list(pals))
    for _ in range(4):   # entries and indices for these groups; then triangles may change palette (seam-averse)
        pals, idx = refine(col, *pairs(cat, tri, wf, g, len(pals)), pals, idx)
        cost = np.add.reduceat(np.stack([((p[idx] - col) ** 2).sum(1) for p in pals], 1)[cat] * wf[:, None], starts, 0)
        g_new = assign(cost, cat, wf, starts, tri, g)
        if np.array_equal(g_new, g):
            break
        g = g_new
    # entries and indices fixed: a triangle's look depends only on its own palette, so each may take the one that shows
    # it best (still seam-averse: next to its neighbours, a smooth shade drawn from another palette's steps shows)
    g, pals = live(assign(cost, cat, wf, starts, tri, g), pals)
    ux, up, uw = pairs(cat, tri, wf, g, len(pals))
    err = np.sqrt(((pals[up, idx[ux]] - col[ux]) ** 2).sum(1))
    index = np.zeros(h * w, np.uint8)
    index[used] = idx
    error = {"palettes": len(pals), "triangles_per_palette": np.bincount(g, minlength=len(pals)).tolist(),
             "texels": len(col), "shared_texels": int((np.bincount(ux, minlength=len(col)) > 1).sum()),
             "core": stats(err[uw == 1]), "all": stats(err),
             "grouping": [(n, round(m, 2), round(q, 2)) for n, m, q in history]}
    return {"index": index.reshape(h, w), "palettes": [[[int(round(c)) for c in e] for e in p] for p in pals],
            "words": [snap(p)[0] for p in pals], "tri_palette": g.tolist(), "error": error}


def read_glb(path):
    """(base-colour texture as an RGB image, TEXCOORD_0 of each triangle (n, 3, 2) in glTF's 0..1 with v down, number of
    primitives skipped) of a binary glTF: every textured triangle primitive of every mesh, once, except the outline
    shell. The file is only parsed as data."""
    b = Path(path).read_bytes()
    if b[:4] != b"glTF":
        raise SystemExit(f"{path}: not a binary glTF")
    chunks, off = {}, 12
    while off + 8 <= len(b):
        n, kind = struct.unpack_from("<I4s", b, off)
        chunks.setdefault(kind, b[off + 8:off + 8 + n])
        off += 8 + n
    js, binary = json.loads(chunks[b"JSON"]), chunks.get(b"BIN\0", b"")

    def view(i):
        bv = js["bufferViews"][i]
        return binary[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]

    def accessor(i):
        a = js["accessors"][i]
        if "sparse" in a:
            raise SystemExit("sparse accessors are not supported")
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        dt = np.dtype({5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]])
        raw = view(a["bufferView"])
        stride = js["bufferViews"][a["bufferView"]].get("byteStride", 0) or width * dt.itemsize
        rows = [raw[a.get("byteOffset", 0) + k * stride:][:width * dt.itemsize] for k in range(a["count"])]
        out = np.frombuffer(b"".join(rows), dtype=dt).reshape(a["count"], width).astype(np.float64)
        return out / (2 ** (8 * dt.itemsize) - 1) if a.get("normalized") else out

    tris, images, skipped = [], set(), 0
    for mesh in js["meshes"]:
        for prim in mesh["primitives"]:
            mat = js["materials"][prim["material"]] if "material" in prim else {}
            tex = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
            if mat.get("name") == LINE_MATERIAL or tex is None or prim.get("mode", 4) != 4:
                skipped += 1
                continue
            images.add(js["textures"][tex["index"]]["source"])
            uv = accessor(prim["attributes"][f"TEXCOORD_{tex.get('texCoord', 0)}"])
            ind = accessor(prim["indices"]).ravel().astype(int) if "indices" in prim else np.arange(len(uv))
            tris.append(uv[ind[:len(ind) // 3 * 3]].reshape(-1, 3, 2))
    if len(images) != 1:
        raise SystemExit(f"expected one base-colour image, found {len(images)}")
    img = Image.open(io.BytesIO(view(js["images"][images.pop()]["bufferView"]))).convert("RGB")
    return img, np.concatenate(tris), skipped


def raster(tri_uvs, w, h, sx, sy):
    """The triangle covering each pixel of a (h*sy, w*sx) UV-space image (-1: none; the later triangle where UVs overlap)."""
    tid = np.full((h * sy, w * sx), -1)
    for t, ((ax, ay), (bx, by), (cx, cy)) in enumerate(np.asarray(tri_uvs, dtype=np.float64) * [sx, sy]):
        x0, x1 = max(int(min(ax, bx, cx)), 0), min(int(max(ax, bx, cx)) + 1, w * sx)
        y0, y1 = max(int(min(ay, by, cy)), 0), min(int(max(ay, by, cy)) + 1, h * sy)
        d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if x0 >= x1 or y0 >= y1 or abs(d) < 1e-12:
            continue
        X, Y = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        l0 = ((by - cy) * (X - cx) + (cx - bx) * (Y - cy)) / d
        l1 = ((cy - ay) * (X - cx) + (ax - cx) * (Y - cy)) / d
        tid[y0:y1, x0:x1][(l0 >= -1e-6) & (l1 >= -1e-6) & (1 - l0 - l1 >= -1e-6)] = t
    return tid


def previews(out, tex, slot, tri_uvs, r, sx=4, sy=8):
    """texture.png (the source), slot.png (256 x 128), and at the source's square aspect: compare.png (the slot texture
    | the quantised result, each triangle drawn from the indices with its own palette), error.png, palette_map.png
    (each triangle in its row's colour) and palettes.png."""
    out.mkdir(parents=True, exist_ok=True)
    tex.save(out / "texture.png")
    Image.fromarray(slot).save(out / "slot.png")
    h, w, _ = slot.shape
    tid = raster(tri_uvs, w, h, sx, sy)
    Y, X = np.mgrid[0:h * sy, 0:w * sx]
    ty, tx = Y // sy, X // sx
    row = np.where(tid >= 0, np.array(r["tri_palette"])[tid], 0)
    pals = np.array(r["palettes"], dtype=np.uint8)
    bg = np.full((h * sy, w * sx, 3), 40, np.uint8)
    orig = np.where(tid[..., None] >= 0, slot[ty, tx], bg)
    quant = np.where(tid[..., None] >= 0, pals[row, r["index"][ty, tx]], bg)
    gap = np.full((h * sy, 16, 3), 255, np.uint8)
    Image.fromarray(np.concatenate([orig, gap, quant], 1)).save(out / "compare.png")
    err = np.sqrt(((orig.astype(float) - quant) ** 2).sum(-1))
    Image.fromarray(np.clip(err * 6, 0, 255).astype(np.uint8)).save(out / "error.png")
    hues = np.array([[230, 25, 75], [60, 180, 75], [255, 225, 25], [0, 130, 200], [245, 130, 48], [145, 30, 180],
                     [70, 240, 240], [240, 50, 230], [210, 245, 60], [250, 190, 212], [0, 128, 128], [220, 190, 255],
                     [170, 110, 40], [255, 250, 200], [128, 0, 0]], np.uint8)
    Image.fromarray(np.where(tid[..., None] >= 0, hues[row % 15], bg)).save(out / "palette_map.png")
    cell = 32
    sw = Image.new("RGB", (16 * cell + 70, len(pals) * cell), (255, 255, 255))
    d = ImageDraw.Draw(sw)
    for p, pal in enumerate(pals):
        d.rectangle([0, p * cell, 60, p * cell + cell - 1], fill=tuple(int(c) for c in hues[p % 15]))
        d.text((4, p * cell + 10), f"row {p}: {r['error']['triangles_per_palette'][p]}", fill=(0, 0, 0))
        for i, c in enumerate(pal):
            d.rectangle([70 + i * cell, p * cell, 70 + i * cell + cell - 2, p * cell + cell - 2], fill=tuple(int(x) for x in c))
    sw.save(out / "palettes.png")


def main():
    if len(sys.argv) != 3:
        sys.exit("".join(open(__file__).readlines()[1:2]))
    src = Path(sys.argv[1])
    tex, uvs, skipped = read_glb(src)
    outside = int(((uvs < 0) | (uvs > 1)).any(axis=(1, 2)).sum())
    print(f"{src.name}: texture {tex.size[0]}x{tex.size[1]}, {len(uvs)} triangles ({skipped} primitives skipped), "
          f"UV u {uvs[..., 0].min():.4f}..{uvs[..., 0].max():.4f} v {uvs[..., 1].min():.4f}..{uvs[..., 1].max():.4f}, "
          f"{outside} triangles with a UV outside 0..1")
    slot = np.asarray(tex.resize((SLOT_W, SLOT_H), Image.LANCZOS))
    tri_uvs = uvs * [SLOT_W, SLOT_H]   # glTF's v already runs down the image; the square texture is squashed to 2:1
    r = build(slot, tri_uvs)
    previews(Path(sys.argv[2]) / src.stem, tex, slot, tri_uvs, r)
    print(json.dumps(r["error"]))


if __name__ == "__main__":
    main()
