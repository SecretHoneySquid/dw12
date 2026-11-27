# File City South's four crater looks (g9 variants FCSOUTH1-4 of screen 239, picked by tower wins): renders each
# stage's art over the base screen, fits it to one 256-colour picture with day / dusk / night palettes (fit.py),
# works out the crater's collision and writes the look's art folder, which the disc build reads
# (map_kitbash.py: a look recipe's "look": {"art": <folder>} over its base recipe's screen).
#   python -P -E work/tools/fcs_looks/make.py [1 2 3 4]      (default: all four; numpy, scipy, PIL)
#   ... make.py 0L 1L 2L 3L 4L: the library's copies of the looks (recipes fc_south_look<n>L.json, "library": true:
#   library.py draws it in; picked in the game only with Gabumon, the registry's "also": 217). Finished (1L-4L,
#   2026-11-15): look.json "open" (the lane up its steps, walkable over the base's trees), the door cells (54) on its
#   landing, and "cells" 55: the first-look band round its front (FCS01.dws section 55)
# For look n it reads work/maps/fc_south_look<n>.json (its "extends" base recipe and "look": {"art", "stage", "zoom"})
# and writes, in the art folder (work/out: game art, never in git):
#   screen.json / background.png / collision.png   a dw1_map folder of the look (for map_view.py / map_paint.py)
#   look.json      the base picture's hash (the build refuses art made from another base picture), the zoom, the
#                  crater's blocked cells, its press-X rim cells (value 90: FCS01.dws section 90) and the step-on
#                  ring just outside them (value 60: FCS01.dws section 60, the vision plays by itself)
#   day.png, dusk.png, night.png   the fitted picture in its three palettes; compare.png the crater close up, 2x,
#                  target | fitted, rows day / dusk / night; view.png the collision over the picture (map_view.py)
# Collision: the base screen's, plus: blocked where the crater / slabs are (a cell whose centre is inside the hole in
# the world, or whose ground point is seen on the hole or the slabs: the far rim stands higher than the ground the
# Tamer walks on), only on walkable cells (doors, arrivals, paths elsewhere stay as they are); rim cells (90) on the
# walkable cells near the blocked ones (stages.py: "around" N cells; look 1, no hole: N cells around the cells its
# cracks run through, and a disc around their centre); touch cells (60: step-on, the vision; X talks there too) on the
# cracks themselves and against the crater's edge.
# Zoom ("zoom": 0.75, "tiles": [5, 4]; the user's "camera a little higher", then "a bit higher"): the base screen is
# zoomed out first (zoom_screen: smaller picture, shorter projection distance, padded to whole tiles); the stages draw
# over that, so all the art and cells follow it.
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402
import common as C  # noqa: E402
import fit as F  # noqa: E402
import stages  # noqa: E402
import tower  # noqa: E402
import library  # noqa: E402

TOOLS = C.TOOLS
ROOT = C.ROOT
sys.path.insert(0, str(TOOLS))
import dw1_map as M  # noqa: E402
import map_kitbash as K  # noqa: E402

BLOCKED = 0x80
TOUCH = 1.5       # the step-on cells against a crater's edge: this many cells out (the first walkable band)


def zoom_screen(screen, bg, zoom, masks=(), tiles=None):
    """The screen seen from a little further back (the user: "the camera should be a little higher up so we can see
    more of the map at the same time ... just a little bit"): a pre-drawn picture can't change its camera angle, so
    the picture shrinks by `zoom` about its centre (where the camera's axis meets it: dw1_map.camera_matrix) and is
    cut or padded to whole 128-pixel tiles (`tiles`: (columns, rows); default as many as the picture fills; padding is
    filled with the picture's own trees and ground, outpaint.py: nothing walkable lies out there), and the projection
    distance shrinks with it (loadMapSetup: GsSetProjection), so the Tamer and the Digimon are drawn smaller in the
    same proportion and still stand on the same ground. Colours: each
    palette's picture resampled (cubic, a little blur first against aliasing), then per pixel the index, among the
    ones the picture used, nearest over day, dusk and night together (fit.py's weights); the palettes stay as they
    were. Collision, exits and NPCs are world positions and don't move. masks: (H, W) float arrays resampled alike.
    -> (screen, bg, masks, info)."""
    s = screen["setup"]
    W, H, px = bg
    h0 = s["projection"]
    h1 = round(h0 * zoom)
    z = h1 / h0
    tw, th = tiles or (int(W * z) // M.TILE, int(H * z) // M.TILE)
    W2, H2 = tw * M.TILE, th * M.TILE
    idx = np.frombuffer(bytes(px), np.uint8).reshape(H, W)
    v, u = np.mgrid[0:H2, 0:W2].astype(np.float64)
    at = [(v + 0.5 - H2 / 2) / z + H / 2 - 0.5, (u + 0.5 - W2 / 2) / z + W / 2 - 0.5]   # source pixel centres
    sig = 0.5 * np.sqrt(max(1 / z ** 2 - 1, 0))

    def resample(a, order=3):
        return ndi.map_coordinates(ndi.gaussian_filter(a, sig) if sig > 0 else a, at, order=order, mode="mirror")
    pals = F.palettes_rgb(screen["tfs"]["palettes"])                   # (times, 256, 3)
    X = np.clip(np.stack([resample(p[idx][..., c]) for p in pals for c in range(3)], -1), 0, 255)
    used = np.unique(idx)
    P = pals[:, used].transpose(1, 0, 2).reshape(len(used), -1)
    scale = F.SCALE[:P.shape[1]]
    lab, _ = F.nearest(X.reshape(-1, P.shape[1]) * scale, P * scale)
    new_px = used[lab].reshape(H2, W2)
    new_masks = [resample(m, 1) for m in masks]
    # the strips outside the old picture (padding): the picture's own trees and ground, quilted (outpaint.py)
    known = (at[0] >= -0.5) & (at[0] <= H - 0.5) & (at[1] >= -0.5) & (at[1] <= W - 0.5)
    if not known.all():
        import outpaint
        from map_kitbash import colour_class
        cls = [colour_class(tuple(int(v) for v in c)) for c in pals[0]]
        new_px, new_masks = outpaint.fill(new_px, known, pals[0], cls, new_masks)
    new_px = new_px.astype(np.uint8)
    out = json.loads(json.dumps(screen))
    out["setup"].update(projection=h1, width=tw, height=th, tiles=list(range(tw * th)))
    # the TFS's per-tile words and its first word follow the retail layout (setupMap skips both)
    out["tfs"]["word0"] = (th << 16) | tw
    out["tfs"]["tile_words"] = [(r << 23) | (c * 64) for r in range(th) for c in range(tw)]
    info = {"zoom": z, "projection": [h0, h1], "from": [W, H], "to": [W2, H2]}
    return out, (W2, H2, new_px.tobytes()), new_masks, info


def build_base(recipe_path, zoom=1.0, tiles=None):
    """The base recipe's screen, written to work/out/fcs_looks/base (the stages draw over it), zoomed out by `zoom`
    (zoom_screen). -> (screen, bg, coll, the unzoomed screen's hash: the build checks the look against that)."""
    recipe = json.loads((ROOT / recipe_path).read_text(encoding="utf-8"))
    screen, images, bg, coll = K.build(recipe)
    base_hash = K.look_base_hash(screen, bg)
    ground = None
    if K.LAST_GROUND:   # the meadow's own ground (the fills' pixels, nothing pasted over): ashfloor.py re-floors it
        w, h, g = K.LAST_GROUND
        ground = (np.frombuffer(bytes(g), np.uint8).reshape(h, w) > 0).astype(np.float64)
    info = {"zoom": 1.0, "from": list(bg[:2]), "to": list(bg[:2])}
    if zoom != 1.0:
        screen, bg, masks, info = zoom_screen(screen, bg, zoom, [ground] if ground is not None else [], tiles)
        ground = masks[0] if masks else None
    M.write_dir(C.FCS, screen, images, bg, coll)
    (C.FCS / "zoom.json").write_text(json.dumps(info) + "\n", encoding="utf-8")
    if ground is not None:
        Image.fromarray(((ground > 0.5) * 255).astype(np.uint8)).save(C.FCS / "ground_mask.png")
    return screen, bg, coll, base_hash


def crater_collision(st, setup, base_coll, W, H, rim_value=90, ring_value=60):
    """(blocked cells, rim cells, ring cells, collision) of a stage over the base collision (see the header)."""
    proj = M.camera(setup)
    hole = st["hole"]
    walk = np.array([v == 0 for v in base_coll]).reshape(M.GRID, M.GRID)
    crater = np.zeros((M.GRID, M.GRID), bool)
    centre = np.zeros((M.GRID, M.GRID, 2))
    for tz in range(M.GRID):
        for tx in range(M.GRID):
            x, _, z = M.cell_centre(tx, tz)
            centre[tz, tx] = x, z
            if not walk[tz, tx]:
                continue
            inside = bool(st["blocked"](x, z)) if st["blocked"] else False
            q = proj((x, 0, z))
            seen = bool(q and 0 <= q[0] < W and 0 <= q[1] < H and hole[int(q[1]), int(q[0])] > 0.5)
            crater[tz, tx] = inside or seen
    rim_spec = st["rim"]
    near = np.zeros(crater.shape, bool)
    if "around" in rim_spec:            # within N cells of the crater, or of the cells the cracks run through
        seed = crater.copy()
        seed.flat[rim_spec.get("cells", [])] = True
        if seed.any():
            near |= ndi.distance_transform_edt(~seed) <= rim_spec["around"]
    if "disc" in rim_spec:
        near |= np.hypot(centre[..., 0] - C.CX, centre[..., 1] - C.CZ) <= rim_spec["disc"]
    rim = walk & ~crater & near
    # the touch cells (step-on 60: the stage's vision plays by itself; X there talks as the rim does, tamer.c patch):
    # the cells the cracks run through and the walkable cells against the crater's edge (the user, 2026-10-19: "only
    # play if you actually touch the crack or the wall"); the rim (press X) is the band around them
    touch = np.zeros(crater.shape, bool)
    touch.flat[st.get("touch", [])] = True
    if crater.any():
        touch |= ndi.distance_transform_edt(~crater) <= TOUCH
    ring = walk & ~crater & touch
    rim = rim & ~ring
    blocked = [int(i) for i in np.flatnonzero(crater)]
    rim_cells = [int(i) for i in np.flatnonzero(rim)]
    ring_cells = [int(i) for i in np.flatnonzero(ring)]
    coll = bytearray(base_coll)
    for i in blocked:
        coll[i] = BLOCKED
    for i in rim_cells:
        coll[i] = rim_value
    for i in ring_cells:
        coll[i] = ring_value
    return blocked, rim_cells, ring_cells, bytes(coll)


def close_ups(T, got, box, path):
    x0, y0, x1, y1 = box
    rows = []
    for t in range(len(T)):
        a = np.clip(T[t][y0:y1, x0:x1], 0, 255).astype(np.uint8)
        b = got[t][y0:y1, x0:x1].astype(np.uint8)
        rows.append(np.concatenate([a, np.zeros((y1 - y0, 4, 3), np.uint8), b], 1))
        rows.append(np.zeros((4, rows[-1].shape[1], 3), np.uint8))
    im = Image.fromarray(np.concatenate(rows[:-1], 0))
    im.resize((im.width * 2, im.height * 2), Image.NEAREST).save(path)


def make(n, base_cache={}):   # noqa: B006 (the base is built once per run)
    recipe_path = f"work/maps/fc_south_look{n}.json"
    recipe = json.loads((ROOT / recipe_path).read_text(encoding="utf-8"))
    look = recipe["look"]
    out = ROOT / look["art"]
    key = (recipe["extends"], look.get("zoom", 1.0), tuple(look["tiles"]) if "tiles" in look else None)
    if key not in base_cache:
        base_cache[key] = build_base(*key)
    base_screen, base_bg, base_coll, base_hash = base_cache[key]
    W, H, _ = base_bg
    st = stages.STAGES[look.get("stage", n)]()
    # the Battle Tower in the top-right corner (tower.py): its lights green, purple with the purple rift (stage 4);
    # look 0 (stage 0): under construction, the building site's warm lamps
    stage = look.get("stage", n)
    st, tw = tower.add(st, "work" if stage == 0 else "purple" if stage == 4 else "green")
    # the library (library.py, the user's C+, 2026-11-14) in the library's own looks (recipes fc_south_look<n>L.json,
    # "library": true; picked only with Gabumon, the registry's "also": 217): built from look 1 on, its site in look 0
    lb = library.add(st, finished=stage > 0) if look.get("library") else None
    if lb:
        st, lb = lb
    pals = F.palettes_rgb(base_screen["tfs"]["palettes"])
    idx = st["idx"]
    T = F.targets(st["rgb"], st["emissive"], st["changed"], idx, pals, regrade=st.get("regrade"))
    see = (idx == 0) & (st["changed"] < 0.01) & (T.max((0, 3)) < 1)
    pic, words, rep, got = F.fit(T, idx, st["changed"], see, dither=8.0)
    blocked, rim, ring, coll = crater_collision(st, base_screen["setup"], base_coll, W, H)
    coll = bytearray(coll)
    tower_blocked = [i for i in tw["blocked"] if coll[i] in (0, 60, 90)]
    for i in tower_blocked:
        coll[i] = BLOCKED
    door = [i for i in tw["door"] if coll[i] == 0]
    for i in door:
        coll[i] = 53                    # FCS01.dws section 53: into the tower
    lib_blocked, lib_door = [], []
    if lb:
        for i in lb.get("open", []):    # the finished library's lane up the steps (the base meadow has trees there)
            coll[i] = 0
        lib_blocked = [i for i in lb["blocked"] if coll[i] in (0, 60, 90)]
        for i in lib_blocked:
            coll[i] = BLOCKED
        lib_door = [i for i in lb["door"] if coll[i] == 0]
        for i in lib_door:
            coll[i] = library.DOOR_VALUE    # FCS01.dws section 54: the library's door
    # the crater's bands keep clear of the tower's exit: coming out of the door must not start a vision
    ax, az, rot = tw["arrival"]
    acx, acz = M.cell_at(ax, az)
    clear = {tz * M.GRID + tx for tz in range(acz - 3, acz + 4) for tx in range(acx - 3, acx + 4)}
    clear |= {i + d for i in door for d in (-M.GRID - 1, -M.GRID, -M.GRID + 1, -1, 1, M.GRID - 1, M.GRID, M.GRID + 1)}
    if lb:                              # and of the library's door and its arrival
        lx, lz, _ = lb["arrival"]
        lcx, lcz = M.cell_at(lx, lz)
        clear |= {tz * M.GRID + tx for tz in range(lcz - 3, lcz + 4) for tx in range(lcx - 3, lcx + 4)}
        clear |= {i + d for i in lib_door for d in (-M.GRID - 1, -M.GRID, -M.GRID + 1, -1, 1, M.GRID - 1, M.GRID,
                                                    M.GRID + 1)}
    for i in clear:
        if coll[i] in (60, 90):
            coll[i] = 0
    rim = [i for i in rim if i not in clear]
    ring = [i for i in ring if i not in clear]
    band = []
    if lb and stage > 0:                # the first look at the finished library: a step-on band round its front,
        spots = [(ex["spawn_x"], ex["spawn_z"]) for ex in base_screen["entities"]["exits"]   # off every arrival
                 if (ex["spawn_x"], ex["spawn_z"]) != (0, 0)] + [tuple(tw["arrival"][:2]), tuple(lb["arrival"][:2])]
        band = library.first_look_band(coll, np.array(lb["door_world"], float), np.array(lb["door_n"]), spots)
        for i in band:
            coll[i] = library.FIRST_LOOK_VALUE   # FCS01.dws section 55
    coll = bytes(coll)
    blocked = sorted(set(blocked) | set(tower_blocked) | set(lib_blocked))
    screen = json.loads(json.dumps(base_screen))
    ax, az, rot = tw["arrival"]         # arrival 2: out of the tower, in front of its door
    screen["entities"]["exits"][2].update(spawn_x=ax, spawn_y=0, spawn_z=az, rotation=rot)
    arrivals = {"2": [ax, az, rot]}
    if lb:                              # arrival 4: out of the library (its back door, LIBRARY.dws 0x52)
        screen["entities"]["exits"][library.ARRIVAL_EXIT].update(spawn_x=lb["arrival"][0], spawn_y=0,
                                                                 spawn_z=lb["arrival"][1], rotation=lb["arrival"][2])
        arrivals[str(library.ARRIVAL_EXIT)] = list(lb["arrival"])
    screen["tfs"]["palettes"] = words
    M.write_dir(out, screen, {}, (W, H, pic.astype(np.uint8).tobytes()), coll)
    info = {"note": f"File City South look {n} (stage {look.get('stage', n)}): made by python -P -E "
                    f"work/tools/fcs_looks/make.py {n} from {recipe_path}",
            "base": base_hash, "zoom": look.get("zoom", 1.0), "rim_value": 90, "blocked": blocked, "rim": rim,
            "ring_value": 60, "ring": ring, "cells": {"53": door} | ({str(library.DOOR_VALUE): lib_door} if lb else {})
            | ({str(library.FIRST_LOOK_VALUE): band} if band else {}),
            "arrivals": arrivals}
    if lb and lb.get("open"):           # cells the look makes walkable over the base's blocked ones (apply_art)
        info["open"] = lb["open"]
    info["fit"] = rep
    (out / "look.json").write_text(json.dumps(info) + "\n", encoding="utf-8")
    for t, name in enumerate(["day", "dusk", "night"]):
        Image.fromarray(got[t].astype(np.uint8)).save(out / f"{name}.png")
    ys, xs = np.nonzero(st["changed"] > 0.05)
    box = (max(0, xs.min() - 30), max(0, ys.min() - 30), min(W, xs.max() + 30), min(H, ys.max() + 30))
    close_ups(T, got, box, out / "compare.png")
    import map_view as V
    V.render(screen, (W, H, pic.astype(np.uint8).tobytes()), coll, 1, grid=True).save(out / "view.png")
    for k, ex in enumerate(screen["entities"]["exits"]):
        if (ex["spawn_x"], ex["spawn_z"]) == (0, 0):   # unused
            continue
        c = M.cell_at(ex["spawn_x"], ex["spawn_z"])
        i = c[1] * M.GRID + c[0]
        print(f"  arrival {k} at ({ex['spawn_x']}, {ex['spawn_z']}): " + ("BLOCKED" if i in set(blocked) else "a rim cell"
              if i in set(rim) else "a TOUCH cell (the vision fires on arrival)" if i in set(ring) else "free"))
    # the base screen's NPCs (Jijimon after the final boss): not inside the crater
    for k, npc in enumerate(screen["entities"]["npcs"]):
        c = M.cell_at(npc["x"], npc["z"])
        i = c[1] * M.GRID + c[0]
        where = ("BLOCKED (inside the crater)" if i in set(blocked) else "a rim cell" if i in set(rim) else
                 "a ring cell" if i in set(ring) else "free")
        print(f"  NPC {k} (type {npc['type']}) at ({npc['x']}, {npc['z']}): {where}")
    print(f"look {n} -> {out}: {rep['used']} colours, mean error day / dusk / night "
          f"{' / '.join(f'{e:.2f}' for e in rep['err_mean'])} (new surfaces "
          f"{' / '.join(f'{e:.2f}' for e in rep['err_changed'])}), {rep['dithered']} pixels dithered; "
          f"{len(blocked)} cells blocked ({len(tower_blocked)} the tower's), {len(rim)} rim cells, {len(ring)} ring "
          f"cells, {len(door)} door cells" + (f"; the library: {len(lib_blocked)} cells blocked, {len(lib_door)} door "
                                               f"cells, arrival {lb['arrival']}" if lb else ""))


def main():
    looks = [a if a.endswith("L") else int(a) for a in sys.argv[1:]] or [0, 1, 2, 3, 4]   # "1L": look 1's library copy
    for n in looks:
        make(n)


if __name__ == "__main__":
    main()
