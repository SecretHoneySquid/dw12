# Render one animation slot of a built species as a strip of side-view frames (PNG) by playing its encoded stream; stdlib only.
#   python species_anim_strip.py <species dir> <slot> <out.png> [frames=6]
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


def main():
    a = sys.argv[1:]
    if len(a) not in (3, 4):
        sys.exit("usage: species_anim_strip.py <species dir> <slot> <out.png> [frames]")
    d, slot, out = Path(a[0]), int(a[1], 0), a[2]
    nframes = int(a[3]) if len(a) > 3 else 6
    meta = json.loads(next(d.glob("*.json")).read_text())
    stem, skel, n = meta["stem"], [tuple(x) for x in meta["skeleton"]], meta["bone_count"]
    mmd = M.Mmd.parse((d / f"{stem}.MMD").read_bytes())
    tim, _ = T.Tim.parse((d / f"{stem}.TIM").read_bytes(), 0)
    blob = mmd.anim.anims[mmd.anim.table[slot]]
    fc = int.from_bytes(blob[:2], "little") & 0x7FFF
    sim = A.play(blob, n, ticks=fc, keep_root=True)
    picks = [round(i * (len(sim) - 1) / max(1, nframes - 1)) for i in range(nframes)]
    rows = None
    with tempfile.TemporaryDirectory() as tmp:
        for i, t in enumerate(picks):
            pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in sim[t][1:]]
            M.export_obj(mmd, tim, skel, M.world_matrices(skel, pose), tmp, f"f{i}")
            vs, vts, faces, tex = R.load_obj(str(Path(tmp) / f"f{i}.obj"))
            img = R.render_view(vs, vts, faces, tex, math.pi / 2)  # side view
            rows = img if rows is None else [r0 + r1 for r0, r1 in zip(rows, img)]
    T.write_png(out, len(rows[0]), len(rows), rows)
    print(f"slot {slot:#x}: {fc} frames, ticks {picks} -> {out}")


if __name__ == "__main__":
    main()
