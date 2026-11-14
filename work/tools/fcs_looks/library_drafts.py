# Preview drafts of a library for File City South (screen 239): cut-outs of other DW1 screens' buildings and one 3D build, finished (look 1) and under construction (look 0) -> work/out/library_20261112/drafts (pictures only).
#   python -P -E work/tools/fcs_looks/library_drafts.py      (numpy, scipy, PIL; reads work/out/fcs_looks, writes game art)
# A  the Grey Lord's Mansion front (Overdell cemetery, screen 35), cut out along an outline, 0.9, top-left corner
# B  the Native Forest's hollow tree (screen 3), its hollow lit as a doorway, top-left corner
# C  a 3D stone manor (the tower's way: meadow camera and sun) with walls, door and windows of screen 35 swatches
# Construction (look 0): the cut-outs' lower courses kept, a 3D timber frame / scaffold / lamp rendered over them.
# Also writes look-4 previews (graded as the base-recipe route would), 2x close-ups, 00_sheet.png, spots.png and
# cells.json (door / approach / blocked cells per option, checked against the tower, look 4's crater and triggers).
# Reads only: the retail screens decoded in work/out/fcs_looks/src, the looks in work/out/fcs_looks/look0..4.
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402
import common as C  # noqa: E402
import crater as K  # noqa: E402
import tower_drafts as TD  # noqa: E402

D = C.D
OUT = C.ROOT / "work/out/library_20261112/drafts"
SCR = json.loads((C.OUT / "look1" / "screen.json").read_text(encoding="utf-8"))
CAM = C.camera(SCR)
W, H = 640, 512
WARM = np.array([255.0, 190, 110])


def look(n, t="day"):
    return np.asarray(Image.open(C.OUT / f"look{n}" / f"{t}.png").convert("RGB"), np.float64)


def src(sid):
    """A retail screen's picture (palette 0) from work/out/fcs_looks/src (common.screen_dir's decodes; read only)."""
    d = C.OUT / "src" / f"s{sid}"
    if not (d / "screen.json").exists():
        sys.exit(f"{d} missing: decode it first (python -I work/tools/dw1_map.py decode {sid} <dir>)")
    return C.screen_rgb(d)[1]


def ground(px, py):
    g, _ = CAM.ground(np.array([px + 0.5]), np.array([py + 0.5]))
    return np.array([g[0, 0], g[0, 2]])


def vscale(px, py):
    """Picture pixels per world unit of height at the ground seen at (px, py)."""
    x, z = ground(px, py)
    a = CAM.project(np.array([[x, 0.0, z], [x, -100.0, z]]))
    return (a[1][0] - a[1][1]) / 100


# ---------- cut-outs ----------

def paste(layer, alpha, img, box, poly, sx, at, sy=None, feather=0.8, fade=None):
    """img[box] cut along poly (source pixels), scaled sx (sy down), laid with the box's corner at picture point at."""
    x0, y0, x1, y1 = box
    sy = sy or sx
    w, h = max(1, round((x1 - x0) * sx)), max(1, round((y1 - y0) * sy))
    rgb = np.asarray(Image.fromarray(np.clip(img[y0:y1, x0:x1], 0, 255).astype(np.uint8)).resize((w, h), Image.LANCZOS),
                     np.float64)
    m = Image.new("L", ((x1 - x0) * 4, (y1 - y0) * 4), 0)
    ImageDraw.Draw(m).polygon([((x - x0) * 4, (y - y0) * 4) for x, y in poly], fill=255)
    m = np.asarray(m.resize((w, h), Image.BILINEAR).filter(ImageFilter.GaussianBlur(feather)), np.float64) / 255
    if fade:                                   # a soft bottom (ground pieces): alpha down to 0 over the last rows
        r = np.clip((np.arange(h) - (h - fade * sy)) / (fade * sy), 0, 1)[:, None]
        m = m * (1 - C.smoothstep(0, 1, r))
    ax, ay = round(at[0]), round(at[1])
    X0, Y0, X1, Y1 = max(0, ax), max(0, ay), min(W, ax + w), min(H, ay + h)
    if X1 <= X0 or Y1 <= Y0:
        return
    a = m[Y0 - ay:Y1 - ay, X0 - ax:X1 - ax, None]
    layer[Y0:Y1, X0:X1] = rgb[Y0 - ay:Y1 - ay, X0 - ax:X1 - ax] * a + layer[Y0:Y1, X0:X1] * (1 - a)
    alpha[Y0:Y1, X0:X1] = a[..., 0] + alpha[Y0:Y1, X0:X1] * (1 - a[..., 0])


def lit_mask(rgb):
    """Lamp-lit pixels (warm and bright: windows, doorways) of a cut-out: they stay lit at night."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return C.smoothstep(120, 190, 0.5 * r + 0.5 * g) * C.smoothstep(15, 50, r - b)


def grade(rgb, gain, tint=(1, 1, 1), sat=1.0, keep=None):
    lum = rgb.mean(-1, keepdims=True)
    out = (lum + (rgb - lum) * sat) * gain * np.array(tint)
    if keep is not None:
        out = out * (1 - keep[..., None]) + rgb * keep[..., None]
    return np.clip(out, 0, 255)


# ---------- the options ----------

def mansion(stage):
    """A: screen 35's mansion front (its lit door and steps, windows, the two bare trees in planters), S_A = 0.9
    (screen 35: pitch 44.5 degrees, 0.074 px a unit across and 0.077 up at the wall's foot; the meadow there 0.087 /
    0.0755: heights 0.92 of true size, widths 0.77, a narrower house), its door at picture x DOOR_A, the wall's foot
    at y 79, the roof cut by the picture's top edge as in its own screen; its right end behind the meadow's trees."""
    img = src(35)
    layer, alpha = np.zeros((H, W, 3)), np.zeros((H, W))
    s, at = S_A, (DOOR_A - (318 - 146) * S_A, 0)
    ground_a = np.zeros((H, W))                                # the paving in front (walkable ground)
    paste(layer, ground_a, img, (146, 80, 432, 150), [(150, 86), (430, 86), (424, 124), (366, 146), (276, 146),
                                                     (160, 124)], s, (at[0], at[1] + 80 * s), feather=2.5, fade=22)
    poly = [(148, 0), (432, 0), (432, 94), (372, 98), (370, 114), (272, 114), (270, 98), (148, 94)]
    if stage == "construction":   # the lower courses only (ragged), steps and door frame; the frame is rendered
        rng = np.random.default_rng(3)
        top = [(x, 44 + 9 * rng.random() + (16 if 280 < x < 360 else 0)) for x in range(432, 147, -12)]
        poly = [(148, top[-1][1]), *top[::-1], (432, 94), (372, 98), (370, 114), (272, 114), (270, 98), (148, 94)]
        poly = poly[:1] + sorted(poly[1:len(top) + 1]) + poly[len(top) + 1:]
    paste(layer, alpha, img, (146, 0, 432, 116), poly, s, at, feather=0.7)
    solid, alpha = alpha.copy(), 1 - (1 - alpha) * (1 - ground_a)
    keep = lit_mask(layer)
    if stage == "construction":
        layer = layer * (1 - 0.85 * keep[..., None])           # no lamps yet: the doorway an empty dark hole
        keep = keep * 0
    layer = grade(layer, 1.45, (1.06, 1.0, 0.9), 0.75, keep)  # its moonlight -> the meadow's day (lamps kept)
    base_y = 88 * s
    info = {"name": "Grey Lord's Mansion front (screen 35 DGHA02, Overdell cemetery)", "door": (DOOR_A, base_y + 26 * s),
            "base_y": base_y, "x": (at[0] + 2, at[0] + (432 - 146) * s), "depth": 1200.0,
            "occlude": [(244, 0), (262, 0), (270, 30), (266, 60), (258, 92), (250, 92), (246, 60), (240, 30)],
            "solid": solid}
    return layer, alpha, keep, info


def tree(stage):
    """B: screen 3's hollow tree (Native Forest, MAYO04A: the meadow's own art set; pitch 47 degrees, 0.18 px a unit
    across and 0.157 up against the meadow's 0.088 / 0.077 there, so 0.49 would be its true size): its trunk base and
    roots, cut along them (the grass between the roots stays the meadow's), at 1.0 (a tree twice that big), the
    hollow's floor at picture (166, 70), the trunk cut by the top edge as in its own screen; the hollow lit warm
    (finished) or dark (construction)."""
    img = src(3).copy()
    gy, gx = np.mgrid[0:img.shape[0], 0:img.shape[1]]
    m = Image.new("L", (img.shape[1], img.shape[0]), 0)
    ImageDraw.Draw(m).polygon([(433, 74), (499, 74), (497, 32), (487, 13), (466, 4), (446, 9), (436, 30)], fill=255)
    hm = np.asarray(m.filter(ImageFilter.GaussianBlur(2)), np.float64) / 255
    dark = C.smoothstep(70, 30, img.mean(-1)) * hm
    if stage == "finished":
        glow = np.exp(-(((gx - 466) / 26.0) ** 2 + ((gy - 66) / 40.0) ** 2))
        tex = 0.8 + 0.4 * C.blur(img.mean(-1), 1.0)[..., None] / max(img[dark > 0.5].mean(), 1)
        img = img * (1 - dark[..., None]) + WARM * (0.3 + 0.8 * glow[..., None]) * tex * dark[..., None]
        floor = hm * (1 - dark) * (gy > 52)                      # the hollow's mossy floor: lit warm, not green
        img = img * (1 - floor[..., None]) + (img.mean(-1, keepdims=True) * np.array([1.1, 0.8, 0.5]) + 40 * glow[
            ..., None]) * floor[..., None]
        lamp = np.exp(-(((gx - 466) / 2.5) ** 2 + ((gy - 22) / 3.0) ** 2))      # a lantern under the arch
        img = img * (1 - lamp[..., None]) + np.array([255.0, 235, 170]) * lamp[..., None]
    s, at = 1.0, (DOOR_B - (466 - 300), 0.0)
    poly = [(372, 0), (538, 0), (536, 30), (540, 60), (546, 90), (548, 110), (538, 122), (524, 108), (512, 90),
            (500, 76), (432, 72), (418, 76), (402, 84), (386, 98), (370, 112), (354, 124), (338, 130), (326, 118),
            (334, 95),
            (346, 70), (358, 45), (366, 20)]
    layer, alpha = np.zeros((H, W, 3)), np.zeros((H, W))
    paste(layer, alpha, img, (300, 0, 560, 140), poly, s, at, feather=0.8)
    keep = lit_mask(layer) if stage == "finished" else np.zeros((H, W))
    layer = grade(layer, 1.0, (1.0, 1.0, 1.0), 1.0, keep)
    info = {"name": "Native Forest hollow tree (screen 3 MAYO04A)", "door": (DOOR_B, 74.0), "base_y": 70.0,
            "x": (at[0] + 330 - 300, at[0] + 550 - 300), "depth": 1400.0, "occlude": None, "solid": alpha}
    return layer, alpha, keep, info


# ---------- 3D: meshes, materials, rendering through the meadow's camera ----------

def swatches():
    """Screen 35 swatches (light flattened): rubble stone (its flagstones, stretched to undo the ground's
    foreshortening), the lit door, a lit window."""
    img = src(35)

    def flat(a, s=12.0):
        low = C.blur(a, s)
        return a / np.maximum(low.mean(-1, keepdims=True), 1) * a.mean()
    stone = np.asarray(Image.fromarray(np.clip(flat(img[96:150, 152:272]), 0, 255).astype(np.uint8))
                       .resize((120, 76), Image.LANCZOS), np.float64)
    lum = stone.mean(-1, keepdims=True)
    stone = (lum + (stone - lum) * 0.35) * np.array([1.12, 1.04, 0.95])
    stone = np.clip(stone / stone.mean() * 118, 0, 255)
    return {"stone": stone, "door": img[0:52, 300:338], "window": img[0:40, 250:273]}


def frame(c, yaw):
    e = np.array([math.cos(yaw), math.sin(yaw)])
    return e, np.array([-e[1], e[0]])


def shade(mat, P, N, sw, rock):
    n = len(P)
    u, v, top = TD.face_uv(P, N)
    noise = C.fbm2(u, v, 4, 90.0, 3)
    E = np.zeros((n, 3))
    if mat in ("stone_sw", "stone_dark"):
        t = sw["stone"]
        A = C.sample_wrap(t, u / 520 * t.shape[1], v / 330 * t.shape[0]) * (0.75 if mat == "stone_dark" else 1.0)
    elif mat.startswith("decal:"):             # decal:<swatch>: one picture over the whole face (door, windows)
        t = sw[mat.split(":")[1]]
        ul = (u.max() - u) / max(np.ptp(u), 1e-6)
        vl = (v.max() - v) / max(np.ptp(v), 1e-6)
        A = C.sample(t, ul * t.shape[1], vl * t.shape[0])
        E = A * lit_mask(A[None])[0][:, None] * 0.9
    elif mat == "slate":
        row = ((v / 42) % 1) < 0.18
        A = np.array([54.0, 56, 64]) * (0.85 + 0.3 * noise[:, None]) * np.where(row, 0.6, 1.0)[:, None]
    elif mat in ("timber", "timber_new"):
        grain = 0.88 + 0.12 * np.sin((u + v) / 7 + 3 * noise)
        A = np.array([92.0, 62, 38] if mat == "timber" else [168.0, 128, 82]) * grain[:, None]
    elif mat == "planks":
        A = np.array([120.0, 88, 54]) * (0.85 + 0.15 * np.sin(u / 9)[:, None])
    elif mat == "steel_scaf":
        A = np.tile([160.0, 156, 148], (n, 1))
    elif mat == "lamp":
        A, E = np.tile(WARM, (n, 1)), np.tile(WARM, (n, 1)) * 0.9
    elif mat == "tarp":
        A = np.array([150.0, 138, 104]) * (0.85 + 0.3 * noise[:, None])
    elif mat == "paving":
        A = C.sample_wrap(sw["stone"], P[:, 0] / 400 * 120, P[:, 2] / 260 * 76) * 0.9
    elif mat == "rock":
        A = C.sample_wrap(rock, u / 200 * rock.shape[1], v / 200 * rock.shape[0]) * 0.8
    else:
        return TD.shade(mat, P, N, rock, None)
    return A, E


def render(img, meshes, sw, shadow=True):
    """img (H, W, 3) with the meshes drawn in (z-buffered among themselves; over everything in the picture), their
    shadow and sky occlusion on the ground; -> (picture, coverage, glow)."""
    meshes = [mm for mm in meshes if mm.P]
    if not meshes:
        return img, np.zeros((H, W)), np.zeros((H, W, 3))
    Pw, tris, mats = merge(meshes)
    px, py, pz = CAM.project(Pw)
    box = (max(0, int(px.min()) - 2), max(0, int(py.min()) - 2), min(W, int(px.max()) + 3), min(H, int(py.max()) + 3))
    F = C.Frag(CAM, Pw, tris, box, 3)
    L = C.sun_dir(CAM)
    lit, _, _ = K.light(F.P, F.N, Pw, tris, CAM, L, nsky=16)
    rock = K.rock_texture()
    alb, em = np.zeros((len(F.P), 3)), np.zeros((len(F.P), 3))
    fm = mats[F.t]
    for mat in set(fm):
        s = fm == mat
        alb[s], em[s] = shade(mat, F.P[s], F.N[s], sw, rock)
    col = alb * lit[:, None] + em
    reg, _ = F.resolve(np.concatenate([col, np.ones((len(col), 1)), em], 1))
    out = img.copy()
    if shadow:
        gy, gx = np.mgrid[0:H, 0:W]
        g, ok = CAM.ground(gx.ravel() + 0.5, gy.ravel() + 0.5)
        c = Pw.mean(0)
        near = ok & (np.hypot(g[:, 0] - c[0], g[:, 2] - c[2]) < 2200)
        gl = np.ones(H * W)
        gl[near] = np.minimum(K.light(g[near], np.tile([0.0, -1.0, 0.0], (int(near.sum()), 1)), Pw, tris, CAM, L,
                                      nsky=16)[0], 1.0)
        out = out * (0.4 + 0.6 * gl.reshape(H, W))[..., None]
    x0, y0, x1, y1 = box
    a = reg[..., 3:4]
    out[y0:y1, x0:x1] = reg[..., :3] + out[y0:y1, x0:x1] * (1 - a)
    cover, glow = np.zeros((H, W)), np.zeros((H, W, 3))
    cover[y0:y1, x0:x1] = a[..., 0]
    glow[y0:y1, x0:x1] = reg[..., 4:7]
    return np.clip(out + 0.3 * C.blur(glow, 2.0) + 0.15 * C.blur(glow, 6.0), 0, 255), cover, glow


def merge(meshes):
    P, T, M, base = [], [], [], 0
    for mm in meshes:
        p, t, m = mm.arrays()
        P.append(p)
        T.append(t + base)
        M.append(m)
        base += len(p)
    return np.concatenate(P), np.concatenate(T), np.concatenate(M)


def bx(m, c, e, n, a, b, w, d, h0, h1, mat, top=None):
    """A box centred at c + e a + n b (e: across, n: out of the front), w across, d deep."""
    TD.box(m, c + e * a + n * b, w, d, h0, h1, mat, top_mat=top, yaw=math.atan2(e[1], e[0]))


def scaffold(m, c, e, n, a0, a1, b, h1, step=420, decks=(380, 760, 1140)):
    """A scaffold along a face: pole pairs every `step` from a0 to a1 across, at b and b + 130 out, decks of planks."""
    xs = np.arange(a0, a1 + 1, step)
    for a in xs:
        for bb in (b, b + 130):
            p = c + e * a + n * bb
            TD.beam(m, (p[0], 0, p[1]), (p[0], h1, p[1]), 14, "steel_scaf")
    for h in decks:
        for bb in (b, b + 130):
            p0, p1 = c + e * a0 + n * bb, c + e * xs[-1] + n * bb
            TD.beam(m, (p0[0], h, p0[1]), (p1[0], h, p1[1]), 12, "steel_scaf")
        bx(m, c, e, n, (a0 + xs[-1]) / 2, b + 65, xs[-1] - a0 + 40, 130, h, h + 10, "planks")
    for k in range(len(xs) - 1):                            # cross braces on the outer face
        p0, p1 = c + e * xs[k] + n * (b + 130), c + e * xs[k + 1] + n * (b + 130)
        TD.beam(m, (p0[0], 20, p0[1]), (p1[0], decks[0], p1[1]), 8, "steel_scaf")


def site_props(m, c, e, n, a, b, heap=(420, 40), lamp=(-260, -40)):
    """A lumber stack at (a, b) of the frame, a stone heap and a lamp post at offsets from it."""
    for k in range(4):
        bx(m, c, e, n, a + 40 * (k % 2), b + 40 * k, 360, 34, 30 * k, 30 * k + 28, "timber_new")
    p = c + e * (a + heap[0]) + n * (b + heap[1])
    TD.cyl(m, p, 130, 30, 0, 110, 9, "rock")
    q = c + e * (a + lamp[0]) + n * (b + lamp[1])
    TD.beam(m, (q[0], 0, q[1]), (q[0], 520, q[1]), 16, "timber")
    TD.box(m, q, 46, 46, 520, 566, "lamp")


def quad(m, p, t, w, h0, h1, mat):
    """A vertical rectangle centred at p (x, z) along t, w wide, from h0 to h1 (decals: doors, windows)."""
    a, b = p - t * w / 2, p + t * w / 2
    m.add(np.array([[a[0], -h0, a[1]], [b[0], -h0, b[1]], [b[0], -h1, b[1]], [a[0], -h1, a[1]]]),
          [[0, 1, 2], [0, 2, 3]], mat)


def manor_frame(cam_c, stage):
    """C: a two-storey stone manor, 1,500 across, 900 deep, eaves 780, ridge 1,250, a chimney; its walls screen 35's
    rubble stone, its door and windows screen 35's lit door and windows (decals), a porch on two columns with a
    gable; turned 25 degrees so its front looks down-right at the meadow. Construction: walls to ~330, a timber frame
    above, bare rafters, the chimney half up, a scaffold on the front, site props."""
    c = cam_c
    e, n = frame(c, math.radians(25))
    if n @ (-CAM.forward[[0, 2]]) < 0:
        n = -n
    Wd, Dp, EAV, RID = 1500.0, 900.0, 780.0, 1250.0
    m, front = TD.Mesh(), TD.Mesh()
    k = iter(range(100))
    bx(m, c, e, n, 0, 0, Wd + 40, Dp + 40, 0, 70, "stone_dark")
    for j in range(3):                                         # the front steps
        bx(m, c, e, n, 0, Dp / 2 + 250 + 60 * j, 460 - 40 * j, 60, 0, 70 - 23 * j, "stone_dark")
    bx(m, c, e, n, 0, Dp / 2 + 120, 520, 240, 0, 70, "stone_dark")
    if stage == "finished":
        bx(m, c, e, n, 0, 0, Wd, Dp, 70, EAV, "stone_sw")
        roof(m, c, e, n, Wd + 80, Dp + 120, EAV, RID, "slate")
        bx(m, c, e, n, Wd * 0.3, -Dp * 0.1, 150, 150, EAV, RID + 220, "stone_sw")
        bx(m, c, e, n, Wd * 0.3, -Dp * 0.1, 180, 180, RID + 220, RID + 260, "stone_dark")
        fr = Dp / 2
        for a, h0, h1 in ((-560, 150, 420), (-330, 150, 420), (330, 150, 420), (560, 150, 420),
                          (-560, 500, 700), (-280, 500, 700), (0, 500, 700), (280, 500, 700), (560, 500, 700)):
            bx(m, c, e, n, a, fr + 4, 150, 14, h0 - 30, h0 - 10, "stone_dark")          # the sill
            quad(m, c + e * a + n * (fr + 2), e, 120, h0, h1, f"decal:window:{next(k)}")
        quad(m, c + n * (fr + 2), e, 220, 70, 400, f"decal:door:{next(k)}")
        for b in (-200, 200):                                  # the left side (it shows)
            for h0, h1 in ((150, 420), (500, 700)):
                quad(m, c - e * (Wd / 2 + 2) + n * b, n, 120, h0, h1, f"decal:window:{next(k)}")
        for sa in (-1, 1):                                     # the porch: columns, a gable roof, lanterns
            TD.cyl(m, c + e * sa * 210 + n * (fr + 200), 34, 30, 70, 470, 10, "stone_light")
            bx(m, c, e, n, sa * 150, fr + 12, 30, 30, 380, 420, "lamp")
        bx(m, c, e, n, 0, fr + 120, 520, 260, 470, 510, "stone_dark")
    else:
        walls(m, c, e, n, Wd, Dp, 70, 330)
        posts(m, c, e, n, Wd, Dp, 330, EAV)
        rafters(m, c, e, n, Wd + 80, Dp + 120, EAV, RID)
        bx(m, c, e, n, Wd * 0.3, -Dp * 0.1, 150, 150, 70, 560, "stone_sw")
        scaffold(front, c, e, n, -Wd / 2 - 60, Wd / 2 + 60, Dp / 2 + 120, 1150, decks=(380, 760))
        site_props(front, c, e, n, Wd / 2 - 330, Dp / 2 + 420, heap=(330, -150), lamp=(-Wd + 380, -150))
    return [m, front], (c, e, n, Wd, Dp)


def roof(m, c, e, n, w, d, h0, h1, mat, gable_mat="stone_sw", along=True, off=0.0):
    """A gable roof (ridge along e, w long, d deep), eaves at h0, ridge h1; along=False: c, e, n are (centre,
    ridge direction, across) of a porch roof standing `off` out of the front along e."""
    if not along:
        c = c + e * off
    def q(a, b, h):
        p = c + e * a + n * b
        return [p[0], -h, p[1]]
    v = [q(-w / 2, -d / 2, h0), q(w / 2, -d / 2, h0), q(w / 2, d / 2, h0), q(-w / 2, d / 2, h0),
         q(-w / 2, 0, h1), q(w / 2, 0, h1)]
    m.add(np.array(v), [[3, 2, 5], [3, 5, 4], [0, 1, 5], [0, 5, 4]], mat)
    m.add(np.array(v), [[0, 3, 4], [1, 2, 5]], gable_mat)                           # the gables


def walls(m, c, e, n, w, d, h0, h1):
    rng = np.random.default_rng(5)
    for sa in (-1, 1):
        for k, a in enumerate(np.arange(-w / 2, w / 2, 150)):
            hh = h1 - rng.random() * 120 if abs(a) > 130 else h0 + 20   # a gap for the door
            bx(m, c, e, n, a + 75, sa * d / 2, 150, 60, h0, hh, "stone_sw")
        for a in np.arange(-d / 2, d / 2, 150):
            bx(m, c, e, n, sa * w / 2, a + 75, 60, 150, h0, h1 - rng.random() * 120, "stone_sw")


def posts(m, c, e, n, w, d, h0, h1):
    for a in np.linspace(-w / 2, w / 2, 6):
        for b in (-d / 2, d / 2):
            p = c + e * a + n * b
            TD.beam(m, (p[0], h0 - 40, p[1]), (p[0], h1, p[1]), 40, "timber_new")
    for b in (-d / 2, d / 2):
        for h in (h0 + 230, h1):
            p0, p1 = c + e * (-w / 2) + n * b, c + e * (w / 2) + n * b
            TD.beam(m, (p0[0], h, p0[1]), (p1[0], h, p1[1]), 36, "timber_new")
    for sa in (-1, 1):
        for h in (h0 + 230, h1):
            p0, p1 = c + e * sa * w / 2 - n * d / 2, c + e * sa * w / 2 + n * d / 2
            TD.beam(m, (p0[0], h, p0[1]), (p1[0], h, p1[1]), 36, "timber_new")
    p0, p1 = c + e * (-w / 2) + n * d / 2, c + e * (-w / 2 + 300) + n * d / 2      # a brace
    TD.beam(m, (p0[0], h0, p0[1]), (p1[0], h0 + 230, p1[1]), 26, "timber_new")


def rafters(m, c, e, n, w, d, h0, h1):
    for a in np.linspace(-w / 2, w / 2, 9):
        for sb in (-1, 1):
            p0, p1 = c + e * a + n * sb * d / 2, c + e * a
            TD.beam(m, (p0[0], h0, p0[1]), (p1[0], h1, p1[1]), 26, "timber_new")
    p0, p1 = c - e * w / 2, c + e * w / 2
    TD.beam(m, (p0[0], h1, p0[1]), (p1[0], h1, p1[1]), 34, "timber_new")


def facade_frame(info, stage_h=470.0):
    """The construction of a cut-out front: a timber frame in the facade plane above the kept courses (rising out of
    the picture), a scaffold in front, site props. -> ([behind, in front], plane info)."""
    x0, x1 = info["x"]
    yb = info["base_y"]
    pl, pr = ground(x0, yb), ground(x1, yb)
    c = (pl + pr) / 2
    e = (pr - pl) / np.linalg.norm(pr - pl)
    n = np.array([-e[1], e[0]])
    if n @ (-CAM.forward[[0, 2]]) < 0:
        n = -n
    w = float(np.linalg.norm(pr - pl))
    back, front = TD.Mesh(), TD.Mesh()
    xs = np.linspace(-w / 2 + 40, w / 2 - 40, 11)
    for a in xs:                                                # studs from the wall's top course up
        p = c + e * a - n * 20
        TD.beam(back, (p[0], stage_h - 60, p[1]), (p[0], 1900, p[1]), 44, "timber_new")
    for h in (stage_h, stage_h + 420, stage_h + 860):          # sill, first floor, wall plate
        p0, p1 = c - e * w / 2 - n * 20, c + e * w / 2 - n * 20
        TD.beam(back, (p0[0], h, p0[1]), (p1[0], h, p1[1]), 42, "timber_new")
    for k in range(len(xs) - 1):                               # braces, alternating
        a0, a1 = (xs[k], xs[k + 1]) if k % 2 else (xs[k + 1], xs[k])
        p0, p1 = c + e * a0 - n * 20, c + e * a1 - n * 20
        TD.beam(back, (p0[0], stage_h, p0[1]), (p1[0], stage_h + 420, p1[1]), 28, "timber_new")
    for k in range(0, len(xs) - 1, 3):                         # a few bays boarded already
        bx(back, c, e, n, (xs[k] + xs[k + 1]) / 2, -14, xs[k + 1] - xs[k], 10, stage_h + 20, stage_h + 260, "planks")
    scaffold(front, c, e, n, -w / 2 + 30, w * 0.12, 90, 1800, step=w / 6 - 10, decks=(stage_h + 140, stage_h + 700))
    site_props(front, c, e, n, -w / 2 + 420, 520)
    return [back, front], (c, e, n, w)


# ---------- cells ----------

def cells(alpha, footprint, door_pt, door_n, door_w=250.0):
    """(blocked, door, approach) cell indices: blocked = footprint cells and cells whose centre the building hides
    (pre-drawn art has no depth), door = step-on cells just outside the door, approach = the 2 cells beyond."""
    poly = np.asarray(footprint)
    blocked, door, appr = [], [], []
    e = np.array([door_n[1], -door_n[0]])
    for tz in range(D.GRID):
        for tx in range(D.GRID):
            x, _, z = D.cell_centre(tx, tz)
            q = np.array([x, z]) - door_pt
            a, b = q @ e, q @ door_n
            i = tz * D.GRID + tx
            if abs(a) <= door_w and 0 <= b <= 150:
                door.append(i)
                continue
            if abs(a) <= door_w and 150 < b <= 400:
                appr.append(i)
                continue
            px, py, _ = CAM.project(np.array([[x, 0.0, z]]))
            inside = point_in(poly, x, z)
            hid = 0 <= px[0] < W and 0 <= py[0] < H and alpha[int(py[0]), int(px[0])] > 0.5
            if inside or hid:
                blocked.append(i)
    return blocked, door, appr


def point_in(poly, x, z):
    k, n = False, len(poly)
    for i in range(n):
        (x0, z0), (x1, z1) = poly[i], poly[(i + 1) % n]
        if (z0 > z) != (z1 > z) and x < x0 + (z - z0) * (x1 - x0) / (z1 - z0):
            k = not k
    return k


# ---------- assembling a picture ----------

def night_of(day_rgb, keep, n=1):
    """A cut-out / render at night as fit.targets would make it: the meadow's own night ratio there (blurred), lamps
    kept."""
    d, nt = look(n, "day"), look(n, "night")
    r = (nt + 8) / (d + 8)
    ratio = 0.5 * C.blur(r, 6.0) + 0.5 * np.median(r.reshape(-1, 3), 0)
    E = day_rgb * keep[..., None]
    return np.clip((day_rgb - E + 8) * ratio - 8 + E * 0.9, 0, 255)


GRADE = {0: "green", 1: "green", 2: "yellow", 3: "dry", 4: "char"}       # stages.py: the meadow's grade per look


def look_grade(rgb, keep, n):
    """The building as the base-recipe route would show it in look n: the stage's palette grade over it too."""
    g = C.grade(rgb.reshape(-1, 3), GRADE[n]).reshape(rgb.shape)
    return g * (1 - keep[..., None]) + rgb * keep[..., None]


def compose(option, stage, t="day", n=None):
    """-> (picture, coverage, info (with "solid": what hides cells), footprint (world), door point, door normal)."""
    n = (1 if stage == "finished" else 0) if n is None else n
    base = look(n, t)
    day = look(n, "day")
    sw = swatches()
    if option == "C":
        c = ground(*C_SPOT)
        meshes, (cc, e, nn, Wd, Dp) = manor_frame(c, stage)
        out, cover, glow = render(day, meshes, sw)
        keep = np.clip(glow.max(-1) / 120, 0, 1) if stage == "finished" else np.zeros((H, W))
        out = out * (1 - cover[..., None]) + look_grade(out, keep, n) * cover[..., None]
        info = {"name": "3D stone manor (screen 35 swatches, procedural slate)", "solid": cover}
        fp = [cc + e * sa * (Wd / 2 + 60) + nn * sb * (Dp / 2 + 60) for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        door_pt, door_n = cc + nn * (Dp / 2 + 60), nn
        alpha = cover
        if t == "night":
            out = base * (1 - cover[..., None]) + night_of(out, keep, n) * cover[..., None]
        return out, alpha, info, fp, door_pt, door_n
    layer, alpha, keep, info = (mansion if option == "A" else tree)(stage)
    layer = look_grade(layer, keep, n)
    out = day.copy()
    if stage == "construction":
        meshes, (cc, e, nn, w) = facade_frame(info) if option == "A" else tree_site(info)
        out, cov_b, _ = render(out, meshes[:1], sw, shadow=option == "A")
        alpha_b = cov_b
    sh = C.blur(info["solid"], 3.0)                             # contact shadow at the base
    sh = np.roll(sh, 3, 0) * (1 - info["solid"])
    out = out * (1 - 0.35 * sh[..., None])
    out = out * (1 - alpha[..., None]) + layer * alpha[..., None]
    if stage == "construction":
        out, cov_f, _ = render(out, meshes[1:], sw, shadow=False)
        alpha = np.maximum(np.maximum(alpha, alpha_b), cov_f)
        info["solid"] = np.maximum(np.maximum(info["solid"], alpha_b), cov_f)
    if info.get("occlude"):                                    # the meadow's trees back over the cut's end
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).polygon(info["occlude"], fill=255)
        f = np.asarray(m.filter(ImageFilter.GaussianBlur(2.5)), np.float64) / 255
        out = out * (1 - f[..., None]) + day * f[..., None]
        alpha = alpha * (1 - f)
        info["solid"] = info["solid"] * (1 - f)
    if t == "night":
        ln = night_of(out, keep if stage == "finished" else np.zeros((H, W)), n)
        out = base * (1 - np.clip(alpha, 0, 1)[..., None]) + ln * np.clip(alpha, 0, 1)[..., None]
    dx, dy = info["door"]
    door_pt = ground(dx, dy)
    door_n = -CAM.forward[[0, 2]] / np.linalg.norm(CAM.forward[[0, 2]])
    x0, x1 = info["x"]
    pl, pr = ground(x0, info["base_y"]), ground(x1, info["base_y"])
    fp = [pl, pr, pr - door_n * info["depth"], pl - door_n * info["depth"]]
    return out, alpha, info, fp, door_pt, door_n


def tree_site(info):
    """B's construction: a door frame being set into the hollow (posts, lintel, boards), a scaffold up the trunk's
    left, a ladder, site props."""
    dx, dy = info["door"]
    c = ground(dx, dy)
    e, n = np.array([1.0, 0.0]), np.array([0.0, -1.0])
    back, front = TD.Mesh(), TD.Mesh()
    for sa in (-1, 1):                                         # in front of the hollow (the cut-out is drawn first)
        bx(front, c, e, n, sa * 230, 60, 50, 50, 0, 560, "timber_new")
    bx(front, c, e, n, 0, 60, 520, 50, 560, 610, "timber_new")
    for j, h in enumerate((40, 150)):
        bx(front, c, e, n, 0, 75, 420, 14, h, h + 80, "planks")
    scaffold(front, c, e, n, -900, -360, 260, 1300, step=270, decks=(420, 840))
    for h in range(60, 1000, 110):                             # a ladder against the trunk
        p0, p1 = c + e * 480 + n * 160, c + e * 600 + n * 160
        TD.beam(front, (p0[0], h, p0[1]), (p1[0], h, p1[1]), 10, "timber")
    for a in (480, 600):
        p0, p1 = c + e * a + n * 260, c + e * a + n * 120
        TD.beam(front, (p0[0], 0, p0[1]), (p1[0], 1000, p1[1]), 18, "timber")
    site_props(front, c, e, n, 380, 420)
    return [back, front], (c, e, n, 0)


C_SPOT = (138.0, 74.0)            # C's footprint centre (picture point)
S_A, DOOR_A = 0.9, 166.0           # A's scale and its door's picture x
DOOR_B = 166.0                     # B's hollow's picture x


def save(a, p):
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(p)


def cell_poly(proj, i):
    return [proj(q) for q in D.cell_corners(i % D.GRID, i // D.GRID)]


def spot_panel(pic, coll, sets, label, outline=None):
    """A picture with the look's collision tinted (blocked red, triggers yellow), cell sets [(cells, rgba)] drawn
    over it, an outline (cyan), arrivals (cyan dots), Jijimon's old spot (magenta) and a label."""
    im = Image.fromarray(np.clip(pic, 0, 255).astype(np.uint8)).convert("RGBA")
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    proj = D.camera(SCR["setup"])
    for i, v in enumerate(coll):
        if v:
            d.polygon(cell_poly(proj, i), fill=(200, 30, 30, 60) if v == 0x80 else (230, 200, 0, 80))
    for cells_, fill in sets:
        for i in cells_:
            d.polygon(cell_poly(proj, i), fill=fill, outline=fill[:3] + (255,))
    a = np.asarray(Image.alpha_composite(im, over)).copy()
    if outline is not None:
        o = outline > 0.5
        a[o & ~(np.roll(o, 1, 0) & np.roll(o, -1, 0) & np.roll(o, 1, 1) & np.roll(o, -1, 1))] = (0, 255, 255, 255)
    pts = [((ex["spawn_x"], 0, ex["spawn_z"]), (0, 255, 255, 255)) for ex in SCR["entities"]["exits"][:4]]
    pts.append(((SCR["entities"]["npcs"][0]["x"], 0, SCR["entities"]["npcs"][0]["z"]), (255, 0, 255, 255)))
    for P, col in pts:
        q = proj(P)
        a[int(q[1]) - 3:int(q[1]) + 4, int(q[0]) - 3:int(q[0]) + 4] = col
    im = Image.fromarray(a)
    d = ImageDraw.Draw(im)
    lines = label.split("\n")
    for k, line in enumerate(lines):
        d.text((8, H - 14 * (len(lines) - k) - 4), line, fill=(255, 255, 0, 255), stroke_width=2,
               stroke_fill=(0, 0, 0, 255))
    return im.convert("RGB")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    opts = sys.argv[1:] or ["A", "B", "C"]
    l1, l4c = D.read_dir(C.OUT / "look1")[3], D.read_dir(C.OUT / "look4")[3]
    l4 = json.loads((C.OUT / "look4" / "look.json").read_text(encoding="utf-8"))
    crater4 = set(l4["blocked"]) | set(l4["rim"]) | set(l4["ring"])
    tower = set(json.loads((C.OUT / "look1" / "look.json").read_text(encoding="utf-8"))["blocked"])
    marks = {f"arrival {k}": D.cell_at(ex["spawn_x"], ex["spawn_z"]) for k, ex in
             enumerate(SCR["entities"]["exits"][:4])}
    marks["NPC 0 (Jijimon)"] = D.cell_at(SCR["entities"]["npcs"][0]["x"], SCR["entities"]["npcs"][0]["z"])
    report, panels, tiles = {}, [], []
    for o in opts:
        fin, alpha, info, fp, dp, dn = compose(o, "finished")
        save(fin, OUT / f"{o}_finished_look1_day.png")
        con, alpha0, info0, *_ = compose(o, "construction")
        save(con, OUT / f"{o}_construction_look0_day.png")
        nig, *_ = compose(o, "finished", "night")
        save(nig, OUT / f"{o}_finished_look1_night.png")
        l4img, *_ = compose(o, "finished", n=4)
        save(l4img, OUT / f"{o}_finished_look4_day.png")
        box = (0, 0, 300, 190)
        crop = [Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).crop(box) for a in (fin, con)]
        cl = Image.new("RGB", (2 * 2 * box[2] + 8, 2 * box[3]), (20, 20, 20))
        for k, c_ in enumerate(crop):
            cl.paste(c_.resize((2 * box[2], 2 * box[3]), Image.LANCZOS), (k * (2 * box[2] + 8), 0))
        cl.save(OUT / f"{o}_closeup_2x.png")
        solid = np.maximum(info["solid"], info0["solid"])       # look 0's scaffold and props hide cells too
        blocked, door, appr = cells(solid, fp, dp, dn)
        everything = set(blocked + door + appr)
        opened = [i for i in door + appr if l1[i] != 0]
        lost = [i for i in blocked if l1[i] == 0]
        hits = {"crater_look4": sorted(crater4 & everything), "tower": sorted(tower & everything),
                "triggers_look1": sorted(i for i in everything if l1[i] not in (0, 0x80))}
        mine = np.array([(i % D.GRID, i // D.GRID) for i in blocked + door])
        near = {k: round(float(np.min(np.hypot(mine[:, 0] - c[0], mine[:, 1] - c[1]))), 1) for k, c in marks.items()}
        dpic = CAM.project(np.array([[dp[0], 0.0, dp[1]]]))
        report[o] = {"name": info["name"], "door_world": [round(float(v)) for v in dp],
                     "door_picture": [round(float(dpic[0][0]), 1), round(float(dpic[1][0]), 1)],
                     "door_cells": door, "approach_cells": appr, "blocked_cells": blocked,
                     "walkable_cells_lost": len(lost), "blocked_cells_opened": len(opened), "conflicts": hits,
                     "cells_to_nearest": near}
        print(o, info["name"], "door", report[o]["door_world"], report[o]["door_picture"], len(door), "door cells,",
              len(blocked), "blocked (", len(lost), "walkable now ), opened", len(opened), "; conflicts",
              {k: len(v) for k, v in hits.items()}, near)
        panels.append(spot_panel(fin, l1, [(blocked, (255, 40, 40, 110)), (appr, (60, 220, 90, 130)),
                                           (door, (255, 220, 0, 190))],
                                 f"{o}: {info['name']} (look 1)\nnew: blocked red, door step-on yellow, approach "
                                 f"green; door at world {tuple(report[o]['door_world'])}\nfaint: the look's own "
                                 f"collision (red blocked, yellow triggers); cyan arrivals, magenta Jijimon", solid))
        tiles.append([Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).crop((0, 0, 400, 250))
                      for a in (fin, con, nig, l4img)])
    (OUT / "cells.json").write_text(json.dumps(report) + "\n", encoding="utf-8")
    cols = ((255, 60, 60, 90), (60, 160, 255, 90), (255, 160, 0, 90))
    allc = [(report[o]["blocked_cells"] + report[o]["door_cells"], col) for o, col in zip(opts, cols)]
    panels.append(spot_panel(look(4), l4c, allc, "look 4 (biggest crater; its rim / touch cells faint yellow):\n"
                             + ", ".join(f"{o} {c}" for o, c in zip(opts, ("red", "blue", "orange")))
                             + " = each option's blocked + door cells (one spot, they overlap)"))
    while len(panels) % 2:
        panels.append(Image.new("RGB", (W, H)))
    sp = Image.new("RGB", (2 * W + 6, (len(panels) // 2) * (H + 6)), (0, 0, 0))
    for k, pnl in enumerate(panels):
        sp.paste(pnl, ((k % 2) * (W + 6), (k // 2) * (H + 6)))
    sp.save(OUT / "spots.png")
    heads = ["finished (look 1, day)", "under construction (look 0, day)", "finished (look 1, night)",
             "finished in look 4 (day; graded as the base-recipe route would)"]
    tw, th, hh = 400, 250, 22
    sheet = Image.new("RGB", (4 * (tw + 6), hh + len(tiles) * (th + hh + 6)), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    for j, h in enumerate(heads):
        d.text((j * (tw + 6) + 6, 5), h, fill=(255, 255, 255))
    for i, (o, row) in enumerate(zip(opts, tiles)):
        y = hh + i * (th + hh + 6)
        d.text((6, y + 4), f"{o}: {report[o]['name']}", fill=(255, 230, 0))
        for j, t_ in enumerate(row):
            sheet.paste(t_, (j * (tw + 6), y + hh))
    sheet.save(OUT / "00_sheet.png")


if __name__ == "__main__":
    main()
