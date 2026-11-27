# Builds a new screen from pieces of retail ones (a recipe of picture rectangles on one screen's camera and palettes): background, collision carried over from each piece's source, plus walls, floor, trigger spots and arrival points given in picture coordinates; writes a dw1_map folder and a preview.
#   python map_kitbash.py <recipe.json> <out folder> [--disc PATH] [--preview out.png]
# Recipe (picture coordinates are pixels of the new background, x right, y down):
#   {"base": 180, "flip": true,                    camera, palettes, size and screen row from this retail screen;
#                                                  flip mirrors its picture (a yaw-0 camera sees a mirrored world)
#    "paste": [{"from": 180, "src": [x, y, w, h], "to": [x, y], "flip": false, "skip": [0],
#               "classes": ["trees", "grass"], "feather": 8, "poly": [[x, y], ...]}],
#                                                  pieces over it, in order. skip: palette indices left out;
#                                                  classes: only these colours (colour_class); feather: a dithered
#                                                  edge this many pixels wide; poly: drawn only inside this outline
#                                                  (new-picture pixels), which is feathered too
#    "imports": [{"from": 9, "src": .., "to": .., "colours": 40, ...}],   pieces of another art set (same fields as
#                                                  paste; classes by the source's colours), laid last: their colours
#                                                  get up to `colours` palette slots the picture leaves unused, the
#                                                  rest the closest colour
#    "walls": [[x, y, w, h]], "floor": [[x, y, w, h]],        cells whose centre is seen there: blocked / walkable
#    "triggers": [{"value": 51, "rect": [x, y, w, h]}],       step-on 51-79, press X 80-109, exits 110-119
#    "arrivals": {"0": [x, y, rotation]},                     where exit n's arrivals stand (0 faces down the screen)
#    "npcs": [{"from": 218, "slot": 0, "at": [x, y], "rotation": 0, "set": {"type": 92}}],   NPC records (copy_npcs)
#    "entry": {"music": 1, ...}}                              screen.json "entry" fields to change
# Every paste and sprite must come from a screen with the base's palettes (same art set; the tool checks it); imports may not.
# A look (a screen variant, g9 "variants") is a recipe {"extends": "<base recipe>", "look": {...}}: the base recipe's
# screen with "art": "<folder>" (picture, palettes and crater cells made beforehand by work/tools/fcs_looks/make.py,
# apply_art) or placeholder changes (apply_look): palettes tinted by colour class, a crater drawn on the ground with
# its collision (blocked inside, press-X rim cells around it).
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
from dw1_disc import iso_files  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BLOCKED = 0x80
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def colour_class(c):
    """'paving' (mid greys), 'shade' (dark greys: shadows under trees), 'dirt' (tans, also the circuit lines), 'grass'
    (light greens), 'trees' (dark greens) or 'other', by the colour of palette 0."""
    import colorsys
    hh, ss, vv = colorsys.rgb_to_hsv(*(v / 255 for v in c))
    if ss < 0.22:
        return "paving" if vv > 0.3 else "shade"
    if 0.04 <= hh < 0.16:
        return "dirt"
    if 0.16 <= hh < 0.45:
        return "grass" if vv > 0.42 else "trees"
    return "other"


def inside(poly, x, y):
    """Point in polygon (even-odd rule)."""
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def edge_distance(poly, x, y):
    """Distance from a point to the polygon's outline."""
    best = float("inf")
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1)))
        best = min(best, ((x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2) ** 0.5)
    return best


def remap_table(src_pals, dst_pals):
    """Each source palette index -> the destination index closest over all the time-of-day palettes together (so day,
    dusk and night stay right); destination colours that are 0 (see-through) are never chosen."""
    k = min(len(src_pals), len(dst_pals))
    src = [[M.ps1_rgb(c) for c in p] for p in src_pals[:k]]
    dst = [[M.ps1_rgb(c) for c in p] for p in dst_pals[:k]]
    ok = [j for j in range(256) if all(dst_pals[t][j] != 0 for t in range(k))]
    table = []
    for i in range(256):
        table.append(min(ok, key=lambda j: sum((src[t][i][c] - dst[t][j][c]) ** 2 for t in range(k) for c in range(3))))
    return table


def import_colours(src_pals, dst_pals, counts, free):
    """Source index -> destination index for a piece of another art set. The free destination slots take, one by one,
    the piece's colour with the most (pixels x error) left, with its own time-of-day variants (dst_pals is changed in
    place); every colour then maps to the closest over all the time-of-day palettes."""
    k = min(len(src_pals), len(dst_pals))
    src = [[M.ps1_rgb(c) for c in p] for p in src_pals[:k]]

    def rgb(j):
        return [M.ps1_rgb(dst_pals[t][j]) for t in range(k)]

    def dist(i, d):
        return sum((src[t][i][c] - d[t][c]) ** 2 for t in range(k) for c in range(3))
    ok = [j for j in range(256) if j not in free and all(dst_pals[t][j] != 0 for t in range(k))]
    best = {i: min((dist(i, rgb(j)), j) for j in ok) for i in counts}
    solid = [i for i in counts if all(src_pals[t][i] != 0 for t in range(k))]   # see-through black: the darkest
    for slot in free:
        if not solid:
            break
        i = max(solid, key=lambda i: counts[i] * best[i][0])
        if best[i][0] == 0:
            break
        for t in range(len(dst_pals)):   # palettes past the source's: its last one
            dst_pals[t][slot] = src_pals[min(t, k - 1)][i]
        d = rgb(slot)
        best = {i2: min(b, (dist(i2, d), slot)) for i2, b in best.items()}
    return [best[i][1] if i in best else 0 for i in range(256)]


def piece_pixels(p, src, w, h, cls):
    """(x, y, source x, source y, source index) of each pixel a piece puts on the new picture: its rectangle, maybe
    mirrored, less skipped indices and colour classes not kept (cls: the source palette's), inside its outline, with
    a dithered (feathered) edge."""
    sw, sh, spx = src
    x0, y0, pw, ph = p["src"]
    tx0, ty0 = p["to"]
    skip, keep, feather = set(p.get("skip", [])), set(p.get("classes", [])), p.get("feather", 0)
    poly = p.get("poly")
    for dy in range(ph):
        for dx in range(pw):
            sx, sy = (x0 + pw - 1 - dx if p.get("flip") else x0 + dx), y0 + dy
            tx, ty = tx0 + dx, ty0 + dy
            if not (0 <= sx < sw and 0 <= sy < sh and 0 <= tx < w and 0 <= ty < h):
                continue
            v = spx[sy * sw + sx]
            if v in skip or (keep and cls[v] not in keep):
                continue
            if poly and not inside(poly, tx + 0.5, ty + 0.5):
                continue
            if feather:   # dithered edges: near the border fewer of the piece's pixels win
                big = 1 << 30   # a side on the picture's border needs no soft edge
                edge = min(dx if tx0 > 0 else big, dy if ty0 > 0 else big,
                           pw - 1 - dx if tx0 + pw < w else big, ph - 1 - dy if ty0 + ph < h else big)
                if poly:
                    edge = min(edge, edge_distance(poly, tx + 0.5, ty + 0.5))
                if edge < feather and BAYER[ty % 4][tx % 4] >= 16 * edge / feather:
                    continue
            yield tx, ty, sx, sy, v


def box_count(mask, w, h, r):
    """For each pixel, how many set pixels lie in the (2r+1)^2 square around it (summed-area table)."""
    S = [0] * ((w + 1) * (h + 1))
    for y in range(h):
        run = 0
        for x in range(w):
            run += mask[y * w + x]
            S[(y + 1) * (w + 1) + x + 1] = S[y * (w + 1) + x + 1] + run
    out = [0] * (w * h)
    for y in range(h):
        y0, y1 = max(0, y - r), min(h, y + r + 1)
        for x in range(w):
            x0, x1 = max(0, x - r), min(w, x + r + 1)
            out[y * w + x] = S[y1 * (w + 1) + x1] - S[y0 * (w + 1) + x1] - S[y1 * (w + 1) + x0] + S[y0 * (w + 1) + x0]
    return out


def floor_mask(px, w, h, cls, classes, close, poly=None, grow=0, min_area=2000):
    """The floor to replace: pixels of the given colour classes, with gaps up to 2 * close pixels wide inside them
    filled (a morphological closing: thin lines and small spots on the floor go too), grown by `grow` pixels into
    anything but trees (the soft edge between floor and its border), optionally inside a polygon."""
    m = [1 if cls[v] in classes else 0 for v in px]
    if min_area:   # only regions of at least min_area pixels: small islands (a cover's grey middle) stay
        seen, keep = bytearray(w * h), bytearray(w * h)
        for start in range(w * h):
            if not m[start] or seen[start]:
                continue
            comp, stack = [], [start]
            seen[start] = 1
            while stack:
                i = stack.pop()
                comp.append(i)
                x, y = i % w, i // w
                for j in ((i - 1) if x else -1, (i + 1) if x < w - 1 else -1, (i - w) if y else -1, (i + w) if y < h - 1 else -1):
                    if j >= 0 and m[j] and not seen[j]:
                        seen[j] = 1
                        stack.append(j)
            if len(comp) >= min_area:
                for i in comp:
                    keep[i] = 1
        m = list(keep)
    base = list(m)
    if close:
        n = (2 * close + 1) ** 2
        grown = [1 if c else 0 for c in box_count(m, w, h, close)]
        m = [1 if c == n else 0 for c in box_count(grown, w, h, close)]
        m = [1 if a or b else 0 for a, b in zip(m, base)]
    if grow:
        near = box_count(m, w, h, grow)
        m = [1 if v or (near[i] and cls[px[i]] != "trees") else 0 for i, v in enumerate(m)]
    if poly:
        m = [v if v and inside(poly, (i % w) + 0.5, (i // w) + 0.5) else 0 for i, v in enumerate(m)]
    return m


def fill_ground(px, w, h, setup, f, src, rng):
    """Re-floors the masked pixels with ground from another screen, through both cameras: each pixel's ground point
    here, moved by a patch's offset, seen through the source's camera. Patches (f['patch'] pixels, overlapping by a
    quarter) pick, of f['tries'] random offsets, the one that best continues what is already laid; overlaps and the
    mask's edge are dithered. src: (setup, pixels, width, height, remap, valid rects in source pixels)."""
    s_setup, spx, sw, sh, remap, rects = src
    ground = M.ground_point(setup)
    sproj = M.camera(s_setup)
    pal = [M.ps1_rgb(c) for c in f["palette0"]]
    P = f.get("patch", 48)
    O = max(4, P // 4)
    step = P - O
    mask = f["mask"]
    feather = f.get("feather", 6)
    xs = [i % w for i, v in enumerate(mask) if v]
    ys = [i // w for i, v in enumerate(mask) if v]
    if not xs:
        return px, 0
    bx0, bx1, by0, by1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
    gp = {}

    def gpt(x, y):
        k = y * w + x
        if k not in gp:
            gp[k] = ground(x + 0.5, y + 0.5)
        return gp[k]

    def sample(x, y, off):
        g = gpt(x, y)
        if g is None:
            return None
        q = sproj((g[0] + off[0], 0, g[1] + off[1]))
        if q is None:
            return None
        sx, sy = int(q[0]), int(q[1])
        if not any(rx <= sx < rx + rw and ry <= sy < ry + rh for rx, ry, rw, rh in rects):
            return None
        return remap[spx[sy * sw + sx]]

    # the source rects' ground centre: offsets are drawn around the difference to the target's ground
    cx, cy = rects[0][0] + rects[0][2] / 2, rects[0][1] + rects[0][3] / 2
    s_ground = M.ground_point(s_setup)
    src_centre = s_ground(cx, cy)
    spread = f.get("spread", 1800)
    work = bytearray(w * h)
    done = bytearray(w * h)
    for py in range(by0, by1, step):
        for qx in range(bx0, bx1, step):
            x1, y1 = min(qx + P, w), min(py + P, h)
            if not any(mask[y * w + x] for y in range(py, y1, 4) for x in range(qx, x1, 4)):
                continue
            g0 = gpt(min(qx + P // 2, w - 1), min(py + P // 2, h - 1))
            if g0 is None:
                continue
            best, best_cost = None, None
            for _ in range(f.get("tries", 24)):
                off = (src_centre[0] - g0[0] + rng.uniform(-spread, spread),
                       src_centre[1] - g0[1] + rng.uniform(-spread / 3, spread / 3))
                corners = [sample(x, y, off) for x, y in ((qx, py), (x1 - 1, py), (qx, y1 - 1), (x1 - 1, y1 - 1),
                                                          ((qx + x1) // 2, (py + y1) // 2))]
                if None in corners:
                    continue
                cost, n = 0, 0
                for y in range(py, y1, 2):
                    for x in range(qx, x1, 2):
                        if done[y * w + x] and (x < qx + O or y < py + O):
                            v = sample(x, y, off)
                            if v is None:
                                cost += 10 ** 6
                                continue
                            a, b = pal[v], pal[work[y * w + x]]
                            cost += (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2
                            n += 1
                cost = cost / n if n else 0
                if best_cost is None or cost < best_cost:
                    best, best_cost = off, cost
            if best is None:
                continue
            for y in range(py, y1):
                for x in range(qx, x1):
                    if done[y * w + x]:   # overlap: the new patch wins further in, dithered
                        edge = min(x - qx if x < qx + O else O, y - py if y < py + O else O)
                        if BAYER[y % 4][x % 4] >= 16 * edge / O:
                            continue
                    v = sample(x, y, best)
                    if v is not None:
                        work[y * w + x] = v
                        done[y * w + x] = 1
    # into the picture: masked pixels, the mask's edge dithered over `feather` pixels
    depth = [0] * (w * h)
    cur = list(mask)
    for d in range(1, feather + 1):
        cur = [1 if c == 9 else 0 for c in box_count(cur, w, h, 1)]
        for i, v in enumerate(cur):
            if v:
                depth[i] = d
    out, changed = bytearray(px), 0
    for i, v in enumerate(mask):
        if v and done[i]:
            x, y = i % w, i // w
            if depth[i] < feather and BAYER[y % 4][x % 4] >= 16 * (depth[i] + 1) / (feather + 1):
                continue
            out[i] = work[i]
            changed += 1
    return out, changed


def sprite_pixels(screen, images, k):
    """(width, height, [map palette index or None per texel]) of overlay sprite k of a screen; only sprites drawn
    with the map's own palette (clut -1: buildMapOverlayPrim's (0, 480)), texels whose colour is 0 are see-through."""
    from tim import Tim
    sp = screen["objects"]["sprites"][k]
    if sp["clut"] != -1:
        raise ValueError(f"sprite {k} uses its own palette (clut {sp['clut']}); only map-palette sprites are pasted")
    page = sp["tex_x"] // 256
    vram_x = 384 + page * 128                         # GetTPage(1, .., ((texX / 256) << 7) + 384, 0)
    pal0 = screen["tfs"]["palettes"][0]
    for data in images.values():
        t, _ = Tim.parse(data, 0)
        x, y, tw, th = t.image_rect
        if t.pmode == 1 and x == vram_x:
            idx, wpx = t.indices(), t.width_px
            u0, v0 = sp["tex_x"] % 256, sp["tex_y"] % 256
            rows = []
            for dy in range(sp["height"]):
                for dx in range(sp["width"]):
                    v = idx[(v0 + dy - y) * wpx + u0 + dx]
                    rows.append(None if pal0[v] == 0 else v)
            return sp["width"], sp["height"], rows
    raise ValueError(f"no 8-bit image at VRAM x {vram_x} for sprite {k}")


def load_screen(disc, files, n, cache):
    if n not in cache:
        e = M.map_entries()[n]
        stem = f"MAP/MAP{n // 15 + 1}/{e['name']}"
        cache[n] = (e,) + M.decode_map(M.read_file(disc, files, stem + ".MAP"), M.read_file(disc, files, stem + ".TFS"))
    return cache[n]


def cells_in(setup, rect):
    """Collision cells whose centre is seen inside the picture rectangle."""
    x, y, w, h = rect
    proj = M.camera(setup)
    out = []
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            q = proj(M.cell_centre(tx, tz))
            if q and x <= q[0] < x + w and y <= q[1] < y + h:
                out.append(tz * M.GRID + tx)
    return out


def copy_npcs(specs, setup, disc, files, cache):
    """NPC records copied from retail screens: {"from": screen, "slot": k} placed at a picture point of this screen
    ("at": [x, y]) or a world point ("pos": [x, z]), facing "rotation" (0 down the screen, 2048 up); "stay" (default)
    makes the record's single waypoint its own place; "set" overrides record fields last (type, script, follow_mode,
    tracking_range, ai_sections, waypoints, stats...)."""
    unproject = M.ground_point(setup)
    out = []
    for n in specs:
        _, sscreen, _, _, _ = load_screen(disc, files, n["from"], cache)
        rec = json.loads(json.dumps(sscreen["entities"]["npcs"][n["slot"]]))
        gx, gz = unproject(*n["at"]) if "at" in n else n["pos"]
        rec.update(x=round(gx), y=0, z=round(gz), rot_y=n.get("rotation", rec["rot_y"]))
        if n.get("stay", True):
            rec["waypoints"] = [[round(gx), 0, round(gz)]]
        rec.update(json.loads(json.dumps(n.get("set", {}))))
        if len(rec["ai_sections"]) != 8 or len(rec["waypoints"]) > 8:
            sys.exit(f"NPC from screen {n['from']} slot {n['slot']}: 8 AI sections and at most 8 waypoints")
        out.append(rec)
    return out


# ---------- looks: placeholder variants of a screen (palette tint, a crater) ----------

def ps1_colour(rgb, stp):
    """A 15-bit PS1 colour from 8-bit RGB (stp: the original's bit 15); never 0 (0 is see-through)."""
    r, g, b = (max(0, min(255, round(v))) >> 3 for v in rgb)
    c = (stp & 0x8000) | (b << 10) | (g << 5) | r
    return c if c & 0x7FFF else (stp & 0x8000) | 0x0421


def tint_colour(c, t):
    """Palette colour c moved towards t["towards"] (RGB) by t["amount"] at its own brightness (night stays dark),
    then scaled by t["dim"]."""
    rgb = M.ps1_rgb(c)
    lum = lambda v: 0.3 * v[0] + 0.59 * v[1] + 0.11 * v[2]  # noqa: E731
    tw = t.get("towards", rgb)
    k = lum(rgb) / max(1.0, lum(tw))
    a, dim = t.get("amount", 0.0), t.get("dim", 1.0)
    return ps1_colour([(rgb[i] * (1 - a) + tw[i] * k * a) * dim for i in range(3)], c)


def nearest_index(pal, rgb):
    """The palette index (not see-through) whose colour is closest to rgb."""
    best, bi = None, 1
    for i, c in enumerate(pal):
        if c == 0:
            continue
        q = M.ps1_rgb(c)
        d = sum((q[k] - rgb[k]) ** 2 for k in range(3))
        if best is None or d < best:
            best, bi = d, i
    return bi


def crack_lines(rng, r_max, branches, step=45):
    """World segments ((x0, z0), (x1, z1)) of cracks from the centre outwards: random walks with side branches."""
    segs = []

    def walk(x, z, ang, length, depth):
        dist = 0
        while dist < length:
            ang += rng.uniform(-0.45, 0.45)
            nx, nz = x + step * math.cos(ang), z + step * math.sin(ang)
            if math.hypot(nx, nz) > r_max:
                break
            segs.append(((x, z), (nx, nz), depth))
            if depth < 2 and rng.random() < 0.18:
                walk(nx, nz, ang + rng.choice([-1, 1]) * rng.uniform(0.5, 1.1), length * 0.45, depth + 1)
            x, z, dist = nx, nz, dist + step
    for k in range(branches):
        walk(0.0, 0.0, 2 * math.pi * k / branches + rng.uniform(-0.3, 0.3), r_max * rng.uniform(0.7, 1.0), 0)
    return segs


def look_base_hash(screen, bg):
    """A base screen's picture and palettes, hashed: look art (fcs_looks/make.py) records the base it was made from."""
    import hashlib
    w, h, px = bg
    return hashlib.sha1(json.dumps([w, h, screen["tfs"]["palettes"]]).encode() + bytes(px)).hexdigest()


def apply_art(screen, images, bg, coll, art):
    """A look whose art was made beforehand (work/tools/fcs_looks/make.py: numpy, so not part of the disc build): its
    folder's picture and palettes replace the base screen's; its crater's cells (look.json) go over the base's
    collision, blocked, press-X rim and step-on ring on walkable cells only (doors, arrivals and paths stay the
    base's), plus its "cells" ({value: [cells]}, the tower's door) and "arrivals" ({exit: [x, z, rotation]}), and
    first its optional "open" (cells made walkable over the base's blocked ones: the library's steps); other
    exits, arrivals and NPCs stay the base's. A zoomed look (look.json "zoom" != 1: the picture shrunk about
    its centre, make.py zoom_screen) also brings its camera's projection distance and picture size (setup
    projection / width / height / tiles, the TFS's tile words); the camera's position stays."""
    d = ROOT / art
    if not (d / "look.json").exists():
        sys.exit(f"look art {art} is missing: make it with python -P -E work/tools/fcs_looks/make.py")
    info = json.loads((d / "look.json").read_text(encoding="utf-8"))
    if info["base"] != look_base_hash(screen, bg):
        sys.exit(f"look art {art} was made from another base picture: remake it with python -P -E "
                 f"work/tools/fcs_looks/make.py")
    ascreen, _, abg, _ = M.read_dir(d)
    zoomed = info.get("zoom", 1.0) != 1.0
    a_s = ascreen["setup"]
    if len(ascreen["tfs"]["palettes"]) != len(screen["tfs"]["palettes"]) or             abg[:2] != ((a_s["width"] * M.TILE, a_s["height"] * M.TILE) if zoomed else bg[:2]) or             (zoomed and a_s["view"] != screen["setup"]["view"]):
        sys.exit(f"look art {art}: picture size, camera or palette count differs from the base")
    coll = bytearray(coll)
    rim = info.get("rim_value", 90)
    ring = info.get("ring_value", 60)
    n = [0, 0, 0]
    for i in info.get("open", []):   # cells the look makes walkable over the base's blocked ones (the finished
        coll[i] = 0                  # library's steps, fcs_looks/library.py, 2026-11-15); looks without it: unchanged
    for i in info["blocked"]:
        if coll[i] in (0, rim, ring):
            coll[i] = BLOCKED
            n[0] += 1
    for i in info["rim"]:
        if coll[i] == 0:
            coll[i] = rim
            n[1] += 1
    for i in info.get("ring", []):
        if coll[i] == 0:
            coll[i] = ring
            n[2] += 1
    for value, cells in info.get("cells", {}).items():   # other trigger cells the look brings (the tower's door)
        for i in cells:
            if coll[i] == 0:
                coll[i] = int(value)
    print(f"look: art {art}: {n[0]} cells blocked, {n[1]} rim cells ({rim}), {n[2]} ring cells ({ring})" +
          (f", {len(info['open'])} cells opened" if info.get("open") else "") +
          (f", zoom {info['zoom']:.3f} (projection {a_s['projection']}, {abg[0]} x {abg[1]})" if zoomed else ""))
    tfs = dict(screen["tfs"], palettes=ascreen["tfs"]["palettes"])
    if zoomed:
        tfs.update(word0=ascreen["tfs"]["word0"], tile_words=ascreen["tfs"]["tile_words"])
        setup = dict(screen["setup"], **{k: a_s[k] for k in ("projection", "width", "height", "tiles")})
        screen = dict(screen, setup=setup)
    screen = dict(screen, tfs=tfs)
    if info.get("arrivals"):   # arrivals the look moves (a door's): world x, z, rotation
        exits = [dict(ex) for ex in screen["entities"]["exits"]]
        for k, (x, z, rot) in info["arrivals"].items():
            exits[int(k)].update(spawn_x=x, spawn_y=0, spawn_z=z, rotation=rot)
        screen = dict(screen, entities=dict(screen["entities"], exits=exits))
    return screen, images, abg, bytes(coll)


def apply_look(screen, images, bg, coll, look):
    """A look of a screen: "art": "<folder>" (made by work/tools/fcs_looks/make.py; apply_art), or placeholder art:
    palettes tinted by colour class ("tint":
    [{"classes": ["grass", "trees"], "towards": [r, g, b], "amount": 0.4, "dim": 0.9}]), then "crater": {"at": [x, y]
    (a picture point on the ground), "style": "cracks" | "buckled" | "circuit", "r_block": world units (blocked
    inside), "r_rim": (press-X cells of value "rim" from r_block out to here, walkable cells only), "seed"}."""
    if "art" in look:
        return apply_art(screen, images, bg, coll, look["art"])
    w, h, px = bg
    px, coll = bytearray(px), bytearray(coll)
    pals = [list(p) for p in screen["tfs"]["palettes"]]
    cls = [colour_class(M.ps1_rgb(c)) for c in pals[0]]   # classes by the untinted day palette
    cr = look.get("crater")
    if cr:   # the crater's colours: picked from the untinted palette and left out of the tint
        dark = nearest_index(pals[0], (16, 12, 10))
        brown = nearest_index(pals[0], (70, 52, 36))
        edge = nearest_index(pals[0], (150, 120, 84))
        green = nearest_index(pals[0], (60, 230, 90))
        dim_green = nearest_index(pals[0], (40, 110, 50))
    marks = {dark, brown, edge, green, dim_green} if cr else set()
    for t in look.get("tint", []):
        keep = set(t["classes"])
        for p in pals:
            for i, c in enumerate(p):
                if c != 0 and cls[i] in keep and i not in marks:
                    p[i] = tint_colour(c, t)
    screen = dict(screen, tfs=dict(screen["tfs"], palettes=pals))
    if cr:
        s = screen["setup"]
        ground, proj = M.ground_point(s), M.camera(s)
        cx, cz = ground(*cr["at"])
        rb, rr, style = cr.get("r_block", 0), cr["r_rim"], cr.get("style", "cracks")
        rng = random.Random(cr.get("seed", 1))
        # the bowl: every picture pixel whose ground point is inside r_block
        if rb:
            r_px = rb * 0.2 + 10
            p0 = proj((cx, 0, cz))
            for y in range(max(0, int(p0[1] - r_px * 1.5)), min(h, int(p0[1] + r_px * 1.5))):
                for x in range(max(0, int(p0[0] - r_px * 2)), min(w, int(p0[0] + r_px * 2))):
                    g = ground(x + 0.5, y + 0.5)
                    if g is None:
                        continue
                    dx, dz = g[0] - cx, g[1] - cz
                    d = math.hypot(dx, dz)
                    if d >= rb + 40:
                        continue
                    if d >= rb:                                  # the raised edge
                        v = edge if rng.random() < 0.7 else brown
                    elif style == "circuit" and d < rb - 50:     # Mt. Infinity's green maze, crudely
                        gx, gz = (dx + 10000) % 60, (dz + 10000) % 60
                        v = green if (gx < 9 or gz < 9) and rng.random() < 0.85 else dark
                    elif style == "circuit":
                        v = brown if rng.random() < 0.8 else dark
                    else:                                        # buckled ground: dark, faint green showing
                        v = dim_green if rng.random() < 0.12 else (dark if rng.random() < 0.6 else brown)
                    px[y * w + x] = v
        # cracks from the middle out to the rim
        for (x0, z0), (x1, z1), depth in crack_lines(rng, rr, cr.get("branches", 7)):
            a, b = proj((cx + x0, 0, cz + z0)), proj((cx + x1, 0, cz + z1))
            if not a or not b:
                continue
            n = max(1, int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 2))
            for k in range(n + 1):
                x, y = a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
                for ox in ((0, 1) if depth == 0 else (0,)):
                    xi, yi = int(x) + ox, int(y)
                    if 0 <= xi < w and 0 <= yi < h:
                        g = ground(xi + 0.5, yi + 0.5)
                        if g and math.hypot(g[0] - cx, g[1] - cz) >= rb + 40:
                            px[yi * w + xi] = dim_green if style != "cracks" and rng.random() < 0.3 else dark
        # collision: blocked bowl, press-X rim (cells whose centre is inside, walkable ones only)
        rim = cr.get("rim", 90)
        changed = [0, 0]
        for tz in range(M.GRID):
            for tx in range(M.GRID):
                wx, _, wz = M.cell_centre(tx, tz)
                d = math.hypot(wx - cx, wz - cz)
                i = tz * M.GRID + tx
                if d < rb and coll[i] in (0, rim):
                    coll[i] = BLOCKED
                    changed[0] += 1
                elif d < rr and coll[i] == 0:
                    coll[i] = rim
                    changed[1] += 1
        print(f"look: crater '{style}' at world ({cx:.0f}, {cz:.0f}): {changed[0]} cells blocked, {changed[1]} rim "
              f"cells ({rim})")
    return screen, images, (w, h, bytes(px)), bytes(coll)


_BUILT = {}   # recipe text -> its screen (a screen's looks all start from the same base)


LAST_GROUND = None   # (w, h, bytes): set by build_new, see there


def build(recipe, disc=str(M.DISC)):
    """(screen dict, images {}, background (w, h, bytes), collision bytes) of the recipe's screen."""
    key = (json.dumps(recipe, sort_keys=True), str(disc))
    if key not in _BUILT:
        _BUILT[key] = build_new(recipe, disc)
    screen, images, bg, coll = _BUILT[key]
    return json.loads(json.dumps(screen)), dict(images), bg, coll


def build_new(recipe, disc):
    if "extends" in recipe:   # a look: another recipe's screen with its own art (or placeholder changes)
        base = json.loads((ROOT / recipe["extends"]).read_text(encoding="utf-8"))
        return apply_look(*build(base, disc), recipe.get("look", {}))
    files, cache = iso_files(disc, by_path=True), {}
    entry, screen, _, (w, h, base_px), _ = load_screen(disc, files, recipe["base"], cache)
    s = screen["setup"]
    if any(t == -1 for t in s["tiles"]):
        sys.exit("the base screen has empty background cells; pick a full one")
    pals = screen["tfs"]["palettes"]
    # picture: the base (mirrored or not), then the pieces; owner[] remembers which source pixel each came from
    px = bytearray(w * h)
    owner = [None] * (w * h)
    flip = recipe.get("flip", False)
    for y in range(h):
        for x in range(w):
            sx = w - 1 - x if flip else x
            px[y * w + x] = base_px[y * w + sx]
            owner[y * w + x] = (recipe["base"], sx, y)
    cls = [colour_class(M.ps1_rgb(c)) for c in pals[0]]
    global LAST_GROUND   # the pixels whose new ground came from a fill and nothing was pasted over (fcs_looks/make.py
    ground = bytearray(w * h)   # keeps it, so a look can re-floor exactly the meadow: ashfloor.py)
    for f in recipe.get("fill", []):   # new ground first (pastes go over it); collision stays the floor's
        import random
        sentry, sscreen, simages, (sw, sh, spx), _ = load_screen(disc, files, f["from"], cache)
        remap = remap_table(sscreen["tfs"]["palettes"], pals)
        f = dict(f, palette0=pals[0], mask=floor_mask(px, w, h, cls, set(f.get("replace", ["paving"])),
                                                      f.get("close", 5), f.get("poly"), f.get("grow", 0),
                                                      f.get("min_area", 2000)))
        px, n = fill_ground(px, w, h, s, f, (sscreen["setup"], spx, sw, sh, remap, f["src"]),
                            random.Random(f.get("seed", 1)))
        for i, v in enumerate(f["mask"]):
            if v:
                ground[i] = 1
        print(f"fill from screen {f['from']}: {n} pixels")
    for p in recipe.get("paste", []):
        _, src_screen, _, (sw, sh, spx), _ = load_screen(disc, files, p["from"], cache)
        if src_screen["tfs"]["palettes"] != pals:
            sys.exit(f"screen {p['from']} has other palettes than the base {recipe['base']}")
        for tx, ty, sx, sy, v in piece_pixels(p, (sw, sh, spx), w, h, cls):
            px[ty * w + tx] = v
            owner[ty * w + tx] = (p["from"], sx, sy)
            ground[ty * w + tx] = 0
    for sp in recipe.get("sprites", []):   # overlay pictures baked into the background (they then draw under NPCs)
        _, sscreen, simages, _, _ = load_screen(disc, files, sp["from"], cache)
        if sscreen["tfs"]["palettes"] != pals:
            sys.exit(f"sprite from screen {sp['from']}: other palettes than the base")
        spw, sph, texels = sprite_pixels(sscreen, simages, sp["sprite"])
        tx0, ty0 = sp["to"]
        keep = set(sp.get("classes", []))
        for dy in range(sph):
            for dx in range(spw):
                v = texels[dy * spw + (spw - 1 - dx if sp.get("flip") else dx)]
                if v is not None and keep and cls[v] not in keep:
                    continue
                if v is not None and 0 <= tx0 + dx < w and 0 <= ty0 + dy < h:
                    px[(ty0 + dy) * w + tx0 + dx] = v
                    ground[(ty0 + dy) * w + tx0 + dx] = 0
    if recipe.get("imports"):   # pieces of other art sets, last: they may take palette slots nothing above uses
        pals = [list(p) for p in pals]
        free = [j for j in range(1, 256) if j not in set(px)]
        for p in recipe["imports"]:
            _, sscreen, _, (sw, sh, spx), _ = load_screen(disc, files, p["from"], cache)
            spals = sscreen["tfs"]["palettes"]
            scls = [colour_class(M.ps1_rgb(c)) for c in spals[0]]
            got = list(piece_pixels(p, (sw, sh, spx), w, h, scls))   # colour 0 (black behind) becomes solid
            counts = {}
            for q in got:
                counts[q[4]] = counts.get(q[4], 0) + 1
            n = min(p.get("colours", len(free)), len(free))
            table = import_colours(spals, pals, counts, free[:n])
            free = free[n:]
            for tx, ty, sx, sy, v in got:
                px[ty * w + tx] = table[v]
                owner[ty * w + tx] = (p["from"], sx, sy)
                ground[ty * w + tx] = 0
            print(f"import from screen {p['from']}: {len(got)} pixels, {len(counts)} colours, {n} new palette slots")
        cls = [colour_class(M.ps1_rgb(c)) for c in pals[0]]
    LAST_GROUND = (w, h, bytes(ground))
    # collision: each cell whose centre is in the picture takes its source pixel's cell (walls and floor only)
    proj = M.camera(s)
    coll = bytearray([BLOCKED] * (M.GRID * M.GRID))
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            q = proj(M.cell_centre(tx, tz))
            if not q or not (0 <= q[0] < w and 0 <= q[1] < h):
                continue
            src, sx, sy = owner[int(q[1]) * w + int(q[0])]
            _, ss, _, _, scoll = load_screen(disc, files, src, cache)
            g = M.ground_point(ss["setup"])(sx + 0.5, sy + 0.5)
            c = M.cell_at(*g) if g else None
            v = scoll[c[1] * M.GRID + c[0]] if c else BLOCKED
            coll[tz * M.GRID + tx] = BLOCKED if v & 0x80 else 0
    bc = recipe.get("block_classes")   # e.g. {"classes": ["trees"], "share": 0.6, "r": 3}: foliage is never walkable
    if bc:
        keep = set(bc["classes"])
        r = bc.get("r", 3)
        for tz in range(M.GRID):
            for tx in range(M.GRID):
                q = proj(M.cell_centre(tx, tz))
                if not q or not (0 <= q[0] < w and 0 <= q[1] < h):
                    continue
                cx, cy = int(q[0]), int(q[1])
                around = [cls[px[y * w + x]] in keep for y in range(max(0, cy - r), min(h, cy + r + 1))
                          for x in range(max(0, cx - r), min(w, cx + r + 1))]
                if sum(around) >= bc.get("share", 0.6) * len(around):
                    coll[tz * M.GRID + tx] = BLOCKED
    for rect in recipe.get("walls", []):
        for i in cells_in(s, rect):
            coll[i] = BLOCKED
    for rect in recipe.get("floor", []):
        for i in cells_in(s, rect):
            coll[i] = 0
    for t in recipe.get("triggers", []):
        for i in cells_in(s, t["rect"]):
            coll[i] = t["value"]
    # the screen: the base's camera, lights, grid and palettes; no overlays, NPCs or exits of its own
    unproject = M.ground_point(s)
    exits = [{k: 0 for k in M.EXIT_FIELDS} for _ in range(10)]
    for ex in exits:
        ex["target_screen"] = ex["target_exit"] = -1
    for k, (ax, ay, rot) in recipe.get("arrivals", {}).items():
        gx, gz = unproject(ax, ay)
        exits[int(k)].update(spawn_x=round(gx), spawn_y=0, spawn_z=round(gz), rotation=rot)
    npcs = copy_npcs(recipe.get("npcs", []), s, disc, files, cache)   # NPC records copied from retail screens
    new ={"entry": {**M.entry_json(entry), **recipe.get("entry", {})}, "setup": s,
           "entities": {"exits": exits, "npc_count": len(npcs), "npcs": npcs},
           "images": [], "images8": 0, "tails": None,
           "tfs": {"word0": screen["tfs"]["word0"], "palettes": pals, "tile_words": screen["tfs"]["tile_words"]}}
    new["entry"]["name"] = recipe.get("entry", {}).get("name", "")
    return new, {}, (w, h, bytes(px)), bytes(coll)


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit("usage: map_kitbash.py <recipe.json> <out folder> [--disc PATH] [--preview out.png]")
    recipe = json.loads(Path(a[0]).read_text(encoding="utf-8"))
    disc = a[a.index("--disc") + 1] if "--disc" in a else str(M.DISC)
    screen, images, bg, coll = build(recipe, disc)
    M.write_dir(a[1], screen, images, bg, coll)
    if "--preview" in a:
        import map_view as V   # PIL only for the preview
        V.render(screen, bg, coll, 1, grid=False).save(a[a.index("--preview") + 1])
    print(f"{a[0]} -> {a[1]}: {bg[0]} x {bg[1]}, {sum(1 for v in coll if v == 0)} walkable cells")


if __name__ == "__main__":
    main()
