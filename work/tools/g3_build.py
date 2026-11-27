# Build a G3 test disc end to end: assemble files, lay out the appended sectors, patch sources (G1 + G3), build in WSL (re-patching overlay sizes until stable), build + verify the disc.
#   python g3_build.py <disc name> [--evo-item-test] [--maps work/maps/<registry>.json]   (run from the dw12 root on
#   Windows; needs WSL Ubuntu-24.04). --maps adds G9's new screens (g9_maps.py, g9_patch_sources.py); --text DIR adds
#   the English rewrite: DIR/fixed (dialogue, dw1_text.py) and DIR/ytext (built-in text, dw1_ytext.py), e.g.
#   --text work/out/text. --egg-chance N: the secret Tsumemon egg's odds in percent (G10; default 20, tests use 100).
#   --mega-cup-daily: for testing the Mega Cup (G12): on every day's schedule, and today's cups open to sign up for
#   at any hour (retail: until 10 am).
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_disc as D  # noqa: E402
import dw1_mmd as M  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DW1 = ROOT / "work/dw1"
TOOLS = ROOT / "work/tools"
SPECIES = ROOT / "work/species/species.json"
SPECIES_BUILD = ROOT / "work/out/species"
G1_MODS = ROOT / "work/out/mods/g1"
MODS = ROOT / "work/out/mods/g3"
G8_MODS = ROOT / "work/out/mods/g8"
BUILD_DIR = "build/us_g3/psx/mwcc"
FIRST_FREE = 0x27978            # first sector after the retail files (where G1 put ALLTIMX.TIM)
OVERLAYS = {"EVL_REL.BIN": 0x9030, "TRN_REL.BIN": 0x6CFC, "TRN2_REL.BIN": 0x5590,   # G1 sizes; re-measured each build
            "DOO2_REL.BIN": 0xB6EC, "DOOA_REL.BIN": 0x78AC,                       # G8 (retail sizes)
            "FISH_REL.BIN": 0xD96C, "KAR_REL.BIN": 0x101EC,                       # the built-in text rewrite
            "BTL_REL.BIN": 0x2349C, "STD_REL.BIN": 0x2D3E8,                       # (--text) can change these
            "DGET_REL.BIN": 0x14F8}                                               # G12: the Mega Cup's checks
TAMA = ("TAMA.TMD", "TAMA.TIM")  # G8: the egg files with a fifth egg (dw1_tama.py), same sizes as retail
WSL = ["wsl", "-d", "Ubuntu-24.04", "--"]


def wsl_path(p):
    p = Path(p).resolve()
    return "/mnt/" + p.drive[0].lower() + p.as_posix()[2:]


def run(cmd, log=None):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if log:
        Path(log).write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        sys.exit(f"failed ({r.returncode}): {' '.join(map(str, cmd))}\n{(r.stdout + r.stderr)[-3000:]}")
    return r.stdout


def sectors(size):
    return (size + 2047) // 2048


def species_mmd(path):
    """An MMD as it goes on the disc; a new species' with its template's texture copies dropped
    (dw1_mmd.strip_texmove_mmd: they would paste the template's eye and mouth frames over its own texture)."""
    meta = path.with_suffix(".json")
    if path.parent.parent != SPECIES_BUILD or not meta.exists():
        return path.read_bytes()
    data, n = M.strip_texmove_mmd(path.read_bytes(), json.loads(meta.read_text(encoding="utf-8"))["bone_count"])
    if n:
        print(f"{path.name}: {n} template texture copies dropped")
    return data


LOCK = ROOT / "work/out/.g3_build.lock"   # one build at a time: the work/dw1 tree, its build dir and work/out/mods are shared


def main():
    """Waits for any other g3_build to finish (a lock folder), runs the build, and always leaves work/dw1's sources clean
    (a failed build used to leave them patched, and the next build died; parallel builds patched each other's tree)."""
    import os
    import time
    waited = False
    while True:
        try:
            LOCK.mkdir(parents=False)
            break
        except FileExistsError:
            if not waited:
                owner = (LOCK / "owner.txt").read_text(encoding="utf-8") if (LOCK / "owner.txt").exists() else "?"
                print(f"g3_build: another build is running ({owner.strip()}); waiting for {LOCK}", flush=True)
                waited = True
            time.sleep(5)
    try:
        (LOCK / "owner.txt").write_text(f"{' '.join(sys.argv[1:2])} pid {os.getpid()} since {time.ctime()}", encoding="utf-8")
        build()
    finally:
        subprocess.run(["git", "-C", str(DW1), "checkout", "--", "src", "include", "text"], capture_output=True)
        for f in DW1.joinpath("src").rglob(".tmp*.c"):
            f.unlink()
        shutil.rmtree(LOCK, ignore_errors=True)


def build():
    a = sys.argv[1:]
    if not a:
        sys.exit("usage: g3_build.py <disc name> [--evo-item-test]")
    name, test = a[0], "--evo-item-test" in a
    cfg = json.loads(SPECIES.read_text(encoding="utf-8"))
    stems = [sp["stem"] for sp in cfg["species"]]

    # 1. files: ALLTIM grows by one slot per species (slot index = type); every new MMD (G1's VEED + the species)
    # goes into one sector-aligned container, DW12.BIN, because each extra root entry would overflow the root
    # directory sector and shift the whole disc. The game finds MMDs through FILE_OFFSET_TABLE only.
    MODS.mkdir(parents=True, exist_ok=True)
    alltim = G1_MODS.joinpath("ALLTIM.TIM").read_bytes() + b"".join((SPECIES_BUILD / s / f"{s}.TIM").read_bytes() for s in stems)
    veed_tim = ROOT / "work/out/vpet_veed/VEED/VEED.TIM"   # Veedramon's texture with its V-pet flat sprite
    if veed_tim.exists():                                  # (vpet_sprites.py veed: slot 180 of G1's ALLTIM, written into)
        veed = veed_tim.read_bytes()
        if len(veed) != 9 * 2048:
            sys.exit(f"{veed_tim}: {len(veed)} B, a texture slot is {9 * 2048}")
        alltim = alltim[:180 * len(veed)] + veed + alltim[181 * len(veed):]
    (MODS / "ALLTIM.TIM").write_bytes(alltim)
    members = [("VEED", G1_MODS / "VEED.MMD")] + [(s, SPECIES_BUILD / s / f"{s}.MMD") for s in stems]
    box, offsets = bytearray(), {}
    for stem, path in members:
        data = species_mmd(path)
        offsets[stem] = (len(box) // 2048, len(data), data)
        box += data + bytes(-len(data) % 2048)
    # G6: new tech effect blocks (0x5000 bytes = 10 sectors each, ids 122+ in order, then the retail ids taken over in
    # order: g6_patch_sources.py's efe.c mapping) follow the MMDs
    techs_json = ROOT / "work/species/new_techs.json"
    techs = sorted(json.loads(techs_json.read_text(encoding="utf-8"))["techs"], key=lambda t: (t["id"] < 122, t["id"])) \
        if techs_json.exists() else []
    efe_first, efe_blocks = len(box) // 2048, b""
    for t in techs:
        out_efe = MODS / f"T{t['id']}.EFE"
        print(run([sys.executable, "-I", str(TOOLS / "dw2_fx_efe.py"), str(ROOT / "work/extracted/dw2"), str(DW1),
                   str(techs_json), str(t["id"]), str(out_efe)]).strip())
        efe_blocks += out_efe.read_bytes()
    box += efe_blocks
    # G9: new screens, retail screens with exits to them and the grown DG.SCN go after the tech blocks (a container of
    # their own would be one more root entry and shift the disc, as above)
    g9_dir, g9_first, g9_box = ROOT / "work/out" / name / "g9", len(box) // 2048, b""
    g9 = "--maps" in a or "--text" in a
    if g9:
        reg = str(ROOT / a[a.index("--maps") + 1]) if "--maps" in a else "-"
        text = ["--text", str(ROOT / a[a.index("--text") + 1] / "fixed")] if "--text" in a else []
        print(run([sys.executable, "-I", str(TOOLS / "g9_maps.py"), reg, str(g9_dir)] + text).strip())
        g9_box = (g9_dir / "DW12MAP.BIN").read_bytes()
        box += g9_box
    (MODS / "DW12.BIN").write_bytes(box)
    # G7: every Digimon's texture slot (9 ALLTIM sectors) directly followed by its model, so loading an NPC reads the
    # two back to back instead of seeking across the disc twice (loadDigimonTexture + readFile in loadMMD)
    file_table = (DW1 / "src/main/file_table_us.c").read_text(encoding="utf-8")
    retail = {t: stem for t, (stem, _, _) in enumerate(M.load_types(DW1)) if t > 0 and f'"{stem}.MMD"' in file_table}
    npc_models = {t: (stem, M.mmd_path(DW1 / "disks/us", t, stem)) for t, stem in retail.items()}
    npc_models[180] = ("VEED", G1_MODS / "VEED.MMD")
    npc_models.update({181 + i: (s, SPECIES_BUILD / s / f"{s}.MMD") for i, s in enumerate(stems)})
    slot = 9 * 2048
    if len(alltim) < (max(npc_models) + 1) * slot:
        sys.exit("ALLTIM.TIM has fewer texture slots than types")
    npc_box, npc_tex, npc_mmd = bytearray(), {}, {}
    for t in sorted(npc_models):
        stem, path = npc_models[t]
        npc_tex[t] = len(npc_box) // 2048
        npc_box += alltim[t * slot:(t + 1) * slot]
        data = species_mmd(path)
        npc_mmd[stem] = (len(npc_box) // 2048, len(data), data)
        npc_box += data + bytes(-len(data) % 2048)
    (MODS / "DW12NPC.BIN").write_bytes(npc_box)
    added = [("ALLTIMX.TIM", MODS / "ALLTIM.TIM"), ("DW12.BIN", MODS / "DW12.BIN"), ("DW12NPC.BIN", MODS / "DW12NPC.BIN")]

    # 2. layout: additions are appended in argument order from FIRST_FREE, then the moved VS overlay and exe
    lba, pos = {}, FIRST_FREE
    for fname, path in added:
        lba[fname] = (pos, path.stat().st_size)
        pos += sectors(path.stat().st_size)
    for stem, (sec, size, _) in offsets.items():
        lba[f"{stem}.MMD"] = (lba["DW12.BIN"][0] + sec, size)
    npc_base = lba["DW12NPC.BIN"][0]
    for stem, (sec, size, _) in npc_mmd.items():          # every model is read from beside its texture
        lba[f"{stem}.MMD"] = (npc_base + sec, size)
    tex_json = MODS / "npc_textures.json"
    tex_json.write_text(json.dumps({str(t): npc_base + s for t, s in npc_tex.items()}), encoding="utf-8")
    efe_sector = lba["DW12.BIN"][0] + efe_first
    vs_sector = pos

    chart_json = ROOT / "work/out/chart_icons.json"
    if cfg.get("proposal"):   # chart icons for the new types (renders each species small; see chart_icons.py)
        print(run([sys.executable, "-I", str(TOOLS / "chart_icons.py"), str(DW1), str(DW1 / "disks/us"), str(SPECIES),
                   str(SPECIES_BUILD), str(G1_MODS), str(ROOT / cfg["proposal"]), str(chart_json),
                   str(ROOT / "work/out/previews/chart.png")]).strip())

    # G8: fifth Digi-Egg (egg model + icon recoloured into TAMA.TMD / TAMA.TIM); it hatches the mod's Dodomon once
    # work/species lists it (type 181 + its index, as above), Botamon until then
    print(run([sys.executable, "-I", str(TOOLS / "dw1_tama.py"), "--out", str(G8_MODS)]).strip())
    baby5 = 181 + stems.index("DODO") if "DODO" in stems else 1
    if baby5 == 1:
        print("G8: no DODO in species.json yet: the fifth egg hatches Botamon (type 1) as a stand-in")

    out_dir = DW1 / BUILD_DIR
    sizes, vs_size = dict(OVERLAYS), 0x20804
    for attempt in range(3):
        # 3. sources: clean tree, G1 (no test flags), G3
        run(["git", "-C", str(DW1), "checkout", "--", "src", "include", "text"])
        g1 = [sys.executable, "-I", str(TOOLS / "g1_patch_sources.py"), str(DW1),
              "--veed", "0x%x:0x%x" % lba["VEED.MMD"], "--alltim", "0x%x:0x%x" % lba["ALLTIMX.TIM"],
              "--file", f"VS_REL.BIN={vs_sector}:0x{vs_size:x}"]
        for stem in npc_mmd:                                # retail models moved beside their textures
            if stem != "VEED" and stem not in stems:
                g1 += ["--file", f"{stem}.MMD=0x{lba[stem + '.MMD'][0]:x}:0x{lba[stem + '.MMD'][1]:x}"]
        for ovl, size in sizes.items():
            g1 += ["--size", f"{ovl}=0x{size:x}"]
        run(g1)
        g3 = [sys.executable, "-I", str(TOOLS / "g3_patch_sources.py"), str(DW1), str(SPECIES), str(SPECIES_BUILD)]
        for s in stems:
            g3 += ["--mmd", f"{s}=0x%x:0x%x" % lba[f"{s}.MMD"]]
        print(run(g3 + (["--evo-item-test"] if test else [])).strip())
        if cfg.get("proposal"):   # G4: evolution chart, requirements, levels, tech lists
            print(run([sys.executable, "-I", str(TOOLS / "g4_patch_sources.py"), str(DW1), str(ROOT / cfg["proposal"])]).strip())
            # G5: evolution chart page 2 (icons generated before the loop)
            print(run([sys.executable, "-I", str(TOOLS / "g5_patch_sources.py"), str(DW1), str(chart_json)]).strip())
        if techs:   # G6: new techs (MOVE_DATA rows, names, EFE blocks in DW12.BIN, signature learning)
            print(run([sys.executable, "-I", str(TOOLS / "g6_patch_sources.py"), str(DW1), str(techs_json),
                       "--efe-sector", hex(efe_sector)]).strip())
        # G7: walking screen changes wipe instead of fading
        print(run([sys.executable, "-I", str(TOOLS / "g7_patch_sources.py"), str(DW1), "--npc-textures", str(tex_json)]).strip())
        # G8: five eggs in the rebirth egg box
        print(run([sys.executable, "-I", str(TOOLS / "g8_egg_patch_sources.py"), str(DW1), "--baby5", str(baby5)]).strip())
        if "DODO" in stems and "DRMN" in stems:   # G8: Dodomon grows into Dorimon, hatch stats, Kunemon's bed
            print(run([sys.executable, "-I", str(TOOLS / "g8_line_patch_sources.py"), str(DW1), str(SPECIES)]).strip())
        if "TSUM" in stems and "KERA" in stems:   # G10: the secret sixth egg (palette swap at the hatch), Tsumemon's
            print(run([sys.executable, "-I", str(TOOLS / "g10_egg_patch_sources.py"), str(DW1)]).strip())   # line,
            chance = ["--chance", a[a.index("--egg-chance") + 1]] if "--egg-chance" in a else []   # requirement flags
            print(run([sys.executable, "-I", str(TOOLS / "g10_line_patch_sources.py"), str(DW1), str(SPECIES)]
                      + chance).strip())
        if all(s in stems for s in ("TSUM", "KERA", "INFE", "DIAB")):   # G11: crater visions (Digimon routine
            # 11; File City South's crater script calls it, so it is always in: without it the script would wait)
            print(run([sys.executable, "-I", str(TOOLS / "g11_vision_patch_sources.py"), str(DW1), str(SPECIES)]).strip())
        # G11: a won fight's drops into the Item Bank (Digimon routine 13; the tower, the Rift Chamber and the Data
        # Arena call it after their fights, so it is always in: without it they would only lose the drops, silently)
        print(run([sys.executable, "-I", str(TOOLS / "g11_bank_patch_sources.py"), str(DW1)]).strip())
        # G11: retail US text layout bugs in code: the battle-end MP Consumption Bonus message (it never closed: a
        # soft-lock) and the sleep menu's cut "Save and go to sleep"
        print(run([sys.executable, "-I", str(TOOLS / "g11_textfix_patch_sources.py"), str(DW1)]).strip())
        # G11: retail's arena exit drew a looping ordering table (every cup, won or lost): gameLoop's frame went on in
        # the cup's last, already drawn table and linked DR_OFFSETS there twice (a GPU timeout on a PS1, the native
        # DrawOTag loop warning); now it goes on in a cleared table of the next buffer, as after a field battle
        print(run([sys.executable, "-I", str(TOOLS / "g11_otfix_patch_sources.py"), str(DW1)]).strip())
        # G11: retail's shop amount box (US tab codes in drawString2) cleared 24 words past the text area's right edge,
        # into the background tile in VRAM slot (768, 256): a black box on the ground (the market, 2026-11-23); text
        # clears now stay inside the text area
        print(run([sys.executable, "-I", str(TOOLS / "g11_textclip_patch_sources.py"), str(DW1)]).strip())
        if all(s in stems for s in ("SABR", "WARG", "DIAB", "MGRU", "SERA", "MAGN")) and cfg.get("proposal"):
            # G12: the Mega Cup (arena cup 23) and the new Digimon in the retail cups
            print(run([sys.executable, "-I", str(TOOLS / "g12_megacup_patch_sources.py"), str(DW1), str(SPECIES),
                       str(ROOT / cfg["proposal"])] + (["--daily"] if "--mega-cup-daily" in a else [])).strip())
            # G13: the new Digimon's V-pet sprites (vpet_sprites.py): the battle's flat sprite and the bracket's icons
            print(run([sys.executable, "-I", str(TOOLS / "g13_vpet_patch_sources.py"), str(DW1), str(SPECIES),
                       str(ROOT / "work/out/vpet")]).strip())
        if all(s in stems for s in ("SABR", "WARG", "DIAB", "DIAX")):   # G11: battle balance (partner Megas at the
            # caps deal x1.10 / take x0.90, the final boss DIAX deals x1.20; BTL_calculateDamage calls main)
            print(run([sys.executable, "-I", str(TOOLS / "g11_balance_patch_sources.py"), str(DW1), str(SPECIES)]).strip())
        # G14: the arena / Battle Mode fight camera framed for big fighters; techs a hit interrupts only early on
        print(run([sys.executable, "-I", str(TOOLS / "g14_battle_patch_sources.py"), str(DW1),
                   str(ROOT / "work/species/new_techs.json"), str(SPECIES), str(SPECIES_BUILD)]).strip())
        if any("sleep_eyes" in sp for sp in cfg["species"]):   # G15: the added Digimon close their eyes in their
            # sleep and open them for every other slot (anim.c; frames from species_eyes.py, checked against them)
            print(run([sys.executable, "-I", str(TOOLS / "g15_sleep_eyes_patch_sources.py"), str(DW1), str(SPECIES),
                       str(SPECIES_BUILD)]).strip())
        if any("mouth_frames" in sp for sp in cfg["species"]):   # G17: painted mouths that move (anim.c, on anchors
            # of its own beside G15's; frames from species_mouth_frames.py, checked against their crc)
            print(run([sys.executable, "-I", str(TOOLS / "g17_mouth_frames_patch_sources.py"), str(DW1), str(SPECIES),
                       str(SPECIES_BUILD)]).strip())
        if any("finisher_heal" in sp for sp in cfg["species"]):   # G16: finishers that heal their user instead of
            # hitting (Seraphimon's; no effect script, a white flash and HP / MP to max on a frame of the finisher)
            print(run([sys.executable, "-I", str(TOOLS / "g16_heal_finisher_patch_sources.py"), str(DW1),
                       str(SPECIES)]).strip())
        if g9:   # G9: new screens' rows, names, file table entries, map heads (and the rewritten scripts)
            print(run([sys.executable, "-I", str(TOOLS / "g9_patch_sources.py"), str(DW1), str(g9_dir / "g9_manifest.json"),
                       "--base", str(lba["DW12.BIN"][0] + g9_first)]).strip())
            # G11: the Battle Tower's host in the rift's colours (needs G9's DW12_MAP_VARIANT_SCREEN)
            print(run([sys.executable, "-I", str(TOOLS / "g11_rift_patch_sources.py"), str(DW1)]).strip())
            if "TSUM" in stems and "KERA" in stems:   # G11: File City's corruption as the tower's floors are beaten
                print(run([sys.executable, "-I", str(TOOLS / "g11_city_patch_sources.py"), str(DW1), str(SPECIES)]).strip())
                # G11: Coelamon's shadows in the plaza's lake (from 7 tower wins)
                print(run([sys.executable, "-I", str(TOOLS / "g11_shadows_patch_sources.py"), str(DW1)]).strip())
                # G11: a faint mist (Misty Trees' haze at a quarter + ground puffs) while the city looks dark
                print(run([sys.executable, "-I", str(TOOLS / "g11_mist_patch_sources.py"), str(DW1)]).strip())
            # G11: the Battle Tower room's crowd eyes, drawn and moved by the game (after the shadows and the mist:
            # it hooks the end of renderMapOverlays behind theirs)
            if "--maps" in a:
                print(run([sys.executable, "-I", str(TOOLS / "g11_eyes_patch_sources.py"), str(DW1), reg]).strip())
                # G11: the Data Arena's falling data, drawn and moved by the game (after the eyes: it hooks in
                # behind theirs; screen 243's map folder made with dw2_room.py arena --streaks none)
                print(run([sys.executable, "-I", str(TOOLS / "g11_arena_patch_sources.py"), str(DW1), reg]).strip())
                # G11: File City's ground details from 3 tower wins: the black data puddle in File City South's crack
                # (the circuit pulses: out) (after the arena: it hooks the end of renderMapOverlays behind theirs)
                print(run([sys.executable, "-I", str(TOOLS / "g11_details_patch_sources.py"), str(DW1), reg]).strip())
        if "--text" in a and (ROOT / a[a.index("--text") + 1] / "ytext").is_dir():   # built-in text rewrite
            print(run([sys.executable, "-I", str(TOOLS / "dw1_ytext.py"), "patch", str(DW1),
                       str(ROOT / a[a.index("--text") + 1] / "ytext")]).strip())
        # 4. build
        run(WSL + ["bash", wsl_path(TOOLS / "wsl_make_dw1.sh"), f"BUILD_DIR={BUILD_DIR}"], log=MODS / "exe_build.log")
        got = {ovl: (out_dir / ovl).stat().st_size for ovl in sizes}
        got_vs = (out_dir / "VS_REL.BIN").stat().st_size
        if got == sizes and got_vs == vs_size:
            break
        print(f"overlay sizes changed {sizes} / VS 0x{vs_size:x} -> {got} / VS 0x{got_vs:x}; re-patching")
        sizes, vs_size = got, got_vs
    else:
        sys.exit("overlay sizes did not settle")
    for ovl, size in sizes.items():   # an overlay replaced in place must keep its sector count (nothing after it moves)
        if sectors(size) > sectors((DW1 / "disks/us" / ovl).stat().st_size):
            sys.exit(f"{ovl} grew to {size} B ({sectors(size)} sectors), more sectors than on the retail disc")
    for p in DW1.joinpath("src").rglob(".tmp*.c"):
        p.unlink()
    diff = run(["git", "-C", str(DW1), "diff", "--", "src", "include", "text"])
    (ROOT / "work/patches" / f"{name}.diff").write_text(diff, encoding="utf-8")
    run(["git", "-C", str(DW1), "checkout", "--", "src", "include", "text"])  # the tools read the clean tables
    exe = (out_dir / "SLUS_010.32").stat().st_size
    (ROOT / "work/out" / name).mkdir(parents=True, exist_ok=True)   # the native build needs this disc's own ELF
    shutil.copy2(out_dir / "SLUS_010.32.elf", ROOT / "work/out" / name / "SLUS_010.32.elf")
    print(f"exe {exe} B ({sectors(exe)} sectors); overlays {', '.join(f'{k} 0x{v:x}' for k, v in sizes.items())}; VS 0x{vs_size:x}")

    # 5. disc
    b = wsl_path(out_dir)
    reps = [f"{p.name}={b}/{p.name}" for p in sorted(out_dir.glob("*_REL.BIN")) if p.name != "VS_REL.BIN"]
    reps += [f"ETCDAT/{fname}={wsl_path(G8_MODS / fname)}" for fname in TAMA]
    reps += [f"+{fname}={wsl_path(path)}" for fname, path in added]
    reps += [f"MOVE:VS_REL.BIN={b}/VS_REL.BIN", f"MOVE:SLUS_010.32={b}/SLUS_010.32"]
    log = run(WSL + ["bash", wsl_path(TOOLS / "wsl_build_disc.sh"), name] + reps)
    disc_log = ROOT / "work/out" / name / "build_disc.log"
    disc_log.write_text(log, encoding="utf-8")
    print("\n".join(line for line in log.splitlines() if "FILE_OFFSET_TABLE" in line or "problems" in line or line.startswith("  ")))
    image = ROOT / "work/out" / name / f"{name}.bin"
    with open(image, "rb") as f:  # each MMD must read back from the image at its table sector
        for stem, (_, size, data) in list(offsets.items()) + list(npc_mmd.items()):
            sec, got = lba[f"{stem}.MMD"][0], b""
            for k in range(sectors(size)):
                f.seek((sec + k) * 2352 + 24)
                got += f.read(2048)
            if got[:size] != data:
                sys.exit(f"{stem}.MMD does not read back at sector {sec}")
        for t, sec in npc_tex.items():                    # and every texture slot beside its model
            f.seek((npc_base + sec) * 2352 + 24)
            if f.read(2048) != alltim[t * slot:t * slot + 2048]:
                sys.exit(f"type {t} texture does not read back at sector {npc_base + sec}")
    print(f"all {len(offsets) + len(npc_mmd)} MMDs and {len(npc_tex)} texture slots read back from {image.name}")
    with open(image, "rb") as f:  # and the tech blocks where getEFEDATEntry looks for them
        got = b""
        for k in range(len(efe_blocks) // 2048):
            f.seek((efe_sector + k) * 2352 + 24)
            got += f.read(2048)
        if got != efe_blocks:
            sys.exit(f"tech effect blocks do not read back at sector {efe_sector}")
    if techs:
        print(f"{len(techs)} tech effect blocks read back at sector 0x{efe_sector:x}")
    table = {n: (sec, size) for sec, size, n in D.exe_file_table(image, DW1)}   # G8: the egg files where the game reads them
    with open(image, "rb") as f:
        for fname in TAMA:
            data, (sec, size) = (G8_MODS / fname).read_bytes(), table[fname]
            got = b"".join(D.read_sector(f, sec + k) for k in range(sectors(size)))[:size]
            if size != len(data) or got != data:
                sys.exit(f"{fname} does not read back at sector 0x{sec:x}")
    print(f"{' and '.join(TAMA)} (five eggs) read back at their table sectors")
    if g9:   # G9: every file of the screens' part of DW12.BIN where the exe's table points
        man = json.loads((g9_dir / "g9_manifest.json").read_text(encoding="utf-8"))
        g9_base = lba["DW12.BIN"][0] + g9_first
        with open(image, "rb") as f:
            for fname, (off, size) in man["files"].items():
                sec, tsize = table[fname]
                got = b"".join(D.read_sector(f, sec + k) for k in range(sectors(size)))[:size]
                if (sec, tsize) != (g9_base + off, size) or got != g9_box[off * 2048:off * 2048 + size]:
                    sys.exit(f"G9: {fname} does not read back at its table sector 0x{sec:x}")
            for alias, retail_name in man.get("aliases", {}).items():   # variants: retail files at their own sectors
                sec, tsize = table[alias]
                want = next((DW1 / "disks/us").rglob(retail_name)).read_bytes()
                got = b"".join(D.read_sector(f, sec + k) for k in range(sectors(tsize)))[:tsize]
                if tsize != len(want) or got != want:
                    sys.exit(f"G9: {alias} does not read back the retail {retail_name} at sector 0x{sec:x}")
        print(f"G9: {len(man['files'])} files ({', '.join(man['files'])}) read back at their table sectors"
              + (f"; {len(man.get('aliases', {}))} retail aliases too" if man.get("aliases") else ""))

    # 6. symbols for the test helpers
    nm = run(WSL + ["bash", "-c", f"cd {wsl_path(DW1)} && mipsel-linux-gnu-nm {BUILD_DIR}/SLUS_010.32.elf"
                                  f" | grep -E ' (INVENTORY|PARTNER_PARA|PARTNER_ENTITY|CURRENT_FRAME|PARTNER_STATE|PARTNER_SUB_STATE"
                                  f"|PARTNER_ANIMATION|STOP_DISTANCE_TIMER|EMOTION_ANIM_TIMEOUT|IS_STANDING_STILL"
                                  f"|TAMER_STATE|TAMER_SUB_STATE|FADE_OUT_CURRENT|FADE_IN_CURRENT|CURRENT_SCREEN|DW12_WIPE_ENABLED|DW12_PROF|DW12_READS|DW12_READ_COUNT)$'"])
    syms = {line.split()[-1]: int(line.split()[0], 16) for line in nm.splitlines() if line.strip()}
    print(", ".join(f"{k} 0x{v:08X}" for k, v in sorted(syms.items()) if k in ("INVENTORY", "PARTNER_PARA", "PARTNER_ENTITY")))
    # one file to load in PCSX-Redux: addresses + item list + level/name per type for the test windows
    out = ROOT / "work/out" / name
    data = json.loads((ROOT / "work/out/dw1_evo_data.json").read_text(encoding="utf-8")) \
        if (ROOT / "work/out/dw1_evo_data.json").exists() else {"digimon": []}
    levels = {d["type"]: d["level"] for d in data["digimon"]}
    names = {d["type"]: d["name"] for d in data["digimon"]}
    if cfg.get("proposal"):
        for n in json.loads((ROOT / cfg["proposal"]).read_text(encoding="utf-8"))["new"]:
            levels[n["type"]] = {"Fresh": 1, "In-Training": 2, "Rookie": 3, "Champion": 4, "Ultimate": 5}[n["level"]]
            names[n["type"]] = n["name"]
    tools = TOOLS.as_posix()
    lines = [f"-- {name}: generated by g3_build.py; load with run_redux.ps1 -Lua {tools}/redux_give_item.lua "
             f"-LuaPrelude \"dofile('{out.as_posix()}/redux_prelude.lua')\""]
    main_syms = ("INVENTORY", "PARTNER_PARA", "PARTNER_ENTITY")
    lines += [f"DW12_{k} = 0x{v:08X}" for k, v in sorted(syms.items()) if k in main_syms]
    lines.append("DW12_SYM = {" + ", ".join(f"{k} = 0x{v:08X}" for k, v in sorted(syms.items()) if k not in main_syms) + "}")
    lines += ["DW12_LEVELS = {" + ", ".join(f"[{t}] = {lv}" for t, lv in sorted(levels.items())) + "}",
              "DW12_NAMES = {" + ", ".join(f'[{t}] = "{nm}"' for t, nm in sorted(names.items())) + "}"]
    if test:   # the give-item window lists the remapped evolution items (G3 --evo-item-test)
        tnames = {180: "Veedramon"}
        tnames.update({181 + i: sp.get("name", sp["stem"]) for i, sp in enumerate(cfg["species"])})
        for n in (json.loads((ROOT / cfg["proposal"]).read_text(encoding="utf-8"))["new"] if cfg.get("proposal") else []):
            tnames[n["type"]] = n["name"]
        # each species' own item, species.json "evo_item" (stable since 2026-11-27, agent AK; a hidden species' number
        # keeps its retail target), as g3_patch_sources.py assigns them
        owned = {0x47: 180} | {int(sp["evo_item"], 16): 181 + i for i, sp in enumerate(cfg["species"])
                               if sp.get("evo_item") is not None and not sp.get("hidden")}
        rows = [f'    {{0x{it:02X}, "{tnames[t]}"}}' for it, t in sorted(owned.items())]
        (out / "items.lua").write_text(f"-- {name}: evolution items -> the new types (species.json evo_item; any partner, "
                                       f"no level check)\nDW12_ITEMS = {{\n" + ",\n".join(rows) + "\n}\n", encoding="utf-8")
    if (out / "items.lua").exists():
        lines.append(f"dofile('{out.as_posix()}/items.lua')")
    lines.append(f"dofile('{tools}/redux_evo_test.lua')")
    lines.append(f"DW12_ANIM_LOG = '{out.as_posix()}/anim_log.txt'")
    lines.append(f"dofile('{tools}/redux_anim_log.lua')")
    lines.append(f"DW12_TRANSITION_LOG = '{out.as_posix()}/transition_log.txt'")
    lines.append(f"dofile('{tools}/redux_transition_log.lua')")
    (out / "redux_prelude.lua").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out / 'redux_prelude.lua'}")


if __name__ == "__main__":
    main()
