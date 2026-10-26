# Cuts a dirt path through the hedge at the bottom of File City's market (all 24 versions, screens 180-203) down to File City South, and writes each version's edited picture and the opened cells for the disc build.
#   python -P -E work/tools/market_gate.py      (numpy, PIL; writes work/out/market_gate/s<n>/: game art, never in git)
# The user (2026-10-18): "make an actual entrance to the new area in file city. Currently we run into a wall of trees".
# Until now the market's exit 7 (g9 link) was two invisible rows at the plaza's bottom edge, in front of the hedge.
# Here, from the plaza's bottom-left hedge to the arena's corner post (the arena stands in 12 of the 24 versions), the
# water-tap block (a low concrete slab with two pipes) taken away (the user: "even wider. Maybe remove the metal box?")
# and the hedge opened over collision columns 36-48 (rows 84-86 were wall): a worn dirt path from the plaza's paving
# down off the bottom of the picture, grass at its sides, the hedge's cut edges ragged and shading the ground.
# The path is composed once in the empty market's (180's) colours: dirt and grass copied from its own ground (a dirt
# patch at the bottom right, the grass by the manhole), mixed by an ordered dither, shaded in RGB; then every version
# gets it in its own palettes (the nearest of the colours it already uses, over day, dusk and night together), and
# only where its picture is the empty market's (a building in front, like the arena post, stays).
# The hedge is also drawn a second time, in front of the characters: overlay pieces (the map's objects, 8-bit cut-outs
# of the background in the map palette, at the same pixels). Where the picture changed they turn transparent (index 0
# is 0x0000 in every palette) over the opened ground and take the new colours where hedge stays (its shaded cut ends);
# without that the old hedge still covered the path in the game (the user: "the path isn't visible").
# Per version: background.png / screen.json / collision.png / images (a dw1_map folder: map_view.py shows it) and gate.json:
# the retail picture's hash (the build refuses art made from another picture) and the cells opened (walkable).
# g9_maps.py lays them over the retail screen through the link's "art" (work/maps/file_city_south.json).
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / "fcs_looks"))
import numpy as np  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
import common as C  # noqa: E402
import dw1_map as M  # noqa: E402
import map_kitbash as K  # noqa: E402
from fit import SCALE, nearest, palettes_rgb  # noqa: E402
from tim import Tim  # noqa: E402

OUT = ROOT / "work/out/market_gate"
SCREENS = range(180, 204)
EMPTY = 180
COLS, ROWS = range(36, 49), (84, 85, 86)  # the opening's columns and its bottom rows; rows 85-86 become exit 7 (the g9
                                         # link). Row 86 is below the picture, but a blocked cell there would stop the
                                         # Tamer a body radius (~111 units: map_collision.c) short of row 85
OPEN_ROWS = range(80, 87)                # blocked cells of these rows under the new ground are opened
BOX_X1, BOX_TOP = 312.0, 556.0          # the tap block: right edge and top, its pipes included (picture pixels);
                                         # the opening starts
                                         # at its top left of BOX_X1, at the hedge line right of it
WIDEN = 7.0                              # the path's picture outline reaches this far past the cells (pixels)
TONGUE = 12.0                            # the dirt reaches about this far up over the plaza's paving (pixels)
BARE = 14                                # bare ground this close beside the opening goes over to it (pixels)
DIRT_SRC = (552, 500, 612, 536)          # 180: worn dirt at the plaza's bottom right (x0, y0, x1, y1)
GRASS_SRC = (596, 562, 656, 586)         # 180: the lawn right of the manhole
SAME = 40                                # a version's pixel within this (day RGB, any channel) of the empty
                                         # market's is the same ground (the 184-203 palettes differ a little)
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], np.float64) / 16 + 1 / 32


def tiled(src, h, w, oy=0, ox=0):
    """src (sh, sw) tiled over (h, w) by mirroring (no seams), starting at offset oy, ox."""
    sh, sw = src.shape[:2]
    yy = np.arange(h)[:, None] + oy
    xx = np.arange(w)[None, :] + ox
    yy = np.where((yy // sh) % 2 == 0, yy % sh, sh - 1 - yy % sh)
    xx = np.where((xx // sw) % 2 == 0, xx % sw, sw - 1 - xx % sw)
    return src[yy, xx]


def bombed(src, h, w, seed, cell=16.0):
    """src (sh, sw) laid over (h, w) in irregular cells (jittered grid, nearest centre), each a crop of src at a
    random offset, unmirrored: no repeat shapes (a mirrored tiling makes diamonds), no blur (index pictures)."""
    rng = np.random.default_rng(seed)
    sh, sw = src.shape[:2]
    ny, nx = int(h / cell) + 2, int(w / cell) + 2
    cy = (np.arange(ny)[:, None] + rng.uniform(0.15, 0.85, (ny, nx))) * cell
    cx = (np.arange(nx)[None, :] + rng.uniform(0.15, 0.85, (ny, nx))) * cell
    r = int(cell * 0.9)
    oy = rng.integers(r, max(r + 1, sh - r), (ny, nx))
    ox = rng.integers(r, max(r + 1, sw - r), (ny, nx))
    yy, xx = np.mgrid[0:h, 0:w]
    gi, gj = (yy / cell).astype(int), (xx / cell).astype(int)
    best = np.full((h, w), np.inf)
    by, bx = np.zeros((h, w), int), np.zeros((h, w), int)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            i, j = np.clip(gi + di, 0, ny - 1), np.clip(gj + dj, 0, nx - 1)
            d = (yy - cy[i, j]) ** 2 + (xx - cx[i, j]) ** 2
            m = d < best
            best[m] = d[m]
            by[m], bx[m] = i[m], j[m]
    sy = np.clip(oy[by, bx] + (yy - cy[by, bx]).astype(int), 0, sh - 1)
    sx = np.clip(ox[by, bx] + (xx - cx[by, bx]).astype(int), 0, sw - 1)
    return src[sy, sx]


def gap_shape(setup, H, W):
    """(gap mask: the opened ground, path: 0..1 dirt share, edge distance in pixels) over the picture."""
    proj = M.camera(setup)
    gy, gx = np.mgrid[0:H, 0:W].astype(np.float64)
    # the opened cells' outer corners, row by row: left and right edge of the opening per picture row
    pts_l, pts_r = [], []
    for tz in (ROWS[0] - 1,) + ROWS:
        a = proj(M.cell_corners(COLS[0], tz)[0])
        b = proj(M.cell_corners(COLS[-1], tz)[1])
        pts_l.append(a)
        pts_r.append(b)
    ys = np.array([p[1] for p in pts_l])
    xl = np.interp(gy, ys, [p[0] for p in pts_l]) - WIDEN
    xr = np.interp(gy, ys, [p[0] for p in pts_r]) + WIDEN
    rag = (C.value_noise2(gx, gy, 7, 9.0) - 0.5) * 16 + (C.value_noise2(gx, gy, 8, 3.0) - 0.5) * 5   # leafy ends
    top = ys[0] - 4 + (BOX_TOP - (ys[0] - 4)) * C.smoothstep(BOX_X1 + 14, BOX_X1 - 14, gx)   # per column
    top = top + (C.value_noise2(gx, gy * 0, 15, 22.0) - 0.5) * 16                 # an undulating edge on the paving
    inside = (gx > xl + rag) & (gx < xr - rag) & (gy > top + rag * 0.5)
    edge = np.minimum(gx - xl - rag, xr - rag - gx)
    # the dirt down the middle: a bit narrower than the opening, its edge broken up
    mid = (xl + xr) / 2 + (C.value_noise2(gx, gy, 9, 30.0) - 0.5) * 16
    half = (xr - xl) / 2 * 0.62                                        # grass shoulders either side
    wob = (C.value_noise2(gx, gy, 10, 7.0) - 0.5) * 16 + (C.value_noise2(gx, gy, 16, 2.5) - 0.5) * 6
    path = C.smoothstep(half + 4, half - 4, np.abs(gx - mid) + wob)
    # the path's start on the plaza: worn dirt reaching up over the paving's edge, narrowing and breaking up into
    # specks towards its end (dithered), its sides ragged
    u = np.clip((top + 4 - gy) / TONGUE, 0, 1.4)                       # 0 at the hedge line, 1 at TONGUE above
    w = half * (0.95 - 0.45 * u) + (C.value_noise2(gx, gy, 11, 4.0) - 0.5) * 8
    thr = np.tile(BAYER, (H // 4 + 1, W // 4 + 1))[:H, :W]
    fade = C.smoothstep(1.25, 0.45, u) * (0.75 + 0.5 * C.value_noise2(gx, gy, 13, 7.0))
    tongue = (gy <= top + 6) & (np.abs(gx - mid) < w) & (fade > thr)
    return inside, path, edge, tongue, top


def compose(scr, idx, hedge):
    """The opened ground in the empty market's colours: (inside mask, 9-D target colours (H, W, 9), the index
    picture it comes from)."""
    H, W = idx.shape
    inside, path, edge, tongue, top = gap_shape(scr["setup"], H, W)
    pals = palettes_rgb(scr["tfs"]["palettes"])                       # (times, 256, 3)
    cls = np.array([K.colour_class(tuple(int(v) for v in c)) for c in pals[0]])[idx]
    # bare ground left beside the opening (the old hedge hid it: a grey notch between the new grass and the lawn,
    # the user's screenshot) goes over to grass too, below the paving's edge
    gy = np.mgrid[0:H, 0:W][0]
    bare = np.isin(cls, ["paving", "dirt", "shade"]) & (gy > top + 4)
    inside |= ndi.binary_dilation(inside, iterations=BARE) & bare
    inside |= tongue                                                  # and the path's start on the plaza
    path = np.where(tongue & ~inside, 1.0, path)
    x0, y0, x1, y1 = DIRT_SRC
    dirt = idx[y0:y1, x0:x1]
    x0, y0, x1, y1 = GRASS_SRC
    grass = idx[y0:y1, x0:x1]
    # two tilings of the dirt at other offsets, switched in patches: one mirrored tiling makes visible diamonds
    gyx = np.mgrid[0:H, 0:W][::-1].astype(np.float64)
    t_d = bombed(dirt, H, W, seed=3)
    t_g = bombed(grass, H, W, seed=4)
    thr = np.tile(BAYER, (H // 4 + 1, W // 4 + 1))[:H, :W]
    # a worn path: dirt, with tufts of grass left standing in it (more towards its edges)
    tufts = C.value_noise2(*np.mgrid[0:H, 0:W][::-1].astype(np.float64), 12, 2.5) > 0.58 + 0.34 * path
    comp = np.where((path > thr) & ~tufts, t_d, t_g)
    T = np.concatenate([pals[t][comp] for t in range(len(pals))], -1)   # (H, W, 3 * times)
    # shade: the cut hedge's shadow on the ground beside it, and its cut ends in shade themselves
    left = hedge & ~inside
    d = ndi.distance_transform_edt(~left)
    shade = 1 - 0.5 * np.exp(-d / 4.0)
    T = T * shade[..., None]
    rim = left & (ndi.distance_transform_edt(~inside) <= 4)
    own = np.concatenate([pals[t][idx] for t in range(len(pals))], -1)
    T[rim] = own[rim] * 0.72
    return inside | rim, T, rim


def cut_overlays(scr, images, idx, edit, keep):
    """The map's overlay pieces over the changed pixels (edit): transparent there, or the picture's new index where
    `keep` (hedge that stays). -> (images, texels changed). Pieces are 8-bit in the map palette (clut -1) at the
    instance's picture position (checked: their texels equal the background's there); a piece drawn by two
    instances would change for both, so that is refused."""
    o = scr["objects"]
    H, W = idx.shape
    tims = {}
    for name in scr["images"]:
        t, _ = Tim.parse(images[name], 0)
        tims[name] = (t, bytearray(t.image))
    users = {}
    for k, inst in enumerate(o["instances"]):
        for f in set(fr for fr in inst["frames"] if 0 <= fr < len(o["sprites"])):
            users.setdefault(f, []).append(k)
    changed = 0
    for k, inst in enumerate(o["instances"]):
        for f in set(fr for fr in inst["frames"] if 0 <= fr < len(o["sprites"])):
            s = o["sprites"][f]
            x0, y0, w, h = inst["x"], inst["y"], s["width"], s["height"]
            ys, xs = slice(max(y0, 0), min(y0 + h, H)), slice(max(x0, 0), min(x0 + w, W))
            if not edit[ys, xs].any():
                continue
            if s["clut"] != -1:
                sys.exit(f"overlay piece {f} over the opening is not in the map palette (clut {s['clut']})")
            if len(users[f]) > 1:
                sys.exit(f"overlay piece {f} over the opening is drawn by instances {users[f]}")
            for py in range(ys.start, ys.stop):
                for px in range(xs.start, xs.stop):
                    if not edit[py, px]:
                        continue
                    u, v = s["tex_x"] % 256 + px - x0, s["tex_y"] % 256 + py - y0
                    wx = 384 + (s["tex_x"] // 256) * 128 + u // 2
                    for t, data in tims.values():
                        rx, ry, rw, rh = t.image_rect
                        if t.pmode == 1 and rx <= wx < rx + rw and ry <= v < ry + rh:
                            off = ((v - ry) * rw + (wx - rx)) * 2 + (u & 1)
                            if data[off] != 0:
                                new = int(idx[py, px]) if keep[py, px] else 0
                                if data[off] != new:
                                    data[off] = new
                                    changed += 1
                            break
    out = dict(images)
    for name, (t, data) in tims.items():
        out[name] = Tim(t.pmode, t.image_rect, bytes(data), t.clut_rect, t.clut, t.flag_bits).build()
    return out, changed


def apply(n, base_scr, base_idx, gate, T9, rim):
    """Version n with the opening laid in where its picture is the empty market's."""
    scr, images, (W, H, bg), coll = M.read_dir(C.screen_dir(n))
    idx = np.frombuffer(bytes(bg), np.uint8).reshape(H, W).copy()
    pals = palettes_rgb(scr["tfs"]["palettes"])
    differs = np.abs(pals[0][idx] - palettes_rgb(base_scr["tfs"]["palettes"])[0][base_idx]).max(-1) > SAME
    same = ~ndi.binary_opening(differs, iterations=2)                 # a building is more than a few pixels
    edit = gate & ndi.binary_erosion(same, iterations=2, border_value=1)
    # the tap block is the same in every version (no building near it), but its dark pipes differ by more than SAME
    # between the palette sets: its whole area goes
    yy, xx = np.mgrid[0:H, 0:W]
    edit |= gate & (xx < BOX_X1 + 6) & (yy > BOX_TOP - 10)
    used = np.unique(idx)
    P = np.concatenate([pals[t][used] for t in range(len(pals))], -1)
    scale = SCALE[:P.shape[1]]
    lab, _ = nearest(T9[edit] * scale, P * scale)
    idx[edit] = used[lab]
    images, ovl = cut_overlays(scr, images, idx, edit, rim)
    coll = bytearray(coll)
    opened = []
    proj = M.camera(scr["setup"])
    for tz in OPEN_ROWS:      # blocked cells whose centre is on the new ground; below the picture: under an opened one
        for tx in COLS:
            i = tz * M.GRID + tx
            if coll[i] != 0x80:
                continue
            q = proj(M.cell_centre(tx, tz))
            if q and 0 <= q[0] < W and 0 <= q[1] < H:
                ok = bool(edit[int(q[1]), int(q[0])])
            else:
                ok = (i - M.GRID) in opened
            if ok:
                coll[i] = 0
                opened.append(i)
    d = OUT / f"s{n}"
    M.write_dir(d, scr, images, (W, H, idx.tobytes()), bytes(coll))
    base_hash = K.look_base_hash(scr, (W, H, bg))
    (d / "gate.json").write_text(json.dumps({
        "note": f"market version {n}: the hedge opened at the bottom middle (work/tools/market_gate.py)",
        "base": base_hash, "opened": opened, "pixels": int(edit.sum()), "overlay_texels": ovl,
        "images": True}) + "\n", encoding="utf-8")
    return int(edit.sum()), int(gate.sum() - edit.sum()), opened, ovl


def main():
    scr, _, (W, H, bg), _ = M.read_dir(C.screen_dir(EMPTY))
    idx = np.frombuffer(bytes(bg), np.uint8).reshape(H, W)
    pal0 = palettes_rgb(scr["tfs"]["palettes"])[0]
    cls = np.array([K.colour_class(tuple(int(v) for v in c)) for c in pal0])[idx]
    hedge = cls == "trees"
    gate, T9, rim = compose(scr, idx, hedge)
    for n in SCREENS:
        done, kept, opened, ovl = apply(n, scr, idx, gate, T9, rim)
        print(f"screen {n}: {done} pixels opened, {kept} kept (a building in front); cells opened {len(opened)}; "
              f"{ovl} overlay texels cut")
    # a preview of the empty market's bottom, before | after (2x)
    from PIL import Image
    pal = np.array([M.ps1_rgb(c) for c in scr["tfs"]["palettes"][0]], np.uint8)
    for n, name in ((EMPTY, "preview_180.png"), (184, "preview_184.png")):
        s2, _, (W2, H2, bg2), _ = M.read_dir(OUT / f"s{n}")
        a = np.array([M.ps1_rgb(c) for c in s2["tfs"]["palettes"][0]], np.uint8)
        s0, _, (_, _, bg0), _ = M.read_dir(C.screen_dir(n))
        before = a[np.frombuffer(bytes(bg0), np.uint8).reshape(H2, W2)][480:640, 100:480]
        after = a[np.frombuffer(bytes(bg2), np.uint8).reshape(H2, W2)][480:640, 100:480]
        im = Image.fromarray(np.concatenate([before, np.zeros((160, 6, 3), np.uint8), after], 1))
        im.resize((im.width * 2, im.height * 2), Image.NEAREST).save(OUT / name)
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
