# Build every species in a species list JSON (DW2 Digimon and skinned glTFs with dw1_new_species.py, one-mesh babies with dw1_species_rigid.py, Digi-Eggs with dw1_species_egg.py; in parallel) and print one line per species; then the model pieces' turns (species_mesh_turn.py), the sleep eye frames (species_eyes.py), the painted mouth frames (species_mouth_frames.py) and the V-pet sprites.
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
                + [x for slot, f in sp.get("anim_frames", {}).items() for x in ("--anim-frames", f"{slot}={root / f}")]
                # "slot_frames": {"0x02": "work/species/x.frames.json"}: baked animations in place of template slots'
                + [x for slot, f in sp.get("slot_frames", {}).items() for x in ("--slot-frames", f"{slot}={root / f}")]
                # "slot_same": {"0x36": "0x34"}: a slot that plays an earlier slot's built animation
                + [x for slot, src in sp.get("slot_same", {}).items() for x in ("--slot-same", f"{slot}={src}")]
                # "mouth": {"jaw" / "jaw_object", "shut", "wide", ...}: the jaw's motion in every slot (species_mouth.py)
                + (["--mouth", json.dumps(sp["mouth"])] if sp.get("mouth") else [])
                # "slot_tol": {"0x1c": 3}: those slots' encoder tolerance N times coarser (PS1 budget)
                + (["--slot-tol", ",".join(f"{k}={v}" for k, v in sp["slot_tol"].items())] if sp.get("slot_tol") else []))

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
                + (["--tech-clips", sp["tech_clips"]] if sp.get("tech_clips") else []) \
                + (["--techs", ",".join(sp["techs"])] if sp.get("techs") else []) \
                + (["--anchor-bones", ",".join(map(str, sp["anchor_bones"]))] if sp.get("anchor_bones") else []) \
                + (["--max-bones", str(sp["max_bones"])] if sp.get("max_bones") else [])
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
               cfg["moveset"], str(Path(a[4]) / sp["stem"])] + ([cfg["proposal"]] if cfg.get("proposal") else []) \
            + (["--size", str(sp["size"])] if sp.get("size") else []) + held(sp) \
            + (["--name", sp["name"]] if sp.get("name") else []) \
            + (["--recolour", sp["recolour"]] if sp.get("recolour") else []) \
            + (["--max-mmd", str(sp["max_mmd"])] if sp.get("max_mmd") else []) \
            + (["--techs", ",".join(sp["techs"])] if sp.get("techs") else []) \
            + (["--anchor-bones", ",".join(map(str, sp["anchor_bones"]))] if sp.get("anchor_bones") else []) \
            + (["--max-bones", str(sp["max_bones"])] if sp.get("max_bones") else [])
            # a DW2 name / colours / list replaced; "anchor_bones": [1]: more tech anchors; "max_bones": a partner
            # skeleton past the PS1's 34 bones (dw1_new_species.py)
        r = subprocess.run(cmd, capture_output=True, text=True)
        return sp["stem"], r.returncode, (r.stdout.strip() or r.stderr.strip().splitlines()[-1])

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(run, [sp for sp in cfg["species"] if only is None or sp["stem"] in only]))
    for stem, rc, msg in results:
        print(f"{'OK  ' if rc == 0 else 'FAIL'} {stem}: {msg}")
    # model pieces turned about their joints (species_mesh_turn.py, species.json "mesh_turn": Gazimon's paws, agent Z
    # 2026-11-22), on the fresh model before anything else reads it
    turns = [stem for stem, rc, _ in results if rc == 0 and any(sp["stem"] == stem and sp.get("mesh_turn")
                                                                  for sp in cfg["species"])]
    if turns:
        r = subprocess.run([sys.executable, "-P", "-E", str(Path(__file__).parent / "species_mesh_turn.py"), "apply",
                            a[4], a[0]] + turns)
        if r.returncode:
            sys.exit("species_mesh_turn.py failed")
    # polygons removed from the model (species_mesh_drop.py, species.json "mesh_drop": SaberLeomon's shoulder blades,
    # 2026-11-24), after the turns, before anything else reads the model
    drops = [stem for stem, rc, _ in results if rc == 0 and any(sp["stem"] == stem and sp.get("mesh_drop")
                                                                  for sp in cfg["species"])]
    if drops:
        r = subprocess.run([sys.executable, "-P", "-E", str(Path(__file__).parent / "species_mesh_drop.py"), "apply",
                            a[4], a[0]] + drops)
        if r.returncode:
            sys.exit("species_mesh_drop.py failed")
    # the sleep's eye frames (species_eyes.py, species.json "sleep_eyes") into the rebuilt textures / model files,
    # before the V-pet sprites, which go around them
    eyes = [stem for stem, rc, _ in results if rc == 0 and any(sp["stem"] == stem and "sleep_eyes" in sp
                                                                 for sp in cfg["species"])]
    if eyes:
        r = subprocess.run([sys.executable, "-P", "-E", str(Path(__file__).parent / "species_eyes.py"), "apply", a[4],
                            a[0], a[1]] + eyes)
        if r.returncode:
            sys.exit("species_eyes.py failed")
    # the painted mouths' frames (species_mouth_frames.py, species.json "mouth_frames"), around the eye frames and
    # before the V-pet sprites, which go around them too
    mouths = [stem for stem, rc, _ in results if rc == 0 and any(sp["stem"] == stem and "mouth_frames" in sp
                                                                   for sp in cfg["species"])]
    if mouths:
        r = subprocess.run([sys.executable, "-P", "-E", str(Path(__file__).parent / "species_mouth_frames.py"), "apply",
                            a[4], a[0]] + mouths)
        if r.returncode:
            sys.exit("species_mouth_frames.py failed")
    # the V-pet flat sprites (vpet_sprites.py) back into the live build's rebuilt textures (a scratch build would
    # record its own spots in work/out/vpet)
    repo = Path(__file__).resolve().parents[2]
    vpet = repo / "work/out/vpet"
    again = [stem for stem, rc, _ in results if rc == 0 and (vpet / f"{stem}.json").exists()]
    if again and Path(a[4]).resolve() == (repo / "work/out/species").resolve():
        subprocess.run([sys.executable, "-P", "-E", str(Path(__file__).parent / "vpet_sprites.py"), "apply", a[4],
                        str(vpet)] + again)
    sys.exit(1 if any(rc for _, rc, _ in results) else 0)


if __name__ == "__main__":
    main()
