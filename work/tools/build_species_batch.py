# Build every species in a species list JSON (DW2 Digimon and skinned glTFs with dw1_new_species.py, one-mesh babies with dw1_species_rigid.py, Digi-Eggs with dw1_species_egg.py; in parallel) and print one line per species.
#   python build_species_batch.py <species.json> <dw2 extracted dir> <dw1 disks/us> <dw1 decomp root> <out dir> [--only STEM,...]
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def main():
    a = sys.argv[1:]
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    a = [x for i, x in enumerate(a) if x != "--only" and (i == 0 or a[i - 1] != "--only")]
    if len(a) != 5:
        sys.exit("usage: build_species_batch.py <species.json> <dw2 extracted dir> <dw1 disks/us> <dw1 decomp root> <out dir>")
    cfg = json.loads(Path(a[0]).read_text())
    tool = Path(__file__).parent / "dw1_new_species.py"

    def held(sp):   # "held_poses": {"0x06": "work/species/x_pose.json"}: held poses in empty slots (dw1_new_species.py)
        root = Path(__file__).resolve().parents[2]
        return ([x for slot, f in sp.get("held_poses", {}).items() for x in ("--held-pose", f"{slot}={root / f}")]
                # "anim_frames": {"0x06": "work/species/x.frames.json"}: baked animations in empty slots
                + [x for slot, f in sp.get("anim_frames", {}).items() for x in ("--anim-frames", f"{slot}={root / f}")])

    def run(sp):
        root = Path(__file__).resolve().parents[2]
        if "clips" in sp:   # a skinned glTF with its own skeleton and clips (dw1_new_species.py through glb_skin.py;
            # numpy, so -P -E like the rigid builder)
            cmd = [sys.executable, "-P", "-E", str(tool), str(root / sp["glb"]), sp["clips"], a[2], a[3], str(sp["template"]),
                   sp["stem"], cfg["moveset"], str(Path(a[4]) / sp["stem"])] + ([cfg["proposal"]] if cfg.get("proposal") else [])
            cmd += ["--name", sp["name"]] + (["--size", str(sp["size"])] if sp.get("size") else []) \
                + (["--tris", str(sp["tris"])] if sp.get("tris") else []) + (["--bones", str(sp["bones"])] if sp.get("bones") else []) \
                + (["--part-floor", str(sp["part_floor"])] if sp.get("part_floor") else []) \
                + (["--max-mmd", str(sp["max_mmd"])] if sp.get("max_mmd") else []) \
                + (["--eye-rim", str(sp["eye_rim"])] if sp.get("eye_rim") else []) \
                + (["--eye-push", str(sp["eye_push"])] if sp.get("eye_push") is not None else []) \
                + (["--foot-ik"] if sp.get("foot_ik") else []) + held(sp) \
                + (["--tech-clips", sp["tech_clips"]] if sp.get("tech_clips") else [])
            r = subprocess.run(cmd, capture_output=True, text=True)
            return sp["stem"], r.returncode, (r.stdout.strip() or r.stderr.strip().splitlines()[-1])
        if "tama_egg" in sp:   # one of the hatch scene's Digi-Eggs (TAMA.TMD) in six parts (dw1_species_egg.py; -P -E:
            # it imports the rigid builder, which needs numpy)
            cmd = [sys.executable, "-P", "-E", str(Path(__file__).parent / "dw1_species_egg.py"), a[2], a[3], str(sp["template"]),
                   sp["stem"], str(Path(a[4]) / sp["stem"]), "--name", sp["name"], "--egg", str(sp["tama_egg"])]
            cmd += ["--size", str(sp["size"])] if sp.get("size") else []
            r = subprocess.run(cmd, capture_output=True, text=True)
            return sp["stem"], r.returncode, (r.stdout.strip() or r.stderr.strip().splitlines()[-1])
        if "dw2" not in sp:   # a one-mesh baby-skeleton species: an OBJ or a DW1 type's own model (dw1_species_rigid.py)
            root = Path(__file__).resolve().parents[2]
            # -P -E, not -I: this builder needs numpy and Pillow, which may be user-site packages
            cmd = [sys.executable, "-P", "-E", str(Path(__file__).parent / "dw1_species_rigid.py"), a[2], a[3], str(sp["template"]),
                   sp["stem"], str(Path(a[4]) / sp["stem"]), "--name", sp["name"]]
            cmd += (["--obj", str(root / sp["obj"]), "--texture", str(root / sp["texture"])] if "obj" in sp
                    else ["--glb", str(root / sp["glb"])] if "glb" in sp else ["--model", str(sp["dw1_model"])])
            cmd += ["--yaw", str(sp["yaw"])] if "yaw" in sp else []
            cmd += ["--raise-template", str(sp["raise_template"])] if "raise_template" in sp else []
            cmd += ["--size", str(sp["size"])] if sp.get("size") else []
            cmd += ["--tris", str(sp["tris"])] if sp.get("tris") else []
            cmd += ["--multi-palette"] if sp.get("multi_palette") else []
            r = subprocess.run(cmd, capture_output=True, text=True)
            return sp["stem"], r.returncode, (r.stdout.strip() or r.stderr.strip().splitlines()[-1])
        cmd = [sys.executable, "-I", str(tool), a[1], sp["dw2"], a[2], a[3], str(sp["template"]), sp["stem"],
               cfg["moveset"], str(Path(a[4]) / sp["stem"])] + ([cfg["proposal"]] if cfg.get("proposal") else [])             + (["--size", str(sp["size"])] if sp.get("size") else []) + held(sp)
        r = subprocess.run(cmd, capture_output=True, text=True)
        return sp["stem"], r.returncode, (r.stdout.strip() or r.stderr.strip().splitlines()[-1])

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(run, [sp for sp in cfg["species"] if only is None or sp["stem"] in only]))
    for stem, rc, msg in results:
        print(f"{'OK  ' if rc == 0 else 'FAIL'} {stem}: {msg}")
    sys.exit(1 if any(rc for _, rc, _ in results) else 0)


if __name__ == "__main__":
    main()
