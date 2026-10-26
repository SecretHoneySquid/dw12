# Finds where a built species draws wrong on the PS1 (no depth buffer: triangles sorted by average depth into 16-unit buckets) against a depth-buffered render, at its idle pose from the field camera's height: which part is wrongly painted over which, from 8 directions.
#   python species_sort_check.py <species dir> [--pitch 35] [--dist 2500]
import json
import struct
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402

SIZE = 320


def model(d):
    """World-space vertices at slot 0 tick 0, triangles, the bone of each triangle and its link order."""
    stem = d.name
    meta = json.loads((d / f"{stem}.json").read_text())
    mmd = M.Mmd.parse((d / f"{stem}.MMD").read_bytes())
    sk = [tuple(x) for x in meta["skeleton"]]
    f0 = A.play(mmd.anim.anims[mmd.anim.table[0]], meta["bone_count"], ticks=1)[0]
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in f0]
    world = M.world_matrices(sk, pose)
    verts, tris, bone = [], [], []
    for b, (obj, _) in enumerate(sk):   # renderDigimon: bones in order, each object's primitives in file order
        if obj < 0:
            continue
        o = mmd.tmd.objects[obj]
        r, t = np.array(world[b][0], float), np.array(world[b][1], float)
        base = len(verts)
        v = np.array([struct.unpack_from("<3h", mmd.tmd.vpool, (o["v_index"] + i) * 8) for i in range(o["nv"])], float)
        verts += list(v @ r.T + t)
        for p in M.decode_prims(o["prims"]):
            tris.append([base + i for i in p["verts"][:3]])
            bone.append(b)
    return np.array(verts), np.array(tris), np.array(bone), meta


def raster(sx, sy, tris, keep):
    """Per triangle, the pixel indices whose centres it covers."""
    out = []
    for i, (a, b, c) in enumerate(tris):
        if not keep[i]:
            out.append(np.zeros(0, np.int64))
            continue
        xs, ys = sx[[a, b, c]], sy[[a, b, c]]
        x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 1, SIZE)
        y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 1, SIZE)
        if x0 >= x1 or y0 >= y1:
            out.append(np.zeros(0, np.int64))
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        d = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
        if abs(d) < 1e-9:
            out.append(np.zeros(0, np.int64))
            continue
        l1 = ((gx - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (gy - ys[0])) / d
        l2 = ((xs[1] - xs[0]) * (gy - ys[0]) - (gx - xs[0]) * (ys[1] - ys[0])) / d
        m = (l1 >= 0) & (l2 >= 0) & (l1 + l2 <= 1)
        out.append((gy[m].astype(np.int64)) * SIZE + gx[m].astype(np.int64))
    return out


def check(V, tris, bone, yaw, pitch, dist):
    cy, sy_ = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    p = V @ np.array([[cy, 0, -sy_], [0, 1, 0], [sy_, 0, cy]]).T
    cp, sp = np.cos(np.radians(pitch)), np.sin(np.radians(pitch))
    p = p @ np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]).T
    z = p[:, 2] + dist
    k = SIZE * 0.8 / max(np.ptp(p[:, 0]), np.ptp(p[:, 1]))
    sx, syy = (p[:, 0] - p[:, 0].mean()) * k + SIZE / 2, (p[:, 1] - p[:, 1].mean()) * k + SIZE / 2
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    front = (sx[b] - sx[a]) * (syy[c] - syy[a]) - (sx[c] - sx[a]) * (syy[b] - syy[a]) > 0
    px = raster(sx, syy, tris, front)
    zbuf = np.full(SIZE * SIZE, np.inf)
    owner_z = np.full(SIZE * SIZE, -1)
    zc = z[tris].mean(1)
    for i in np.argsort(-zc):   # depth-buffered (nearest wins), per-triangle depth is enough for which part shows
        if len(px[i]):
            nearer = zc[i] < zbuf[px[i]]
            zbuf[px[i][nearer]] = zc[i]
            owner_z[px[i][nearer]] = i
    bucket = (341 * np.round(z[a] + z[b] + z[c]).astype(np.int64)) >> 14
    owner_p = np.full(SIZE * SIZE, -1)
    for i in sorted(np.nonzero(front)[0], key=lambda i: (-bucket[i], -i)):
        owner_p[px[i]] = i
    hit = (owner_z >= 0) & (owner_p >= 0) & (bone[owner_z] != bone[owner_p])
    return Counter(zip(bone[owner_z[hit]], bone[owner_p[hit]])), int((owner_z >= 0).sum())


def main():
    a = sys.argv[1:]
    d = Path(a[0])
    pitch = float(a[a.index("--pitch") + 1]) if "--pitch" in a else 35.0
    dist = float(a[a.index("--dist") + 1]) if "--dist" in a else 2500.0
    V, tris, bone, meta = model(d)
    total, area = Counter(), 0
    for yaw in range(0, 360, 45):
        c, n = check(V, tris, bone, yaw, pitch, dist)
        total += c
        area += n
    print(f"{d.name}: {sum(total.values())} of {area} pixels show the wrong part (8 directions, pitch {pitch}):")
    for (should, shown), n in total.most_common(12):
        print(f"  bone {should:2} painted over by bone {shown:2}: {n} px")


if __name__ == "__main__":
    main()
