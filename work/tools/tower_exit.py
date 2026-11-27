# The Battle Tower room's way out (the user, 2026-11-15: "Battletower needs an exit at south of the building ... I'm talking visual"): ray-traced exit drafts at the ring's near edge (A a lit stairway down off the ring between two lamp posts, B a lit gate frame, C a glowing exit plate with arrows), drawn into arena_drafts.py draft A (green / purple) through its own camera; tower_arena.py uses EXIT.
#   python -P -E work/tools/tower_exit.py [A B C]   -> draft sheet in work/out/tower_exit_20261115/drafts/ (game art)
# World: x right, z into the room, y down (the ring's floor y = 0, the ground y = 400 at its foot, radius 3120). Every
# variant has the plate on the floor at the edge (|x| <= PLATE_W, z from PLATE_Z0 to the edge): its cells are the
# step-on 52 (tower_arena.py), so what lights up is exactly where the Tamer walks to leave. Materials follow draft A:
# dark steel (a steel value times the stage's darkness, blue-grey), the rift's light (green / purple) as emission,
# which draft A then blooms.
import sys
from pathlib import Path

import numpy as np

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
OUT = ROOT / "work/out/tower_exit_20261115/drafts"
EXIT = "A"                          # the pick (see the notes): the stairway
RING_R, GROUND_Y = 3120.0, 400.0
PLATE_W, PLATE_Z0 = 230.0, -2790.0  # the plate (step-on 52): |x| <= 230, z from -2790 to the edge
STAIR_W, RISE, RUN, STEPS = 250.0, 80.0, 110.0, 5
POST_X, POST_Z, POST_HW, POST_H = 330.0, -3055.0, 36.0, 320.0
TINT = np.array([0.80, 0.86, 1.0])


def _hash_noise(x, z, scale):
    """A smooth value noise in world units (steel grain)."""
    xi, zi = np.floor(x / scale), np.floor(z / scale)
    fx, fz = x / scale - xi, z / scale - zi
    def h(a, b):
        v = np.sin(a * 127.1 + b * 311.7) * 43758.5453
        return v - np.floor(v)
    a, b, c, d = h(xi, zi), h(xi + 1, zi), h(xi, zi + 1), h(xi + 1, zi + 1)
    ux, uz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
    return a * (1 - ux) * (1 - uz) + b * ux * (1 - uz) + c * (1 - ux) * uz + d * ux * uz


def _box(o, d, lo, hi):
    """Slab test of an axis-aligned box: (t of the first hit or inf, the axis of the face hit (0 x, 1 y, 2 z))."""
    with np.errstate(divide="ignore", invalid="ignore"):
        inv = 1.0 / d
        t0 = (np.asarray(lo) - o) * inv
        t1 = (np.asarray(hi) - o) * inv
    tmin, tmax = np.minimum(t0, t1), np.maximum(t0, t1)
    tn = tmin.max(-1)
    axis = tmin.argmax(-1)
    tf = tmax.min(-1)
    hit = (tn <= tf) & (tf > 0)
    return np.where(hit, tn, np.inf), axis


def boxes(variant):
    """[(lo, hi, material)] of the variant's solid parts (outside the ring or standing on its floor)."""
    out = []
    if variant == "A":
        for k in range(1, STEPS + 1):        # the steps: each a block from its tread down to the ground
            z1 = -RING_R - (k - 1) * RUN + 1.0
            out.append(((-STAIR_W, k * RISE, z1 - RUN), (STAIR_W, GROUND_Y + 200, z1), f"step{k}"))
        for s in (-1, 1):
            cx = s * POST_X
            out.append(((cx - POST_HW, -POST_H, POST_Z - POST_HW), (cx + POST_HW, 0.0, POST_Z + POST_HW), "post"))
    if variant == "B":
        for s in (-1, 1):
            cx = s * 300.0
            out.append(((cx - 40, -600.0, -3110.0), (cx + 40, 0.0, -3030.0), "gate"))
        out.append(((-340.0, -640.0, -3110.0), (340.0, -560.0, -3030.0), "lintel"))
    return out


def draw(variant, o, d, out, E, mat, fx, fz, st, L, glow, dark):
    """Draw the exit into draft A's picture at its supersampled size: out (colour) and E (light) in place."""
    H, W = out.shape[:2]
    fl = mat["floor"]
    # the plate on the floor at the edge (every variant): a darker inset, a lit rim, arrows pointing out (-z)
    inp = fl & (np.abs(fx) <= PLATE_W) & (fz <= PLATE_Z0) & (np.hypot(fx, fz) <= RING_R - 4)
    out[inp] *= 0.72
    rim = inp & ((np.abs(fx) > PLATE_W - 16) | (fz > PLATE_Z0 - 16))
    E[rim] += L * 0.75 * glow
    n_chev = 3 if variant == "C" else 2
    for k in range(n_chev):              # chevrons: a V opening into the room, its point towards the edge
        zc = -2880.0 - k * 95.0 if variant != "C" else -2850.0 - k * 85.0
        arm = np.abs(np.abs(fx) * 0.8 - (fz - zc))   # the V: |x| * 0.8 = z - zc
        chev = inp & (arm < 20) & (np.abs(fx) < 120) & (fz > zc - 4) & (fz < zc + 110)
        E[chev] += L * (0.65 if variant != "C" else 0.95) * glow
    # the ring's side: where the ray meets it and at which x (the light strip runs at y 35-95 there)
    a = d[..., 0] ** 2 + d[..., 2] ** 2
    b = 2 * (o[0] * d[..., 0] + o[2] * d[..., 2])
    c = o[0] ** 2 + o[2] ** 2 - RING_R ** 2
    t = (-b - np.sqrt(np.maximum(b * b - 4 * a * c, 0))) / (2 * a)
    sx, sy = o[0] + t * d[..., 0], o[1] + t * d[..., 1]
    side = mat["side"]
    if variant == "A":                   # a break in the strip where the stairway leaves the ring
        brk = side & (np.abs(sx) <= STAIR_W + 6)
        E[brk] *= 0.12
        E[brk & (sy < 14)] += L * 0.8 * glow    # the lip above the first step catches the light
    if variant == "C":                   # the strip brightens under the plate, with dark notches either side
        E[side & (np.abs(sx) <= PLATE_W) & (sy > 30) & (sy < 100)] *= 1.9
        E[side & (np.abs(np.abs(sx) - PLATE_W - 14) < 12)] *= 0.1
    # the solid parts
    parts = boxes(variant)
    if not parts:
        return
    best = np.full((H, W), np.inf)
    which = np.full((H, W), -1)
    axis = np.zeros((H, W), int)
    for k, (lo, hi, m) in enumerate(parts):
        tk, ak = _box(o, d, lo, hi)
        closer = tk < best
        best[closer], which[closer], axis[closer] = tk[closer], k, ak[closer]
    hit = np.isfinite(best)
    P = o + np.where(hit, best, 0.0)[..., None] * d          # (misses: the camera's own point, unused)
    px, py, pz = P[..., 0], P[..., 1], P[..., 2]
    grain = 0.85 + 0.3 * _hash_noise(px + py * 0.7, pz + py * 0.3, 60.0)
    for k, (lo, hi, m) in enumerate(parts):
        s = hit & (which == k)
        if not s.any():
            continue
        ax = axis[s]
        face = np.where(ax == 1, 1.0, np.where(ax == 2, 0.62, 0.48))   # top, front, side
        base = 105.0 * grain[s] * face * dark
        col = base[:, None] * TINT
        out[s] = col
        if m.startswith("step"):
            kk = int(m[4:])
            z_front = lo[2]
            nose = (ax == 1) & (pz[s] - z_front < 16)                  # the tread's front edge glows
            e = np.zeros((int(s.sum()), 3))
            e[nose] += L * 0.85 * glow
            e[ax == 2] += L * 0.10 * glow * np.exp(-(py[s][ax == 2] - kk * RISE) / 60.0)[:, None]
            for sx_ in (-POST_X, POST_X):                              # the posts' lamps light the top steps
                r2 = (px[s] - sx_) ** 2 + (pz[s] - POST_Z) ** 2
                e += L * 0.35 * glow * np.exp(-r2 / (2 * 260.0 ** 2))[:, None] * (ax == 1)[:, None]
            E[s] += e
        if m == "post":                  # its lamp: the top 40 glows; the post itself lit by it from above
            cap = py[s] < -POST_H + 40
            idx = np.flatnonzero(s.ravel())
            out.reshape(-1, 3)[idx] *= 1.5
            E.reshape(-1, 3)[idx] += L * 0.12 * glow * np.exp(-(py[s] + POST_H) / 140.0)[:, None]
            E.reshape(-1, 3)[idx[cap]] += L * 1.15 * glow
        if m in ("gate", "lintel"):
            inner = (ax == 0) | ((m == "lintel") & (ax == 1))
            if m == "gate":
                edge = (np.abs(np.abs(px[s]) - 260.0) < 14) & (ax == 2)
            else:
                edge = (np.abs(py[s] + 560.0) < 14) & (ax == 2)
            idx = np.flatnonzero(s.ravel())
            E.reshape(-1, 3)[idx[edge]] += L * 0.9 * glow
            E.reshape(-1, 3)[idx[inner]] += L * 0.25 * glow
    # the posts' light pools on the floor
    if variant == "A":
        for sx_ in (-POST_X, POST_X):
            r2 = (fx - sx_) ** 2 + (fz - POST_Z) ** 2
            E[fl] += L * 0.28 * glow * np.exp(-r2[fl] / (2 * 220.0 ** 2))[:, None]


def main():
    sys.path.insert(0, str(TOOLS))
    import arena_drafts as AD
    from PIL import Image, ImageDraw
    vs = [a for a in sys.argv[1:] if a in "ABC" and a] or ["A", "B", "C"]
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for stage in ("early", "late"):
        row = [("now", AD.draft("A", stage, []))]
        for v in vs:
            row.append((v, AD.draft("A", stage, [], exit=v)))
        rows.append((stage, row))
    names = {"now": "today (no exit drawn)", "A": "A: a lit stairway down off the ring, lamp posts",
             "B": "B: a lit gate frame", "C": "C: a glowing exit plate, arrows"}
    crop = (180, 340, 460, 512)                  # the near edge, shown at 2x
    cw, ch = (crop[2] - crop[0]) * 2, (crop[3] - crop[1]) * 2
    sheet = Image.new("RGB", (len(rows[0][1]) * (cw + 6), 2 * (ch + 22)), (16, 16, 16))
    dr = ImageDraw.Draw(sheet)
    for r, (stage, row) in enumerate(rows):
        for k, (v, pic) in enumerate(row):
            im = Image.fromarray(pic)
            im.save(OUT / f"exit_{v}_{stage}.png")
            x, y = k * (cw + 6), r * (ch + 22)
            sheet.paste(im.crop(crop).resize((cw, ch), Image.NEAREST), (x, y + 18))
            dr.text((x + 4, y + 4), f"{names[v]} ({'green' if stage == 'early' else 'purple, 9+ wins'}); 2x",
                    fill=(255, 230, 120))
    sheet.save(OUT / "exit_drafts_2x.png")
    print("sheet:", OUT / "exit_drafts_2x.png")


if __name__ == "__main__":
    main()
