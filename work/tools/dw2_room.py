# DW2 city rooms (file 0x309 map records) and DW2's data-grid arena (model D77) as DW1 screens: the room's panorama, 24 x 24 walk grid, exits, arrivals and camera with their DW1 equivalents (a dw1_map camera setup giving the same picture, 100-unit collision cells); a check overlay; and dw1_map folders ready for a g9 registry.
#   python dw2_room.py info <map 1-40> [--x DIR]
#   python dw2_room.py check <map 1-40> <out.png> [--x DIR] [--scale 3]
#   python dw2_room.py export <map 1-40> <out dir> [--x DIR] [--file NAME] [--lights SCREEN] [--music N]
#          [--exit K=SCREEN:EXIT ...] [--cells VALUE:CX,CY[,W,H] ...] [--dusk F] [--night F]
#   python dw2_room.py arena <out dir> [--x DIR] [--file NAME] [--lights SCREEN] [--music N] [--exit 0=SCREEN:EXIT]
#          [--boss TYPE] [--boss-z Z] [--boss-stats HP,MP,OFF,DEF,SPD,BRN[,BITS] | max] [--boss-moves M,M,M,M]
#          [--boss-prios P,P,P,P] [--npc TYPE:X:Z[:SECTION] ...]
#          [--dist N] [--proj N] [--pitch DEG] [--tiles W,H]
#          [--floor W,D,CUT] [--streaks d77|ring|none] [--rim] [--abyss DEPTH,GAIN] [--dim F[,LIGHT]] [--preview out.png]
# export: the panorama in ONE 256-colour palette (weighted k-means over its 15-bit colours; DW1 has one CLUT per
# picture), written 3 times (day / dusk / night; the screen is indoor, so DW1 only loads the first; --dusk / --night
# darken the others), the DW2 camera as a DW1 setup (projection 720), lights copied from a retail indoor screen
# (default 208, ROOM13: white front, cyan top), collision from the walk grid (each DW2 cell = 3 x 3 DW1 cells), each
# distinct DW2 exit target as exit 110 + k (its target screen from --exit, else none), the DW2 arrivals as DW1 exit
# spawns (the one next to an exit on that exit; moved forward when the partner, 200 units behind, would stand in a
# wall), and --cells paints DW2 cells with a value (e.g. 81: press X). Needs numpy (run with -P -E).
# arena: D77 rendered through a DW1 camera (3x supersampled, nearest texels, then quantised like export), floor tiles
# of 1280 DW2 units = 200 DW1 units (ARENA_SCALE 6.4, cell edges on tile edges), the floor walkable, an exit strip
# in its near middle, an arrival above it, --boss TYPE as NPC slot 0 (talk section 5) facing the camera and --npc more
# standing NPCs with the same record (talk section 6, 7 ... unless given).
# A bigger arena (NOTES: the final arena at about twice the floor; drafts in work/out/final_area/redesign/arena):
# --floor W,D,CUT lays D77's floor tile (same quad, UVs, palette) W x D times, an octagon whose four corners step in
# CUT tiles (D77's own floor is 12, 14, 3); --tiles W,H the picture in 128-px tiles (default 5 x 4; the game holds 35
# cells, 31 drawn tiles in its 512 KB .TFS buffer, 11 x 8 at most for its scrolling); --proj the projection (default
# 720; with --dist a longer lens keeps far characters big); --pitch the camera's downward angle in degrees (default
# ARENA_VIEW's 42; steeper shows more of the floor around the characters); --boss-z the boss's z (default the far
# row - 700).
# --streaks: d77 the model's own streak panels (default), ring D77's panels (1000 x 400 units, the same UVs: each
# 400-unit level shows its quarter of the streak texture) on a ring 700 units out from the floor from 1200 above to
# 1600 below it (the near side only below: nothing hangs over the floor's near edge) plus a dimmer ring 2300 out,
# none: no streaks in the picture (game code draws them: g11_arena_patch_sources.py reads the folder's arena.json).
# --rim: the floor's outline lit (a line and a soft halo) and a light curtain hanging 700 units under it; --abyss
# DEPTH,GAIN: a faint copy of the grid (tiles twice the size) DEPTH units below. --dim F[,LIGHT]: a darker room: the
# floor tiles, the grid below and any streak panels at F of their light, the rim's halo and the light curtain at LIGHT
# (default (1 + F) / 2, so the edge stays lit), the rim's line as it is (the user, 2026-10-21: "a little bit darker":
# 0.75). --boss-stats: the boss's HP, MP,
# Offense, Defense, Speed, Brains and Bits (default BOSS_NPC's, after MGEN99's Machinedramon but weaker: 2500, 2500,
# 250, 200, 180, 200, 5000; max: the caps 9999, 9999, 999, 999, 999, 999 and 9999 Bits; HP and MP may go up to
# 32767, the record's int16: the battle code works with HP ratios, the HP number shows 5 digits with G11's
# g11_balance_patch_sources.py); --boss-moves: the record's four technique slots (animation ids, 46 = the type's
# first technique, 0x2E + i plays its i-th; 255 = empty; slot 3 doubles as the finisher when it holds one) and
# --boss-prios their weights for BTL_selectEnemyMove (an empty slot needs 0: its weight would otherwise make the boss
# idle in a charge-up); the rest of the record stays. arena.json (written with every arena):
# the floor, the camera, the boss and the streak rings, for the game code's table.
# Needs numpy and PIL (--preview, --rim).
# Layouts and camera after games/dw2 src/stag2000: Stg20_GetMapInfo (stag2000.c), Stg20_BuildMapGrid and Stg20_MapBgDraw
# (mapbg.c), Stg20_CameraUpdate (camera.c), Stg20_WalkerUpdate (walker.c), Stg20_GetActorCell (areaselect.c), and
# Gfx_ProjectModelVerts (main/model.c: the GTE result is in 640 x 480 units, halved for the 320 x 240 city screen).
#   DW2 camera: GsSetRefView2 vp (0, -0x5D00, -0x5A00) -> vr (0, 0, 0), no roll, GsSetProjection(0x5A0); the panorama's
#   column 320 / row 128 sits on the projection centre, so world (x, y, z) -> panorama (320 + 720 x'/z', 128 + 720 y'/z').
#   Cell (cx, cy) centre: x = (cx - 11) * 0x600, z = (11 - cy) * 0x600, floor y = 0; cy grows towards the camera.
# DW1 side: SCALE DW2 units per DW1 unit (5.12: one DW2 cell = 3 x 3 DW1 cells of 100; the mod's model conversion uses
# 5.11, dw1_anim.py) and OFFSET (DW2 cell edges on DW1 cell edges). The picture is 5 x 2 DW1 tiles (640 x 256), as
# DW1's own ROOM06 / GCAN02 / LEOM02. The output is game art: keep it in work/out (ignored by git).
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M1  # noqa: E402
from dw1_disc import iso_files  # noqa: E402
from tim import Tim  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
XDIR = ROOT / "work/extracted/dw2"
CELL = 0x600                          # walker.c: pos = (cell - 11) * 0x600
EYE = (0, -0x5D00, -0x5A00)           # camera.c Stg20_CameraUpdate (city modes, gameMode < 0x32F)
PROJ = 0x5A0                          # in 640 x 480 GTE units; 720 on the 320 x 240 screen
PANO_W, PANO_H = 640, 256             # mapbg.c: ten 64 x 256 strips from x = -320, y = -128 (screen centre = 0)
SCALE = 5.12
OFFSET = 50
DIRS = (0, 1024, 2048, 3072)          # walker.c Stg20_DirAngles (-1024 = 3072); 0 faces down the screen
PARTNER_BEHIND = 200                  # loadMapEntities: the partner starts 200 units behind the Tamer
ARENA_MODEL = 0xD77                   # stag3000 Stg30_FightBgModels: the city battles' green data grid
ARENA_SCALE = 6.4                     # 1280-unit floor tiles = 200 DW1 units (2 x 2 collision cells)
ARENA_TILE = 1280


def room(k, xdir=XDIR):
    """Map record k (1-40, = gameMode & 0xFF): bg file, walk[cy][cx] (open and reachable), starts [(cx, cy, dir)], exits
    [(cx, cy, mode, arg)], overlay part list id, flag table file."""
    d = (Path(xdir) / "309.bin").read_bytes()
    o = struct.unpack_from("<I", d, (k - 1) * 4)[0]
    _, bg, starts, exits, bits, snd, bgm, step, parts, flags = struct.unpack_from("<iiiiihhiii", d, o)
    walk = [[not (d[bits + cy * 3 + cx // 8] >> (cx % 8)) & 1 for cx in range(24)] for cy in range(24)]
    st = [struct.unpack_from("<BBH", d, starts + 4 * i) for i in range(8)]   # indexed by Sys_State.modeArg
    ex, p = [], exits
    while d[p]:
        ex.append(tuple(d[p:p + 4]))
        p += 4
    # rows outside the room are open too (rows 0-4 spell the map number): keep what the arrivals can reach
    reach, todo = set(), [(cx, cy) for cx, cy, _ in st if walk[cy][cx]]
    while todo:
        cx, cy = todo.pop()
        if (cx, cy) in reach:
            continue
        reach.add((cx, cy))
        todo += [(x, y) for x, y in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1))
                 if 0 <= x < 24 and 0 <= y < 24 and walk[y][x]]
    walk = [[(cx, cy) in reach for cx in range(24)] for cy in range(24)]
    return {"map": k, "bg_file": bg, "walk": walk, "starts": st, "exits": ex, "overlay_parts": parts,
            "flag_table": flags, "bgm": bgm}


def panorama_raw(bg_file, xdir=XDIR):
    """640 x 256 rows of PS1 colour words (bit 15 = STP): the ten 8-bit strips side by side, each with its own CLUT."""
    b = (Path(xdir) / f"{bg_file:03X}.bin").read_bytes()
    rows = [[0] * PANO_W for _ in range(PANO_H)]
    for i in range(10):
        off = struct.unpack_from("<I", b, 4 * i)[0]
        if not off:
            continue
        t, _ = Tim.parse(b, off)
        n = t.clut_rect[2]
        pal = struct.unpack_from(f"<{n}H", t.clut, 0)
        idx, w = t.indices(), t.width_px
        for y in range(min(t.height, PANO_H)):
            for x in range(w):
                rows[y][i * 64 + x] = pal[idx[y * w + x]]
    return rows


def panorama(bg_file, xdir=XDIR):
    """640 x 256 rows of (r, g, b)."""
    return [[M1.ps1_rgb(c) for c in row] for row in panorama_raw(bg_file, xdir)]


def _view():
    vy, vz = -EYE[1], -EYE[2]
    ln = math.hypot(vy, vz)
    return vy / ln, vz / ln            # sin, cos of the downward pitch (GsSetRefView2 'x' step; no yaw)


def project(x, y, z):
    """DW2 world -> panorama pixel (continuous: column/row edges at integers), or None behind the camera."""
    s, c = _view()
    yy, zz = y - EYE[1], z - EYE[2]
    yv, zv = c * yy - s * zz, s * yy + c * zz
    if zv <= 1:
        return None
    h = PROJ / 2
    return PANO_W / 2 + h * (x - EYE[0]) / zv, PANO_H / 2 + h * yv / zv


def cell_corners(cx, cy):
    x0, z0 = (cx - 11.5) * CELL, (11.5 - cy) * CELL
    return [(x0, 0, z0), (x0 + CELL, 0, z0), (x0 + CELL, 0, z0 - CELL), (x0, 0, z0 - CELL)]


def to_dw1(x, y, z):
    return x / SCALE + OFFSET, y / SCALE, z / SCALE + OFFSET


def dw1_setup():
    """A dw1_map 'setup' whose camera draws the same picture (view values stored halved, as loadMapSetup doubles them)."""
    vp = to_dw1(*EYE)
    vr = to_dw1(0, 0, 0)
    vals = [round(v) for v in vp + vr]
    if any(v % 2 for v in vals):
        raise ValueError(f"view {vals} has odd values; pick SCALE / OFFSET that keep them even")
    return {"view": dict(zip(M1.SETUP_WORDS, [v // 2 for v in vals])), "projection": PROJ // 2,
            "width": PANO_W // M1.TILE, "height": PANO_H // M1.TILE}


def dw2_cell_dw1_cells(cx, cy):
    """The 3 x 3 DW1 collision indices (tx + tz * 100) of DW2 cell (cx, cy)."""
    x0, _, z0 = to_dw1((cx - 11.5) * CELL, 0, (11.5 - cy) * CELL)   # left / far corner
    out = []
    for i in range(3):
        for j in range(3):
            c = M1.cell_at(x0 + 50 + 100 * i, z0 - 50 - 100 * j)
            out.append(c[0] + c[1] * M1.GRID)
    return out


def dw1_collision(r):
    """100 x 100 DW1 collision bytes: 0x80 blocked, 0 for each walkable DW2 cell's 3 x 3 DW1 cells, 110 + n for exit n
    (one per distinct (mode, arg) target), and the arrivals [(x, z, rotation)] per start record."""
    coll = bytearray([0x80] * (M1.GRID * M1.GRID))
    targets = []
    for cx, cy, mode, arg in r["exits"]:
        if (mode, arg) not in targets:
            targets.append((mode, arg))
    exit_of = {(cx, cy): 110 + targets.index((mode, arg)) for cx, cy, mode, arg in r["exits"]}
    for cy in range(24):
        for cx in range(24):
            if not r["walk"][cy][cx]:
                continue
            for i in dw2_cell_dw1_cells(cx, cy):
                coll[i] = exit_of.get((cx, cy), 0)
    arrivals = []
    for cx, cy, d in r["starts"]:
        x, _, z = to_dw1((cx - 11) * CELL, 0, (11 - cy) * CELL)
        arrivals.append((round(x), round(z), DIRS[d % 4]))
    return bytes(coll), targets, arrivals


def check(r, out, scale=3):
    from PIL import Image, ImageDraw
    rows = panorama(r["bg_file"])
    img = Image.new("RGB", (PANO_W, PANO_H))
    img.putdata([p for row in rows for p in row])
    img = img.resize((PANO_W * scale, PANO_H * scale), Image.NEAREST).convert("RGBA")
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(over)
    S = lambda p: (p[0] * scale, p[1] * scale)  # noqa: E731
    cam1 = M1.camera(dw1_setup())
    coll, targets, arrivals = dw1_collision(r)
    worst = 0.0
    exits = {(e[0], e[1]) for e in r["exits"]}
    for cy in range(24):
        for cx in range(24):
            if not r["walk"][cy][cx]:
                continue
            pts = [project(*p) for p in cell_corners(cx, cy)]
            if None in pts:
                continue
            for p, q in zip(pts, (cam1(to_dw1(*c)) for c in cell_corners(cx, cy))):
                worst = max(worst, abs(p[0] - q[0]), abs(p[1] - q[1]))
            fill = (255, 60, 60, 80) if (cx, cy) in exits else (0, 255, 80, 45)
            dr.polygon([S(p) for p in pts], fill=fill)
    # DW1 100-unit collision cells through the DW1 camera (thin), DW2 cells through the DW2 camera (yellow)
    for t in range(M1.GRID):
        for u in range(M1.GRID):
            v = coll[t + u * M1.GRID]
            if v == 0x80:
                continue
            q = [cam1(c) for c in M1.cell_corners(t, u)]
            if None not in q:
                dr.polygon([S(p) for p in q], outline=(0, 230, 255, 120))
    for cy in range(24):
        for cx in range(24):
            if r["walk"][cy][cx]:
                pts = [project(*p) for p in cell_corners(cx, cy)]
                if None not in pts:
                    dr.polygon([S(p) for p in pts], outline=(255, 255, 0, 255))
    for i, (cx, cy, d) in enumerate(r["starts"]):
        p = project((cx - 11) * CELL, 0, (11 - cy) * CELL)
        if p:
            x, y = S(p)
            dr.ellipse([x - 5, y - 5, x + 5, y + 5], outline=(255, 255, 255, 255), fill=(40, 90, 255, 200))
    img = Image.alpha_composite(img, over).convert("RGB")
    img.save(out)
    return worst, targets, arrivals


# ---------- dw1_map folders ----------

def quantise(words, k=256, seed=0):
    """One palette for a picture of PS1 colour words: (indices bytes, palette words, report). Weighted k-means over the
    distinct 15-bit colours (weight count ** 0.6, so small bright details keep a say), in RGB with weights 2 / 4 / 3,
    centres rounded to 15 bits; each colour then takes the nearest palette entry. Black and transparent (0x0000) become
    0x8000 (black that draws: a 0x0000 texel is see-through on the PS1)."""
    import numpy as np
    w = np.asarray(words, np.uint32) & 0x7FFF
    uniq, inv, counts = np.unique(w, return_inverse=True, return_counts=True)
    rgb = np.stack([uniq & 31, (uniq >> 5) & 31, (uniq >> 10) & 31], 1).astype(np.float64)
    wt = np.array([2.0, 4.0, 3.0])
    if len(uniq) <= k:
        cent5 = rgb.copy()
    else:
        rng = np.random.default_rng(seed)
        weight = counts.astype(np.float64) ** 0.6
        cent = [rgb[np.argmax(weight)]]
        d2 = (((rgb - cent[0]) ** 2) * wt).sum(1)
        while len(cent) < k:   # k-means++ seeding, weighted
            p = d2 * weight
            c = rgb[rng.choice(len(rgb), p=p / p.sum())] if p.sum() > 0 else rgb[rng.integers(len(rgb))]
            cent.append(c)
            d2 = np.minimum(d2, (((rgb - c) ** 2) * wt).sum(1))
        cent = np.array(cent)
        for _ in range(40):
            dist = (((rgb[:, None, :] - cent[None, :, :]) ** 2) * wt).sum(2)
            lab = dist.argmin(1)
            new = cent.copy()
            for j in range(k):
                m = lab == j
                if m.any():
                    new[j] = (rgb[m] * weight[m, None]).sum(0) / weight[m].sum()
            if np.allclose(new, cent, atol=1e-3):
                break
            cent = new
        cent5 = np.unique(np.clip(np.rint(cent), 0, 31), axis=0)
    dist = (((rgb[:, None, :] - cent5[None, :, :]) ** 2) * wt).sum(2)
    lab = dist.argmin(1)
    err = np.sqrt(((rgb - cent5[lab]) ** 2).sum(1)) * 255 / 31   # RGB distance in 8-bit steps
    pal = [int(r) | int(g) << 5 | int(b) << 10 for r, g, b in cent5]
    pal = [c if c else 0x8000 for c in pal] + [0x8000] * (256 - len(pal))
    idx = lab[inv].astype(np.uint8).tobytes()
    report = {"colours": int(len(uniq)), "palette": int(len(cent5)),
              "mean_error": round(float((err * counts).sum() / counts.sum()), 2), "max_error": round(float(err.max()), 1),
              "pixels_over_16": int(counts[err > 16].sum())}
    return idx, pal, report


def darker(pal, f):
    """A palette scaled by f (0..1) per channel; the STP bit and black that draws are kept."""
    out = []
    for c in pal:
        r, g, b = (round((c >> s & 31) * f) for s in (0, 5, 10))
        v = r | g << 5 | b << 10
        out.append(v if v else 0x8000)
    return out


def retail_setup(screen):
    """The setup section of retail screen `screen` (for its lights)."""
    files = iso_files(str(M1.DISC), by_path=True)
    e = M1.map_entries()[screen]
    mp = M1.read_file(str(M1.DISC), files, f"MAP/MAP{screen // 15 + 1}/{e['name']}.MAP")
    return M1.parse_setup(mp, struct.unpack_from("<I", mp, 0)[0])[0]


def blank_exit():
    return {"spawn_x": 0, "spawn_y": 0, "spawn_z": 0, "rotation": 0, "target_screen": -1, "target_exit": -1}


def new_screen(setup, lights_from, file_name, music, palettes):
    """A screen.json dict for a new indoor screen with no overlay images: setup + lights of a retail screen."""
    lit = retail_setup(lights_from)
    w, h = setup["width"], setup["height"]
    s = {"view": setup["view"], "lights": lit["lights"], "ambient": [0, 0, 0], "projection": setup["projection"],
         "regions_a": [-1] * 4, "regions_b": [-1] * 4, "width": w, "height": h, "tiles": list(range(w * h))}
    return {"entry": {"name": file_name, "music": music, "indoor": True, "npcs": True, "flags_other": 0, "doors": 0,
                      "toilet": 0, "loading_name": 0},
            "setup": s, "images": [], "images8": 0,
            "entities": {"exits": [blank_exit() for _ in range(10)], "npc_count": 0, "npcs": []},
            "tfs": {"word0": h << 16 | w, "palettes": palettes,
                    "tile_words": [(i % w) * 64 + ((i // w) << 23) for i in range(w * h)]}}


def place_arrival(coll, x, z, rot):
    """(x, z) moved forward in 100-unit steps (up to 400) until the partner's start, 200 units behind, is walkable."""
    a = rot / 4096 * 2 * math.pi
    fx, fz = -math.sin(a), -math.cos(a)            # rotation 0 faces -z (down the screen), 1024 faces -x
    for step in range(5):
        px, pz = x + fx * 100 * step, z + fz * 100 * step
        c = M1.cell_at(px - fx * PARTNER_BEHIND, pz - fz * PARTNER_BEHIND)
        if c and coll[c[0] + c[1] * M1.GRID] < 0x80:
            return round(px), round(pz)
    return round(x), round(z)


def parse_exits(a):
    """--exit K=SCREEN:EXIT options -> {K: (screen, exit)}."""
    out = {}
    for i, v in enumerate(a):
        if v == "--exit":
            k, to = a[i + 1].split("=")
            s, e = to.split(":")
            out[int(k)] = (int(s), int(e))
    return out


def opt(a, name, default, conv=str):
    return conv(a[a.index(name) + 1]) if name in a else default


def export(k, out, a, xdir=XDIR):
    """A dw1_map folder for DW2 city map k: see the header."""
    r = room(k, xdir)
    words = [c for row in panorama_raw(r["bg_file"], xdir) for c in row]
    idx, pal, rep = quantise(words)
    pals = [pal, darker(pal, opt(a, "--dusk", 1.0, float)), darker(pal, opt(a, "--night", 1.0, float))]
    screen = new_screen(dw1_setup(), opt(a, "--lights", 208, int), opt(a, "--file", f"DW2M{k:02d}"),
                        opt(a, "--music", 8, int), pals)
    coll, targets, _ = dw1_collision(r)
    coll = bytearray(coll)
    for i, v in enumerate(a):                     # --cells VALUE:CX,CY[,W,H] (DW2 cells)
        if v == "--cells":
            val, rect = a[i + 1].split(":")
            q = [int(x) for x in rect.split(",")] + [1, 1]
            for cy in range(q[1], q[1] + q[3]):
                for cx in range(q[0], q[0] + q[2]):
                    for j in dw2_cell_dw1_cells(cx, cy):
                        coll[j] = int(val)
    exits = screen["entities"]["exits"]
    links = parse_exits(a)
    used, notes = set(), []
    for n, (mode, arg) in enumerate(targets):     # exit n: its cells, the arrival next to it, its target
        cells = [(cx, cy) for cx, cy, m, g in r["exits"] if (m, g) == (mode, arg)]
        near = [(abs(cx - ex) + abs(cy - ey), i) for i, (cx, cy, d) in enumerate(r["starts"]) if r["walk"][cy][cx]
                for ex, ey in cells]
        exits[n].update(target_screen=links.get(n, (-1, -1))[0], target_exit=links.get(n, (-1, -1))[1])
        if near:
            i = min(near)[1]
            cx, cy, d = r["starts"][i]
            used.add((cx, cy, d))
            x, _, z = to_dw1((cx - 11) * CELL, 0, (11 - cy) * CELL)
            x, z = place_arrival(coll, x, z, DIRS[d % 4])
            exits[n].update(spawn_x=x, spawn_y=0, spawn_z=z, rotation=DIRS[d % 4])
        notes.append(f"exit {n} (collision {110 + n}): DW2 cells {cells} (mode {0x300 + mode:#x} arg {arg}) -> "
                     f"{exits[n]['target_screen']}:{exits[n]['target_exit']}, arrival "
                     f"({exits[n]['spawn_x']}, {exits[n]['spawn_z']}) rotation {exits[n]['rotation']}")
    n = len(targets)
    for cx, cy, d in r["starts"]:                 # the other arrivals: spawn-only exits
        if (cx, cy, d) in used or not r["walk"][cy][cx] or n >= 10:
            continue
        used.add((cx, cy, d))
        x, _, z = to_dw1((cx - 11) * CELL, 0, (11 - cy) * CELL)
        x, z = place_arrival(coll, x, z, DIRS[d % 4])
        exits[n].update(spawn_x=x, spawn_y=0, spawn_z=z, rotation=DIRS[d % 4],
                        target_screen=links.get(n, (-1, -1))[0], target_exit=links.get(n, (-1, -1))[1])
        notes.append(f"exit {n}: arrival only, DW2 start ({cx}, {cy}, dir {d}) -> ({x}, {z}) rotation {DIRS[d % 4]}")
        n += 1
    M1.write_dir(out, screen, {}, (PANO_W, PANO_H, idx), bytes(coll))
    return screen, rep, notes


# ---------- the data-grid arena (D77) through a DW1 camera ----------

ARENA_VIEW = {"pitch": 42.0, "dist": 4200, "proj": 720, "width": 5, "height": 4}
BOSS_NPC = {  # after the retail final boss (MGEN99 Machinedramon: stands, charges), weaker stats; talk section 5
    "follow_mode": 1, "y": 0, "rot_x": 0, "rot_y": 0, "rot_z": 0, "tracking_range": 0, "unk2": 0, "script": 5,
    "hp": 2500, "mp": 2500, "current_hp": 2500, "current_mp": 2500, "offense": 250, "defense": 200, "speed": 180,
    "brain": 200, "bits": 5000, "charge_mode": 1, "unk1": 1, "move0": 46, "move1": 47, "move2": 48, "move3": 49,
    "prio0": 30, "prio1": 30, "prio2": 20, "prio3": 20, "flee_x": 0, "flee_y": 0, "flee_z": 0,
    "ai_sections": [0, -1, -1, -1, -1, -1, -1, -1]}


BOSS_MAX = (9999, 9999, 999, 999, 999, 999, 9999)   # --boss-stats max: HP, MP, Off, Def, Spd, Brn at the caps, Bits
ARENA_RING = {"inner": (700, -1200, 1600, 1.0), "outer": (2300, -2000, 2400, 0.45)}   # offset, y top, y bottom, light
ARENA_RIM = {"colour": (40, 230, 90), "drop": 700, "light": 0.55, "line": (70, 255, 120)}


def arena_setup(v=ARENA_VIEW, half=ARENA_TILE * 7 / ARENA_SCALE):
    """A DW1 setup looking down at the arena (pitch degrees, eye distance, projection), picture centred on the floor
    (half: the floor's half depth in z; D77's runs 7 tiles each way)."""
    a = math.radians(v["pitch"])
    ey, ez = -v["dist"] * math.sin(a), -v["dist"] * math.cos(a)

    def setup(zc):   # eye above and before the look-at point (0, 0, zc); view values even (stored halved)
        vals = [0, round(ey / 2) * 2, round((ez + zc) / 2) * 2, 0, 0, round(zc / 2) * 2]
        return {"view": dict(zip(M1.SETUP_WORDS, [x // 2 for x in vals])), "projection": v["proj"],
                "width": v["width"], "height": v["height"]}
    zc, mid = 0.0, v["height"] * M1.TILE / 2
    for _ in range(30):   # centre the floor's far and near edges on the picture's middle row
        cam = M1.camera(setup(zc))
        far, near = cam((0, 0, half))[1], cam((0, 0, -half))[1]
        zc -= ((far + near) / 2 - mid) * 6   # floor too low in the picture: look nearer (smaller z)
    return setup(zc)


def arena_cells(w, d, cut):
    """Floor tiles (ix, iz) of 200 units (x from ix * 200): w x d, rows nearer an end losing cut - k tiles a side."""
    out = set()
    for iz in range(-d // 2, d // 2):
        k = min(iz + d // 2, d // 2 - 1 - iz)
        half = w // 2 - max(0, cut - k)
        for ix in range(-half, half):
            out.add((ix, iz))
    return out


def arena_outline(w, d, cut, t=ARENA_TILE / ARENA_SCALE):
    """The floor octagon's corners (x, z), counter-clockwise from above, starting at the near end's right corner."""
    hx, hz, c = w / 2 * t, d / 2 * t, cut * t
    return [(hx - c, -hz), (hx, -hz + c), (hx, hz - c), (hx - c, hz), (-hx + c, hz), (-hx, hz - c), (-hx, -hz + c),
            (-hx + c, -hz)]


def offset_poly(poly, offs):
    """Each edge i of a counter-clockwise polygon moved out by offs[i]; corners where neighbouring edges meet."""
    import numpy as np
    n, lines, out = len(poly), [], []
    for i in range(n):
        a, b = np.array(poly[i], float), np.array(poly[(i + 1) % n], float)
        d = (b - a) / np.linalg.norm(b - a)
        lines.append((a + np.array([d[1], -d[0]]) * offs[i], d))
    for i in range(n):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        t = np.linalg.solve(np.array([d1, -d2]).T, p2 - p1)
        out.append((float(p1[0] + d1[0] * t[0]), float(p1[1] + d1[1] * t[0])))
    return out


def arena_model(xdir=XDIR):
    """D77: (model, its bone-0 vertices in DW1 units, texture indices, {clut: (palette rgb, opaque mask)})."""
    import numpy as np
    import dw2_model as D
    m = D.Model((Path(xdir) / f"{ARENA_MODEL:03X}.bin").read_bytes())
    V = np.array(m.bones[0]["verts"], float) / ARENA_SCALE
    tex = np.frombuffer(bytes(m.tim.indices()), np.uint8).reshape(m.tim.height, m.tim.width_px)
    pals = {}
    for p in m.bones[0]["quads"] + m.bones[0]["tris"]:
        if p["clut"] not in pals:
            pal = m.palette(p["clut"])
            pals[p["clut"]] = (np.array(pal, float), np.array([c != (0, 0, 0) for c in pal]))
    return m, V, tex, pals


def arena_prims(floor=None, streaks="d77", rim=False, abyss=None, xdir=XDIR, dim=(1.0, 1.0)):
    """The arena as quads [(kind, 4 x 3 vertices, 4 UVs or None, clut or None, light, colour or None)]: D77's own
    floor or its floor tile laid on `floor` (w, d, cut); its streak panels as they are (d77), on rings (ring) or none;
    with rim, light curtains under the outline; with abyss (depth, light), a faint grid below. dim: (the textured
    quads' light, the curtains' light) factors."""
    import numpy as np
    m, V, _, _ = arena_model(xdir)
    quads = m.bones[0]["quads"]
    is_floor = [bool((V[p["v"]][:, 1] == 0).all()) for p in quads]
    out = []
    t = ARENA_TILE / ARENA_SCALE
    fq = next(p for p, f in zip(quads, is_floor) if f)
    P0 = V[fq["v"]]
    corners = [(int(round((x - P0[:, 0].min()) / t)), int(round((z - P0[:, 2].min()) / t))) for x, _, z in P0]
    if floor is None:
        out += [("floor", V[p["v"]], p["uv"], p["clut"], dim[0], None) for p, f in zip(quads, is_floor) if f]
    else:
        for ix, iz in sorted(arena_cells(*floor)):
            P = np.array([[(ix + dx) * t, 0.0, (iz + dz) * t] for dx, dz in corners])
            out.append(("floor", P, fq["uv"], fq["clut"], dim[0], None))
    if streaks == "d77":
        out += [("wall", V[p["v"]], p["uv"], p["clut"], dim[0], None) for p, f in zip(quads, is_floor) if not f]
    elif streaks == "ring":
        wq = next(p for p, f in zip(quads, is_floor) if not f)
        bands = [(0, 31), (31, 64), (64, 95), (95, 127)]          # each 400-unit level shows a quarter of the texture
        line = arena_outline(*(floor or (12, 14, 3)))
        for name, panel in (("inner", 1000.0), ("outer", 1300.0)):
            off, y0, y1, light = ARENA_RING[name]
            ring = offset_poly(line, [off] * 8)
            for i in range(8):
                a, b = np.array(ring[i]), np.array(ring[(i + 1) % 8])
                k = max(1, int(round(np.linalg.norm(b - a) / panel)))
                for j in range(k):
                    p, q = a + (b - a) * j / k, a + (b - a) * (j + 1) / k
                    for y in range(int(y0), int(y1), 400):
                        if i in (7, 0, 6) and y < 0:               # the near side: only below the floor
                            continue
                        vt, vb = bands[int(round((y + 800) / 400)) % 4]
                        P = np.array([[q[0], y + 400, q[1]], [p[0], y + 400, p[1]], [q[0], y, q[1]], [p[0], y, p[1]]])
                        out.append(("wall", P, [(127, vb), (0, vb), (127, vt), (0, vt)], wq["clut"], light * dim[0],
                                    None))
    if abyss:
        depth, light = abyss
        w, d, _ = floor or (12, 14, 3)
        for ix in range(-int(w * 0.8), int(w * 0.8)):
            for iz in range(-int(d * 0.8), int(d * 0.8)):
                P = np.array([[(ix + dx) * t * 2, depth, (iz + dz) * t * 2] for dx, dz in corners])
                out.append(("abyss", P, fq["uv"], fq["clut"], light * dim[0], None))
    if rim:
        line = arena_outline(*(floor or (12, 14, 3)))
        for i in range(8):
            a, b = line[i], line[(i + 1) % 8]
            n = max(1, int(round(math.dist(a, b) / 200)))
            for j in range(n):
                p = (a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n)
                q = (a[0] + (b[0] - a[0]) * (j + 1) / n, a[1] + (b[1] - a[1]) * (j + 1) / n)
                P = np.array([[p[0], 0.0, p[1]], [q[0], 0.0, q[1]], [p[0], ARENA_RIM["drop"], p[1]],
                              [q[0], ARENA_RIM["drop"], q[1]]])
                out.append(("curtain", P, None, None, ARENA_RIM["light"] * dim[1], ARENA_RIM["colour"]))
    return out


def arena_render(setup, xdir=XDIR, ss=3, prims=None):
    """D77 (or arena_prims' quads) drawn through the DW1 camera: (rgb uint8 array H x W x 3 at 1x, floor cells set).
    Textured quads: nearest texels, black texels see-through, z-buffered; curtains: added light fading downwards,
    hidden behind what is nearer, hiding nothing. 3x supersampled."""
    import numpy as np
    _, _, tex, pals = arena_model(xdir)
    if prims is None:
        prims = arena_prims(xdir=xdir)
    rot, tr, h, w2, h2 = M1.camera_matrix(setup)
    rot, tr = np.array(rot), np.array(tr)
    W, H = setup["width"] * M1.TILE * ss, setup["height"] * M1.TILE * ss
    img = np.zeros((H, W, 3), np.float64)
    add = np.zeros((H, W, 3), np.float64)
    zb = np.full((H, W), np.inf)
    floor = set()
    for kind, P, uvs, clut, light, colour in sorted(prims, key=lambda p: p[0] == "curtain"):
        if kind == "floor":   # a floor tile: its 2 x 2 collision cells
            x0, z0 = P[:, 0].min(), P[:, 2].min()
            for dx in (50, 150):
                for dz in (50, 150):
                    floor.add(M1.cell_at(x0 + dx, z0 + dz))
        for o in [(0, 1, 2), (1, 3, 2)]:
            q = P[list(o)] @ rot.T + tr
            if (q[:, 2] <= 1).any():
                continue
            xs, ys, zs = (w2 + h * q[:, 0] / q[:, 2]) * ss, (h2 + h * q[:, 1] / q[:, 2]) * ss, q[:, 2]
            x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 1, W)
            y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 1, H)
            if x0 >= x1 or y0 >= y1:
                continue
            det = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
            if abs(det) < 1e-9:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            l1 = ((gx - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (gy - ys[0])) / det
            l2 = ((xs[1] - xs[0]) * (gy - ys[0]) - (gx - xs[0]) * (ys[1] - ys[0])) / det
            l0 = 1 - l1 - l2
            inside = (l0 >= 0) & (l1 >= 0) & (l2 >= 0)
            if not inside.any():
                continue
            iz = l0 / zs[0] + l1 / zs[1] + l2 / zs[2]
            yy, xx = gy[inside].astype(int), gx[inside].astype(int)
            zz = (1 / iz)[inside]
            if kind == "curtain":   # vertices 0, 1 at the floor (full light), 2, 3 at the bottom (none)
                s = np.array([1.0 if i < 2 else 0.0 for i in o])
                sv = ((l0 * s[0] / zs[0] + l1 * s[1] / zs[1] + l2 * s[2] / zs[2]) / iz)[inside]
                keep = zz < zb[yy, xx]
                add[yy[keep], xx[keep]] += np.array(colour, float) * light * (sv[keep, None] ** 1.6)
                continue
            uv = np.array([uvs[i] for i in o], float)
            u = (l0 * uv[0, 0] / zs[0] + l1 * uv[1, 0] / zs[1] + l2 * uv[2, 0] / zs[2]) / iz
            v = (l0 * uv[0, 1] / zs[0] + l1 * uv[1, 1] / zs[1] + l2 * uv[2, 1] / zs[2]) / iz
            pa, op = pals[clut]
            ci = tex[np.clip(v[inside].astype(int), 0, tex.shape[0] - 1), np.clip(u[inside].astype(int), 0, tex.shape[1] - 1)]
            keep = op[ci] & (zz < zb[yy, xx])
            zb[yy[keep], xx[keep]] = zz[keep]
            img[yy[keep], xx[keep]] = pa[ci][keep] * light
    img = (img + add).reshape(H // ss, ss, W // ss, ss, 3).mean((1, 3))
    return np.clip(np.rint(img), 0, 255).astype(np.uint8), {c for c in floor if c}


def rim_light(setup, rgb, floor, halo=1.0):
    """The floor's outline lit: a 1-pixel line along it and a soft halo (added light; halo: its factor)."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    H, W = rgb.shape[:2]
    cam, line, ss = M1.camera(setup), arena_outline(*floor), 4
    im = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(im)
    for i in range(8):
        a, b = line[i], line[(i + 1) % 8]
        pts = [cam((a[0] + (b[0] - a[0]) * j / 24, 0, a[1] + (b[1] - a[1]) * j / 24)) for j in range(25)]
        d.line([(x * ss, y * ss) for x, y in pts], fill=255, width=int(1.2 * ss))
    small = im.resize((W, H), Image.BOX)
    ln = np.array(small, float) / 255
    gl = np.clip(np.array(small.filter(ImageFilter.GaussianBlur(6.0)), float) / 255 * 3.0, 0, 1)
    out = rgb.astype(float) + np.array(ARENA_RIM["line"], float) * (ln[..., None] * 0.9 + gl[..., None] * 0.275 * halo)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def arena(out, a, xdir=XDIR):
    """A dw1_map folder for the data-grid arena: see the header. --dist N: the camera's eye distance (default
    ARENA_VIEW's 4200; 5000 pulls the view back so the 1.5x final boss has head room, NOTES 30.33)."""
    import json
    import numpy as np
    floor = tuple(int(x) for x in opt(a, "--floor", "").split(",")) if "--floor" in a else None
    tiles = [int(x) for x in opt(a, "--tiles", "").split(",")] if "--tiles" in a else [ARENA_VIEW["width"], ARENA_VIEW["height"]]
    view = dict(ARENA_VIEW, dist=opt(a, "--dist", ARENA_VIEW["dist"], int), proj=opt(a, "--proj", ARENA_VIEW["proj"], int),
                pitch=opt(a, "--pitch", ARENA_VIEW["pitch"], float),
                width=tiles[0], height=tiles[1])
    if tiles[0] * tiles[1] > 35 or tiles[0] > 11 or tiles[1] > 8 or tiles[0] * tiles[1] > 31:
        sys.exit(f"--tiles {tiles}: the game holds 35 cells (31 drawn: its 512 KB .TFS buffer), 11 wide and 8 tall "
                 "at most (map.c handleTileUpdate)")
    half = floor[1] / 2 * ARENA_TILE / ARENA_SCALE if floor else ARENA_TILE * 7 / ARENA_SCALE
    setup = arena_setup(view, half)
    streaks = opt(a, "--streaks", "d77")
    if streaks not in ("d77", "ring", "none"):
        sys.exit("--streaks d77 | ring | none")
    abyss = tuple(float(x) for x in opt(a, "--abyss", "").split(",")) if "--abyss" in a else None
    dim = [float(x) for x in opt(a, "--dim", "1").split(",")]
    dim = (dim[0], dim[1] if len(dim) > 1 else (1 + dim[0]) / 2)
    plain = floor is None and streaks == "d77" and "--rim" not in a and abyss is None and "--dim" not in a
    rgb, floor_cells = arena_render(setup, xdir, prims=None if plain else
                                    arena_prims(floor, streaks, "--rim" in a, abyss, xdir, dim))
    if "--rim" in a:
        rgb = rim_light(setup, rgb, floor or (12, 14, 3), dim[1])
    q = (rgb.astype(np.uint32) * 31 + 127) // 255
    words = (q[..., 0] | q[..., 1] << 5 | q[..., 2] << 10).ravel()
    idx, pal, rep = quantise(words)
    screen = new_screen(setup, opt(a, "--lights", 166, int), opt(a, "--file", "DW2ARENA"), opt(a, "--music", 17, int),
                        [pal, pal, pal])
    coll = bytearray([0x80] * (M1.GRID * M1.GRID))
    for tx, tz in floor_cells:
        coll[tx + tz * M1.GRID] = 0
    near = min(M1.cell_centre(tx, tz)[2] for tx, tz in floor_cells)       # the nearest floor row (smallest z)
    strip = [(tx, tz) for tx, tz in floor_cells if M1.cell_centre(tx, tz)[2] < near + 200 and abs(M1.cell_centre(tx, tz)[0]) < 200]
    for tx, tz in strip:                                              # exit 0: the near middle, 2 tiles wide
        coll[tx + tz * M1.GRID] = 110
    links = parse_exits(a)
    ex = screen["entities"]["exits"][0]
    spawn_z = round(near + 400)
    ex.update(spawn_x=0, spawn_y=0, spawn_z=spawn_z, rotation=2048,
              target_screen=links.get(0, (-1, -1))[0], target_exit=links.get(0, (-1, -1))[1])
    notes = [f"exit 0 (collision 110): {len(strip)} cells at the near middle -> {ex['target_screen']}:{ex['target_exit']}, "
             f"arrival (0, {spawn_z}) facing up", f"floor: {len(floor_cells)} walkable cells"]
    far = max(M1.cell_centre(tx, tz)[2] for tx, tz in floor_cells)
    boss_z = opt(a, "--boss-z", round(far - 700), int)
    places = [(int(opt(a, "--boss", 0)), 0, boss_z, 5)] if "--boss" in a else []
    stats = opt(a, "--boss-stats", "")
    stats = BOSS_MAX if stats == "max" else tuple(int(x) for x in stats.split(",")) if stats else None
    if stats and len(stats) not in (6, 7):
        sys.exit("--boss-stats HP,MP,OFF,DEF,SPD,BRN[,BITS] | max")
    if stats and not (all(1 <= v <= 32767 for v in stats[:2]) and all(0 <= v <= 999 for v in stats[2:6])
                      and all(0 <= v <= 32767 for v in stats[6:])):
        sys.exit("--boss-stats: HP and MP 1-32767 (the record's int16), Off, Def, Spd, Brn 0-999, Bits 0-32767")
    moves = [int(x, 0) for x in opt(a, "--boss-moves", "").split(",")] if "--boss-moves" in a else None
    prios = [int(x, 0) for x in opt(a, "--boss-prios", "").split(",")] if "--boss-prios" in a else None
    bad_moves = moves and (len(moves) != 4 or any(not (46 <= m < 46 + 16 or m == 255) for m in moves))
    if bad_moves or (prios and (len(prios) != 4 or any(not 0 <= p <= 1000 for p in prios))):
        sys.exit("--boss-moves M,M,M,M (46-61 or 255) --boss-prios P,P,P,P (0-1000)")
    if moves and any(m == 255 and (prios or [BOSS_NPC[f'prio{i}'] for i in range(4)])[i] for i, m in enumerate(moves)):
        sys.exit("--boss-moves: an empty slot (255) needs --boss-prios 0 there")
    for i, v in enumerate(a):                     # --npc TYPE:X:Z[:SECTION]: more standing NPCs, the boss's record
        if v == "--npc":
            q = [int(x) for x in a[i + 1].split(":")]
            places.append((q[0], q[1], q[2], q[3] if len(q) > 3 else 5 + len(places)))
    for n, (typ, x, z, section) in enumerate(places[:8]):
        npc = dict(BOSS_NPC, type=typ, x=x, z=z, script=section)
        if n == 0 and "--boss" in a and stats:
            npc.update(dict(zip(("hp", "mp", "offense", "defense", "speed", "brain", "bits"), stats)))
            npc.update(current_hp=npc["hp"], current_mp=npc["mp"])
        if n == 0 and "--boss" in a:
            npc.update({f"move{i}": m for i, m in enumerate(moves or [])} | {f"prio{i}": p for i, p in enumerate(prios or [])})
        npc = {k: npc[k] for k in M1.NPC_HEAD} | {"ai_sections": BOSS_NPC["ai_sections"], "waypoints": [[10, 0, 0]]}
        screen["entities"]["npcs"].append(npc)
        notes.append(f"NPC {n}: type {typ} at ({x}, {z}) facing the camera, talk section {section}, HP {npc['hp']} MP "
                     f"{npc['mp']} Off {npc['offense']} Def {npc['defense']} Spd {npc['speed']} Brn {npc['brain']} "
                     f"Bits {npc['bits']}, moves {[npc[f'move{i}'] for i in range(4)]} weights "
                     f"{[npc[f'prio{i}'] for i in range(4)]}")
    screen["entities"]["npc_count"] = len(screen["entities"]["npcs"])
    w, h = setup["width"] * M1.TILE, setup["height"] * M1.TILE
    M1.write_dir(out, screen, {}, (w, h, idx), bytes(coll))
    info = {"floor": list(floor or (12, 14, 3)), "outline": arena_outline(*(floor or (12, 14, 3))),
            "tile": ARENA_TILE / ARENA_SCALE, "streaks": streaks, "rings": ARENA_RING, "boss_z": boss_z,
            "arrival": [0, spawn_z], "picture": [w, h], "args": [x for x in a if x != str(out)]}
    (Path(out) / "arena.json").write_text(json.dumps(info, indent=1) + "\n", encoding="utf-8")
    notes.append(f"picture {w} x {h} ({setup['width']} x {setup['height']} tiles), projection {setup['projection']}, "
                 f"streaks {streaks}{', rim' if '--rim' in a else ''}{f', abyss {abyss}' if abyss else ''}"
                 f"{f', dim {dim}' if '--dim' in a else ''}")
    if "--preview" in a:
        from PIL import Image
        Image.fromarray(rgb).save(opt(a, "--preview", "arena.png"))
    return screen, rep, notes


def roundtrip(folder):
    """Encode the folder, decode the files, encode again: (same bytes, same picture / collision / palettes / exits)."""
    screen, images, bg, coll = M1.read_dir(folder)
    mp, tfs = M1.encode_map(screen, images, bg, coll)
    s2, im2, bg2, coll2 = M1.decode_map(mp, tfs)
    mp2, tfs2 = M1.encode_map(s2, im2, bg2, coll2)
    same = (mp2 == mp and tfs2 == tfs, bg2 == bg and coll2 == coll and s2["tfs"]["palettes"] == screen["tfs"]["palettes"]
            and s2["entities"]["exits"] == screen["entities"]["exits"] and s2["setup"] == screen["setup"]
            and s2["entities"]["npcs"] == screen["entities"]["npcs"])
    return same, len(mp), len(tfs)


def main():
    a = sys.argv[1:]
    xdir = Path(a[a.index("--x") + 1]) if "--x" in a else XDIR
    if len(a) >= 2 and a[0] == "info":
        r = room(int(a[1]), xdir)
        print(f"map {r['map']}: background file {r['bg_file']:03X}, overlay parts {r['overlay_parts']:#x}, "
              f"flag table {r['flag_table']:#x}, bgm {r['bgm']}")
        for cy in range(24):
            print(f"  {cy:2d} " + "".join("." if r["walk"][cy][cx] else "#" for cx in range(24)))
        print("  starts (cx, cy, dir):", r["starts"])
        print("  exits (cx, cy, mode - 0x300, arg):", r["exits"])
        coll, targets, arrivals = dw1_collision(r)
        print("DW1: setup", dw1_setup())
        print("  exits 110+n ->", [f"{110 + i}: mode {0x300 + m:#x} arg {g}" for i, (m, g) in enumerate(targets)])
        print("  arrivals (x, z, rotation):", arrivals)
        print("  walkable DW1 cells:", sum(1 for v in coll if v != 0x80))
    elif len(a) >= 3 and a[0] == "check":
        scale = int(a[a.index("--scale") + 1]) if "--scale" in a else 3
        worst, _, _ = check(room(int(a[1]), xdir), a[2], scale)
        print(f"{a[2]}: DW2 camera and DW1 setup camera differ by at most {worst:.3f} px on the walkable cells")
    elif len(a) >= 3 and a[0] == "export" or len(a) >= 2 and a[0] == "arena":
        if a[0] == "export":
            screen, rep, notes = export(int(a[1]), Path(a[2]), a, xdir)
            out = Path(a[2])
        else:
            screen, rep, notes = arena(Path(a[1]), a, xdir)
            out = Path(a[1])
        print(f"{out}: {screen['setup']['width']} x {screen['setup']['height']} tiles, view "
              f"{list(screen['setup']['view'].values())}, projection {screen['setup']['projection']}")
        print(f"  palette: {rep}")
        for n in notes:
            print("  " + n)
        (ok_bytes, ok_parts), nm, nt = roundtrip(out)
        print(f"  round trip: encode / decode / encode {'same bytes' if ok_bytes else 'DIFFERENT BYTES'}, parts "
              f"{'equal' if ok_parts else 'DIFFER'} (.MAP {nm} B, .TFS {nt} B)")
        if not (ok_bytes and ok_parts):
            sys.exit(1)
    else:
        sys.exit("usage: dw2_room.py info <map 1-40> | check <map> <out.png> [--scale 3] | export <map> <out dir> [...] | "
                 "arena <out dir> [...] (see the header)")


if __name__ == "__main__":
    main()
