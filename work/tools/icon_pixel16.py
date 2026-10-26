# Pixel-art reduction of a 32x32 sprite (shown at N x on a plain background) to a 16x16 chart icon: its exact pixels, a few flat colours, a 2x2 vote that keeps dark lines, a silhouette outline; writes it on magenta for chart_icons.json (native).
#   python icon_pixel16.py <sprite.png> <shown scale N> <out.png> [--colours 8] [--background 255,255,255] [--no-outline]
import sys
from collections import Counter

import numpy as np
from PIL import Image


def native(path, scale, bg):
    """The sprite's own pixels: the centre of every scale x scale block, and which are not background."""
    a = np.asarray(Image.open(path).convert("RGB")).astype(int)
    h, w = a.shape[0] // scale, a.shape[1] // scale
    px = a[scale // 2::scale, scale // 2::scale][:h, :w]
    return px, np.abs(px - np.array(bg)).sum(-1) > 60


def posterize(px, lit, n):
    """n flat colours (median cut over the lit pixels); each lit pixel's nearest, -1 for background."""
    boxes = [px[lit]]
    while len(boxes) < n:
        i = max(range(len(boxes)), key=lambda j: np.ptp(boxes[j], 0).max() if len(boxes[j]) > 1 else -1)
        b = boxes[i]
        if len(b) < 2:
            break
        ch = int(np.argmax(np.ptp(b, 0)))
        b = b[np.argsort(b[:, ch])]
        boxes[i:i + 1] = [b[:len(b) // 2], b[len(b) // 2:]]
    pal = np.array([b.mean(0) for b in boxes])
    idx = ((px[:, :, None, :] - pal[None, None]) ** 2).sum(-1).argmin(-1)
    return pal, np.where(lit, idx, -1)


def reduce2(idx, pal, dark_luma=60):
    """Each 2x2 block: background if most of it is, the darkest of its dark pixels if two or more are dark, else its
    most common colour."""
    h, w = idx.shape
    luma = pal @ np.array([0.3, 0.59, 0.11])
    out = np.full((h // 2, w // 2), -1)
    for y in range(h // 2):
        for x in range(w // 2):
            b = idx[2 * y:2 * y + 2, 2 * x:2 * x + 2].ravel()
            lit = b[b >= 0]
            if len(lit) < 2:
                continue
            dark = [c for c in lit if luma[c] < dark_luma]
            out[y, x] = min(dark, key=lambda c: luma[c]) if len(dark) >= 2 else Counter(lit).most_common(1)[0][0]
    return out


def fit16(idx):
    """Cropped to the silhouette, centred in 16 x 16 and standing on the bottom edge (cut if bigger)."""
    ys, xs = np.nonzero(idx >= 0)
    c = idx[ys.min():ys.max() + 1, xs.min():xs.max() + 1][:16, :16]
    out = np.full((16, 16), -1)
    oy, ox = 16 - c.shape[0], (16 - c.shape[1]) // 2
    out[oy:, ox:ox + c.shape[1]] = c
    return out


def outline(idx, pal):
    """Silhouette edge pixels take the darkest colour; a lone pixel takes its neighbours' colour."""
    darkest = int(np.argmin(pal @ np.array([0.3, 0.59, 0.11])))
    o = idx.copy()
    for y in range(16):
        for x in range(16):
            if idx[y, x] < 0:
                continue
            nb = [idx[y + dy, x + dx] if 0 <= y + dy < 16 and 0 <= x + dx < 16 else -1
                  for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0))]
            if -1 in nb:
                o[y, x] = darkest
            elif all(n == nb[0] for n in nb) and nb[0] != idx[y, x]:
                o[y, x] = nb[0]
    return o


def make(path, scale, bg, n, with_outline=True):
    px, lit = native(path, scale, bg)
    pal, idx = posterize(px, lit, n)
    small = fit16(reduce2(idx, pal))
    small = outline(small, pal) if with_outline else small
    im = Image.new("RGBA", (16, 16))
    for y in range(16):
        for x in range(16):
            if small[y, x] >= 0:
                im.putpixel((x, y), tuple(int(v) for v in pal[small[y, x]]) + (255,))
    return im


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 3:
        sys.exit("usage: icon_pixel16.py <sprite.png> <shown scale N> <out.png> [--colours 8] [--background 255,255,255] [--no-outline]")
    opt = lambda k, d: a[a.index(k) + 1] if k in a else d   # noqa: E731
    bg = tuple(int(v) for v in opt("--background", "255,255,255").split(","))
    im = make(a[0], int(a[1]), bg, int(opt("--colours", "8")), "--no-outline" not in a)
    out = Image.new("RGB", (16, 16), (255, 0, 255))
    out.paste(im, (0, 0), im)
    out.save(a[2])
    print(f"{a[0]} -> {a[2]}")
