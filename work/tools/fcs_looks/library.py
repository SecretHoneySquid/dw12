# The library in File City South (the user's pick C+, 2026-11-14: library_drafts2.py's stone manor, 2,100 x 1,150, two storeys, an arched double door in a portico): rendered through the look's camera and sun into the meadow's library looks (make.py "library": true), finished or under construction, with the nearer border trees kept in front (foliage.py).
# add(st, finished) -> the stage with the library drawn in, and its cells: blocked (its footprint and every cell whose
# ground it hides), the door (step-on 54: FCS01.dws section 54) and the arrival in front of the steps (exit 4: where
# the library's back door brings you out, facing away from the door). Finished (2026-11-15): the door cells on the
# landing in front of the doors, a lane up the steps opened ("open"), the arrival at the foot of the steps; and
# first_look_band(): the step-on band (55) round its front for the first look's camera pan (FCS01.dws section 55).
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
    lane = []
    if finished:   # up the steps to the doors (the user, 2026-11-15: "walk closer to the door before entering")
        lane, door = entrance_cells(c, e, n)
        opened = set(lane) | set(door)
        blocked = [i for i in blocked if i not in opened]
        ap = door_pt + door_n * ARRIVAL_FOOT
    st = dict(st, rgb=out, emissive=E, changed=changed, library_front=fa)
    return st, {"blocked": blocked, "door": door, "open": sorted(set(lane) | set(door)),
                "arrival": (round(ap[0]), round(ap[1]), rot), "door_world": (round(door_pt[0]), round(door_pt[1])),
                "door_n": (float(door_n[0]), float(door_n[1])),
                "door_face": (round(float((c + n * SIZE["d"] / 2)[0])), round(float((c + n * SIZE["d"] / 2)[1])))}


# The finished library's entrance (2026-11-15): the door step-on on the landing just in front of the doors, and a
# walkable lane up the steps to it. Characters are drawn at y = 0 and over the picture: a figure at the lane's (x, z)
# shows a little below the step it stands on (the landing is 90 up: a few pixels), and in the gap between the inner
# columns (a = +-320, radius 48) so no column should hide it: the lane is |a| <= LANE_LANDING on the landing (the
# Tamer's centre keeps about half his radius from the blocked cells beside it, so his figure stays clear of the
# columns), wider on the steps. The base meadow is blocked here (trees), so the lane's cells are opened (look.json
# "open", map_kitbash.apply_art).
LANE_LANDING, LANE_STEPS = 250.0, 420.0
DOOR_DEPTH = 260.0                  # the door cells: the landing's first 260 out from the doors
ARRIVAL_FOOT = 130.0                # arrival 4, finished: this far out from the foot of the steps, facing out


def entrance_cells(c, e, n):
    """(lane, door) cell indices: lane = walkable cells up the steps and across the landing, door = step-on 54."""
    fr = SIZE["d"] / 2
    steps_end = fr + 420 + 70 + 55 * 4 + 30          # the bottom step's front edge
    lane, door = [], []
    for tz in range(C.D.GRID):
        for tx in range(C.D.GRID):
            x, _, z = C.D.cell_centre(tx, tz)
            q = np.array([x, z]) - c
            a, b = float(q @ e), float(q @ n)
            i = tz * C.D.GRID + tx
            if fr <= b <= fr + DOOR_DEPTH and abs(a) <= LANE_LANDING:
                door.append(i)
            elif fr + DOOR_DEPTH < b <= fr + 440 and abs(a) <= LANE_LANDING:
                lane.append(i)
            elif fr + 440 < b <= steps_end + 50 and abs(a) <= LANE_STEPS:
                lane.append(i)
    return lane, door


FIRST_LOOK_VALUE = 55               # FCS01.dws section 55: the first look at the finished library (once, trigger 764)
BAND_R, BAND_W = 1150.0, 170.0      # its band: cells whose centre is this far from the foot of the steps (less
                                    # where the crater comes nearer)


def first_look_band(coll, door_pt, door_n, arrivals, keep_off=300.0):
    """The step-on band round the finished library's front (2026-11-15: "when we approach the library for the first
    time, it should pan the camera over it"): walkable cells (value 0) whose centre lies BAND_R .. BAND_R + BAND_W
    from the foot of the steps (all round: on the right it runs on past the facade's line up to the trees at the top,
    between the library and the market path's arrival 0), none within keep_off of an arrival. BAND_W > a cell's
    diagonal: no walk from outside to the steps can pass between its cells (band_check: a flood from arrival 4 over
    the other walkable cells reaches no other arrival)."""
    G = C.D.GRID
    dist = {i: float(np.hypot(*(np.array(C.D.cell_centre(i % G, i // G))[[0, 2]] - door_pt))) for i in range(G * G)}
    # the crater's cells (rim 90, ring 60) are walkable but can't be band cells: in the later looks (3L, 4L) the
    # crater reaches towards the library, so the band comes in closer there and keeps a cell clear of them
    others = [dist[i] for i, v in enumerate(coll) if v not in (0, 0x80, DOOR_VALUE)]
    r0 = min(BAND_R, min(others, default=1e9) - BAND_W - 120)
    band = []
    for i, v in enumerate(coll):
        if v != 0:
            continue
        x, _, z = C.D.cell_centre(i % G, i // G)
        if not (r0 <= dist[i] <= r0 + BAND_W):
            continue
        if any(math.hypot(x - ax, z - az) < keep_off for ax, az in arrivals):
            continue
        band.append(i)
    return band
