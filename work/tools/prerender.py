# Pre-renders a glTF model (.glb / .gltf) into a DW1 screen the way its 1999 CG background was made: the screen's camera, a soft sun with cast shadows, sky occlusion, a contact shadow on the ground, optional DW1 texture swatches, palette fit with ordered dithering; writes before / after pictures and optionally a map folder with the model baked in.
#   python prerender.py render <model.glb> <map folder | screen id> <out dir> (--at X Z | --at-px PX PY) [--yaw DEG]
#          [--scale S] [--ground Y] [--sun AZ EL] [--sun-share 0.62] [--sun-size 3] [--sky 64] [--bounce 0.35]
#          [--contact 0.45 R] [--exposure 1] [--materials rules.json] [--grime 0.25] [--sat S] [--palette]
#          [--new-colours N] [--dither 10] [--soften 0.5] [--front x y x y ...] [--plain] [--ss 3] [--map-out DIR]
#          [--block] [--disc PATH]
#   python prerender.py swatch <map folder | screen id> X Y W H <out.png> [--quad x y x y x y x y] [--seamless 12]
#          [--flat 24] [--disc PATH]
# Placement is glb_render.py's: the model's height --ground (its own y, up; default its lowest point) stands on the
# ground (y = 0), its origin lands on world (X, Z) (--at-px: the ground seen at that background pixel), --yaw turns it
# about the vertical, --scale is world units per model unit (a Tamer is ~150-200 units; File City's crate house is ~950
# wide, ~1200 tall). --sun AZ EL: degrees, azimuth 0 = the sun behind the camera, 90 = from the picture's right, 180 =
# from the back; default the screen's own light 0 (the in-game light for 3D models; the art itself may differ: screen
# 180's art is lit from the upper left, so its mirrored File City South wants about --sun 40 50). Lighting is linear:
# sun (--sun-share of the light on an up-facing surface, --sun-size degrees of penumbra, PCSS) + sky dome through --sky
# shadow maps (occlusion under eaves, in corners and on the ground next to walls) + ground bounce in the background's
# own colour; --contact K R: the dark band the art has where things meet the ground (1 - K exp(-distance / R); R
# defaults to 6% of the model's height). The ground (y = 0) is darkened by the ratio lit-with-model / lit-without (a
# shadow catcher), so the background's own pixels carry the shadow. --grime: procedural stains, grain and ground dirt;
# --sat: saturation of all base colours (DW1 art is muted). --materials: {"<material name>" or "#rrggbb" (the colour
# factor seen as sRGB, within "tol" levels): {"swatch": "x.png", "size": world units per swatch width or [w, h],
# "gain": 1, "tint": [r, g, b], "sat": 1, "grime": 0, "colour": "#rrggbb"}} (swatch paths relative to the JSON; planar
# mapping on each face, v down the face). --palette: the changed pixels are re-picked from the screen's own palette
# slots, judged over day, dusk and night together (each colour's dusk / night look predicted from its nearest palette
# neighbours), with an ordered dither of --dither levels on the model only; --new-colours lets up to N unused slots
# take the colours the palette fits worst. --map-out then writes a dw1_map folder with that background (and --block:
# the cells under the model's footprint blocked); a later render can take that folder (chained models: render back to
# front, no depth between renders). --front: a polygon (background pixels) where the background stays in front of the
# model. --plain: glb_render.py's own shading, no shadows or palette fit (for comparison). Outputs: before.png,
# after.png, layer.png (RGBA model), shadow.png (ground multiplier), closeup.png (before | after, 3x), after_dusk /
# after_night.png with --palette. From Python: render(args, model=dict as glb_render.load gives, names=[...]).
# swatch: cuts a texture swatch from a screen's background (palette 0); --quad straightens a face seen in perspective
# (corners TL TR BR BL, output W x H), --flat N divides out light gradients wider than N pixels, --seamless N
# cross-fades the borders so it tiles. The model is data: only parsed (glb_render.load), never run.
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
import glb_render as G  # noqa: E402

UP = np.array([0.0, -1.0, 0.0])   # DW1 world: y grows downwards
BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5


def srgb_lin(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def norm(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def vogel(n, rot=0.0):
    """n points spread evenly over the unit disc (golden-angle spiral)."""
    i = np.arange(n)
    r, a = np.sqrt((i + 0.5) / n), i * 2.399963 + rot
    return np.stack([r * np.cos(a), r * np.sin(a)], 1)


# ---------- the screen ----------

def read_screen(arg, disc):
    """(screen dict, images, (w, h, index bytes), collision) of a dw1_map folder or a retail screen id."""
    if Path(arg).is_dir():
        return M.read_dir(arg)
    from dw1_disc import iso_files
    files = iso_files(disc, by_path=True)
    stem, _ = M.resolve(arg, files)
    return M.decode_map(M.read_file(disc, files, stem + ".MAP"), M.read_file(disc, files, stem + ".TFS"))


def palettes_rgb(screen):
    return [np.array([M.ps1_rgb(c) for c in p], np.float64) for p in screen["tfs"]["palettes"]]


class Camera:
    """The screen's camera (dw1_map.camera_matrix): world -> background pixel, and pixel -> ground (y = 0)."""

    def __init__(self, setup):
        r, t, self.h, self.w2, self.h2 = M.camera_matrix(setup)
        self.R, self.t = np.array(r), np.array(t)
        self.pos = -self.R.T @ self.t
        f = self.R[2] * [1, 0, 1]
        self.forward = f / np.linalg.norm(f)   # horizontal view direction
        self.right = norm(self.R[0] * [1, 0, 1])

    def project(self, p):
        q = p @ self.R.T + self.t
        z = np.maximum(q[..., 2], 1e-6)
        return self.w2 + self.h * q[..., 0] / z, self.h2 + self.h * q[..., 1] / z, q[..., 2]

    def ground(self, px, py):
        """World points on y = 0 seen at pixels (px, py) and a mask of the ones in front of the camera."""
        dv = np.stack([(px - self.w2) / self.h, (py - self.h2) / self.h, np.ones_like(px, dtype=np.float64)], -1)
        dw = dv @ self.R
        with np.errstate(divide="ignore", invalid="ignore"):
            s = -self.pos[1] / dw[..., 1]
        ok = np.isfinite(s) & (s > 0)
        return self.pos + np.where(ok, s, 0)[..., None] * dw, ok

    def direction(self, az, el):
        """Unit vector towards a light at azimuth az (0: behind the camera, 90: picture right) and elevation el."""
        a, e = math.radians(az), math.radians(el)
        return norm(math.cos(e) * (math.cos(a) * -self.forward + math.sin(a) * self.right) + math.sin(e) * UP)


# ---------- the model ----------

def material_names(path):
    b = Path(path).read_bytes()
    js = json.loads(b[20:20 + struct.unpack_from("<I", b, 12)[0]] if b[:4] == b"glTF" else b.decode("utf-8-sig"))
    return [m.get("name", f"material{k}") for k, m in enumerate(js.get("materials", []))]


def place(model, at, yaw, scale, ground):
    """World positions and normals (DW1: y down) of the model's vertices, glb_render.py's placement, plus the local
    (model-space, y up, world units) positions used for texture mapping."""
    v = model["v"]
    p = np.stack([v[:, 0], -(v[:, 1] - ground), -v[:, 2]], 1) * scale
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    rot = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    world = p @ rot.T + [at[0], 0, at[1]]
    n = model["n"]
    nw = np.stack([n[:, 0], -n[:, 1], -n[:, 2]], 1) @ rot.T
    local = np.stack([v[:, 0], v[:, 1] - ground, v[:, 2]], 1) * scale
    return world, nw, local


class DepthMap:
    """An orthographic depth map of the model seen from direction d (unit, towards the light)."""

    def __init__(self, P, tris, d, res, pad=0.03):
        a = np.array([1.0, 0, 0]) if abs(d[0]) < 0.9 else np.array([0, 0, 1.0])
        self.d, self.u = d, norm(np.cross(d, a))
        self.v = np.cross(d, self.u)
        pu, pv, pd = P @ self.u, P @ self.v, -(P @ d)
        span = max(np.ptp(pu), np.ptp(pv)) * (1 + 2 * pad) + 1e-6
        self.texel, self.res = span / res, res
        self.u0 = (pu.min() + pu.max()) / 2 - span / 2
        self.v0 = (pv.min() + pv.max()) / 2 - span / 2
        sx, sy = (pu - self.u0) / self.texel, (pv - self.v0) / self.texel
        dmin, rng = pd.min(), np.ptp(pd) + 1.0
        tid, b1, b2 = G.rasterize(sx, sy, rng * 1e4 + (pd - dmin), tris, res, res)   # far offset: ~orthographic
        self.depth = np.full(res * res, np.inf)
        hit = tid >= 0
        tr = tris[tid[hit]]
        self.depth[hit] = pd[tr[:, 0]] * (1 - b1[hit] - b2[hit]) + pd[tr[:, 1]] * b1[hit] + pd[tr[:, 2]] * b2[hit]
        self.dmin = dmin

    def coords(self, Q):
        return (Q @ self.u - self.u0) / self.texel, (Q @ self.v - self.v0) / self.texel, -(Q @ self.d)

    def fetch(self, qu, qv):
        iu, iv = np.floor(qu).astype(np.int64), np.floor(qv).astype(np.int64)
        inside = (iu >= 0) & (iu < self.res) & (iv >= 0) & (iv < self.res)
        out = np.full(qu.shape, np.inf)
        out[inside] = self.depth[iv[inside] * self.res + iu[inside]]
        return out

    def lit(self, Q, bias, taps=((0.0, 0.0),)):
        qu, qv, qd = self.coords(Q)
        return np.mean([self.fetch(qu + a, qv + b) >= qd - bias for a, b in taps], 0)

    def soft(self, Q, bias, size, blockers=16, taps=32):
        """Lit fraction with a penumbra growing with the distance to the occluder (PCSS): size = tan(sun radius)."""
        qu, qv, qd = self.coords(Q)
        search = np.clip((qd - self.dmin) * size / self.texel, 1.5, 96)
        found, total = np.zeros(len(Q)), np.zeros(len(Q))
        for a, b in vogel(blockers, 0.7):
            z = self.fetch(qu + a * search, qv + b * search)
            blk = z < qd - bias
            found += blk
            total += np.where(blk, z, 0)
        pen = np.where(found > 0, (qd - total / np.maximum(found, 1)) * size / self.texel, 0)
        pen = np.clip(pen, 1.0, 64)
        lit = np.zeros(len(Q))
        for a, b in vogel(taps, 0.3):
            lit += self.fetch(qu + a * pen, qv + b * pen) >= qd - bias
        return np.where(found > 0, lit / taps, 1.0)


def hemisphere(n, seed=5):
    """n directions over the sky (DW1 up = -y), evenly spread in solid angle, the horizon ring left out."""
    i = np.arange(n) + 0.5
    cos_t = 0.04 + 0.96 * (1 - i / n)          # height above the horizon: sin(elevation)
    a = i * 2.399963 + np.random.default_rng(seed).uniform(0, 2 * np.pi)
    s = np.sqrt(1 - cos_t ** 2)
    return np.stack([s * np.cos(a), -cos_t, s * np.sin(a)], 1)


def value_noise(p, seed):
    """Smooth 3-D value noise in 0..1 at points p (n, 3), lattice spacing 1."""
    table = np.random.default_rng(seed).random(8192)
    i0 = np.floor(p).astype(np.int64)
    f = p - i0
    f = f * f * (3 - 2 * f)
    out = np.zeros(len(p))
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                h = ((i0[:, 0] + dx) * 73856093 ^ (i0[:, 1] + dy) * 19349663 ^ (i0[:, 2] + dz) * 83492791) % 8192
                w = ((f[:, 0] if dx else 1 - f[:, 0]) * (f[:, 1] if dy else 1 - f[:, 1]) *
                     (f[:, 2] if dz else 1 - f[:, 2]))
                out += table[h] * w
    return out


def fbm(p, seed, octaves=3):
    total = sum(value_noise(p * 2 ** k, seed + k) * 0.5 ** k for k in range(octaves))
    return total / sum(0.5 ** k for k in range(octaves))


def load_rules(path):
    """Material rules: {key: rule}, swatches loaded as linear RGB arrays."""
    if not path:
        return {}
    base = Path(path).parent
    rules = json.loads(Path(path).read_text(encoding="utf-8"))
    for key, r in rules.items():
        if "swatch" in r:
            r["_img"] = srgb_lin(np.asarray(Image.open(base / r["swatch"]).convert("RGB"), np.float64) / 255)
        if "colour" in r:
            r["_col"] = srgb_lin(np.array([int(r["colour"][k:k + 2], 16) for k in (1, 3, 5)]) / 255)
    return rules


def sample_bilinear(img, u, v):
    th, tw = img.shape[:2]
    u, v = u * tw - 0.5, v * th - 0.5
    u0, v0 = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    fu, fv = (u - u0)[:, None], (v - v0)[:, None]
    u0, v0, u1, v1 = u0 % tw, v0 % th, (u0 + 1) % tw, (v0 + 1) % th
    return (img[v0, u0] * (1 - fu) + img[v0, u1] * fu) * (1 - fv) + (img[v1, u0] * (1 - fu) + img[v1, u1] * fu) * fv


def albedo(model, names, rules, t, bary, local_p, face_nm, grime, height):
    """Linear base colour of each hit: texture x factor (glTF: factor linear, texture sRGB), material rules, grime."""
    mats = model["mat"][t]
    tr = model["tris"][t]
    uv = sum(model["uv"][tr[:, k]] * bary[:, k:k + 1] for k in range(3))
    col = np.ones((len(t), 3))
    for k in np.unique(mats):
        on = mats == k
        f = model["factor"].get(int(k), np.ones(4))[:3]
        if int(k) in model["tex"]:
            col[on] = srgb_lin(sample_bilinear(model["tex"][int(k)][..., :3], uv[on, 0] % 1.0, uv[on, 1] % 1.0)) * f
        else:
            col[on] = f
        name = names[k] if 0 <= k < len(names) else ""
        rule = rules.get(name)
        if rule is None:   # by colour: "#rrggbb" keys, the factor seen as sRGB, within "tol" (default 24) levels
            fs = lin_srgb(f) * 255
            for key, r in rules.items():
                if key.startswith("#") and np.abs(fs - [int(key[j:j + 2], 16) for j in (1, 3, 5)]).max() <= \
                        r.get("tol", 24):
                    rule = r
                    break
        if rule is None:
            continue
        if "_col" in rule:
            col[on] = rule["_col"]
        if "_img" in rule:
            n = face_nm[on]
            ua = np.cross([0.0, 1.0, 0.0], n)
            flat = np.linalg.norm(ua, axis=1) < 0.2
            ua[flat] = [1.0, 0, 0]
            ua = norm(ua)
            va = np.cross(ua, n)                          # down the face
            va[flat] = [0, 0, 1.0]
            size = rule.get("size", 300)
            sw, sh = (size, size * rule["_img"].shape[0] / rule["_img"].shape[1]) if np.isscalar(size) else size
            off = rule.get("offset", [0, 0])
            su = (np.sum(local_p[on] * ua, 1) / sw + off[0]) % 1.0
            sv = (np.sum(local_p[on] * va, 1) / sh + off[1]) % 1.0
            col[on] = sample_bilinear(rule["_img"], su, sv)
        if "sat" in rule:
            lum = (col[on] @ [0.2126, 0.7152, 0.0722])[:, None]
            col[on] = lum + (col[on] - lum) * rule["sat"]
        col[on] *= rule.get("gain", 1.0) * srgb_lin(np.array(rule.get("tint", [1, 1, 1]), np.float64))
        if "grime" in rule:
            col[on] *= (1 - rule["grime"] * (fbm(local_p[on] / 90, 11) - 0.5) * 2)[:, None]
    if "c" in model:   # vertex colours (linear)
        col *= sum(model["c"][tr[:, k], :3] * bary[:, k:k + 1] for k in range(3))
    if grime:
        blotch = fbm(local_p / 140.0, 3)
        grain = fbm(local_p / 18.0, 7, 2)
        dirt = np.exp(-height / 70.0)
        col *= np.clip(1 - grime * (0.7 * (blotch - 0.5) + 0.5 * (grain - 0.5) + 0.55 * dirt), 0.25, 1.4)[:, None]
    return col


# ---------- palette fit ----------

def predict_times(cols, rgbp, allowed, k=8):
    """Each day colour's dusk / night colours (one array per palette), from its k nearest palette-0 entries: their
    per-channel ratio between that palette and palette 0, so a new colour shifts like its neighbours do."""
    P = [p[allowed] for p in rgbp]
    out = [cols.copy()] + [np.zeros_like(cols) for _ in rgbp[1:]]
    for s in range(0, len(cols), 4096):
        c = cols[s:s + 4096]
        d = (((c[:, None] - P[0][None]) ** 2) * WEIGHT).sum(2)
        nn = np.argpartition(d, k, 1)[:, :k]
        w = 1 / (np.take_along_axis(d, nn, 1) + 50)
        w /= w.sum(1, keepdims=True)
        for t in range(1, len(rgbp)):
            ratio = ((P[t][nn] + 8) / (P[0][nn] + 8) * w[..., None]).sum(1)
            out[t][s:s + 4096] = np.clip((c + 8) * ratio - 8, 0, 255)
    return out


def ps1_colour(rgb):
    r, g, b = (int(round(np.clip(c, 0, 255) / 255 * 31)) for c in rgb)
    v = r | g << 5 | b << 10
    return v or 0x8000   # 0 is see-through on the PS1


WEIGHT = np.array([2.0, 4.0, 3.0])


def nearest(targets, pals, allowed, weights=(1.0, 0.6, 0.6)):
    """Index of the allowed palette slot nearest to each row over all the time-of-day palettes together (targets[t]
    against pals[t], weighted RGB), and its weighted squared distance."""
    best, bd = np.zeros(len(targets[0]), np.int64), np.full(len(targets[0]), np.inf)
    for j in allowed:
        d = sum(wt * (((tg - p[j]) ** 2) * WEIGHT).sum(1) for tg, p, wt in zip(targets, pals, weights))
        better = d < bd
        best[better], bd[better] = j, d[better]
    return best, bd


def palette_fit(rgb, mask, idx, screen, dither, new_colours, dither_weight=None):
    """Re-picks the masked pixels of an RGB picture (h, w, 3; 0..255) from the screen's palette 0 with an ordered
    dither (scaled per pixel by dither_weight); new_colours: unused palette slots that may take new colours first.
    Returns (index array, palettes)."""
    pals = [list(p) for p in screen["tfs"]["palettes"]]
    rgbp = palettes_rgb(screen)
    h, w = mask.shape
    used = set(np.unique(idx[~mask]).tolist())
    zero = {j for j in range(256) if any(p[j] == 0 for p in pals)}
    free = [j for j in range(1, 256) if j not in used and j not in zero]
    allowed = [j for j in range(256) if j not in zero and j not in free]
    ys, xs = np.nonzero(mask)
    cols = rgb[ys, xs]
    base = sorted(set(allowed) & used) or allowed   # the picture's own colours: the dusk / night model
    if new_colours and free:
        _, d = nearest([cols], rgbp[:1], allowed)
        far = cols[d > 300]
        k = min(new_colours, len(free), len(far))
        if k:
            rng = np.random.default_rng(1)
            cen = far[rng.choice(len(far), k, replace=False)]
            for _ in range(12):   # k-means on the colours the palette fits worst
                lab = np.argmin(((far[:, None] - cen[None]) ** 2).sum(2), 1)
                cen = np.array([far[lab == c].mean(0) if (lab == c).any() else cen[c] for c in range(k)])
            times = predict_times(cen, rgbp, base)
            for n, slot in enumerate(free[:k]):
                for t in range(len(pals)):
                    pals[t][slot] = ps1_colour(times[t][n])
                    rgbp[t][slot] = M.ps1_rgb(pals[t][slot])
                allowed.append(slot)
            print(f"palette: {k} new colours in slots {free[:k]}")
    jit = BAYER[ys % 4, xs % 4][:, None] * dither * (1 if dither_weight is None else dither_weight[ys, xs][:, None])
    out = idx.copy()
    out[ys, xs], _ = nearest(predict_times(np.clip(cols + jit, 0, 255), rgbp, base), rgbp, allowed)
    return out, pals


# ---------- rendering ----------

def render(a, model=None, names=None):
    """The render command; model / names: a model dict as glb_render.load gives (and its material names) instead of
    loading a[0], for scenes assembled in Python."""
    def opt(name, n=1, conv=float, default=None):
        if name not in a:
            return default
        i = a.index(name)
        vals = [conv(x) for x in a[i + 1:i + 1 + n]]
        return vals if n > 1 else vals[0]
    glb, src, out = a[0], a[1], Path(a[2])
    out.mkdir(parents=True, exist_ok=True)
    screen, images, (W, H, bg), coll = read_screen(src, opt("--disc", conv=str, default=str(M.DISC)))
    idx = np.frombuffer(bg, np.uint8).reshape(H, W).copy()
    pals = palettes_rgb(screen)
    bg_rgb = pals[0][idx]
    cam = Camera(screen["setup"])
    if model is None:
        model, names = G.load(glb), material_names(glb)
    names = names or []
    ground = opt("--ground", default=float(model["v"][:, 1].min()))
    if "--at-px" in a:
        g, ok = cam.ground(np.array([opt("--at-px", 2)[0]]), np.array([opt("--at-px", 2)[1]]))
        at = (g[0, 0], g[0, 2])
    else:
        at = opt("--at", 2)
    yaw, scale, ss = opt("--yaw", default=0.0), opt("--scale", default=1.0), int(opt("--ss", default=3))
    Pw, Nw, Lp = place(model, at, yaw, scale, ground)
    tris = model["tris"]
    Fw = norm(np.cross(Pw[tris[:, 1]] - Pw[tris[:, 0]], Pw[tris[:, 2]] - Pw[tris[:, 0]]))   # face normals (world)
    v = model["v"]
    Fm = norm(np.cross(v[tris[:, 1]] - v[tris[:, 0]], v[tris[:, 2]] - v[tris[:, 0]]))       # (model space)
    height_w = float(-Pw[:, 1].min())
    print(f"{len(tris)} triangles; at world ({at[0]:.0f}, {at[1]:.0f}), {np.ptp(Pw[:, 0]):.0f} x {height_w:.0f} x "
          f"{np.ptp(Pw[:, 2]):.0f} (w x h x d) world units")
    sun_arg = opt("--sun", 2)
    if sun_arg:
        L = cam.direction(*sun_arg)
    else:
        li = screen["setup"]["lights"][0]
        L = norm(-np.array([li["vx"], li["vy"], li["vz"]], np.float64))
    if L @ UP < 0.05:
        sys.exit("the sun is below the horizon")
    # the picture region touched: the model, its shadow on the ground, and a margin for sky occlusion
    px, py, pz = cam.project(Pw)
    if (pz < 1).any():
        sys.exit("part of the model is behind the camera")
    shadow_pts = Pw - L * (-Pw[:, 1] / (L @ UP))[:, None]   # along the light down to y = 0
    m = max(0.6 * height_w, 200)
    x0w, x1w, z0w, z1w = Pw[:, 0].min() - m, Pw[:, 0].max() + m, Pw[:, 2].min() - m, Pw[:, 2].max() + m
    gpts = np.concatenate([shadow_pts, [[x, 0, z] for x in (x0w, x1w) for z in (z0w, z1w)]])
    gx, gy, gz = cam.project(gpts)
    gx, gy = gx[gz > 1], gy[gz > 1]
    rx0 = int(max(0, math.floor(min(px.min(), gx.min())) - 4))
    ry0 = int(max(0, math.floor(min(py.min(), gy.min())) - 4))
    rx1 = int(min(W, math.ceil(max(px.max(), gx.max())) + 4))
    ry1 = int(min(H, math.ceil(max(py.max(), gy.max())) + 4))
    rw, rh = rx1 - rx0, ry1 - ry0
    print(f"region {rx0},{ry0} .. {rx1},{ry1}; model {px.min():.0f},{py.min():.0f} .. {px.max():.0f},{py.max():.0f}")
    # primary visibility, supersampled
    tid, b1, b2 = G.rasterize((px - rx0) * ss, (py - ry0) * ss, pz, tris, rw * ss, rh * ss)
    hit = tid >= 0
    t = tid[hit]
    bary = np.stack([1 - b1[hit] - b2[hit], b1[hit], b2[hit]], 1)
    tr = tris[t]
    P = sum(Pw[tr[:, k]] * bary[:, k:k + 1] for k in range(3))
    Ng = Fw[t].copy()
    Nv = sum(Nw[tr[:, k]] * bary[:, k:k + 1] for k in range(3))
    Nv = np.where((np.linalg.norm(Nv, axis=1) < 1e-6)[:, None], Ng, norm(Nv))
    view = norm(cam.pos - P)
    back = np.sum(Ng * view, 1) < 0   # double-sided: the side facing the camera
    Ng[back] *= -1
    Nv[back] *= -1
    Nv = np.where((np.sum(Nv * view, 1) < 0)[:, None], Ng, Nv)
    lin = np.zeros((rh * ss * rw * ss, 3))
    plain = "--plain" in a
    if plain:   # glb_render.py's shading: base colour as display colour, double-sided Lambert in model space
        sun_m = norm(np.array([-0.4, 0.8, 0.45]))
        disp = G.shade(model, tid, b1, b2, 0.35, sun_m)
        lin = srgb_lin(disp)
    else:
        loc = sum(Lp[tr[:, k]] * bary[:, k:k + 1] for k in range(3))
        fm = Fm[t] * np.where(back, -1, 1)[:, None]
        alb = albedo(model, names, load_rules(opt("--materials", conv=str)), t, bary, loc, fm,
                     opt("--grime", default=0.25), -P[:, 1])
        if "--sat" in a:   # the 1999 art is muted: pull every colour towards its grey
            lum = (alb @ [0.2126, 0.7152, 0.0722])[:, None]
            alb = lum + (alb - lum) * opt("--sat")
    # ground points of the region (pixel centres)
    gyy, gxx = np.mgrid[ry0:ry1, rx0:rx1]
    Gp, gok = cam.ground(gxx.ravel() + 0.5, gyy.ravel() + 0.5)
    ratio = np.ones(rw * rh)
    if not plain:
        share, size = opt("--sun-share", default=0.62), math.tan(math.radians(opt("--sun-size", default=3.0)))
        sun_up = L @ UP
        S, A = share / sun_up, 1 - share
        exposure, bounce = opt("--exposure", default=1.0), opt("--bounce", default=0.35)
        # sun
        smap = DepthMap(Pw, tris, L, 2048)
        b = 1.5 * smap.texel
        vis_sun = smap.soft(P + Ng * b, b, size)
        vis_sun_g = np.ones(len(Gp))
        vis_sun_g[gok] = smap.soft(Gp[gok] + UP * b, b, size)
        # sky: many shadow maps over the dome
        dirs = hemisphere(int(opt("--sky", default=64)))
        sky, sky_g = np.zeros(len(P)), np.zeros(len(Gp))
        wsum = np.sum(dirs @ UP)
        rng = np.random.default_rng(2)
        for d in dirs:
            dm = DepthMap(Pw, tris, d, 320)
            bb = 1.5 * dm.texel
            jit = [tuple(rng.uniform(-0.5, 0.5, 2))]
            cosn = np.maximum(Nv @ d, 0)
            on = cosn > 0
            sky[on] += dm.lit(P[on] + Ng[on] * bb, bb, jit) * cosn[on]
            sky_g[gok] += dm.lit(Gp[gok] + UP * bb, bb, jit) * (d @ UP)
        sky, sky_g = sky / wsum, sky_g / wsum
        print(f"sky: {len(dirs)} directions; ground sky visibility min {sky_g[gok].min():.2f}")
        # ground bounce: the background's own average colour around the model
        bcol = srgb_lin(bg_rgb[ry0:ry1, rx0:rx1].reshape(-1, 3) / 255).mean(0)
        down = np.clip((1 - Nv @ UP) / 2, 0, 1)
        light = (S * np.maximum(Nv @ L, 0) * vis_sun)[:, None] + (A * sky)[:, None] + bounce * bcol * down[:, None]
        # contact: the dark band the 1999 art has where things meet the ground (stronger than open-sky occlusion
        # gives): ground near the model's footprint and the model's own lowest part
        kc = opt("--contact", 2) or [0.45, max(25.0, 0.06 * height_w)]
        hull = np.array(convex_hull(Pw[-Pw[:, 1] < max(0.1 * height_w, 60)][:, [0, 2]]))
        dist = hull_distance(hull, Gp[:, [0, 2]])
        light *= (1 - 0.5 * kc[0] * np.exp(-np.maximum(-P[:, 1], 0) / kc[1]))[:, None]
        lin[hit] = alb * light * exposure
        ratio[gok] = (S * sun_up * vis_sun_g[gok] + A * sky_g[gok]) / (S * sun_up + A)
        ratio *= 1 - kc[0] * np.exp(-dist / kc[1])
    # down to picture pixels: premultiplied, a slight blur (the 1999 renders are soft), box filter
    layer = np.zeros((rh * ss * rw * ss, 4))
    layer[:, :3] = lin * hit[:, None]
    layer[:, 3] = hit
    layer = layer.reshape(rh * ss, rw * ss, 4)
    soften = 0.0 if plain else opt("--soften", default=0.5)
    if soften > 0:
        layer = blur(layer, soften * ss)
    layer = layer.reshape(rh, ss, rw, ss, 4).mean((1, 3))
    ratio = ratio.reshape(rh, rw)
    if "--front" in a:   # background pixels that stay in front of the model
        i = a.index("--front") + 1
        pts = []
        while i + 1 < len(a) and not a[i].startswith("--"):
            pts.append((float(a[i]) - rx0, float(a[i + 1]) - ry0))
            i += 2
        mimg = Image.new("L", (rw, rh), 0)
        ImageDraw.Draw(mimg).polygon(pts, fill=255)
        keep = np.asarray(mimg) > 0
        layer[keep] = 0
        ratio[keep] = 1
    alpha = layer[..., 3:]
    bg_lin = srgb_lin(bg_rgb[ry0:ry1, rx0:rx1] / 255)
    comp = layer[..., :3] + bg_lin * ratio[..., None] * (1 - alpha)
    after = bg_rgb.copy()
    after[ry0:ry1, rx0:rx1] = lin_srgb(comp) * 255
    # outputs
    save = lambda arr, name: Image.fromarray(np.clip(arr + 0.5, 0, 255).astype(np.uint8)).save(out / name)  # noqa
    save(bg_rgb, "before.png")
    straight = np.where(alpha > 0, layer[..., :3] / np.maximum(alpha, 1e-9), 0)
    lay = np.zeros((H, W, 4))
    lay[ry0:ry1, rx0:rx1, :3] = lin_srgb(straight) * 255
    lay[ry0:ry1, rx0:rx1, 3] = alpha[..., 0] * 255
    save(lay, "layer.png")
    sh = np.ones((H, W)) * 255
    sh[ry0:ry1, rx0:rx1] = ratio * 255
    save(sh, "shadow.png")
    if "--palette" in a:
        mask = np.zeros((H, W), bool)
        mask[ry0:ry1, rx0:rx1] = (alpha[..., 0] > 0.002) | (ratio < 0.996)
        dw = np.zeros((H, W))
        dw[ry0:ry1, rx0:rx1] = np.clip(alpha[..., 0] * 1.5, 0, 1)   # the ground keeps its own texture
        new_idx, new_pals = palette_fit(after, mask, idx, screen, opt("--dither", default=10.0),
                                        int(opt("--new-colours", default=0)), dw)
        prgb = [np.array([M.ps1_rgb(c) for c in p], np.float64) for p in new_pals]
        after = prgb[0][new_idx]
        for k, nm in ((1, "after_dusk.png"), (2, "after_night.png")):
            if k < len(prgb):
                save(prgb[k][new_idx], nm)
                save(pals[k][idx], nm.replace("after", "before"))
        if "--map-out" in a:
            scr = json.loads(json.dumps(screen))
            scr["tfs"]["palettes"] = new_pals
            col = bytearray(coll)
            if "--block" in a:   # cells whose centre is inside the model's footprint (its lowest part, from above)
                low = Pw[-Pw[:, 1] < max(0.1 * height_w, 60)]
                hull = convex_hull(low[:, [0, 2]])
                n = 0
                for tz in range(M.GRID):
                    for tx in range(M.GRID):
                        cx, _, cz = M.cell_centre(tx, tz)
                        if inside_convex(hull, cx, cz):
                            col[tz * M.GRID + tx] = 0x80
                            n += 1
                print(f"collision: {n} cells blocked")
            dst = opt("--map-out", conv=str)
            M.write_dir(dst, scr, images, (W, H, bytes(new_idx.astype(np.uint8).ravel())), bytes(col))
            print(f"map folder -> {dst}")
    save(after, "after.png")
    # close-up: before | after around the model, 3x
    cx0, cy0 = max(0, int(px.min()) - 40), max(0, int(py.min()) - 30)
    cx1, cy1 = min(W, int(px.max()) + 40), min(H, int(py.max()) + 30)
    cx0, cx1, cy0, cy1 = min(cx0, rx0), max(cx1, rx1), min(cy0, ry0), max(cy1, ry1)
    pair = np.concatenate([bg_rgb[cy0:cy1, cx0:cx1], np.zeros((cy1 - cy0, 4, 3)), after[cy0:cy1, cx0:cx1]], 1)
    img = Image.fromarray(np.clip(pair + 0.5, 0, 255).astype(np.uint8))
    img.resize((img.width * 3, img.height * 3), Image.NEAREST).save(out / "closeup.png")
    print(f"-> {out}: before.png, after.png, layer.png, shadow.png, closeup.png")


def blur(img, sigma):
    """Separable Gaussian blur of an (h, w, c) array, edges clamped."""
    r = max(1, int(math.ceil(2.5 * sigma)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    for axis in (0, 1):
        pad = [(0, 0)] * img.ndim
        pad[axis] = (r, r)
        p = np.pad(img, pad, mode="edge")
        n = img.shape[axis]
        img = sum(w * np.take(p, np.arange(j, j + n), axis=axis) for j, w in enumerate(k))
    return img


def convex_hull(pts):
    """Counter-clockwise convex hull of 2-D points (monotone chain)."""
    pts = sorted(map(tuple, np.round(pts, 3)))
    if len(pts) < 3:
        return pts

    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and ((h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) -
                                   (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0])) <= 0:
                h.pop()
            h.append(p)
        return h
    lo, hi = half(pts), half(reversed(pts))
    return lo[:-1] + hi[:-1]


def hull_distance(hull, pts):
    """Distance from 2-D points to a counter-clockwise convex polygon (0 inside)."""
    if len(hull) < 3:
        return np.full(len(pts), np.inf)
    best, inside = np.full(len(pts), np.inf), np.ones(len(pts), bool)
    for a, b in zip(hull, np.roll(hull, -1, 0)):
        e, q = b - a, pts - a
        inside &= e[0] * q[:, 1] - e[1] * q[:, 0] >= 0
        s = np.clip((q @ e) / max(e @ e, 1e-12), 0, 1)
        best = np.minimum(best, np.linalg.norm(q - s[:, None] * e, axis=1))
    return np.where(inside, 0, best)


def inside_convex(hull, x, y):
    if len(hull) < 3:
        return False
    return all((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) >= 0 for a, b in zip(hull, hull[1:] + hull[:1]))


def swatch(a):
    """Cuts a texture swatch from a background: optional light flattening and seamless borders."""
    src, (x, y, w, h), out = a[0], map(int, a[1:5]), a[5]
    disc = a[a.index("--disc") + 1] if "--disc" in a else str(M.DISC)
    screen, _, (W, H, bg), _ = read_screen(src, disc)
    full = srgb_lin(palettes_rgb(screen)[0][np.frombuffer(bg, np.uint8).reshape(H, W)] / 255)
    if "--quad" in a:   # a face seen in perspective: its corners TL TR BR BL straightened to w x h
        i = a.index("--quad") + 1
        tl, tr, br, bl = (np.array([float(a[i + 2 * k]), float(a[i + 2 * k + 1])]) for k in range(4))
        t, s = np.mgrid[0:h, 0:w]
        s, t = ((s + 0.5) / w)[..., None], ((t + 0.5) / h)[..., None]
        p = (1 - t) * ((1 - s) * tl + s * tr) + t * ((1 - s) * bl + s * br) - 0.5
        p0 = np.floor(p).astype(np.int64)
        f = p - p0
        cx = lambda v: np.clip(v, 0, W - 1)  # noqa: E731
        cy = lambda v: np.clip(v, 0, H - 1)  # noqa: E731
        fx, fy = f[..., :1], f[..., 1:]
        x0, y0 = cx(p0[..., 0]), cy(p0[..., 1])
        x1, y1 = cx(p0[..., 0] + 1), cy(p0[..., 1] + 1)
        lin = ((full[y0, x0] * (1 - fx) + full[y0, x1] * fx) * (1 - fy) +
               (full[y1, x0] * (1 - fx) + full[y1, x1] * fx) * fy)
    else:
        lin = full[y:y + h, x:x + w]
    if "--flat" in a:   # divide out light gradients wider than N pixels (the art's baked shading)
        s = float(a[a.index("--flat") + 1])
        low = blur(lin, s / 2.5)
        lin = lin / np.maximum(low.mean(2, keepdims=True), 1e-4) * lin.mean((0, 1)).mean()
    if "--seamless" in a:   # cross-fade with the half-shifted copy towards the borders
        n = int(a[a.index("--seamless") + 1])
        rolled = np.roll(lin, (h // 2, w // 2), (0, 1))
        dy = np.minimum(np.arange(h), h - 1 - np.arange(h))[:, None]
        dx = np.minimum(np.arange(w), w - 1 - np.arange(w))[None, :]
        m = np.clip(np.minimum(dx, dy) / max(n, 1), 0, 1)[..., None]
        lin = lin * m + rolled * (1 - m)
    Image.fromarray((lin_srgb(lin) * 255 + 0.5).astype(np.uint8)).save(out)
    print(f"swatch {w} x {h} -> {out}")


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("render", "swatch"):
        sys.exit("usage: prerender.py render <model.glb> <map folder | screen> <out dir> --at X Z ... | "
                 "swatch <map folder | screen> X Y W H <out.png>")
    if a[0] == "render":
        render(a[1:])
    else:
        swatch(a[1:])


if __name__ == "__main__":
    main()
