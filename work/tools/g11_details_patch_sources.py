# G11: File City's ground details from 3 Battle Tower wins until Diaboromon is beaten: a black data puddle with a green shimmer in File City South's crack (the plaza's and the market's puddles were taken out on 2026-10-26, the circuit traces' pulses on 2026-10-27), drawn by game code over the background.
#   python g11_details_patch_sources.py <dw1 decomp root> <registry.json> [--two 791] [--three 792] [--end 789]
#       [--crater 796]
# The user's picks from the stage 2-3 drafts (work/out/city_corruption/stage23: (f) puddles, (e) circuit pulses).
# The user, 2026-10-27: "remove the strips": TRACES is empty (the traced centrelines stay in OLD_TRACES; put them
# back in TRACES to have the pulses again), so the plaza's and the market's groups have nothing to draw and their art
# is not uploaded; what follows describes the full feature.
# 2 wins (--two): a rare pulse on 1 plaza trace and 3 market traces (the plaza's gutter puddle: taken out).
# 3 wins (--three) and every later stage: the puddle in File City South's crack (only while the crack is there: off
# from --crater, the crater look; the plaza's and the market's: taken out); a faint standing glow on 4 plaza and 13
# market traces and regular pulses on them. Everything off at --end.
# Drawing: at the end of renderMapOverlays, on the ordering table entry 0xffe (just in front of the map tiles, so every
# character, map overlay piece, effect, the mist and the HUD draw over them), as 4-bit POLY_FT4: a puddle is a
# subtractive sprite (its dark body) plus additive sprites for the rim's shimmer (6 phase pictures, a ramp moving along
# the upper rim), a faint sheen (4 phases) and a 1-pixel glint crawling across; a trace's glow is thin additive quads
# (2 picture pixels wide) along its centreline, textured from a solid 4 x 4 texel block and coloured by the prim colour:
# the standing glow (every segment) and the pulse (a bright head and two dimmer tails, 15 pixels, 1 pixel a tick from
# the trace's far end to its end nearest the south exit). No map files change (and no HD tiles).
# Art and VRAM (uploaded at every map load of these screens, loadMap after the map's images; checked free below):
#   plaza 168-179 and 204: texels (140-227, 98-189) of the 4-bit page at VRAM x 640 (below Coelamon's shadows'
#     atlas at texels (112-239, 0-95); free on every version with a margin), CLUT rows 9 and 10 at (144, 486);
#   market 180-203: texels (236-251, 4-251) of the page at VRAM x 704 (the strip 232-255 no version uses; the
#     fountain layer of g11_city_patch_sources.py uses texels (0-15, 244-251) and rows 11-12), CLUT rows 9 and 10;
#   File City South 239: no map images, so texels (4-91, 4-91) of page 640 and rows 9-10 (the mist uses VRAM y 256+).
# Placements: picture pixels on the plaza's and the market's first versions (168, the empty market 180); each one is
# kept only on the versions whose picture there is the same (mean difference <= 12, 95 % of pixels <= 40 per channel,
# the day palette), like market_gate.py's "same as the empty market": e.g. the shop by the market's south-west corner
# covers three traces on 12 of the 24 versions, the fallen Item Bank of screen 204 the gutter.
# The trace centrelines were traced from the market's / the plaza's picture (the chosen traces' pixels, the geodesic
# path from the far end to the end nearest the exit, smoothed and simplified) and are kept here as numbers.
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
from tim import Tim  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PLAZA = list(range(168, 180)) + [204]                     # bit k of a plaza mask: screen PLAZA[k]
MARKET = list(range(180, 204))
FCS = 239
NAMES = {**{168 + k: f"TWNA{2 + k:02d}" for k in range(12)}, 204: "TWNA01",
         **{180 + k: f"TWNB{1 + k:02d}" for k in range(24)}}
CLUT_ADD, CLUT_SUB = 9, 10                                # 4-bit CLUT rows at (16 * row, 486)
GROUPS = {   # name: (screens, page VRAM x, region texel u, v, w, h): a 4-texel / 2-row margin to every sprite's texels
    "plaza": (PLAZA, 640, 140, 98, 88, 92),                # (the HD drawing smooths across neighbouring texels)
    "market": (MARKET, 704, 236, 4, 16, 248),
    "fcs": ([FCS], 640, 4, 4, 88, 88),
}
GROUP_ORDER = ["plaza", "market", "fcs"]
FOUNTAIN = (704, 0, 244, 16, 8, (11, 12))                 # g11_city's fountain layer: page, texels u, v, w, h, rows

# Traces: (picture corner of the trace in the reference picture, from stage, centreline from the far end to the end
# nearest the south exit, picture pixels)
OLD_TRACES = {
    "plaza": [
        ((429, 592), 2, [(430.5, 592.5), (432.2, 597.5), (432.5, 633.5), (435.5, 639.5)]),
        ((414, 605), 3, [(417.5, 605.5), (416.5, 628.5), (417.0, 636.5), (419.5, 639.5)]),
        ((476, 615), 3, [(477.5, 615.5), (479.2, 617.5), (478.5, 621.5), (480.2, 624.5), (480.5, 636.5),
                         (478.5, 639.5)]),
        ((517, 609), 3, [(524.5, 609.5), (521.5, 615.5), (523.5, 623.5), (523.5, 630.5), (521.5, 633.5)]),
    ],
    "market": [
        ((201, 498), 2, [(206.5, 498.5), (208.5, 502.5), (205.5, 510.5), (204.0, 529.5), (212.2, 539.5),
                         (211.5, 553.5), (212.5, 555.5)]),
        ((270, 523), 2, [(270.5, 523.5), (272.5, 524.5), (292.5, 524.5), (297.5, 526.5), (308.0, 537.5),
                         (306.8, 542.5), (308.0, 545.5), (306.2, 550.5), (303.5, 553.5)]),
        ((359, 380), 2, [(363.5, 380.5), (362.5, 392.5), (363.8, 396.5), (383.0, 415.5), (383.5, 423.5),
                         (381.5, 429.5)]),
        ((234, 508), 3, [(235.5, 508.5), (237.5, 511.5), (236.8, 519.5), (247.5, 530.5), (270.5, 532.8),
                         (277.2, 539.5), (276.5, 547.5)]),
        ((217, 509), 3, [(218.5, 509.5), (217.8, 512.5), (220.2, 515.5), (220.8, 524.5), (232.5, 536.5),
                         (237.5, 539.5)]),
        ((192, 430), 3, [(192.5, 431.5), (210.5, 431.8), (215.5, 434.5), (221.5, 440.5), (222.5, 447.5),
                         (219.5, 469.5), (230.5, 481.5)]),
        ((237, 467), 3, [(315.5, 467.5), (317.5, 470.5), (316.5, 472.5), (308.5, 480.5), (302.5, 483.2),
                         (266.5, 482.5), (260.5, 483.5), (257.5, 482.5), (254.5, 484.5)]),
        ((335, 460), 3, [(336.5, 460.5), (339.5, 465.5), (338.5, 482.5), (339.8, 487.5), (349.5, 499.5)]),
        ((181, 462), 3, [(182.5, 462.5), (183.8, 474.5), (192.5, 485.5), (191.5, 510.5)]),
        ((338, 380), 3, [(340.5, 380.5), (342.5, 398.5), (362.2, 416.5), (362.5, 424.5), (361.2, 431.5),
                         (359.5, 433.5)]),
        ((317, 382), 3, [(317.5, 382.5), (320.2, 385.5), (321.5, 390.5), (320.8, 397.5), (340.2, 416.5),
                         (340.5, 424.5)]),
        ((358, 327), 3, [(379.5, 328.5), (371.5, 333.5), (363.5, 341.5), (362.5, 343.5), (363.2, 351.5),
                         (358.5, 356.5)]),
        ((381, 329), 3, [(397.5, 329.5), (382.8, 343.5), (383.5, 354.5)]),
    ],
}
TRACES = {}                                               # the user, 2026-10-27: "remove the strips"
# Puddles: (group, name, centre x, y, half width, half height (picture pixels), shape seed, from stage, only that stage,
# off with the crater look)
# The user, 2026-10-26: "Could we remove the holes? Keep it on the rift though.": the plaza's (the Item Bank gutter, 2 and
# 3 wins; the lake shore) and the market's (a trace end) puddles are out; File City South's in the crack stays. Their
# rows were: ("plaza", "gutter (2 wins)", 288, 388, 7.0, 2.6, 1, 2, True, False), ("plaza", "gutter", 288, 388, 9.0,
# 3.2, 1, 3, False, False), ("plaza", "lake shore", 540, 266, 8.0, 2.8, 2, 3, False, False), ("market", "trace end",
# 305, 549, 6.0, 2.2, 4, 3, False, False).
PUDDLES = [
    ("fcs", "crack", 226, 276, 6.0, 2.2, 7, 3, False, True),
]
RAMP = [0, 1, 2, 3, 2, 1]                                 # the rim's shimmer levels along the rim
# colours in 8-bit as drafted (the GPU works in 5 bits); the CLUT rows: additive (rim levels 1-3, sheen 4, solid 15)
# and subtractive (the body's core 1 and edge 2)
RIM = [(8 * k, 40 * k, 20 * k) for k in (1, 2, 3)]
SHEEN = (0, 20, 12)
BODY = {1: (136, 136, 128), 2: (72, 72, 64)}
# the glow quads' prim colours (8-bit as drafted; turned into prim values for a texel of 31)
GLOW = {"base": (0, 16, 8), "head": (24, 136, 64), "tail1": (12, 72, 34), "tail2": (4, 32, 16), "glint": (24, 96, 52)}
RARE = 0.7                                                # the 2-win pulses' brightness
GAP_TWO, GAP_THREE, GAP_STEP = 140, 70, 13                # ticks between pulses (plus the trace's length)
SAME_MEAN, SAME_P95 = 12, 40                     # the versions' palettes differ by up to ~33 per channel


def opt(a, k, d):
    return a[a.index(k) + 1] if k in a else d


def c5(v):
    return max(0, min(31, int(v) // 8))


def ps1(rgb, stp=True):
    r, g, b = (c5(c) for c in rgb)
    return (0x8000 if stp else 0) | b << 10 | g << 5 | r


def prim_for(rgb, gain=1.0):
    """The prim colour that turns a texel of 31 into the colour's 5-bit value ((31 * prim) >> 7)."""
    return tuple(min(255, -(-c5(c * gain) * 128 // 31)) for c in rgb)


# ---------- pictures and the "same picture" check ----------

def picture(dw1, n, art):
    """(width, rgb rows) of a screen's day picture: the registry's art folder (s<n>) when it has one, else the disc."""
    if art and (art / f"s{n}" / "screen.json").exists():
        scr, _, (W, H, bg), _ = M.read_dir(art / f"s{n}")
    else:
        stem = f"MAP/MAP{n // 15 + 1}/{NAMES[n]}"
        us = Path(dw1) / "disks/us"
        scr, _, (W, H, bg), _ = M.decode_map((us / f"{stem}.MAP").read_bytes(), (us / f"{stem}.TFS").read_bytes())
    pal = [M.ps1_rgb(c) for c in scr["tfs"]["palettes"][0]]
    return W, H, bg, pal


def market_art(reg):
    for link in reg.get("links", []):
        if link.get("art") and set(MARKET) <= set(link.get("screens", [])):
            return ROOT / link["art"]
    return None


def trace_pixels(poly):
    pts = set()
    for (x0, y0), (x1, y1) in zip(poly, poly[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) * 2))
        for k in range(n + 1):
            x, y = x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    pts.add((int(x) + dx, int(y) + dy))
    return pts


def box_pixels(x0, y0, w, h):
    return {(x, y) for y in range(y0 - 1, y0 + h + 1) for x in range(x0 - 1, x0 + w + 1)}


def same(ref, other, pixels):
    W, H, bg, pal = ref
    W2, H2, bg2, pal2 = other
    d = []
    for x, y in pixels:
        if 0 <= x < min(W, W2) and 0 <= y < min(H, H2):
            a, b = pal[bg[y * W + x]], pal2[bg2[y * W2 + x]]
            d.append(max(abs(a[i] - b[i]) for i in range(3)))
    if not d:
        return False
    d.sort()
    return sum(d) / len(d) <= SAME_MEAN and d[int(0.95 * (len(d) - 1))] <= SAME_P95


# ---------- puddle art ----------

def blob(w, h, seed):
    """(W, H, inside[y][x], rr[y][x]): the puddle's outline, a noisy ellipse (as the drafts' blob)."""
    rnd = random.Random(seed)
    waves = [(rnd.uniform(0.06, 0.16), k, rnd.uniform(0, 6.3)) for k in (2, 3, 5)]
    W, H = int(w * 2 + 4), int(h * 2 + 4)
    inside, rr = [], []
    for y in range(H):
        row_i, row_r = [], []
        for x in range(W):
            dx, dy = (x - W / 2 + 0.5) / w, (y - H / 2 + 0.5) / h
            ang, r = math.atan2(dy, dx), math.hypot(dx, dy)
            wob = 1 + sum(a * math.sin(k * ang + p) for a, k, p in waves)
            row_i.append(r < wob)
            row_r.append(r / wob)
        inside.append(row_i)
        rr.append(row_r)
    return W, H, inside, rr


def puddle_pictures(w, h, seed):
    """The 11 pictures of a puddle (4-bit index rows): body, rim phases 0-5, sheen phases 0-3; the glint row's mask."""
    W, H, m, rr = blob(w, h, seed)
    body = [[(1 if rr[y][x] < 0.75 else 2) if m[y][x] else 0 for x in range(W)] for y in range(H)]
    rim = sorted(((x, y) for y in range(H) for x in range(W) if m[y][x] and (y == 0 or not m[y - 1][x])))
    rims = []
    for p in range(6):
        pic = [[0] * W for _ in range(H)]
        for j, (x, y) in enumerate(rim):
            pic[y][x] = RAMP[(j + p) % 6]
        rims.append(pic)
    sheens = []
    for q in range(4):
        sheens.append([[4 if m[y][x] and rr[y][x] < 0.6 and (x + y + q) % 4 == 0 else 0 for x in range(W)]
                       for y in range(H)])
    mid = sum(1 << x for x in range(W) if m[H // 2][x])
    return W, H, [body] + rims + sheens, mid


# ---------- atlas ----------

def pack(pictures, region_w, region_h):
    """Shelf packing: [(u, v)] of each picture in the region (texel offsets) and the height used."""
    out, x, y, shelf = [], 0, 0, 0
    for pic in pictures:
        w, h = len(pic[0]), len(pic)
        if x + w > region_w:
            x, y, shelf = 0, y + shelf, 0
        out.append((x, y))
        x += w
        shelf = max(shelf, h)
    used = y + shelf
    if used > region_h:
        sys.exit(f"the art needs {used} texel rows, the region has {region_h}")
    return out, used


def words(region_w, used, pictures, places):
    tex = [[0] * region_w for _ in range(used)]
    for pic, (u, v) in zip(pictures, places):
        for y, row in enumerate(pic):
            tex[v + y][u:u + len(row)] = row
    half = [sum(tex[y][x + i] << (4 * i) for i in range(4)) for y in range(used) for x in range(0, region_w, 4)]
    if len(half) % 2:
        sys.exit("odd halfword count")
    return [half[i] | half[i + 1] << 16 for i in range(0, len(half), 2)]


# ---------- free VRAM ----------

def free_check(dw1):
    """No version's 4-bit sprite uses the region's texels or the two CLUT rows; the fountain layer is elsewhere."""
    for g in ("plaza", "market"):
        screens, page, u0, v0, w, h = GROUPS[g]
        tex_x0 = 1024 + (page - 640) * 4 + u0      # the sprites' tex_x of the region's first texel
        for n in screens:
            stem = f"MAP/MAP{n // 15 + 1}/{NAMES[n]}"
            us = Path(dw1) / "disks/us"
            scr, _, _, _ = M.decode_map((us / f"{stem}.MAP").read_bytes(), (us / f"{stem}.TFS").read_bytes())
            for k, s in enumerate(scr.get("objects", {}).get("sprites", [])):
                if not 0 <= s["clut"] < 16:
                    continue
                if s["clut"] in (CLUT_ADD, CLUT_SUB):
                    sys.exit(f"screen {n} sprite {k} uses CLUT row {s['clut']}")
                if (s["tex_x"] < tex_x0 + w and tex_x0 < s["tex_x"] + s["width"] + 1 and
                        s["tex_y"] < v0 + h and v0 < s["tex_y"] + s["height"] + 1):
                    sys.exit(f"screen {n} sprite {k} uses texels of the details' region")
    page, fu, fv, fw, fh, rows = FOUNTAIN
    _, mpage, mu, mv, mw, mh = GROUPS["market"]
    if mpage == page and mu < fu + fw and fu < mu + mw and mv < fv + fh and fv < mv + mh:
        sys.exit("the market's region overlaps the fountain layer's texels")
    if {CLUT_ADD, CLUT_SUB} & set(rows):
        sys.exit("the CLUT rows overlap the fountain layer's")
    if GROUPS["plaza"][3] < 96 + 2:
        sys.exit("the plaza's region overlaps Coelamon's shadows' atlas (texel rows 0-95)")


# ---------- C ----------

def c_rows(values, per=16, fmt=str):
    return ",\n".join("\t" + ", ".join(fmt(v) for v in values[i:i + per]) for i in range(0, len(values), per))


def build(dw1, reg):
    art = market_art(reg)
    refs = {"plaza": picture(dw1, 168, None), "market": picture(dw1, 180, art)}
    versions = {"plaza": {n: picture(dw1, n, None) for n in PLAZA},
                "market": {n: picture(dw1, n, art) for n in MARKET}}
    groups, texels, report, used_groups = [], [], [], []
    tr_rows, tr_masks, vx, vy, vc, vn = [], [], [], [], [], []
    pd_rows, pd_masks = [], []
    for gi, g in enumerate(GROUP_ORDER):
        screens, page, u0, v0, rw, rh = GROUPS[g]
        pictures, owners = [], []
        puds = [p for p in PUDDLES if p[0] == g]
        used_groups.append(1 if puds or TRACES.get(g) else 0)
        made = []
        for p in puds:
            W, H, pics, mid = puddle_pictures(p[4], p[5], p[6])
            made.append((W, H, mid))
            owners.append(len(pictures))
            pictures += pics
        solid_at = len(pictures)
        pictures.append([[15] * 4 for _ in range(4)])
        places, used = pack(pictures, rw, rh)
        used += used % 2
        w32 = words(rw, used, pictures, places)
        groups += [page + u0 // 4, v0, rw // 4, used, len(texels), page, u0 + places[solid_at][0],
                   v0 + places[solid_at][1]]
        texels += w32

        def mask(pixels):
            if g == "fcs":
                return 1, []
            bits, off = 0, []
            for k, n in enumerate(screens):
                if same(refs[g], versions[g][n], pixels):
                    bits |= 1 << k
                else:
                    off.append(n)
            return bits, off
        for j, (corner, stage, poly) in enumerate(TRACES.get(g, [])):
            bits, off = mask(trace_pixels(poly))
            first = len(vx)
            cum = 0.0
            for i, (x, y) in enumerate(poly):
                vx.append(round(x * 16))
                vy.append(round(y * 16))
                if i:
                    cum += math.hypot(x - poly[i - 1][0], y - poly[i - 1][1])
                vc.append(round(cum * 16))
                if i + 1 < len(poly):
                    dx, dy = poly[i + 1][0] - x, poly[i + 1][1] - y
                    ln = math.hypot(dx, dy) or 1
                    vn += [round(-dy / ln * 64), round(dx / ln * 64)]
                else:
                    vn += [0, 0]
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            frac = (0.35, 0.7, 0.5, 0.85, 0.25, 0.6, 0.45, 0.75)[j % 8]
            tr_rows += [gi, stage, first, len(poly), GAP_STEP * j, round(frac * 256),
                        int(min(xs)) - 2, int(min(ys)) - 2, int(max(xs)) + 3, int(max(ys)) + 3]
            tr_masks.append(bits)
            report.append(f"{g} trace {corner} from {stage} wins, {cum:.0f} px" + (f", off on {off}" if off else ""))
        for p, at, (W, H, mid) in zip(puds, owners, made):
            _, name, cx, cy, w, h, seed, stage, only, crater = p
            x0, y0 = cx - W // 2, cy - H // 2
            bits, off = mask(box_pixels(x0, y0, W, H))
            uv = [(u0 + places[at + k][0], v0 + places[at + k][1]) for k in range(11)]
            lo, hi = mid & 0xFFFF, mid >> 16
            pd_rows += [gi, stage, 1 if only else 0, 1 if crater else 0, x0, y0, W, H,
                        lo - 0x10000 if lo & 0x8000 else lo, hi - 0x10000 if hi & 0x8000 else hi]   # int16 halves
            pd_rows += [u for u, _ in uv] + [v for _, v in uv]
            pd_masks.append(bits)
            report.append(f"{g} puddle {name} at ({cx}, {cy}) {W} x {H} from {stage} wins" +
                          (" (that stage only)" if only else "") + (f", off on {off}" if off else ""))
        report.append(f"{g}: {len(pictures)} pictures in {rw} x {used} texels at VRAM ({page + u0 // 4}, {v0})")
    clut = [0] * 32
    for k, c in enumerate(RIM):
        clut[1 + k] = ps1(c)
    clut[4] = ps1(SHEEN)
    clut[15] = ps1((255, 255, 255))
    for i, c in BODY.items():
        clut[16 + i] = ps1(c)
    clut32 = [clut[i] | clut[i + 1] << 16 for i in range(0, 32, 2)]
    return (groups, texels, clut32, tr_rows, tr_masks, vx, vy, vc, vn, pd_rows, pd_masks, used_groups), report


def code(data, two, three, end, crater):
    groups, texels, clut32, tr_rows, tr_masks, vx, vy, vc, vn, pd_rows, pd_masks, used_groups = data
    n_tr, n_pd = len(tr_masks), len(pd_masks)
    # C has no empty arrays: a table with no rows gets one unused zero row (the loops run n_tr / n_pd times)
    tr_rows, tr_masks = tr_rows or [0] * 10, tr_masks or [0]
    vx, vy, vc, vn = vx or [0], vy or [0], vc or [0], vn or [0, 0]
    pd_rows, pd_masks = pd_rows or [0] * 32, pd_masks or [0]
    P = {k: prim_for(v) for k, v in GLOW.items()}
    R = {k: prim_for(GLOW[k], RARE) for k in ("head", "tail1", "tail2")}
    rgb = lambda t: ", ".join(str(v) for v in t)  # noqa: E731
    return f"""/* dw12 G11: File City's ground details (work/tools/g11_details_patch_sources.py): from {two} (2 tower wins) black data
   puddles with a green shimmer and circuit traces whose glow pulses toward the south exit; from {three} (3 wins) more
   of both and a standing glow; off at {end}; File City South's puddle off from {crater} (its crater look). Per group
   (plaza, market, File City South): the atlas's VRAM rect (x, y, w, h), its first word, the texture page, the solid
   block's texel. Traces: group, from stage, first vertex, vertices, period step, phase (/256), bounding box; vertices
   in 1/16 picture pixels, their length along the trace and the next segment's normal (x64). Puddles: group, from
   stage, that stage only, off with the crater, picture x, y, w, h, the glint row's mask (2 halves), the u and v of the
   11 pictures (body, rim phases 0-5, sheen phases 0-3). Masks: bit k = the group's k-th screen. */
uint32_t DW12_DET_TEXELS[{len(texels)}] = {{
{c_rows(texels, 8, lambda v: f"0x{v:08x}")}
}};
uint32_t DW12_DET_CLUTS[16] = {{
{c_rows(clut32, 8, lambda v: f"0x{v:08x}")}
}};
int16_t DW12_DET_GROUPS[{len(groups)}] = {{
{c_rows(groups, 8)}
}};
int16_t DW12_DET_TR[{len(tr_rows)}] = {{
{c_rows(tr_rows, 10)}
}};
uint32_t DW12_DET_TR_MASK[{len(tr_masks)}] = {{ {", ".join(f"0x{v:x}" for v in tr_masks)} }};
int16_t DW12_DET_VX[{len(vx)}] = {{
{c_rows(vx)}
}};
int16_t DW12_DET_VY[{len(vy)}] = {{
{c_rows(vy)}
}};
int16_t DW12_DET_VC[{len(vc)}] = {{
{c_rows(vc)}
}};
int8_t DW12_DET_VN[{len(vn)}] = {{
{c_rows(vn, 20)}
}};
int16_t DW12_DET_PD[{len(pd_rows)}] = {{
{c_rows(pd_rows, 16)}
}};
uint32_t DW12_DET_PD_MASK[{len(pd_masks)}] = {{ {", ".join(f"0x{v:x}" for v in pd_masks)} }};
/* per group: 1 if it has traces or puddles to draw (else its screens get nothing) */
int8_t DW12_DET_USED[{len(used_groups)}] = {{ {", ".join(str(v) for v in used_groups)} }};
/* the screen whose group has the art (-1: none), the group, the tick, the screen's bit in the group */
int32_t DW12_DET_STATE[4] = {{ -1, 0, 0, 0 }}; /* initialized: new .bss is dropped (G7) */
void dw12DetailsUpload(int32_t mapId);
void dw12DetailsAdd(POLY_FT4 *prim);
void dw12DetailsQuad(int32_t x0, int32_t y0, int32_t x1, int32_t y1, int32_t nx, int32_t ny, int32_t r, int32_t g,
                     int32_t b, int16_t screenX, int16_t screenY);
void dw12DetailsSpan(int32_t first, int32_t count, int32_t a, int32_t b, int32_t r, int32_t g, int32_t bl,
                     int16_t screenX, int16_t screenY);
void dw12DetailsSprite(int32_t x, int32_t y, int32_t w, int32_t h, int32_t u, int32_t v, int32_t abr, int32_t clutRow,
                       int16_t screenX, int16_t screenY);
void dw12RenderDetails(int16_t screenX, int16_t screenY);

/* loadMap, after the map's images: a plaza, market or File City South screen gets its group's art and CLUT rows */
void dw12DetailsUpload(int32_t mapId)
{{
	RECT rect;
	int16_t *g;
	int32_t group;
	int32_t bit;

	DW12_DET_STATE[0] = -1;
	if (mapId >= {PLAZA[0]} && mapId <= {PLAZA[11]}) {{
		group = 0;
		bit = mapId - {PLAZA[0]};
	}} else if (mapId == {PLAZA[12]}) {{
		group = 0;
		bit = 12;
	}} else if (mapId >= {MARKET[0]} && mapId <= {MARKET[-1]}) {{
		group = 1;
		bit = mapId - {MARKET[0]};
	}} else if (mapId == {FCS}) {{
		group = 2;
		bit = 0;
	}} else {{
		return;
	}}
	if (!DW12_DET_USED[group]) {{
		return;
	}}
	g = &DW12_DET_GROUPS[group * 8];
	setRECT(&rect, g[0], g[1], g[2], g[3]);
	LoadImage(&rect, (u_long *)&DW12_DET_TEXELS[g[4]]);
	DrawSync(0);
	setRECT(&rect, {16 * CLUT_ADD}, 486, 32, 1);
	LoadImage(&rect, (u_long *)DW12_DET_CLUTS);
	DrawSync(0);
	DW12_DET_STATE[0] = mapId;
	DW12_DET_STATE[1] = group;
	DW12_DET_STATE[3] = bit;
}}

/* every prim of the details: just in front of the map tiles */
void dw12DetailsAdd(POLY_FT4 *prim)
{{
	AddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: File City's ground details */
	prim++;
	GsSetWorkBase((PACKET *)prim);
}}

/* a glow quad two picture pixels wide from (x0, y0) to (x1, y1) (1/16 pixels), normal (nx, ny) x64, added light */
void dw12DetailsQuad(int32_t x0, int32_t y0, int32_t x1, int32_t y1, int32_t nx, int32_t ny, int32_t r, int32_t g,
                     int32_t b, int16_t screenX, int16_t screenY)
{{
	POLY_FT4 *prim;
	int16_t *gr;
	int32_t ox;
	int32_t oy;
	int32_t bx;
	int32_t by;
	int32_t su;
	int32_t sv;

	ox = nx / 4; /* one picture pixel along the normal */
	oy = ny / 4;
	bx = -160 - (screenX - (160 - DRAWING_OFFSET_X));
	by = -120 - (screenY - (120 - DRAWING_OFFSET_Y));
	gr = &DW12_DET_GROUPS[DW12_DET_STATE[1] * 8];
	su = gr[6] + 1;
	sv = gr[7] + 1;
	prim = (POLY_FT4 *)GsGetWorkBase();
	SetPolyFT4(prim);
	SetSemiTrans(prim, 1);
	setXY4(prim, ((x0 + ox + 8) >> 4) + bx, ((y0 + oy + 8) >> 4) + by, ((x1 + ox + 8) >> 4) + bx,
	       ((y1 + oy + 8) >> 4) + by, ((x0 - ox + 8) >> 4) + bx, ((y0 - oy + 8) >> 4) + by,
	       ((x1 - ox + 8) >> 4) + bx, ((y1 - oy + 8) >> 4) + by);
	setRGB0(prim, r, g, b);
	setUV4(prim, su, sv, su + 1, sv, su, sv + 1, su + 1, sv + 1);
	prim->tpage = GetTPage(0, 1, gr[5], 0);
	prim->clut = GetClut({16 * CLUT_ADD}, 486);
	dw12DetailsAdd(prim);
}}

/* the part of a trace between a and b along it (1/16 pixels), as glow quads */
void dw12DetailsSpan(int32_t first, int32_t count, int32_t a, int32_t b, int32_t r, int32_t g, int32_t bl,
                     int16_t screenX, int16_t screenY)
{{
	int32_t i;
	int32_t c0;
	int32_t c1;
	int32_t s0;
	int32_t s1;
	int32_t len;
	int32_t dx;
	int32_t dy;

	for (i = first; i < first + count - 1; i++) {{
		c0 = DW12_DET_VC[i];
		c1 = DW12_DET_VC[i + 1];
		len = c1 - c0;
		if (c1 <= a || c0 >= b || len <= 0) {{
			continue;
		}}
		s0 = a > c0 ? a : c0;
		s1 = b < c1 ? b : c1;
		dx = DW12_DET_VX[i + 1] - DW12_DET_VX[i];
		dy = DW12_DET_VY[i + 1] - DW12_DET_VY[i];
		dw12DetailsQuad(DW12_DET_VX[i] + dx * (s0 - c0) / len, DW12_DET_VY[i] + dy * (s0 - c0) / len,
		                DW12_DET_VX[i] + dx * (s1 - c0) / len, DW12_DET_VY[i] + dy * (s1 - c0) / len,
		                DW12_DET_VN[i * 2], DW12_DET_VN[i * 2 + 1], r, g, bl, screenX, screenY);
	}}
}}

/* one of a puddle's pictures at picture (x, y): abr 2 subtracts (the body), 1 adds (rim, sheen, glint) */
void dw12DetailsSprite(int32_t x, int32_t y, int32_t w, int32_t h, int32_t u, int32_t v, int32_t abr, int32_t clutRow,
                       int16_t screenX, int16_t screenY)
{{
	POLY_FT4 *prim;

	prim = (POLY_FT4 *)GsGetWorkBase();
	SetPolyFT4(prim);
	SetSemiTrans(prim, 1);
	setPosDataPolyFT4(prim, (x - 160) - (screenX - (160 - DRAWING_OFFSET_X)),
	                  (y - 120) - (screenY - (120 - DRAWING_OFFSET_Y)), w, h);
	setRGB0(prim, 128, 128, 128);
	setUVDataPolyFT4(prim, u, v, w, h);
	prim->tpage = GetTPage(0, abr, DW12_DET_GROUPS[DW12_DET_STATE[1] * 8 + 5], 0);
	prim->clut = GetClut(clutRow * 16, 486);
	dw12DetailsAdd(prim);
}}

/* renderMapOverlays, every frame: the puddles and the traces of the screen's group for the city's stage */
void dw12RenderDetails(int16_t screenX, int16_t screenY)
{{
	int16_t *t;
	int16_t *p;
	int32_t tick;
	int32_t stage;
	int32_t group;
	int32_t bit;
	int32_t i;
	int32_t k;
	int32_t len;
	int32_t period;
	int32_t q;
	int32_t gx;
	uint32_t mid;

	DW12_DET_STATE[2]++;
	if (DW12_DET_STATE[0] != CURRENT_SCREEN || isTriggerSet({end})) {{
		return;
	}}
	stage = isTriggerSet({three}) ? 3 : (isTriggerSet({two}) ? 2 : 0);
	if (stage == 0) {{
		return;
	}}
	tick = DW12_DET_STATE[2];
	group = DW12_DET_STATE[1];
	bit = DW12_DET_STATE[3];
	for (i = 0; i < {n_tr}; i++) {{
		t = &DW12_DET_TR[i * 10];
		if (t[0] != group || t[1] > stage || (DW12_DET_TR_MASK[i] & (1 << bit)) == 0) {{
			continue;
		}}
		if (t[8] < screenX - 40 || t[6] > screenX + 360 || t[9] < screenY - 60 || t[7] > screenY + 300) {{
			continue;
		}}
		len = DW12_DET_VC[t[2] + t[3] - 1];
		if (stage >= 3) {{ /* the standing glow */
			dw12DetailsSpan(t[2], t[3], 0, len, {rgb(P["base"])}, screenX, screenY);
		}}
		period = (len >> 4) + (stage >= 3 ? {GAP_THREE} + t[4] : {GAP_TWO});
		q = (tick + (t[5] * period >> 8)) % period; /* the pulse's head, pixels from the far end */
		if (stage >= 3) {{
			dw12DetailsSpan(t[2], t[3], (q - 15) * 16, (q - 8) * 16, {rgb(P["tail2"])}, screenX, screenY);
			dw12DetailsSpan(t[2], t[3], (q - 8) * 16, (q - 3) * 16, {rgb(P["tail1"])}, screenX, screenY);
			dw12DetailsSpan(t[2], t[3], (q - 3) * 16, (q + 1) * 16, {rgb(P["head"])}, screenX, screenY);
		}} else {{
			dw12DetailsSpan(t[2], t[3], (q - 15) * 16, (q - 8) * 16, {rgb(R["tail2"])}, screenX, screenY);
			dw12DetailsSpan(t[2], t[3], (q - 8) * 16, (q - 3) * 16, {rgb(R["tail1"])}, screenX, screenY);
			dw12DetailsSpan(t[2], t[3], (q - 3) * 16, (q + 1) * 16, {rgb(R["head"])}, screenX, screenY);
		}}
	}}
	for (i = 0; i < {n_pd}; i++) {{
		p = &DW12_DET_PD[i * 32];
		if (p[0] != group || p[1] > stage || (p[2] && stage != p[1]) || (DW12_DET_PD_MASK[i] & (1 << bit)) == 0) {{
			continue;
		}}
		if (p[3] && isTriggerSet({crater})) {{
			continue; /* File City South's crack has become the crater */
		}}
		if (p[4] + p[6] < screenX - 40 || p[4] > screenX + 360 || p[5] + p[7] < screenY - 60 || p[5] > screenY + 300) {{
			continue;
		}}
		/* added last, drawn first: the glint, then the sheen, the rim, the dark body under them */
		mid = (uint16_t)p[8] | ((uint32_t)(uint16_t)p[9] << 16);
		gx = 2 + (tick >> 2) % (p[6] > 5 ? p[6] - 4 : 1);
		if (mid & (1 << gx)) {{
			dw12DetailsQuad((p[4] + gx) * 16, (p[5] + p[7] / 2) * 16 + 8, (p[4] + gx + 1) * 16,
			                (p[5] + p[7] / 2) * 16 + 8, 0, 32, {rgb(P["glint"])}, screenX, screenY);
		}}
		k = 7 + (tick / 5) % 4;
		dw12DetailsSprite(p[4], p[5], p[6], p[7], p[10 + k], p[21 + k], 1, {CLUT_ADD}, screenX, screenY);
		k = 1 + (tick / 3) % 6;
		dw12DetailsSprite(p[4], p[5], p[6], p[7], p[10 + k], p[21 + k], 1, {CLUT_ADD}, screenX, screenY);
		dw12DetailsSprite(p[4], p[5], p[6], p[7], p[10], p[21], 2, {CLUT_SUB}, screenX, screenY);
	}}
}}

"""


def main():
    a = sys.argv[1:]
    dw1, reg_path = Path(a[0]), Path(a[1])
    import json
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    two, three = int(opt(a, "--two", "791")), int(opt(a, "--three", "792"))
    end, crater = int(opt(a, "--end", "789")), int(opt(a, "--crater", "796"))
    free_check(dw1)
    data, report = build(dw1, reg)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dw1_src_edit as G
    G.root = dw1
    body = code(data, two, three, end, crater)

    def overworld_c(s):
        s = G.rep(s, "void clearMapObjects(LocalMapObjectInstance *instances)\n{",
                  body + "void clearMapObjects(LocalMapObjectInstance *instances)\n{")
        return G.rep(s, "\n}\n\nvoid renderMist(void)\n{",
                     "\n\tdw12RenderDetails(screenX, screenY); /* dw12 G11: File City's ground details */\n}\n\n"
                     "void renderMist(void)\n{")

    def map_c(s):
        s = G.rep(s, "void loadMap(int16_t mapId);\n",
                  "void loadMap(int16_t mapId);\nvoid dw12DetailsUpload(int32_t mapId); /* dw12 G11 (overworld.c) */\n")
        return G.rep(s, "\tCURRENT_SCREEN = mapId;\n",
                     "\tCURRENT_SCREEN = mapId;\n\tdw12DetailsUpload(mapId); /* dw12 G11: File City's ground details */\n")

    G.edit("src/main/overworld.c", overworld_c)
    G.edit("src/main/map.c", map_c)
    print(f"G11 details: from {two} / {three}, off at {end} (File City South's puddle also from {crater}); " +
          "; ".join(report))


if __name__ == "__main__":
    main()
