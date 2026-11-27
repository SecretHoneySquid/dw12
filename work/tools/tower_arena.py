# The Battle Tower's floor screen (BTOWER, screen 241): DW1's own File City tournament arena (STDDAT T_TOGI, the steel ring the user picked) drawn through a field camera as a DW1 map screen, its ring walkable, the warp pad home at its near edge, and arrival points; in the rift's look (arena_drafts.py draft A), green and purple (9 wins: tower_floors.json "late").
#   python -P -E work/tools/tower_arena.py [out root]     (default work/out/tower_arena: BTOWER green, BTOWERP purple)
# The tournament engine (STD) that normally shows this arena fights one on one; a field screen dressed as the arena
# takes DW1's ordinary battles, which take up to three opponents (handleBattleStart: a set party in pstats 0xFB-0xFD).
# The ring is world-centred (the model's origin): its steel floor is y = 0 out to radius 3120 (arena_stage.py), so
# cells whose centre lies within WALK_R are walkable. The NPC records (the host WaruMonzaemon and the opponents) come
# from the g9 registry (work/maps/file_city_south.json, screen 241 "npcs"), the floors' logic from work/maps/TOWER.dws.
# The look (the user's pick, 2026-10-20): draft A of arena_drafts.py, dark steel, the lamps and their cones in the
# rift's colour, a crowd in shadow with pairs of glowing eyes, a light strip under the ring's lip; BTOWER is the green
# one, BTOWERP the purple one the registry's 10-win versions use (tower_floors.py). The crowd's glowing eyes are not in
# the picture: each folder's eyes.json lists the pairs (the left eye's picture pixel, the right one 3 pixels on) and
# their light, and the game draws them, each pair moving a little on its own (g11_eyes_patch_sources.py).
# Exits / arrivals (world x, z): 0 at the near edge facing up (from File City South's tower door, and after a fight
# resets the room); 1 in the ring's near half facing up (where the Tamer stands when a floor's fight starts). The way
# out (the user, 2026-11-15: "an exit at south of the building ... visual"): tower_exit.py's stairway down off the
# ring's near edge between two lamp posts, a lit plate with arrows at its top; step-on 52 (back to File City South) on
# the plate's cells (past WALK_R, so they are opened for it), arrival 0 just above it.
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import numpy as np  # noqa: E402
import arena_stage as A  # noqa: E402
import dw1_map as M  # noqa: E402
import tower_exit as TX  # noqa: E402
import dw2_room as R  # noqa: E402

OUT = ROOT / "work/out/tower_arena"
LOOKS = {"BTOWER": "early", "BTOWERP": "late"}   # folder: arena_drafts.py stage (green, purple)
CAMERA = dict(pitch=36.0, dist=15000.0, proj=1360, width=5, height=4, look_z=300.0)
WALK_R = 2800.0                # the ring's floor ends at 3120: a body's width inside it
LIGHTS_FROM = 220              # a retail indoor screen with plain grey light (FACT11B)
MUSIC = 9                      # map head SET_BGM decides; this is the screen's own (Toy Town's)
PAD = (0.0, -2550.0)           # the old pad's centre (step-on 52 until 2026-11-15, nothing drawn there)
# 0: above the exit's plate, facing into the room; far enough up that a big partner spawned with him (Infermon's legs
# reach about 400 towards the camera) stays clear of the plate (z -2790) and the stairs (2026-11-15; was (0, -2150),
# then (0, -2550) for a few hours, where Infermon stood on the plate)
ARRIVALS = {0: (0, -2200, 2048), 1: (0, -900, 2048)}


def build(out, stage):
    import arena_drafts as AD
    setup = A.field_setup(CAMERA["pitch"], CAMERA["dist"], CAMERA["proj"], CAMERA["width"], CAMERA["height"],
                          CAMERA["look_z"])
    eyes = []
    rgb = AD.draft("A", stage, eyes, exit=TX.EXIT)
    q = (rgb.astype(np.uint32) * 31 + 127) // 255
    words = (q[..., 0] | q[..., 1] << 5 | q[..., 2] << 10).ravel()
    idx, pal, rep = R.quantise(words)
    screen = R.new_screen(setup, LIGHTS_FROM, out.name, MUSIC, [pal, pal, pal])
    screen["entry"]["name"] = ""
    coll = bytearray([0x80] * (M.GRID * M.GRID))
    walk, pad = 0, 0
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            x, _, z = M.cell_centre(tx, tz)
            i = tz * M.GRID + tx
            if abs(x) <= TX.PLATE_W and z <= TX.PLATE_Z0 and np.hypot(x, z) <= TX.RING_R:
                coll[i] = 52                # the exit's plate (tower_exit.py): back to File City South
                pad += 1
            elif np.hypot(x, z) <= WALK_R:
                coll[i] = 0
                walk += 1
    for k, (x, z, rot) in ARRIVALS.items():
        screen["entities"]["exits"][k].update(spawn_x=x, spawn_y=0, spawn_z=z, rotation=rot)
    w, h = setup["width"] * M.TILE, setup["height"] * M.TILE
    M.write_dir(out, screen, {}, (w, h, idx), bytes(coll))
    from PIL import Image
    Image.fromarray(rgb).save(out / "render.png")
    (out / "arena.json").write_text(json.dumps({
        "note": f"{out.name}: File City's tournament arena (STDDAT T_TOGI) as a field screen in the rift's look "
                f"(arena_drafts.py draft A, {stage}), made by work/tools/tower_arena.py", "camera": CAMERA, "walk_r": WALK_R, "pad": PAD,
        "arrivals": {str(k): v for k, v in ARRIVALS.items()}, "exit": {"variant": TX.EXIT, "plate_w": TX.PLATE_W,
        "plate_z0": TX.PLATE_Z0, "step_on": 52}, "quantise": rep}, indent=1) + "\n", encoding="utf-8")
    (out / "eyes.json").write_text(json.dumps({
        "note": "the crowd's eyes the game draws over this picture (g11_eyes_patch_sources.py): each pair's left eye "
                "(picture pixel; the right eye 3 pixels on) and the light (draft A: the rift's colour x 1.6, before the "
                "bloom)", "stage": stage, "light": eyes[0][2] if eyes else None,
        "pairs": [[x, y] for x, y, _ in eyes]}) + "\n", encoding="utf-8")
    print(f"{out.name} -> {out}: {walk} walkable cells, {pad} exit plate cells (52), picture {w} x {h}, {stage} look, "
          f"{len(eyes)} eye pairs (eyes.json)")


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    for name, stage in LOOKS.items():
        build(root / name, stage)
