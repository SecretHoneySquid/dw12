# Measure foot slide in a built species' locomotion slots against its template: speed of the planted (lowest) foot in model space vs the template's, and the stride (foot travel per cycle) ratio.
#   python foot_slip.py <dw1 root> <disks/us> <species dir> [slot ...]   (default slots 2 3 4 0x23 0x24)
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_new_species as N  # noqa: E402


def stance(blob, bones, skel, ticks=60):
    """(mean speed of the lowest joint along the ground while it is lowest, horizontal travel of the lowest joints,
    height). Joints: the two lowest joints at the first frame (the feet)."""
    sim = A.play(blob, bones, ticks=ticks, keep_root=True)      # pose_of neutralises the root bone
    ws = [[p for _, p in M.world_matrices(skel, N.pose_of(v))] for v in sim]
    height = max(-p[1] for p in ws[0]) or 1
    feet = sorted(range(len(ws[0])), key=lambda j: -ws[0][j][1])[:2]
    speeds, xs = [], [[], []]
    for f in range(1, len(ws)):
        low = max(feet, key=lambda j: ws[f][j][1])          # y down: the largest y is the lowest
        dz = ws[f][low][2] - ws[f - 1][low][2]
        dx = ws[f][low][0] - ws[f - 1][low][0]
        speeds.append((dx * dx + dz * dz) ** 0.5)
        for k, j in enumerate(feet):
            xs[k].append(ws[f][j][2])
    travel = max(max(x) - min(x) for x in xs)
    return sum(speeds) / len(speeds), travel, height


def main():
    a = sys.argv[1:]
    dw1, disk, d = a[0], a[1], Path(a[2])
    slots = [int(x, 0) for x in a[3:]] or [2, 3, 4, 0x23, 0x24]
    meta = json.loads(next(d.glob("*.json")).read_text())
    skel, n = [tuple(x) for x in meta["skeleton"]], meta["bone_count"]
    mm = M.Mmd.parse((d / f"{meta['stem']}.MMD").read_bytes())
    types = M.load_types(dw1)
    t = next(s["template"] for s in json.loads((Path(__file__).parents[1] / "species/species.json").read_text())["species"]
             if s["stem"] == meta["stem"])
    tstem, tnb, tskn = types[t]
    tsk = M.load_skeleton(dw1, tskn)
    tm = M.Mmd.parse(M.mmd_path(disk, t, tstem).read_bytes())
    for s in slots:
        v, tr, h = stance(mm.anim.anims[mm.anim.table[s]], n, skel)
        tv, ttr, th = stance(tm.anim.anims[tm.anim.table[s]], tnb, tsk)
        print(f"{meta['stem']} {s:#04x}: planted-foot speed {v:.1f} vs template {tv:.1f} ({v / tv if tv else 0:.2f}x), "
              f"stride {tr:.0f} vs {ttr:.0f} ({tr / ttr if ttr else 0:.2f}x); height {h:.0f} vs {th:.0f} "
              f"({h / th:.2f}x)")


if __name__ == "__main__":
    main()
