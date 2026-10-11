# Find emote/care slots where a built species' head (or main body) stays still although the template's head clearly tilts, then test forced mappings per slot and write the best into the moveset's mapping_by_dw2.
#   python fix_still_heads.py <dw1 root> <disks/us> <species.json> <species build dir> <moveset.json> <g4_proposal.json> <scratch dir> [--apply]
import json
import math
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_anim as A  # noqa: E402
import dw1_mmd as M  # noqa: E402
import dw1_new_species as N  # noqa: E402

SLOTS = [0x05, 0x07, 0x08, 0x0B, 0x0C, 0x0D, 0x19, 0x13]
MAPPINGS = ["structural", "neck", "special", "rigid", "plain"]


def angle(r, r0):
    tr = sum(sum(r[i][k] * r0[i][k] for i in range(3)) for k in range(3))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1) / 2))))


def tilts(blob, bones, skel, parts, ticks=90):
    """Max rotation (degrees) of each bone in `parts` relative to the first frame."""
    sim = A.play(blob, bones, ticks=ticks, keep_root=True)
    ws = [M.world_matrices(skel, N.pose_of(v)) for v in sim]
    return [max(angle(w[b][0], ws[0][b][0]) for w in ws) if b is not None else 0.0 for b in parts]


def head_and_body(skel, joints, verts):
    hd = N.head_bone(skel, joints, verts)
    body = max(range(len(skel)), key=lambda j: verts[j])
    return hd, body


def species_parts(d, stem):
    meta = json.loads((Path(d) / f"{stem}.json").read_text())
    skel, n = [tuple(x) for x in meta["skeleton"]], meta["bone_count"]
    mm = M.Mmd.parse((Path(d) / f"{stem}.MMD").read_bytes())
    verts = [mm.tmd.objects[o]["nv"] if o >= 0 else 0 for o, _ in skel]
    vals = A.play(mm.anim.anims[mm.anim.table[0]], n, ticks=1, keep_root=True)[0]
    joints = [p for _, p in M.world_matrices(skel, N.pose_of(vals))]
    return mm, n, skel, head_and_body(skel, joints, verts)


def main():
    a = sys.argv[1:]
    dw1, disk, species_json, build, moveset_path, proposal, scratch = a[:7]
    apply = "--apply" in a
    types = M.load_types(dw1)
    moveset = json.loads(Path(moveset_path).read_text())
    species = json.loads(Path(species_json).read_text())["species"]
    tcache = {}

    def tmpl_head_tilt(t, s):
        if (t, s) not in tcache:
            stem, nb, skn = types[t]
            sk = M.load_skeleton(dw1, skn)
            mm = M.Mmd.parse(M.mmd_path(disk, t, stem).read_bytes())
            verts = [mm.tmd.objects[o]["nv"] if o >= 0 else 0 for o, _ in sk]
            joints = [p for _, p in M.world_matrices(sk, M.bind_pose(mm.anim.anims[mm.anim.table[0]], nb))]
            hd = N.head_bone(sk, joints, verts)
            ti = mm.anim.table[s] if s < len(mm.anim.table) else None
            tcache[(t, s)] = tilts(mm.anim.anims[ti], nb, sk, [hd])[0] if ti is not None and hd is not None else 0.0
        return tcache[(t, s)]

    todo = []
    for sp in species:
        mm, n, skel, (hd, body) = species_parts(Path(build) / sp["stem"], sp["stem"])
        donors = moveset.get("template_slot_donors_by_dw2", {}).get(sp["dw2"], {})
        for s in SLOTS:
            if mm.anim.table[s] is None:
                continue
            th = tmpl_head_tilt(int(donors.get(f"{s:#04x}", sp["template"])), s)
            h, b = tilts(mm.anim.anims[mm.anim.table[s]], n, skel, [hd, body])
            if th > 25 and max(h, b) < 0.3 * th:
                todo.append((sp, s, th, max(h, b)))
                print(f"still: {sp['stem']} {s:#04x} template head {th:.0f} deg, ours head {h:.0f} body {b:.0f}")
    if not todo:
        print("no still heads")
        return
    # one test build per (species, mapping) with that mapping forced on all of the species' still slots
    jobs = {}
    for sp, s, _, _ in todo:
        jobs.setdefault(sp["stem"], (sp, []))[1].append(s)
    tool = Path(__file__).parent / "dw1_new_species.py"

    def build_variant(args):
        sp, slots, mapping = args
        m = json.loads(json.dumps(moveset))
        m.setdefault("mapping_by_dw2", {}).setdefault(sp["dw2"], {}).update({f"{s:#04x}": mapping for s in slots})
        out = Path(scratch) / f"{sp['stem']}_{mapping}"
        ms = Path(scratch) / f"ms_{sp['stem']}_{mapping}.json"
        ms.write_text(json.dumps(m))
        r = subprocess.run([sys.executable, "-I", str(tool), "work/extracted/dw2", sp["dw2"], disk, dw1, str(sp["template"]),
                            sp["stem"], str(ms), str(out), proposal], capture_output=True, text=True)
        return sp["stem"], mapping, r.returncode == 0

    Path(scratch).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(build_variant, [(sp, sl, mp) for sp, sl in jobs.values() for mp in MAPPINGS]))
    chosen = {}
    for sp, s, th, before in todo:
        best = None
        for mp in MAPPINGS:
            d = Path(scratch) / f"{sp['stem']}_{mp}"
            if not (d / f"{sp['stem']}.MMD").exists():
                continue
            mm, n, skel, (hd, body) = species_parts(d, sp["stem"])
            h, b = tilts(mm.anim.anims[mm.anim.table[s]], n, skel, [hd, body])
            v = max(h, b)
            score = abs(math.log(max(v, 1) / th))     # closest to the template's head tilt
            if best is None or score < best[0]:
                best = (score, mp, v)
        print(f"{sp['stem']} {s:#04x}: template {th:.0f} deg, before {before:.0f}, best {best[1]} -> {best[2]:.0f}")
        if best[2] > before + 10:
            chosen.setdefault(sp["dw2"], {})[f"{s:#04x}"] = best[1]
    print(json.dumps(chosen))
    if apply and chosen:
        for did, slots in chosen.items():
            moveset.setdefault("mapping_by_dw2", {}).setdefault(did, {}).update(slots)
        Path(moveset_path).write_text(json.dumps(moveset, indent=2) + "\n")
        print("applied to", moveset_path)


if __name__ == "__main__":
    main()
