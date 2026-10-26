# Checks a built species for parts with see-through holes on the PS1 (only front faces are drawn): per part, from 12 directions across its long axis (open tube ends are see-through lengthwise in every model), the share of its outline its front-facing triangles cover; prints the worst parts.
#   python species_holes.py <species dir> [--top 12]
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_mmd as M  # noqa: E402

GRID = 96


def cover(sx, sy, tris):
    """Pixel mask (GRID x GRID) covered by the triangles (sx, sy already in 0..GRID)."""
    m = np.zeros((GRID, GRID), bool)
    gy, gx = np.mgrid[0:GRID, 0:GRID] + 0.5
    for a, b, c in tris:
        xs, ys = sx[[a, b, c]], sy[[a, b, c]]
        d = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
        if abs(d) < 1e-12:
            continue
        x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 1, GRID)
        y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 1, GRID)
        if x0 >= x1 or y0 >= y1:
            continue
        px, py = gx[y0:y1, x0:x1], gy[y0:y1, x0:x1]
        l1 = ((px - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (py - ys[0])) / d
        l2 = ((xs[1] - xs[0]) * (py - ys[0]) - (px - xs[0]) * (ys[1] - ys[0])) / d
        m[y0:y1, x0:x1] |= (l1 >= -0.02) & (l2 >= -0.02) & (l1 + l2 <= 1.02)
    return m


def main():
    a = sys.argv[1:]
    d = Path(a[0])
    top = int(a[a.index("--top") + 1]) if "--top" in a else 12
    mmd = M.Mmd.parse((d / f"{d.name}.MMD").read_bytes())
    dirs = []
    for x in (-1, 0, 1):
        for y in (-1, 0, 1):
            for z in (-1, 0, 1):
                if (x, y, z) != (0, 0, 0):
                    v = np.array([x, y, z], float)
                    dirs.append(v / np.linalg.norm(v))
    rows = []
    for oi, o in enumerate(mmd.tmd.objects):
        V = np.array([struct.unpack_from("<3h", mmd.tmd.vpool, (o["v_index"] + i) * 8) for i in range(o["nv"])], float)
        tris = np.array([p["verts"][:3] for p in M.decode_prims(o["prims"])])
        if not len(tris):
            continue
        worst = 1.0
        axis = np.linalg.svd(V - V.mean(0))[2][0]
        side = [np.cross(axis, u) for u in (np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0]))]
        side = side[int(np.argmax([np.linalg.norm(x) for x in side]))]
        side /= np.linalg.norm(side)
        other = np.cross(axis, side)
        dirs = [np.cos(t) * side + np.sin(t) * other for t in np.linspace(0, 2 * np.pi, 12, endpoint=False)]
        for v in dirs:   # camera looking along v; screen x, y = an orthonormal pair, y down like the PS1
            up = np.array([0, 1.0, 0]) if abs(v[1]) < 0.9 else np.array([1.0, 0, 0])
            ex = np.cross(up, v)
            ex /= np.linalg.norm(ex)
            ey = np.cross(v, ex)
            p = (V - V.mean(0))
            sx, sy = p @ ex, p @ ey
            span = max(np.ptp(sx), np.ptp(sy), 1e-6)
            sx, sy = (sx - sx.min()) / span * (GRID - 2) + 1, (sy - sy.min()) / span * (GRID - 2) + 1
            a_, b_, c_ = tris[:, 0], tris[:, 1], tris[:, 2]
            ncl = (sx[b_] - sx[a_]) * (sy[c_] - sy[a_]) - (sx[c_] - sx[a_]) * (sy[b_] - sy[a_])
            full = cover(sx, sy, tris)
            front = cover(sx, sy, tris[ncl > 0])
            if full.sum():
                worst = min(worst, front.sum() / full.sum())
        rows.append((worst, oi, len(tris)))
    print(f"{d.name}: worst share of a part's outline its front faces cover (12 side views; 1.00 = no holes):")
    for w, oi, n in sorted(rows)[:top]:
        print(f"  object {oi:2} ({n:3} triangles): {w:.2f}")


if __name__ == "__main__":
    main()
