# A model piece turned about its own joint in the built model (TMD), for every animation at once: species.json
# "mesh_turn": [{"object": TMD object, "axis": [x, y, z] (the piece's own frame), "deg": D}, ...] (agent Z,
# 2026-11-22). Gazimon (the user: "fix please" to the leftovers): his front paws' long claws stood 21 units under the
# floor in his idle / battle stance and in every slot that starts or ends in it (the stance is shared by nearly all of
# his 37 animations, and the falls / faint / get-up files are made from it). The claws point down about 11 degrees more
# than the floor allows; turning the two paw pieces (objects 7 / 10, the leaf bones 8 / 11) toes-up by 11 degrees about
# their wrists puts them on the floor (stance: 22.5 -> 2.3 under, as his hind feet's 2-3) in every pose at once, with
# no animation re-encoded (every seam between slots stays as it is, 0 bytes).
#   py -3.11 -P -E work/tools/species_mesh_turn.py apply <species dir root: work/out/species> <species.json> [STEM ...]
#   py -3.11 -P -E work/tools/species_mesh_turn.py check <species dir root> <species.json> [STEM ...]
# apply turns the pieces' vertices and normals in <STEM>.MMD and records the turn in the build JSON ("mesh_turn":
# spec + the vertex pool's md5 before / after); a dir that already records the same turn is left alone, so it may run
# after every build or splice (build_species_batch.py runs it after a rebuild, before the eye frames). A rebuild writes
# a fresh model and JSON (no record), so the turn is applied once again. Tools that measure a build's mesh
# (hit_falls.py, rookie_fixes.py, the checker) read the turned model from the MMD; turn_bone_verts() gives the same
# turn to a mesh read from an older build (rookie_fixes.py gazi_techs reads the 11-19 17:50 one).
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402


def matrix(axis, deg):
    """Rotation matrix (rows) about a unit axis by deg degrees (Rodrigues; DW1 model axes)."""
    n = math.sqrt(sum(c * c for c in axis))
    x, y, z = (c / n for c in axis)
    a = math.radians(deg)
    c, s, t = math.cos(a), math.sin(a), 1 - math.cos(a)
    return [[t * x * x + c, t * x * y - s * z, t * x * z + s * y],
            [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
            [t * x * z - s * y, t * y * z + s * x, t * z * z + c]]


def _rot(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def _s16(v):
    return max(-32768, min(32767, int(round(v))))


def turned_tmd(tmd, specs):
    """A copy of the TMD with each spec's object's vertices and normals turned about the object's origin."""
    vp, npool = bytearray(tmd.vpool), bytearray(tmd.npool)
    for sp in specs:
        ob = tmd.objects[sp["object"]]
        m = matrix(sp["axis"], sp["deg"])
        for i in range(ob["nv"]):
            off = (ob["v_index"] + i) * 8
            x, y, z, pad = struct.unpack_from("<4h", vp, off)
            struct.pack_into("<4h", vp, off, *[_s16(c) for c in _rot(m, (x, y, z))], pad)
        for i in range(ob["nn"]):
            off = (ob["n_index"] + i) * 8
            x, y, z, pad = struct.unpack_from("<4h", npool, off)
            struct.pack_into("<4h", npool, off, *[_s16(c) for c in _rot(m, (x, y, z))], pad)
    return M.Tmd(tmd.tid, tmd.flags, tmd.objects, bytes(vp), bytes(npool))


def turn_bone_verts(verts, skel, specs):
    """The same turn for per-bone vertex arrays (dw1_mgru_hits.mesh_of / rookie_fixes.mesh: numpy, in each bone's own
    frame; skel [(object, parent)]), rounded as apply rounds them."""
    import numpy as np
    out = list(verts)
    for sp in specs:
        for b, (o, _) in enumerate(skel):
            if o == sp["object"] and out[b] is not None:
                m = np.array(matrix(sp["axis"], sp["deg"]))
                out[b] = np.round(np.asarray(out[b], float) @ m.T)
    return out


def specs_of(species_json, stem):
    cfg = json.loads(Path(species_json).read_text(encoding="utf-8"))
    sp = next((x for x in cfg["species"] if x["stem"] == stem), None)
    return (sp or {}).get("mesh_turn") or []


def md5(b):
    return hashlib.md5(b).hexdigest()[:12]


def main():
    a = sys.argv[1:]
    if len(a) < 3 or a[0] not in ("apply", "check"):
        sys.exit("usage: species_mesh_turn.py apply|check <species dir root> <species.json> [STEM ...]")
    root, cfg_path = Path(a[1]), Path(a[2])
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    stems = a[3:] or [sp["stem"] for sp in cfg["species"] if sp.get("mesh_turn")]
    bad = 0
    for stem in stems:
        specs = specs_of(cfg_path, stem)
        d = root / stem
        mp, jp = d / f"{stem}.MMD", d / f"{stem}.json"
        if not specs:
            print(f"{stem}: no \"mesh_turn\" in species.json")
            continue
        raw = mp.read_bytes()
        mmd = M.Mmd.parse(raw)
        meta = json.loads(jp.read_text())
        rec = meta.get("mesh_turn")
        cur = md5(mmd.tmd.vpool + mmd.tmd.npool)
        if rec and rec.get("spec") == specs and rec.get("after") == cur:
            print(f"{stem}: turned already ({len(specs)} pieces; vertex pool {cur})")
            continue
        if rec:
            print(f"{stem}: ** the build records another turn or its model changed since ({rec}); rebuild or restore it")
            bad += 1
            continue
        if a[0] == "check":
            print(f"{stem}: ** not turned yet")
            bad += 1
            continue
        tmd = turned_tmd(mmd.tmd, specs)
        data = M.Mmd(tmd, mmd.anim).build()
        if len(data) != len(raw):
            sys.exit(f"{stem}: the size changed ({len(raw)} -> {len(data)}): not written")
        again = M.Mmd.parse(data)
        assert again.build() == data and again.anim.anims == mmd.anim.anims and again.anim.table == mmd.anim.table
        mp.write_bytes(data)
        meta["mesh_turn"] = {"spec": specs, "before": cur, "after": md5(tmd.vpool + tmd.npool),
                             "by": "species_mesh_turn.py apply (agent Z, 2026-11-22)"}
        jp.write_text(json.dumps(meta, indent=1))
        what = ", ".join("object %d %+g deg" % (s["object"], s["deg"]) for s in specs)
        print(f"{stem}: turned {what}; {len(data)} B (unchanged), animations byte-identical")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
