# A crater rendered into File City South through the screen's exact camera, its floor (and, at stage 4, the lower
# walls) showing Mt. Infinity's circuit maze (circuit.py) glowing softly; walls of layered rock (a swatch of Great
# Canyon screen 43's rock column, darkened to earth), a ragged rim of torn soil, the apron carrying the screen's own
# grass (each point coloured by the background where it lay flat, relit by its tilt). Sun shadows and sky occlusion
# from the crater itself (prerender.py's depth maps), green bounce light on the walls, a soft bloom.
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
import common as C  # noqa: E402
import circuit as Q  # noqa: E402

UP = np.array([0.0, -1.0, 0.0])
SHAPE = [(0.07, 3, 1.0), (0.05, 5, 2.2), (0.03, 9, 0.4), (0.018, 17, 3.1)]


def wob(t, terms):
    return sum(a * np.sin(k * t + p) for a, k, p in terms)


def profile(rn, t, R, depth, floor, rim, apron, rng_noise):
    """Height (up) at normalized radius rn and angle t."""
    rimh = rim * (1 + 0.35 * wob(t, [(1, 7, 0.3), (0.7, 13, 1.9), (0.5, 23, 0.8)]))
    h = np.where(rn <= floor, -depth, 0.0)
    u = np.clip((rn - floor) / (1 - floor), 0, 1)
    wall = -depth + (rimh + depth) * (u ** 1.9 * 0.55 + u ** 4 * 0.45)
    h = np.where((rn > floor) & (rn <= 1), wall, h)
    v = np.clip((rn - 1) / (apron - 1), 0, 1)
    h = np.where(rn > 1, rimh * (1 - v) ** 2.4, h)
    return h + rng_noise


def mesh(R, depth, floor=0.42, rim=None, apron=1.45, NR=110, NA=260, seed=7):
    """World positions (DW1: y down) of a polar-grid crater around (CX, CZ), triangles, and per-vertex (rn, t, h)."""
    rng = np.random.default_rng(seed)
    rim = 0.13 * R if rim is None else rim
    rs = apron * (np.arange(NR + 1) / NR) ** 1.1
    ts = 2 * np.pi * np.arange(NA) / NA
    rn, t = np.meshgrid(rs, ts, indexing="ij")
    s = 1 + wob(t, SHAPE)
    x = C.CX + rn * R * s * np.cos(t)
    z = C.CZ + rn * R * s * np.sin(t)
    noise = (C.fbm2(x, z, seed, 140.0, 3) - 0.5) * 2.6 + (C.fbm2(x, z, seed + 3, 45.0, 2) - 0.5) * 1.2
    amp = np.where(rn < floor, 3.0, np.where(rn < 1, 18.0 * R / 1000, 6.0 * R / 1000))
    amp = amp * np.clip((apron - rn) / 0.15, 0, 1)
    h = profile(rn, t, R, depth, floor, rim, apron, noise * amp)
    P = np.stack([x, -h, z], -1).reshape(-1, 3)
    I = []
    for i in range(NR):
        for j in range(NA):
            a, b = i * NA + j, i * NA + (j + 1) % NA
            c, d = a + NA, b + NA
            I += [a, c, b, b, c, d]
    tris = np.array(I, np.int64).reshape(-1, 3)
    return P, tris, np.stack([rn.ravel(), t.ravel(), h.ravel()], 1)


def vertex_normals(P, tris):
    N = np.zeros_like(P)
    fn = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    for k in range(3):
        np.add.at(N, tris[:, k], fn)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    if (N @ UP).mean() < 0:
        N = -N
    return N


def light(P, N, Pw, tris, cam, L, nsky=40, sun_share=0.62):
    """Sun (soft shadows) + sky (occlusion) relative to open flat ground (= 1)."""
    smap = C.R.DepthMap(Pw, tris, L, 2048)
    b = 1.5 * smap.texel
    vis = smap.soft(P + N * b, b, math.tan(math.radians(3.0)))
    dirs = C.R.hemisphere(nsky)
    sky = np.zeros(len(P))
    wsum = np.sum(dirs @ UP)
    rng = np.random.default_rng(2)
    for d in dirs:
        dm = C.R.DepthMap(Pw, tris, d, 320)
        bb = 1.5 * dm.texel
        cosn = np.maximum(N @ d, 0)
        on = cosn > 0
        sky[on] += dm.lit(P[on] + N[on] * bb, bb, [tuple(rng.uniform(-0.5, 0.5, 2))]) * cosn[on]
    sky /= wsum
    sun_up = L @ UP
    S, A = sun_share / sun_up, 1 - sun_share
    return S * np.maximum(N @ L, 0) * vis + A * sky, vis, sky


def rock_texture():
    p = C.TMP / "sw" / "col43.png"
    if not p.exists():   # Great Canyon screen 43's rock column (prerender.py swatch)
        p.parent.mkdir(parents=True, exist_ok=True)
        C.R.swatch([str(C.screen_dir(43)), "300", "20", "180", "180", str(p), "--flat", "40", "--seamless", "20"])
    rgb = np.asarray(Image.open(p).convert("RGB"), np.float64)
    lum = rgb.mean(-1, keepdims=True)
    return lum + (rgb - lum) * 0.35                       # the canyon's orange pulled towards grey


def render(img, scr, R, depth, glow=1.0, floor=0.42, wall_circuit=0.0, tile=600.0, rim_soil=(74, 58, 44),
           ss=3, seed=7, earth=(0.50, 0.42, 0.35), green=(90, 255, 120), board=(6, 20, 13), bloom=1.0, torn_w=0.14,
           moff=(650, 560), bounce_rgb=(40.0, 150.0, 85.0), rim=None):
    """The crater over the picture img (H, W, 3, 0..255); returns the new picture and the emissive layer. green /
    board: the circuit's tracks and its dark board between them; bounce_rgb: their light on the walls."""
    cam = C.camera(scr)
    H, W = img.shape[:2]
    Pw, tris, A = mesh(R, depth, floor, rim=rim, seed=seed)
    Nv = vertex_normals(Pw, tris)
    px, py, pz = cam.project(Pw)
    box = (max(0, int(px.min()) - 2), max(0, int(py.min()) - 2), min(W, int(px.max()) + 3), min(H, int(py.max()) + 3))
    F = C.Frag(cam, Pw, tris, box, ss)
    P = F.P
    N = F.attr(Nv)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    a = F.attr(A)
    rn, th, hgt = a[:, 0], a[:, 1], a[:, 2]
    L = C.sun_dir(cam)
    lit, vis, sky = light(P, N, Pw, tris, cam, L)
    # --- albedo
    # apron / rim: the background's own pixel where this point lay flat, then torn soil towards the rim
    gx, gy, _ = cam.project(np.stack([P[:, 0], np.zeros(len(P)), P[:, 2]], 1))
    flat = C.sample(img, gx, gy)
    rock = rock_texture()
    rw = rock.shape[0]
    circ = th * R                                          # arc length around the crater
    u = circ / 260.0 * rw
    v = (-P[:, 1] + 3000) / 260.0 * rw * 0.8
    rk = C.sample_wrap(rock, u, v) * np.asarray(earth)
    wx, wz = P[:, 0], P[:, 2]
    n1 = C.fbm2(wx, wz, seed + 1, 260.0, 3)
    soil_t = C.sample_wrap(rock, wx / 120 * rw, wz / 120 * rw)
    soil_t = soil_t.mean(-1, keepdims=True) * 0.6 + soil_t * 0.4
    grain = np.random.default_rng(seed + 8).normal(0, 0.10, (len(wx), 1))
    soil = soil_t / soil_t.mean() * np.asarray(rim_soil) * (1 + grain)
    # where the soil shows: inside the rim, and torn up around it with a ragged edge
    torn = C.smoothstep(1.0 + torn_w + 0.08 * (n1 - 0.5) * 4, 0.98, rn)
    alb = flat * (1 - torn[:, None]) + soil * torn[:, None]
    wallw = C.smoothstep(0.98, 0.86, rn)                   # rock below the rim
    alb = alb * (1 - wallw[:, None]) + rk * wallw[:, None]
    col = alb * lit[:, None]
    # --- the circuit floor (emissive): the mosaic in world x, z; on the walls (wall_circuit) by arc length / height
    M, Aimg, unit = Q.mosaic(4, seed=11)
    tex = M.shape[0] / (4 * tile)                          # texels per world unit (a cube top = tile units)
    fm = C.sample_wrap(M, (wx - C.CX) * tex + moff[0], (wz - C.CZ) * tex + moff[1])
    n2 = C.fbm2(wx, wz, seed + 5, 120.0, 4)
    edge = floor + 0.07 + 0.10 * (n2 - 0.5) * 2
    on_floor = C.smoothstep(edge + 0.03, edge - 0.03, rn)
    if wall_circuit > 0:      # the maze climbs the walls in tongues
        wm = C.sample_wrap(M, circ * tex + 400, (-P[:, 1]) * tex * 1.0 + 50)
        reach = -depth + (depth * wall_circuit) * (0.55 + 0.9 * C.fbm2(np.cos(th) * 3, np.sin(th) * 3, seed + 9, 1.2, 3))
        up_w = C.smoothstep(reach + 25, reach - 25, hgt) * (rn > floor - 0.02) * (rn < 1.0)
        fm = fm * on_floor + wm * up_w * (1 - on_floor)
        on_floor = np.maximum(on_floor, up_w)
    em = (np.asarray(board) + fm[:, None] * (np.asarray(green) - np.asarray(board))) * glow
    # the floor's board is dark; lit faintly by the sky
    col = col * (1 - on_floor[:, None]) + (em + col * 0.15) * on_floor[:, None]
    # green light from the floor on the walls (falls off with height above it)
    above = np.clip((hgt + depth) / depth, 0, 1.5)
    toward = np.clip(0.35 + 0.65 * (-(N[:, 0] * (wx - C.CX) + N[:, 2] * (wz - C.CZ)) /
                                    np.maximum(np.hypot(wx - C.CX, wz - C.CZ), 1)), 0, 1)
    bounce = glow * 0.45 * np.exp(-above * 2.6) * toward * (1 - on_floor) * (rn < 1.05)
    bounce_c = bounce[:, None] * np.asarray(bounce_rgb, np.float64) * (0.5 + 0.5 * alb.mean(1, keepdims=True) / 90)
    col = col + bounce_c
    # alpha: fade out at the apron's edge (the colours there are the background's anyway)
    alpha = C.smoothstep(1.43, 1.30, rn)
    changed = C.smoothstep(1.0 + torn_w + 0.12, 1.0 + torn_w - 0.02, rn)
    fw = (1 - torn) * (1 - wallw) * alpha                  # the share that is the background's own grass
    reg, cov = F.resolve(np.concatenate([col * alpha[:, None], alpha[:, None],
                                         (em * on_floor[:, None]) * alpha[:, None], changed[:, None],
                                         (fw * gx)[:, None], (fw * gy)[:, None], fw[:, None], (fw * lit)[:, None],
                                         bounce_c * alpha[:, None], (rn < 1.0)[:, None] * alpha[:, None]], 1))
    x0, y0, x1, y1 = box
    out = img.copy()
    a_ = reg[..., 3:4]
    out[y0:y1, x0:x1] = reg[..., :3] + img[y0:y1, x0:x1] * (1 - a_)
    # supersampling softens the grass grain on the apron: add the background's fine detail back
    fwr = reg[..., 10]
    ok = fwr > 0.05
    hp = img - C.blur(img, 0.9)
    hx, hy = reg[..., 8][ok] / fwr[ok], reg[..., 9][ok] / fwr[ok]
    det = hp[np.clip(hy.astype(np.int64), 0, H - 1), np.clip(hx.astype(np.int64), 0, W - 1)]
    sub = out[y0:y1, x0:x1]
    sub[ok] += det * reg[..., 11][ok][:, None] * 0.8
    E = np.zeros_like(img)
    E[y0:y1, x0:x1] = reg[..., 4:7]
    # soften the new pixels a touch (the 1999 renders are soft)
    soft = C.blur(out, 0.45)
    mask = np.zeros((H, W))
    mask[y0:y1, x0:x1] = reg[..., 7]
    out = out * (1 - mask[..., None]) + soft * mask[..., None]
    # grain on the new surfaces (the torn soil and the walls), as the 1999 renders have
    lum = out @ [0.3, 0.59, 0.11]
    emis = np.clip(E.max(-1) / 60, 0, 1)
    grn = np.random.default_rng(seed + 31).normal(0, 1, (H, W))
    out = out * (1 + (0.09 * grn * mask * (1 - emis)))[..., None]
    # bloom from the glowing tracks
    if bloom > 0:
        glowmap = E * (E.max(-1, keepdims=True) > 0)
        b = 0.55 * C.blur(glowmap, 2.0) + 0.45 * C.blur(glowmap, 6.0) + 0.35 * C.blur(glowmap, 16.0)
        out = out + b * bloom * 0.6
    else:
        b = np.zeros_like(img)
    # for the palette fit and the collision (make.py): the light the crater gives off (glow, its bounce on the walls,
    # bloom; it stays lit at night) and the hole (inside the rim crest) per pixel
    glow_all = E.copy()
    glow_all[y0:y1, x0:x1] += reg[..., 12:15]
    glow_all += b * bloom * 0.6
    hole = np.zeros((H, W))
    hole[y0:y1, x0:x1] = reg[..., 15]
    return out, E, dict(box=box, F=F, P=P, rn=rn, emissive=glow_all, hole=hole, changed=mask)
