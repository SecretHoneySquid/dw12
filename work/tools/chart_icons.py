# Build the one-screen evolution chart: every partner Digimon in level columns (rows grouped by egg line, Champions and Ultimates near their parents), the new ones' 16x16 icons fitted to an SBOY palette and packed for VRAM upload; writes JSON for g5_patch_sources.py and a preview PNG of the whole chart.
#   python chart_icons.py <dw1 decomp root> <disks/us> <species.json> <species build dir> <g1 mods dir> <g4_proposal.json> <out.json> <preview.png>
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402
import species_icon as I  # noqa: E402
import tim as T  # noqa: E402

# SBOY.TIM (chart icon sheet): VRAM (512, 256), 4bpp, 256x256 pixels; tpage 0x18; 16 palettes at (112, 488+k), 0..4 = EVO_CHART_VIEW_COLORS
FREE_CELLS = [(64 + 16 * k, 160) for k in range(12)]   # empty in retail: written once per chart visit
MEDAL_CELLS = [(16 * k, 176) for k in range(16)]       # medal pictures (only the medal screen shows them):
                                                        # overwritten while the chart is open, restored on leaving
RECT_A = (64, 160, 192, 16)    # u, v, width px, height (covers FREE_CELLS)
RECT_B = (0, 176, 96, 16)      # covers the MEDAL_CELLS in use (at least the first 6, as before)
# layout (screen pixels; a box is 18 px with its border, drawn at posX - 1): levels left to right, each in its own frame
GROUPS = [(1, 1), (2, 1), (3, 3), (4, 5), (5, 4)]   # (level, columns): Fresh, In-Training, Rookie, Champion, Ultimate
# (Champions: 6 columns since G10 added Infermon, the 36th; PAD 2 keeps the chart within the 320-pixel screen.
# 2026-11-27, agent AK: the same 9 columns split 5 / 4: Kiwimon retired leaves 34 Champions (35 cells), MetalGarurumon,
# Seraphimon and Magnadramon raisable make 23 Ultimates (28 cells; 3 columns held 21))
PITCH, ROWS, TOP, LEFT, PAD, GAP, FRAME_Y = 20, 7, 0x2B, 14, 2, 3, 0x27
FRAME_RGB = {1: (165, 90, 115), 2: (110, 45, 90), 3: (15, 80, 130), 4: (0, 135, 65), 5: (175, 100, 45)}   # retail fills


def sboy(disk):
    return T.Tim.parse((Path(disk) / "ETCDAT/SBOY.TIM").read_bytes(), 0)[0]


def veedramon_dir(dw1, disk, g1_mods, tmp):
    """A species-style folder for G1's Veedramon (Greymon skeleton, ALLTIM slot 180) so species_icon can render it."""
    d = Path(tmp) / "VEED"
    d.mkdir()
    (d / "VEED.MMD").write_bytes((Path(g1_mods) / "VEED.MMD").read_bytes())
    alltim = (Path(g1_mods) / "ALLTIM.TIM").read_bytes()
    (d / "VEED.TIM").write_bytes(alltim[180 * T.ALLTIM_SLOT:181 * T.ALLTIM_SLOT])
    stem, bones, skn = M.load_types(dw1)[5]
    (d / "VEED.json").write_text(json.dumps({"stem": "VEED", "bone_count": bones,
                                             "skeleton": M.load_skeleton(dw1, skn)}))
    return d


def fit(icon, palettes):
    """Best palette (by squared error) and the 16x16 index grid; index 0 transparent, darkest colour as outline."""
    best = None
    for k, pal in enumerate(palettes):
        # index 0 must be the transparent 0x0000 (SBOY palette 15 has white there: a white square); 7 is all zero
        if pal[0] != (0, 0, 0, 0) or all(c[:3] == (0, 0, 0) for c in pal):
            continue
        cols = [(i, c[:3]) for i, c in enumerate(pal) if i]
        err, grid = 0, []
        for row in icon:
            out = []
            for p in row:
                if p is None:
                    out.append(0)
                    continue
                i, c = min(cols, key=lambda ic: sum((p[j] - ic[1][j]) ** 2 for j in range(3)))
                err += sum((p[j] - c[j]) ** 2 for j in range(3))
                out.append(i)
            grid.append(out)
        if best is None or err < best[0]:
            best = (err, k, grid)
    _, k, grid = best
    dark = min((i for i in range(1, 16)), key=lambda i: sum(palettes[k][i][:3]))
    n = len(grid)
    for y in range(n):
        for x in range(n):
            if grid[y][x] == 0 and any(0 <= y + dy < n and 0 <= x + dx < n and grid[y + dy][x + dx] not in (0, dark)
                                       for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0))):
                grid[y][x] = dark
    return k, grid


def pack(rect, cells, grids):
    """Halfwords for a VRAM rect (4 pixels per halfword, low nibble first) holding each grid at its cell."""
    u0, v0, w, h = rect
    px = [[0] * w for _ in range(h)]
    for (u, v), g in zip(cells, grids):
        for y in range(16):
            for x in range(16):
                px[v - v0 + y][u - u0 + x] = g[y][x]
    return [px[y][x] | px[y][x + 1] << 4 | px[y][x + 2] << 8 | px[y][x + 3] << 12 for y in range(h) for x in range(0, w, 4)]


def originals(dw1):
    """{type: (u, v, clut)} of the retail chart icons (EVO_CHART_BOXES[i] is type i + 1)."""
    src = (Path(dw1) / "src/main/game_menu.c").read_text(encoding="utf-8")
    body = src[src.index("EvoChartEntry EVO_CHART_BOXES[61] = {"):]
    body = body[:body.index("};")]
    rows = re.findall(r"\{ (0x\w+), (0x\w+), (0x\w+), (0x\w+), (0x\w+), (0x\w+) \}", body)
    return {i + 1: (int(r[2], 16), int(r[3], 16), int(r[4], 16)) for i, r in enumerate(rows)}


def layout(name, lvl, paths):
    """{type: (posX, posY)} and the level frames, from the evolution tree."""
    types = [t for t in lvl if lvl[t] in (1, 2, 3, 4, 5) and (t <= 61 or t >= 180)]
    by = {L: [t for t in types if lvl[t] == L] for L in (1, 2, 3, 4, 5)}
    parents = {t: [s for s in types if t in paths.get(s, [])] for t in types}
    place = {}
    # Rookies: one block of rows per In-Training (egg) line, 3 per row; Fresh and In-Training on the line's first row
    row = 0
    for it in sorted(by[2]):
        kids = [t for t in paths.get(it, []) if lvl.get(t) == 3 and t not in place]
        if not kids:
            continue
        # a line with one Rookie shares an earlier line's row when that row has a free Rookie slot and free Fresh /
        # In-Training cells (the 2026-11-12 restage: Kuramon -> Tsumemon -> Keramon on Tanemon's second row; a row of
        # its own would be the 8th of 7)
        shared = [r for r in range(row) if (2, 0, r) not in place.values() and (1, 0, r) not in place.values()
                  and any((3, c, r) not in place.values() for c in range(3))] if len(kids) == 1 else []
        if shared:
            r = shared[-1]
            place[kids[0]] = (3, next(c for c in range(3) if (3, c, r) not in place.values()), r)
            place[it] = (2, 0, r)
            for f in by[1]:
                if it in paths.get(f, []):
                    place[f] = (1, 0, r)
            continue
        for k, t in enumerate(kids):
            place[t] = (3, k % 3, row + k // 3)
        place[it] = (2, 0, row)
        for f in by[1]:
            if it in paths.get(f, []):
                place[f] = (1, 0, row)
        row += (len(kids) + 2) // 3
    free = [(r, c) for r in range(ROWS - 1, -1, -1) for c in range(3) if (3, c, r) not in place.values()]
    for t in sorted(t for t in by[3] if t not in place):     # Rookies of no In-Training (Kunemon): a free slot
        r, c = free.pop(0)
        place[t] = (3, c, r)
    for f in sorted(t for t in by[1] if t not in place):     # a Fresh that skips In-Training (G10 Tsumemon): on
        kid = next((t for t in paths.get(f, []) if t in place), None)   # its Rookie's row, or the nearest free one
        used = {r for g, _, r in place.values() if g == 1}
        rows = sorted((r for r in range(ROWS) if r not in used), key=lambda r: abs(r - (place[kid][2] if kid else 0)))
        if rows:
            place[f] = (1, 0, rows[0])
    for L, ncol in ((4, dict(GROUPS)[4]), (5, dict(GROUPS)[5])):   # Champions, Ultimates: near their parents' rows
        def bary(t):
            ps = [place[p][2] + place[p][1] * 0.1 for p in parents[t] if p in place]
            return (sum(ps) / len(ps) if ps else ROWS, t)
        for k, t in enumerate(sorted(by[L], key=bary)):
            place[t] = (L, k % ncol, k // ncol)
    bad = [name.get(t, t) for t, (g, c, r) in place.items() if r >= ROWS]
    missing = [name.get(t, t) for t in types if t not in place]
    if bad or missing:
        sys.exit(f"chart layout: rows overflow for {bad}; not placed: {missing}")
    xs, frames, x = {}, [], LEFT
    for L, ncol in GROUPS:
        xs[L] = x + PAD + 1
        w = (ncol - 1) * PITCH + 18 + 2 * PAD
        frames.append({"level": L, "x": x, "y": FRAME_Y, "w": w, "h": (ROWS - 1) * PITCH + 18 + 2 * PAD + 2})
        x += w + GAP
    return {t: (xs[g] + c * PITCH, TOP + r * PITCH) for t, (g, c, r) in place.items()}, frames


HAND_CLUT0, HAND_MAX = 16, 16  # own palettes of hand-drawn icons: VRAM (112, 504..511) then (128, 504..511), no model's


def clut_block(pals):
    """The VRAM rect and words that hold the hand icons' palettes: palette n at (112 + 16 * (n // 8), 504 + n % 8)
    (dw12ChartClut in g5_patch_sources.py), one rect 16 or 32 wide."""
    if not pals:
        return {"clut_rect": [112, 504, 16, 0], "cluts": []}
    cols, rows = (len(pals) + 7) // 8, min(len(pals), 8)
    words = [w for r in range(rows) for c in range(cols)
             for w in (pals[c * 8 + r] if c * 8 + r < len(pals) else [0] * 16)]
    return {"clut_rect": [112, 504, 16 * cols, rows], "cluts": words}


def median_cut(px, n):
    """Up to n (r, g, b) colours for the pixels px. n or fewer distinct colours are kept exactly (a hand-made icon);
    otherwise the box with the widest channel is split at the median of its distinct colours (not of its pixels, so a
    colour covering most of the icon cannot take every split and blend the small accents), each box averaged."""
    distinct = sorted(set(px))
    if not distinct:
        return [(0, 0, 0)]
    if len(distinct) <= n:
        return distinct
    count = {}
    for c in px:
        count[c] = count.get(c, 0) + 1
    boxes = [distinct]
    while len(boxes) < n:
        spans = [(max(max(c[k] for c in b) - min(c[k] for c in b) for k in range(3)) if len(b) > 1 else -1, i)
                 for i, b in enumerate(boxes)]
        span, i = max(spans)
        if span <= 0:
            break
        b = boxes.pop(i)
        k = max(range(3), key=lambda ch: max(c[ch] for c in b) - min(c[ch] for c in b))
        b.sort(key=lambda c: c[k])
        boxes += [b[:len(b) // 2], b[len(b) // 2:]]
    return [tuple(sum(c[k] * count[c] for c in b) // sum(count[c] for c in b) for k in range(3)) for b in boxes]


def shrink_sprite(path, bg, crop=None, dark_luma=20, cover=0.3, dark_share=0.5):
    """A bigger pixel-art sprite as 16 x 16 (r, g, b) or None rows: its bounding box (or crop x0, y0, x1, y1) scaled to
    fit, centred and standing on the bottom edge. Each block votes: mostly background -> None, mostly outline (luma
    below dark_luma) -> black, else the block's most common colour (so colours stay crisp, outlines stay lines)."""
    w, h, px = T.read_png(path)
    sprite = [[sum(abs(p - q) for p, q in zip(c3, bg)) > 60 for c3 in row] for row in px]
    if crop:
        x0, y0, x1, y1 = crop
    else:
        xs = [x for row in sprite for x, s in enumerate(row) if s]
        ys = [y for y, row in enumerate(sprite) if any(row)]
        x0, x1, y0, y1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
    side = max(x1 - x0, y1 - y0) / 16
    ox, oy = x0 - (side * 16 - (x1 - x0)) / 2, y0 - (side * 16 - (y1 - y0))
    out = []
    for j in range(16):
        row = []
        for i in range(16):
            bx0, bx1 = max(int(round(ox + i * side)), 0), min(int(round(ox + (i + 1) * side)), w)
            by0, by1 = max(int(round(oy + j * side)), 0), min(int(round(oy + (j + 1) * side)), h)
            cells = [(y, x) for y in range(by0, by1) for x in range(bx0, bx1)]
            lit = [px[y][x] for y, x in cells if sprite[y][x]]
            if not cells or len(lit) < cover * len(cells):
                row.append(None)
                continue
            dark = [c3 for c3 in lit if 0.3 * c3[0] + 0.6 * c3[1] + 0.1 * c3[2] < dark_luma]
            if len(dark) > dark_share * len(lit):
                row.append((16, 8, 8))
                continue
            light = [c3 for c3 in lit if c3 not in dark] if dark else lit
            votes = {}
            for c3 in light:
                votes.setdefault(tuple(v // 24 for v in c3), []).append(c3)
            best = max(votes.values(), key=len)
            row.append(tuple(sum(c3[k] for c3 in best) // len(best) for k in range(3)))
        out.append(row)
    return out


def hand_icons():
    """{Digimon name: (16x16 index grid, 16 BGR555 words)} from work/species/chart_icons.json: the named cells of the
    user's icon sheet, sampled at pixel centres, the sheet's background transparent (index 0), 15 colours of their own."""
    root = Path(__file__).resolve().parents[2]
    cfg_path = root / "work/species/chart_icons.json"
    if not cfg_path.exists():
        return {}
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    src = root / cfg["sheet"]
    if not src.exists():
        print(f"chart: no icon sheet at {src}: rendered icons only")
        return {}
    w, h, px = T.read_png(src)
    g, bg = cfg["grid"], cfg["background"]
    out = {}
    for name, cell in cfg["icons"].items():
        if isinstance(cell, dict) and cell.get("native"):   # a finished 16 x 16 icon on a plain background
            iw, ih, ipx = T.read_png(root / cell["file"])
            if (iw, ih) != (16, 16):
                sys.exit(f"{cell['file']}: {iw}x{ih}, a native icon must be 16x16")
            lit = [[sum(abs(p - q) for p, q in zip(c3, cell["background"])) > 8 for c3 in row] for row in ipx]
            rgb = ipx
        elif isinstance(cell, dict):   # a bigger sprite of its own, shrunk (shrink_sprite)
            rgb = shrink_sprite(root / cell["file"], cell["background"], cell.get("crop"), cell.get("dark", 20))
            lit = [[c3 is not None for c3 in row] for row in rgb]
            rgb = [[c3 or (0, 0, 0) for c3 in row] for row in rgb]
        else:                          # a cell of the icon sheet, sampled at its pixel centres
            r, c = map(int, cell.split(","))
            x0, y0 = g["x0"] + c * g["pitch"], g["y0"] + r * g["pitch"]
            rgb = [[px[min(int(y0 + (j + 0.5) * g["pixel"]), h - 1)][min(int(x0 + (i + 0.5) * g["pixel"]), w - 1)]
                    for i in range(16)] for j in range(16)]
            lit = [[sum(abs(p - q) for p, q in zip(c3, bg)) > 8 for c3 in row] for row in rgb]
        cols = median_cut([c3 for row, m in zip(rgb, lit) for c3, k in zip(row, m) if k], 15)
        grid = [[1 + min(range(len(cols)), key=lambda n: sum((p - q) ** 2 for p, q in zip(c3, cols[n]))) if k else 0
                 for c3, k in zip(row, m)] for row, m in zip(rgb, lit)]

        def word(c3):   # BGR555; pure black gets the STP bit (0x0000 is transparent)
            v = (c3[0] >> 3) | ((c3[1] >> 3) << 5) | ((c3[2] >> 3) << 10)
            return v or 0x8000
        out[name] = (grid, [0] + [word(c3) for c3 in cols] + [0] * (15 - len(cols)))
    return out


def main():
    a = sys.argv[1:]
    if len(a) != 8:
        sys.exit("usage: chart_icons.py <dw1 root> <disks/us> <species.json> <species dir> <g1 mods> <g4_proposal.json> <out.json> <preview.png>")
    dw1, disk, species_json, build, g1_mods, proposal, out, preview = a
    # hidden species are never on the chart; leaving them out also keeps a hidden copy with a shown name (the final
    # boss DIAX, "Diaboromon") from replacing the partner's model in the name -> build folder map below
    stems = [s["stem"] for s in json.loads(Path(species_json).read_text())["species"] if not s.get("hidden")]
    prop = json.loads(Path(proposal).read_text(encoding="utf-8"))
    evo = Path(__file__).resolve().parents[1] / "out/dw1_evo_data.json"   # work/tools/dw1_evo_data.py writes it
    if not evo.exists():
        sys.exit(f"{evo} is missing: run work/tools/dw1_evo_data.py first")
    import evo_aim
    ids, name, lvl, _, paths = evo_aim.tree(json.loads(evo.read_text(encoding="utf-8")), prop)
    pos, frames = layout(name, lvl, paths)
    retail = originals(dw1)
    sheet = sboy(disk)
    palettes = [sheet.palette(k) for k in range(16)]   # all SBOY palettes: CLUT value 0x7a07 + 0x40 * k
    dirs = {json.loads((Path(build) / s / f"{s}.json").read_text())["name"]: Path(build) / s for s in stems}
    new = sorted(t for t in pos if t >= 180)
    cells = FREE_CELLS + MEDAL_CELLS
    if len(new) > len(cells):
        sys.exit(f"{len(new)} new Digimon but only {len(cells)} icon cells")
    boxes, grids_a, grids_b, icon_of, hand_pal = [], [], [], {}, []
    hand = hand_icons()
    with tempfile.TemporaryDirectory() as tmp:
        for i, t in enumerate(new):
            if name[t] in hand and len(hand_pal) < HAND_MAX:   # the user's icon, with its own palette
                grid, words = hand[name[t]]
                k = HAND_CLUT0 + len(hand_pal)
                hand_pal.append(words)
            else:                                              # rendered from the model, fitted to an SBOY palette
                d = veedramon_dir(dw1, disk, g1_mods, tmp) if t == 180 else dirs[name[t]]
                k, grid = fit(I.downscale(I.render_small(d)), palettes)
            (grids_a if i < len(FREE_CELLS) else grids_b).append(grid)
            u, v = cells[i]
            icon_of[t] = (u, v, k, grid)
    for t in sorted(pos, key=lambda t: (pos[t][0], pos[t][1])):
        u, v, k = icon_of[t][:3] if t >= 180 else retail[t]
        boxes.append({"type": t, "name": name[t], "level": lvl[t], "posX": pos[t][0], "posY": pos[t][1],
                      "u": u, "v": v, "clut": k})
    rect_b = (RECT_B[0], RECT_B[1], max(RECT_B[2], 16 * len(grids_b)), RECT_B[3])
    data = {"rect_a": RECT_A, "rect_b": rect_b, "icons_a": pack(RECT_A, FREE_CELLS[:len(grids_a)], grids_a),
            "icons_b": pack(rect_b, MEDAL_CELLS[:len(grids_b)], grids_b), "boxes": boxes, "frames": frames,
            "hand_palettes": hand_pal, **clut_block(hand_pal)}
    Path(out).write_text(json.dumps(data), encoding="utf-8")
    palettes = palettes + [[((w & 31) * 255 // 31, ((w >> 5) & 31) * 255 // 31, ((w >> 10) & 31) * 255 // 31, w >> 15)
                            for w in p] for p in hand_pal]
    # preview: the chart as the game draws it with every Digimon raised, 3x
    idx = sheet.indices()
    S = 3
    img = [[(40, 44, 60)] * (320 * S) for _ in range(200 * S)]

    def rect(x, y, w, h, c):
        for yy in range(max(y, 0) * S, min(y + h, 200) * S):
            img[yy][x * S:(x + w) * S] = [c] * (w * S)
    for f in frames:
        rect(f["x"], f["y"], f["w"], f["h"], FRAME_RGB[f["level"]])
    for b in boxes:
        rect(b["posX"] - 1, b["posY"] - 1, 18, 18, (135, 135, 135))
        for y in range(16):
            for x in range(16):
                c = icon_of[b["type"]][3][y][x] if b["type"] >= 180 else idx[(b["v"] + y) * sheet.width_px + b["u"] + x]
                if c:
                    rect(b["posX"] + x, b["posY"] + y, 1, 1, palettes[b["clut"]][c][:3])
    T.write_png(preview, 320 * S, 200 * S, img)
    print(f"chart: {len(boxes)} Digimon ({len(new)} new icons, {len(hand_pal)} hand-drawn: {len(grids_a)} in free cells, {len(grids_b)} over medal "
          f"pictures) -> {out}, {preview}")


if __name__ == "__main__":
    main()
