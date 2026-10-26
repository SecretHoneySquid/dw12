# Collision painting over a screen's picture: export the 100 x 100 grid as an indexed layer the size of the background (each pixel = the value of the cell seen there), paint it in an image editor, import it back by sampling every visible cell's centre.
#   python map_paint.py export <map folder> <layer.png>     (also writes <layer>_preview.png: the layer over the picture)
#   python map_paint.py import <map folder> <layer.png>     (rewrites the folder's collision.png; cells not in the
#                                                            picture keep their value)
#   python map_paint.py check <map folder>                  (export + import without edits must change nothing)
# Palette index = collision value: 0 walkable, 128 blocked, 51..79 step-on, 80..109 press X, 110..119 exit 0..9,
# 120 toilet. Keep the PNG indexed with this palette when painting (Aseprite, GIMP: indexed mode).
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
import map_view as V  # noqa: E402
import png8  # noqa: E402


def palette():
    pal = [(60, 60, 60)] * 256
    pal[0] = (0, 200, 0)
    pal[0x80] = (200, 0, 0)
    for v in range(51, 80):
        pal[v] = (255, 200 - (v - 51) * 4, 0)
    for v in range(80, 110):
        pal[v] = (0, 255 - (v - 80) * 4, 160)
    for v in range(110, 120):
        pal[v] = (0, 80 + (v - 110) * 16, 255)
    pal[120] = (200, 80, 255)
    return pal


def centres(screen):
    """{cell index: background pixel of its centre} for the cells whose centre is in the picture."""
    s, proj = screen["setup"], V.camera(screen["setup"])
    w, h = s["width"] * M.TILE, s["height"] * M.TILE
    out = {}
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            q = proj(V.cell_centre(tx, tz))
            if q and 0 <= q[0] < w and 0 <= q[1] < h:
                out[tz * M.GRID + tx] = (int(q[0]), int(q[1]))
    return out


def export(screen, coll):
    s, proj = screen["setup"], V.camera(screen["setup"])
    w, h = s["width"] * M.TILE, s["height"] * M.TILE
    layer = Image.new("P", (w, h), 0x80)          # outside the floor: blocked
    layer.putpalette([v for c in palette() for v in c])
    d = ImageDraw.Draw(layer)
    cells = sorted(range(M.GRID * M.GRID), key=lambda i: -(i // M.GRID))   # far rows first, near rows over them
    for i in cells:
        pts = [proj(c) for c in V.cell_corners(i % M.GRID, i // M.GRID)]
        if None not in pts:
            d.polygon(pts, fill=coll[i])
    for i, (x, y) in centres(screen).items():   # every visible cell keeps its own value at its centre
        layer.putpixel((x, y), coll[i])
    return layer


def import_layer(screen, coll, layer_bytes, w):
    new = bytearray(coll)
    for i, (x, y) in centres(screen).items():
        new[i] = layer_bytes[y * w + x]
    return bytes(new)


def main():
    a = sys.argv[1:]
    if len(a) < 2 or a[0] not in ("export", "import", "check"):
        sys.exit("usage: map_paint.py export|import <map folder> <layer.png> | check <map folder>")
    d = Path(a[1])
    screen, images, bg, coll = M.read_dir(d)
    if a[0] == "export":
        layer = export(screen, coll)
        png8.write(a[2], layer.width, layer.height, layer.tobytes(), palette())
        pic = V.render(screen, bg, coll, 1, grid=False).convert("RGBA")
        over = layer.convert("RGBA")
        over.putalpha(110)
        Image.alpha_composite(pic, over).convert("RGB").save(str(Path(a[2]).with_name(Path(a[2]).stem + "_preview.png")))
        print(f"{d} -> {a[2]} ({len(centres(screen))} cells visible)")
    elif a[0] == "import":
        w, h, px, _ = png8.read(a[2], match=palette())
        new = import_layer(screen, coll, px, w)
        changed = sum(1 for x, y in zip(coll, new) if x != y)
        M.write_dir(d, screen, images, bg, new)
        print(f"{a[2]} -> {d / 'collision.png'}: {changed} cells changed")
    else:
        layer = export(screen, coll)
        new = import_layer(screen, coll, layer.tobytes(), layer.width)
        changed = [i for i in range(len(coll)) if coll[i] != new[i]]
        print(f"{d}: {len(centres(screen))} visible cells, {len(changed)} change on export + import")
        sys.exit(1 if changed else 0)


if __name__ == "__main__":
    main()
