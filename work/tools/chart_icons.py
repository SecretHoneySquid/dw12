# Build the evolution-chart page 2 data for the new Digimon: 16x16 icons quantized to one of the chart's 5 SBOY palettes, packed for VRAM upload, plus box positions; writes JSON for g5_patch_sources.py and a preview PNG.
#   python chart_icons.py <dw1 decomp root> <disks/us> <species.json> <species build dir> <g1 mods dir> <g4_proposal.json> <out.json> <preview.png>
import json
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
STEP_X, STEP_Y, TOP = 0x18, 0x13, 0x2B
COLUMNS = {"Rookie": (0x1E, 2), "Champion": (0x97, 2), "Ultimate": (0x110, 1)}   # first box posX, columns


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
    palettes = [p for p in palettes]
    best = None
    for k, pal in enumerate(palettes):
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


def main():
    a = sys.argv[1:]
    if len(a) != 8:
        sys.exit("usage: chart_icons.py <dw1 root> <disks/us> <species.json> <species dir> <g1 mods> <g4_proposal.json> <out.json> <preview.png>")
    dw1, disk, species_json, build, g1_mods, proposal, out, preview = a
    stems = {s["dw2"]: s["stem"] for s in json.loads(Path(species_json).read_text())["species"]}
    names = {}
    for stem in stems.values():
        names[json.loads((Path(build) / stem / f"{stem}.json").read_text())["name"].lower()] = stem
    prop = json.loads(Path(proposal).read_text(encoding="utf-8"))
    sheet = sboy(disk)
    palettes = [sheet.palette(k) for k in range(16)]   # all SBOY palettes: CLUT value 0x7a07 + 0x40 * k
    # page order: Rookies grouped by In-Training, then Champions, then Ultimates (proposal order inside a group)
    order = {"Rookie": [], "Champion": [], "Ultimate": []}
    for n in prop["new"]:
        order[n["level"]].append(n)
    order["Rookie"].sort(key=lambda n: ["Koromon", "Tsunomon", "Tokomon", "Tanemon"].index(n["req"]["from"]))
    entries = [n for lvl in ("Rookie", "Champion", "Ultimate") for n in order[lvl]]
    cells = FREE_CELLS + MEDAL_CELLS
    if len(entries) > len(cells):
        sys.exit(f"{len(entries)} new Digimon but only {len(cells)} icon cells")
    boxes, grids_a, grids_b, tiles = [], [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        for i, n in enumerate(entries):
            d = veedramon_dir(dw1, disk, g1_mods, tmp) if n["type"] == 180 else Path(build) / names[n["name"].lower()]
            k, grid = fit(I.downscale(I.render_small(d)), palettes)
            (grids_a if i < len(FREE_CELLS) else grids_b).append(grid)
            lvl = n["level"]
            x0, ncol = COLUMNS[lvl]
            j = order[lvl].index(n)
            u, v = cells[i]
            boxes.append({"type": n["type"], "name": n["name"], "posX": x0 + (j % ncol) * STEP_X,
                          "posY": TOP + (j // ncol) * STEP_Y, "u": u, "v": v, "clut": k})
            tiles.append([[palettes[k][g][:3] if g else (40, 40, 48) for g in row] for row in grid])
    rect_b = (RECT_B[0], RECT_B[1], max(RECT_B[2], 16 * len(grids_b)), RECT_B[3])
    data = {"rect_a": RECT_A, "rect_b": rect_b, "icons_a": pack(RECT_A, FREE_CELLS[:len(grids_a)], grids_a),
            "icons_b": pack(rect_b, MEDAL_CELLS[:len(grids_b)], grids_b), "boxes": boxes}
    Path(out).write_text(json.dumps(data), encoding="utf-8")
    scale = 5
    rows = []
    for y in range(16 * scale):
        row = []
        for t in tiles:
            row += [c for c in t[y // scale] for _ in range(scale)] + [(90, 90, 90)] * 3
        rows.append(row)
    T.write_png(preview, len(rows[0]), len(rows), rows)
    print(f"{len(boxes)} icons ({len(grids_a)} in free cells, {len(grids_b)} over medal pictures) -> {out}, {preview}")


if __name__ == "__main__":
    main()
