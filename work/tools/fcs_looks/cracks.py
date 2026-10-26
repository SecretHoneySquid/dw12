# Real DW1 crack art (Great Canyon screens 38 / 41) as relief decals: in each source screen the fissure is measured
# as a brightness ratio against the local ground (dark gap < 1 < lit lip), the metal staples painted across them are
# filled in, the sandstone grain away from the fissure is dropped; then a decal is warped onto File City South's
# ground through both cameras (source ground point <- similarity transform <- FCS ground point), so the crack lies
# exactly in FCS's perspective, and applied to the grass: the gap becomes dark soil, the lips catch the light.
#   python -P -E work/tools/fcs_looks/cracks.py   (writes work/out/fcs_looks/cache/crack_*.png previews)
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
import common as C  # noqa: E402


# source crops: screen, box in source pixels, a polygon (source pixels) around the crack, threshold of the gap
SOURCES = {
    # s41: a loop of fissures splitting the canyon floor into slabs (two staples across it)
    "loop41": dict(screen=41, box=(60, 170, 200, 420), thr=0.62, minarea=30,
                   poly=[(78, 196), (128, 182), (175, 236), (172, 300), (166, 352), (148, 374), (118, 372),
                         (100, 352), (92, 320), (92, 262)]),
    # s38: a long jagged fissure across a ledge (three staples)
    "long38": dict(screen=38, box=(160, 500, 400, 730), thr=0.80, minarea=4, band=(4.0, 8.0),
                   line=[(368, 520), (357, 537), (337, 547), (323, 560), (313, 580), (310, 590), (307, 607),
                         (300, 617), (283, 627), (270, 637), (257, 647), (247, 653), (237, 663), (227, 677),
                         (213, 687), (200, 697), (190, 707)],
                   poly=[(352, 512), (390, 520), (372, 560), (330, 610), (300, 640), (250, 680), (215, 712),
                         (180, 726), (172, 700), (210, 668), (262, 628), (300, 590), (330, 548)]),
}


def staples(rgb):
    """The grey metal staples: low saturation, not sand-coloured."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    grey = (b > r - 18) & (rgb.max(-1) > 60)
    return ndi.binary_dilation(grey, iterations=2)


def inpaint(L, hole, n=80):
    out = L.copy()
    known = ~hole
    out[hole] = L[known].mean()
    for _ in range(n):
        sm = ndi.uniform_filter(out, 3)
        out[hole] = sm[hole]
    return out


class Decal:
    def __init__(self, name):
        s = SOURCES[name]
        self.name = name
        scr, img = C.screen_rgb(C.screen_dir(s['screen']))
        self.scr = scr
        self.cam = C.R.Camera(scr["setup"])
        x0, y0, x1, y1 = s["box"]
        rgb = img[y0:y1, x0:x1]
        L = rgb @ [0.3, 0.59, 0.11]
        st = staples(rgb)
        L = inpaint(L, st)
        base = ndi.median_filter(L, 31)
        base = ndi.gaussian_filter(base, 4)
        ratio = np.clip(L / np.maximum(base, 1), 0, 1.8)
        gap = ratio < s["thr"]
        if s.get("close"):
            gap = ndi.binary_closing(gap, iterations=s["close"])
        lab, n = ndi.label(gap)
        if n:
            area = ndi.sum(np.ones_like(L), lab, np.arange(1, n + 1))
            keep = np.zeros(n + 1, bool)
            keep[1:] = area >= s["minarea"]
            gap = keep[lab]
        m = Image.new("L", (x1 - x0, y1 - y0))
        ImageDraw.Draw(m).polygon([(px - x0, py - y0) for px, py in s["poly"]], fill=255)
        poly = np.asarray(m, np.float64) / 255
        if "line" in s:     # a traced centre line: keep a band around it only (the sandstone is speckled)
            lm = Image.new("L", (x1 - x0, y1 - y0))
            ImageDraw.Draw(lm).line([(px - x0, py - y0) for px, py in s["line"]], fill=255, width=1)
            dist = ndi.distance_transform_edt(np.asarray(lm) == 0)
            band = C.smoothstep(s["band"][1], s["band"][0], dist)
            gap = gap & (band > 0.5)
            poly = poly * band
        near = ndi.gaussian_filter(ndi.binary_dilation(gap, iterations=3).astype(np.float64), 1.5)
        w = np.clip(near * 1.4, 0, 1) * ndi.gaussian_filter(poly, 3)
        rel = 1 + (ratio - 1) * w                 # relief: < 1 gap / shade, > 1 lit lip
        dark, light = np.minimum(rel, 1), np.maximum(rel, 1)
        grow = s.get("grow", 1)                   # widen the gap a little (it is thin at FCS's scale)
        if grow:
            dark = 0.65 * ndi.grey_erosion(dark, size=(2 * grow + 1, 2 * grow + 1)) + 0.35 * dark
            gap = ndi.binary_dilation(gap, iterations=grow)
        self.rel = dark * light
        self.gap = ndi.gaussian_filter(gap.astype(np.float64), 0.7) * np.clip(w * 1.5, 0, 1)
        self.box = (x0, y0)
        self.rgb = rgb
        # the decal's own ground centre (world x, z) on the source screen's walk plane
        ys, xs = np.nonzero(w > 0.5)
        g, ok = self.cam.ground(xs + x0 + 0.5, ys + y0 + 0.5)
        g = g[ok][:, [0, 2]]
        self.centre = g.mean(0)
        ev, evec = np.linalg.eigh(np.cov((g - self.centre).T))
        ax = evec[:, 1]
        self.axis = math.atan2(ax[1], ax[0])            # world direction of the decal's long axis (source)
        along = (g - self.centre) @ ax
        self.length = float(np.ptp(along))
        self.span = (float(along.min()), float(along.max()))

    def warp(self, cam, H, W, at, angle=0.0, scale=1.0, mirror=False, box=None):
        """(rel, gap) over the FCS picture: the decal (its centre at FCS world (x, z) `at`) scaled, its long axis
        along the FCS world direction `angle` (radians; 0 = +x, screen right; pi / 2 = +z, away), optionally
        mirrored across that axis."""
        theta = angle - self.axis
        x0, y0, x1, y1 = box or (0, 0, W, H)
        gy, gx = np.mgrid[y0:y1, x0:x1]
        g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
        d = (g[:, [0, 2]] - np.asarray(at)) / scale
        ca, sa = math.cos(-angle), math.sin(-angle)
        ax_, pp = ca * d[:, 0] - sa * d[:, 1], sa * d[:, 0] + ca * d[:, 1]   # along / across the laid axis
        if mirror:
            pp = -pp
        cs, ss_ = math.cos(self.axis), math.sin(self.axis)
        lx, lz = cs * ax_ - ss_ * pp, ss_ * ax_ + cs * pp
        o = self.centre
        P = np.stack([lx + o[0], np.zeros_like(lx), lz + o[1]], 1)
        px, py, pz = self.cam.project(P)
        px, py = px - self.box[0], py - self.box[1]
        h, w = self.rel.shape
        inside = ok & (px > 1) & (px < w - 1) & (py > 1) & (py < h - 1)
        rel = np.ones(len(px))
        gap = np.zeros(len(px))
        rel[inside] = C.sample(self.rel, px[inside], py[inside])
        gap[inside] = C.sample(self.gap, px[inside], py[inside])
        out_r = np.ones((H, W))
        out_g = np.zeros((H, W))
        out_r[y0:y1, x0:x1] = rel.reshape(y1 - y0, x1 - x0)
        out_g[y0:y1, x0:x1] = gap.reshape(y1 - y0, x1 - x0)
        return out_r, out_g


def combine(parts):
    """Several warped decals: relief multiplies, gaps add."""
    rel = np.ones_like(parts[0][0])
    gap = np.zeros_like(parts[0][1])
    for r, g in parts:
        rel = rel * r
        gap = np.maximum(gap, g)
    return rel, gap


def apply(img, rel, gap, soil=(108, 84, 62), lip=(1.05, 0.98, 0.80), lift=0.14, ao=0.16):
    """Paints the relief on the picture: inside the gap the turf gives way to soil (lit brown on the walls, dark in
    the middle, the darkness taken from the art), the lit lips brighten warm; lift raises the blacks a little."""
    soil = np.asarray(soil, np.float64)
    lum = (img @ [0.3, 0.59, 0.11])[..., None]
    k = np.clip(gap * 1.3, 0, 1)[..., None] * C.smoothstep(1.0, 0.8, rel)[..., None]
    col = img * (1 - k) + soil * np.clip(lum / 105, 0.6, 1.3) * k
    dark = lift + (1 - lift) * np.minimum(rel, 1)
    out = col * dark[..., None]
    up = np.maximum(rel - 1, 0)[..., None] * 1.3
    out = out * (1 - ao * np.clip(C.blur(gap, 3.0) * 2, 0, 1))[..., None]     # the ground sags into the gap
    return out * (1 + up * (np.asarray(lip) - 1)) + up * img * 0.9


if __name__ == "__main__":
    for name in SOURCES:
        d = Decal(name)
        h, w = d.rel.shape
        a = np.concatenate([d.rgb, np.repeat((np.clip(d.rel, 0, 2) * 127)[..., None], 3, 2),
                            np.repeat((d.gap * 255)[..., None], 3, 2)], 1)
        Image.fromarray(a.clip(0, 255).astype(np.uint8)).resize((w * 9, h * 3), Image.NEAREST).save(
            C.TMP / f"crack_{name}.png")
        print(name, "centre", d.centre, "axis", math.degrees(d.axis), "length", d.length, d.span)
