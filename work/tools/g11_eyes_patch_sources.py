# G11: the Battle Tower room's crowd eyes move ever so slightly: game code draws each pair of glowing eyes (tower_arena.py lists them per room, no longer baked into the picture) as a small additive sprite with its glow, and each pair switches between three looks (still, glancing one picture pixel aside, a blink) at its own random times, in the green and the purple room.
#   python g11_eyes_patch_sources.py <dw1 decomp root> <registry.json> [--seed 11]
#   python g11_eyes_patch_sources.py <dw1 decomp root> <registry.json> --preview OUT.gif   (no source change: the
#       green and the purple room's eyes over their pictures, 6 s at 20 ticks a second; needs numpy + PIL)
# The rooms: screen 241 of the registry (BTOWER) and its variants (the floors' copies), each a dw1_map folder made by
# work/tools/tower_arena.py with an eyes.json (the pairs: the left eye's picture pixel, the right one 3 pixels on, and
# the light: draft A's rift colour x 1.6). The eye art is the picture's old one (arena_drafts.py draft A): a dot of
# that light and its bloom (gaussians of sigma 1.5 x 0.5 and 5 x 0.9) as a 20 x 16 4-bit sprite of the pair, a CLUT
# per room that ramps the light from black (a soft curve, so the faint glow keeps a few steps); drawn additively
# (transparency 1) like the glow was added to the picture, at the depth just in front of the background (ordering
# table entry 0xffe; the map tiles are 0xfff), so every character, effect and menu draws over them, and the lamps'
# cones (added light in the picture) add the same either way.
# The three looks: still (most of the time), a glance (the pair one picture pixel to its own side, 0.8-2 s) and a
# blink (3 ticks at a quarter of the light); each pair has its own cycle of 7-12.5 s with a random start, so no two
# move together. The user asked for three pictures per pair moving ever so slightly; a glance plus a blink read as
# eyes that are alive, where a flicker looked like a light.
# VRAM: the 4-bit page at (640, 0) (the map images' area: the tower room has no map images, and battles leave it alone
# [verified: a tower fight's VRAM dumps]) and two CLUT rows at (0, 486) and (16, 486) (the map's 4-bit CLUT line, unused
# without map images), uploaded when screen 241 loads (loadMap). The native port draws them as map overlays
# (native_build.py MOD_FIXES: Native_MapPrim kind 2, like the shadows).
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCREEN = 241
PAGE_X, CLUT_Y = 640, 486
SPR_W, SPR_H, EYE_X, EYE_Y, EYE_GAP = 20, 16, 7, 7, 3     # the pair sprite, its left eye's texel, the eyes' distance
LEVELS = [(i / 15) ** 3 for i in range(16)]               # CLUT index -> share of the eye's light
BLINK_SHADE, NORMAL_SHADE, BLINK_TICKS = 32, 128, 3


def opt(a, k, d):
    return a[a.index(k) + 1] if k in a else d


def rooms(reg):
    """[(map file, room folder)] for screen 241 and its variants, and the folders in first-seen order."""
    sc = next(s for s in reg["screens"] if s["screen"] == SCREEN)
    files = [(sc["file"], sc["map"])] + [(v["file"], v["map"]) for v in sc.get("variants", [])]
    folders = []
    for _, m in files:
        if m not in folders:
            folders.append(m)
    return files, folders


def glow():
    """The pair's light share per texel (1.0 at an eye's centre), as arena_drafts.py draft A blooms an eye."""
    def g2(dx, dy, s):
        return math.exp(-(dx * dx + dy * dy) / (2 * s * s)) / (2 * math.pi * s * s)
    out = [[0.0] * SPR_W for _ in range(SPR_H)]
    for ex in (EYE_X, EYE_X + EYE_GAP):
        for y in range(SPR_H):
            for x in range(SPR_W):
                dx, dy = x - ex, y - EYE_Y
                out[y][x] += (1.0 if (dx, dy) == (0, 0) else 0.0) + 0.5 * g2(dx, dy, 1.5) + 0.9 * g2(dx, dy, 5.0)
    return out


def sprite():
    """The 4-bit sprite: each texel the CLUT level nearest its light share (log scale); 0 where it is too faint."""
    rows = []
    for row in glow():
        idx = []
        for v in row:
            if v < LEVELS[1] * 1.5:
                idx.append(0)
                continue
            idx.append(min(range(1, 16), key=lambda i: abs(math.log(LEVELS[i]) - math.log(min(v, 1.0)))))
        rows.append(idx)
    return rows


def clut(light):
    """16 PS1 colours: index 0 see-through, the others the light at their level, all semi-transparent (additive)."""
    out = [0]
    for i in range(1, 16):
        r, g, b = (min(31, int(c * LEVELS[i] / 8 + 0.5)) for c in light)
        out.append(0x8000 | b << 10 | g << 5 | r)
    return out


def timing(n, seed):
    """Per pair: period, phase, glance start, glance length, blink tick; and the glance's side (-1 or 1)."""
    import random
    rnd = random.Random(seed)
    t, side = [], []
    for _ in range(n):
        period = rnd.randrange(140, 251)
        length = rnd.randrange(16, 41)
        start = rnd.randrange(0, period - length)
        while True:
            blink = rnd.randrange(0, period - BLINK_TICKS)
            if blink + BLINK_TICKS <= start or blink >= start + length:
                break
        t += [period, rnd.randrange(0, period), start, length, blink]
        side.append(rnd.choice((-1, 1)))
    return t, side


def frame(t, k, tick):
    """(dx, shade) of pair k at a tick, as the game works it out."""
    period, phase, start, length, blink = t[5 * k:5 * k + 5]
    u = (tick + phase) % period
    if blink <= u < blink + BLINK_TICKS:
        return 0, BLINK_SHADE
    if start <= u < start + length:
        return None, NORMAL_SHADE
    return 0, NORMAL_SHADE


def load(reg_path, seed):
    reg = json.loads(Path(reg_path).read_text(encoding="utf-8"))
    files, folders = rooms(reg)
    data = []
    for k, f in enumerate(folders):
        e = json.loads((ROOT / f / "eyes.json").read_text(encoding="utf-8"))
        t, side = timing(len(e["pairs"]), seed + k)
        data.append({"folder": f, "stage": e["stage"], "light": e["light"], "pairs": e["pairs"], "time": t,
                     "side": side})
    return files, folders, data


def c_rows(values, per=16, fmt=str):
    return ",\n".join("\t" + ", ".join(fmt(v) for v in values[i:i + per]) for i in range(0, len(values), per))


def code(files, folders, data):
    spr = sprite()
    half = [sum(spr[y][x + i] << (4 * i) for i in range(4)) for y in range(SPR_H) for x in range(0, SPR_W, 4)]
    if len(half) % 2:
        half.append(0)
    words = [half[i] | half[i + 1] << 16 for i in range(0, len(half), 2)]
    cl = [c for d in data for c in clut(d["light"])]
    cl32 = [cl[i] | cl[i + 1] << 16 for i in range(0, len(cl), 2)]
    xy, tm, side, first = [], [], [], []
    for d in data:
        first += [len(side), len(d["pairs"])]
        for x, y in d["pairs"]:
            xy += [x, y]
        tm += d["time"]
        side += d["side"]
    names = ",\n".join(f'\t"{f}"' for f, _ in files)
    room_of = ", ".join(str(folders.index(m)) for _, m in files)
    return f"""/* dw12 G11: the Battle Tower room's crowd eyes (work/tools/g11_eyes_patch_sources.py). Screen {SCREEN}'s rooms ({", ".join(
        d["stage"] for d in data)}) list their pairs of eyes (tower_arena.py's eyes.json: the left eye's picture pixel, the
   right one {EYE_GAP} pixels on); each pair is a {SPR_W} x {SPR_H} additive 4-bit sprite of the two eyes and their glow (VRAM
   ({PAGE_X}, 0)), CLUT row ({16} x room, {CLUT_Y}) the room's light. A pair is still, glances one pixel to its side, or
   blinks, by its own cycle (per pair: period, phase, glance start, glance length, blink tick, in ticks). */
uint32_t DW12_EYE_TEXELS[{len(words)}] = {{
{c_rows(words, 8, lambda v: f"0x{v:08x}")}
}};
uint32_t DW12_EYE_CLUTS[{len(cl32)}] = {{
{c_rows(cl32, 8, lambda v: f"0x{v:08x}")}
}};
int16_t DW12_EYE_XY[{len(xy)}] = {{
{c_rows(xy)}
}};
uint8_t DW12_EYE_TIME[{len(tm)}] = {{
{c_rows(tm, 20)}
}};
int8_t DW12_EYE_SIDE[{len(side)}] = {{
{c_rows(side, 32)}
}};
int32_t DW12_EYE_ROOMS[{len(first)}] = {{ {", ".join(str(v) for v in first)} }}; /* per room: first pair, pairs */
char DW12_EYE_FILES[{len(files)}][10] = {{
{names}
}};
uint8_t DW12_EYE_FILE_ROOM[{max(len(files), 9)}] = {{ {room_of} }};
/* the screen whose room has the art (-1: none), the room, the tick */
int32_t DW12_EYE_STATE[4] = {{ -1, 0, 0, 0 }}; /* initialized: new .bss is dropped (G7) */
void dw12EyesUpload(int32_t mapId, char *file);
void dw12RenderEyes(int16_t screenX, int16_t screenY);

/* loadMap: the tower room (by its loaded map file: green or purple) gets the eye sprite and its CLUT rows */
void dw12EyesUpload(int32_t mapId, char *file)
{{
	RECT rect;
	int32_t i;
	int32_t k;

	DW12_EYE_STATE[0] = -1;
	if (mapId != {SCREEN}) {{
		return;
	}}
	for (i = 0; i < {len(files)}; i++) {{
		k = 0;
		while (DW12_EYE_FILES[i][k] != 0 && DW12_EYE_FILES[i][k] == file[k]) {{
			k++;
		}}
		if (DW12_EYE_FILES[i][k] == file[k]) {{
			break;
		}}
	}}
	if (i == {len(files)}) {{
		return;
	}}
	setRECT(&rect, {PAGE_X}, 0, {(SPR_W + 3) // 4}, {SPR_H});
	LoadImage(&rect, (u_long *)DW12_EYE_TEXELS);
	DrawSync(0);
	setRECT(&rect, 0, {CLUT_Y}, {16 * len(data)}, 1);
	LoadImage(&rect, (u_long *)DW12_EYE_CLUTS);
	DrawSync(0);
	DW12_EYE_STATE[0] = mapId;
	DW12_EYE_STATE[1] = DW12_EYE_FILE_ROOM[i];
}}

/* renderMapOverlays, every frame in the tower room: each pair of eyes in its look of the moment */
void dw12RenderEyes(int16_t screenX, int16_t screenY)
{{
	POLY_FT4 *prim;
	uint8_t *tm;
	int32_t room;
	int32_t i;
	int32_t u;
	int32_t x;
	int32_t y;
	int32_t shade;

	if (DW12_EYE_STATE[0] != CURRENT_SCREEN) {{
		return;
	}}
	DW12_EYE_STATE[2]++;
	room = DW12_EYE_STATE[1];
	for (i = DW12_EYE_ROOMS[room * 2]; i < DW12_EYE_ROOMS[room * 2] + DW12_EYE_ROOMS[room * 2 + 1]; i++) {{
		tm = &DW12_EYE_TIME[i * 5];
		u = (DW12_EYE_STATE[2] + tm[1]) % tm[0];
		x = DW12_EYE_XY[i * 2] - {EYE_X};
		y = DW12_EYE_XY[i * 2 + 1] - {EYE_Y};
		shade = {NORMAL_SHADE};
		if (u >= tm[4] && u < tm[4] + {BLINK_TICKS}) {{
			shade = {BLINK_SHADE}; /* a blink */
		}} else if (u >= tm[2] && u < tm[2] + tm[3]) {{
			x += DW12_EYE_SIDE[i]; /* a glance */
		}}
		if (x + {SPR_W} < screenX - 40 || x > screenX + 360 || y + {SPR_H} < screenY - 60 || y > screenY + 300) {{
			continue;
		}}
		prim = (POLY_FT4 *)GsGetWorkBase();
		SetPolyFT4(prim);
		SetSemiTrans(prim, 1);
		setPosDataPolyFT4(prim, (x - 160) - (screenX - (160 - DRAWING_OFFSET_X)),
		                  (y - 120) - (screenY - (120 - DRAWING_OFFSET_Y)), {SPR_W}, {SPR_H});
		setRGB0(prim, shade, shade, shade);
		setUVDataPolyFT4(prim, 0, 0, {SPR_W}, {SPR_H});
		prim->tpage = GetTPage(0, 1, {PAGE_X}, 0);
		prim->clut = GetClut(room * 16, {CLUT_Y});
		AddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: the tower's eyes */
		prim++;
		GsSetWorkBase((PACKET *)prim);
	}}
}}

"""


def preview(out, data):
    import numpy as np
    from PIL import Image
    import dw1_map as M
    spr = sprite()
    frames = []
    pics = []
    for d in data:
        _, _, (W, H, bg), _ = M.read_dir(ROOT / d["folder"])
        scr = json.loads((ROOT / d["folder"] / "screen.json").read_text(encoding="utf-8"))
        pal = np.array([M.ps1_rgb(c) for c in scr["tfs"]["palettes"][0]], np.int32)
        pics.append(pal[np.frombuffer(bg, np.uint8).reshape(H, W)])
    for tick in range(0, 120):
        row = []
        for d, pic in zip(data, pics):
            img = pic.copy()
            cl = clut(d["light"])
            add = np.array([[(c & 31) * 8, ((c >> 5) & 31) * 8, ((c >> 10) & 31) * 8] for c in cl], np.int32)
            for k, (x, y) in enumerate(d["pairs"]):
                dx, shade = frame(d["time"], k, tick)
                dx = d["side"][k] if dx is None else 0
                x0, y0 = x - EYE_X + dx, y - EYE_Y
                for sy in range(SPR_H):
                    for sx in range(SPR_W):
                        i = spr[sy][sx]
                        if i and 0 <= y0 + sy < img.shape[0] and 0 <= x0 + sx < img.shape[1]:
                            img[y0 + sy, x0 + sx] += add[i] * shade // 128
            row.append(np.clip(img[0:260], 0, 255).astype(np.uint8))
        frames.append(Image.fromarray(np.concatenate(row, axis=0)))
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=50, loop=0)
    print(f"preview: {out}")


def main():
    a = sys.argv[1:]
    dw1, reg = Path(a[0]), a[1]
    seed = int(opt(a, "--seed", "11"))
    files, folders, data = load(reg, seed)
    if "--preview" in a:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        preview(opt(a, "--preview", ""), data)
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dw1_src_edit as G
    G.root = dw1
    body = code(files, folders, data)

    def overworld_c(s):
        s = G.rep(s, "void clearMapObjects(LocalMapObjectInstance *instances)\n{",
                  body + "void clearMapObjects(LocalMapObjectInstance *instances)\n{")
        return G.rep(s, "\n}\n\nvoid renderMist(void)\n{",
                     "\n\tdw12RenderEyes(screenX, screenY); /* dw12 G11: the tower's eyes */\n}\n\nvoid renderMist(void)\n{")

    def map_c(s):
        if "char *dw12MapFile(int32_t mapId)\n{" not in s:
            sys.exit("map.c has no dw12MapFile: apply G9 (g9_patch_sources.py, with screen variants) first")
        s = G.rep(s, "void loadMap(int16_t mapId);\n",
                  "void loadMap(int16_t mapId);\nvoid dw12EyesUpload(int32_t mapId, char *file); /* dw12 G11 (overworld.c) */\n")
        return G.rep(s, "\tCURRENT_SCREEN = mapId;\n",
                     "\tCURRENT_SCREEN = mapId;\n\tdw12EyesUpload(mapId, dw12MapFile(mapId)); /* dw12 G11: the tower's eyes */\n")

    G.edit("src/main/overworld.c", overworld_c)
    G.edit("src/main/map.c", map_c)
    print(f"G11 eyes: screen {SCREEN}, rooms " + ", ".join(f"{d['stage']} {len(d['pairs'])} pairs" for d in data)
          + f"; files {', '.join(f'{f}:{folders.index(m)}' for f, m in files)}")


if __name__ == "__main__":
    main()
