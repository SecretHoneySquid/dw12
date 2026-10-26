# Stage 2's buckled ground: the turf around the cracks' centre breaks into jagged slabs (Voronoi cells with torn
# edges) that tilt and spike upwards towards the middle, hinged on their outer edges; faint green light shines up from
# the dark void beneath through the gaps. `shape` warps the outline radially (the user: "it still looks like a
# circle": it reaches out along the cracks instead), and the slabs tilt little and sit close (no "disconnected
# floating rocks"). Rendered through FCS's exact camera: every slab's top shows the screen's own
# grass from where it lay flat (the point mapped back through the slab's motion, then through the camera onto the
# background), relit by its tilt; the slab sides are soil; a skirt of flat ground around catches the slabs' shadows.
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from scipy.spatial import Voronoi  # noqa: E402
import common as C  # noqa: E402
import crater as K  # noqa: E402

UPV = np.array([0.0, -1.0, 0.0])


def clip_convex(poly, clip):
    """Sutherland-Hodgman: polygon (n, 2) clipped by a convex counter-clockwise polygon."""
    out = list(poly)
    for a, b in zip(clip, np.roll(clip, -1, 0)):
        inp, out = out, []
        if not inp:
            break
        e = b - a

        def inside(p):
            return e[0] * (p[1] - a[1]) - e[1] * (p[0] - a[0]) >= 0
        s = inp[-1]
        for p in inp:
            if inside(p):
                if not inside(s):
                    out.append(isect(s, p, a, b))
                out.append(p)
            elif inside(s):
                out.append(isect(s, p, a, b))
            s = p
    return np.array(out)


def isect(p, q, a, b):
    d1, d2 = q - p, b - a
    den = d1[0] * d2[1] - d1[1] * d2[0]
    t = ((a[0] - p[0]) * d2[1] - (a[1] - p[1]) * d2[0]) / den
    return p + t * d1


def ccw(poly):
    x, y = poly[:, 0], poly[:, 1]
    return poly if (x * np.roll(y, -1) - np.roll(x, -1) * y).sum() > 0 else poly[::-1]


def jag(poly, rng, step=22.0, amp=7.0):
    """Torn edges: each side cut into short steps jittered across."""
    out = []
    for a, b in zip(poly, np.roll(poly, -1, 0)):
        L = np.linalg.norm(b - a)
        n = max(1, int(L / step))
        nrm = np.array([-(b - a)[1], (b - a)[0]]) / max(L, 1e-9)
        for k in range(n):
            t = k / n
            p = a + (b - a) * t
            if k:
                p = p + nrm * rng.normal(0, amp)
            out.append(p)
    return np.array(out)


def rot_axis(axis, ang):
    axis = axis / np.linalg.norm(axis)
    x, y, z = axis
    c, s = math.cos(ang), math.sin(ang)
    return np.array([[c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s],
                     [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s],
                     [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)]])


def warp(q, shape):
    """Centre-relative ground points (n, 2) pushed out radially by shape(angle)."""
    q = np.asarray(q, np.float64)
    return q * np.asarray(shape(np.arctan2(q[..., 1], q[..., 0])))[..., None]


def build(r0=330.0, seed=4, gap=12.0, thick=75.0, tilt=1.0, shape=None, inner=(48, 58, 18.0)):
    """Slabs, void and ground skirt as one mesh. Returns positions (DW1 y down), triangles, per-triangle material
    (0 slab top, 1 slab side, 2 void, 3 skirt), per-vertex original flat position (x, z) for tops / skirt, per-vertex
    side coordinates (along, down) for sides, and the void's normalized radius. shape: angle -> radius factor of the
    outline (default round); inner: the middle wedges' tilt range (degrees) and lift."""
    if shape is None:
        shape = lambda t: np.ones_like(np.asarray(t, np.float64))   # noqa: E731
    rng = np.random.default_rng(seed)
    seeds = []
    n_in, n_out = 6, 9
    for k in range(n_in):           # the inner ring: wedges meeting in the middle, their tips pushed up into a peak
        a = 2 * math.pi * k / n_in + rng.normal(0, 0.15) + 0.3
        seeds.append(np.array([math.cos(a), math.sin(a)]) * r0 * rng.uniform(0.28, 0.36))
    for k in range(n_out):
        a = 2 * math.pi * k / n_out + rng.normal(0, 0.15)
        seeds.append(np.array([math.cos(a), math.sin(a)]) * r0 * rng.uniform(0.78, 0.88))
    n_real = len(seeds)
    for k in range(14):
        a = 2 * math.pi * k / 14
        seeds.append(np.array([math.cos(a), math.sin(a)]) * r0 * 1.6)
    seeds = np.array(seeds)
    far = np.array([[1, 1], [-1, 1], [1, -1], [-1, -1]]) * r0 * 8
    vor = Voronoi(np.concatenate([seeds, far]))
    circle = np.array([[math.cos(t), math.sin(t)] for t in np.linspace(0, 2 * math.pi, 72, endpoint=False)]) * r0
    P, T, M, O, S = [], [], [], [], []

    def add(p, o, s):
        P.append(p)
        O.append(o)
        S.append(s)
        return len(P) - 1

    centre_h = 0.0
    for k in range(n_real):
        reg = vor.regions[vor.point_region[k]]
        if -1 in reg or not reg:
            continue
        cell = ccw(np.array([vor.vertices[i] for i in reg]))
        c = seeds[k]
        g_k = gap * (1.4 if k < n_in else 1.0)
        cell = c + (cell - c) * np.clip(1 - g_k / np.maximum(np.linalg.norm(cell - c, axis=1), 1), 0.4, 1)[:, None]
        cell = clip_convex(cell, circle)
        if len(cell) < 3:
            continue
        c = cell.mean(0)
        cell = jag(cell, rng)
        rr = np.linalg.norm(cell, axis=1)
        out_edge = rr > r0 * 0.96            # the rim of the disc: pushed a little under the skirt (closed)
        cell[out_edge] *= ((r0 + 6) / rr[out_edge])[:, None]
        d = np.linalg.norm(c) / r0
        cell = warp(cell, shape)
        c = warp(c, shape)
        rdir = c / max(np.linalg.norm(c), 1e-6) if d > 0.08 else np.array([math.cos(1.1), math.sin(1.1)])
        # hinge on the outer edge, the inner side rises (more towards the middle); the middle slab is pushed up
        proj = (cell - c) @ rdir
        hinge = c + rdir * proj.max()
        tang = np.array([-rdir[1], rdir[0]])
        if k >= n_in:
            ang, lift = math.radians(rng.uniform(14, 24)) * tilt, 0.0
        else:
            ang, lift = math.radians(rng.uniform(inner[0], inner[1])) * tilt, inner[2] * tilt
        ang_roll = math.radians(rng.normal(0, 5)) * tilt
        # y-up frame: x, z ground, y up; rotating about the tangent lifts the side towards -rdir
        axis3 = np.array([tang[0], 0.0, tang[1]])
        Rm = rot_axis(axis3, ang) @ rot_axis(np.array([rdir[0], 0, rdir[1]]), ang_roll)
        test = Rm @ np.array([-rdir[0], 0.0, -rdir[1]])
        if test[1] < 0:
            Rm = rot_axis(axis3, -ang) @ rot_axis(np.array([rdir[0], 0, rdir[1]]), ang_roll)
        h3 = np.array([hinge[0], 0.0, hinge[1]])

        def move(q2, y_up):
            q = np.array([q2[0], y_up, q2[1]])
            q = Rm @ (q - h3) + h3 + np.array([0, lift, 0])
            return np.array([q[0] + C.CX, -q[1], q[2] + C.CZ])     # DW1: y down
        n = len(cell)
        cen = cell.mean(0)
        ic = add(move(cen, 0.0), (cen[0] + C.CX, cen[1] + C.CZ), (0, 0))
        top = [add(move(q, 0.0), (q[0] + C.CX, q[1] + C.CZ), (0, 0)) for q in cell]
        for i in range(n):
            T.append([ic, top[i], top[(i + 1) % n]])
            M.append(0)
        # sides: soil, along the perimeter and down the slab
        th = thick * rng.uniform(0.8, 1.2)
        run = 0.0
        for i in range(n):
            a2, b2 = cell[i], cell[(i + 1) % n]
            L = np.linalg.norm(b2 - a2)
            ia = add(move(a2, 0.0), (0, 0), (run, 0))
            ib = add(move(b2, 0.0), (0, 0), (run + L, 0))
            ja = add(move(a2, -th), (0, 0), (run, th))
            jb = add(move(b2, -th), (0, 0), (run + L, th))
            T += [[ia, ja, ib], [ib, ja, jb]]
            M += [1, 1]
            run += L
        # the underside: soil (seen on the slabs tilted past the camera's view)
        jc = add(move(cen, -th), (0, 0), (cen[0] * 0.7 + 400, th + 40))
        bot = [add(move(q, -th), (0, 0), (q[0] * 0.7 + 400, th + 40 + q[1] * 0.7)) for q in cell]
        for i in range(n):
            T.append([jc, bot[(i + 1) % n], bot[i]])
            M.append(1)
        centre_h = max(centre_h, lift)
    # the void under the slabs: a shallow dark bowl, rim at the disc's edge
    NA, NR = 96, 10
    base = len(P)
    for i in range(NR + 1):
        rn = i / NR
        for j in range(NA):
            t = 2 * math.pi * j / NA
            x, z = warp((rn * r0 * math.cos(t), rn * r0 * math.sin(t)), shape)
            y = 140 * (1 - rn ** 2)                             # below ground (DW1 y down)
            add(np.array([x + C.CX, y, z + C.CZ]), (x + C.CX, z + C.CZ), (rn, 0))
    for i in range(NR):
        for j in range(NA):
            a, b = base + i * NA + j, base + i * NA + (j + 1) % NA
            c, d = a + NA, b + NA
            T += [[a, c, b], [b, c, d]]
            M += [2, 2]
    # the skirt: flat ground around, to receive shadows and hide slab parts below ground
    base = len(P)
    rads = [1.0, 1.15, 1.35, 1.7, 2.3, 3.0]
    for rr in rads:
        for j in range(NA):
            t = 2 * math.pi * j / NA
            x, z = warp((rr * r0 * math.cos(t), rr * r0 * math.sin(t)), shape)
            add(np.array([x + C.CX, 0.0, z + C.CZ]), (x + C.CX, z + C.CZ), (rr, 0))
    for i in range(len(rads) - 1):
        for j in range(NA):
            a, b = base + i * NA + j, base + i * NA + (j + 1) % NA
            c, d = a + NA, b + NA
            T += [[a, c, b], [b, c, d]]
            M += [3, 3]
    return np.array(P), np.array(T, np.int64), np.array(M), np.array(O, np.float64), np.array(S, np.float64)


def render(img, scr, r0=330.0, seed=4, glow=0.5, ss=4, soil=(78, 62, 48), tilt=1.0, bloom=1.0, gap=12.0, shape=None,
           inner=(48, 58, 18.0)):
    cam = C.camera(scr)
    H, W = img.shape[:2]
    Pw, tris, mat, orig, side = build(r0, seed, gap=gap, tilt=tilt, shape=shape, inner=inner)
    px, py, pz = cam.project(Pw)
    sel = np.unique(tris[mat < 3])
    bx0, by0 = int(px[sel].min()) - 12, int(py[sel].min()) - 12
    bx1, by1 = int(px[sel].max()) + 14, int(py[sel].max()) + 12
    box = (max(0, bx0), max(0, by0), min(W, bx1), min(H, by1))
    F = C.Frag(cam, Pw, tris, box, ss)
    m = mat[F.t]
    P, N = F.P, F.N
    o = F.attr(orig)
    sd = F.attr(side)
    L = C.sun_dir(cam)
    caster = mat < 2                                         # slabs cast the shadows
    lit, vis, sky = K.light(P, N, Pw, tris[caster], cam, L, nsky=32)
    # tops and skirt: the background where the point lay flat
    gx, gy, _ = cam.project(np.stack([o[:, 0], np.zeros(len(o)), o[:, 1]], 1))
    flat = C.sample(img, gx, gy)
    near = img[np.clip(gy.astype(np.int64), 0, H - 1), np.clip(gx.astype(np.int64), 0, W - 1)]
    rock = K.rock_texture()
    rw = rock.shape[0]
    soil_t = C.sample_wrap(rock, sd[:, 0] / 200 * rw, sd[:, 1] / 200 * rw + 17)
    soil_t = soil_t.mean(-1, keepdims=True) * 0.7 + soil_t * 0.3
    soil_c = soil_t / soil_t.mean() * np.asarray(soil)
    # a band of turf (roots) at the top of each side, then soil getting darker downwards
    turf = C.smoothstep(14, 6, sd[:, 1])[:, None]
    side_c = soil_c * (1 - 0.45 * C.smoothstep(10, 60, sd[:, 1]))[:, None]
    side_c = side_c * (1 - turf) + flat * 0.8 * turf
    col = np.zeros((len(P), 3))
    top = m == 0
    col[top] = near[top] * lit[top, None]
    sd_ = m == 1
    col[sd_] = side_c[sd_] * lit[sd_, None]
    sk = m == 3
    col[sk] = 0.0                                          # the skirt: only its shadow on the background
    # the void: near black earth, a faint green light from below, strongest in the middle
    vo = m == 2
    rn = sd[vo, 0]
    g = glow * np.exp(-(rn / 0.62) ** 2)
    col[vo] = np.array([14.0, 12.0, 10.0]) * (0.6 + 0.4 * sky[vo, None]) + g[:, None] * np.array([70.0, 210.0, 110.0])
    # green light from the gaps on the slab sides (the faces looking down / inwards get it)
    down = np.clip(-(N @ UPV), 0, 1)                         # facing downwards
    below = np.clip(P[:, 1] / 60 + 0.4, 0, 1)                # near / below ground level
    gside = glow * 0.5 * (0.4 * down + 0.6 * below) * sd_
    col += gside[:, None] * np.array([30.0, 150.0, 80.0])
    em = np.zeros((len(P), 3))
    em[vo] = g[:, None] * np.array([70.0, 210.0, 110.0])
    # skirt alpha fades out at its far edge
    alpha = (m < 3).astype(np.float64)
    shade = np.where(sk, lit, 1.0)                         # the skirt's light (its shadows), else 1
    changed = (m < 3).astype(np.float64)
    tf = top.astype(np.float64)
    reg, cov = F.resolve(np.concatenate([col * alpha[:, None], alpha[:, None], em, changed[:, None],
                                         (shade * sk)[:, None], sk[:, None].astype(np.float64),
                                         o * tf[:, None], tf[:, None], (lit * tf)[:, None],
                                         (gside[:, None] * np.array([30.0, 150.0, 80.0])) * alpha[:, None]], 1))
    x0, y0, x1, y1 = box
    out = img.copy()
    a_ = reg[..., 3:4]
    skc = reg[..., 9:10]
    ratio = np.where(skc > 0, reg[..., 8:9] / np.maximum(skc, 1e-9), 1.0)
    ratio = 1 + (ratio - 1) * np.clip(skc / np.maximum(1 - a_, 1e-9), 0, 1)
    out[y0:y1, x0:x1] = reg[..., :3] + img[y0:y1, x0:x1] * ratio * (1 - a_)
    # the supersampling softens the grass grain on the tops: add the background's fine detail back, taken where each
    # pixel's top point lay flat
    tc = reg[..., 12]
    hp = img - C.blur(img, 0.9)
    ok = tc > 0.05
    ox, oz = reg[..., 10][ok] / tc[ok], reg[..., 11][ok] / tc[ok]
    hx, hy, _ = cam.project(np.stack([ox, np.zeros(len(ox)), oz], 1))
    det = hp[np.clip(hy.astype(np.int64), 0, H - 1), np.clip(hx.astype(np.int64), 0, W - 1)]
    lt = reg[..., 13][ok] / tc[ok]
    sub = out[y0:y1, x0:x1]
    sub[ok] += det * (lt * tc[ok])[:, None] * 0.7
    E = np.zeros_like(img)
    E[y0:y1, x0:x1] = reg[..., 4:7]
    mask = np.zeros((H, W))
    mask[y0:y1, x0:x1] = reg[..., 7]
    glow = (0.5 * C.blur(E, 1.5) + 0.9 * C.blur(E, 4) + 0.6 * C.blur(E, 10)) * bloom
    out = out + glow
    # for the palette fit and the collision (make.py): the green light (void glow, its light on the slab sides,
    # bloom; it stays lit at night) and the slabs / void per pixel
    gs = np.zeros((H, W, 3))
    gs[y0:y1, x0:x1] = reg[..., 14:17]
    return out, E, dict(emissive=E + gs + glow, hole=mask, changed=mask)
