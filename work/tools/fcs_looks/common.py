# Shared helpers of File City South's crater looks (the art of work/out/scorched_draft/scripts_v2, made
# reproducible): the base screen (built from work/maps/fc_south.json) and its exact camera, palette grades (green /
# yellow / dry grass, charred), a rasterizer front end (glb_render.rasterize), top-down rectification of other DW1
# screens' walk planes, blur. Retail screens the art samples are decoded from the disc on first use into
# work/out/fcs_looks/src (game art: work/out only). numpy, scipy and PIL: run with python -P -E from the repo root.
import math
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import numpy as np  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402
import dw1_map as D  # noqa: E402
import glb_render as G  # noqa: E402
import prerender as R  # noqa: E402

CX, CZ = -929.0, -749.0         # crater centre (world x, z); DW1 y grows downwards. Was x -29: moved 600 to
                                # the left (picture-left is world -x) for the tower's ramp, then 300 more
                                # ("a little bit more to the left", 2026-10-19)
OUT = ROOT / "work/out/fcs_looks"
FCS = OUT / "base"               # the base screen (make.py writes it from the base recipe)
TMP = OUT / "cache"
TMP.mkdir(parents=True, exist_ok=True)


def screen_dir(n):
    """A retail screen decoded into work/out/fcs_looks/src/s<n> (decoded once from the disc)."""
    d = OUT / "src" / f"s{n}"
    if not (d / "screen.json").exists():
        from dw1_disc import iso_files
        files = iso_files(str(D.DISC), by_path=True)
        stem, entry = D.resolve(str(n), files)
        screen, images, bg, coll = D.decode_map(D.read_file(str(D.DISC), files, stem + ".MAP"),
                                                D.read_file(str(D.DISC), files, stem + ".TFS"))
        D.write_dir(d, {"entry": D.entry_json(entry), **screen}, images, bg, coll)
    return d


# ---------- the screen ----------

def pic_box(box):
    """A box (x0, y0, x1, y1) in the unzoomed base picture's pixels -> the base picture's as make.py wrote it
    (base/zoom.json: zoomed out about the picture centre), widened to whole pixels."""
    import json
    f = FCS / "zoom.json"
    if not f.exists():
        return box
    z = json.loads(f.read_text(encoding="utf-8"))
    (W, H), (W2, H2), k = z["from"], z["to"], z["zoom"]
    x0, y0, x1, y1 = box
    return (max(0, math.floor((x0 - W / 2) * k + W2 / 2)), max(0, math.floor((y0 - H / 2) * k + H2 / 2)),
            min(W2, math.ceil((x1 - W / 2) * k + W2 / 2)), min(H2, math.ceil((y1 - H / 2) * k + H2 / 2)))


def load_fcs():
    scr, images, (W, H, bg), coll = D.read_dir(FCS)
    idx = np.frombuffer(bg, np.uint8).reshape(H, W).copy()
    pal = np.array([D.ps1_rgb(c) for c in scr["tfs"]["palettes"][0]], np.float64)
    return scr, idx, pal


def greenness(pal):
    return pal[:, 1] - np.maximum(pal[:, 0], pal[:, 2])


def grade(pal, mode):
    """Palette grades by brightness, after the v1 grass.py / burn.py: 'yellow' (sun-scorched grass), 'dry' (dark
    olive-brown dying grass), 'char' (ash / charcoal grass, darker smoky everything)."""
    p = pal.copy()
    r, g, b = pal[:, 0], pal[:, 1], pal[:, 2]
    lum = 0.3 * r + 0.59 * g + 0.11 * b
    k = np.clip(greenness(pal) / 10, 0, 1)[:, None]
    gr = (greenness(pal) > 4)[:, None]
    if mode == "green":
        return p
    if mode == "yellow":
        t = np.stack([lum * 1.08 + 5, lum * 1.00 + 4, lum * 0.62], 1)
        return np.where(gr, t * k + pal * (1 - k), pal)
    if mode == "dry":
        t = np.stack([lum * 0.80 + 3, lum * 0.68 + 2, lum * 0.40], 1)
        return np.where(gr, t * k + pal * (1 - k), pal * 0.94)
    if mode == "char":
        hi = np.stack([lum * 0.50 + 6, lum * 0.45 + 4, lum * 0.42 + 4], 1)
        lo = np.stack([lum * 0.36 + 3, lum * 0.31 + 2, lum * 0.30 + 2], 1)
        ash = np.where((lum > 70)[:, None], hi, lo)
        t = ash * k + pal * (1 - k) * 0.55
        grey = lum[:, None]
        rest = (pal * 0.55 + grey * 0.45) * 0.62
        return np.where(gr, t, rest)
    raise ValueError(mode)


def background(mode="green"):
    scr, idx, pal = load_fcs()
    return grade(pal, mode)[idx], scr, idx


def camera(scr):
    return R.Camera(scr["setup"])


def project(cam, P):
    x, y, z = cam.project(np.asarray(P, np.float64))
    return np.stack([x, y], -1), z


# ---------- images ----------

def blur(x, sigma):
    """Gaussian blur over the first two axes (edges clamped)."""
    if sigma <= 0:
        return x
    sig = (sigma, sigma) + (0,) * (x.ndim - 2)
    return ndi.gaussian_filter(np.asarray(x, np.float64), sig, mode="nearest")


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def value_noise2(x, y, seed, scale):
    """Smooth 2-D value noise (0..1) at world points x, y with lattice spacing scale."""
    p = np.stack([np.ravel(x) / scale, np.ravel(y) / scale, np.zeros(np.size(x))], 1)
    return R.value_noise(p, seed).reshape(np.shape(x))


def fbm2(x, y, seed, scale, octaves=4):
    tot, norm = 0.0, 0.0
    for k in range(octaves):
        tot = tot + value_noise2(x, y, seed + k, scale / 2 ** k) * 0.5 ** k
        norm += 0.5 ** k
    return tot / norm


def sample(img, px, py):
    """Bilinear sample of an (h, w, c) or (h, w) image at float pixel positions (pixel centres at +0.5)."""
    h, w = img.shape[:2]
    x, y = np.clip(px - 0.5, 0, w - 1.001), np.clip(py - 0.5, 0, h - 1.001)
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0
    if img.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    return ((img[y0, x0] * (1 - fx) + img[y0, x0 + 1] * fx) * (1 - fy) +
            (img[y0 + 1, x0] * (1 - fx) + img[y0 + 1, x0 + 1] * fx) * fy)


def sample_wrap(img, u, v):
    """Bilinear sample of a tiling image at texel coordinates u, v (wrapping)."""
    h, w = img.shape[:2]
    u, v = u - 0.5, v - 0.5
    x0, y0 = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    fx, fy = u - x0, v - y0
    if img.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    x0, y0, x1, y1 = x0 % w, y0 % h, (x0 + 1) % w, (y0 + 1) % h
    return (img[y0, x0] * (1 - fx) + img[y0, x1] * fx) * (1 - fy) + (img[y1, x0] * (1 - fx) + img[y1, x1] * fx) * fy


# ---------- other screens: top-down pictures of their walk plane ----------

def screen_rgb(path, median=0):
    scr, images, (W, H, bg), coll = D.read_dir(path)
    pal = np.array([D.ps1_rgb(c) for c in scr["tfs"]["palettes"][0]], np.float64)
    img = pal[np.frombuffer(bg, np.uint8).reshape(H, W)]
    if median:
        img = np.asarray(Image.fromarray(img.astype(np.uint8)).filter(ImageFilter.MedianFilter(median)), np.float64)
    return scr, img


def rectify(path, x0, x1, z0, z1, ppu, y=0.0, median=0):
    """Top-down picture of another screen's plane at height y over world x0..x1 (left to right), z1..z0 (top to
    bottom: far at the top as in the game's view), ppu pixels per world unit; plus a mask of the covered pixels."""
    scr, img = screen_rgb(path, median)
    H, W = img.shape[:2]
    cam = R.Camera(scr["setup"])
    nx, nz = int(round((x1 - x0) * ppu)), int(round((z1 - z0) * ppu))
    gz, gx = np.mgrid[0:nz, 0:nx]
    P = np.stack([x0 + (gx + 0.5) / ppu, np.full(gx.shape, float(y)), z1 - (gz + 0.5) / ppu], -1)
    px, py, pz = cam.project(P)
    ok = (px >= 0.5) & (px < W - 0.5) & (py >= 0.5) & (py < H - 0.5) & (pz > 1)
    return sample(img, px, py), ok


# ---------- rasterizing a mesh through the FCS camera ----------

class Frag:
    """Visible fragments of a world-space mesh (DW1 y down) through a camera, supersampled ss x ss inside the
    picture region x0..x1, y0..y1: .hit (bool per subpixel), .t (triangle), .bary, .P (world), .N (face normal,
    turned to the camera)."""

    def __init__(self, cam, Pw, tris, box, ss=3):
        self.x0, self.y0, self.x1, self.y1 = box
        self.ss = ss
        w, h = (self.x1 - self.x0) * ss, (self.y1 - self.y0) * ss
        self.w, self.h = w, h
        px, py, pz = cam.project(Pw)
        tid, b1, b2 = G.rasterize((px - self.x0) * ss, (py - self.y0) * ss, pz, tris, w, h)
        self.tid = tid
        self.hit = tid >= 0
        t = tid[self.hit]
        self.t = t
        self.bary = np.stack([1 - b1[self.hit] - b2[self.hit], b1[self.hit], b2[self.hit]], 1)
        tr = tris[t]
        self.P = sum(Pw[tr[:, k]] * self.bary[:, k:k + 1] for k in range(3))
        fn = np.cross(Pw[tris[:, 1]] - Pw[tris[:, 0]], Pw[tris[:, 2]] - Pw[tris[:, 0]])
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
        N = fn[t]
        view = cam.pos - self.P
        flip = np.sum(N * view, 1) < 0
        N[flip] *= -1
        self.N = N
        self.tris = tris

    def attr(self, A):
        """Per-vertex attribute A (n, k) interpolated at the fragments."""
        tr = self.tris[self.t]
        return sum(A[tr[:, k]] * self.bary[:, k:k + 1] for k in range(3))

    def resolve(self, vals, bg=None):
        """Fragment values (n, c) -> picture-size region (h, w, c) averaged over the subpixels, plus coverage."""
        c = vals.shape[1]
        full = np.zeros((self.h * self.w, c))
        full[self.hit] = vals
        cov = self.hit.astype(np.float64)
        full = full.reshape(self.h // self.ss, self.ss, self.w // self.ss, self.ss, c).mean((1, 3))
        cov = cov.reshape(self.h // self.ss, self.ss, self.w // self.ss, self.ss).mean((1, 3))
        return full, cov


def sun_dir(cam, az=40.0, el=50.0):
    """Towards the sun (DW1 world, y down): FCS (mirrored screen 180) is lit from the right, see prerender.py."""
    return cam.direction(az, el)


# ---------- output ----------

def quantize15(img):
    """PS1 15-bit colour (5 bits a channel), as the v2 drafts saved them."""
    return np.floor(np.clip(img, 0, 255) / 8) * 8 + 4 * (img > 4)


def ground_radius(cam, H, W):
    """World distance from the crater centre of the ground (y = 0) seen at every pixel."""
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    r = np.hypot(g[:, 0] - CX, g[:, 2] - CZ)
    r[~ok] = 1e9
    return r.reshape(H, W)
