# Trees in front of a building drawn into a File City South look (make.py: the tower, the library): where the picture's border foliage is nearer the camera than the building at a pixel, the foliage is put back over the building along the leaves' own edges.
# front(cam, idx, pal0, F, box, cover) -> alpha (H, W): 1 where the foliage of the picture before the building stays in
# front. The foliage: palette 0's "trees" colours (map_kitbash.colour_class) in clumps that touch the picture's edge
# or are big (the border tree line, not shaded lawn). Kept in front: the foliage the building's lower edge cuts (trees
# continuing below it are nearer the camera), grown back up into the building along the leaves (their own edges) for
# at most REACH pixels, and only where leaves CANOPY units up their pixel's ray would be nearer than the building's
# surface there (C.Frag depth) by MARGIN: so not over its upper walls, roof or the tower's high spikes and cables.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np  # noqa: E402
import common as C  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
from map_kitbash import colour_class  # noqa: E402

CANOPY = 800.0
MARGIN = 40.0
REACH = 34          # pixels the foliage may grow up into the building from its lower edge
JITTER = 700.0      # world units of noise (6-pixel clumps) on the depth test: the upper edge breaks into clumps
BIG = 2500          # a foliage clump of this many pixels or more counts even when it does not touch the edge


def mask(idx, pal0):
    """The border foliage: 'trees' pixels of the base picture in clumps touching the picture's edge or big."""
    cls = np.array([colour_class(tuple(int(v) for v in c[:3])) == "trees" for c in pal0])
    m = cls[idx]
    lab, n = ndi.label(m)
    if not n:
        return m
    sizes = ndi.sum(np.ones_like(lab), lab, np.arange(1, n + 1))
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    keep = np.zeros(n + 1, bool)
    for k in range(1, n + 1):
        keep[k] = k in edge or sizes[k - 1] >= BIG
    return keep[lab]


def canopy_depth(cam, H, W, h=CANOPY):
    """Camera depth of the point h units above the ground on each pixel's ray (DW1: y down)."""
    gy, gx = np.mgrid[0:H, 0:W] + 0.5
    h = np.broadcast_to(h, (H, W))
    dv = np.stack([(gx - cam.w2) / cam.h, (gy - cam.h2) / cam.h, np.ones_like(gx)], -1)
    dw = dv @ cam.R
    with np.errstate(divide="ignore", invalid="ignore"):
        s = (-h - cam.pos[1]) / dw[..., 1]
    return np.where(np.isfinite(s) & (s > 0), s, np.inf)


def building_depth(cam, F, box, H, W):
    """The building's camera depth at each pixel it covers (its fragments averaged), inf elsewhere."""
    q = F.P @ cam.R.T + cam.t
    d, cov = F.resolve(q[:, 2:3])
    out = np.full((H, W), np.inf)
    x0, y0, x1, y1 = box
    out[y0:y1, x0:x1] = np.where(cov > 0, d[..., 0] / np.maximum(cov, 1e-9), np.inf)
    return out


def front(cam, idx, pal0, F, box, cover, h=CANOPY, margin=MARGIN, reach=REACH, keep_clear=None):
    """Foliage that the building's lower edge cuts (the picture's trees just below it, nearer the camera) grown
    back up into the building along the foliage, at most `reach` pixels, and only where the leaves (h units up
    their pixel's ray) are nearer than the building there: bushes over its base and sides, not over its upper walls,
    roof or the tower's high cables; the trees the building replaces (above its lower edge) stay covered.
    keep_clear: pixels the foliage must leave alone (the library's portico, landing and steps, with a margin).
    The edge towards the building is made ragged and leafy (fine noise and the leaves' own light and dark), so it
    never runs as a smooth line or an even pixel staircase (2026-11-14 feedback on the first build)."""
    H, W = cover.shape
    fol = mask(idx, pal0)
    solid = cover > 0.5
    under = np.zeros_like(solid)
    for k in (1, 2, 3):
        under[k:] |= solid[:-k]
    seeds = fol & ~solid & under
    # crowns of different heights: the canopy height and the reach vary along the picture (smooth noise), so the top
    # of the foliage over the building is bumpy like treetops, not a straight line
    xs = np.arange(W, dtype=np.float64)
    n1 = C.fbm2(xs, np.zeros(W), 17, 18.0, 3)
    n2 = C.fbm2(xs, np.full(W, 50.0), 23, 9.0, 3)
    hh = h * (0.55 + 0.9 * n1)[None, :]
    gy, gx = np.mgrid[0:H, 0:W].astype(np.float64)
    jitter = (C.fbm2(gx.ravel(), gy.ravel(), 31, 6.0, 3).reshape(H, W) - 0.5) * JITTER   # clumps, not a line
    near = canopy_depth(cam, H, W, hh) < building_depth(cam, F, box, H, W) - margin + jitter
    rows = np.arange(H)[:, None]
    bottom = np.where(solid.any(0), H - 1 - np.argmax(solid[::-1], 0), -1)          # each column's lowest pixel
    cap = bottom - reach * (0.45 + 1.1 * n2)
    # thin parts (cables, spikes, poles: a few pixels across) stay whole: no dotted lines through the leaves
    thick = ndi.binary_dilation(ndi.binary_erosion(solid, iterations=2), iterations=3)
    allowed = (fol & (cover > 0.01) & near & (rows >= cap[None, :]) & thick) | seeds
    if keep_clear is not None:
        allowed &= ~keep_clear
    grown = seeds.copy()
    for _ in range(int(reach * 1.6)):
        nxt = ndi.binary_dilation(grown, structure=np.ones((3, 3), bool)) & allowed
        if (nxt == grown).all():
            break
        grown = nxt
    a = grown & (cover > 0.01)
    a = ndi.binary_opening(a, iterations=1) | (a & ndi.binary_erosion(fol, iterations=1))   # no lone specks
    lab, k = ndi.label(a, structure=np.ones((3, 3), bool))
    if k:                                                       # nor crumbs along beams and rails
        size = ndi.sum(np.ones_like(lab), lab, np.arange(1, k + 1))
        a = np.concatenate([[False], size >= 20])[lab]
    # a ragged, leafy edge where the foliage meets the visible building: near it, keep a pixel only where fine noise
    # and the leaf's own brightness (bright clusters over dark gaps) beat a threshold that falls with the distance
    visible = (cover > 0.01) & ~a
    if a.any() and visible.any():
        din = ndi.distance_transform_edt(~visible)
        lum = pal0[idx] @ np.array([0.3, 0.59, 0.11])
        leaf = np.clip(0.5 + (lum - ndi.gaussian_filter(lum, 2.0)) / 30.0, 0, 1)
        nf = C.fbm2(gx.ravel(), gy.ravel(), 41, 3.0, 2).reshape(H, W)
        score = 0.55 * nf + 0.45 * leaf
        a &= (din > 6) | (score > 0.78 - 0.07 * din)
        a = ndi.binary_opening(a, structure=np.ones((2, 2), bool)) | (a & (din > 3))     # no single-pixel spikes
    if keep_clear is not None:
        a &= ~keep_clear
    soft = ndi.gaussian_filter(a.astype(np.float64), 0.5)
    out = np.where(fol, np.maximum(a, soft), soft * 0.5)
    if keep_clear is not None:
        out = np.where(keep_clear, 0.0, out)
    return np.clip(out, 0, 1)
