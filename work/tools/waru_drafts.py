# Rough drafts of WaruMonzaemon (type 70) touched by the rift, as palette swaps of his own texture (as the PS1 recolours enemies): W1 shadow bear, W2 glowing stitches, W3 his own colours with rift eyes / heart / bow, W4 a shadow bear glitching into the visions' wireframe; green and 10-win purple; writes work/out/rift_drafts/waru_sheet.png.
#   python -P -E work/tools/waru_drafts.py        (numpy, scipy, PIL; game art: work/out only)
# His texture is one 4-bit 256 x 128 TIM with five 16-colour CLUT rows (ALLTIM slot 70): 0 head (eyes 7-9), 1 fur and
# belly greys (stitches: the thin lines of 14-15), 2 tail (reds 1-5), 3 bow (reds 1-5) and the belly light (yellows
# 11-14), 4 claws. Parts: 0 body, 1 head, 2-3 tail, 4-6 the clawed arm (6 the claws), 7 the other arm, 8-9 legs. The model is posed
# with its first animation's bind pose (dw1_mmd export) and drawn orthographically with a plain key light.
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
import dw1_mmd as MM  # noqa: E402
import tim as T  # noqa: E402

OUT = ROOT / "work/out/rift_drafts"
DISK, DW1 = ROOT / "work/dw1/disks/us", ROOT / "work/dw1"
TYPE = 70
GREEN, PURPLE = np.array((60.0, 230.0, 110.0)), np.array((150.0, 50.0, 235.0))
NAMES = {"W1": "shadow bear", "W2": "glowing stitches", "W3": "own colours, rift eyes / heart / bow",
         "W4": "shadow bear glitching into wireframe"}
SIZE, SS = 300, 3
BG = np.array((14.0, 14.0, 18.0))


def model():
    """Posed vertices (n, 3; y up), faces [(row, (v...), (uv...))], object of each vertex, texture indices, palettes."""
    stem, bones, skel_name = MM.load_types(str(DW1))[TYPE]
    mmd = MM.Mmd.parse(MM.mmd_path(str(DISK), TYPE, stem).read_bytes())
    tim, _ = T.read_alltim_slot((DISK / "CHDAT/ALLTIM.TIM").read_bytes(), TYPE)
    skel = MM.load_skeleton(str(DW1), skel_name)
    mats = MM.world_matrices(skel, MM.bind_pose(mmd.anim.anims[mmd.anim.table[0]], bones))
    obj_bone = {o: b for b, (o, _) in enumerate(skel) if o >= 0}
    import struct
    V, faces, owner = [], [], []
    for oi, o in enumerate(mmd.tmd.objects):
        r, t = mats[obj_bone[oi]]
        base = len(V)
        for j in range(o["nv"]):
            v = struct.unpack_from("<3h", mmd.tmd.vpool, (o["v_index"] + j) * 8)
            x, y, z = [sum(r[i][k] * v[k] for k in range(3)) + t[i] for i in range(3)]
            V.append((x, -y, -z))
            owner.append(oi)
        for p in MM.decode_prims(o["prims"]):
            vs = [base + k for k in p["verts"]]
            uv = list(p["uvs"])
            if len(vs) == 4:
                faces.append(((p["cba"] - 0x7A00) >> 6, (vs[0], vs[1], vs[2]), (uv[0], uv[1], uv[2])))
                faces.append(((p["cba"] - 0x7A00) >> 6, (vs[1], vs[3], vs[2]), (uv[1], uv[3], uv[2])))
            else:
                faces.append(((p["cba"] - 0x7A00) >> 6, tuple(vs), tuple(uv)))
    idx = np.frombuffer(bytes(tim.indices()), np.uint8).reshape(tim.height, tim.width_px)
    pals = np.array([[c[:3] for c in tim.palette(r)] for r in range(5)], float)
    return np.array(V, float), faces, np.array(owner), idx, pals


def lumi(c):
    return c @ np.array([0.3, 0.55, 0.15])


def palettes(name, pals, L):
    """New CLUT rows and how much each colour glows (5 x 16)."""
    P, G = pals.copy(), np.zeros((5, 16))
    cold = np.array([0.82, 0.86, 1.0])
    deep = L * 0.35

    def darken(r, ids, k):
        for i in ids:
            P[r, i] = lumi(pals[r, i]) * k * cold

    def glow(r, ids, k=1.0):
        for i in ids:
            s = 0.55 + 0.45 * lumi(pals[r, i]) / 255
            P[r, i] = np.minimum(L * s * 1.1, 255)
            G[r, i] = k * s

    if name in ("W1", "W2", "W4"):
        fur = 0.38 if name != "W2" else 0.55
        darken(0, range(1, 7), fur)
        darken(1, range(0, 7), fur)
        darken(1, range(7, 12), fur * 1.1)
        darken(1, (12, 13), fur)
        darken(2, (6, 11, 12, 13), fur)
        darken(3, (0, 6, 7, 8, 9, 10), fur * 1.1)
        darken(2, range(7, 11), fur * 0.8)          # the tail
        darken(4, range(7, 16), fur)
        for r, i in [(r, k) for r in (2, 3) for k in range(1, 6)]:   # bow and tail: the rift's colour, deep
            P[r, i] = deep * (0.6 + lumi(pals[r, i]) / 255)
        darken(4, range(0, 7), 0.7)                  # the claws: cold steel
    if name == "W3":
        for r, i in [(r, k) for r in (2, 3) for k in range(1, 6)]:
            P[r, i] = deep * (0.6 + lumi(pals[r, i]) / 255) * 1.4
    glow(0, (7, 8, 9))                               # eyes
    glow(3, (11, 12, 13, 14))                        # the belly light
    return P, G


def stitches(idx):
    """Texels that are thin lines of the darkest fur colours (14-15): the stitches, not the dark patches."""
    d = np.isin(idx, (14, 15))
    return d & (ndi.uniform_filter(d.astype(float), 5) < 0.42)


def render(V, faces, owner, idx, P, G, yaw, wire_objs=None, L=GREEN, seed=1, texel_glow=None):
    c, s = np.cos(yaw), np.sin(yaw)
    X = np.stack([V[:, 0] * c + V[:, 2] * s, V[:, 1], -V[:, 0] * s + V[:, 2] * c], 1)
    lo, hi = X[:, :2].min(0), X[:, :2].max(0)
    k = (SIZE - 24) * SS / max(hi - lo)
    ctr = (hi + lo) / 2
    sx = (X[:, 0] - ctr[0]) * k + SIZE * SS / 2
    sy = (ctr[1] - X[:, 1]) * k + SIZE * SS / 2
    N = SIZE * SS
    img = np.tile(BG, (N, N, 1))
    E = np.zeros((N, N, 3))
    zb = np.full((N, N), -np.inf)
    light = np.array([0.4, 0.5, 0.75])
    light /= np.linalg.norm(light)
    rng = np.random.default_rng(seed)
    wires = []
    for row, vs, uv in faces:
        a, b, cc = vs
        if wire_objs and owner[a] in wire_objs and rng.random() < wire_objs[owner[a]]:
            wires.append(vs)      # a face gone: only its edges, in the visions' light
            continue
        x, y, z = sx[list(vs)], sy[list(vs)], X[list(vs), 2]
        det = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
        if abs(det) < 1e-9:
            continue
        x0, x1 = max(int(x.min()), 0), min(int(x.max()) + 1, N)
        y0, y1 = max(int(y.min()), 0), min(int(y.max()) + 1, N)
        if x0 >= x1 or y0 >= y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        l1 = ((gx - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (gy - y[0])) / det
        l2 = ((x[1] - x[0]) * (gy - y[0]) - (gx - x[0]) * (y[1] - y[0])) / det
        l0 = 1 - l1 - l2
        ins = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        zz = l0 * z[0] + l1 * z[1] + l2 * z[2]
        ok = ins & (zz > zb[y0:y1, x0:x1])
        if not ok.any():
            continue
        t = np.array(uv, float)
        u = np.clip((l0 * t[0, 0] + l1 * t[1, 0] + l2 * t[2, 0]).astype(int), 0, idx.shape[1] - 1)
        v = np.clip((l0 * t[0, 1] + l1 * t[1, 1] + l2 * t[2, 1]).astype(int), 0, idx.shape[0] - 1)
        n3 = np.cross(X[b] - X[a], X[cc] - X[a])
        n3 /= max(np.linalg.norm(n3), 1e-9)
        shade = 0.6 + 0.4 * abs(n3 @ light)
        ci = idx[v[ok], u[ok]]
        yy, xx = np.nonzero(ok)
        yy, xx = yy + y0, xx + x0
        zb[yy, xx] = zz[ok]
        g = G[row, ci]
        if texel_glow is not None and row in (0, 1):
            g = np.maximum(g, texel_glow[v[ok], u[ok]] * 1.0)
        g = g[:, None]
        if texel_glow is not None and row in (0, 1):
            img[yy, xx] = np.where(g > 0, L * 1.1, P[row, ci] * shade)
            E[yy, xx] = L * g * 0.8
            continue
        img[yy, xx] = P[row, ci] * (shade * (1 - g) + g)
        E[yy, xx] = P[row, ci] * g * 0.8
    if wires:   # the visions' wireframe: the gone faces' edges as lines of light, hidden behind solid faces
        m = np.zeros((N, N))
        eps = (X[:, 2].max() - X[:, 2].min()) * 0.03
        for vs in wires:
            for i, j in zip(vs, vs[1:] + vs[:1]):
                n = int(np.hypot(sx[j] - sx[i], sy[j] - sy[i])) + 2
                t = np.linspace(0, 1, n)
                px = np.clip((sx[i] + t * (sx[j] - sx[i])).astype(int), 0, N - 1)
                py = np.clip((sy[i] + t * (sy[j] - sy[i])).astype(int), 0, N - 1)
                pz = X[i, 2] + t * (X[j, 2] - X[i, 2])
                vis = pz >= zb[py, px] - eps
                m[py[vis], px[vis]] = 1
        m = ndi.maximum_filter(m, SS)[..., None]
        img = img * (1 - m) + np.minimum(L * 1.2 + 40, 255) * m
        E += m * L
    pic = img.reshape(SIZE, SS, SIZE, SS, 3).mean((1, 3))
    E = E.reshape(SIZE, SS, SIZE, SS, 3).mean((1, 3))
    pic = pic + ndi.gaussian_filter(E, (4, 4, 0)) * 1.2 + E * 0.4
    return np.clip(pic, 0, 255).astype(np.uint8)


def main():
    V, faces, owner, idx, pals = model()
    # the glitching parts (share of faces gone to wireframe): the clawed arm, some of the head
    glitch = {4: 0.75, 5: 0.75, 6: 0.5, 1: 0.3}
    sti = stitches(idx)
    views = [("front", 0.0, GREEN), ("three-quarter", -0.65, GREEN), ("three-quarter, 10 wins", -0.65, PURPLE)]
    rows = []
    for nm in NAMES:
        row = []
        for label, yaw, L in views:
            P, G = palettes(nm, pals, L)
            row.append((label, render(V, faces, owner, idx, P, G, yaw, glitch if nm == "W4" else None, L,
                                      texel_glow=sti if nm == "W2" else None)))
        rows.append((nm, row))
    # his own look for comparison
    P0, G0 = pals.copy(), np.zeros((5, 16))
    orig = render(V, faces, owner, idx, P0, G0, -0.65)
    sheet = Image.new("RGB", (4 * (SIZE + 6), len(rows) * (SIZE + 22)), (8, 8, 10))
    dr = ImageDraw.Draw(sheet)
    for r, (nm, row) in enumerate(rows):
        y = r * (SIZE + 22)
        dr.text((6, y + 4), f"{nm}: {NAMES[nm]}", fill=(255, 230, 120))
        for c, (label, pic) in enumerate(row):
            sheet.paste(Image.fromarray(pic), (c * (SIZE + 6), y + 18))
            dr.text((c * (SIZE + 6) + 6, y + 22), label, fill=(170, 170, 170))
    sheet.paste(Image.fromarray(orig), (3 * (SIZE + 6), 18))
    dr.text((3 * (SIZE + 6) + 6, 22), "today (for comparison)", fill=(170, 170, 170))
    OUT.mkdir(parents=True, exist_ok=True)
    sheet.save(OUT / "waru_sheet.png")
    print("sheet:", OUT / "waru_sheet.png")


if __name__ == "__main__":
    main()
