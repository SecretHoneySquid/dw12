# Make 16x16 4bpp chart icons (two frames: normal + "selected" variant) for built species by rendering the idle pose small and quantizing to 15 colours + transparency; writes a preview PNG.
#   python species_icon.py <species dir> [<species dir> ...] --preview <out.png>
import json
import math
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import render_preview as R  # noqa: E402
import tim as T  # noqa: E402

ICON = 16
SUPER = 6          # render at 96x96, then box-filter down to 16x16
BG = (60, 60, 70)  # render_preview background


def render_small(species_dir, yaw=-math.pi * 0.2):
    d = Path(species_dir)
    meta = json.loads(next(d.glob("*.json")).read_text())
    stem, skel, n = meta["stem"], [tuple(x) for x in meta["skeleton"]], meta["bone_count"]
    mmd = M.Mmd.parse((d / f"{stem}.MMD").read_bytes())
    tim, _ = T.Tim.parse((d / f"{stem}.TIM").read_bytes(), 0)
    vals = A.play(mmd.anim.anims[mmd.anim.table[0]], n, ticks=1, keep_root=True)[0]
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in vals[1:]]
    with tempfile.TemporaryDirectory() as tmp:
        M.export_obj(mmd, tim, skel, M.world_matrices(skel, pose), tmp, "icon")
        vs, vts, faces, tex = R.load_obj(str(Path(tmp) / "icon.obj"))
        old = R.SIZE
        R.SIZE = ICON * SUPER
        try:
            img = R.render_view(vs, vts, faces, tex, yaw)
        finally:
            R.SIZE = old
    return img


def boost(c, gain=1.35, sat=1.4):
    """Brighter, more saturated: DW1's chart sprites are bright and flat, model textures are dark."""
    m = sum(c) / 3
    return tuple(max(0, min(255, int((m + (v - m) * sat) * gain))) for v in c)


def downscale(img):
    """Box filter to 16x16; a pixel is transparent when most of its block is background."""
    out = []
    for y in range(ICON):
        row = []
        for x in range(ICON):
            px = [img[y * SUPER + j][x * SUPER + i] for j in range(SUPER) for i in range(SUPER)]
            fg = [tuple(p[:3]) for p in px if tuple(p[:3]) != BG]
            if len(fg) < len(px) * 0.4:
                row.append(None)
            else:   # most common colour (coarsely binned) keeps sprite-like flat colours instead of a blurry average
                bins = {}
                for p in fg:
                    bins.setdefault(tuple(c // 24 for c in p), []).append(p)
                b = max(bins.values(), key=len)
                row.append(boost(tuple(sum(p[k] for p in b) // len(b) for k in range(3))))
        out.append(row)
    return out


def quantize(icon, colors=14):
    """Median-cut to <= colors entries; index 0 = transparent, 1 = dark outline."""
    pts = [p for row in icon for p in row if p is not None]
    boxes = [pts]
    while len(boxes) < colors and any(len(b) > 1 for b in boxes):
        b = max((b for b in boxes if len(b) > 1), key=lambda b: max(max(p[k] for p in b) - min(p[k] for p in b) for k in range(3)))
        k = max(range(3), key=lambda k: max(p[k] for p in b) - min(p[k] for p in b))
        b.sort(key=lambda p: p[k])
        boxes.remove(b)
        boxes += [b[:len(b) // 2], b[len(b) // 2:]]
    pal = [tuple(sum(p[k] for p in b) // len(b) for k in range(3)) for b in boxes if b]
    pal = [(0, 0, 0), (16, 16, 24)] + pal
    idx = [[0 if p is None else 2 + min(range(len(pal) - 2), key=lambda i: sum((p[k] - pal[i + 2][k]) ** 2 for k in range(3)))
            for p in row] for row in icon]
    # DW1-style dark outline around the silhouette
    for y in range(ICON):
        for x in range(ICON):
            if idx[y][x] == 0 and any(0 <= y + dy < ICON and 0 <= x + dx < ICON and idx[y + dy][x + dx] > 1
                                      for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0))):
                idx[y][x] = 1
    return idx, pal


def main():
    a = sys.argv[1:]
    if "--preview" not in a:
        sys.exit("usage: species_icon.py <species dir> ... --preview <out.png>")
    out = a[a.index("--preview") + 1]
    dirs = a[:a.index("--preview")]
    scale = 6
    tiles = []
    for d in dirs:
        idx, pal = quantize(downscale(render_small(d)))
        tiles.append([[pal[i] if i else (40, 40, 48) for i in row] for row in idx])
        print(f"{Path(d).name}: {len(pal)} colours")
    rows = []
    for y in range(ICON * scale):
        row = []
        for t in tiles:
            row += [c for c in t[y // scale] for _ in range(scale)] + [(90, 90, 90)] * 4
        rows.append(row)
    T.write_png(out, len(rows[0]), len(rows), rows)


if __name__ == "__main__":
    main()
