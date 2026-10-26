# Measures how far a built species' parts pull apart at their seams (points two bones share at the idle pose) in its animation slots, played with the DW1 engine port; prints the worst slots and joints.
#   python species_seams.py <species dir> [--slots 0x00,0x05,...] [--ticks 90] [--top 12]
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402


def parts(mmd, skel):
    """Per mesh bone: its vertices (n, 3) in the bone's frame."""
    out = {}
    for b, (obj, _) in enumerate(skel):
        if obj >= 0:
            o = mmd.tmd.objects[obj]
            out[b] = np.array([struct.unpack_from("<3h", mmd.tmd.vpool, (o["v_index"] + i) * 8) for i in range(o["nv"])],
                              float)
    return out


def world(skel, frame):
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in frame]
    return [(np.array(r, float), np.array(t, float)) for r, t in M.world_matrices(skel, pose)]


def main():
    a = sys.argv[1:]
    d = Path(a[0])
    stem = d.name
    meta = json.loads((d / f"{stem}.json").read_text())
    mmd = M.Mmd.parse((d / f"{stem}.MMD").read_bytes())
    skel = [tuple(x) for x in meta["skeleton"]]
    nb = meta["bone_count"]
    ticks = int(a[a.index("--ticks") + 1]) if "--ticks" in a else 90
    top = int(a[a.index("--top") + 1]) if "--top" in a else 12
    slots = [int(x, 0) for x in a[a.index("--slots") + 1].split(",")] if "--slots" in a else \
        [s for s, t in enumerate(mmd.anim.table) if t is not None]
    pv = parts(mmd, skel)
    w0 = world(skel, A.play(mmd.anim.anims[mmd.anim.table[0]], nb, ticks=1)[0])
    # seam pairs: a vertex of a bone and one of its parent or child within 1 unit at the idle pose
    pairs = []
    for b, (_, p) in enumerate(skel):
        if b not in pv:
            continue
        q = p
        while q >= 0 and q not in pv:
            q = skel[q][1]
        if q < 0:
            continue
        wb = pv[b] @ w0[b][0].T + w0[b][1]
        wq = pv[q] @ w0[q][0].T + w0[q][1]
        dist = np.linalg.norm(wb[:, None, :] - wq[None, :, :], axis=2)
        i, j = np.nonzero(dist < 1.0)
        if len(i):
            pairs.append((b, q, i, j))
    rows = []
    for s in slots:
        frames = A.play(mmd.anim.anims[mmd.anim.table[s]], nb, ticks=ticks)
        worst, where = 0.0, None
        for f in frames[::max(1, len(frames) // 30)]:
            w = world(skel, f)
            for b, q, i, j in pairs:
                g = np.linalg.norm((pv[b][i] @ w[b][0].T + w[b][1]) - (pv[q][j] @ w[q][0].T + w[q][1]), axis=1).max()
                if g > worst:
                    worst, where = float(g), (b, q)
        rows.append((worst, s, where))
    print(f"{stem}: {len(pairs)} joints with seams, height {meta.get('height')}; worst seam gap per slot (units; "
          f"bone, parent):")
    for worst, s, where in sorted(rows, key=lambda r: -r[0])[:top]:
        print(f"  slot 0x{s:02x}: {worst:6.1f} at {where}")


if __name__ == "__main__":
    main()
