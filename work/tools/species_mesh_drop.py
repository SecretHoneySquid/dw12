# Polygons removed from a built model (TMD), for every animation at once: species.json "mesh_drop": [{"object": TMD
# object, "prims": [primitive indices in that object], "md5": md5 of those primitives' bytes (in index order)}, ...]
# (2026-11-24). SaberLeomon (the user, with a field screenshot: "he looks absolutely disgusting", then "the line-y
# things on his back"): DW2's model gives his mane two pairs of flat striped blades on the shoulders (object 0, bone 1:
# primitives 0 / 5 and 1 / 7 the big pair, double-sided, out to x +-254 and 124 above the back; 2 / 4 and 3 / 6 a
# smaller pair beside the spine). Seen from the field camera they stand out sideways like wings. Removed; the body
# under them is closed (the blades' 4 base vertices are shared with the back, the 8 tip vertices only by the blades
# and now unused: left in the pool, so no index moves). No animation changes.
#   py -3.11 -P -E work/tools/species_mesh_drop.py apply <species dir root: work/out/species> <species.json> [STEM ...]
#   py -3.11 -P -E work/tools/species_mesh_drop.py check <species dir root> <species.json> [STEM ...]
# apply checks each spec's md5 against the model (a rebuild that reorders the primitives is refused, not cut
# wrongly), writes <STEM>.MMD without them and records the drop in the build JSON ("mesh_drop": spec + the object's
# primitive bytes' md5 before / after); a dir that already records the same drop is left alone, so it may run after
# every build or splice (build_species_batch.py runs it after species_mesh_turn.py). A rebuild writes a fresh model and
# JSON (no record), so the drop is applied once again. The model shrinks by the dropped bytes; splices keep the TMD.
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402


def split_prims(blob):
    out, p = [], 0
    while p < len(blob):
        n = 4 + blob[p + 1] * 4
        out.append(blob[p:p + n])
        p += n
    return out


def md5(b):
    return hashlib.md5(b).hexdigest()[:12]


def dropped_tmd(tmd, specs):
    """A copy of the TMD without each spec's primitives (vertex / normal pools and indices unchanged)."""
    objects = [dict(o) for o in tmd.objects]
    for sp in specs:
        ob = objects[sp["object"]]
        prims = split_prims(ob["prims"])
        if len(prims) != ob["nprims"]:
            raise ValueError(f"object {sp['object']}: {len(prims)} primitives parsed, header says {ob['nprims']}")
        got = md5(b"".join(prims[i] for i in sp["prims"]))
        if got != sp["md5"]:
            raise ValueError(f"object {sp['object']}: primitives {sp['prims']} md5 {got}, species.json expects "
                             f"{sp['md5']} (the model changed: look again)")
        keep = [p for i, p in enumerate(prims) if i not in set(sp["prims"])]
        ob["prims"], ob["nprims"] = b"".join(keep), len(keep)
    return M.Tmd(tmd.tid, tmd.flags, objects, tmd.vpool, tmd.npool)


def specs_of(cfg, stem):
    for sp in cfg["species"]:
        if sp["stem"] == stem:
            return sp.get("mesh_drop")
    return None


def prims_md5(tmd):
    return md5(b"".join(o["prims"] for o in tmd.objects))


def main():
    a = sys.argv[1:]
    if len(a) < 3 or a[0] not in ("apply", "check"):
        sys.exit("usage: species_mesh_drop.py apply|check <species dir root> <species.json> [STEM ...]")
    root, cfg_path = Path(a[1]), Path(a[2])
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    stems = a[3:] or [sp["stem"] for sp in cfg["species"] if sp.get("mesh_drop")]
    bad = 0
    for stem in stems:
        specs = specs_of(cfg, stem)
        d = root / stem
        mp, jp = d / f"{stem}.MMD", d / f"{stem}.json"
        if not specs:
            print(f"{stem}: no \"mesh_drop\" in species.json")
            continue
        raw = mp.read_bytes()
        mmd = M.Mmd.parse(raw)
        meta = json.loads(jp.read_text())
        rec = meta.get("mesh_drop")
        cur = prims_md5(mmd.tmd)
        n = sum(len(s["prims"]) for s in specs)
        if rec and rec.get("spec") == specs and rec.get("after") == cur:
            print(f"{stem}: dropped already ({n} primitives; {cur})")
            continue
        if rec:
            print(f"{stem}: ** the build records another drop or its model changed since ({rec}); rebuild or restore it")
            bad += 1
            continue
        if a[0] == "check":
            print(f"{stem}: ** not dropped yet")
            bad += 1
            continue
        tmd = dropped_tmd(mmd.tmd, specs)
        data = M.Mmd(tmd, mmd.anim).build()
        again = M.Mmd.parse(data)
        assert again.build() == data and again.anim.anims == mmd.anim.anims and again.anim.table == mmd.anim.table
        assert again.tmd.vpool == mmd.tmd.vpool and again.tmd.npool == mmd.tmd.npool
        mp.write_bytes(data)
        meta["mesh_drop"] = {"spec": specs, "before": cur, "after": prims_md5(tmd), "bytes": len(raw) - len(data),
                             "by": "species_mesh_drop.py apply (2026-11-24)"}
        jp.write_text(json.dumps(meta, indent=1))
        print(f"{stem}: dropped {n} primitives; {len(raw)} -> {len(data)} B, animations and vertex pools byte-identical")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
