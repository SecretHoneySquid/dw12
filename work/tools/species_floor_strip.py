# Render one animation slot of built species as rows of 3/4-view frames at one fixed scale with the floor drawn (so hops, floating and bounces show; species_anim_strip.py frames each pose on its own); stdlib only.
#   python species_floor_strip.py <out.png> <slot> <frames> <species dir> [<species dir> ...]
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

FLOOR = (95, 120, 80)


def frames_of(d, slot, n, tmp):
    meta = json.loads(next(Path(d).glob("*.json")).read_text())
    stem, skel, nb = meta["stem"], [tuple(x) for x in meta["skeleton"]], meta["bone_count"]
    mmd = M.Mmd.parse((Path(d) / f"{stem}.MMD").read_bytes())
    tim, _ = T.Tim.parse((Path(d) / f"{stem}.TIM").read_bytes(), 0)
    blob = mmd.anim.anims[mmd.anim.table[slot]]
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, nb, ticks=fc, keep_root=True)   # bone 0 (root travel) is posed at the origin below
    out = []
    for i in range(n):
        t = round(i * (len(sim) - 1) / max(1, n - 1))
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in sim[t][1:]]
        name = f"{Path(d).name}_{i}"
        M.export_obj(mmd, tim, skel, M.world_matrices(skel, pose), tmp, name)
        out.append(R.load_obj(str(Path(tmp) / f"{name}.obj")))
    return out


def main():
    a = sys.argv[1:]
    if len(a) < 4:
        sys.exit("".join(open(__file__).readlines()[1:2]))
    out, slot, n, dirs = a[0], int(a[1], 0), int(a[2]), a[3:]
    with tempfile.TemporaryDirectory() as tmp:
        rows_all = [frames_of(d, slot, n, tmp) for d in dirs]
    # one box for every frame of every row: the floor (OBJ y = 0) and the highest point seen
    ys = [v[1] for fr in rows_all for vs, *_ in fr for v in vs]
    xs = [c for fr in rows_all for vs, *_ in fr for v in vs for c in (v[0], v[2])]
    half = max(max(abs(x) for x in xs), (max(ys) - min(0, min(ys))) / 2) * 1.15
    box = [(-half, min(0, min(ys)) - 0.05 * half, -half), (half, min(0, min(ys)) + 2 * half, half)]
    img = []
    for fr in rows_all:
        views = []
        for vs, vts, faces, tex in fr:
            v = R.render_view(vs + box, vts, faces, tex, math.pi / 4)
            # the floor line: the screen row of y = 0 in render_view's mapping (the box sets span and centre; turned
            # 45 degrees its x extent is half * 2 * sqrt 2)
            k = (R.SIZE - 20) / max(2 * half * math.sqrt(2), box[1][1] - box[0][1])
            fy = int((box[0][1] + box[1][1]) / 2 * k + R.SIZE / 2)
            for y in range(max(0, fy), min(R.SIZE, fy + 2)):
                v[y] = [FLOOR if p == (60, 60, 70) else p for p in v[y]]
            views.append(v)
        img += [sum((v[y] for v in views), []) for y in range(R.SIZE)]
    T.write_png(out, R.SIZE * n, R.SIZE * len(rows_all), img)
    print(f"slot {slot:#x}, {n} frames, rows {[Path(d).name for d in dirs]} -> {out}")


if __name__ == "__main__":
    main()
