# Fills the strips a zoomed-out screen picture gains at its edges (make.py zoom_screen pads it to whole tiles) with
# patches of the picture's own trees and ground: image quilting (Efros & Freeman) in palette indices, so day / dusk /
# night stay right. Each strip is filled patch by patch along the edge; a patch is one of the best matches (squared
# error over the pixels already there, day colours) among the picture's patches of the same kind as the edge beside it
# (trees beside trees, grass / dirt beside ground; beside anything else, the shed's cut roof, trees, matched to the
# strip only), and it is cut in along the seams of least difference: one across the strip into the old picture's edge,
# one along it into the patch before. Mirroring the edge instead made kaleidoscopes; plain best matches picked flat
# grass beside the trees and left straight seams.
import numpy as np

B, O, STRIDE = 48, 10, 4                 # patch length along the strip, overlap, candidate step (pixels)
GROUND = ("grass", "dirt")


def seam(E):
    """Min-cost path down the rows of E (h, w), one column per row, moving at most one column a row: its columns."""
    h, w = E.shape
    C = E.copy()
    back = np.zeros((h, w), np.int64)
    for y in range(1, h):
        prev = np.stack([np.r_[np.inf, C[y - 1, :-1]], C[y - 1], np.r_[C[y - 1, 1:], np.inf]])
        k = prev.argmin(0)
        back[y] = np.arange(w) + k - 1
        C[y] += prev[k, np.arange(w)]
    path = np.empty(h, np.int64)
    path[-1] = C[-1].argmin()
    for y in range(h - 1, 0, -1):
        path[y - 1] = back[y, path[y]]
    return path


def _strip(idx, done, orig, cls, rgb, masks, pal_rgb, cls_of_index, width, rng):
    """Fill columns 0 .. width - 1 (the strip at the left edge), top to bottom. All arrays are views (H, W[, 3])."""
    H, W = idx.shape
    wb = width + O                                                 # patch width: the strip and O old columns
    tree = cls == "trees"
    ground = np.isin(cls, GROUND)
    corners, share = [], []
    for y in range(0, H - B + 1, STRIDE):
        for x in range(0, W - wb + 1, STRIDE):
            if orig[y:y + B, x:x + wb].all():
                t, g = tree[y:y + B, x:x + wb].mean(), ground[y:y + B, x:x + wb].mean()
                if t + g >= 0.85:
                    corners.append((y, x))
                    share.append(t)
    if not corners:
        raise SystemExit("outpaint: no tree / ground patches to fill the picture's edges with")
    corners, share = np.array(corners), np.array(share)
    yy, xx = np.mgrid[0:B, 0:wb]
    P = rgb[corners[:, 0, None, None] + yy, corners[:, 1, None, None] + xx].reshape(len(corners), -1)
    P2 = P ** 2
    pools = {"trees": np.nonzero(share >= 0.85)[0], "ground": np.nonzero(share <= 0.15)[0],
             "all": np.arange(len(corners))}
    pools = {k: (v if len(v) else pools["all"]) for k, v in pools.items()}
    todo_rows = np.nonzero((~done[:, :width]).any(1))[0]
    if not len(todo_rows):
        return
    first, last = todo_rows[0], todo_rows[-1]
    y0 = max(first - O, 0)
    while y0 <= last:
        y1 = min(y0 + B, H)
        h = y1 - y0
        win = (slice(y0, y1), slice(0, wb))
        side = orig[y0:y1, width:wb]                               # the old picture beside the strip
        t_, g_ = tree[y0:y1, width:wb][side].mean(), ground[y0:y1, width:wb][side].mean()
        natural = t_ + g_ >= 0.6
        pool = pools["trees" if t_ >= 0.6 or not natural else "ground" if g_ >= 0.6 else "all"]
        have = done[win].copy()
        if not natural:                                            # match the strip only; keep the old edge as it is
            have[:, width:] = False
        m = np.zeros((B, wb, 3))
        m[:h] = have[..., None]
        t = np.zeros((B, wb, 3))
        t[:h] = rgb[win]
        m, t = m.ravel(), t.ravel()
        if m.any():
            err = P2[pool] @ m - 2 * (P[pool] @ (m * t)) + (m * t * t).sum()
            pick = pool[rng.choice(np.argsort(err)[:4])]
        else:
            pick = rng.choice(pool)
        cy, cx = corners[pick]
        src = (slice(cy, cy + h), slice(cx, cx + wb))
        diff = ((rgb[src] - rgb[win]) ** 2).sum(-1)
        take = np.zeros((h, wb), bool)
        # across: into the old edge (columns width .. wb - 1) along the least difference
        if natural:
            cut = width + seam(diff[:, width:])
        else:
            cut = np.full(h, width)
        take |= np.arange(wb)[None, :] < cut[:, None]
        take |= ~orig[win] & ~done[win]                            # a corner of the next strip: fill it now too
        # along: into the patch before (its last O rows) along the least difference
        if y0 > 0 and done[y0:y0 + O, :width].all():
            rcut = seam(diff[:O].T)                                # a row per column
            take &= np.arange(h)[:, None] >= rcut[None, :]
        take[max(last + 1 - y0, 0):] = False                       # not past the strip's end (a corner done before)
        sub = idx[win]
        sub[take] = idx[src][take]
        for m_ in masks:
            s_ = m_[win]
            s_[take] = m_[src][take]
        rgb[win][take] = pal_rgb[idx[win][take]]
        cls[win][take] = np.asarray(cls_of_index)[idx[win][take]]
        d_ = done[win]
        d_[take] = True
        if y1 >= H:
            break
        y0 += B - O
    if not done[:, :width].all():
        raise SystemExit(f"outpaint: {int((~done[:, :width]).sum())} pixels of a strip left unfilled")


def fill(idx, known, pal_rgb, cls_of_index, masks=(), seed=1):
    """idx (H, W) palette indices with `known` (H, W) bool (the old picture): the rest filled. pal_rgb (256, 3) the
    day palette; cls_of_index: colour class per palette index; masks: (H, W) arrays carried along with the patches."""
    rng = np.random.default_rng(seed)
    idx = np.array(idx)
    masks = [np.array(m, np.float64) for m in masks]
    if known.all():
        return idx, masks
    H, W = idx.shape
    cls = np.asarray(cls_of_index, dtype=object)[idx]
    rgb = pal_rgb[idx].astype(np.float64)
    done = known.copy()
    orig = known.copy()
    kr, kc = np.nonzero(known.any(1))[0], np.nonzero(known.any(0))[0]
    widths = {"left": kc.min(), "right": W - 1 - kc.max(), "top": kr.min(), "bottom": H - 1 - kr.max()}
    if max(widths.values()) + O > W:
        raise SystemExit("outpaint: strips wider than the picture")
    # each strip as the left strip of a view: flipped (right), transposed (top), both (bottom); sides first
    views = {"left": lambda a: a, "right": lambda a: a[:, ::-1], "top": lambda a: a.swapaxes(0, 1),
             "bottom": lambda a: a[::-1].swapaxes(0, 1)}
    for side in ("left", "right", "top", "bottom"):
        if widths[side] <= 0:
            continue
        v = views[side]
        _strip(v(idx), v(done), v(orig), v(cls), v(rgb), [v(m) for m in masks], pal_rgb, cls_of_index,
               widths[side], rng)
    return idx, masks
