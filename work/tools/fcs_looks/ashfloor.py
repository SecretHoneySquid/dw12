# File City South's lawn replaced by another screen's ground, for the charred look (the user: Ancient Dino Region's
# screen 83 "might have good floor instead of charred grass"): its bleached stone floor rectified top-down through its
# own camera, its dark tufts and stones filled in, quilted into a floor as big as the lawn (synth: patches of the
# floor's sharp parts cut in along their seams of least difference; mirror tiling made wavy kaleidoscopes, the user:
# "some weird wavy effect on the ground") and laid over the lawn's ground through FCS's camera, keeping the lawn's broad
# light and tree shadows. The trees stay as the char grade made them.
import math

import numpy as np

from scipy import ndimage as ndi

import common as C
import dw1_map as D
from map_kitbash import colour_class
from outpaint import seam

SRC = 83                                    # Ancient Dino Region (KODA03): bleached stone with fine cracks
BOX = (-500.0, 2300.0, -1900.0, -350.0)     # its open floor in its own world (x0, x1, z0, z1): no rocks, no shadows
PPU = 0.25                                  # texture pixels per world unit


def texture():
    """The source floor, top-down, with dark tufts / stones filled from their surroundings: (image, x0, z1, ppu,
    sharp: the pixels that are the floor itself, not filled)."""
    x0, x1, z0, z1 = BOX
    img, ok = C.rectify(C.screen_dir(SRC), x0, x1, z0, z1, PPU, median=0)
    lum = img @ [0.3, 0.59, 0.11]
    med = np.median(lum[ok])
    good = ok & (lum > 0.72 * med)
    good = ~C.blur((~good).astype(np.float64), 1.5).__ge__(0.15) & good
    sharp = good.copy()
    fill = img * good[..., None]
    w = good.astype(np.float64)
    for s in (2, 4, 8, 16, 32):             # normalised convolution: fill the holes from the nearby floor
        num, den = np.stack([C.blur(fill[..., c], s) for c in range(3)], -1), C.blur(w, s)
        hole = ~good & (den > 1e-3)
        img = np.where(hole[..., None], num / np.maximum(den, 1e-6)[..., None], img)
        fill, w = img * (good | hole)[..., None], (good | hole).astype(np.float64)
        good = good | hole
    return img, x0, z1, PPU, sharp


def synth(tex, ok, out_h, out_w, seed=5, size=80, over=20, stride=4):
    """A floor (out_h, out_w, 3) quilted from tex's patches (size x size, nearly all `ok`, and their mirror images):
    row by row each patch is picked among the close matches over its overlaps with the patches left of and above it
    (colours at half size), less often the more it was used already and never from where its neighbours came (a
    mirror image beside its original makes a butterfly), then cut in along
    the seams of least difference (outpaint.seam), the cut softened by a pixel."""
    rng = np.random.default_rng(seed)

    def half(a):
        return (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2]) / 4
    versions = [(tex, ok), (tex[:, ::-1], ok[:, ::-1]), (tex[::-1], ok[::-1]), (tex[::-1, ::-1], ok[::-1, ::-1])]
    s2, o2 = size // 2, over // 2
    cands, left, top, at = [], [], [], []
    for vi, (t_, k_) in enumerate(versions):
        th, tw = t_.shape[:2]
        h2 = half(t_[:th // 2 * 2, :tw // 2 * 2])
        for y in range(0, th - size + 1, stride):
            for x in range(0, tw - size + 1, stride):
                if k_[y:y + size, x:x + size].mean() >= 0.97:
                    cands.append((vi, y, x))
                    at.append((th - size - y if vi >= 2 else y, tw - size - x if vi % 2 else x))   # in tex
                    left.append(h2[y // 2:y // 2 + s2, x // 2:x // 2 + o2].ravel())
                    top.append(h2[y // 2:y // 2 + o2, x // 2:x // 2 + s2].ravel())
    if len(cands) < 40:
        raise SystemExit(f"ashfloor: only {len(cands)} clean patches in the source floor")
    left, top = np.array(left, np.float32), np.array(top, np.float32)
    at = np.array(at)
    l2, t2 = (left ** 2).sum(1), (top ** 2).sum(1)
    used = np.zeros(len(cands))
    step = size - over
    ny, nx = -(-(out_h - over) // step), -(-(out_w - over) // step)
    out = np.zeros((ny * step + over, nx * step + over, 3))
    have = np.zeros(out.shape[:2], bool)
    pick = np.full((ny, nx), -1)
    for i in range(ny):
        for j in range(nx):
            y, x = i * step, j * step
            err = np.zeros(len(cands), np.float32)
            if j:
                t = half(out[y:y + size, x:x + over]).ravel().astype(np.float32)
                err += l2 - 2 * left @ t + (t * t).sum()
            if i:
                t = half(out[y:y + over, x:x + size]).ravel().astype(np.float32)
                err += t2 - 2 * top @ t + (t * t).sum()
            err = np.maximum(err, 0)
            near = [pick[a, b] for a, b in ((i, j - 1), (i - 1, j), (i - 1, j - 1), (i - 1, j + 1))
                    if 0 <= a and 0 <= b < nx and pick[a, b] >= 0]
            clash = np.zeros(len(cands), bool)
            for n in near:
                clash |= (np.abs(at[:, 0] - at[n, 0]) < size) & (np.abs(at[:, 1] - at[n, 1]) < size)
            order = np.argsort(np.where(clash, np.inf, err))[:40]
            e = err[order]
            w = np.exp(-(e - e[0]) / (0.25 * e[0] + 1e-6)) / (1 + used[order]) ** 2 if (i or j) else np.ones(len(order))
            k = order[rng.choice(len(order), p=w / w.sum())] if (i or j) else rng.integers(len(cands))
            pick[i, j] = k
            used[k] += 1
            vi, py, px = cands[k]
            patch = versions[vi][0][py:py + size, px:px + size]
            win = (slice(y, y + size), slice(x, x + size))
            take = np.ones((size, size), bool)
            if j:
                c = seam(((patch[:, :over] - out[y:y + size, x:x + over]) ** 2).sum(-1))
                take &= np.arange(size)[None, :] >= c[:, None]
            if i:
                r = seam(((patch[:over] - out[y:y + over, x:x + size]) ** 2).sum(-1).T)
                take &= np.arange(size)[:, None] >= r[None, :]
            soft = np.where(have[win], ndi.gaussian_filter(take.astype(np.float64), 1.0), 1.0)[..., None]
            out[win] = out[win] * (1 - soft) + patch * soft
            have[win] = True
    return out[:out_h, :out_w]


def lawn_mask(scr, idx, pal, coll):
    """Pixels of the base picture that show the meadow's ground, softened at the edge: the base recipe's fill pixels
    that nothing was pasted over (base/ground_mask.png, written by make.py), or else grass-coloured pixels seen on a
    walkable cell (which steps along the 100-unit cells)."""
    from PIL import Image
    gm = C.FCS / "ground_mask.png"
    if gm.exists():
        H, W = idx.shape
        g, ok = C.camera(scr).ground(*[a.ravel() + 0.5 for a in np.mgrid[0:H, 0:W][::-1]])
        m = np.asarray(Image.open(gm), np.float64) / 255
        return np.clip(C.blur(m, 1.0) * 1.3 - 0.15, 0, 1), g.reshape(H, W, 3), ok.reshape(H, W)
    cls = np.array([colour_class(tuple(int(v) for v in c)) for c in pal])
    green = np.isin(cls, ["grass", "trees"])[idx]
    H, W = idx.shape
    cam = C.camera(scr)
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    tx = np.floor(g[:, 0] / 100).astype(int) + 50
    tz = 50 - np.ceil(g[:, 2] / 100).astype(int)
    inside = ok & (tx >= 0) & (tx < 100) & (tz >= 0) & (tz < 100)
    walk = np.zeros(H * W, bool)
    cells = np.frombuffer(bytes(coll), np.uint8)
    walk[inside] = cells[tz[inside] * 100 + tx[inside]] != 0x80
    m = (green & walk.reshape(H, W)).astype(np.float64)
    return np.clip(C.blur(m, 1.2) * 1.4 - 0.2, 0, 1), g.reshape(H, W, 3), ok.reshape(H, W)


def apply(img, base_rgb, scr, idx, pal, coll, tone=(0.70, 0.68, 0.66)):
    """(img (the graded picture) with the lawn replaced by the source floor, the floor's mask 0..1); base_rgb is the
    ungraded base picture (for its broad light: tree shadows, the darker edges)."""
    tex, _, _, ppu, sharp = texture()
    m, g, ok = lawn_mask(scr, idx, pal, coll)
    on = (m > 0.01) & ok
    gx0, gx1 = g[..., 0][on].min() - 20, g[..., 0][on].max() + 20       # the lawn's ground, world x / z
    gz0, gz1 = g[..., 2][on].min() - 20, g[..., 2][on].max() + 20
    big = synth(tex, sharp, int((gz1 - gz0) * ppu) + 2, int((gx1 - gx0) * ppu) + 2)
    u = (g[..., 0] - gx0) * ppu
    v = (gz1 - g[..., 2]) * ppu
    floor = C.sample(big, u, v) * np.array(tone)
    lum = base_rgb @ [0.3, 0.59, 0.11]
    lawn = m > 0.5
    ref = np.median(lum[lawn]) if lawn.any() else 1.0
    broad = np.clip(C.blur(lum * lawn, 10) / np.maximum(C.blur(lawn.astype(np.float64), 10), 1e-3) / ref, 0.3, 1.15)
    floor = floor * broad[..., None]
    return img * (1 - m[..., None]) + floor * m[..., None], m
