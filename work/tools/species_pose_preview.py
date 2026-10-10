# Render a built species MMD at a given animation slot and tick (plays the encoded stream with the DW1 engine port) to a 3-view PNG.
#   python species_pose_preview.py <species dir> <slot> <tick> [<slot> <tick> ...]
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import tim as T  # noqa: E402


def main():
    a = sys.argv[1:]
    if len(a) < 3 or len(a) % 2 == 0:
        sys.exit("usage: species_pose_preview.py <species dir> <slot> <tick> [<slot> <tick> ...]")
    d = Path(a[0])
    meta = json.loads(next(d.glob("*.json")).read_text())
    stem, skel, n = meta["stem"], [tuple(x) for x in meta["skeleton"]], meta["bone_count"]
    mmd = M.Mmd.parse((d / f"{stem}.MMD").read_bytes())
    tim, _ = T.Tim.parse((d / f"{stem}.TIM").read_bytes(), 0)
    for slot, tick in zip(a[1::2], a[2::2]):
        slot, tick = int(slot, 0), int(tick)
        blob = mmd.anim.anims[mmd.anim.table[slot]]
        vals = A.play(blob, n, ticks=tick + 1, keep_root=True)[-1]
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in vals[1:]]
        name = f"{stem.lower()}_s{slot:02x}_t{tick}"
        M.export_obj(mmd, tim, skel, M.world_matrices(skel, pose), d / "preview", name)
        subprocess.run([sys.executable, "-I", str(Path(__file__).parent / "render_preview.py"),
                        str(d / "preview" / f"{name}.obj"), str(d / "preview" / f"{name}.png")], check=True)


if __name__ == "__main__":
    main()
