# The library in File City South (the user's pick C+, 2026-11-14: library_drafts2.py's stone manor, 2,100 x 1,150, two storeys, an arched double door in a portico): rendered through the look's camera and sun into the meadow's library looks (make.py "library": true), finished or under construction, with the nearer border trees kept in front (foliage.py).
# add(st, finished) -> the stage with the library drawn in, and its cells: blocked (its footprint and every cell whose
# ground it hides), the door (step-on 54: FCS01.dws section 54) and the arrival in front of the steps (exit 4: where
# the library's back door brings you out, facing away from the door).
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import common as C  # noqa: E402
import crater as K  # noqa: E402
import foliage as FO  # noqa: E402
import library_drafts as LD  # noqa: E402
import library_drafts2 as L2  # noqa: E402

SIZE = L2.SIZES["C+"]
DOOR_VALUE, ARRIVAL_EXIT = 54, 4
ARRIVAL_OUT = 330.0                 # the arrival: this far out from the foot of the steps


def entrance_zone(cam, c, e, n, H, W, margin_units=180.0, margin_px=4):
    """The portico, its landing and the five steps (and the future ones at the building site), as a picture mask
    with a margin: no foliage there (2026-11-14 feedback: the entrance must read clean, the player walks up there)."""
    from PIL import Image, ImageDraw
    from scipy import ndimage as ndi
    fr, half = SIZE["d"] / 2, (SIZE["portico_w"] + 180) / 2 + margin_units
    top = SIZE["portico_h"] + 70 + SIZE["portico_w"] * 0.28 + 60
    pts = []
    for a in (-half, half):
        for b in (fr - 60, fr + 740 + margin_units):
            g = c + e * a + n * b
            for hgt in (0.0, top):
                pts.append([g[0], -hgt, g[1]])
    px, py, _ = cam.project(np.array(pts))
    from scipy.spatial import ConvexHull
    hv = ConvexHull(np.stack([px, py], 1)).vertices
    im = Image.new("L", (W, H), 0)
    ImageDraw.Draw(im).polygon([(float(px[i]), float(py[i])) for i in hv], fill=255)
    m = np.asarray(im) > 0
    return ndi.binary_dilation(m, iterations=margin_px)


def add(st, finished=True):
    scr = st["scr"]
    cam = C.camera(scr)
    img = st["rgb"]
    H, W = img.shape[:2]
    meshes, c, e, n, fp, door_pt, door_n = L2.manor(SIZE, "finished" if finished else "construction")
    Pw, tris, mats = LD.merge([m for m in meshes if m.P])
    px, py, _ = cam.project(Pw)
    box = (max(0, int(px.min()) - 2), max(0, int(py.min()) - 2), min(W, int(px.max()) + 3), min(H, int(py.max()) + 3))
    F = C.Frag(cam, Pw, tris, box, 3)
    L = C.sun_dir(cam)
    lit, _, _ = K.light(F.P, F.N, Pw, tris, cam, L, nsky=24)
    sw, rock = LD.swatches(), K.rock_texture()
    alb, em = np.zeros((len(F.P), 3)), np.zeros((len(F.P), 3))
    fm = mats[F.t]
    for mat in set(fm):
        s = fm == mat
        alb[s], em[s] = LD.shade(mat, F.P[s], F.N[s], sw, rock)
    col = alb * lit[:, None] + em
    reg, _ = F.resolve(np.concatenate([col, np.ones((len(col), 1)), em], 1))
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    near = ok & (np.hypot(g[:, 0] - c[0], g[:, 2] - c[1]) < 3200)
    gl = np.ones(H * W)
    gl[near] = np.minimum(K.light(g[near], np.tile([0.0, -1.0, 0.0], (int(near.sum()), 1)), Pw, tris, cam, L,
                                  nsky=24)[0], 1.0)
    gl = gl.reshape(H, W)
    out = img * (0.4 + 0.6 * gl)[..., None]
    ground = out.copy()
    x0, y0, x1, y1 = box
    a = reg[..., 3:4]
    out[y0:y1, x0:x1] = reg[..., :3] + out[y0:y1, x0:x1] * (1 - a)
    glow = np.zeros_like(img)
    glow[y0:y1, x0:x1] = reg[..., 4:7]
    cover = np.zeros((H, W))
    cover[y0:y1, x0:x1] = a[..., 0]
    pal0 = np.array([C.D.ps1_rgb(w) for w in scr["tfs"]["palettes"][0]], np.float64)
    fa = FO.front(cam, st["idx"], pal0, F, box, cover, keep_clear=entrance_zone(cam, c, e, n, H, W))
    out = out * (1 - fa[..., None]) + ground * fa[..., None]
    glow = glow * (1 - fa[..., None])
    bloom = 0.3 * C.blur(glow, 2.0) + 0.15 * C.blur(glow, 6.0)
    out = np.clip(out + bloom, 0, 255)
    E = st["emissive"] * (1 - cover[..., None]) + glow + bloom
    seen = cover * (1 - fa)
    changed = np.maximum(st["changed"], np.clip(seen + (1 - gl) * 2, 0, 1))
    blocked, door, _ = LD.cells(cover, fp, door_pt, door_n, door_w=SIZE["door_w"] / 2 + 60)
    ap = door_pt + door_n * ARRIVAL_OUT
    rot = round(math.atan2(-door_n[0], -door_n[1]) / (2 * math.pi) * 4096) % 4096   # 0 faces -z, 3072 +x
    st = dict(st, rgb=out, emissive=E, changed=changed, library_front=fa)
    return st, {"blocked": blocked, "door": door, "arrival": (round(ap[0]), round(ap[1]), rot),
                "door_world": (round(door_pt[0]), round(door_pt[1]))}
