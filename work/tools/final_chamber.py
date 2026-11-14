# WaruMonzaemon's Rift Chamber (screen 242) as dw1_map folders from Quaternius's Modular Sci-Fi MegaKit (CC0): the kit layout in work/maps/final_chamber.json rendered through a DW1 camera (sun, sky, glowing trims, lamps, the rift's purple), one 256-colour palette, collision from the floor, overlay pieces in front of characters, arrivals / exits, and check pictures.
#   python -P -E work/tools/final_chamber.py [--layout work/maps/final_chamber.json] [--quick] [--no-checks]
#          [--stage DIR] [--checks DIR]   (--stage: write the folders to DIR/<file> instead of the layout's paths,
#          e.g. to try a change while a build reads the real ones; --checks: where the check pictures go)
# Writes one dw1_map folder per look ("variants": sealed CHAMBER, open CHAMBERO: the screen variant picked by trigger)
# and check pictures in work/out/final_area/built_chamber/offline/. The output is a picture of third-party art: keep
# it in work/out (ignored by git). --quick: plain shading, no shadows (for layout work).
# Pipeline (prerender.py's path, extended): the pieces (glb_render.load; the kit is data: parsed, never run) are
# placed in the world (DW1: y down, 'scale' units per kit metre) and rasterised through the screen's camera
# (dw1_map.camera_matrix: the game's own projection, view values stored halved), 3x supersampled; light = sun with
# soft shadows (prerender.DepthMap) + sky occlusion + a coloured bounce; the base light is graded to the purple stage
# (the mock-up's grade: luminance, gamma, gain, tint); then, ungraded, point lights (the lamps, the open gate) and
# emission: the kit's trim sheets' accent bands (their detail masks: the red stripes of the base colour) and lamps
# glow in the rift's colour, quads with a pattern (the open gate's light); bloom on the emission; a beam of light over
# the way-back pad. Palette: one 255-colour fit over all looks (dw2_room.quantise's weighted k-means), ordered dither,
# index 0 = 0x0000 (see-through: the overlay pieces' empty texels; the background never uses it); the 3 time-of-day
# palettes are equal (an indoor screen loads the first).
# Collision: the pieces seen from above (highest surface per 20-unit sample): a 100-unit cell is walkable when
# 'walk_share' of its samples are floor (no surface higher than 'floor_max'), then cells where a character standing
# there would be wrongly covered by the picture (a surface nearer the camera that is not an overlay piece) are blocked,
# then the named cells (exits 110+, step-on 51-79, press X 80-109; 'force' also opens blocked cells).
# Overlays: each 'front' piece's own pixels as an 8-bit cut-out in the map palette (clut -1: the palette at (0, 480);
# transparency 4: opaque), one 256 x 256 page at VRAM (384, 0), sorted by the game at the piece's front foot.
import fnmatch
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import dw1_map as M  # noqa: E402
import dw2_room as R  # noqa: E402
import glb_render as G  # noqa: E402
import prerender as P  # noqa: E402
from tim import Tim  # noqa: E402

SS = 3
CHECKS = ROOT / "work/out/final_area/built_chamber/offline"
BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5


# ---------- the scene ----------

def setup_of(cam):
    """A DW1 setup: the eye above and before the look-at point (x, z) on the ground, pitch degrees down."""
    a = math.radians(cam["pitch"])
    ey, ez = -cam["dist"] * math.sin(a), -cam["dist"] * math.cos(a)
    lx, lz = cam["look"]
    vals = [int(round(v / 2)) * 2 for v in (lx, ey, lz + ez, lx, 0, lz)]
    return {"view": dict(zip(M.SETUP_WORDS, [v // 2 for v in vals])), "projection": cam["projection"],
            "width": cam["width"], "height": cam["height"]}


def build_scene(L, variant):
    """(model dict as glb_render.load gives plus 'piece' per triangle and 'quad' patterns, material names, pieces)."""
    cache, vs, ns, uvs, ts, ms, piece = {}, [], [], [], [], [], []
    tex, fac, names = {}, {}, []
    pieces = [p for p in L["pieces"] if variant in p.get("variants", [variant])]
    nv = 0
    for k, p in enumerate(pieces):
        kit, name = p["p"].split(":") if ":" in p["p"] else ("mega", p["p"])
        path = ROOT / L["kits"][kit] / f"{name}.gltf"
        if path not in cache:
            cache[path] = (G.load(path), P.material_names(path))
        m, mn = cache[path]
        s = np.array(p.get("s", 1.0) if isinstance(p.get("s"), list) else [p.get("s", 1.0)] * 3, float)
        c, si = math.cos(math.radians(p.get("yaw", 0))), math.sin(math.radians(p.get("yaw", 0)))
        rot = np.array([[c, 0, si], [0, 1, 0], [-si, 0, c]])
        x, z = p["at"]
        vs.append((m["v"] * s) @ rot.T + [x, p.get("y", 0.0), z])
        n = (m["n"] / s) @ rot.T
        ns.append(n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9))
        uvs.append(m["uv"])
        ts.append(m["tris"] + nv)
        base = len(names)
        nmat = max(len(mn), int(m["mat"].max()) + 1 if len(m["mat"]) else 0)
        ms.append(np.where(m["mat"] >= 0, m["mat"] + base, -1))
        for i in range(nmat):
            if i in m["tex"]:
                tex[base + i] = m["tex"][i]
            fac[base + i] = m["factor"].get(i, np.ones(4))
        names += list(mn) + [f"m{i}" for i in range(len(mn), nmat)]
        piece.append(np.full(len(m["tris"]), k))
        nv += len(m["v"])
    quads = [q for q in L.get("quads", []) if variant in q.get("variants", [variant])]
    for q in quads:   # two triangles, uv over the quad, a material of its own (black, emission by pattern)
        c4 = np.array(q["corners"], float)
        vs.append(c4)
        nrm = np.cross(c4[1] - c4[0], c4[3] - c4[0])
        ns.append(np.tile(nrm / np.linalg.norm(nrm), (4, 1)))
        uvs.append(np.array([[0, 1], [1, 1], [1, 0], [0, 0]], float))
        ts.append(np.array([[0, 1, 2], [0, 2, 3]]) + nv)
        k = len(names)
        names.append(f"quad:{q['name']}")
        fac[k] = np.array([0.0, 0, 0, 1])
        ms.append(np.array([k, k]))
        piece.append(np.full(2, -1 - quads.index(q)))
        nv += 4
    model = {"v": np.concatenate(vs), "n": np.concatenate(ns), "uv": np.concatenate(uvs), "tris": np.concatenate(ts),
             "mat": np.concatenate(ms), "tex": tex, "factor": fac, "piece": np.concatenate(piece), "quads": quads}
    return model, names, pieces


def world(model, scale):
    """Positions and normals in DW1 world units (y down, z away from the camera)."""
    v, n = model["v"], model["n"]
    return np.stack([v[:, 0], -v[:, 1], -v[:, 2]], 1) * scale, np.stack([n[:, 0], -n[:, 1], -n[:, 2]], 1)


def srgb_lin(c):
    return P.srgb_lin(np.asarray(c, float) / 255.0)


# ---------- rendering ----------

def emission_rules(L):
    tdir = ROOT / L["textures"]
    out = []
    for r in L.get("emissive", []):
        mask = None
        if r.get("mask"):
            img = np.asarray(Image.open(tdir / r["mask"]).convert("RGB"), np.float32) / 255
            mask = img.max(2)
        out.append(dict(r, _mask=mask, _col=srgb_lin(r["colour"]) * r.get("strength", 1.0)))
    return out


def pattern(name, u, v):
    """Emission patterns for quads (0..1): 'portal': light rising from the floor, bands of data streaming up."""
    if name == "portal":
        rise = 0.35 + 0.65 * v ** 0.6            # v = 1 at the floor
        lines = 0.75 + 0.25 * np.cos(v * 38 + np.sin(u * 9) * 2) ** 8
        edge = np.clip(np.minimum(u, 1 - u) * 6, 0, 1) ** 0.5
        return rise * lines * (0.6 + 0.4 * edge)
    return np.ones_like(u)


def render(L, variant, quick=False):
    """Picture pixels of one look: {'rgb': sRGB float (H, W, 3), 'depth': nearest view depth at SS (H*SS, W*SS),
    'piece': piece per SS sample (-1 none, <= -2 quads), 'emit': ...}."""
    model, names, pieces = build_scene(L, variant)
    setup = setup_of(L["camera"])
    cam = P.Camera(setup)
    W, H = setup["width"] * M.TILE, setup["height"] * M.TILE
    Pw, Nw = world(model, L["scale"])
    tris = model["tris"]
    px, py, pz = cam.project(Pw)
    if (pz < 1).any():
        sys.exit("part of the scene is behind the camera")
    tid, b1, b2 = G.rasterize(px * SS, py * SS, pz, tris, W * SS, H * SS)
    hit = tid >= 0
    t = tid[hit]
    bary = np.stack([1 - b1[hit] - b2[hit], b1[hit], b2[hit]], 1)
    tr = tris[t]
    Ph = sum(Pw[tr[:, k]] * bary[:, k:k + 1] for k in range(3))
    depth = np.full(W * SS * H * SS, np.inf)
    depth[hit] = (Ph - cam.pos) @ cam.R[2]
    pc = np.full(W * SS * H * SS, -1, np.int64)
    pc[hit] = model["piece"][t]
    Fw = P.norm(np.cross(Pw[tris[:, 1]] - Pw[tris[:, 0]], Pw[tris[:, 2]] - Pw[tris[:, 0]]))
    Ng = Fw[t].copy()
    Nv = P.norm(sum(Nw[tr[:, k]] * bary[:, k:k + 1] for k in range(3)) + 1e-12)
    view = P.norm(cam.pos - Ph)
    back = np.sum(Ng * view, 1) < 0
    Ng[back] *= -1
    Nv[back] *= -1
    Nv = np.where((np.sum(Nv * view, 1) < 0)[:, None], Ng, Nv)
    # albedo (prerender's: texture x factor, a little grime), emission by material
    v = model["v"]
    Fm = P.norm(np.cross(v[tris[:, 1]] - v[tris[:, 0]], v[tris[:, 2]] - v[tris[:, 0]]))[t] * \
        np.where(back, -1, 1)[:, None]
    loc = sum(np.stack([v[:, 0], v[:, 1], v[:, 2]], 1)[tr[:, k]] * bary[:, k:k + 1] for k in range(3)) * L["scale"]
    lt = L["light"]
    alb = P.albedo(model, names, {}, t, bary, loc, Fm, 0.0 if quick else lt.get("grime", 0.15), -Ph[:, 1])
    emit = np.zeros_like(alb)
    uv = sum(model["uv"][tr[:, k]] * bary[:, k:k + 1] for k in range(3))
    mats = model["mat"][t]
    for r in emission_rules(L):
        on = np.isin(mats, [k for k, nm in enumerate(names) if any(fnmatch.fnmatch(nm, g) for g in r["materials"])])
        if not on.any():
            continue
        if r["_mask"] is not None:
            mk = P.sample_bilinear(r["_mask"][..., None], uv[on, 0] % 1.0, uv[on, 1] % 1.0)[:, 0]
        else:
            mk = np.ones(on.sum())
        emit[on] += r["_col"] * mk[:, None]
        alb[on] *= (1 - mk * (1 - r.get("albedo", 0.15)))[:, None]
    for qi, q in enumerate(model["quads"]):
        on = model["piece"][t] == -1 - qi
        if on.any():
            emit[on] = srgb_lin(q["colour"]) * q.get("strength", 1.0) * pattern(q.get("pattern"), uv[on, 0],
                                                                               uv[on, 1])[:, None]
            alb[on] = 0
    # light
    if quick:
        L_dir = cam.direction(*lt["sun"])
        light = (0.35 + 0.65 * np.maximum(Nv @ L_dir, 0))[:, None] * np.ones(3)
    else:
        L_dir = cam.direction(*lt["sun"])
        share, size = lt.get("sun_share", 0.62), math.tan(math.radians(lt.get("sun_size", 3)))
        S, A = share / (L_dir @ P.UP), 1 - share
        smap = P.DepthMap(Pw, tris, L_dir, 2048)
        b = 1.5 * smap.texel
        vis = smap.soft(Ph + Ng * b, b, size)
        dirs = P.hemisphere(int(lt.get("sky", 40)))
        sky = np.zeros(len(Ph))
        rng = np.random.default_rng(2)
        for d in dirs:
            dm = P.DepthMap(Pw, tris, d, 320)
            bb = 1.5 * dm.texel
            cosn = np.maximum(Nv @ d, 0)
            on = cosn > 0
            sky[on] += dm.lit(Ph[on] + Ng[on] * bb, bb, [tuple(rng.uniform(-0.5, 0.5, 2))]) * cosn[on]
        sky /= np.sum(dirs @ P.UP)
        down = np.clip((1 - Nv @ P.UP) / 2, 0, 1)
        light = (S * np.maximum(Nv @ L_dir, 0) * vis)[:, None] + (A * sky)[:, None] + \
            lt.get("bounce", 0.2) * srgb_lin(lt.get("bounce_colour", [80, 80, 80]))[None] * down[:, None]
    base = alb * light * lt.get("exposure", 1.0)
    # the purple stage's grade on the base light (sRGB luminance, gamma, gain, tint), as in the approved mock-up
    gr = L["grade"]
    s = P.lin_srgb(base) * 255
    lum = s @ np.array([0.3, 0.55, 0.15])
    graded = srgb_lin(((lum / 255) ** gr["gamma"] * 255 * gr["gain"])[:, None] * np.array(gr["tint"]))
    # point lights (ungraded, no shadows): the albedo's luminance times the light's colour
    lum_alb = alb @ np.array([0.2126, 0.7152, 0.0722])
    pl = np.zeros_like(alb)
    for p in L.get("point_lights", []):
        if variant not in p.get("variants", [variant]):
            continue
        at = np.array([p["at"][0], -p["at"][1], -p["at"][2]]) * L["scale"]
        dv = at - Ph
        dist = np.linalg.norm(dv, axis=1)
        ndl = np.maximum(np.sum(Nv * dv, 1) / np.maximum(dist, 1e-6), 0)
        r = p["radius"] * L["scale"]
        pl += (lum_alb * ndl * p.get("strength", 1.0) / (1 + (dist / r) ** 2))[:, None] * srgb_lin(p["colour"])[None]
    full = np.zeros((W * SS * H * SS, 3))
    full[hit] = graded + pl
    em = np.zeros((W * SS * H * SS, 3))
    em[hit] = emit
    # to picture pixels: hits averaged with the void
    void = srgb_lin(L["void"])
    cov = hit.reshape(H, SS, W, SS).mean((1, 3))[..., None]
    col = (full + em).reshape(H, SS, W, SS, 3).sum((1, 3)) / (SS * SS)
    col += void * (1 - cov)
    em1 = em.reshape(H, SS, W, SS, 3).mean((1, 3))
    bl = L["bloom"]
    glow = np.stack([np.asarray(Image.fromarray(np.clip(em1[..., c] * 255, 0, 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(bl["sigma"])), float) / 255 for c in range(3)], -1)
    col += glow * bl["strength"]
    rgb = P.lin_srgb(np.clip(col, 0, 1)) * 255
    for e in L.get("effects", []):
        if e["type"] == "beam":
            rgb = beam(rgb, e, setup, depth.reshape(H * SS, W * SS))
    return {"rgb": rgb, "depth": depth.reshape(H * SS, W * SS), "piece": pc.reshape(H * SS, W * SS),
            "setup": setup, "pieces": pieces, "model": model, "Pw": Pw}


def beam(rgb, e, setup, depth_ss):
    """A column of light standing on the floor at (x, z): additive, fading upwards, behind nearer surfaces."""
    cam = P.Camera(setup)
    H, W = rgb.shape[:2]
    x, z = e["at"]
    ys = np.linspace(0, -e["height"], 200)
    out = rgb.copy()
    col = np.array(e["colour"], float)
    yy, xx = np.mgrid[0:H, 0:W]
    acc = np.zeros((H, W))
    for y in ys:
        c = np.array([[x, y, z], [x + e["radius"], y, z]])
        sx, sy, sz = cam.project(c)
        hw = max(abs(sx[1] - sx[0]), 0.8)
        f = (1 - y / -e["height"]) ** 1.5
        row = np.clip(np.round(sy[0]).astype(int), 0, H - 1)
        d = np.exp(-((xx[row] - sx[0]) / hw) ** 2 * 1.6) * f
        vis = depth_ss[min(row * SS + 1, H * SS - 1), np.clip(xx[row] * SS + 1, 0, W * SS - 1)] > sz[0] - 50
        acc[row] = np.maximum(acc[row], d * vis)
    acc = np.asarray(Image.fromarray((acc * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2)), float) / 255
    return out + acc[..., None] * col * e.get("strength", 0.7)


# ---------- palette ----------

def fit_palette(pictures):
    """One palette for all looks: 255 colours (dw2_room.quantise over the 15-bit colours of every picture) at 1-255,
    0x0000 at 0; each picture mapped with a 4 x 4 ordered dither of one 5-bit step. -> (palette words, [indices])."""
    words = []
    for rgb in pictures:
        q = (np.clip(rgb, 0, 255).astype(np.uint32) * 31 + 127) // 255
        words.append((q[..., 0] | q[..., 1] << 5 | q[..., 2] << 10).ravel())
    _, pal, rep = R.quantise(np.concatenate(words), k=255)
    used = pal[:rep["palette"]]             # the fitted colours (the rest is padding)
    cols = np.array([[c & 31, c >> 5 & 31, c >> 10 & 31] for c in used], float)
    out = []
    for rgb in pictures:
        h, w = rgb.shape[:2]
        c5 = rgb / 255 * 31 + BAYER[np.arange(h)[:, None] % 4, np.arange(w)[None, :] % 4][..., None] * 0.9
        flat = c5.reshape(-1, 3)
        idx = np.empty(len(flat), np.uint8)
        wt = np.array([2.0, 4.0, 3.0])
        for i in range(0, len(flat), 65536):
            d = (((flat[i:i + 65536, None, :] - cols[None]) ** 2) * wt).sum(2)
            idx[i:i + 65536] = d.argmin(1) + 1
        out.append(idx.reshape(h, w))
    words = [0x0000] + [c if c else 0x8000 for c in used] + [0x8000] * (255 - len(used))
    return words, out, rep


def pal_rgb(words):
    return np.array([M.ps1_rgb(c) for c in words], float)


# ---------- collision ----------

def heightmap(Pw, tris, x0, z0, x1, z1, step):
    """The highest surface (units above the floor, y down) per sample, nan where there is none."""
    nx, nz = int((x1 - x0) / step), int((z1 - z0) / step)
    sx, sy = (Pw[:, 0] - x0) / step, (z1 - Pw[:, 2]) / step
    hgt = -Pw[:, 1]
    tid, b1, b2 = G.rasterize(sx, sy, 1e5 - hgt, tris, nx, nz)
    out = np.full(nx * nz, np.nan)
    hit = tid >= 0
    tr = tris[tid[hit]]
    out[hit] = hgt[tr[:, 0]] * (1 - b1[hit] - b2[hit]) + hgt[tr[:, 1]] * b1[hit] + hgt[tr[:, 2]] * b2[hit]
    return out.reshape(nz, nx)


def collision(L, r, variant):
    """(collision bytes, report): floor -> walkable, wrongly covered cells blocked, the named cells."""
    C = L["collision"]
    st = C["sample"]
    Pw, tris = r["Pw"], r["model"]["tris"]
    hm = heightmap(Pw, tris, -5000, -5000, 5000, 5000, st)
    r["hm"] = (hm, st)
    per = 100 // st
    nz, nx = hm.shape
    floor = (~np.isnan(hm)) & (hm <= C["floor_max"])
    share = floor.reshape(nz // per, per, nx // per, per).mean((1, 3))     # [row from z = +5000 down][col]
    coll = bytearray([0x80] * (M.GRID * M.GRID))
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            if share[tz, tx] >= C["walk_share"]:
                coll[tx + tz * M.GRID] = 0
    walk0 = sum(1 for v in coll if v == 0)
    covered = occlusion(L, r, coll)
    for (tx, tz), n in covered.items():
        if n >= C["occlusion_px"]:
            coll[tx + tz * M.GRID] = 0x80
    named = {}
    for c in L["cells"]:
        if variant not in c.get("variants", [variant]):
            continue
        n = 0
        for tz in range(M.GRID):
            for tx in range(M.GRID):
                x, _, z = M.cell_centre(tx, tz)
                if "rect" in c:
                    a, b, cc, d = c["rect"]
                    inside = a <= x < cc and b <= z < d
                else:
                    cx, cz, rr = c["circle"]
                    inside = math.hypot(x - cx, z - cz) <= rr
                i = tx + tz * M.GRID
                if inside and (c.get("force") or coll[i] < 0x80):
                    coll[i] = c["value"]
                    n += 1
        named[c["name"]] = n
    after = {k: n for k, n in occlusion(L, r, coll).items() if n >= C["occlusion_px"]}
    rep = {"floor cells": walk0, "blocked for wrong cover": sum(1 for n in covered.values() if n >= C["occlusion_px"]),
           "named": named, "walkable": sum(1 for v in coll if v < 0x80),
           "walkable but wrongly covered (named cells)": len(after)}
    return bytes(coll), rep


def occlusion(L, r, coll):
    """{cell: samples}: walkable cells where a standing character (a cylinder) would be covered in the picture by a
    surface nearer the camera that no overlay piece draws again."""
    setup, depth, piece = r["setup"], r["depth"], r["piece"]
    cam = P.Camera(setup)
    front = {k for k, p in enumerate(r["pieces"]) if p.get("tag") == "front"}
    body = L["collision"]["body"]
    H, W = depth.shape
    ang = np.linspace(0, 2 * math.pi, 12, endpoint=False)
    hs = np.linspace(20, body["height"], 8)
    out = {}
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            if coll[tx + tz * M.GRID] >= 0x80:
                continue
            x, _, z = M.cell_centre(tx, tz)
            pts = np.array([[x + body["radius"] * math.cos(a), -h, z + body["radius"] * math.sin(a)]
                            for a in ang for h in hs])
            sx, sy, sz = cam.project(pts)
            ix, iy = np.round(sx * SS).astype(int), np.round(sy * SS).astype(int)
            ok = (ix >= 0) & (ix < W) & (iy >= 0) & (iy < H)
            d, pc = depth[iy[ok], ix[ok]], piece[iy[ok], ix[ok]]
            bad = (d < sz[ok] - 60) & ~np.isin(pc, list(front))
            if bad.any():
                out[(tx, tz)] = int(bad.sum())
    return out


# ---------- overlay pieces ----------

def overlays(L, r, idx):
    """(8-bit TIM bytes, sprites, instances) for the 'front' pieces: their own pixels (where the piece is the nearest
    surface in at least half the samples) as cut-outs in the map palette, packed into one 256 x 256 page at (384, 0)."""
    piece, setup = r["piece"], r["setup"]
    H, W = idx.shape
    cam = P.Camera(setup)
    front = [k for k, p in enumerate(r["pieces"]) if p.get("tag") == "front"]
    page = np.zeros((256, 256), np.uint8)
    sprites, inst, shelf_x, shelf_y, shelf_h = [], [], 0, 0, 0
    for k in front:
        own = (piece == k).reshape(H, SS, W, SS).mean((1, 3)) >= 0.5
        if not own.any():
            continue
        ys, xs = np.nonzero(own)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        w, h = x1 - x0, y1 - y0
        if shelf_x + w > 256:
            shelf_x, shelf_y, shelf_h = 0, shelf_y + shelf_h, 0
        if shelf_y + h > 256 or w > 256:
            sys.exit(f"overlay piece {k} ({w} x {h}) does not fit the 256 x 256 page")
        page[shelf_y:shelf_y + h, shelf_x:shelf_x + w] = np.where(own[y0:y1, x0:x1], idx[y0:y1, x0:x1], 0)
        # the sort point: the piece's front foot (its lowest part's nearest point to the camera)
        pts = r["Pw"][r["model"]["tris"][r["model"]["piece"] == k].ravel()]
        low = pts[-pts[:, 1] < 60]
        foot = low[np.argmin(low[:, 2])] if len(low) else pts[np.argmin(pts[:, 2])]
        sprites.append({"tex_x": int(shelf_x), "tex_y": int(shelf_y), "width": int(w), "height": int(h),
                        "some_x": int(round(foot[0])), "some_y": 0, "some_z": int(round(foot[2])), "clut": -1,
                        "transparency": 4})
        inst.append({"frames": [len(sprites) - 1] + [-1] * 7, "times": [1] + [0] * 7, "x": int(x0), "y": int(y0),
                     "flag": 0})
        shelf_x += w
        shelf_h = max(shelf_h, h)
    return page, sprites, inst


def tim8(page, words):
    """An 8-bit TIM of the page at VRAM (384, 0) with the map palette as its CLUT at (0, 480) (loadMapImage1 does not
    upload a CLUT that sits at y 480: the map's own palette is there)."""
    return Tim(1, (384, 0, 128, 256), page.tobytes(), (0, 480, 256, 1), struct.pack("<256H", *words)).build()


# ---------- the folders ----------

def write_folder(L, vname, r, idx, words, coll, page, sprites, inst, stage=None):
    v = L["variants"][vname]
    setup = r["setup"]
    screen = R.new_screen(setup, L["lights_from"], v["file"], L["sound_bank"], [words, words, words])
    ex = screen["entities"]["exits"]
    for i, a in enumerate(L["arrivals"]):
        ex[i].update(spawn_x=a["x"], spawn_y=0, spawn_z=a["z"], rotation=a["rotation"], target_screen=a["target"][0],
                     target_exit=a["target"][1])
    images = {}
    if sprites:
        images["8bpp_0.tim"] = tim8(page, words)
        screen["images"], screen["images8"] = ["8bpp_0.tim"], 1
        screen["objects"] = {"sprites": sprites, "instances": inst}
    W, H = setup["width"] * M.TILE, setup["height"] * M.TILE
    out = Path(stage) / v["file"] if stage else ROOT / v["out"]
    M.write_dir(out, screen, images, (W, H, idx.astype(np.uint8).tobytes()), coll)
    same, nm, nt = R.roundtrip(out)
    return out, same, nm, nt


# ---------- checks ----------

_TYPES = None


def char_model(typ, recolour=None):
    """A DW1 Digimon / the Tamer (type 0) in its first animation's bind pose: local vertices (y down), faces, texels,
    palettes (waru_drafts' W1 'shadow bear' in purple when recolour == 'waru_purple', as g11_rift does in the game)."""
    import dw1_mmd as MM
    import tim as T
    global _TYPES
    disk, dw1 = ROOT / "work/dw1/disks/us", ROOT / "work/dw1"
    _TYPES = _TYPES or MM.load_types(str(dw1))
    stem, bones, skel_name = _TYPES[typ]
    mmd = MM.Mmd.parse(MM.mmd_path(str(disk), typ, stem).read_bytes())
    tim, _ = T.read_alltim_slot((disk / "CHDAT/ALLTIM.TIM").read_bytes(), typ)
    skel = MM.load_skeleton(str(dw1), skel_name)
    mats = MM.world_matrices(skel, MM.bind_pose(mmd.anim.anims[mmd.anim.table[0]], bones))
    obj_bone = {o: b for b, (o, _) in enumerate(skel) if o >= 0}
    V, faces = [], []
    rows = tim.clut_rect[3]
    for oi, o in enumerate(mmd.tmd.objects):
        if oi not in obj_bone:
            continue
        rr, tt = mats[obj_bone[oi]]
        base = len(V)
        for j in range(o["nv"]):
            p = struct.unpack_from("<3h", mmd.tmd.vpool, (o["v_index"] + j) * 8)
            V.append([sum(rr[i][k] * p[k] for k in range(3)) + tt[i] for i in range(3)])
        for pr in MM.decode_prims(o["prims"]):
            vv = [base + k for k in pr["verts"]]
            row = min(max((pr["cba"] - 0x7A00) >> 6, 0), rows - 1)
            uv = pr["uvs"]
            faces += [(row, (vv[0], vv[1], vv[2]), (uv[0], uv[1], uv[2]))]
            if len(vv) == 4:
                faces.append((row, (vv[1], vv[3], vv[2]), (uv[1], uv[3], uv[2])))
    idx = np.frombuffer(bytes(tim.indices()), np.uint8).reshape(tim.height, tim.width_px)
    pals = np.array([[c[:3] for c in tim.palette(r)] for r in range(rows)], float)
    if recolour == "waru_purple":
        import waru_drafts as WD
        pals, _ = WD.palettes("W1", pals, WD.PURPLE)
    return np.array(V, float), faces, idx, pals


def draw_char(setup, ch, pos, rot, H, W):
    """(RGBA layer H x W, view depth of its feet) of a character at world (x, z) facing rot (0 = down the screen)."""
    V, faces, idx, pals = ch
    rr, tt, h, w2, h2 = M.camera_matrix(setup)
    a = rot / 4096 * 2 * math.pi
    c, s = math.cos(a), math.sin(a)
    Wv = V @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]).T + [pos[0], 0, pos[1]]
    q = Wv @ np.array(rr).T + np.array(tt)
    sx, sy, sz = (w2 + h * q[:, 0] / q[:, 2]) * SS, (h2 + h * q[:, 1] / q[:, 2]) * SS, q[:, 2]
    lay = np.zeros((H * SS, W * SS, 4))
    zb = np.full((H * SS, W * SS), np.inf)
    light = P.norm(np.array([0.3, -0.8, -0.5]))
    for row, vs, uv in faces:
        x, y, z = sx[list(vs)], sy[list(vs)], sz[list(vs)]
        det = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
        x0, x1 = max(int(x.min()), 0), min(int(x.max()) + 1, W * SS)
        y0, y1 = max(int(y.min()), 0), min(int(y.max()) + 1, H * SS)
        if abs(det) < 1e-9 or x0 >= x1 or y0 >= y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        l1 = ((gx - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (gy - y[0])) / det
        l2 = ((x[1] - x[0]) * (gy - y[0]) - (gx - x[0]) * (y[1] - y[0])) / det
        l0 = 1 - l1 - l2
        iz = l0 / z[0] + l1 / z[1] + l2 / z[2]
        zz = 1 / np.maximum(iz, 1e-9)
        ok = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6) & (zz < zb[y0:y1, x0:x1])
        if not ok.any():
            continue
        tu = np.array(uv, float)
        u = (l0 * tu[0, 0] / z[0] + l1 * tu[1, 0] / z[1] + l2 * tu[2, 0] / z[2]) / iz
        v = (l0 * tu[0, 1] / z[0] + l1 * tu[1, 1] / z[1] + l2 * tu[2, 1] / z[2]) / iz
        ci = idx[np.clip(v[ok].astype(int), 0, idx.shape[0] - 1), np.clip(u[ok].astype(int), 0, idx.shape[1] - 1)]
        col = pals[row][ci]
        see = (col.sum(1) > 0) | (ci != 0)
        n3 = P.norm(np.cross(Wv[vs[1]] - Wv[vs[0]], Wv[vs[2]] - Wv[vs[0]]))
        yy, xx = np.nonzero(ok)
        yy, xx = yy[see] + y0, xx[see] + x0
        zb[yy, xx] = zz[ok][see]
        lay[yy, xx, :3] = col[see] * (0.55 + 0.45 * abs(n3 @ light))
        lay[yy, xx, 3] = 1
    lay = lay.reshape(H, SS, W, SS, 4)
    a_ = lay[..., 3].mean((1, 3))
    rgb = (lay[..., :3] * lay[..., 3:]).sum((1, 3)) / np.maximum(lay[..., 3].sum((1, 3)), 1e-9)[..., None]
    q0 = np.array(rr) @ np.array([pos[0], 0, pos[1]]) + np.array(tt)
    return np.dstack([rgb, a_]), q0[2]


def game_view(L, vname, r, idx, words, sprites, inst, page, chars):
    """The screen as the game draws it: the background, then characters and overlay pieces painted far to near by
    their sort depth (the ordering table: a piece by its sort point, a character by its feet)."""
    setup = r["setup"]
    H, W = idx.shape
    pic = pal_rgb(words)[idx]
    rr, tt, *_ = M.camera_matrix(setup)
    items = []
    for c in chars:
        layer, d = draw_char(setup, char_model(c["type"], c.get("recolour")), (c["x"], c["z"]), c["rotation"], H, W)
        items.append((d, "char", layer, c))
        rad = 0.45 * (180 if c["type"] == 0 else 260)
        shadow(pic, setup, (c["x"], c["z"]), rad)
    for s, i in zip(sprites, inst):
        d = (np.array(rr) @ np.array([s["some_x"], s["some_y"], s["some_z"]]) + np.array(tt))[2]
        items.append((d, "sprite", (s, i), None))
    for d, kind, obj, _ in sorted(items, key=lambda it: -it[0]):
        if kind == "char":
            a = obj[..., 3:]
            pic = pic * (1 - a) + obj[..., :3] * a
        else:
            s, i = obj
            tex = page[s["tex_y"]:s["tex_y"] + s["height"], s["tex_x"]:s["tex_x"] + s["width"]]
            y0, x0 = i["y"], i["x"]
            region = pic[y0:y0 + s["height"], x0:x0 + s["width"]]
            m = tex[:region.shape[0], :region.shape[1]] != 0
            region[m] = pal_rgb(words)[tex[:region.shape[0], :region.shape[1]][m]]
    return pic


def shadow(img, setup, pos, radius, strength=0.4):
    cam = M.camera(setup)
    pts = [cam((pos[0] + radius * math.cos(t), 0, pos[1] + radius * math.sin(t))) for t in np.linspace(0, 6.28, 40)]
    m = Image.new("L", (img.shape[1], img.shape[0]), 0)
    ImageDraw.Draw(m).polygon([(p[0], p[1]) for p in pts if p], fill=255)
    img *= 1 - strength * (np.asarray(m, float)[..., None] / 255)


COLOURS = {"blocked": (200, 40, 40, 70), "walk": (40, 230, 90, 55), "step": (255, 220, 40, 140),
           "press": (40, 220, 255, 140), "exit": (60, 110, 255, 170)}


def collision_view(setup, pic, coll, arrivals, scale=2):
    img = Image.fromarray(np.clip(pic, 0, 255).astype(np.uint8)).resize((pic.shape[1] * scale, pic.shape[0] * scale),
                                                                       Image.NEAREST).convert("RGBA")
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    cam = M.camera(setup)
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            v = coll[tx + tz * M.GRID]
            kind = "blocked" if v >= 0x80 else "walk" if v == 0 else "step" if v < 80 else "press" if v < 110 \
                else "exit"
            if kind == "blocked":
                continue
            q = [cam(c) for c in M.cell_corners(tx, tz)]
            if None in q:
                continue
            d.polygon([(x * scale, y * scale) for x, y in q], fill=COLOURS[kind], outline=(255, 255, 255, 40))
    font = ImageFont.load_default()
    for i, a in enumerate(arrivals):
        p = cam((a["x"], 0, a["z"]))
        x, y = p[0] * scale, p[1] * scale
        d.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(255, 255, 255, 255), width=2)
        ang = a["rotation"] / 4096 * 2 * math.pi
        q = cam((a["x"] - 250 * math.sin(ang), 0, a["z"] - 250 * math.cos(ang)))
        d.line([(x, y), (q[0] * scale, q[1] * scale)], fill=(255, 255, 255, 255), width=2)
        d.text((x + 9, y - 6), f"arrival {i}", fill=(255, 255, 255, 255), font=font)
    return Image.alpha_composite(img, over).convert("RGB")


def window(pic, setup, x, z, w=320, h=240, lift=20):
    """The part of the picture the game shows with the Tamer at (x, z): centred on him, kept inside the picture
    (lift 0: centred on the ground point itself, as a script's MOVE_CAMERA_TO does)."""
    p = M.camera(setup)((x, 0, z))
    H, W = pic.shape[:2]
    x0 = int(min(max(p[0] - w / 2, 0), W - w))
    y0 = int(min(max(p[1] - h / 2 - lift, 0), H - h))
    return pic[y0:y0 + h, x0:x0 + w]


def path_check(L, looks, words):
    """The Tamer drawn as the game draws him (feet at y = 0) at the layout's check points ('check' 'path', the walk up
    the ramp to the gate) in the open look, and how far below the rendered surface his feet are there (the floor's
    height under him in picture pixels): path_open.png, path.txt."""
    r, idx, coll, page, sprites, inst = looks["open"]
    setup = r["setup"]
    cam = M.camera(setup)
    hm, st = r["hm"]
    lines, chars = [], []
    for x, z in L["check"]["path"]:
        col, row = int((x + 5000) / st), int((5000 - z) / st)
        near = hm[max(row - 2, 0):row + 3, max(col - 2, 0):col + 3]
        h = max(float(np.nanmax(near)) if np.isfinite(near).any() else 0.0, 0.0)
        p0, p1 = cam((x, 0, z)), cam((x, -h, z))
        tall = cam((x, 0, z))[1] - cam((x, -332, z))[1]
        tx, tz = M.cell_at(x, z)
        v = coll[tx + tz * M.GRID]
        lines.append(f"({x}, {z}): surface {h:.0f} units up, feet drawn {p0[1] - p1[1]:.1f} px low (Tamer {tall:.0f} px tall); "
                     f"cell value {v}")
        chars.append({"type": 0, "x": x, "z": z, "rotation": 2048})
    pic = game_view(L, "open", r, idx, words, sprites, inst, page, chars)
    big = Image.fromarray(np.clip(pic, 0, 255).astype(np.uint8)).resize((pic.shape[1] * 2, pic.shape[0] * 2),
                                                                       Image.NEAREST)
    big.save(CHECKS / "path_open.png")
    (CHECKS / "path.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join("  path " + ln for ln in lines))


def checks(L, looks, words):
    CHECKS.mkdir(parents=True, exist_ok=True)
    if L["check"].get("path"):
        path_check(L, looks, words)
    font = ImageFont.load_default()
    for vname, (r, idx, coll, page, sprites, inst) in looks.items():
        chars = [c for c in L["check"]["chars"] if vname in c.get("variants", [vname])]
        pic = game_view(L, vname, r, idx, words, sprites, inst, page, chars)
        Image.fromarray(np.clip(pic, 0, 255).astype(np.uint8)).save(CHECKS / f"{vname}_game.png")
        Image.fromarray(np.clip(pic, 0, 255).astype(np.uint8)).resize((pic.shape[1] * 2, pic.shape[0] * 2),
                                                                      Image.NEAREST).save(CHECKS / f"{vname}_game_2x.png")
        collision_view(r["setup"], pal_rgb(words)[idx], coll, L["arrivals"]).save(CHECKS / f"{vname}_collision.png")
        # an arrival's 'view' [x, z]: the camera its script sets on arrival (the jump's landing, 2026-11-12)
        wins = [window(pic, r["setup"], *a["view"], lift=0) if "view" in a else window(pic, r["setup"], a["x"], a["z"])
                for a in L["arrivals"]]
        sheet = Image.new("RGB", (len(wins) * 652, 480 + 22), (14, 10, 20))
        for i, wv in enumerate(wins):
            sheet.paste(Image.fromarray(np.clip(wv, 0, 255).astype(np.uint8)).resize((640, 480), Image.NEAREST),
                        (i * 652, 22))
            ImageDraw.Draw(sheet).text((i * 652 + 4, 5), f"{vname}: the game's 320 x 240 view at arrival {i} "
                                       f"({L['arrivals'][i]['name']})", fill=(255, 230, 120), font=font)
        sheet.save(CHECKS / f"{vname}_windows.png")
    # a character behind a column: the overlay piece must draw over him
    r, idx, coll, page, sprites, inst = looks["sealed"]
    b = L["check"]["behind_column"]
    pic = game_view(L, "sealed", r, idx, words, sprites, inst, page, [b])
    pno = game_view(L, "sealed", r, idx, words, [], [], page, [b])
    cam = M.camera(r["setup"])
    p = cam((b["x"], 0, b["z"]))
    x0, y0 = int(p[0]) - 60, int(p[1]) - 110
    crop = lambda a: Image.fromarray(np.clip(a[max(y0, 0):y0 + 140, max(x0, 0):x0 + 120], 0, 255).astype(np.uint8))  # noqa
    s = Image.new("RGB", (2 * 360 + 10, 440), (14, 10, 20))
    s.paste(crop(pno).resize((360, 420), Image.NEAREST), (0, 20))
    s.paste(crop(pic).resize((360, 420), Image.NEAREST), (370, 20))
    ImageDraw.Draw(s).text((4, 4), "behind the truss column: without overlay pieces | with them (as the game sorts them)",
                           fill=(255, 230, 120), font=font)
    s.save(CHECKS / "overlay_behind_column.png")


def main():
    a = sys.argv[1:]
    global CHECKS
    lay = Path(a[a.index("--layout") + 1]) if "--layout" in a else ROOT / "work/maps/final_chamber.json"
    stage = a[a.index("--stage") + 1] if "--stage" in a else None
    if "--checks" in a:
        CHECKS = Path(a[a.index("--checks") + 1])
    L = json.loads(lay.read_text(encoding="utf-8"))
    quick = "--quick" in a
    renders = {}
    for vname in L["variants"]:
        print(f"render {vname} ...", flush=True)
        renders[vname] = render(L, vname, quick)
    words, idxs, rep = fit_palette([renders[v]["rgb"] for v in L["variants"]])
    print(f"palette: {rep}")
    looks = {}
    for (vname, r), idx in zip(renders.items(), idxs):
        coll, crep = collision(L, r, vname)
        page, sprites, inst = overlays(L, r, idx)
        out, same, nm, nt = write_folder(L, vname, r, idx, words, coll, page, sprites, inst, stage)
        n_tiles = r["setup"]["width"] * r["setup"]["height"]
        print(f"{vname}: {out} ({n_tiles} tiles, {len(sprites)} overlay pieces), collision {crep}, round trip "
              f"{'same bytes' if same[0] and same[1] else 'DIFFERENT'} (.MAP {nm} B, .TFS {nt} B)")
        if not (same[0] and same[1]):
            sys.exit(1)
        looks[vname] = (r, idx, coll, page, sprites, inst)
    if "--no-checks" not in a:
        checks(L, looks, words)
        print(f"checks -> {CHECKS}")


if __name__ == "__main__":
    main()
