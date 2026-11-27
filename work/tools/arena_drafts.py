# Rough drafts of the Battle Tower's arena touched by the rift, drawn through BTOWER's camera: A dark steel, rift-coloured lamps and a crowd of glowing eyes; B glowing plate seams over a circuit floor; C a crack across the ring that opens into a pit; D the ring floating in a data void. Each early (green) and late (10 wins, purple); writes work/out/rift_drafts/arena_<draft>_<stage>.png and arena_sheet.png.
#   python -P -E work/tools/arena_drafts.py [A B C D]      (numpy, scipy, PIL; game art: work/out only)
# Materials come from the arena's own primitives (CLUT and place: floor plates, the ring's side band, fence, lamps,
# their glass and light cones, stands, crowd, rocky ground); the arena is drawn in three passes (material ids, the
# opaque texels, then the see-through glass and cones over the recoloured picture) so the cones light the new floor.
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / "fcs_looks"))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
import arena_stage as A  # noqa: E402
import dw1_map as M  # noqa: E402
import tower_arena as TA  # noqa: E402

OUT = ROOT / "work/out/rift_drafts"
SS = 3
MATS = ["none", "floor", "side", "fence", "lamp", "stands", "crowd", "ground", "steel"]
GREEN, PURPLE = np.array((60.0, 230.0, 110.0)), np.array((150.0, 50.0, 235.0))
STAGES = {"early": dict(light=GREEN, dark=0.62, glow=0.8, board=(4, 16, 10)),
          "late": dict(light=PURPLE, dark=0.36, glow=1.25, board=(14, 4, 24))}
NAMES = {"A": "dark steel, rift lamps, eyes in the crowd", "B": "glowing seams, circuit under the floor",
         "C": "a crack that opens into a pit", "D": "the ring in a data void"}
RING_R, SIDE_H = 3120.0, 400.0


def material(P, tsb, cba, semi, lit):
    if semi:
        return "beam" if lit else "lens"
    if cba == 0x3e20:
        if np.all(P[:, 1] == 0):
            return "floor"
        return "side" if P[:, 1].min() >= 0 else "steel"
    return {0x3e60: "floor", 0x3ea0: "fence", 0x3ee0: "lamp", 0x3f60: "stands", 0x3fa0: "crowd",
            0x3f20: "ground"}.get(cba, "steel")


def setup():
    return A.field_setup(**{k: TA.CAMERA[k] for k in ("pitch", "dist", "proj", "width", "height", "look_z")})


def passes(st, skip, tint_semi):
    """(picture before the glass and cones, material ids, z) at SS, and a function drawing the glass and cones."""
    cam = setup()
    tmd, tim = A.files("T")
    vram = A.vram_of(tim)
    rot, tr, h, w2, h2 = M.camera_matrix(cam)
    rot, tr = np.array(rot), np.array(tr)
    W, H = cam["width"] * M.TILE * SS, cam["height"] * M.TILE * SS
    img, zb = np.zeros((H, W, 3)), np.full((H, W), np.inf)
    ids, zi = np.zeros((H, W, 3)), np.full((H, W), np.inf)
    later = []
    orig = A.texel
    try:
        for P, uv, tsb, cba, semi, lit in A.prims(tmd):
            m = material(P, tsb, cba, semi, lit)
            if m in skip:
                continue
            tris = [(0, 1, 2), (1, 3, 2)] if len(P) == 4 else [(0, 1, 2)]
            if semi:
                later += [(P, uv, tsb, cba, o, m) for o in tris]
                continue
            k = float(MATS.index(m))
            for o in tris:
                A.texel = orig
                A._raster(P, uv, tsb, cba, o, 1.0, rot, tr, h, w2, h2, SS, W, H, vram, img, zb, False)
                A.texel = lambda vr, t, c, u, v, k=k: (np.full((len(u), 3), k), orig(vr, t, c, u, v)[1])
                A._raster(P, uv, tsb, cba, o, 1.0, rot, tr, h, w2, h2, SS, W, H, vram, ids, zi, False)
    finally:
        A.texel = orig

    def glass(pic):
        try:
            for P, uv, tsb, cba, o, m in later:
                A.texel = lambda vr, t, c, u, v, m=m: tint_semi(m, *orig(vr, t, c, u, v))
                A._raster(P, uv, tsb, cba, o, 1.0, rot, tr, h, w2, h2, SS, W, H, vram, pic, zb, True)
        finally:
            A.texel = orig
        return pic
    return img, ids[..., 0].astype(int), zb, glass


def rays():
    """Camera origin and world direction of every SS pixel."""
    cam = setup()
    rot, tr, h, w2, h2 = M.camera_matrix(cam)
    rot, tr = np.array(rot), np.array(tr)
    W, H = cam["width"] * M.TILE * SS, cam["height"] * M.TILE * SS
    gx, gy = np.meshgrid((np.arange(W) + 0.5) / SS, (np.arange(H) + 0.5) / SS)
    d = np.stack([(gx - w2) / h, (gy - h2) / h, np.ones_like(gx)], -1) @ rot
    return -rot.T @ tr, d


def on_plane(o, d, y):
    t = (y - o[1]) / d[..., 1]
    return o[0] + t * d[..., 0], o[2] + t * d[..., 2]


def side_y(o, d):
    """World y where each ray first meets the ring's side (radius RING_R)."""
    a = d[..., 0] ** 2 + d[..., 2] ** 2
    b = 2 * (o[0] * d[..., 0] + o[2] * d[..., 2])
    c = o[0] ** 2 + o[2] ** 2 - RING_R ** 2
    t = (-b - np.sqrt(np.maximum(b * b - 4 * a * c, 0))) / (2 * a)
    return o[1] + t * d[..., 1]


def lum(rgb):
    return rgb @ np.array([0.3, 0.55, 0.15])


def steel(rgb, k):
    return lum(rgb)[..., None] * k * np.array([0.80, 0.86, 1.0])


def circuit():
    import circuit as CI
    Mk, Al, unit = CI.mosaic()
    return Mk, unit


def sample_tiled(tex, unit, x, z, turn=0.0):
    n = tex.shape[0]
    c, s = np.cos(turn), np.sin(turn)
    u, v = x * c - z * s, x * s + z * c
    i = np.floor(u / unit * (n / 4)).astype(int) % n
    j = np.floor(v / unit * (n / 4)).astype(int) % n
    return tex[j, i]


def crack_map(seed, lines, hole=None, cell=10.0, span=3400.0):
    """A top-down crack mask (world grid, cell units a texel) and the distance to it (world units)."""
    rng = np.random.default_rng(seed)
    n = int(2 * span / cell)
    im = Image.new("L", (n, n), 0)
    dr = ImageDraw.Draw(im)

    def g(x, z):
        return ((x + span) / cell, (span - z) / cell)

    for (x0, z0), (x1, z1), w0, w1 in lines:
        pts = [np.array((x0, z0)), np.array((x1, z1))]
        for _ in range(6):   # midpoint displacement: a jagged fissure
            nxt = [pts[0]]
            for a, b in zip(pts, pts[1:]):
                mid = (a + b) / 2
                nrm = np.array((-(b - a)[1], (b - a)[0])) / max(np.linalg.norm(b - a), 1)
                nxt += [mid + nrm * rng.normal(0, 0.18) * np.linalg.norm(b - a), b]
            pts = nxt
        for k, (a, b) in enumerate(zip(pts, pts[1:])):
            w = (w0 + (w1 - w0) * k / (len(pts) - 1)) / cell
            dr.line([g(*a), g(*b)], fill=255, width=max(1, int(round(w))))
    if hole is not None:
        R0, amp = hole
        th = np.linspace(0, 2 * np.pi, 180, endpoint=False)
        r = R0 * (1 + amp * sum(rng.normal(0, 1) * np.cos(k * th + rng.uniform(0, 6.3)) / k for k in range(2, 9)))
        hi = Image.new("L", (n, n), 0)
        ImageDraw.Draw(hi).polygon([g(x, z) for x, z in zip(r * np.cos(th), r * np.sin(th))], fill=255)
        im.paste(255, mask=hi)
    m = np.asarray(im) > 0
    dist = ndi.distance_transform_edt(~m) * cell
    return m, dist, span, cell, (np.asarray(hi) > 0 if hole is not None else None)


def look_up(grid, span, cell, x, z):
    n = grid.shape[0]
    i = np.clip(((x + span) / cell).astype(int), 0, n - 1)
    j = np.clip(((span - z) / cell).astype(int), 0, n - 1)
    return grid[j, i]


def draft(name, stage, eyes=None, exit=None):
    """The draft's picture (1x, RGB). Draft A's eyes in the crowd: with `eyes` (a list) they are left out of the
    picture and listed there instead, (x, y) of each pair's left eye (the right one 3 pixels on) and the light's
    colour times its strength, for the game to draw them (tower_arena.py, g11_eyes_patch_sources.py). `exit`: a
    tower_exit.py variant drawn at the ring's near edge (the way out; None: as before)."""
    st = STAGES[stage]
    L, dark, glow = st["light"], st["dark"], st["glow"]
    skip = {"fence", "crowd", "stands", "ground", "lamp", "lens", "beam"} if name == "D" else set()

    def tint_semi(m, rgb, op):
        if m == "lens":
            return L[None, :] * (0.5 + lum(rgb)[:, None] / 255) * 1.2, op
        return lum(rgb)[:, None] / 255 * L[None, :] * (0.9 if stage == "early" else 1.1), op

    img, ids, zb, glass = passes(st, skip, tint_semi)
    o, d = rays()
    H, W = ids.shape
    E = np.zeros((H, W, 3))                       # light the rift gives off (bloomed at the end)
    mat = {m: ids == MATS.index(m) for m in MATS}
    fx, fz = on_plane(o, d, 0.0)
    fl = mat["floor"]
    out = img.copy()
    out[fl] = steel(img[fl], dark)
    out[mat["side"] | mat["steel"] | mat["lamp"]] = steel(img[mat["side"] | mat["steel"] | mat["lamp"]], dark * 0.8)
    out[mat["fence"]] = steel(img[mat["fence"]], dark * 0.55)
    out[mat["stands"]] = steel(img[mat["stands"]], dark * 0.35)
    out[mat["crowd"]] = steel(img[mat["crowd"]], (0.22 if name == "A" else 0.4) * dark)
    gnd = mat["ground"]
    out[gnd] = lum(img[gnd])[:, None] * dark * 0.5 * np.array([0.95, 0.9, 1.0])
    # the ring's side: a strip of rift light just under the floor's lip
    sy = side_y(o, d)
    strip = mat["side"] & (sy > 35) & (sy < 95)
    E[strip] += L * 0.9 * glow
    E[mat["side"]] += (L * 0.18 * glow * np.exp(-np.abs(sy[mat["side"]] - 65) / 60)[:, None])
    if exit is not None:   # the room's way out at the near edge (tower_exit.py, 2026-11-15; the materials are not touched,
        import tower_exit as TX   # so the crowd's eyes stay where they were)
        TX.draw(exit, o, d, out, E, mat, fx, fz, st, L, glow, dark)

    if name == "B":
        Lo = lum(img)
        seam = ndi.grey_closing(Lo, size=(9, 9)) - Lo
        seam = np.clip((seam - 20) / 22, 0, 1) * fl
        ang = (np.degrees(np.arctan2(fz, fx)) % 360 // 22.5).astype(int)
        rr = np.hypot(fx, fz)
        if stage == "early":   # a few plates have woken up, and the centre
            keep = np.isin(ang, (1, 6, 7, 12)) | (rr < 2050)
            seam = seam * keep * np.clip(1.3 - rr / 3120, 0.3, 1)
        Mk, unit = circuit()
        cg = ndi.gaussian_filter(sample_tiled(Mk, unit * 2.6, fx, fz, 0.3), 1.2)
        cg = np.clip((cg - 0.35) / 0.3, 0, 1) * fl
        under = 0.32 if stage == "early" else 0.24
        if stage == "early":
            cg = cg * np.clip(1.15 - rr / 1800, 0, 1)
        out = out * (1 - (cg * 0.5)[..., None])
        E += cg[..., None] * L * under * glow + seam[..., None] * L * (0.95 if stage == "early" else 0.7) * glow

    if name == "C":
        if stage == "early":
            lines = [((-2950, -900), (300, 250), 45, 30), ((300, 250), (2900, 1100), 30, 14),
                     ((-900, -520), (-1500, -2600), 22, 8), ((900, 500), (1700, -1800), 18, 6)]
            hole = None
        else:
            lines = [((0, 0), (3100 * np.cos(a), 3100 * np.sin(a)), 110, 22) for a in
                     np.radians([18, 75, 140, 200, 255, 320])]
            hole = (1150, 0.10)
        m, dist, span, cell, hm = crack_map(4, lines, hole)
        inside = look_up(m, span, cell, fx, fz) & fl
        dd = look_up(dist, span, cell, fx, fz) * fl
        # the gap: dark walls, the rift's light deep down its middle
        core = np.exp(-(ndi.distance_transform_edt(inside) / (2.0 * SS)) ** -2)
        out[inside] = np.array(st["board"], float)
        E[inside] += L * (0.15 + 0.5 * core[inside, None]) * glow
        lip = fl & ~inside & (dd < 40)
        out[lip] *= 0.4
        E += (fl & ~inside)[..., None] * np.exp(-dd / 90)[..., None] * L * 0.22 * glow
        if hole is not None:   # the pit: its floor the circuit maze 1400 down, walls dark with veins of light
            R0, D = hole[0], 800.0
            ho = look_up(hm, span, cell, fx, fz) & fl
            px, pz = on_plane(o, d, D)
            pit = ho & (np.hypot(px, pz) < R0 * 0.92)
            Mk, unit = circuit()
            cg = sample_tiled(Mk, unit * 1.1, px, pz, 0.6)
            board = np.array(st["board"], float)
            out[pit] = board + cg[pit, None] * L * 0.7
            E[pit] = cg[pit, None] * L * 0.5 * glow + L * 0.08
            wall = ho & ~pit
            # where the ray meets the far wall (a cylinder of radius R0): how deep, and at which angle
            a = d[..., 0] ** 2 + d[..., 2] ** 2
            b = 2 * (fx * d[..., 0] + fz * d[..., 2])
            c = fx ** 2 + fz ** 2 - R0 ** 2
            t = (-b + np.sqrt(np.maximum(b * b - 4 * a * c, 0))) / (2 * a)
            yw = np.clip(t * d[..., 1] / D, 0, 1)
            th = np.arctan2(fz + t * d[..., 2], fx + t * d[..., 0])
            rng = np.random.default_rng(5)
            vein = sum(np.cos(k * th + rng.uniform(0, 6.3) + 2.5 * yw) for k in (23, 37, 51)) / 3
            vein = np.clip((vein - 0.55) / 0.3, 0, 1) * yw
            out[wall] = board * (1.2 + 1.5 * yw[wall, None]) + 10 * (1 - yw[wall, None])
            E[wall] = L * glow * (0.35 * yw[wall, None] ** 3 + 0.5 * vein[wall, None])
            rim = fl & ~ho & (look_up(ndi.distance_transform_edt(~hm) * cell, span, cell, fx, fz) < 60)
            out[rim] *= 0.5
            E[rim] += L * 0.35 * glow

    if name == "D":   # below the ring: the vision's floor of glowing squares, the ring's shadow on it
        gy = 2600.0
        gx_, gz_ = on_plane(o, d, gy)
        ok = (d[..., 1] > 0) & (ids == 0)
        q = np.maximum(np.abs(gx_), np.abs(gz_))
        band = np.mod(q, 900.0)
        lines_ = sum(np.exp(-((band - c) / 14.0) ** 2) for c in (420.0, 470.0, 520.0))
        fade = np.exp(-np.maximum(q - 3000, 0) / 2600)
        shadow = np.clip((np.hypot(gx_, gz_) - 2600) / 900, 0.15, 1)
        g = lines_ * fade * shadow * ok
        out[ok] = np.array(st["board"], float) * 0.6
        E += g[..., None] * L * 0.85 * glow
        E += (ok * shadow * fade * 0.06)[..., None] * L
        # the floor's rim catches the light from below
        rr = np.hypot(fx, fz)
        E += (fl * np.clip((rr - 2700) / 420, 0, 1) ** 2)[..., None] * L * 0.35 * glow

    out = glass(out)
    # down to 1x, then bloom
    def down(a):
        return a.reshape(H // SS, SS, W // SS, SS, -1).mean((1, 3))
    pic, E1 = down(out), down(E)
    ids1 = ids[SS // 2::SS, SS // 2::SS]
    if name == "A":   # eyes in the crowd: pairs of rift light
        rng = np.random.default_rng(7 if stage == "early" else 8)
        cy, cx = np.nonzero(ids1 == MATS.index("crowd"))
        n = len(cy) // (500 if stage == "early" else 160)
        for k in rng.choice(len(cy), n, replace=False):
            y, x = cy[k], cx[k]
            if x + 3 < pic.shape[1] and ids1[y, x + 3] == MATS.index("crowd"):
                if eyes is not None:
                    eyes.append((int(x), int(y), [float(v) for v in L * 1.6]))
                    continue
                E1[y, x] += L * 1.6
                E1[y, x + 3] += L * 1.6
    bright = np.maximum(lum(pic) - 170, 0)[..., None] / 85 * pic
    bloom = ndi.gaussian_filter(E1 + bright * 0.4, (5, 5, 0)) * 0.9 + ndi.gaussian_filter(E1, (1.5, 1.5, 0)) * 0.5
    pic = pic + E1 + bloom
    return np.clip(pic, 0, 255).astype(np.uint8)


def main():
    names = [a for a in sys.argv[1:] if a in NAMES] or list(NAMES)
    OUT.mkdir(parents=True, exist_ok=True)
    tiles = []
    for nm in names:
        for stage in STAGES:
            pic = draft(nm, stage)
            Image.fromarray(pic).save(OUT / f"arena_{nm}_{stage}.png")
            tiles.append((nm, stage, pic))
            print(f"draft {nm} {stage}: {OUT / f'arena_{nm}_{stage}.png'}")
    h, w = tiles[0][2].shape[:2]
    sw, sh = w // 2, h // 2
    sheet = Image.new("RGB", (2 * sw + 6, len(names) * (sh + 6)), (20, 20, 20))
    dr = ImageDraw.Draw(sheet)
    for k, (nm, stage, pic) in enumerate(tiles):
        x, y = (k % 2) * (sw + 6), (k // 2) * (sh + 6)
        sheet.paste(Image.fromarray(pic).resize((sw, sh), Image.LANCZOS), (x, y))
        dr.rectangle((x, y, x + sw, y + 14), fill=(0, 0, 0))
        dr.text((x + 4, y + 2), f"{nm}: {NAMES[nm]} ({'early, green' if stage == 'early' else '10 wins, purple'})",
                fill=(255, 230, 120))
    sheet.save(OUT / "arena_sheet.png")
    print("sheet:", OUT / "arena_sheet.png")


if __name__ == "__main__":
    main()
