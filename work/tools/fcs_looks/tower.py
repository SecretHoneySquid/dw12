# The Battle Tower in File City South (the user's pick, draft H of tower_drafts.py, 2026-10-19: "remove the wires, make
# the lights green and then purple once the rift is purple"): a near-black spire in the meadow's top-right corner,
# stepping in as it rises out of the picture, steel scaffolding on its left, antenna spikes with beacons and dishes,
# columns of slit windows and a lit doorway; the meadow around it drained of colour. Rendered through the look's camera
# and sun into each crater look (make.py), lights green, purple in the purple-rift look.
# add(st, colour) -> the stage with the tower drawn in, and the tower's cells: blocked (its footprint, and every cell
# whose ground it hides: a character there would be drawn over it), the door (step-on 53: FCS01.dws warps to the tower)
# and arrival 2 (where you come back out, facing down the screen).
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import common as C  # noqa: E402
import crater as K  # noqa: E402
import circuit as Q  # noqa: E402
import foliage as FO  # noqa: E402
import tower_drafts as TD  # noqa: E402

SPOT = (470.1, 128.0)          # the footprint centre: a picture point of the zoomed look (draft H stood at 492:
                               # moved left 21.9 px with the second widening, so its right edge stays)
LIGHTS = {"green": (60.0, 230.0, 110.0), "purple": (150.0, 50.0, 235.0),
          "work": (255.0, 185.0, 95.0)}   # look 0: the warm lamps of the building site (no tower light yet)
PLINTH = (1500.0, 1400.0)      # the base slab: across, towards the camera (world units, before WIDEN)
WIDEN = 1.5                    # the user (2026-10-19): "grow by 25% in width", then "even wider. 20% more to the
                               # left" (1.25 x 1.2; across only: the height stays; the plinth's right edge kept)
TURN = 30.0                    # and "rotate 30 degrees clockwise" (seen from above: the door turns down-left)
RAMP_LEN, RAMP_W = 600.0, 640.0  # the ramp from the meadow up onto the plinth before the door (the user, 2026-10-19)
PLINTH_H = 90.0
DOOR_B = 645.0                 # the door's face: this far out from the centre towards the camera (after WIDEN)
UPV = np.array([0.0, -1.0, 0.0])


def frame(cam):
    """(footprint centre (x, z), e: across the picture, n: towards the camera, yaw of the boxes)."""
    g, _ = cam.ground(np.array([SPOT[0] + 0.5]), np.array([SPOT[1] + 0.5]))
    c = np.array([g[0, 0], g[0, 2]])
    f = -cam.forward[[0, 2]]
    f = f / np.linalg.norm(f)
    yaw = math.atan2(f[1], f[0]) + math.pi / 2
    e = np.array([math.cos(yaw), math.sin(yaw)])
    n = np.array([-e[1], e[0]])
    if n @ f < 0:
        n = -n
    # turned clockwise as seen from above: the front (n, towards the camera) towards picture-left, the right side
    # (e, picture-right) towards the camera
    t = math.radians(TURN)
    e, n = e * math.cos(t) + n * math.sin(t), n * math.cos(t) - e * math.sin(t)
    yaw = math.atan2(e[1], e[0])
    return c, e, n, yaw


def mesh(cam):
    """Draft H without the cables."""
    c, e, n_, yaw = frame(cam)
    m = TD.Mesh()
    TD.box(m, c, PLINTH[0], PLINTH[1], 0, 90, "plinth_dark", yaw=yaw)
    for h0, h1, w in ((90, 900, 820), (900, 1900, 700), (1900, 3200, 580), (3200, 6000, 440)):
        TD.box(m, c, w, w, h0, h1, "spire", top_mat="spire", yaw=yaw)
        for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = c + e * sx * w * 0.52 + n_ * sz * w * 0.52
            TD.box(m, p, 90, 90, h0, h1 + 120, "spire_fin", yaw=yaw + math.pi / 4)
    rng = np.random.default_rng(11)
    for h in range(520, 6000, 300):
        w = 820 if h < 900 else 700 if h < 1900 else 580 if h < 3200 else 440
        fr = c + n_ * (w / 2 + 3)
        for j in (-1.4, -0.7, 0.7, 1.4):
            if rng.random() < 0.3:
                continue
            TD.box(m, fr + e * j * w * 0.25, 24, 6, h, h + 170, "slit", yaw=yaw)
    front = c + n_ * 412
    TD.box(m, front, 300, 30, 90, 470, "spire_fin", yaw=yaw)
    TD.box(m, front + n_ * 16, 200, 10, 90, 420, "door", yaw=yaw)
    side = c - e * 560
    cs = [side + e * 120 + n_ * 300, side - e * 160 + n_ * 300, side - e * 160 - n_ * 300, side + e * 120 - n_ * 300]
    for x, z in cs:
        TD.beam(m, (x, 90, z), (x, 1500, z), 40, "steel_dark")
    for h0, h1 in ((90, 450), (450, 820), (820, 1180), (1180, 1500)):
        for k in range(4):
            (x0, z0), (x1, z1) = cs[k], cs[(k + 1) % 4]
            TD.beam(m, (x0, h0, z0), (x1, h1, z1), 20, "steel_dark")
            TD.beam(m, (x0, h1, z0), (x1, h1, z1), 26, "steel_dark")
        TD.box(m, side - e * 20, 300, 620, h1, h1 + 14, "grate_dark", yaw=yaw)
    for h, a, L in ((620, 0.15, 820), (780, math.pi - 0.2, 900), (980, 0.55, 700), (1150, math.pi + 0.45, 760),
                    (1320, -0.3, 600)):
        d = np.array([math.cos(yaw + a), math.sin(yaw + a)])
        p0 = c + d * 360
        p1 = p0 + d * L
        TD.beam(m, (p0[0], h, p0[1]), (p1[0], h + L * 0.55, p1[1]), 34, "steel_dark")
        TD.box(m, p1, 46, 46, h + L * 0.55 - 10, h + L * 0.55 + 46, "beacon")
    for h, a, r in ((700, math.pi + 0.15, 230), (950, -0.2, 200), (1200, math.pi - 0.6, 170)):
        TD.disc(m, (c[0] + 380 * math.cos(yaw + a), c[1] + 380 * math.sin(yaw + a)), h, r, 0.15, yaw + a, "dish_dark")
    for P in m.P:   # wider: every part moved out from the centre (and stretched) across, the heights kept
        P[:, 0] = c[0] + (P[:, 0] - c[0]) * WIDEN
        P[:, 2] = c[1] + (P[:, 2] - c[1]) * WIDEN
    ramp(m, c, e, n_)
    return m


def mesh_construction(cam):
    """Look 0 (prosperity 60-69): the tower under construction: the plinth and the ramp as in look 1 (the door's cells
    and the tower's exit stay where they are), the spire two tiers high (the second a third built, its top open, its
    corner fins running ahead), a steel cage of scaffolding with plank decks up to the picture's top edge (about 1550
    above the footprint), a crane behind its right side (yellow lattice mast, jib, counterweight, a load on its hook,
    a warm lamp on its peak), a floodlight on the scaffold, the door boarded up, a striped barrier across the ramp's
    foot; the slits and the ramp's strips dark (no green / purple light yet)."""
    c, e, n_, yaw = frame(cam)
    m = TD.Mesh()
    TD.box(m, c, PLINTH[0], PLINTH[1], 0, 90, "plinth_dark", yaw=yaw)
    TD.box(m, c, 820, 820, 90, 900, "spire", top_mat="deck_dark", yaw=yaw)
    TD.box(m, c, 700, 700, 900, 1220, "spire", top_mat="deck_dark", yaw=yaw)
    for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        p = c + e * sx * 820 * 0.52 + n_ * sz * 820 * 0.52
        TD.box(m, p, 90, 90, 90, 1020, "spire_fin", yaw=yaw + math.pi / 4)
        p = c + e * sx * 700 * 0.52 + n_ * sz * 700 * 0.52
        TD.box(m, p, 90, 90, 900, 1420, "spire_fin", yaw=yaw + math.pi / 4)
    rng = np.random.default_rng(11)
    for h in range(520, 1100, 300):
        w = 820 if h < 900 else 700
        fr = c + n_ * (w / 2 + 3)
        for j in (-1.4, -0.7, 0.7, 1.4):
            if rng.random() < 0.3:
                continue
            TD.box(m, fr + e * j * w * 0.25, 24, 6, h, h + 170, "slit_off", yaw=yaw)
    front = c + n_ * 412
    TD.box(m, front, 300, 30, 90, 470, "spire_fin", yaw=yaw)
    TD.box(m, front + n_ * 16, 200, 10, 90, 420, "door_dark", yaw=yaw)
    for k, h in enumerate((140, 230, 320)):
        if k == 1:
            continue
        TD.box(m, front + n_ * 26, 230, 12, h, h + 46, "planks", yaw=yaw + (0.12 if k else -0.1))
    q = 700 * 0.5 + 110
    cs = [c + e * sx * q + n_ * sz * q for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for p in cs:
        TD.beam(m, (p[0], 90, p[1]), (p[0], 1700, p[1]), 26, "steel_scaf")
    for h in range(900, 1750, 280):
        for k in range(4):
            a, b = cs[k], cs[(k + 1) % 4]
            TD.beam(m, (a[0], h, a[1]), (b[0], h, b[1]), 22, "steel_scaf")
            if h + 280 <= 1700:
                TD.beam(m, (a[0], h, a[1]), (b[0], h + 280, b[1]), 12, "steel_scaf")
        TD.box(m, c + n_ * (q - 40), 2 * q, 90, h, h + 12, "planks", yaw=yaw)
    mast = c + e * 560 - n_ * 520
    top = 1500
    for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        p = mast + e * sx * 60 + n_ * sz * 60
        TD.beam(m, (p[0], 0, p[1]), (p[0], top, p[1]), 18, "crane")
    for h in range(0, top, 220):
        a, b = mast - e * 60 - n_ * 60, mast + e * 60 + n_ * 60
        TD.beam(m, (a[0], h, a[1]), (b[0], h + 220, b[1]), 10, "crane")
    jib = mast - e * 1250 + n_ * 260
    back = mast + e * 500
    TD.beam(m, (mast[0], top, mast[1]), (jib[0], top, jib[1]), 60, "crane")
    TD.beam(m, (mast[0], top + 200, mast[1]), (jib[0], top + 20, jib[1]), 12, "crane")
    TD.beam(m, (mast[0], top, mast[1]), (back[0], top, back[1]), 60, "crane")
    TD.box(m, back - e * 60, 140, 140, top - 200, top, "steel_dark", yaw=yaw)
    TD.box(m, mast, 170, 170, top - 160, top + 40, "cab", yaw=yaw)
    TD.beam(m, (mast[0], top, mast[1]), (mast[0], top + 220, mast[1]), 20, "crane")
    hook = mast - e * 900 + n_ * 190
    TD.beam(m, (hook[0], top, hook[1]), (hook[0], 1290, hook[1]), 6, "cable_off")
    TD.box(m, hook, 70, 70, 1230, 1290, "hazard", yaw=yaw)
    TD.box(m, mast, 44, 44, top + 220, top + 264, "lamp", yaw=yaw)
    TD.box(m, cs[2], 60, 60, 1300, 1360, "lamp", yaw=yaw)
    for P in m.P:   # wider, as look 1 (the ramp and the barrier after, as mesh() adds its ramp)
        P[:, 0] = c[0] + (P[:, 0] - c[0]) * WIDEN
        P[:, 2] = c[1] + (P[:, 2] - c[1]) * WIDEN
    ramp(m, c, e, n_)
    p = c + n_ * (PLINTH[1] * WIDEN / 2 + RAMP_LEN + 60)
    TD.box(m, p, RAMP_W + 80, 30, 120, 190, "hazard", yaw=yaw)
    for sa in (-1, 1):
        TD.box(m, p + e * sa * (RAMP_W / 2 + 20), 30, 30, 0, 190, "steel_dark", yaw=yaw)
    return m


def ramp(m, c, e, n_):
    """A dark grated ramp from the plinth's front edge down to the meadow, on the door's axis, lit strips along its
    edges (the light colour), and a lit strip across the plinth to the door."""
    b0 = PLINTH[1] * WIDEN / 2
    b1 = b0 + RAMP_LEN
    w = RAMP_W / 2

    def pt(a, b, h):
        q = c + e * a + n_ * b
        return [q[0], -h, q[1]]
    v = [pt(-w, b0, PLINTH_H), pt(w, b0, PLINTH_H), pt(w, b1, 0), pt(-w, b1, 0),     # the slope
         pt(-w, b0, 0), pt(w, b0, 0)]
    m.add(np.array(v), [[0, 1, 2], [0, 2, 3]], "ramp")
    m.add(np.array(v), [[0, 3, 4], [1, 5, 2]], "plinth_dark")                         # its two sides
    for sa in (-1, 1):                                                                 # lit strips along its edges
        p0, p1 = c + e * sa * (w - 18) + n_ * (b0 - 10), c + e * sa * (w - 18) + n_ * b1
        TD.beam(m, (p0[0], PLINTH_H + 6, p0[1]), (p1[0], 6, p1[1]), 14, "strip")
    for sa in (-1, 1):                                                                 # and along the plinth to the door
        p0, p1 = c + e * sa * (w - 18) + n_ * DOOR_B, c + e * sa * (w - 18) + n_ * b0
        TD.beam(m, (p0[0], PLINTH_H + 6, p0[1]), (p1[0], PLINTH_H + 6, p1[1]), 14, "strip")


def shade(mat, P, N, rock, M, light):
    """The tower's lit materials in the look's light colour; the rest as the drafts shade them. The construction
    look's (light "work"): its strips, slits and cable dark, planks, light scaffold steel, a yellow crane, warm lamps."""
    n = len(P)
    lc = np.asarray(light)
    if mat in ("slit_off", "cable_off") or (mat == "strip" and tuple(light) == LIGHTS["work"]):
        return np.tile([14.0, 13, 16] if mat != "strip" else [30.0, 30, 32], (n, 1)), np.zeros((n, 3))
    if mat == "planks":
        u, v, _ = TD.face_uv(P, N)
        return np.tile([92.0, 66, 40], (n, 1)) * (0.85 + 0.15 * np.sin(u / 9)[:, None]), np.zeros((n, 3))
    if mat == "steel_scaf":
        return np.tile([165.0, 160, 150], (n, 1)), np.zeros((n, 3))
    if mat == "crane":
        return np.tile([205.0, 160, 40], (n, 1)), np.zeros((n, 3))
    if mat == "cab":
        return np.tile([190.0, 150, 45], (n, 1)), np.tile(lc, (n, 1)) * 0.15
    if mat == "lamp":
        return np.tile(lc, (n, 1)), np.tile(lc, (n, 1)) * 0.9
    if mat == "slit":
        return np.tile(lc * 0.12, (n, 1)), np.tile(lc * 0.65, (n, 1))
    if mat == "strip":
        return np.tile(lc * 0.3, (n, 1)), np.tile(lc * 0.55, (n, 1))
    if mat == "ramp":
        u, v, _ = TD.face_uv(P, N)
        grid = (((u / 34) % 1) < 0.3) | (((v / 34) % 1) < 0.3)
        return np.tile([30.0, 30, 33], (n, 1)) * np.where(grid, 1.0, 0.45)[:, None], np.zeros((n, 3))
    if mat == "beacon":
        return np.tile(np.minimum(lc * 1.1, 255), (n, 1)), np.tile(lc * 0.9, (n, 1))
    if mat == "door":
        u, v, _ = TD.face_uv(P, N)
        glow = C.smoothstep(0, 300, v)
        return np.tile([10.0, 8, 10], (n, 1)), (1 - glow)[:, None] * lc * 0.6
    return TD.shade(mat, P, N, rock, M)


def add(st, colour="green"):
    """The stage `st` (stages.py dict) with the tower drawn in: rgb, emissive and changed updated; and the tower's
    cells {"blocked": [...], "door": [...], "arrival": (x, z, rotation)}."""
    scr = st["scr"]
    cam = C.camera(scr)
    img = st["rgb"]
    H, W = img.shape[:2]
    c, e, n_, yaw = frame(cam)
    img = TD.blight(img, cam, tuple(c))
    m = mesh_construction(cam) if colour == "work" else mesh(cam)
    Pw, tris, mats = m.arrays()
    px, py, pz = cam.project(Pw)
    box = (max(0, int(px.min()) - 2), max(0, int(py.min()) - 2), min(W, int(px.max()) + 3), min(H, int(py.max()) + 3))
    F = C.Frag(cam, Pw, tris, box, 3)
    L = C.sun_dir(cam)
    lit, _, _ = K.light(F.P, F.N, Pw, tris, cam, L, nsky=24)
    rock = K.rock_texture()
    Mq, _, _ = Q.mosaic(4, seed=11)
    alb, em = np.zeros((len(F.P), 3)), np.zeros((len(F.P), 3))
    fm = mats[F.t]
    for mat in set(fm):
        s = fm == mat
        alb[s], em[s] = shade(mat, F.P[s], F.N[s], rock, Mq, LIGHTS[colour])
    col = alb * lit[:, None] + em
    reg, cov = F.resolve(np.concatenate([col, np.ones((len(col), 1)), em], 1))
    # its shadow and sky occlusion on the ground around it
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    near = ok & (np.hypot(g[:, 0] - c[0], g[:, 2] - c[1]) < 2600)
    gl = np.ones(H * W)
    gl[near] = np.minimum(K.light(g[near], np.tile(UPV, (int(near.sum()), 1)), Pw, tris, cam, L, nsky=24)[0], 1.0)
    gl = gl.reshape(H, W)
    out = img * (0.35 + 0.65 * gl)[..., None]
    ground = out.copy()                 # the picture with the shadow, before the tower: for the trees in front
    x0, y0, x1, y1 = box
    a = reg[..., 3:4]
    out[y0:y1, x0:x1] = reg[..., :3] + out[y0:y1, x0:x1] * (1 - a)
    glow = np.zeros_like(img)
    glow[y0:y1, x0:x1] = reg[..., 4:7]
    cover = np.zeros((H, W))
    cover[y0:y1, x0:x1] = a[..., 0]
    # 2026-11-14 (the user: the trees "should be a bit infront"): the border foliage nearer the camera than the tower
    # (its plinth, side, spikes, scaffold) put back over it along its leaves (foliage.py)
    pal0 = np.array([C.D.ps1_rgb(w) for w in scr["tfs"]["palettes"][0]], np.float64)
    fa = FO.front(cam, st["idx"], pal0, F, box, cover)
    out = out * (1 - fa[..., None]) + ground * fa[..., None]
    glow = glow * (1 - fa[..., None])
    bloom = 0.35 * C.blur(glow, 2.0) + 0.2 * C.blur(glow, 6.0)
    out = np.clip(out + bloom, 0, 255)
    E = st["emissive"].copy()
    E = E * (1 - cover[..., None]) + glow + bloom
    seen = cover * (1 - fa)
    changed = np.maximum(st["changed"], np.clip(seen + (1 - gl) * 2, 0, 1))
    st = dict(st, rgb=out, emissive=E, changed=changed, tower_front=fa)
    return st, cells(cam, c, e, n_, cover)


def cells(cam, c, e, n_, cover):
    """The tower's cells: blocked (the plinth and the scaffold's footprint, and every cell whose centre the tower
    hides in the picture), the door's step-on cells (just in front of the plinth, before the door) and arrival 2."""
    import dw1_map as D
    H, W = cover.shape
    blocked, door = [], []
    for tz in range(D.GRID):
        for tx in range(D.GRID):
            x, _, z = D.cell_centre(tx, tz)
            q = np.array([x, z]) - c
            a, b = q @ e, q @ n_                      # across, towards the camera
            i = tz * D.GRID + tx
            pw, pd = PLINTH[0] * WIDEN / 2, PLINTH[1] * WIDEN / 2
            plinth = abs(a) <= pw + 50 and abs(b) <= pd + 50
            scaffold = -760 * WIDEN <= a <= -380 * WIDEN and abs(b) <= 360 * WIDEN
            corridor = abs(a) <= RAMP_W / 2 - 20 and DOOR_B < b <= pd + RAMP_LEN + 50
            if corridor:                          # up the ramp and across the plinth to the door
                if b <= DOOR_B + 190:
                    door.append(i)
                continue
            p = cam.project(np.array([[x, 0.0, z]]))
            hidden = 0 <= p[0][0] < W and 0 <= p[1][0] < H and cover[int(p[1][0]), int(p[0][0])] > 0.5
            if plinth or scaffold or hidden:
                blocked.append(i)
    arr = c + n_ * (PLINTH[1] * WIDEN / 2 + RAMP_LEN + 220)
    rot = int(round(4096 * TURN / 360)) % 4096      # facing out of the door: 0 is down the screen, 1024 left
    return {"blocked": blocked, "door": door, "arrival": (round(float(arr[0])), round(float(arr[1])), rot)}
