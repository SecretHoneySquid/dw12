# G11: the Data Arena's falling data (screen 243): game code draws DW2's streak bars (model D77's own sprites) falling down two rings of columns around the floor, every tick, behind the characters and through the boss battle.
#   python g11_arena_patch_sources.py <dw1 decomp root> <registry.json> [--seed 7]
#   python g11_arena_patch_sources.py <dw1 decomp root> <registry.json> --preview OUT.gif [--ticks 60]
#       (no source change: the table drawn over the arena's picture as the game code draws it; needs numpy + PIL)
# Why code: the arena's picture is a still (dw2_room.py arena --streaks none leaves the streaks out of it); DW2 itself
# draws D77's streak walls still too (its texture-animation block is empty). The picture keeps the floor, the lit rim,
# the light curtain and the faint grid below.
# The streaks: columns on two rings around the floor's outline (the map folder's arena.json: the floor octagon, the
# rings' offsets, top and bottom y, light), one every STEP units along each ring, jittered; on the near side (nearer
# the camera than the floor's near edge) only below the floor, so nothing hangs over its edge. Each streak: one of
# D77's 9 bar sprites (4-bit, 7-9 x 11-33 texels at 7.8 units a texel, as the walls show them), a length of 1.5-3.5
# bars, a fall speed of 35-80 units a tick (0.7-1.6 k units a second at 20 ticks), a phase; it falls from the ring's
# top to its bottom and starts again. Where the floor hides it (below the floor, seen through where the floor is: the
# eye's ray meets y = 0 on a floor tile) its piece there is left out: a hidden y range per streak, worked out here
# from the screen's camera (screen.json's setup) and the floor tiles.
# Drawing: at screen 243's load (loadMap, after the eyes) D77's texture rows 0-127 (the bars; 4-bit, 128 texels wide)
# go to VRAM (640, 0) and its streak palette (CLUT 0x3FC0: index 0 see-through, the others semi-transparent) to
# (0, 486): the map images' page and 4-bit CLUT line, which this screen does not use (it has no map images) [the
# tower's eyes use the same spot on screen 241 only; checked in VRAM dumps on 243 before and during the boss
# battle]. renderMapOverlays (overworld.c) ends with dw12RenderArena: each streak's visible pieces projected with the
# field camera (worldPosToScreenPos: the GTE with GsWSMATRIX, coordinates relative to the drawing origin, as the
# game's FX particles), width by depth (VIEWPORT_DISTANCE / depth), cut to the screen, as added-light textured quads
# (transparency 1) at the ordering table's back just in front of the background (0xffe; the map tiles are 0xfff), so
# every character, effect and menu draws over them. renderMap runs every frame in the field and in battle, so they
# keep falling through the boss battle. The native port draws them as map overlays (native_build.py MOD_FIXES:
# Native_MapPrim kind 2, like the eyes).
import json
import math
import random
import struct
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
SCREEN = 243
PAGE_X, CLUT_Y = 640, 486
TEX_ROWS = 128               # D77's bars lie in texture rows 0-117 (the floor tile starts at 128)
D77 = ROOT / "work/extracted/dw2/D77.bin"
UNITS_PER_TEXEL = 7.8        # D77's walls: 1000-unit panels show 128 texels
RINGS = (("inner", 75.0), ("outer", 110.0))   # ring (arena.json) and the step between its columns (units)
NONE = 0x7FFF


def opt(a, k, d):
    return a[a.index(k) + 1] if k in a else d


def d77():
    """(texture index rows 0..TEX_ROWS-1 [row][x], the streak CLUT's 16 PS1 words, the bars [(u, v, w, h)])."""
    import dw2_model as D
    m = D.Model(D77.read_bytes())
    t = m.tim
    idx = t.indices()
    w = t.width_px
    rows = [list(idx[y * w:(y + 1) * w]) for y in range(TEX_ROWS)]
    wall = next(p for p in m.bones[0]["quads"] if any(m.bones[0]["verts"][v][1] != 0 for v in p["v"]))
    clut = wall["clut"]
    row, x = clut >> 6, (clut & 0x3F) * 16
    words = list(struct.unpack_from("<16H", t.image, row * t.image_rect[2] * 2 + x * 2))
    seen, bars = set(), []
    for y in range(TEX_ROWS):          # connected blocks of non-zero texels (4-neighbour flood fill)
        for x0 in range(w):
            if rows[y][x0] == 0 or (x0, y) in seen:
                continue
            todo, pts = [(x0, y)], []
            seen.add((x0, y))
            while todo:
                px, py = todo.pop()
                pts.append((px, py))
                for qx, qy in ((px + 1, py), (px - 1, py), (px, py + 1), (px, py - 1)):
                    if 0 <= qx < w and 0 <= qy < TEX_ROWS and rows[qy][qx] and (qx, qy) not in seen:
                        seen.add((qx, qy))
                        todo.append((qx, qy))
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            bw, bh = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
            if bh >= 6 and bh >= 1.5 * bw:
                bars.append((min(xs), min(ys), bw, bh))
    return rows, words, sorted(bars, key=lambda b: (b[1], b[0]))


def arena_folder(reg_path):
    reg = json.loads(Path(reg_path).read_text(encoding="utf-8"))
    sc = next(s for s in reg["screens"] if s["screen"] == SCREEN)
    folder = ROOT / sc["map"]
    info = json.loads((folder / "arena.json").read_text(encoding="utf-8"))
    screen = json.loads((folder / "screen.json").read_text(encoding="utf-8"))
    return folder, info, screen


def offset_poly(poly, off):
    n, lines, out = len(poly), [], []
    for i in range(n):
        (ax, az), (bx, bz) = poly[i], poly[(i + 1) % n]
        ln = math.hypot(bx - ax, bz - az)
        dx, dz = (bx - ax) / ln, (bz - az) / ln
        lines.append((ax + dz * off, az - dx * off, dx, dz))
    for i in range(n):
        p1x, p1z, d1x, d1z = lines[i - 1]
        p2x, p2z, d2x, d2z = lines[i]
        det = d1x * (-d2z) - (-d2x) * d1z
        t = ((p2x - p1x) * (-d2z) - (-d2x) * (p2z - p1z)) / det
        out.append((p1x + d1x * t, p1z + d1z * t))
    return out


def streaks(info, screen, bars, seed):
    """The table: per streak (x, z, top, span, length, phase, hide from, hide to, speed, bar, shade, width)."""
    rnd = random.Random(seed)
    tile = info["tile"]
    w, d, cut = info["floor"]
    cells = set()
    for iz in range(-d // 2, d // 2):
        k = min(iz + d // 2, d // 2 - 1 - iz)
        half = w // 2 - max(0, cut - k)
        for ix in range(-half, half):
            cells.add((ix, iz))
    near_edge = -d / 2 * tile
    v = [screen["setup"]["view"][k] * 2 for k in ("vpx", "vpy", "vpz", "vrx", "vry", "vrz")]
    ex, ey, ez = v[0], v[1], v[2]                       # the eye (y up is negative)

    def hidden(x, y, z):
        """Below the floor and seen through a floor tile: the eye's ray meets y = 0 on the floor."""
        if y <= 0:
            return False
        t = ey / (ey - y)
        cx, cz = ex + (x - ex) * t, ez + (z - ez) * t
        return (math.floor(cx / tile), math.floor(cz / tile)) in cells

    out = []
    for name, step in RINGS:
        off, top, bottom, light = info["rings"][name]
        ring = offset_poly([tuple(p) for p in info["outline"]], off)
        for i in range(len(ring)):
            (ax, az), (bx, bz) = ring[i], ring[(i + 1) % len(ring)]
            n = max(1, int(math.hypot(bx - ax, bz - az) / step))
            for j in range(n):
                f = (j + rnd.uniform(0.1, 0.9)) / n
                x, z = ax + (bx - ax) * f, az + (bz - az) * f
                lo = 0 if z < near_edge else top
                k = rnd.randrange(len(bars))
                length = round(rnd.uniform(1.5, 3.5) * bars[k][3] * UNITS_PER_TEXEL)
                width = round(bars[k][2] * UNITS_PER_TEXEL)
                speed = rnd.randrange(35, 81)
                span = bottom - lo + length
                phase = rnd.randrange(0, span)
                shade = min(255, round(128 * light * rnd.uniform(0.85, 1.25)))
                hy = [y for y in range(0, bottom + 1, 10) if hidden(x, y, z)]
                h0, h1 = (min(hy), max(hy) + 10) if hy else (NONE, NONE)
                if hy and len(hy) != (h1 - h0) // 10:          # more than one hidden stretch: hide their hull
                    print(f"note: streak at ({x:.0f}, {z:.0f}) has gaps in its hidden range; hiding {h0}..{h1}")
                out.append((round(x), round(z), lo, span, length, phase, h0, h1, speed, k, shade, width))
    return out


def pieces(s, tick, bottom_of):
    """The visible y ranges of streak s at a tick (as dw12RenderArena works them out)."""
    x, z, top, span, length, phase, h0, h1, speed = s[:9]
    head = top + (phase + speed * tick) % span
    a, b = max(head - length, top), min(head, top + span - length)
    out = []
    for lo, hi in ((a, min(b, h0)), (max(a, h1), b)):
        if hi > lo:
            out.append((lo, hi))
    return head - length, out


def c_rows(values, per=16, fmt=str):
    return ",\n".join("\t" + ", ".join(fmt(v) for v in values[i:i + per]) for i in range(0, len(values), per))


def code(rows, clut, bars, table):
    nib = []
    for r in rows:
        for x in range(0, 128, 8):
            nib.append(sum((r[x + i] & 15) << (4 * i) for i in range(8)))
    cl = [c | 0x8000 if c else 0 for c in clut]
    cl32 = [cl[i] | cl[i + 1] << 16 for i in range(0, 16, 2)]
    s16 = [v for s in table for v in s[:8]]
    u8 = [v for s in table for v in s[8:]]
    bar8 = [v for b in bars for v in b]
    n = len(table)
    return f"""/* dw12 G11: the Data Arena's falling data (work/tools/g11_arena_patch_sources.py). Screen {SCREEN}: {n} streaks, D77's
   {len(bars)} bar sprites (its texture rows 0-{TEX_ROWS - 1} at VRAM ({PAGE_X}, 0), 4-bit; its streak palette at (0, {CLUT_Y})), each falling
   down its column (world x, z) from its ring's top and starting again; the piece the floor hides is left out.
   Per streak: x, z, top, span (top to bottom + length), length, phase, hidden from, hidden to (y; {NONE}: none);
   speed (units a tick), bar, shade, width (units). Bars: u, v, w, h. */
uint32_t DW12_ARENA_TEXELS[{len(nib)}] = {{
{c_rows(nib, 8, lambda v: f"0x{v:08x}")}
}};
uint32_t DW12_ARENA_CLUT[8] = {{ {", ".join(f"0x{v:08x}" for v in cl32)} }};
uint8_t DW12_ARENA_BARS[{len(bar8)}] = {{ {", ".join(str(v) for v in bar8)} }};
int16_t DW12_ARENA_STREAKS[{len(s16)}] = {{
{c_rows(s16, 8)}
}};
uint8_t DW12_ARENA_STREAK_B[{len(u8)}] = {{
{c_rows(u8, 16)}
}};
/* the screen with the art (-1: none), the tick */
int32_t DW12_ARENA_STATE[2] = {{ -1, 0 }}; /* initialized: new .bss is dropped (G7) */
extern int32_t VIEWPORT_DISTANCE;
int32_t worldPosToScreenPos(SVECTOR *pos, DVECTOR *out);
void dw12ArenaUpload(int32_t mapId);
void dw12RenderArena(void);

/* loadMap: the arena gets the bar sprites and their palette */
void dw12ArenaUpload(int32_t mapId)
{{
	RECT rect;

	DW12_ARENA_STATE[0] = -1;
	if (mapId != {SCREEN}) {{
		return;
	}}
	setRECT(&rect, {PAGE_X}, 0, 32, {TEX_ROWS});
	LoadImage(&rect, (u_long *)DW12_ARENA_TEXELS);
	DrawSync(0);
	setRECT(&rect, 0, {CLUT_Y}, 16, 1);
	LoadImage(&rect, (u_long *)DW12_ARENA_CLUT);
	DrawSync(0);
	DW12_ARENA_STATE[0] = mapId;
	DW12_ARENA_STATE[1] = 0;
}}

/* renderMapOverlays, every frame on the arena: each streak's visible pieces as added-light quads behind everything */
void dw12RenderArena(void)
{{
	POLY_FT4 *prim;
	int16_t *s;
	uint8_t *b;
	uint8_t *bar;
	SVECTOR p;
	DVECTOR ta;
	DVECTOR tb;
	int32_t i;
	int32_t k;
	int32_t head;
	int32_t tail;
	int32_t lo;
	int32_t hi;
	int32_t from;
	int32_t to;
	int32_t depth;
	int32_t half;
	int32_t va;
	int32_t vb;
	int32_t left;
	int32_t right;

	if (DW12_ARENA_STATE[0] != CURRENT_SCREEN) {{
		return;
	}}
	DW12_ARENA_STATE[1]++;
	left = -DRAWING_OFFSET_X - 16;
	right = 320 - DRAWING_OFFSET_X + 16;
	for (i = 0; i < {n}; i++) {{
		s = &DW12_ARENA_STREAKS[i * 8];
		b = &DW12_ARENA_STREAK_B[i * 4];
		head = s[2] + (s[5] + b[0] * DW12_ARENA_STATE[1]) % s[3];
		tail = head - s[4];
		lo = tail > s[2] ? tail : s[2];
		hi = head < s[2] + s[3] - s[4] ? head : s[2] + s[3] - s[4];
		bar = &DW12_ARENA_BARS[b[1] * 4];
		for (k = 0; k < 2; k++) {{
			from = k == 0 ? lo : (lo > s[7] ? lo : s[7]);
			to = k == 0 ? (hi < s[6] ? hi : s[6]) : hi;
			if (to - from < 8 || (k == 1 && s[7] == {NONE})) {{
				continue;
			}}
			p.vx = s[0];
			p.vz = s[1];
			p.vy = from;
			worldPosToScreenPos(&p, &ta);
			p.vy = to;
			depth = worldPosToScreenPos(&p, &tb);
			if (depth <= 0) {{
				continue;
			}}
			half = (b[3] * VIEWPORT_DISTANCE / depth + 1) >> 1;
			if (half < 1) {{
				half = 1;
			}}
			if (tb.vy < -DRAWING_OFFSET_Y - 8 || ta.vy > 240 - DRAWING_OFFSET_Y + 8 ||
			    (ta.vx + half < left && tb.vx + half < left) || (ta.vx - half > right && tb.vx - half > right)) {{
				continue;
			}}
			va = bar[1] + (from - tail) * bar[3] / s[4];
			vb = bar[1] + (to - tail) * bar[3] / s[4];
			prim = (POLY_FT4 *)GsGetWorkBase();
			SetPolyFT4(prim);
			SetSemiTrans(prim, 1);
			setRGB0(prim, b[2], b[2], b[2]);
			prim->x0 = ta.vx - half;
			prim->y0 = ta.vy;
			prim->x1 = ta.vx + half;
			prim->y1 = ta.vy;
			prim->x2 = tb.vx - half;
			prim->y2 = tb.vy;
			prim->x3 = tb.vx + half;
			prim->y3 = tb.vy;
			setUV4(prim, bar[0], va, bar[0] + bar[2], va, bar[0], vb, bar[0] + bar[2], vb);
			prim->tpage = GetTPage(0, 1, {PAGE_X}, 0);
			prim->clut = GetClut(0, {CLUT_Y});
			AddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: the arena's falling data */
			prim++;
			GsSetWorkBase((PACKET *)prim);
		}}
	}}
}}

"""


def preview(out, folder, screen, rows, clut, bars, table, ticks):
    """The streaks over the arena's picture as the game code draws them (full picture, 3/4 size)."""
    import numpy as np
    from PIL import Image
    import dw1_map as M
    _, _, (W, H, bg), _ = M.read_dir(folder)
    pal = np.array([M.ps1_rgb(c) for c in screen["tfs"]["palettes"][0]], float)
    base = pal[np.frombuffer(bg, np.uint8).reshape(H, W)]
    cam = M.camera(screen["setup"])
    R, t, h, w2, h2 = M.camera_matrix(screen["setup"])
    lut = np.array([M.ps1_rgb(c) for c in clut], float)
    tex = np.array(rows, np.uint8)
    frames = []
    for tick in range(1, ticks + 1):
        img = base.copy()
        for s in table:
            x, z = s[0], s[1]
            tail, ps = pieces(s, tick, None)
            bar = bars[s[9]]
            for lo, hi in ps:
                if hi - lo < 8:
                    continue
                a, bb = cam((x, lo, z)), cam((x, hi, z))
                depth = sum(R[2][j] * (x, hi, z)[j] for j in range(3)) + t[2]
                half = max(1, (s[11] * h / depth + 1) / 2)
                y0, y1 = int(a[1]), int(bb[1]) + 1
                for yy in range(max(0, y0), min(H, y1)):
                    f = (yy + 0.5 - a[1]) / max(bb[1] - a[1], 1e-6)
                    if not 0 <= f <= 1:
                        continue
                    cx = a[0] + (bb[0] - a[0]) * f
                    v = int(bar[1] + (lo + (hi - lo) * f - tail) * bar[3] / s[4])
                    v = min(max(v, bar[1]), bar[1] + bar[3] - 1)
                    for xx in range(int(cx - half), int(cx + half) + 1):
                        if not 0 <= xx < W:
                            continue
                        u = bar[0] + int((xx + 0.5 - (cx - half)) / (2 * half) * bar[2])
                        u = min(max(u, bar[0]), bar[0] + bar[2] - 1)
                        ci = tex[v, u]
                        if ci:
                            img[yy, xx] += lut[ci] * s[10] / 128
        frames.append(Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)))
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=50, loop=0)
    print(f"preview: {out} ({ticks} ticks)")


def main():
    a = sys.argv[1:]
    dw1, reg = Path(a[0]), a[1]
    seed = int(opt(a, "--seed", "7"))
    folder, info, screen = arena_folder(reg)
    if info.get("streaks") != "none":
        print(f"G11 arena: {folder.name}'s picture has its own streaks ({info.get('streaks')}): no code streaks")
        return
    rows, clut, bars = d77()
    table = streaks(info, screen, bars, seed)
    if "--preview" in a:
        preview(opt(a, "--preview", ""), folder, screen, rows, clut, bars, table, int(opt(a, "--ticks", "60")))
        return
    import dw1_src_edit as G
    G.root = dw1
    body = code(rows, clut, bars, table)

    def overworld_c(s):
        s = G.rep(s, "void clearMapObjects(LocalMapObjectInstance *instances)\n{",
                  body + "void clearMapObjects(LocalMapObjectInstance *instances)\n{")
        return G.rep(s, "\tdw12RenderEyes(screenX, screenY); /* dw12 G11: the tower's eyes */\n}\n",
                     "\tdw12RenderEyes(screenX, screenY); /* dw12 G11: the tower's eyes */\n"
                     "\tdw12RenderArena(); /* dw12 G11: the arena's falling data */\n}\n")

    def map_c(s):
        s = G.rep(s, "void dw12EyesUpload(int32_t mapId, char *file); /* dw12 G11 (overworld.c) */\n",
                  "void dw12EyesUpload(int32_t mapId, char *file); /* dw12 G11 (overworld.c) */\n"
                  "void dw12ArenaUpload(int32_t mapId); /* dw12 G11 (overworld.c) */\n")
        return G.rep(s, "\tdw12EyesUpload(mapId, dw12MapFile(mapId)); /* dw12 G11: the tower's eyes */\n",
                     "\tdw12EyesUpload(mapId, dw12MapFile(mapId)); /* dw12 G11: the tower's eyes */\n"
                     "\tdw12ArenaUpload(mapId); /* dw12 G11: the arena's falling data */\n")

    G.edit("src/main/overworld.c", overworld_c)
    G.edit("src/main/map.c", map_c)
    hid = sum(1 for s in table if s[6] != NONE)
    print(f"G11 arena: screen {SCREEN} ({folder.name}), {len(table)} streaks ({hid} partly hidden by the floor), "
          f"{len(bars)} bar sprites")


if __name__ == "__main__":
    main()
