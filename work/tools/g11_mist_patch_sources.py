# G11: a faint mist over File City's outdoor screens while the city's gloom is on (the gloom triggers of g11_city_patch_sources.py: 7 tower wins, until Diaboromon is beaten): Misty Trees' own haze (its texture and CLUTs from MIST01, drawn like renderMist at a quarter of its colours) plus low ground puffs sorted by depth, so characters stand in them up to the shins.
#   python g11_mist_patch_sources.py <dw1 decomp root> [--haze 0x26,0x14] [--puff-colour 26] [--max-puffs 200]
# Applies after g11_city_patch_sources.py (needs dw12CityGloom in map.c) and g11_shadows_patch_sources.py (keeps clear
# of its atlas at VRAM (668, 0) and its CLUT rows 13 / 14 on y 486). Nothing of the game's data goes into git: the
# texture, its CLUTs and the plaza's lake cells are read from the decomp's disc files (disks/us) at build time.
# Haze (the user's pick, 2026-10-20: "haze at a quarter plus ground mist, neutral grey"): renderMist (overworld.c)
# draws Misty Trees' mist as 8 full-screen POLY_FT4 at org[20] (over the characters, under the HUD): layer A
# quarter-add (B + F/4) colour 0x96 with CLUT 0, layer B add (B + F) colour 0x50 with CLUT 1, mirrored, drifting
# opposite ways, following the camera. Its texture is MIST01's extra 4-bit image (256 x 200 at VRAM (704, 0)); in
# the city that page holds the screens' own sprites, so the copy goes to the texture page at VRAM (640, 256) (x
# 640-703, y 256-511: the texture, under it the puff, then the three CLUT rows), a block no File City screen, menu or
# NPC model slot uses (NPC slots end at x 575, model.c; text at (704, 256), font.c). Battles put technique effect
# models in 16 slots of 64 x 32 halfwords on the pages at x 576 and 640 (battle_effect.c / std_effect.c /
# vs_effect.c: UNKNOWN_MODEL_TAKEN, slots 8-15 on page 640; a run's battle on the plaza filled page 576 and left 640
# alone): while any of slots 8-15 is taken the mist is not drawn, and the art goes up again once they are free and
# whenever the game state comes back to 0 (the field) from a battle. dw12RenderHaze is renderMist with its own
# offsets, page and CLUTs and the colours 0x26 / 0x14 (a quarter: about +27 of 255 on average where Misty Trees adds
# +126).
# Ground mist: puffs (a 64 x 32 4-bit cloud blob cut from the same texture under a soft ellipse, additive) stand on a
# lattice over the screen's walkable cells (MAP_COLLISION_DATA without bit 0x80) and, on the plaza, its lake (blocked
# cells whose centre shows the lake's teal in the day picture; found here); each puff's weight is the ground under it
# (a 3 x 3 cell blur, bilinear), a per-puff value and a slow bank noise over the lattice, so the mist lies in
# patches; the lattice drifts slowly to the right (puffs fade in and out where the ground ends) and each puff is a
# vertical quad facing the camera (RotTransPers4, like the drop shadows), sorted at its ground point's depth like a
# map overlay (calcMapObjectOrder), so a character behind a puff has its legs in it. At most --max-puffs a frame.
# Both are drawn from renderMapOverlays on screens 168-204 (plaza and market, all versions) and 239 (File City
# South) when they are not indoor (MAP_ENTRIES flags 0x40) and dw12CityGloom() held when the screen loaded (loadMap,
# after its collision data: the art goes up then, on every load, so nothing that used the block before can leave
# its pixels there).
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
import dw1_src_edit as G  # noqa: E402
from tim import Tim  # noqa: E402

MIST_STEM = "MAP/MAP8/MIST01"            # Misty Trees' first screen (115)
MIST_RECT = (704, 0, 64, 200)            # its mist image in VRAM (4-bit, 256 x 200 texels)
TEX_X, TEX_Y = 640, 256                  # where the city gets it (texture page 640, 256)
PUFF_X, PUFF_Y, PUFF_W, PUFF_H = 640, 456, 64, 32   # the puff, under it in the same page (v 200-231; 16 x 32 halfwords)
CLUT_X, CLUT_Y = 656, 488                # three CLUT rows side by side: haze A, haze B, puff (x 656-703)
PLAZA = [(n, f"MAP/MAP12/TWNA{n - 166:02d}") for n in range(168, 180)] + [(204, "MAP/MAP14/TWNA01")]
SX, SZ, HW, HT = 240, 220, 420, 150      # lattice spacing (world x, z), puff half width and height (scaled 0.8-1.2)
WIND = 3                                 # world units a tick the lattice drifts (about 7 pixels a second)
MIN_WEIGHT = 46                          # of 256: fainter puffs are not drawn (fewer, cheaper quads)


def opt(a, k, d):
    return a[a.index(k) + 1] if k in a else d


def words32(data):
    data = bytes(data) + bytes(-len(data) % 4)
    return list(struct.unpack(f"<{len(data) // 4}I", data))


def mist_art(dw1):
    """(mist image bytes in VRAM order, CLUT rows 0 and 1 (16 halfwords each), texel indices [row][u])."""
    us = Path(dw1) / "disks/us"
    _, images, _, _ = M.decode_map((us / f"{MIST_STEM}.MAP").read_bytes(), (us / f"{MIST_STEM}.TFS").read_bytes())
    mist = cluts = None
    for data in images.values():
        t, _ = Tim.parse(data)
        if t.pmode == 0 and tuple(t.image_rect) == MIST_RECT:
            mist = t
        elif t.pmode == 0 and t.clut_rect and t.clut_rect[3] == 16 and t.clut_rect[1] == 486:
            cluts = t
    if mist is None or cluts is None:
        sys.exit(f"{MIST_STEM}: no 4-bit mist image at {MIST_RECT} or no 16-row CLUT block on y 486")
    rows = [list(struct.unpack_from("<16H", cluts.clut, r * 32)) for r in (0, 1)]
    w, h = MIST_RECT[2] * 4, MIST_RECT[3]
    idx = [[(mist.image[(y * w + u) // 2] >> (4 * (u & 1))) & 15 for u in range(w)] for y in range(h)]
    return bytes(mist.image), rows, idx


def puff_art(idx, clut0):
    """The puff: rows 40..103 (every second) x texels 60..123 of the mist in CLUT 0's greys, under a soft ellipse
    (cos^2 of the distance, centred at 0.6 of the height), in 16 levels; level 0 is see-through. Returns (bytes in
    VRAM order, its CLUT row)."""
    lev = []
    vals = []
    for y in range(PUFF_H):
        row = []
        for u in range(PUFF_W):
            ex = (u + 0.5 - PUFF_W / 2) / (PUFF_W / 2)
            ey = (y + 0.5 - PUFF_H * 0.6) / (PUFF_H * 0.6)
            r = min(1.0, math.hypot(ex, ey))
            win = math.cos(r * math.pi / 2) ** 2
            grey = (clut0[idx[40 + 2 * y][60 + u]] & 31) / 31.0
            row.append(win * (0.45 + 0.55 * grey))
        vals.append(row)
    top = max(max(r) for r in vals)
    for row in vals:
        lev.append([round(v / top * 15) for v in row])
    out = bytearray()
    for row in lev:
        for u in range(0, PUFF_W, 2):
            out.append(row[u] | row[u + 1] << 4)
    clut = [0] + [0x8000 | g << 10 | g << 5 | g for g in (round(k * 31 / 15) for k in range(1, 16))]
    return bytes(out), clut


def lake_cells(dw1):
    """Rows of the plaza's lake: [(tz, tx0, tx1)] over all plaza versions (union of each one's biggest teal patch)."""
    us = Path(dw1) / "disks/us"
    union = set()
    for n, stem in PLAZA:
        screen, _, (W, H, bg), coll = M.decode_map((us / f"{stem}.MAP").read_bytes(), (us / f"{stem}.TFS").read_bytes())
        pal = screen["tfs"]["palettes"][0]
        project = M.camera(screen["setup"])
        cells = set()
        for tz in range(100):
            for tx in range(100):
                if coll[tz * 100 + tx] != 0x80:
                    continue
                p = project(((tx - 50) * 100 + 50, 0, (49 - tz) * 100 + 50))
                if p is None:
                    continue
                px, py = int(p[0]), int(p[1])
                if 0 <= px < W and 0 <= py < H:
                    c = pal[bg[py * W + px]]
                    r, g, b = c & 31, (c >> 5) & 31, (c >> 10) & 31
                    if b > r + 4 and g > r + 3:
                        cells.add((tz, tx))
        best = set()
        left = set(cells)
        while left:   # the biggest 4-connected patch (drops teal specks on fences and the antenna)
            start = left.pop()
            patch, todo = {start}, [start]
            while todo:
                tz, tx = todo.pop()
                for nb in ((tz + 1, tx), (tz - 1, tx), (tz, tx + 1), (tz, tx - 1)):
                    if nb in left:
                        left.discard(nb)
                        patch.add(nb)
                        todo.append(nb)
            if len(patch) > len(best):
                best = patch
        print(f"G11 mist: screen {n} lake {len(best)} cells")
        union |= best
    runs = []
    for tz in sorted({c[0] for c in union}):
        xs = sorted(tx for z, tx in union if z == tz)
        start = prev = xs[0]
        for tx in xs[1:] + [None]:
            if tx is None or tx != prev + 1:
                runs.append((tz, start, prev))
                start = tx
            prev = tx
    return runs


def c_rows(values, per=8, fmt=str):
    return ",\n".join("\t" + ", ".join(fmt(v) for v in values[i:i + per]) for i in range(0, len(values), per))


def code(tex, puff, cluts, runs, haze, puff_colour, max_puffs):
    tw, pw = words32(tex), words32(puff)
    cl = cluts[0] + cluts[1] + cluts[2]
    cw = [cl[i] | cl[i + 1] << 16 for i in range(0, len(cl), 2)]
    flat = [v for r in runs for v in r]
    hx = lambda v: f"0x{v:08x}"   # noqa: E731
    return f"""/* dw12 G11: a faint mist over File City (work/tools/g11_mist_patch_sources.py): Misty Trees' haze (MIST01's 256 x 200
   4-bit texture and CLUT rows 0 / 1, drawn like renderMist with colours 0x{haze[0]:02x} / 0x{haze[1]:02x}) and ground puffs on the
   walkable cells (and the plaza's lake), sorted by depth, on screens 168-204 and 239 when not indoor and while
   dw12CityGloom() held at the screen's load. Art at VRAM ({TEX_X}, {TEX_Y}) (haze), ({PUFF_X}, {PUFF_Y}) (puff), CLUTs at ({CLUT_X}, {CLUT_Y}). */
uint32_t DW12_MIST_TEXELS[{len(tw)}] = {{
{c_rows(tw, 8, hx)}
}};
uint32_t DW12_MIST_PUFF[{len(pw)}] = {{
{c_rows(pw, 8, hx)}
}};
uint32_t DW12_MIST_CLUTS[{len(cw)}] = {{
{c_rows(cw, 8, hx)}
}};
/* the plaza's lake: rows (tz, first tx, last tx) of collision cells the ground mist also lies on */
uint8_t DW12_MIST_LAKE[{len(flat)}] = {{
{c_rows(flat, 15)}
}};
/* walkable / lake cells of the loaded screen, a bit each (cell tx + tz * 100) */
uint8_t DW12_MIST_GROUND[1250] = {{ 1 }}; /* initialized: new .bss is dropped (G7) */
/* the screen with the mist (-1: none), tick, lattice x0, z0, columns, rows, width, art to upload again (1), the game
   state last frame */
int32_t DW12_MIST_STATE[9] = {{ -1, 0, 0, 0, 0, 0, 0, 0, 0 }};
/* haze offsets: layer A x (two), layer B x (two), y (two), as renderMist's */
int16_t DW12_MIST_POS[6] = {{ -0xa0, 0xa0, 0xa0, -0xa0, -0x78, 0x78 }};
extern int8_t MAP_COLLISION_DATA[];
extern int32_t UNKNOWN_MODEL_TAKEN[16];
int32_t dw12CityGloom(void);
void dw12MistArt(void);
void dw12MistUpload(int32_t mapId);
void dw12RenderMist(void);
void dw12RenderHaze(void);
void dw12RenderPuffs(void);
uint32_t dw12MistHash(int32_t i, int32_t j, int32_t seed);
int32_t dw12MistBit(int32_t tx, int32_t tz);
int32_t dw12MistBox(int32_t tx, int32_t tz);
int32_t dw12MistDensity(int32_t x, int32_t z);
int32_t dw12MistBank(int32_t i, int32_t j);

/* the haze texture, the puff and the three CLUT rows into the page at VRAM ({TEX_X}, {TEX_Y}) */
void dw12MistArt(void)
{{
	RECT rect;

	setRECT(&rect, {TEX_X}, {TEX_Y}, {MIST_RECT[2]}, {MIST_RECT[3]});
	LoadImage(&rect, (u_long *)DW12_MIST_TEXELS);
	DrawSync(0);
	setRECT(&rect, {PUFF_X}, {PUFF_Y}, {PUFF_W // 4}, {PUFF_H});
	LoadImage(&rect, (u_long *)DW12_MIST_PUFF);
	DrawSync(0);
	setRECT(&rect, {CLUT_X}, {CLUT_Y}, 48, 1);
	LoadImage(&rect, (u_long *)DW12_MIST_CLUTS);
	DrawSync(0);
}}

/* loadMap, after the collision data: the art and the ground cells of a File City screen in its gloom */
void dw12MistUpload(int32_t mapId)
{{
	int32_t k;
	int32_t tx;
	int32_t tz;
	int32_t minX;
	int32_t maxX;
	int32_t minZ;
	int32_t maxZ;

	DW12_MIST_STATE[0] = -1;
	if (!((mapId >= 168 && mapId <= 204) || mapId == 239) || (MAP_ENTRIES[mapId].flags & 0x40) != 0 ||
	    !dw12CityGloom()) {{
		return;
	}}
	dw12MistArt();
	DW12_MIST_STATE[7] = 0;
	DW12_MIST_STATE[8] = 0;
	for (k = 0; k < 1250; k++) {{
		DW12_MIST_GROUND[k] = 0;
	}}
	for (k = 0; k < 10000; k++) {{
		if ((((uint8_t *)MAP_COLLISION_DATA)[k] & 0x80) == 0) {{
			DW12_MIST_GROUND[k >> 3] |= 1 << (k & 7);
		}}
	}}
	if ((mapId >= 168 && mapId <= 179) || mapId == 204) {{
		for (k = 0; k < {len(flat)}; k += 3) {{
			for (tx = DW12_MIST_LAKE[k + 1]; tx <= DW12_MIST_LAKE[k + 2]; tx++) {{
				tz = DW12_MIST_LAKE[k] * 100 + tx;
				DW12_MIST_GROUND[tz >> 3] |= 1 << (tz & 7);
			}}
		}}
	}}
	minX = minZ = 100;
	maxX = maxZ = -1;
	for (tz = 0; tz < 100; tz++) {{
		for (tx = 0; tx < 100; tx++) {{
			if (dw12MistBit(tx, tz)) {{
				if (tx < minX) {{
					minX = tx;
				}}
				if (tx > maxX) {{
					maxX = tx;
				}}
				if (tz < minZ) {{
					minZ = tz;
				}}
				if (tz > maxZ) {{
					maxZ = tz;
				}}
			}}
		}}
	}}
	if (maxX < 0) {{
		return;
	}}
	/* the lattice: the ground's box and a margin (world x grows with tx, z shrinks with tz) */
	DW12_MIST_STATE[2] = (minX - 50) * 100 - 400;
	DW12_MIST_STATE[3] = (49 - maxZ) * 100 - 200;
	DW12_MIST_STATE[4] = ((maxX - 49) * 100 + 400 - DW12_MIST_STATE[2]) / {SX};
	DW12_MIST_STATE[5] = ((50 - minZ) * 100 + 200 - DW12_MIST_STATE[3]) / {SZ} + 1;
	DW12_MIST_STATE[6] = DW12_MIST_STATE[4] * {SX};
	DW12_MIST_STATE[1] = 0;
	DW12_MIST_STATE[0] = mapId;
}}

/* renderMapOverlays, every frame: not while a battle's technique effects hold slots on the art's page (8-15); the art
   goes up again after them and after any battle */
void dw12RenderMist(void)
{{
	int32_t k;

	if (DW12_MIST_STATE[0] != CURRENT_SCREEN) {{
		return;
	}}
	for (k = 8; k < 16; k++) {{
		if (UNKNOWN_MODEL_TAKEN[k] != 0) {{
			DW12_MIST_STATE[7] = 1;
			DW12_MIST_STATE[8] = GAME_STATE;
			return;
		}}
	}}
	if (DW12_MIST_STATE[7] != 0 || (DW12_MIST_STATE[8] != 0 && GAME_STATE == 0)) {{
		dw12MistArt();
		DW12_MIST_STATE[7] = 0;
	}}
	DW12_MIST_STATE[8] = GAME_STATE;
	DW12_MIST_STATE[1]++;
	dw12RenderPuffs();
	dw12RenderHaze();
}}

/* renderMist with the city's texture page and CLUTs and a quarter of its colours */
void dw12RenderHaze(void)
{{
	POLY_FT4 *prim;
	int16_t *p;
	int16_t dx;
	int16_t dy;
	int32_t i;

	p = DW12_MIST_POS;
	dx = CAMERA_X_PREVIOUS - (int16_t)MAP_TILE_DATA.cameraX;
	dy = CAMERA_Y_PREVIOUS - (int16_t)MAP_TILE_DATA.cameraY;
	p[0] += dx;
	if (PLAYTIME_FRAMES % 2 == 0) {{
		p[0]--;
	}}
	if (p[0] >= 0xa0) {{
		p[0] -= 0x280;
	}}
	if (p[0] < -0x1df) {{
		p[0] += 0x280;
	}}
	p[1] = p[0] + 0x140;
	if (p[1] >= 0xa0) {{
		p[1] -= 0x280;
	}}
	if (p[1] < -0x1df) {{
		p[1] += 0x280;
	}}
	p[2] += (int16_t)(dx * 12 / 10);
	if (PLAYTIME_FRAMES % 2 == 0) {{
		p[2]++;
	}}
	if (p[2] >= 0x1e0) {{
		p[2] -= 0x280;
	}}
	if (p[2] < -0x9f) {{
		p[2] += 0x280;
	}}
	p[3] = p[2] + 0x140;
	if (p[3] >= 0x1e0) {{
		p[3] -= 0x280;
	}}
	if (p[3] < -0x9f) {{
		p[3] += 0x280;
	}}
	p[4] += dy;
	if (p[4] >= 0x78) {{
		p[4] -= 0x1e0;
	}}
	if (p[4] < -0x167) {{
		p[4] += 0x1e0;
	}}
	p[5] = p[4] + 0xf0;
	if (p[5] >= 0x78) {{
		p[5] -= 0x1e0;
	}}
	if (p[5] < -0x167) {{
		p[5] += 0x1e0;
	}}
	for (i = 0; i < 8; i++) {{
		prim = (POLY_FT4 *)GsGetWorkBase();
		SetPolyFT4(prim);
		SetSemiTrans(prim, 1);
		if (i < 4) {{
			prim->tpage = GetTPage(0, 3, {TEX_X}, {TEX_Y});
			prim->clut = GetClut({CLUT_X}, {CLUT_Y});
			setPosDataPolyFT4(prim, p[i % 2], p[4 + i / 2], 0x140, 0xf0);
			setRGB0(prim, {haze[0]}, {haze[0]}, {haze[0]});
		}} else {{
			prim->tpage = GetTPage(0, 1, {TEX_X}, {TEX_Y});
			prim->clut = GetClut({CLUT_X + 16}, {CLUT_Y});
			prim->x0 = p[2 + i % 2];
			prim->x1 = p[2 + i % 2] - 0x140;
			prim->x2 = p[2 + i % 2];
			prim->x3 = p[2 + i % 2] - 0x140;
			prim->y0 = p[4 + (i - 4) / 2];
			prim->y1 = p[4 + (i - 4) / 2];
			prim->y2 = p[4 + (i - 4) / 2] + 0xf0;
			prim->y3 = p[4 + (i - 4) / 2] + 0xf0;
			setRGB0(prim, {haze[1]}, {haze[1]}, {haze[1]});
		}}
		setUVDataPolyFT4(prim, 0, 0, 0xff, 0xc8);
		AddPrim(&ACTIVE_ORDERING_TABLE->org[20], prim); /* dw12 G11: mist (over characters, under the HUD) */
		prim++;
		GsSetWorkBase((PACKET *)prim);
	}}
}}

uint32_t dw12MistHash(int32_t i, int32_t j, int32_t seed)
{{
	uint32_t n;

	n = ((uint32_t)i * 73856093u) ^ ((uint32_t)j * 19349663u) ^ ((uint32_t)seed * 83492791u);
	n = (n ^ (n >> 13)) * 0x5bd1e995u;
	return n ^ (n >> 15);
}}

int32_t dw12MistBit(int32_t tx, int32_t tz)
{{
	int32_t k;

	if (tx < 0 || tx >= 100 || tz < 0 || tz >= 100) {{
		return 0;
	}}
	k = tz * 100 + tx;
	return (DW12_MIST_GROUND[k >> 3] >> (k & 7)) & 1;
}}

/* ground cells among the 3 x 3 around a cell, 0..9 */
int32_t dw12MistBox(int32_t tx, int32_t tz)
{{
	int32_t a;
	int32_t b;
	int32_t n;

	n = 0;
	for (b = -1; b <= 1; b++) {{
		for (a = -1; a <= 1; a++) {{
			n += dw12MistBit(tx + a, tz + b);
		}}
	}}
	return n;
}}

/* the ground under world (x, z), 0..256: the 3 x 3 blur of the ground cells, bilinear between cell centres */
int32_t dw12MistDensity(int32_t x, int32_t z)
{{
	int32_t u;
	int32_t v;
	int32_t tx;
	int32_t tz;
	int32_t fx;
	int32_t fz;
	int32_t a;
	int32_t b;
	int32_t any;

	u = x + 4950;
	v = 4950 - z;
	if (u < 0 || v < 0) {{
		return 0;
	}}
	tx = u / 100;
	fx = u % 100;
	tz = v / 100;
	fz = v % 100;
	any = 0;
	for (b = -1; b <= 2 && !any; b++) {{
		for (a = -1; a <= 2 && !any; a++) {{
			any = dw12MistBit(tx + a, tz + b);
		}}
	}}
	if (!any) {{
		return 0;
	}}
	a = dw12MistBox(tx, tz) * (100 - fx) + dw12MistBox(tx + 1, tz) * fx;
	b = dw12MistBox(tx, tz + 1) * (100 - fx) + dw12MistBox(tx + 1, tz + 1) * fx;
	return (a * (100 - fz) + b * fz) / 352;
}}

/* slow value noise over the lattice (4 x 4 puffs a block), 0..255: the mist lies in banks */
int32_t dw12MistBank(int32_t i, int32_t j)
{{
	int32_t bi;
	int32_t bj;
	int32_t fi;
	int32_t fj;
	int32_t top;
	int32_t bot;

	bi = i >> 2;
	bj = j >> 2;
	fi = i & 3;
	fj = j & 3;
	top = (dw12MistHash(bi, bj, 77) & 0xff) * (4 - fi) + (dw12MistHash(bi + 1, bj, 77) & 0xff) * fi;
	bot = (dw12MistHash(bi, bj + 1, 77) & 0xff) * (4 - fi) + (dw12MistHash(bi + 1, bj + 1, 77) & 0xff) * fi;
	return (top * (4 - fj) + bot * fj) >> 4;
}}

/* the ground puffs: one per lattice point with ground under it, drifting right, far ones first in the OT */
void dw12RenderPuffs(void)
{{
	SVECTOR v[4];
	SVECTOR ground;
	SVECTOR screen;
	POLY_FT4 *prim;
	uint32_t h;
	long interp;
	long flag;
	int32_t depth;
	int32_t i;
	int32_t j;
	int32_t x;
	int32_t z;
	int32_t w;
	int32_t t;
	int32_t s;
	int32_t hw;
	int32_t ht;
	int32_t c;
	int32_t n;

	SetRotMatrix(&GsWSMATRIX);
	SetTransMatrix(&GsWSMATRIX);
	n = 0;
	for (j = 0; j < DW12_MIST_STATE[5]; j++) {{
		for (i = 0; i < DW12_MIST_STATE[4]; i++) {{
			h = dw12MistHash(i, j, 0x9e37);
			x = (i * {SX} + ((int32_t)(h & 0xff) - 128) * {SX} * 45 / 12800 + DW12_MIST_STATE[1] * {WIND}) %
			    DW12_MIST_STATE[6];
			if (x < 0) {{
				x += DW12_MIST_STATE[6];
			}}
			x += DW12_MIST_STATE[2];
			z = DW12_MIST_STATE[3] + j * {SZ} + ((int32_t)((h >> 8) & 0xff) - 128) * {SZ} * 45 / 12800;
			w = dw12MistDensity(x, z);
			if (w == 0) {{
				continue;
			}}
			t = (dw12MistBank(i, j) * 256 / 255 - 90) * 256 / 77;
			if (t < 0) {{
				t = 0;
			}}
			if (t > 256) {{
				t = 256;
			}}
			w = (w * (141 + (int32_t)((h >> 24) & 0xff) * 115 / 255)) >> 8;
			w = (w * (77 + 179 * t / 256)) >> 8;
			c = ({puff_colour} * w + 128) >> 8;
			if (w < {MIN_WEIGHT} || c == 0) {{
				continue;
			}}
			ground.vx = x;
			ground.vy = 0;
			ground.vz = z;
			gte_ldv0(&ground);
			gte_rtps();
			gte_stsxy(&screen);
			gte_stszotz(&depth);
			if (screen.vx < -260 || screen.vx > 260 || screen.vy < -150 || screen.vy > 180) {{
				continue;
			}}
			depth = depth >> 2;   /* as calcMapObjectOrder sorts a map overlay */
			if (depth < 0x23) {{
				depth = 0x23;
			}}
			if (depth >= 0x1000) {{
				depth = 0xff6;
			}}
			s = 205 + (int32_t)((h >> 16) & 0xff) * 102 / 255;
			hw = {HW} * s >> 8;
			ht = {HT} * s >> 8;
			v[0].vx = x - hw;
			v[0].vy = -ht;
			v[0].vz = z;
			v[1].vx = x + hw;
			v[1].vy = -ht;
			v[1].vz = z;
			v[2].vx = x - hw;
			v[2].vy = ht * 3 / 10;
			v[2].vz = z;
			v[3].vx = x + hw;
			v[3].vy = ht * 3 / 10;
			v[3].vz = z;
			prim = (POLY_FT4 *)GsGetWorkBase();
			SetPolyFT4(prim);
			SetSemiTrans(prim, 1);
			setRGB0(prim, c, c, c);
			setUVDataPolyFT4(prim, {(PUFF_X - TEX_X) * 4}, {PUFF_Y - TEX_Y}, {PUFF_W - 1}, {PUFF_H - 1});
			prim->tpage = GetTPage(0, 1, {TEX_X}, {TEX_Y});
			prim->clut = GetClut({CLUT_X + 32}, {CLUT_Y});
			RotTransPers4(&v[0], &v[1], &v[2], &v[3], (long *)&prim->x0, (long *)&prim->x1, (long *)&prim->x2,
			              (long *)&prim->x3, &interp, &flag);
			AddPrim(&ACTIVE_ORDERING_TABLE->org[depth], prim); /* dw12 G11: ground mist */
			prim++;
			GsSetWorkBase((PACKET *)prim);
			if (++n >= {max_puffs}) {{
				return;
			}}
		}}
	}}
}}

"""


def main():
    a = sys.argv[1:]
    dw1 = Path(a[0])
    haze = [int(x, 0) for x in opt(a, "--haze", "0x26,0x14").split(",")]
    puff_colour = int(opt(a, "--puff-colour", "26"), 0)
    max_puffs = int(opt(a, "--max-puffs", "200"), 0)
    tex, rows, idx = mist_art(dw1)
    puff, puff_clut = puff_art(idx, rows[0])
    runs = lake_cells(dw1)
    body = code(tex, puff, [rows[0], rows[1], puff_clut], runs, haze, puff_colour, max_puffs)
    G.root = dw1
    if "int32_t dw12CityGloom(void)\n{" not in (dw1 / "src/main/map.c").read_text(encoding="utf-8"):
        sys.exit("map.c has no dw12CityGloom: apply g11_city_patch_sources.py first")

    def overworld_c(s):
        s = G.rep(s, "void clearMapObjects(LocalMapObjectInstance *instances)\n{",
                  body + "void clearMapObjects(LocalMapObjectInstance *instances)\n{")
        return G.rep(s, "\n}\n\nvoid renderMist(void)\n{",
                     "\n\tdw12RenderMist(); /* dw12 G11: File City's mist */\n}\n\nvoid renderMist(void)\n{")

    def map_c(s):
        s = G.rep(s, "void loadMap(int16_t mapId);\n",
                  "void loadMap(int16_t mapId);\nvoid dw12MistUpload(int32_t mapId); /* dw12 G11: mist (overworld.c) */\n")
        return G.rep(s, "\tloadMapCollisionData(GENERAL_BUFFER_PTR + collisionOffset);\n",
                     "\tloadMapCollisionData(GENERAL_BUFFER_PTR + collisionOffset);\n"
                     "\tdw12MistUpload(mapId); /* dw12 G11: File City's mist art, on every load */\n")

    G.edit("src/main/overworld.c", overworld_c)
    G.edit("src/main/map.c", map_c)
    print(f"G11 mist: haze colours 0x{haze[0]:02x} / 0x{haze[1]:02x}, puff colour {puff_colour}, at most {max_puffs} "
          f"puffs, lake rows {len(runs)}, texture {len(tex)} B at VRAM ({TEX_X}, {TEX_Y})")


if __name__ == "__main__":
    main()
