# Lists, per built new species, the techs whose effect script aims by a bone's turn (getSourceBoneTransform with a bone id), and how far that bone's idle orientation is from the template's (an anchor fixes it: species.json "anchor_bones"; or "bone_fixes", g14_battle_patch_sources.py, without renumbering).
#   python -P -E efe_source_bones.py <repo root> [STEM ...]
# An effect placed through its anchor list (BTL_checkTechCompatibility) already gets an anchor bone oriented like the
# template's; a script that reads a bone by number gets the new skeleton's bone with that id, oriented as DW2 or the
# glTF has it (2026-11-01: Seraphimon's Hand of Fate aims by bone 1, his torso, 111 degrees off Angemon's: it flew off
# to his side and never hit). Bone 0 is the body's root and the same everywhere. A flagged bone may be read only for
# its place, its turn overwritten before use (SkullGreymon's finisher 0x50, on Diaboromon: bones 10 / 14 place two orbs
# and bone 24 the shot, aimed by bone 0): read the script (efe_disasm.py) before adding anchors. numpy.
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import efe_disasm as E  # noqa: E402


def source_bones(efe, subs, tech):
    """Bone ids read by getSourceBoneTransform in a tech's script ("var" when not a constant)."""
    blk = efe[tech * E.BLOCK:(tech + 1) * E.BLOCK]
    try:
        _, out = E.disasm(blk, subs)
    except Exception:   # an unused block
        return set()
    found = set()
    for i, line in enumerate(out):
        if "getSourceBoneTransform" in line and i >= 3:
            m = re.search(r"push (-?\d+)$", out[i - 3].strip())   # bone, &position, &rotation
            found.add(int(m.group(1)) if m else "var")
    return found


def idle_world(mmd, n, skel):
    vals = A.play(mmd.anim.anims[mmd.anim.table[0]], n, ticks=1, keep_root=True)[-1]
    pose = [((0, 0, 0), (0, 0, 0), (4096, 4096, 4096))] + [(tuple(v[3:6]), tuple(v[6:9]), tuple(v[0:3])) for v in vals[1:]]
    return M.world_matrices(skel, pose)


def turn_between(ra, rb):
    a = np.array(ra, float) / np.linalg.norm(np.array(ra, float), axis=0)
    b = np.array(rb, float) / np.linalg.norm(np.array(rb, float), axis=0)
    return math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(a.T @ b) - 1) / 2))))


def main():
    repo = Path(sys.argv[1])
    only = set(sys.argv[2:])
    disk, dw1 = repo / "work/dw1/disks/us", repo / "work/dw1"
    efe = (disk / "ETCHI/EFEDAT.EFE").read_bytes()
    subs = E.sub_names(dw1)
    types = M.load_types(dw1)
    for d in sorted((repo / "work/out/species").iterdir()):
        j = d / f"{d.name}.json"
        if not j.exists() or (only and d.name not in only):
            continue
        meta = json.loads(j.read_text())
        hits = {t: source_bones(efe, subs, t) - {0} for t in meta.get("techs") or []}
        hits = {t: b for t, b in hits.items() if b}
        if not hits:
            continue
        tmpl = meta["template"]
        tstem, tn, tskn = types[tmpl]
        tw = idle_world(M.Mmd.parse(M.mmd_path(disk, tmpl, tstem).read_bytes()), tn, M.load_skeleton(dw1, tskn))
        nw = idle_world(M.Mmd.parse((d / f"{d.name}.MMD").read_bytes()), meta["bone_count"],
                        [tuple(x) for x in meta["skeleton"]])
        anchors = {x["bone"] for x in meta.get("tech_anchors", [])}
        notes = []
        for t, bones in sorted(hits.items()):
            kind = " (finisher)" if 0x3A <= t < 0x71 else ""
            for b in sorted(bones, key=str):
                if b == "var" or b >= min(len(tw), len(nw)):
                    notes.append(f"tech {t:#04x}{kind} bone {b}: not checked")
                    continue
                notes.append(f"tech {t:#04x}{kind} bone {b}{' (anchor)' if b in anchors else ''}: "
                             f"{turn_between(tw[b][0], nw[b][0]):.0f} degrees off the template's")
        print(f"{d.name} ({meta['name']}, on {tstem}): " + "; ".join(notes))


if __name__ == "__main__":
    main()
