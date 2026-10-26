# A full-colour picture of a DW1 screen -> one 256-colour picture with the screen's three time-of-day palettes
# (day, dusk, night), rebuilt from the picture itself.
# - Targets: each pixel's day colour is the picture; its dusk / night colours are predicted from the base screen's
#   own palettes at that pixel: the ratio between the base pixel's dusk (night) and day colour (per channel), so
#   regraded grass keeps the base's own evening and night look texel for texel; on new surfaces (a crater) the ratio is
#   blurred (the ground's light there, without the grass texture). Light the art gives off (the crater's glow) is
#   kept at dusk and most of it at night instead of being darkened.
# - Palette: weighted k-means over the 9 values (day, dusk, night RGB) of every pixel; new surfaces weigh more, so
#   small features (cracks, circuit tracks) keep their own colours. Slot 0 stays see-through (0x0000) for the base's
#   see-through pixels.
# - Pixels: the nearest entry over day, dusk and night together; an ordered (Bayer 4 x 4) dither only on smooth new
#   surfaces where the nearest entry misses by more than a few steps (lines and edges stay crisp).
import numpy as np
from scipy import ndimage as ndi

EXP = np.array([(v << 3) | (v >> 2) for v in range(32)], np.float64)   # 5-bit -> 8-bit (dw1_map.ps1_rgb)
TIME_W = np.array([1.0, 0.6, 0.8])                                      # day, dusk, night
CHAN_W = np.array([2.0, 4.0, 3.0])                                      # r, g, b
SCALE = np.sqrt(TIME_W[:, None] * CHAN_W[None, :]).ravel()              # the 9-D space's axes
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], np.float64) / 16 - 15 / 32


def ps1_rgb(c):
    r, g, b = c & 31, (c >> 5) & 31, (c >> 10) & 31
    return EXP[r], EXP[g], EXP[b]


def palettes_rgb(words):
    return np.array([[ps1_rgb(c) for c in p] for p in words], np.float64)   # (times, 256, 3)


def to5(c):
    """Float 0..255 colours -> the nearest 5-bit values (as dw1_map.ps1_rgb expands them)."""
    return np.abs(np.clip(c, 0, 255)[..., None] - EXP).argmin(-1)


def targets(rgb, emissive, changed, idx, pals, keep=(1.0, 1.0, 0.85), sigma=5.0, regrade=None):
    """(times, H, W, 3) target colours: day = the picture; dusk / night by the base pixel's own palette ratios
    (blurred on new surfaces); emissive light kept by `keep` per time. regrade: (mask (H, W) 0..1, per-time ratios
    (times, 3)): where a surface replaced the base's ground (look 4's stone floor over the lawn), the ratios of the
    surface it stands for instead of the lawn's (the lawn's dusk turns grey stone magenta)."""
    rgb = np.clip(rgb, 0, 255)
    E = np.minimum(np.clip(emissive, 0, None), rgb)
    ch = np.clip(changed, 0, 1)[..., None]
    base0 = pals[0][idx]
    out = []
    for t in range(len(pals)):
        ratio = (pals[t][idx] + 8) / (base0 + 8)
        if t:
            ratio = ch * ndi.gaussian_filter(ratio, (sigma, sigma, 0), mode="nearest") + (1 - ch) * ratio
            if regrade is not None:
                m = np.clip(regrade[0], 0, 1)[..., None]
                ratio = ratio * (1 - m) + np.asarray(regrade[1][t], np.float64) * m
        out.append(np.clip((rgb - E + 8) * ratio - 8 + E * keep[t], 0, 255))
    return np.stack(out)


def class_ratios(idx, pals, classes, name):
    """The base's median per-time palette ratio (times, 3) over its pixels of colour class `name`."""
    m = np.asarray(classes)[idx] == name
    b0 = pals[0][idx][m] + 8
    return np.stack([np.median((pals[t][idx][m] + 8) / b0, 0) for t in range(len(pals))])


def nearest(X, Cn, chunk=1 << 16):
    """Index of the nearest row of Cn for every row of X (squared Euclidean) and the squared distance."""
    cc = (Cn ** 2).sum(1)
    lab = np.empty(len(X), np.int64)
    dist = np.empty(len(X))
    for s in range(0, len(X), chunk):
        x = X[s:s + chunk]
        d = (x ** 2).sum(1)[:, None] - 2 * x @ Cn.T + cc[None]
        k = d.argmin(1)
        lab[s:s + chunk] = k
        dist[s:s + chunk] = np.maximum(d[np.arange(len(x)), k], 0)
    return lab, dist


def kmeans(X, w, K, iters=40, seed=1):
    """Weighted k-means (k-means++ start) of the rows of X; returns the centres."""
    rng = np.random.default_rng(seed)
    p = w / w.sum()
    cen = [X[rng.choice(len(X), p=p)]]
    d = ((X - cen[0]) ** 2).sum(1)
    for _ in range(K - 1):
        q = w * d
        cen.append(X[rng.choice(len(X), p=q / q.sum())])
        d = np.minimum(d, ((X - cen[-1]) ** 2).sum(1))
    Cn = np.array(cen)
    for _ in range(iters):
        lab, dist = nearest(X, Cn)
        sw = np.bincount(lab, w, K)
        new = np.stack([np.bincount(lab, w * X[:, j], K) for j in range(X.shape[1])], 1)
        ok = sw > 0
        moved = np.abs(new[ok] / sw[ok, None] - Cn[ok]).max() if ok.any() else 0
        Cn[ok] = new[ok] / sw[ok, None]
        for k in np.nonzero(~ok)[0]:   # an empty cluster takes the worst-fitting point
            Cn[k] = X[np.argmax(w * dist)]
            dist[np.argmax(w * dist)] = 0
        if moved < 0.05:
            break
    return Cn


def fit(T, idx, changed, see_through, K=255, dither=10.0, seed=1):
    """T: (times, H, W, 3) targets; see_through: pixels that stay index 0 (base slot 0, unchanged).
    Returns (index picture (H, W) uint8, palettes [times][256] PS1 words, report dict)."""
    nt, H, W, _ = T.shape
    X = np.concatenate([T[t] for t in range(nt)], -1).reshape(-1, 3 * nt)
    solid = ~see_through.ravel()
    ch = np.clip(changed, 0, 1).ravel()
    w_px = 1.0 + 3.0 * ch                                       # new surfaces weigh more
    Xi = np.round(X[solid]).astype(np.int16)
    uniq, inv = np.unique(Xi, axis=0, return_inverse=True)
    inv = inv.ravel()
    wu = np.bincount(inv, w_px[solid], len(uniq))
    Y = uniq.astype(np.float64) * SCALE
    Cn = kmeans(Y, wu, K, seed=seed)
    cols = Cn / SCALE                                           # (K, 9) RGB per time
    q = to5(cols.reshape(K, nt, 3))                             # 5-bit per channel per time
    pal_rgb = EXP[q]                                            # (K, times, 3)
    words = (q[..., 0] | q[..., 1] << 5 | q[..., 2] << 10) | 0x8000
    PY = pal_rgb.reshape(K, -1) * SCALE
    # pixels: nearest entry; an ordered dither on smooth new surfaces where that misses
    lab, dist = nearest(X * SCALE, PY)
    miss = np.sqrt(dist / SCALE.dot(SCALE))                     # about the RGB steps of the miss
    lum = T[0] @ [0.3, 0.59, 0.11]
    grad = np.hypot(ndi.sobel(lum, 0), ndi.sobel(lum, 1)) / 8
    smooth = np.clip(1 - ndi.maximum_filter(grad, 3) / 10.0, 0, 1)
    dw = (smooth * np.clip(changed, 0, 1)).ravel() * np.clip((miss - 4) / 6, 0, 1)
    if dither and dw.max() > 0:
        yy, xx = np.mgrid[0:H, 0:W]
        b = BAYER[yy % 4, xx % 4].ravel()
        sel = dw > 0
        Xd = X[sel].reshape(-1, nt, 3)
        Xd = Xd + (b[sel] * dw[sel] * dither)[:, None, None] * (Xd + 8) / (Xd[:, :1] + 8)
        lab[sel], _ = nearest(np.clip(Xd, 0, 255).reshape(-1, 3 * nt) * SCALE, PY)
    out = (lab + 1).astype(np.uint8)
    out[see_through.ravel()] = 0
    pals = [[0] + [int(v) for v in words[:, t]] for t in range(nt)]
    got = np.concatenate([np.zeros((1, nt, 3)), pal_rgb])[out].reshape(H, W, nt, 3).transpose(2, 0, 1, 3)
    err = np.abs(got - T).mean(-1)                              # (times, H, W) mean RGB error
    rep = dict(unique=len(uniq), dithered=int((dw > 0).sum()), used=len(np.unique(out)),
               err_mean=[float(e.mean()) for e in err],
               err_changed=[float(e[changed > 0.5].mean()) if (changed > 0.5).any() else 0.0 for e in err],
               err_p99=[float(np.percentile(e, 99)) for e in err])
    return out.reshape(H, W), pals, rep, got
