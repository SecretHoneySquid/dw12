# Motion profile of DW1 animation slots: per frame, how fast the Digimon's joints move (sum over bones), with the peak (the strike of an attack); for a built species folder or a retail type, to line an attack's strike up with its tech's hit.
#   python anim_strike.py <species dir | retail type> <slot,slot,...> [--disk work/dw1/disks/us] [--dw1 work/dw1]
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402


def load(src, disk, dw1):
    """(Mmd, skeleton [(obj, parent)], bone count)."""
    if Path(src).is_dir():
        d = Path(src)
        meta = json.loads((d / f"{d.name}.json").read_text())
        return M.Mmd.parse((d / f"{d.name}.MMD").read_bytes()), [tuple(x) for x in meta["skeleton"]], meta["bone_count"]
    t = int(src, 0)
    stem, bones, skel_name = M.load_types(dw1)[t]
    return M.Mmd.parse(M.mmd_path(disk, t, stem).read_bytes()), M.load_skeleton(dw1, skel_name), bones


def profile(mmd, skel, bones, slot):
    """Per frame: summed joint travel (DW1 units) from the previous frame, root motion left out."""
    frames = A.play(mmd.anim.anims[mmd.anim.table[slot]], bones)
    pts = []
    for f in frames:
        pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in f]
        pts.append(np.array([t for _, t in M.world_matrices(skel, pose)], float))
    pts = np.array(pts)
    speed = np.r_[0.0, np.linalg.norm(np.diff(pts, axis=0), axis=2).sum(1)]
    return speed


def main():
    a = sys.argv[1:]
    disk = a[a.index("--disk") + 1] if "--disk" in a else "work/dw1/disks/us"
    dw1 = a[a.index("--dw1") + 1] if "--dw1" in a else "work/dw1"
    mmd, skel, bones = load(a[0], disk, dw1)
    for s in (int(x, 0) for x in a[1].split(",")):
        if s >= len(mmd.anim.table) or mmd.anim.table[s] is None:
            print(f"slot 0x{s:02x}: none")
            continue
        v = profile(mmd, skel, bones, s)
        peak = int(v.argmax())
        bar = "".join(" .:-=+*#%@"[min(9, int(9 * x / (v.max() or 1)))] for x in v)
        print(f"slot 0x{s:02x}: {len(v):3} frames, strike (fastest) at frame {peak + 1:3}  |{bar}|")


if __name__ == "__main__":
    main()
