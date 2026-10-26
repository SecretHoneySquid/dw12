# Draws a DW1 screen with its collision grid, exits, arrival points, event spots and NPCs projected onto the background through the map's own camera (GsSetRefView2 + projection), to check a map's data against its picture.
#   python map_view.py <screen id | decoded dir> <out.png> [--disc PATH] [--scale 2] [--no-grid]
# The background sits centred on the camera axis (setupMap: cameraX + DRAWING_OFFSET_X = width / 2), so a world point
# lands at background pixel (W / 2 + h * x / z, H / 2 + h * y / z) in view space. Collision cells are 100 units, cell
# (50, 50) has its corner at the origin, z grows upwards in the grid (getTileTrigger); the ground is y = 0.
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
from dw1_disc import iso_files  # noqa: E402

KINDS = [  # (test, label, RGBA)
    (lambda v: v == 0x80, "blocked", (220, 40, 40, 90)),
    (lambda v: 110 <= v < 120, "exit", (40, 120, 255, 150)),
    (lambda v: 51 <= v < 80, "step-on", (255, 200, 0, 140)),
    (lambda v: 80 <= v < 110, "press X", (40, 220, 90, 150)),
    (lambda v: v == 120, "toilet", (200, 80, 255, 140)),
]


# the camera math lives in dw1_map.py (no PIL there: the disc build uses it)
ground_point, cell_at, camera, cell_corners, cell_centre = (M.ground_point, M.cell_at, M.camera, M.cell_corners,
                                                            M.cell_centre)


def render(screen, background, collision, scale=2, grid=True):
    s = screen["setup"]
    w, h, bg = background
    pal = [M.ps1_rgb(c) for c in screen["tfs"]["palettes"][0]] if screen["tfs"]["palettes"] else [(i, i, i) for i in range(256)]
    img = Image.frombytes("P", (w, h), bg)
    img.putpalette([v for c in pal for v in c])
    img = img.convert("RGBA").resize((w * scale, h * scale), Image.NEAREST)
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    proj = camera(s)
    P = lambda p: (lambda q: (q[0] * scale, q[1] * scale) if q else None)(proj(p))  # noqa: E731
    labels = {}
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            v = collision[tz * M.GRID + tx]
            kind = next((k for k in KINDS if k[0](v)), None)
            pts = [P(c) for c in cell_corners(tx, tz)]
            if None in pts:
                continue
            if kind:
                d.polygon(pts, fill=kind[2])
                if kind[1] != "blocked":
                    labels.setdefault(v, []).append(cell_centre(tx, tz))
            elif grid and v == 0:
                d.polygon(pts, outline=(255, 255, 255, 40))
    for v, cells in labels.items():   # one label per value, at its cells' middle
        cx = sum(c[0] for c in cells) / len(cells)
        cz = sum(c[2] for c in cells) / len(cells)
        q = P((cx, 0, cz))
        if q:
            ex = screen["entities"]["exits"][v - 110] if 110 <= v < 120 else None
            text = f"exit {v - 110} -> {ex['target_screen']}:{ex['target_exit']}" if ex else f"{v}"
            d.text((q[0] - 3 * len(text), q[1] - 5), text, fill=(255, 255, 255, 255), stroke_width=2,
                   stroke_fill=(0, 0, 0, 255))
    for i, ex in enumerate(screen["entities"]["exits"]):   # arrival points (where exit i of the target lands)
        if ex["target_screen"] == -1 and not any((ex["spawn_x"], ex["spawn_z"])):
            continue
        p0 = P((ex["spawn_x"], ex["spawn_y"], ex["spawn_z"]))
        a = ex["rotation"] / 4096 * 2 * math.pi
        # facing: rotation 0 looks down the screen (-z), 1024 to -x (retail arrivals: TWNB01 exit 1 = 0 at the top)
        p1 = P((ex["spawn_x"] - 150 * math.sin(a), ex["spawn_y"], ex["spawn_z"] - 150 * math.cos(a)))
        if p0 and p1:
            d.line([p0, p1], fill=(0, 255, 255, 255), width=3)
            d.ellipse([p0[0] - 6, p0[1] - 6, p0[0] + 6, p0[1] + 6], outline=(0, 255, 255, 255), width=3)
            d.text((p0[0] + 8, p0[1] - 6), f"in {i}", fill=(0, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
    for n, npc in enumerate(screen["entities"]["npcs"]):
        way = [P(tuple(wp)) for wp in npc["waypoints"]]
        way = [q for q in way if q]
        if len(way) > 1:
            d.line(way, fill=(255, 120, 255, 200), width=2)
        q = P((npc["x"], npc["y"], npc["z"]))
        if q:
            d.rectangle([q[0] - 6, q[1] - 6, q[0] + 6, q[1] + 6], outline=(255, 120, 255, 255), width=3)
            d.text((q[0] + 8, q[1] - 6), f"NPC {n}: type {npc['type']}, talk {npc['script']}", fill=(255, 160, 255, 255),
                   stroke_width=2, stroke_fill=(0, 0, 0, 255))
    out = Image.alpha_composite(img, over)
    d = ImageDraw.Draw(out)
    y = 4
    for _, name, col in KINDS:   # legend
        d.rectangle([4, y, 16, y + 10], fill=col[:3] + (255,))
        d.text((20, y - 1), name, fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
        y += 14
    d.text((4, y), "cyan: arrival points / facing; pink: NPCs, paths", fill=(255, 255, 255), stroke_width=2,
           stroke_fill=(0, 0, 0))
    return out.convert("RGB")


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit("usage: map_view.py <screen id | decoded dir> <out.png> [--disc PATH] [--scale 2] [--no-grid]")
    scale = int(a[a.index("--scale") + 1]) if "--scale" in a else 2
    if Path(a[0]).is_dir():
        screen, _, bg, coll = M.read_dir(a[0])
    else:
        disc = a[a.index("--disc") + 1] if "--disc" in a else str(M.DISC)
        files = iso_files(disc, by_path=True)
        stem, _ = M.resolve(a[0], files)
        screen, _, bg, coll = M.decode_map(M.read_file(disc, files, stem + ".MAP"), M.read_file(disc, files, stem + ".TFS"))
    render(screen, bg, coll, scale, "--no-grid" not in a).save(a[1])
    print(f"{a[0]} -> {a[1]}")


if __name__ == "__main__":
    main()
