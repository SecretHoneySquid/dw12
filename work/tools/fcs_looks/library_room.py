# The library's own room (screen 244, from screen 64 YAKA24's shape, shelves, back door and camera): a librarian's desk with Gabumon at it, a round rug, and a few props of our own (reading table, ladder, globe, plants, a framed chart, lamp light, a green wall tint), rendered through the room's camera, fitted to its palette, with its collision -> a dw1_map folder the G9 build reads ("map"), plus preview sheets.
#   python -P -E work/tools/fcs_looks/library_room.py [A|B] [--preview] [--out work/out/library_room/LIBRARY]
# Reads screen 64 decoded by dw1_map.py (into work/out/library_room/s64, made from the retail disc when missing). The
# picture: the room's palette-0 colours, the props drawn in (C.Frag, crater.light as the meadow's buildings, a light
# from above the camera), their contact shadows, warm glow pools, the wallpaper tinted green; fitted to one 256-colour
# palette (fit.py with the one palette three times). Overlays: screen 64's map objects that our props cover (the floor
# hatch, the chair by the door, the hidden one) are dropped; the door frame's and the front book piles' stay, redrawn
# from the new picture (match_objects: they copy the background, so they must carry the green wall). Collision: the props' footprints
# and every cell whose centre a prop hides are blocked (layout A, the one used: Gabumon stands at the counter's open
# right end, facing the camera, so nothing lies between him and the Tamer and the game never draws him over the desk;
# layout B keeps a one-cell talk slot through the desk, since the game talks on touching an NPC after the wall test); the
# shelves' press-X cells (0x51, LIBRARY.dws: the shelf menu) move from the middle of the floor to the two rows of
# cells along the left and right shelves (the row against them alone could not be stood on). Gabumon's record (record
# 0, talk 5): the registry's "npcs" (a copy of room 209's, follow mode 2: he turns to watch the Tamer) at
# GABUMON[variant]. Game art: work/out only.
import json
import math
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
import common as C  # noqa: E402
import crater as K  # noqa: E402
import fit as FIT  # noqa: E402
import library_drafts as LD  # noqa: E402
import tower_drafts as TD  # noqa: E402
from tim import Tim  # noqa: E402

D = C.D
ROOT = C.ROOT
SRC = ROOT / "work/out/library_room/s64"
OUT = ROOT / "work/out/library_room"
BLOCKED, SHELF = 0x80, 0x51
# Gabumon (world x, z, rotation) behind the desk; the talk slot: the cell column in front of him through the desk
GABUMON = {"A": (-320, 255, 3072), "B": (-150, -345, 2048)}   # A: at the counter's open (right) end, facing the camera
# the talk slot (x0, z0, x1, z1): desk cells left walkable between Gabumon and the side the Tamer talks from
SLOT = {"A": None, "B": (-210, -345, -90, -15)}                 # A: nothing between him and the Tamer
# arrival 0 (from the meadow's door): right in front of the back door, facing into the room (3072: +x, towards the
# camera), off the door's press-X cells (the user, 2026-11-15: "spawn in the library facing like we came from the
# outside, and just by the door"; was screen 64's (-600, 500), facing -z)
ARRIVAL = (-950, 550, 3072)


def ensure_src():
    if not (SRC / "screen.json").exists():
        SRC.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([sys.executable, "-I", str(ROOT / "work/tools/dw1_map.py"), "decode", "64", str(SRC)], check=True)
    return D.read_dir(SRC)


# ---------- meshes (world units; x towards the camera, z from the left wall (-1400) to the right (1100)) ----------

def sphere(m, c, r, h, mat, n=14):
    """A UV sphere of radius r centred at (c[0], h, c[1])."""
    verts, tris = [], []
    for i in range(n + 1):
        th = math.pi * i / n
        for j in range(n):
            ph = 2 * math.pi * j / n
            verts.append([c[0] + r * math.sin(th) * math.cos(ph), -(h + r * math.cos(th)), c[1] + r * math.sin(th) * math.sin(ph)])
    for i in range(n):
        for j in range(n):
            a, b = i * n + j, i * n + (j + 1) % n
            tris += [[a, b, a + n], [b, b + n, a + n]]
    m.add(np.array(verts), tris, mat)


def quad_x(m, x, z0, z1, h0, h1, mat):
    """A vertical rectangle on the plane x = const (the back wall), facing +x."""
    m.add(np.array([[x, -h0, z0], [x, -h0, z1], [x, -h1, z1], [x, -h1, z0]]), [[0, 1, 2], [0, 2, 3]], mat)


def desk(m, c, along_z, length, depth, height, books_at, lamp_at, ledger_at, bell_at):
    """A solid counter: a dark front panel, a top that overhangs, end panels; on it a lamp (brass stem, amber shade),
    a stack of books, an open ledger and a small bell. along_z: the counter runs along z (faces +x), else along x."""
    w, d = (depth, length) if along_z else (length, depth)
    TD.box(m, c, w, d, 0, height - 22, "wood_dark")
    TD.box(m, c, w + 30, d + 30, height - 22, height, "wood", top_mat="wood")
    TD.box(m, c, w + 10, d + 10, 0, 18, "wood_dark")
    def at(t):   # a point along the counter's length (t from -0.5 to 0.5), on its top
        return (c[0], c[1] + t * length) if along_z else (c[0] + t * length, c[1])
    p = at(lamp_at)
    TD.cyl(m, p, 40, 34, height, height + 14, 10, "brass")
    TD.cyl(m, p, 8, 8, height + 14, height + 170, 8, "brass")
    TD.cyl(m, p, 70, 30, height + 150, height + 215, 12, "lampshade")
    p = at(books_at)
    for k, (dw, dd, hh) in enumerate(((150, 110, 26), (140, 100, 24), (155, 105, 30), (120, 95, 22))):
        TD.box(m, (p[0] + (k % 2) * 6, p[1] - (k % 2) * 5), dw, dd, height + sum(x[2] for x in ((150, 110, 26), (140, 100, 24), (155, 105, 30), (120, 95, 22))[:k]),
               height + sum(x[2] for x in ((150, 110, 26), (140, 100, 24), (155, 105, 30), (120, 95, 22))[:k + 1]), f"book:{k}", yaw=0.15 * k)
    p = at(ledger_at)
    TD.box(m, p, 110, 170, height, height + 8, "paper", top_mat="ledger")
    p = at(bell_at)
    TD.cyl(m, p, 26, 4, height, height + 34, 10, "brass")


def rug(m, c, r):
    TD.cyl(m, c, r, r, 0, 3, 48, "rug", cap=True)


def table(m, c, w, d, height, chairs, book=True, candles=2):
    TD.box(m, c, w, d, height - 16, height, "wood", top_mat="wood")
    for sx in (-1, 1):
        for sz in (-1, 1):
            TD.box(m, (c[0] + sx * (w / 2 - 20), c[1] + sz * (d / 2 - 20)), 22, 22, 0, height - 16, "wood_dark")
    for cx, cz, face in chairs:   # a chair: seat, four legs, a back away from the table
        TD.box(m, (cx, cz), 110, 110, 105, 120, "wood")
        for sx in (-1, 1):
            for sz in (-1, 1):
                TD.box(m, (cx + sx * 45, cz + sz * 45), 14, 14, 0, 105, "wood_dark")
        bx, bz = cx - face[0] * 50, cz - face[1] * 50
        TD.box(m, (bx, bz), 110 if face[0] == 0 else 14, 14 if face[0] == 0 else 110, 120, 260, "wood_dark")
    if book:
        TD.box(m, (c[0] + 10, c[1] - 40), 90, 70, height, height + 6, "paper", top_mat="ledger")
        TD.box(m, (c[0] + 10, c[1] + 32), 90, 70, height, height + 6, "paper", top_mat="ledger")
    for k in range(candles):
        p = (c[0] - 40 + 80 * k, c[1] + (d / 2 - 50) * (1 if k else -1))
        TD.cyl(m, p, 16, 16, height, height + 60, 8, "paper")
        TD.cyl(m, p, 8, 0, height + 60, height + 84, 6, "flame", cap=False)


def ladder(m, base, top, w, mat="wood"):
    """A rolling ladder: two rails from base (x, h, z) to top, rungs every 120."""
    b, t = np.array(base, np.float64), np.array(top, np.float64)
    side = np.array([1.0, 0, 0]) * w / 2
    for s in (-1, 1):
        TD.beam(m, b + s * side, t + s * side, 22, mat)
    n = int(np.linalg.norm(t - b) / 120)
    for k in range(1, n):
        p = b + (t - b) * k / n
        TD.beam(m, p - side, p + side, 14, mat)


def globe(m, c):
    TD.cyl(m, c, 70, 50, 0, 30, 10, "wood_dark")
    TD.cyl(m, c, 10, 10, 30, 230, 6, "brass")
    sphere(m, c, 95, 320, "globe")
    TD.beam(m, (c[0], 230, c[1] - 105), (c[0], 410, c[1] + 105), 8, "brass")


def plant(m, c, s=1.0):
    TD.cyl(m, c, 70 * s, 55 * s, 0, 120 * s, 12, "pot")
    rng = np.random.default_rng(int(abs(c[0] * 7 + c[1])) % 1000)
    for k in range(9):   # leaves: thin tilted boxes fanning out
        a = 2 * math.pi * k / 9 + rng.random() * 0.4
        L, h = (150 + 70 * rng.random()) * s, (260 + 120 * rng.random()) * s
        p0 = (c[0], 110 * s, c[1])
        p1 = (c[0] + math.cos(a) * L, h, c[1] + math.sin(a) * L)
        TD.beam(m, p0, p1, 60 * s, "leaf")


def chart(m, x, zc, h0, w, h):
    """A framed digivolution chart on the back wall (facing +x): boxes in rows joined by lines (abstract)."""
    quad_x(m, x, zc - w / 2 - 26, zc + w / 2 + 26, h0 - 26, h0 + h + 26, "frame")
    quad_x(m, x + 4, zc - w / 2, zc + w / 2, h0, h0 + h, "chartpaper")
    rows = [[0.5], [0.25, 0.75], [0.15, 0.5, 0.85], [0.1, 0.35, 0.65, 0.9]]
    pts = []
    for r, xs in enumerate(rows):
        hh = h0 + h * (0.85 - r * 0.23)
        for t in xs:
            z = zc - w / 2 + t * w
            quad_x(m, x + 8, z - 26, z + 26, hh - 18, hh + 18, f"chartbox:{r}")
            pts.append((r, z, hh))
    for (r0, z0, h0_), (r1, z1, h1_) in [(a, b) for a in pts for b in pts if b[0] == a[0] + 1 and abs(b[1] - a[1]) < w * 0.3]:
        m.add(np.array([[x + 6, -(h0_ - 18), z0 - 3], [x + 6, -(h0_ - 18), z0 + 3], [x + 6, -(h1_ + 18), z1 + 3],
                        [x + 6, -(h1_ + 18), z1 - 3]]), [[0, 1, 2], [0, 2, 3]], "ink")


def layout(v):
    """(meshes, glow lamps [(x, h, z, radius, strength)], footprints [(x0, z0, x1, z1)], rug (x, z, r))."""
    m = TD.Mesh()
    lamps, foot = [], []
    if v == "A":
        rc = (-260.0, -250.0)
        rug(m, rc, 640)
        desk(m, (-280.0, -250.0), True, 720, 130, 190, books_at=0.36, lamp_at=-0.38, ledger_at=-0.12, bell_at=0.14)
        lamps += [(-280, 190 + 180, -250 - 0.38 * 720, 520, 1.0)]
        foot += [(-345, -610, -215, 110)]
        table(m, (780.0, -880.0), 360, 240, 170, chairs=[(780, -1080, (0, 1)), (780, -680, (0, -1))])
        lamps += [(740, 230, -960, 380, 0.6), (820, 230, -800, 380, 0.6)]
        foot += [(600, -1150, 960, -610)]
        ladder(m, (-300, 0, -1150), (-300, 1500, -1360), 160)
        foot += [(-380, -1250, -220, -1150)]
        globe(m, (1000.0, 650.0))
        foot += [(900, 550, 1100, 750)]
        plant(m, (-1060.0, -1230.0), 1.0)
        plant(m, (1220.0, 930.0), 0.9)
        foot += [(-1150, -1350, -950, -1110), (1120, 830, 1320, 1050)]
        chart(m, -1240.0, -760.0, 1250, 520, 380)
    else:   # the desk in the middle along the camera's axis: Gabumon on its left side facing the door side (+z),
        # side by side with it in the picture (no prop drawn over him), the Tamer talks from its right side
        rc = (-150.0, -200.0)
        rug(m, rc, 640)
        desk(m, (-150.0, -200.0), False, 720, 120, 190, books_at=-0.36, lamp_at=0.36, ledger_at=-0.08, bell_at=0.14)
        lamps += [(-150 + 0.36 * 720, 370, -200, 520, 1.0)]
        foot += [(-510, -260, 210, -140)]
        table(m, (780.0, -880.0), 360, 240, 170, chairs=[(780, -1080, (0, 1)), (780, -680, (0, -1))])
        lamps += [(740, 230, -960, 380, 0.6), (820, 230, -800, 380, 0.6)]
        foot += [(600, -1150, 960, -610)]
        ladder(m, (300, 0, 900), (300, 1500, 1080), 160)
        foot += [(220, 850, 380, 1000)]
        globe(m, (1000.0, 600.0))
        foot += [(900, 500, 1100, 700)]
        plant(m, (-1060.0, -1230.0), 1.0)
        plant(m, (1220.0, 930.0), 0.9)
        foot += [(-1150, -1350, -950, -1110), (1120, 830, 1320, 1050)]
        chart(m, -1240.0, -760.0, 1250, 520, 380)
    return m, lamps, foot, rc


# ---------- materials ----------

BOOKS = np.array([[120, 30, 30], [40, 70, 110], [50, 95, 50], [130, 100, 40], [90, 50, 100], [30, 30, 30]], np.float64)
CHART = np.array([[200, 170, 60], [190, 110, 60], [90, 140, 70], [80, 110, 170]], np.float64)


def shade(mat, P, N, sw, rock, rug_c):
    n = len(P)
    u, v, top = TD.face_uv(P, N)
    noise = C.fbm2(u, v, 4, 60.0, 3)
    E = np.zeros((n, 3))
    if mat in ("wood", "wood_dark"):
        grain = 0.85 + 0.15 * np.sin((u + 0.3 * v) / 9 + 4 * noise)
        A = np.array([128.0, 82, 46] if mat == "wood" else [78.0, 46, 26]) * grain[:, None]
    elif mat == "brass":
        A = np.array([190.0, 150, 70]) * (0.8 + 0.3 * noise[:, None])
    elif mat == "lampshade":
        A = np.array([210.0, 160, 70])
        A = np.tile(A, (n, 1))
        E = A * 0.75
    elif mat == "flame":
        A = np.tile([255.0, 210, 120], (n, 1))
        E = A * 0.95
    elif mat == "paper":
        A = np.tile([214.0, 200, 168], (n, 1)) * (0.92 + 0.08 * noise[:, None])
    elif mat == "ledger":   # an open book seen from above: cream pages with faint lines and a dark spine
        lines = ((v / 9) % 1) < 0.25
        A = np.array([222.0, 208, 176]) * np.where(lines, 0.8, 1.0)[:, None]
    elif mat.startswith("book:"):
        A = BOOKS[int(mat.split(":")[1]) % len(BOOKS)] * (0.85 + 0.25 * noise[:, None])
    elif mat == "rug":   # deep red, a gold border, an inner ring, a soft pattern
        r = np.hypot(P[:, 0] - rug_c[0], P[:, 2] - rug_c[1])
        R = 640.0
        A = np.array([120.0, 24, 28]) * (0.85 + 0.25 * C.fbm2(P[:, 0], P[:, 2], 9, 90.0, 3))[:, None]
        border = (r > R - 70) | ((r > R * 0.55) & (r < R * 0.55 + 26))
        A[border] = np.array([200.0, 160, 70]) * (0.85 + 0.2 * noise[border, None])
        dots = (np.abs(((np.arctan2(P[:, 2] - rug_c[1], P[:, 0] - rug_c[0]) / (2 * np.pi) * 24) % 1) - 0.5) < 0.12) \
            & (r > R * 0.72) & (r < R * 0.82)
        A[dots] = np.array([180.0, 140, 60])
    elif mat == "globe":
        A = np.where((C.fbm2(P[:, 0] * 1.0, P[:, 1] + P[:, 2], 21, 70.0, 3) > 0.52)[:, None],
                     np.array([90.0, 130, 60]), np.array([50.0, 90, 150]))
    elif mat == "pot":
        A = np.array([150.0, 80, 50]) * (0.85 + 0.2 * noise[:, None])
    elif mat == "leaf":
        A = np.array([50.0, 110, 45]) * (0.75 + 0.45 * noise[:, None])
    elif mat == "frame":
        A = np.tile([70.0, 44, 24], (n, 1))
    elif mat == "chartpaper":
        A = np.tile([214.0, 204, 178], (n, 1)) * (0.94 + 0.06 * noise[:, None])
    elif mat.startswith("chartbox:"):
        A = np.tile(CHART[int(mat.split(":")[1]) % len(CHART)], (n, 1))
    elif mat == "ink":
        A = np.tile([50.0, 40, 35], (n, 1))
    else:
        return LD.shade(mat, P, N, sw, rock)
    return A, E


# ---------- the picture ----------

def render(screen, base_rgb, v):
    cam = C.camera(screen)
    H, W = base_rgb.shape[:2]
    m, lamps, foot, rc = layout(v)
    Pw, tris, mats = m.arrays()
    px, py, _ = cam.project(Pw)
    box = (max(0, int(px.min()) - 2), max(0, int(py.min()) - 2), min(W, int(px.max()) + 3), min(H, int(py.max()) + 3))
    F = C.Frag(cam, Pw, tris, box, 3)
    L = cam.direction(25.0, 65.0)            # light from above the camera's side (the room's lamps)
    lit, _, _ = K.light(F.P, F.N, Pw, tris, cam, L, nsky=16)
    lit = 0.35 + 0.65 * lit
    sw, rock = LD.swatches(), K.rock_texture()
    alb, em = np.zeros((len(F.P), 3)), np.zeros((len(F.P), 3))
    fm = mats[F.t]
    for mat in set(fm):
        s = fm == mat
        alb[s], em[s] = shade(mat, F.P[s], F.N[s], sw, rock, rc)
    col = alb * lit[:, None] * 0.95 + em
    standing = (fm != "rug").astype(np.float64)[:, None]   # what stands up (the rug lies flat: walkable)
    reg, _ = F.resolve(np.concatenate([col, np.ones((len(col), 1)), em, standing], 1))
    # contact shadows on the floor (the props' occlusion of light from above), only on the walkable floor's region
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    on = ok & (g[:, 0] > -1250) & (g[:, 0] < 1450) & (g[:, 2] > -1450) & (g[:, 2] < 1150)
    gl = np.ones(H * W)
    gl[on] = np.minimum(K.light(g[on], np.tile([0.0, -1.0, 0.0], (int(on.sum()), 1)), Pw, tris, cam,
                                np.array([0.0, -1.0, 0.0]), nsky=12)[0], 1.0)
    gl = gl.reshape(H, W)
    out = base_rgb * (0.55 + 0.45 * gl)[..., None]
    x0, y0, x1, y1 = box
    a = reg[..., 3:4]
    out[y0:y1, x0:x1] = reg[..., :3] + out[y0:y1, x0:x1] * (1 - a)
    cover = np.zeros((H, W))
    cover[y0:y1, x0:x1] = a[..., 0]
    upright = np.zeros((H, W))
    upright[y0:y1, x0:x1] = reg[..., 7]
    glow = np.zeros_like(base_rgb)
    glow[y0:y1, x0:x1] = reg[..., 4:7]
    out = out + 0.3 * C.blur(glow, 2.0) + 0.15 * C.blur(glow, 6.0)
    # warm light pools on the floor and the props round each lamp
    for (lx, lh, lz, rad, k) in lamps:
        d = np.full(H * W, 1e9)
        d[ok] = np.hypot(g[ok, 0] - lx, g[ok, 2] - lz)
        pool = np.clip(1 - d / rad, 0, 1).reshape(H, W) ** 2 * k
        out = out + pool[..., None] * np.array([46.0, 30, 10])
    return np.clip(out, 0, 255), cover, foot, upright


def tint_walls(rgb, idx, pal0, H, W):
    """The mansion's beige wallpaper turned a library green: low-saturation pixels high on the walls (above the
    shelves), and on the back door's wall, which has no shelves, every wallpaper-coloured texel down to the chairs
    (judged on a lightly blurred copy, so the pattern's dark diamonds count too); the door frame, the doorway, the
    chairs and the wall lamp keep their colours."""
    yy, xx = np.mgrid[0:H, 0:W]
    hs = (rgb.max(-1) - rgb.min(-1)) / np.maximum(rgb.max(-1), 1)
    strict = ndi.binary_opening((hs < 0.38) & (rgb.mean(-1) > 40) & (yy < 175), iterations=1)
    sm = ndi.gaussian_filter(rgb, (1.6, 1.6, 0))
    sat = (sm.max(-1) - sm.min(-1)) / np.maximum(sm.max(-1), 1)
    r, g, b = sm[..., 0], sm[..., 1], sm[..., 2]
    hue = np.degrees(np.arctan2(np.sqrt(3) * (g - b), 2 * r - g - b)) % 360
    paper = (sat > 0.18) & (sat < 0.5) & (hue > 22) & (hue < 55)
    # the back door's wall: down to the chairs (not the frame, the doorway or the chairs' seats)
    door = (xx > 380) & (xx < 512) & (yy < 240) & ~((xx > 396) & (xx < 482) & (yy > 146)) & ~((xx < 400) & (yy > 197))
    door &= ~((xx > 480) & (yy > 212)) & ~((yy > 186) & ((hs < 0.2) | (hs > 0.5) | (rgb.mean(-1) < 40)))
    relaxed = ndi.binary_closing(ndi.binary_opening(paper & (sm.mean(-1) > 45) & door, iterations=1), iterations=1)
    # the walls above the shelves: large wallpaper-coloured areas
    high = ndi.binary_opening(paper & (sm.mean(-1) > 32) & (yy < 175), iterations=2)
    lab, n = ndi.label(high)
    high = np.isin(lab, 1 + np.flatnonzero(ndi.sum(high, lab, range(1, n + 1)) > 1500))
    high = ndi.binary_closing(high, iterations=1)
    # not the wood: the three pillars, the shelves below their tops (lines read off screen 64), the lamp
    wood = ((xx > 357) & (xx < 378)) | ((xx > 171) & (xx < 184) & (yy < 136)) | ((xx > 506) & (xx < 521) & (yy < 110))
    shelves = ((xx > 190) & (xx < 372) & (yy > 121)) | ((xx > 505) & (yy > 101 + (xx - 510) * 0.485)) | \
        ((xx < 197) & (yy > 128 + (195 - xx)))
    lamp = ndi.binary_dilation(rgb.mean(-1) > 150, iterations=2) & (yy > 100) & (yy < 160) & (xx > 420) & (xx < 466)
    wall = ((strict | high) & (yy < 175) & ~shelves | relaxed & door) & ~wood & ~lamp
    k = ndi.gaussian_filter(wall.astype(np.float64), 1.0)[..., None]
    green = rgb * np.array([0.62, 0.92, 0.70]) + np.array([0.0, 6.0, 2.0])
    return rgb * (1 - k) + green * k


def cells(cover, foot, coll, v):
    """New collision: props' footprints and the cells a prop hides blocked (on walkable cells), the talk slot open,
    the shelves' press-X along the walls; the old floor press-X (the book trap) gone."""
    coll = bytearray(coll)
    for i, c in enumerate(coll):
        if c == SHELF:
            coll[i] = 0
    walk = [i for i, c in enumerate(coll) if c == 0]
    cam_hide = []
    for i in walk:
        tx, tz = i % D.GRID, i // D.GRID
        x, _, z = D.cell_centre(tx, tz)
        inside = any(x0 <= x <= x1 and z0 <= z <= z1 for x0, z0, x1, z1 in foot)
        p = CAM[0].project(np.array([[x, 0.0, z]]))
        px, py = int(p[0][0]), int(p[1][0])
        hid = 0 <= px < cover.shape[1] and 0 <= py < cover.shape[0] and cover[py, px] > 0.5
        if inside or hid:
            cam_hide.append(i)
    gx, gz, _ = GABUMON[v]
    slot = set()
    if SLOT[v]:
        sx0, sz0, sx1, sz1 = SLOT[v]
        slot = {i for i in range(D.GRID * D.GRID)
                if sx0 <= D.cell_centre(i % D.GRID, i // D.GRID)[0] <= sx1
                and sz0 <= D.cell_centre(i % D.GRID, i // D.GRID)[2] <= sz1}
    gcell = D.cell_at(gx, gz)
    for i in cam_hide:
        if i not in slot:
            coll[i] = BLOCKED
    coll[gcell[1] * D.GRID + gcell[0]] = BLOCKED            # nobody walks onto his spot
    # the back door's press-X (0x52): only the two columns against the door (x < -1000; the Tamer can stand in the
    # inner one); the third, retail's, is floor now: the arrival stands there (ARRIVAL, 2026-11-15)
    for i, c in enumerate(coll):
        if c == 0x52 and D.cell_centre(i % D.GRID, i // D.GRID)[0] > -1000:
            coll[i] = 0
    # shelves' press-X: the game reads the value under the Tamer's centre (getTileTrigger) and keeps his centre a
    # radius (100 or more) from blocked cells (checkMapCollisionX / Z), so the row right against the shelves can never
    # be stood on: the walkable cells of the two rows along the left wall's shelves (z -1400 .. -1200) and the right
    # wall's (z 900 .. 1100, x > -300); the back-left shelves have no walkable floor in front of them
    for i, c in enumerate(coll):
        if c != 0:
            continue
        x, _, z = D.cell_centre(i % D.GRID, i // D.GRID)
        if z < -1200 or (z > 900 and x > -300):
            coll[i] = SHELF
    return bytes(coll)


CAM = [None]


def match_objects(screen, images, pic, words, keep):
    """The kept map objects redrawn from the new picture. Each is a copy of the background round something the
    characters walk behind (the back door's frame, the front book piles), drawn over them when they stand deeper; its
    0x8000 texels (black with the semi-transparency bit: the doorway, the space round the piles) let what is behind
    show and stay. Its other texels take the new picture's colours at the same place (the green wall, the props), through
    its CLUT rebuilt from those colours, so it matches the background again (gpu_hd.c then draws the HD tile under it)."""
    images = dict(images)
    H, W = pic.shape
    pal = np.array(words, np.int64) & 0x7FFF
    pal[pal == 0] = 0x0421                      # 0x0000 would be see-through
    by_tim = {}
    for it in keep:
        sp = screen["objects"]["sprites"][it["frames"][0]]
        for name in screen["images"]:
            t, _ = Tim.parse(images[name])
            x0 = (t.image_rect[0] - 384) * 2    # the map images' texels start at VRAM x 384
            if t.pmode == 1 and x0 <= sp["tex_x"] < x0 + t.width_px:
                break
        else:
            sys.exit(f"map object at {it['x']}, {it['y']}: no 8-bit image holds texel x {sp['tex_x']}")
        by_tim.setdefault(name, []).append((it, sp, x0))
    for name, items in by_tim.items():
        t, _ = Tim.parse(images[name])
        n = t.clut_rect[2]
        clut = np.array(struct.unpack(f"<{n}H", t.clut[:n * 2]), np.int64)
        tex = np.frombuffer(t.image, np.uint8).reshape(t.height, t.width_px).copy()
        want = []
        for it, sp, x0 in items:
            u, v, w, h = sp["tex_x"] - x0, sp["tex_y"], sp["width"], sp["height"]
            old = clut[tex[v:v + h, u:u + w]]
            ys, xs = np.mgrid[it["y"]:it["y"] + h, it["x"]:it["x"] + w]
            inside = (ys >= 0) & (ys < H) & (xs >= 0) & (xs < W)
            new = np.where(inside, pal[pic[np.clip(ys, 0, H - 1), np.clip(xs, 0, W - 1)]], old & 0x7FFF)
            want.append((u, v, w, h, np.where(old == 0x8000, -1, new)))
        used = np.unique(np.concatenate([nw[nw >= 0] for *_, nw in want]))
        if len(used) > n - 1:
            sys.exit(f"{name}: the kept objects need {len(used)} colours, the CLUT holds {n - 1}")
        for u, v, w, h, nw in want:
            tex[v:v + h, u:u + w] = np.where(nw < 0, 0, np.searchsorted(used, nw) + 1)
        t.clut = struct.pack(f"<{n}H", 0x8000, *[int(c) for c in used], *([0x8000] * (n - 1 - len(used)))) \
            + t.clut[n * 2:]
        t.image = tex.astype(np.uint8).tobytes()
        images[name] = t.build()
        print(f"{name}: {len(items)} kept objects redrawn from the new picture, {len(used)} colours")
    return images


def build(v, out, preview=False):
    screen, images, (W, H, bg), coll = ensure_src()
    screen = json.loads(json.dumps(screen))
    idx = np.frombuffer(bg, np.uint8).reshape(H, W)
    pal0 = np.array([D.ps1_rgb(w) for w in screen["tfs"]["palettes"][0]], np.float64)
    base = pal0[idx]
    CAM[0] = C.camera(screen)
    rgb, cover, foot, upright = render(screen, tint_walls(base, idx, pal0, H, W), v)
    new_coll = cells(upright, foot, coll, v)
    # palette fit (one palette: fit.py works in day / dusk / night, so the one palette three times)
    changed = np.clip(np.abs(rgb - base).max(-1) / 12.0, 0, 1)
    pals = np.stack([pal0, pal0, pal0])
    T = FIT.targets(rgb, np.zeros_like(rgb), changed, idx, pals)
    # fit.py keeps slot 0 see-through (0x0000); screen 64's slot 0 is a colour (0x0C84, a dark brown in the chairs'
    # backs), so no pixel stays see-through here (they would show black, and in HD the overlays over them count as art)
    see = (idx == 0) & (changed < 0.01) & (screen["tfs"]["palettes"][0][0] == 0)
    pic, words, rep, got = FIT.fit(T, idx, changed, see, dither=6.0)
    screen["tfs"]["palettes"] = [words[0]]
    # map objects our props now cover: dropped (their pieces would draw the old room over the new props)
    inst = screen["objects"]["instances"]
    keep = []
    for k, it in enumerate(inst):
        sp = screen["objects"]["sprites"][it["frames"][0]]
        r = cover[max(0, it["y"]):it["y"] + sp["height"], max(0, it["x"]):it["x"] + sp["width"]]
        if it["flag"] == 1 or (r.size and r.mean() > 0.02) or k == 3:
            continue
        keep.append(it)
    screen["objects"]["instances"] = keep
    images = match_objects(screen, images, pic.astype(np.int64), words[0], keep)
    ax, az, arot = ARRIVAL
    screen["entities"]["exits"][0].update(target_screen=239, target_exit=4, spawn_x=ax, spawn_y=0, spawn_z=az,
                                          rotation=arot)
    screen["entry"].update(npcs=True)
    out.mkdir(parents=True, exist_ok=True)
    D.write_dir(out, screen, images, (W, H, pic.astype(np.uint8).tobytes()), new_coll)
    gx, gz, grot = GABUMON[v]
    info = {"note": f"the library room, layout {v}: made by work/tools/fcs_looks/library_room.py", "gabumon": [gx, gz, grot],
            "fit": rep, "objects_kept": len(keep)}
    (out / "room.json").write_text(json.dumps(info) + "\n", encoding="utf-8")
    Image.fromarray(got[0].astype(np.uint8)).save(out / "day.png")
    print(f"layout {v} -> {out}: {rep['used']} colours, mean error {rep['err_mean'][0]:.2f}, objects kept {len(keep)} "
          f"of {len(inst)}, blocked {sum(1 for c in new_coll if c == BLOCKED)}, shelf cells "
          f"{sum(1 for c in new_coll if c == SHELF)}")
    if preview:
        return preview_sheet(out, got[0], new_coll, screen, v)


def preview_sheet(out, pic, coll, screen, v):
    """The room at 2x with the collision tinted and the Tamer / Gabumon scale outlines at the talk spot."""
    cam = C.camera(screen)
    H, W = pic.shape[:2]
    im = Image.fromarray(pic.astype(np.uint8)).convert("RGBA")
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    proj = D.camera(screen["setup"])
    for i, c in enumerate(coll):
        if c == BLOCKED:
            fill = (220, 40, 40, 50)
        elif c == SHELF:
            fill = (40, 220, 90, 90)
        elif c in (0x52,):
            fill = (240, 210, 0, 110)
        else:
            continue
        poly = [proj(q) for q in D.cell_corners(i % D.GRID, i // D.GRID)]
        if all(pt is not None for pt in poly):
            poly = [tuple(float(t) for t in pt) for pt in poly]
        if all(pt is not None for pt in poly) and all(math.isfinite(t) and abs(t) < 1e5 for pt in poly for t in pt):
            d.polygon(poly, fill=fill)
    im = Image.alpha_composite(im, over).convert("RGB")
    d = ImageDraw.Draw(im)
    gx, gz, grot = GABUMON[v]
    fx, fz = -math.sin(grot / 4096 * 2 * math.pi), -math.cos(grot / 4096 * 2 * math.pi)
    for (x, z, h, r, col, lab) in ((gx, gz, 260, 130, (255, 220, 0), "Gabumon 260"),
                                   (gx + fx * 230, gz + fz * 230, 300, 100, (255, 255, 255), "Tamer 300 (talking)")):
        pts = cam.project(np.array([[x, 0.0, z - r], [x, 0.0, z + r], [x, -h, z - r], [x, -h, z + r]]))
        xs, ys = pts[0], pts[1]
        d.polygon([(xs[0], ys[0]), (xs[1], ys[1]), (xs[3], ys[3]), (xs[2], ys[2])], outline=col)
        d.text((xs[2], ys[2] - 11), lab, fill=col)
    big = im.resize((W * 2, H * 2), Image.NEAREST)
    big.save(out / "preview_2x.png")
    return big


def main():
    a = sys.argv[1:]
    vs = [x for x in a if x in ("A", "B")] or ["A"]
    if "--preview" in a:
        sheets = []
        for v in vs:
            sheets.append((v, build(v, OUT / f"layout_{v}", preview=True)))
        dest = ROOT / "work/out/library_20261112/room"
        dest.mkdir(parents=True, exist_ok=True)
        w, h = sheets[0][1].size
        sh = Image.new("RGB", (w, len(sheets) * (h + 24)), (20, 20, 20))
        dr = ImageDraw.Draw(sh)
        for k, (v, im) in enumerate(sheets):
            dr.text((8, k * (h + 24) + 6), f"layout {v} (2x; red blocked, green shelves press X, yellow the back door; "
                                           "outlines: Gabumon and the Tamer at the talk spot)", fill=(255, 230, 0))
            sh.paste(im, (0, k * (h + 24) + 24))
        sh.save(dest / "layouts_2x.png")
        print("sheet ->", dest / "layouts_2x.png")
        return
    out = Path(a[a.index("--out") + 1]) if "--out" in a else OUT / "LIBRARY"
    build(vs[0], out)


if __name__ == "__main__":
    main()
