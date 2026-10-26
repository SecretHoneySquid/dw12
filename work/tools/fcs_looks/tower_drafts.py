# Rough drafts of the Battle Tower's outside for the user to choose from: six simple 3D towers (low-detail meshes,
# procedural materials, a few DW1 textures) rendered through File City South's exact camera and sun into the meadow's
# top-right corner, where the shed stood, with their shadows and sky occlusion on the ground.
#   python -P -E work/tools/fcs_looks/tower_drafts.py      (numpy, scipy, PIL; writes work/out/tower_drafts: game art)
# A data monolith (Mt. Infinity circuit cubes), B stone ruin, C steel scaffold, D pagoda, E colosseum stack, F antenna
# spire; G the user's mix of C and F (2026-10-19: "combines the scaffolding and antenna tower ... darker, almost black,
# and bigger"), built at full size, standing a little further from the top edge so its antenna shows; G only:
#   python -P -E work/tools/fcs_looks/tower_drafts.py G
# Drafts only: nothing here goes into the game.
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
import common as C  # noqa: E402
import crater as K  # noqa: E402
import circuit as Q  # noqa: E402

OUT = C.ROOT / "work/out/tower_drafts"
SPOT = (512.0, 100.0)         # picture point (zoomed look) the tower's footprint centre stands on
SCALE = 1.8                   # the meshes below are built small and scaled up about the footprint centre
UPV = np.array([0.0, -1.0, 0.0])


class Mesh:
    def __init__(self):
        self.P, self.T, self.M = [], [], []

    def add(self, verts, tris, mat):
        base = sum(len(p) for p in self.P)
        self.P.append(np.asarray(verts, np.float64))
        self.T.append(np.asarray(tris, np.int64) + base)
        self.M += [mat] * len(tris)

    def arrays(self):
        return np.concatenate(self.P), np.concatenate(self.T), np.array(self.M)


def ring(cx, cz, r, y, n, phase, sx=1.0, sz=1.0):
    a = phase + 2 * np.pi * np.arange(n) / n
    return np.stack([cx + r * sx * np.cos(a), np.full(n, y), cz + r * sz * np.sin(a)], 1)


def cyl(m, c, r0, r1, h0, h1, n, mat, phase=0.0, cap=True, sx=1.0, sz=1.0, cap_mat=None):
    """A (truncated) cone / prism from height h0 to h1 (world units up) around c = (x, z)."""
    lo, hi = ring(c[0], c[1], r0, -h0, n, phase, sx, sz), ring(c[0], c[1], r1, -h1, n, phase, sx, sz)
    v = np.concatenate([lo, hi])
    t = [[i, (i + 1) % n, n + i] for i in range(n)] + [[(i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    m.add(v, t, mat)
    if cap and r1 > 0:
        v = np.concatenate([hi, [[c[0], -h1, c[1]]]])
        m.add(v, [[i, (i + 1) % n, n] for i in range(n)], cap_mat or mat)


def box(m, c, w, d, h0, h1, mat, top_mat=None, yaw=0.0):
    """An axis box (yawed) of width w (x), depth d (z), from h0 to h1."""
    r = math.hypot(w, d) / 2
    a0 = math.atan2(d, w)
    pts = []
    for k, a in enumerate((a0, math.pi - a0, math.pi + a0, -a0)):
        pts.append((c[0] + r * math.cos(a + yaw), c[1] + r * math.sin(a + yaw)))
    lo = [[x, -h0, z] for x, z in pts]
    hi = [[x, -h1, z] for x, z in pts]
    v = np.array(lo + hi)
    t = [[i, (i + 1) % 4, 4 + i] for i in range(4)] + [[(i + 1) % 4, 4 + (i + 1) % 4, 4 + i] for i in range(4)]
    m.add(v, t, mat)
    m.add(np.array(hi), [[0, 1, 2], [0, 2, 3]], top_mat or mat)


def beam(m, p0, p1, w, mat):
    """A square beam of width w from world point p0 to p1 (x, h, z: h up)."""
    a = np.array([p0[0], -p0[1], p0[2]], np.float64)
    b = np.array([p1[0], -p1[1], p1[2]], np.float64)
    d = b - a
    d /= np.linalg.norm(d)
    ref = np.array([0, 1.0, 0]) if abs(d[1]) < 0.9 else np.array([1.0, 0, 0])
    u = np.cross(d, ref)
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    cs = [(u + v), (u - v), (-u - v), (-u + v)]
    cs = [c * w / 2 for c in cs]
    verts = [a + c for c in cs] + [b + c for c in cs]
    t = [[i, (i + 1) % 4, 4 + i] for i in range(4)] + [[(i + 1) % 4, 4 + (i + 1) % 4, 4 + i] for i in range(4)]
    m.add(np.array(verts), t, mat)


def disc(m, c, h, r, tilt, yaw, mat, n=16, depth=30):
    """A shallow dish at height h facing outwards (yaw), tilted up by `tilt` radians."""
    lo, hi = ring(0, 0, r, 0, n, 0), ring(0, 0, r * 0.2, -depth, n, 0)
    v = np.concatenate([lo, hi, [[0, -depth, 0]]])
    t = [[i, (i + 1) % n, n + i] for i in range(n)] + [[(i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    t += [[n + i, n + (i + 1) % n, 2 * n] for i in range(n)]
    # face the dish's axis (local -y) outwards: rotate about z by (90 deg - tilt), then about y by yaw
    a = math.pi / 2 - tilt
    rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
    v = v @ rz.T @ ry.T + np.array([c[0], -h, c[1]])
    m.add(v, t, mat)


# ---------- the six towers (world units; c = footprint centre, f = unit vector towards the camera) ----------

def tower_a(c, f):
    m, s, g = Mesh(), 230.0, 8.0
    rng = np.random.default_rng(3)
    heights = {}
    for i in range(-1, 2):
        for j in range(-1, 2):
            core = (i == 0 and j == 0)
            ring_ = abs(i) + abs(j)
            heights[(i, j)] = 15 if core else (9 if ring_ == 1 else 5) + int(rng.integers(0, 3))
    for (i, j), n in heights.items():
        for k in range(n):
            x, z = c[0] + i * s, c[1] + j * s
            box(m, (x, z), s - g, s - g, k * s, (k + 1) * s - g, "circuit")
    # the door: a glowing slot in the face towards the camera
    door = (c[0] + f[0] * (1.5 * s - g / 2 + 4), c[1] + f[1] * (1.5 * s - g / 2 + 4))
    box(m, door, 90, 10, 0, 170, "door_green", yaw=math.atan2(f[1], f[0]) + math.pi / 2)
    return m


def tower_b(c, f):
    m = Mesh()
    cyl(m, c, 330, 300, 0, 120, 10, "stone", phase=0.2)
    cyl(m, c, 290, 250, 120, 2900, 10, "stone", phase=0.2)
    for h in (700, 1400, 2100):
        cyl(m, c, 275 - h * 0.012, 270 - h * 0.012, h, h + 50, 10, "stone_band", phase=0.2)
    for k in range(4):   # buttresses
        a = 0.2 + math.pi / 2 * k + math.pi / 4
        p = (c[0] + 300 * math.cos(a), c[1] + 300 * math.sin(a))
        box(m, p, 120, 120, 0, 600 - 60 * k, "stone", yaw=a)
    door = (c[0] + f[0] * 300, c[1] + f[1] * 300)
    box(m, door, 120, 30, 0, 230, "door_green", yaw=math.atan2(f[1], f[0]) + math.pi / 2)
    return m


def tower_c(c, f):
    m, w, H = Mesh(), 260.0, 3200
    box(m, c, 520, 520, 0, 60, "concrete")
    box(m, c, 300, 300, 60, H, "panel")
    corners = [(c[0] + sx * w, c[1] + sz * w) for sx in (-1, 1) for sz in (-1, 1)]
    for x, z in corners:
        beam(m, (x, 0, z), (x, H, z), 40, "steel")
    for h in range(500, H, 500):
        box(m, c, 2 * w + 40, 2 * w + 40, h, h + 25, "deck", top_mat="deck")
        for (x0, z0), (x1, z1) in zip(corners, corners[1:] + corners[:1]):
            pass
    order = [corners[0], corners[1], corners[3], corners[2]]
    for k in range(4):   # braces on each side, alternating
        (x0, z0), (x1, z1) = order[k], order[(k + 1) % 4]
        for h in range(0, H - 500, 500):
            beam(m, (x0, h, z0), (x1, h + 500, z1), 22, "steel")
    for k, (x, z) in enumerate(corners):   # rails at the deck edges
        nx, nz = order[(order.index((x, z)) + 1) % 4]
        for h in range(500, H, 500):
            beam(m, (x, h + 110, z), (nx, h + 110, nz), 14, "hazard")
    p = (c[0] - w * 0.9, c[1] + w * 0.4)
    cyl(m, p, 40, 40, 0, H, 10, "pipe")
    door = (c[0] + f[0] * 152, c[1] + f[1] * 152)
    box(m, door, 120, 8, 60, 260, "door_dark", yaw=math.atan2(f[1], f[0]) + math.pi / 2)
    box(m, (c[0] + f[0] * 280, c[1] + f[1] * 280), 200, 120, 0, 20, "hazard",
        yaw=math.atan2(f[1], f[0]) + math.pi / 2)
    return m


def tower_d(c, f):
    m, h = Mesh(), 0.0
    box(m, c, 820, 820, 0, 80, "stone_light")
    h = 80
    for k, w in enumerate((640, 540, 450, 370, 300, 240)):
        wall = 280 if k else 320
        box(m, c, w, w, h, h + wall, "wood_red")
        r0 = (w / 2 + 120) * math.sqrt(2)
        cyl(m, c, r0, r0 * 0.55, h + wall, h + wall + 70, 4, "roof", phase=math.pi / 4, cap=False)
        cyl(m, c, r0 * 0.55, r0 * 0.33, h + wall + 70, h + wall + 120, 4, "roof", phase=math.pi / 4)
        h += wall + 120
    cyl(m, c, 18, 6, h, h + 500, 8, "gold")
    door = (c[0] + f[0] * 322, c[1] + f[1] * 322)
    box(m, door, 140, 8, 80, 300, "door_dark", yaw=math.atan2(f[1], f[0]) + math.pi / 2)
    return m


def tower_e(c, f):
    m, h = Mesh(), 0.0
    for k, (r, t) in enumerate(((430, 320), (395, 300), (360, 290), (325, 280), (290, 270), (255, 260),
                                (220, 250), (190, 240))):
        cyl(m, c, r, r * 0.97, h, h + t, 28, "arches", cap=False)
        cyl(m, c, r * 1.04, r * 1.04, h + t, h + t + 30, 28, "sandstone", cap_mat="sandstone")
        for j in range(12):   # red posts around each rim
            a = 2 * math.pi * j / 12 + k * 0.13
            p = (c[0] + r * 0.98 * math.cos(a), c[1] + r * 0.98 * math.sin(a))
            box(m, p, 22, 22, h + t + 30, h + t + 100, "red")
        h += t + 30
    door = (c[0] + f[0] * 432, c[1] + f[1] * 432)
    box(m, door, 150, 8, 0, 240, "door_dark", yaw=math.atan2(f[1], f[0]) + math.pi / 2)
    return m


def tower_f(c, f):
    m, H = Mesh(), 3600
    box(m, c, 560, 420, 0, 230, "concrete", top_mat="concrete")
    cyl(m, c, 70, 30, 230, H, 8, "steel")
    for h in range(500, H, 450):
        cyl(m, c, 120 - h * 0.02, 120 - h * 0.02, h, h + 18, 8, "steel")
        box(m, (c[0] + 60, c[1]), 22, 22, h + 18, h + 50, "light_red")
    for h, a, r in ((900, 0.6, 150), (1500, 2.6, 120), (2100, 4.4, 100)):
        disc(m, (c[0] + 90 * math.cos(a), c[1] + 90 * math.sin(a)), h, r, 0.4, a, "white")
    for k in range(3):   # guy wires
        a = 0.8 + 2 * math.pi * k / 3
        beam(m, (c[0] + 760 * math.cos(a), 0, c[1] + 760 * math.sin(a)), (c[0], 1800, c[1]), 8, "steel")
    door = (c[0] + f[0] * 212, c[1] + f[1] * 212)
    box(m, door, 130, 8, 0, 180, "door_dark", yaw=math.atan2(f[1], f[0]) + math.pi / 2)
    return m


def tower_g(c, f):
    """A near-black steel lattice tower (C) carrying an antenna mast, dishes and red beacons (F), full size."""
    m = Mesh()
    yaw = math.atan2(f[1], f[0]) + math.pi / 2
    box(m, c, 1750, 1650, 0, 70, "plinth_dark", yaw=yaw)
    r0, r1, top = 760.0, 430.0, 860.0             # the lattice's half-width at the ground and at its top deck
    e = np.array([math.cos(yaw), math.sin(yaw)])
    n_ = np.array([-e[1], e[0]])

    def corner(sx, sz, h, rr=None):
        r = rr if rr is not None else r0 + (r1 - r0) * h / top
        p = np.array(c) + e * sx * r + n_ * sz * r
        return (p[0], h, p[1])
    cs = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    for sx, sz in cs:                              # the four legs
        beam(m, corner(sx, sz, 70), corner(sx, sz, top), 90, "steel_dark")
    levels = [70, 330, 600, top]
    for a, b in zip(levels, levels[1:]):           # X braces on every face, ring beams at every level
        for k in range(4):
            (sx0, sz0), (sx1, sz1) = cs[k], cs[(k + 1) % 4]
            beam(m, corner(sx0, sz0, a), corner(sx1, sz1, b), 36, "steel_dark")
            beam(m, corner(sx1, sz1, a), corner(sx0, sz0, b), 36, "steel_dark")
            beam(m, corner(sx0, sz0, b), corner(sx1, sz1, b), 44, "hazard_dark" if b == top else "steel_dark")
    # the enclosed core with its door and dim red window slits
    box(m, c, 820, 760, 70, 640, "panel_dark", top_mat="deck_dark", yaw=yaw)
    door = (c[0] + f[0] * 384, c[1] + f[1] * 384)
    box(m, door, 200, 10, 70, 360, "door_red", yaw=yaw)
    for h in (430, 540):
        box(m, (c[0] + f[0] * 383, c[1] + f[1] * 383), 560, 8, h, h + 24, "slit_red", yaw=yaw)
    # the top deck: an open grating
    box(m, c, 2 * r1 + 40, 2 * r1 + 40, top, top + 24, "grate_dark", yaw=yaw)
    # the antenna: a tapering mast of three legs from the top deck up, dishes and beacons on it
    for k in range(3):
        a = yaw + 2 * math.pi * k / 3
        beam(m, (c[0] + 190 * math.cos(a), top + 24, c[1] + 190 * math.sin(a)),
             (c[0] + 30 * math.cos(a), 5200, c[1] + 30 * math.sin(a)), 46, "steel_dark")
    for h in range(int(top) + 160, 5200, 220):
        rr = 190 - (h - top) * 0.037
        cyl(m, c, rr, rr, h, h + 20, 3, "steel_dark", phase=yaw)
    for h, a, r in ((960, 0.9, 260), (1080, 3.7, 220), (1230, 5.4, 190), (1400, 2.2, 160)):
        disc(m, (c[0] + 200 * math.cos(yaw + a), c[1] + 200 * math.sin(yaw + a)), h, r, 0.35, yaw + a, "dish_dark")
    for sx, sz in cs:                              # red beacons on the top deck's corners
        x, h, z = corner(sx, sz, top)
        box(m, (x, z), 50, 50, top + 24, top + 100, "light_red")
    for h in range(1200, 5200, 400):
        box(m, (c[0] + 90 * math.cos(yaw), c[1] + 90 * math.sin(yaw)), 40, 40, h, h + 46, "light_red")
    for k in range(4):                             # guy wires to anchors well out
        a = yaw + math.pi / 4 + math.pi / 2 * k
        beam(m, (c[0] + 1900 * math.cos(a), 0, c[1] + 1900 * math.sin(a)), (c[0], 2600, c[1]), 12, "steel_dark")
    return m


def tower_h(c, f):
    """G made ominous (the user: "It's not ominous enough"): a solid near-black spire rising out of the picture, rows
    of red slits, a red-lit door, scaffolding clinging to one side, antenna spikes jutting out at angles, dishes,
    and thick black cables snaking off across the meadow towards the crater."""
    m = Mesh()
    yaw = math.atan2(f[1], f[0]) + math.pi / 2
    e = np.array([math.cos(yaw), math.sin(yaw)])          # across the picture
    n_ = np.array([-e[1], e[0]])                          # towards the camera (f)
    if n_ @ np.asarray(f) < 0:
        n_ = -n_
    box(m, c, 1500, 1400, 0, 90, "plinth_dark", yaw=yaw)
    # the spire: a tapering square trunk with fins on its corners
    for k, (h0, h1, w) in enumerate(((90, 900, 820), (900, 1900, 700), (1900, 3200, 580), (3200, 6000, 440))):
        box(m, c, w, w, h0, h1, "spire", top_mat="spire", yaw=yaw)
        for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = np.array(c) + e * sx * w * 0.52 + n_ * sz * w * 0.52
            box(m, p, 90, 90, h0, h1 + 120, "spire_fin", yaw=yaw + math.pi / 4)
    # red slits up the front, a red door
    front = np.array(c) + n_ * 412
    rng_s = np.random.default_rng(11)
    for h in range(520, 6000, 300):
        w = 820 if h < 900 else 700 if h < 1900 else 580 if h < 3200 else 440
        fr = np.array(c) + n_ * (w / 2 + 3)
        for j in (-1.4, -0.7, 0.7, 1.4):
            if rng_s.random() < 0.3:
                continue
            box(m, fr + e * j * w * 0.25, 24, 6, h, h + 170, "slit_red", yaw=yaw)
    box(m, front, 300, 30, 90, 470, "spire_fin", yaw=yaw)             # a deep frame
    box(m, front + n_ * 16, 200, 10, 90, 420, "door_red", yaw=yaw)
    # scaffolding clinging to the left side, up to 1500
    side = np.array(c) - e * 560
    cs = [side + e * 120 + n_ * 300, side - e * 160 + n_ * 300, side - e * 160 - n_ * 300, side + e * 120 - n_ * 300]
    for x, z in cs:
        beam(m, (x, 90, z), (x, 1500, z), 40, "steel_dark")
    for h0, h1 in ((90, 450), (450, 820), (820, 1180), (1180, 1500)):
        for k in range(4):
            (x0, z0), (x1, z1) = cs[k], cs[(k + 1) % 4]
            beam(m, (x0, h0, z0), (x1, h1, z1), 20, "steel_dark")
            beam(m, (x0, h1, z0), (x1, h1, z1), 26, "steel_dark")
        box(m, side - e * 20, 300, 620, h1, h1 + 14, "grate_dark", yaw=yaw)
    # antenna spikes jutting out of the trunk at angles, dishes, beacons
    for h, a, L in ((620, 0.15, 820), (780, math.pi - 0.2, 900), (980, 0.55, 700), (1150, math.pi + 0.45, 760),
                    (1320, -0.3, 600)):
        d = np.array([math.cos(yaw + a), math.sin(yaw + a)])
        p0 = np.array(c) + d * 360
        p1 = p0 + d * L
        beam(m, (p0[0], h, p0[1]), (p1[0], h + L * 0.55, p1[1]), 34, "steel_dark")
        box(m, p1, 46, 46, h + L * 0.55 - 10, h + L * 0.55 + 46, "light_red")
    for h, a, r in ((700, math.pi + 0.15, 230), (950, -0.2, 200), (1200, math.pi - 0.6, 170)):
        disc(m, (c[0] + 380 * math.cos(yaw + a), c[1] + 380 * math.sin(yaw + a)), h, r, 0.15, yaw + a, "dish_dark")
    # cables: thick black tubes snaking from the base towards the crater (a little sunk into the ground)
    rng = np.random.default_rng(7)
    to = np.array([C.CX, C.CZ]) - np.array(c)
    dist = np.linalg.norm(to)
    to /= dist
    side_ = np.array([-to[1], to[0]])
    for k, off in enumerate((-260, -90, 90, 260)):
        pts = []
        reach = dist * (0.45 + 0.12 * k % 3) if k != 1 else dist * 0.72
        for t in np.linspace(0, 1, 20):
            wob = math.sin(t * 5.0 + k * 1.7) * 140 + math.sin(t * 11 + k) * 50
            q = np.array(c) + to * (380 + t * reach) + side_ * (off * (1 - 0.5 * t) + wob)
            sink = 14 - 60 * C.smoothstep(0.85, 1.0, t)        # it dives into the ground at its end
            pts.append((q[0], sink, q[1]))
        for a, b in zip(pts, pts[1:]):
            beam(m, a, b, 34, "cable")
    return m


def blight(img, cam, c, radius=2700.0, seed=5):
    """Dead ground around the tower: the meadow (and trees) desaturated and darkened towards the base, ragged."""
    H, W = img.shape[:2]
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    d = np.hypot(g[:, 0] - c[0], g[:, 2] - c[1]).reshape(H, W)
    nz = C.fbm2(g[:, 0], g[:, 2], seed, 500.0, 4).reshape(H, W)
    k = C.smoothstep(radius * (1.1 + 0.6 * (nz - 0.5)), radius * 0.3, d) * ok.reshape(H, W)
    lum = (img @ [0.3, 0.59, 0.11])[..., None]
    dead = lum * np.array([0.50, 0.44, 0.46]) + np.array([4.0, 1, 6])
    scorch = C.smoothstep(0.55, 0.7, C.fbm2(g[:, 0], g[:, 2], seed + 3, 260.0, 3)).reshape(H, W)
    dead = dead * (1 - 0.45 * scorch * C.smoothstep(radius * 0.8, radius * 0.2, d))[..., None]
    return img * (1 - k[..., None]) + dead * k[..., None]


TOWERS_EXTRA = {"H": ("dark spire", tower_h)}


TOWERS = {"A": ("data monolith", tower_a), "B": ("stone ruin", tower_b), "C": ("steel scaffold", tower_c),
          "D": ("pagoda", tower_d), "E": ("colosseum stack", tower_e), "F": ("antenna spire", tower_f),
          "G": ("dark relay tower", tower_g), "H": ("dark spire", tower_h)}
PLACE = {"G": ((492.0, 140.0), 1.0), "H": ((492.0, 128.0), 1.0)}           # (picture spot, scale) where a tower differs from SPOT / SCALE


# ---------- materials ----------

def face_uv(P, N):
    """(u, v): along the face and up on walls, x / z on tops."""
    horiz = np.hypot(N[:, 0], N[:, 2])
    top = horiz < 0.5
    tx, tz = -N[:, 2] / np.maximum(horiz, 1e-6), N[:, 0] / np.maximum(horiz, 1e-6)
    u = np.where(top, P[:, 0], P[:, 0] * tx + P[:, 2] * tz)
    v = np.where(top, P[:, 2], -P[:, 1])
    return u, v, top


def shade(mat, P, N, rock, M):
    """Albedo (n, 3, 0..255) and emissive (n, 3) per fragment of one material."""
    n = len(P)
    u, v, top = face_uv(P, N)
    noise = C.fbm2(u, v, 4, 90.0, 3)
    E = np.zeros((n, 3))
    if mat == "circuit":
        tex = M.shape[0] / 1300.0
        tr = C.sample_wrap(M, u * tex + 300, v * tex + 70)
        A = np.array([22.0, 30, 26]) * (0.8 + 0.4 * noise[:, None]) + tr[:, None] * np.array([30.0, 70, 40])
        E = tr[:, None] * np.array([60.0, 210, 110]) * 0.42
    elif mat in ("stone", "stone_band"):
        rk = C.sample_wrap(rock, u / 260 * rock.shape[1], v / 260 * rock.shape[0] * 0.8)
        A = rk * np.array([0.72, 0.70, 0.62]) * (0.9 if mat == "stone" else 0.75)
        moss = C.smoothstep(0.55, 0.75, C.fbm2(u, v, 9, 140.0, 3)) * C.smoothstep(1400, 200, v)
        A = A * (1 - moss[:, None] * 0.7) + np.array([60.0, 82, 40]) * moss[:, None] * 0.7
        tr = C.sample_wrap(M, u * M.shape[0] / 700 + 40, v * M.shape[0] / 700 + 90)
        glow = tr * C.smoothstep(900, 100, v) * 0.6
        E = glow[:, None] * np.array([70.0, 230, 120])
    elif mat == "concrete":
        A = np.array([150.0, 148, 140]) * (0.85 + 0.3 * noise[:, None])
    elif mat == "panel":
        seam = (np.abs(((v / 160) % 1) - 0.5) > 0.47) | (np.abs(((u / 150) % 1) - 0.5) > 0.47)
        A = np.array([120.0, 124, 128]) * (0.85 + 0.3 * noise[:, None]) * np.where(seam, 0.6, 1.0)[:, None]
    elif mat in ("steel", "pipe"):
        A = np.array([105.0, 108, 112]) * (0.9 + 0.2 * noise[:, None])
        if mat == "pipe":
            A = np.array([150.0, 70, 40]) * (0.9 + 0.2 * noise[:, None])
    elif mat == "deck":
        grid = (((u / 40) % 1) < 0.12) | (((v / 40) % 1) < 0.12)
        A = np.array([130.0, 132, 130]) * np.where(grid, 0.7, 1.0)[:, None]
    elif mat == "hazard":
        st = (((u + v) / 60) % 1) < 0.5
        A = np.where(st[:, None], np.array([210.0, 170, 30]), np.array([30.0, 30, 30]))
    elif mat == "stone_light":
        A = np.array([175.0, 168, 150]) * (0.85 + 0.3 * noise[:, None])
    elif mat == "wood_red":
        post = (((u / 110) % 1) < 0.14)
        A = np.where(post[:, None], np.array([70.0, 30, 22]), np.array([150.0, 45, 35])) * (0.9 + 0.2 * noise[:, None])
        A = np.where(top[:, None], np.array([90.0, 60, 40]), A)
    elif mat == "roof":
        tiles = ((u / 26) % 1) < 0.25
        A = np.array([62.0, 66, 72]) * np.where(tiles, 0.65, 1.0)[:, None] * (0.9 + 0.2 * noise[:, None])
    elif mat == "gold":
        A = np.full((n, 3), [200.0, 160, 60])
    elif mat == "arches":
        # rows of dark arches in sandstone: an arch per 110 units around, upper 60 % of each tier
        au, av = (u / 110) % 1, (v % 300) / 300
        arch = (np.abs(au - 0.5) < 0.27) & (av > 0.18) & (av < 0.78) | \
               ((np.hypot((au - 0.5) / 0.27, (av - 0.78) / 0.14) < 1) & (av >= 0.78))
        A = np.array([190.0, 165, 120]) * (0.85 + 0.3 * noise[:, None])
        A = np.where(arch[:, None], np.array([35.0, 28, 22]), A)
    elif mat == "sandstone":
        A = np.array([200.0, 178, 130]) * (0.9 + 0.2 * noise[:, None])
    elif mat == "red":
        A = np.full((n, 3), [190.0, 40, 30])
    elif mat == "white":
        A = np.full((n, 3), [215.0, 215, 210])
    elif mat == "light_red":
        A = np.full((n, 3), [255.0, 60, 40])
        E = np.full((n, 3), [255.0, 40, 30]) * 0.9
    elif mat == "door_green":
        A = np.full((n, 3), [10.0, 20, 14])
        E = np.full((n, 3), [60.0, 220, 110]) * 0.7
    elif mat == "door_dark":
        A = np.full((n, 3), [24.0, 20, 18])
    elif mat in ("steel_dark", "dish_dark", "plinth_dark"):
        base = {"steel_dark": [26.0, 27, 30], "dish_dark": [48.0, 49, 53], "plinth_dark": [40.0, 39, 38]}[mat]
        A = np.array(base) * (0.8 + 0.4 * noise[:, None])
    elif mat == "panel_dark":
        seam = (np.abs(((v / 150) % 1) - 0.5) > 0.46) | (np.abs(((u / 140) % 1) - 0.5) > 0.46)
        A = np.array([30.0, 31, 34]) * (0.85 + 0.3 * noise[:, None]) * np.where(seam, 0.55, 1.0)[:, None]
    elif mat in ("spire", "spire_fin"):
        seam = (np.abs(((v / 210) % 1) - 0.5) > 0.47) | (np.abs(((u / 180) % 1) - 0.5) > 0.47)
        base = [22.0, 20, 26] if mat == "spire" else [14.0, 13, 17]
        A = np.array(base) * (0.8 + 0.45 * noise[:, None]) * np.where(seam, 0.5, 1.0)[:, None]
    elif mat == "cable":
        A = np.array([16.0, 15, 18]) * (0.85 + 0.3 * noise[:, None])
        pulse = C.smoothstep(0.82, 0.9, ((u + v) / 900) % 1) * C.smoothstep(1.0, 0.92, ((u + v) / 900) % 1)
        E = pulse[:, None] * np.array([200.0, 30, 30]) * 0.3
    elif mat == "grate_dark":
        grid = (((u / 30) % 1) < 0.35) | (((v / 30) % 1) < 0.35)
        A = np.array([34.0, 34, 37]) * np.where(grid, 1.0, 0.35)[:, None]
    elif mat == "deck_dark":
        grid = (((u / 45) % 1) < 0.12) | (((v / 45) % 1) < 0.12)
        A = np.array([38.0, 38, 40]) * np.where(grid, 0.6, 1.0)[:, None]
    elif mat == "hazard_dark":
        st = (((u + v) / 70) % 1) < 0.5
        A = np.where(st[:, None], np.array([110.0, 88, 22]), np.array([18.0, 18, 18]))
    elif mat == "door_red":
        A = np.full((n, 3), [10.0, 4, 4])
        glow = C.smoothstep(0, 300, v)                         # brighter low down, fading up into the dark
        E = (1 - glow)[:, None] * np.array([200.0, 25, 20]) * 0.55
    elif mat == "slit_red":
        A = np.full((n, 3), [30.0, 8, 8])
        E = np.full((n, 3), [230.0, 30, 25]) * 0.6
    else:
        A = np.full((n, 3), 128.0)
    return A, E


def render(img, scr, mesh):
    cam = C.camera(scr)
    H, W = img.shape[:2]
    Pw, tris, mats = mesh.arrays()
    px, py, pz = cam.project(Pw)
    box = (max(0, int(px.min()) - 2), max(0, int(py.min()) - 2), min(W, int(px.max()) + 3), min(H, int(py.max()) + 3))
    F = C.Frag(cam, Pw, tris, box, 3)
    L = C.sun_dir(cam)
    lit, vis, sky = K.light(F.P, F.N, Pw, tris, cam, L, nsky=24)
    rock = K.rock_texture()
    M, _, _ = Q.mosaic(4, seed=11)
    alb = np.zeros((len(F.P), 3))
    em = np.zeros((len(F.P), 3))
    fm = mats[F.t]
    for mat in set(fm):
        s = fm == mat
        a, e = shade(mat, F.P[s], F.N[s], rock, M)
        alb[s], em[s] = a, e
    col = alb * lit[:, None] + em
    reg, cov = F.resolve(np.concatenate([col, np.ones((len(col), 1)), em], 1))
    out = img.copy()
    x0, y0, x1, y1 = box
    a = reg[..., 3:4]
    # the tower's shadow and sky occlusion on the ground around it
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    c = Pw.mean(0)
    near = ok & (np.hypot(g[:, 0] - c[0], g[:, 2] - c[2]) < 2600)
    gl = np.ones(H * W)
    if near.any():
        Ng = np.tile(UPV, (int(near.sum()), 1))
        gl[near] = np.minimum(K.light(g[near], Ng, Pw, tris, cam, L, nsky=24)[0], 1.0)
    out = out * (0.35 + 0.65 * gl.reshape(H, W))[..., None]
    out[y0:y1, x0:x1] = reg[..., :3] + out[y0:y1, x0:x1] * (1 - a)
    glow = np.zeros_like(img)
    glow[y0:y1, x0:x1] = reg[..., 4:7]
    out = out + 0.35 * C.blur(glow, 2.0) + 0.2 * C.blur(glow, 6.0)
    return np.clip(out, 0, 255)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    scr, idx, pal = C.load_fcs()
    look = np.asarray(Image.open(C.ROOT / "work/out/fcs_looks/look1/day.png").convert("RGB"), np.float64)
    cam = C.camera(scr)
    f = -cam.forward[[0, 2]]
    f = f / np.linalg.norm(f)
    shots = []
    want = sys.argv[1:] or list(TOWERS)
    for key, (name, make) in TOWERS.items():
        if key not in want:
            continue
        spot, scale = PLACE.get(key, (SPOT, SCALE))
        g, _ = cam.ground(np.array([spot[0] + 0.5]), np.array([spot[1] + 0.5]))
        c = (float(g[0, 0]), float(g[0, 2]))
        m = make(c, f)
        src = blight(look, cam, c) if key == "H" else look
        for P in m.P:   # scaled about the footprint centre (heights too)
            P[:, 0] = c[0] + (P[:, 0] - c[0]) * scale
            P[:, 2] = c[1] + (P[:, 2] - c[1]) * scale
            P[:, 1] *= scale
        pic = render(src, scr, m)
        Image.fromarray(pic.astype(np.uint8)).save(OUT / f"tower_{key}.png")
        shots.append((key, name, pic))
        print(f"{key} {name}")
    if len(want) == 1 and want[0] in ("G", "H"):
        pic = shots[0][2]
        Image.fromarray(pic[:300, 260:640].astype(np.uint8)).resize((1140, 900), Image.LANCZOS).save(
            OUT / f"tower_{want[0]}_close.png")
        if want[0] == "H":   # the same at dusk (the look's dusk palette; the sun stays, a draft)
            dusk = np.asarray(Image.open(C.ROOT / "work/out/fcs_looks/look1/dusk.png").convert("RGB"), np.float64)
            spot, _ = PLACE["H"]
            g, _ = cam.ground(np.array([spot[0] + 0.5]), np.array([spot[1] + 0.5]))
            c = (float(g[0, 0]), float(g[0, 2]))
            m = tower_h(c, f)
            dark = render(blight(dusk, cam, c), scr, m) * 0.92
            Image.fromarray(np.clip(dark, 0, 255)[:300, 260:640].astype(np.uint8)).resize(
                (1140, 900), Image.LANCZOS).save(OUT / "tower_H_dusk_close.png")
            Image.fromarray(np.clip(dark, 0, 255).astype(np.uint8)).save(OUT / "tower_H_dusk.png")
        print(f"-> {OUT}")
        return
    # one sheet: each draft's top right, 2x, labelled
    tw, th = 520, 400
    sheet = Image.new("RGB", (3 * (tw + 6), 2 * (th + 6)), (20, 20, 20))
    for k, (key, name, pic) in enumerate(shots):
        im = Image.fromarray(pic[:200, 380:640].astype(np.uint8)).resize((tw, th), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 170, 16), fill=(0, 0, 0))
        d.text((4, 3), f"{key}  {name}", fill=(255, 230, 120))
        sheet.paste(im, ((k % 3) * (tw + 6), (k // 3) * (th + 6)))
    sheet.save(OUT / "sheet.png")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
