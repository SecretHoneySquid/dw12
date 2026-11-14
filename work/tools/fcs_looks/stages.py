# The four crater stages of File City South (the v2 drafts the user approved, work/out/scorched_draft/stages_v2),
# one per tower look: stage(n) -> dict(rgb (H, W, 3) 0..255 floats, emissive (the light the art gives off: stays lit
# at night), hole (0..1 per pixel: the crater / slabs, not walkable), changed (0..1: new surfaces, not the screen's
# own ground), blocked (world x, z -> True inside the hole or the slabs), rim (the 90-cells: "around" N cells of the
# blocked cells and of the listed "cells", and / or a "disc" around the crater's centre), idx / scr (the base screen),
# marks (0..1: the cracks drawn on the ground; only hd_looks.py reads it, to keep them sharp)).
#   1 win  (look 1): real canyon cracks in the green grass (Great Canyon screens 41 / 38 through both cameras)
#   4 wins (look 2): the turf buckles into slabs where the cracks meet, faint green below; yellower grass
#   7 wins (look 3): a crater (r ~650) with Mt. Infinity's circuit floor glowing softly; dry grass
#   10 wins (look 4): the crater at r ~1000, glowing deep purple; screen 83's bleached stone for ground
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import common as C  # noqa: E402
import cracks as K  # noqa: E402
import crater  # noqa: E402
import plates  # noqa: E402
from rimcracks import rim_cracks  # noqa: E402
import ashfloor  # noqa: E402
import dw1_map as D  # noqa: E402


def crack_layout(cam, H, W, size=1.0, box=None, segs=None):
    """Stage 1's crack set around the centre: (rel, gap, list of (end x, z, outward angle)) at a size factor; segs
    (a list) gets each arm's (start x, z, angle, length)."""
    loop, lng = K.Decal("loop41"), K.Decal("long38")
    parts = []
    a0 = math.radians(64)
    s_loop = 0.40 * size
    parts.append(loop.warp(cam, H, W, (C.CX, C.CZ), a0, s_loop, box=box))
    d = np.array([math.cos(a0), math.sin(a0)])
    e_hi = np.array([C.CX, C.CZ]) + d * loop.span[1] * s_loop * 0.92
    e_lo = np.array([C.CX, C.CZ]) + d * loop.span[0] * s_loop * 0.80
    c0 = np.array([C.CX, C.CZ])
    n = np.array([-math.sin(a0), math.cos(a0)])            # across the loop
    arms = [(e_hi, math.radians(18), 0.40, False, 0), (e_lo, math.radians(212), 0.42, True, 1),
            (c0 + n * 48 * size + d * 50 * size, math.radians(150), 0.26, True, 0),
            (c0 - n * 75 * size - d * 40 * size, math.radians(-38), 0.30, False, 1)]
    ends = []
    for start, ang, sc, mir, flip in arms:
        sc *= size
        if flip:                                           # lay the decal the other way round along its axis
            ang_d, sp0 = ang + math.pi, -lng.span[1]
        else:
            ang_d, sp0 = ang, lng.span[0]
        u = np.array([math.cos(ang), math.sin(ang)])
        centre = start - u * sp0 * sc
        parts.append(lng.warp(cam, H, W, centre, ang_d, sc, mirror=mir, box=box))
        ends.append((*(start + u * lng.length * sc), ang))
        if segs is not None:
            segs.append((tuple(start), ang, lng.length * sc))
    rel, gap = K.combine(parts)
    return rel, gap, ends


def crack_cells(cam, changed, thr=0.25):
    """The collision cells (index tz * 100 + tx) whose ground shows a crack (changed > thr)."""
    ys, xs = np.nonzero(changed > thr)
    g, ok = cam.ground(xs + 0.5, ys + 0.5)
    cells = {D.cell_at(x, z) for x, z in g[ok][:, [0, 2]]}
    return sorted(c[1] * D.GRID + c[0] for c in cells if c)


# blocked beyond the hole's edge, world units per look (the user: "make it so we cant walk as far onto it ... it
# looks like they are walking over the hole": a Digimon's body is wider than its position)
MARGIN = {2: 170.0, 3: 180.0, 4: 200.0}
# more on the far side (2026-10-19, the user's screenshot: Infermon's legs over the edge): a Digimon is kept its
# collision radius from blocked cells (0.6 x its reach: Infermon 261 of 435), so its legs reach past that; on the far
# rim they reach towards the camera and are drawn over the hole. FAR_EXTRA on the far side (the camera's view
# direction), half of it at the sides, none on the near side (there the hole is behind the characters)
FAR_EXTRA = 300.0
VIEW = (0.0, 1.0)                # the camera's horizontal view direction in world x, z (FCS: vp z -5493 -> vr z -256)


def far_margin(x, z, margin):
    """margin plus FAR_EXTRA x (0 near .. 0.5 sides .. 1 far), by the direction from the centre."""
    d = np.hypot(x - C.CX, z - C.CZ) + 1e-9
    far = ((x - C.CX) * VIEW[0] + (z - C.CZ) * VIEW[1]) / d
    return margin + FAR_EXTRA * (0.5 + 0.5 * far)


def crater_inside(R, margin=0.0):
    """World x, z -> True inside the crater's rim crest (crater.mesh: radius R x (1 + wob(angle))) plus the margin
    (far_margin: more on the far side)."""
    def f(x, z):
        t = np.arctan2(z - C.CZ, x - C.CX) % (2 * math.pi)
        return np.hypot(x - C.CX, z - C.CZ) < R * (1 + crater.wob(t, crater.SHAPE)) + far_margin(x, z, margin)
    return f


def stage0():
    """Look 0 (prosperity 60-69; the user, 2026-10-25): the meadow as it is, no cracks: nothing to touch or press X at."""
    img, scr, idx = C.background("green")
    H, W = img.shape[:2]
    return dict(rgb=img, emissive=np.zeros_like(img), hole=np.zeros((H, W)), changed=np.zeros((H, W)), idx=idx,
                scr=scr, blocked=None, rim=dict(cells=[], around=1.5), touch=[])


def stage1():
    img, scr, idx = C.background("green")
    cam = C.camera(scr)
    H, W = img.shape[:2]
    rel, gap, _ = crack_layout(cam, H, W, box=C.pic_box((40, 220, 580, 470)))
    out = K.apply(img, rel, gap)
    changed = np.clip(np.maximum(gap * 2, np.abs(rel - 1) * 8), 0, 1)
    # the press-X rim: along all the cracks (the user: the area to talk to the crack "should be bigger")
    return dict(rgb=out, emissive=np.zeros_like(out), hole=np.zeros((H, W)), changed=changed, idx=idx, scr=scr,
                marks=changed, blocked=None, rim=dict(cells=crack_cells(cam, changed), around=1.5, disc=400.0),
                touch=crack_cells(cam, gap, 0.5))   # the cracks themselves: stepping on them plays the vision


def lobes(angles, base=0.62, amp=0.5, width=0.38, seed=9):
    """angle -> radius factor: `base` plus a lobe along each of the given world directions (radians), a little noise."""
    rng = np.random.default_rng(seed)
    ph = rng.uniform(0, 2 * math.pi, 3)

    def f(t):
        t = np.asarray(t, np.float64)
        v = np.full(t.shape, base)
        for a in angles:
            dt = np.angle(np.exp(1j * (t - a)))
            v = v + amp * np.exp(-(dt / width) ** 2)
        return v * (1 + 0.06 * np.sin(5 * t + ph[0]) + 0.04 * np.sin(9 * t + ph[1]))
    return f


def stage2():
    # the turf buckles where the cracks meet: the slabs' outline reaches out along the cracks (the user: "it still
    # looks like a circle"), they tilt little and sit close ("no disconnected floating rocks"), green in the seams
    img, scr, idx = C.background("yellow")
    cam = C.camera(scr)
    H, W = img.shape[:2]
    R0 = 300.0
    segs = []
    rel, gap, ends = crack_layout(cam, H, W, size=1.25, box=C.pic_box((0, 200, 620, 500)), segs=segs)
    arms = [math.atan2(z - C.CZ, x - C.CX) for x, z, _ in ends] + [math.radians(64), math.radians(244)]
    shape = lobes(arms)
    r = C.ground_radius(cam, H, W)
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    t = np.arctan2(g[:, 2] - C.CZ, g[:, 0] - C.CX).reshape(H, W)
    rs = r / (R0 * shape(t))
    keep = C.smoothstep(0.9, 1.08, rs)                      # the slabs' tops stay clean turf
    img = K.apply(img, 1 + (rel - 1) * keep, gap * keep)
    marks = np.clip(np.maximum(gap * keep * 2, np.abs(rel - 1) * keep * 8), 0, 1)
    out, E, info = plates.render(img, scr, r0=R0, glow=1.5, gap=11.0, shape=shape, inner=(26, 34, 5.0),
                                 tilt=0.85)
    return dict(rgb=out, emissive=info["emissive"], hole=info["hole"], changed=info["changed"], idx=idx, scr=scr,
                marks=marks, blocked=lambda x, z: np.hypot(x - C.CX, z - C.CZ) <
                R0 * shape(np.arctan2(z - C.CZ, x - C.CX)) + far_margin(x, z, MARGIN[2]),
                rim=dict(around=4.0), touch=crack_cells(cam, gap * keep, 0.5))


def stage3():
    img, scr, idx = C.background("dry")
    cam = C.camera(scr)
    R = 650.0
    # the cracks out from the rim: about 55% of their first length (the user: they "go out a bit much")
    marks = []
    img = rim_cracks(img, cam, R, [12, 75, 140, 200, 255, 320], [0.23, 0.19, 0.22, 0.25, 0.17, 0.21], marks=marks)
    out, E, info = crater.render(img, scr, R=R, depth=250, glow=0.75, floor=0.48, tile=600.0)
    return dict(rgb=out, emissive=info["emissive"], hole=info["hole"], changed=info["changed"], idx=idx, scr=scr,
                marks=marks[0], blocked=crater_inside(R, MARGIN[3]), rim=dict(around=4.0))


PURPLE = (150, 50, 235)      # stage 4's circuit tracks


def stage4():
    img, scr, idx = C.background("char")
    # the meadow's ground: Ancient Dino Region's bleached stone (screen 83; the user's pick) instead of charred grass
    _, idx0, pal = C.load_fcs()
    img, stone = ashfloor.apply(img, pal[idx0], scr, idx, pal, D.read_dir(C.FCS)[3])
    # at dusk / night the stone takes the base's grey paving's light, not the lawn's (that turns grey magenta)
    import fit as F
    from map_kitbash import colour_class
    pals = F.palettes_rgb(scr["tfs"]["palettes"])
    paving = F.class_ratios(idx, pals, [colour_class(tuple(int(v) for v in c)) for c in pal], "paving")
    cam = C.camera(scr)
    H, W = img.shape[:2]
    R = 1000.0
    # scorch: darker towards the crater, in ragged patches
    r = C.ground_radius(cam, H, W)
    gy, gx = np.mgrid[0:H, 0:W]
    g, ok = cam.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
    n = C.fbm2(g[:, 0], g[:, 2], 21, 700.0, 4).reshape(H, W)
    sc = np.clip(1 - (r - R) / 1800, 0, 1) ** 1.3 * (0.55 + 0.9 * (n - 0.5))
    img = img * (1 - 0.45 * np.clip(sc, 0, 1))[..., None]
    img = rim_cracks(img, cam, R, [5, 50, 100, 150, 195, 235, 285, 330],
                     [0.28, 0.22, 0.20, 0.28, 0.30, 0.23, 0.22, 0.28],   # about 55% of their first length
                     soil=(70, 60, 52), marks=(marks := []))
    # the rift glows deep purple at the last stage (the user, 2026-10-18), green before
    out, E, info = crater.render(img, scr, R=R, depth=310, glow=0.95, floor=0.55, tile=600.0,
                                 rim_soil=(52, 46, 40), earth=(0.42, 0.37, 0.33), bloom=1.0, torn_w=0.12,
                                 green=PURPLE, board=(14, 4, 24), bounce_rgb=(95.0, 35.0, 140.0),
                                 rim=0.21 * R)          # a higher lip (the user: the lips "look a bit weak")
    return dict(rgb=out, emissive=info["emissive"], hole=info["hole"], changed=info["changed"], idx=idx, scr=scr,
                marks=marks[0], blocked=crater_inside(R, MARGIN[4]), rim=dict(around=4.0), regrade=(stone, paving))


STAGES = {0: stage0, 1: stage1, 2: stage2, 3: stage3, 4: stage4}
