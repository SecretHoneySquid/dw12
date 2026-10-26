# G11: Coelamon's shadows glide in File City's plaza lake (screens 168-179) from 5 Battle Tower wins (trigger 794), until Diaboromon is beaten: game code that draws the retail river shadow's 16 frames (Coelamon's river, MAYO05) as subtractive 4-bit quads, each shadow moved a little every tick along its own slow loop and drawn with the frame whose heading matches its direction.
#   python g11_shadows_patch_sources.py <dw1 decomp root> [--triggers 794] [--end-trigger 789]
#   python g11_shadows_patch_sources.py <dw1 decomp root> --preview OUT.png [--screen 168] [--ticks 0,40,80]
#       (no source change: the paths and frames drawn over the plaza's night picture; needs numpy + PIL)
# Why game code and not map sprites (g9 tools): no map file changes on twelve screens (and their HD art), no sprite
# limit (screen 179 holds 166 of LOCAL_MAP_OBJECTS' 180, the shadow has 16 frames), and smooth gliding needs code
# that moves the shadows anyway (the retail loop is 16 one-frame instances that hop 4 ticks apart).
# The art: MAYO05's sprites 48-63 (4-bit, 24 x 16 to 32 x 24 texels, CLUT row 1: every entry semi-transparent,
# transparency 2 = the GPU subtracts the texel colour from the picture: the shadow only darkens the water). At map
# load (loadMapObjects, after the map's images are in VRAM) a plaza screen gets the 16 frames in a 128 x 96 texel
# atlas in its 4-bit image page (VRAM x 640: texels no plaza version's sprites use, checked below on all twelve)
# and two CLUT rows no sprite of theirs uses (13: night, the look the plaza shows from 4 wins (793) on; 14: the
# river's colours as they are, for dusk, hours 16-19). The night row is the river's ramp regraded for the plaza's
# night water (about (2, 4, 6) of 31 per channel, so the river's colours doubled turned every texel of a frame,
# its faint halo too, into a dark block in a run): from index NIGHT_FROM evenly up to NIGHT_MAX at index NIGHT_FULL,
# a black core, in the few 5-bit steps the water has (entries that round to nothing are 0x8000, opaque black: a
# subtraction of 0; a steeper ramp, 3..12 to (3, 5, 7), drew hard black blobs in a run). The 4-bit CLUT
# row and page are rewritten by every map load, so nothing outside the plaza sees them.
# Drawing: renderMapOverlays (overworld.c) ends with dw12RenderShadows: on the plaza screen with the art, with any
# of --triggers set and --end-trigger not, and only while the plaza is drawn in night colours (the night look by day
# and real night; not at dusk, 16:00-19:59: the user, 2026-10-20), each shadow's position and frame come from a table
# made here (one lap of
# its loop, a tick per entry: the loops are slow and uneven, so they do not look mechanical); the quad is the frame
# scaled by its shadow's size (the plaza's water is nearer the camera than Coelamon's river), sorted at the depth of
# world point (0, 0, 6000) like a map overlay there: behind Whamon (plaza record 7), the waterfall's foam and the
# pier. The native port draws it as a map overlay (native_build.py MOD_FIXES: Native_MapPrim kind 2).
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
from tim import Tim  # noqa: E402

PLAZA = range(168, 180)       # TWNA02-13 (MAP/MAP12): the plaza in each stage of the city's growth, one camera
SOURCE = ("MAP/MAP1/MAYO05", 48, 16, 1)   # Coelamon's river: first sprite, frames, CLUT row
LOOP = (0x0D, 16)             # its looping shadow: instances 0x0d-0x1c, one per frame, in order around the loop
PAGE_X = 640                  # the plaza's first 4-bit image (4bpp_2.tim at VRAM 640, 0): texels 1024-1279 of tex_x
ATLAS_U, ATLAS_V, CELL_W, CELL_H = 112, 0, 32, 24   # the atlas: 4 x 4 cells of 32 x 24 texels at texel (112, 0)
CLUT_NIGHT, CLUT_DUSK = 13, 14  # the 4-bit CLUT rows (VRAM y 486, x 16 per row)
SORT_POINT = (0, 0, 6000)     # world point whose depth the shadows take (the research's: behind Whamon, foam, pier)
NIGHT_FROM, NIGHT_FULL, NIGHT_MAX = 1, 15, (2, 4, 6)   # the night ramp (indices; 5-bit r, g, b subtracted: about the
                                                      # night water's own colour, so the core goes black)
HYSTERESIS = 10.0             # degrees: a frame is kept until another frame's heading is this much closer
# The shadows (centres in the plaza picture's pixels, 768 x 640; the research's loops A, B, C behind Whamon):
# semi-axes, direction (1 clockwise on screen, -1 counter-clockwise), mean speed in pixels per tick (20 ticks a
# second), shape wobble (r = 1 + w2 sin(2t + p2) + w3 sin(3t + p3)), speed wobble (1 + s1 sin(t + q1) + s2 sin(2t + q2)),
# size (the frame scaled by scale / 16).
SHADOWS = [
    {"centre": (546, 150), "axes": (30, 9), "dir": 1, "speed": 0.55, "shape": (0.10, 0.6, 0.06, 2.0),
     "pace": (0.35, 0.4, 0.15, 1.9), "scale": 20},
    {"centre": (596, 131), "axes": (20, 6), "dir": -1, "speed": 0.38, "shape": (0.08, 2.1, 0.07, 0.5),
     "pace": (0.30, 2.6, 0.20, 0.3), "scale": 18},
    {"centre": (714, 122), "axes": (22, 6), "dir": 1, "speed": 0.45, "shape": (0.12, 1.2, 0.05, 2.7),
     "pace": (0.40, 4.1, 0.12, 1.1), "scale": 17},
    # D: the user's circle (2026-10-20, a dog-house plaza screenshot matched to the picture: centre (586, 189), just
    # above the pier's left end, left of Whamon), nearer the camera than A-C, so a little bigger
    {"centre": (584, 188), "axes": (19, 5), "dir": -1, "speed": 0.42, "shape": (0.09, 1.7, 0.06, 0.9),
     "pace": (0.33, 5.3, 0.14, 2.2), "scale": 21},
]


def opt(a, k, d):
    return a[a.index(k) + 1] if k in a else d


def read_screen(dw1, stem):
    us = Path(dw1) / "disks/us"
    return M.decode_map((us / f"{stem}.MAP").read_bytes(), (us / f"{stem}.TFS").read_bytes())


def four_bit_page(images, x):
    """The 4-bit TIM of a screen's images at VRAM x (texel rows of indices, its CLUT entries)."""
    for data in images.values():
        t, _ = Tim.parse(data)
        if t.pmode == 0 and t.image_rect[0] == x:
            w, h = t.image_rect[2] * 4, t.image_rect[3]
            rows = [[(t.image[(y * w + u) // 2] >> (4 * (u & 1))) & 15 for u in range(w)] for y in range(h)]
            clut = [int.from_bytes(t.clut[2 * i:2 * i + 2], "little") for i in range(len(t.clut) // 2)]
            return rows, clut
    sys.exit(f"no 4-bit image at VRAM x {x}")


def source_frames(dw1):
    """The river shadow's 16 frames ((w, h, rows of indices), in loop order), its CLUT row and each frame's heading
    in the retail loop (degrees, picture y down: the direction the shadow moves while that frame shows)."""
    stem, first, n, row = SOURCE
    screen, images, _, _ = read_screen(dw1, stem)
    page, clut = four_bit_page(images, PAGE_X)
    sprites = screen["objects"]["sprites"]
    frames = []
    for k in range(first, first + n):
        s = sprites[k]
        if s["clut"] != row or s["transparency"] != 2:
            sys.exit(f"{stem} sprite {k} is not the river shadow (clut {s['clut']}, transparency {s['transparency']})")
        u, v = s["tex_x"] - 1024, s["tex_y"]
        frames.append((s["width"], s["height"], [page[v + y][u:u + s["width"]] for y in range(s["height"])]))
    inst = screen["objects"]["instances"][LOOP[0]:LOOP[0] + LOOP[1]]
    centres = []
    for k, i in enumerate(inst):
        f = next(x for x in i["frames"] if x >= 0)
        if f != first + k:
            sys.exit(f"{stem} instance {LOOP[0] + k} shows sprite {f}, not {first + k}")
        centres.append((i["x"] + frames[k][0] / 2, i["y"] + frames[k][1] / 2))
    headings = []
    for k in range(n):
        (x0, y0), (x1, y1) = centres[k - 1], centres[(k + 1) % n]
        headings.append(math.degrees(math.atan2(y1 - y0, x1 - x0)))
    return frames, clut[16 * row:16 * row + 16], headings


def free_check(dw1):
    """The atlas texels and the two CLUT rows must be unused by every plaza version's 4-bit sprites."""
    names = {168 + k: f"TWNA{2 + k:02d}" for k in range(12)}
    for n in PLAZA:
        screen, images, _, _ = read_screen(dw1, f"MAP/MAP{n // 15 + 1}/{names[n]}")
        four_bit_page(images, PAGE_X)
        for k, s in enumerate(screen["objects"]["sprites"]):
            if not 0 <= s["clut"] < 16:
                continue
            if s["clut"] in (CLUT_NIGHT, CLUT_DUSK):
                sys.exit(f"screen {n} sprite {k} uses CLUT row {s['clut']}")
            u0, v0 = s["tex_x"] - 1024, s["tex_y"]
            if (u0 < ATLAS_U + 4 * CELL_W and ATLAS_U < u0 + s["width"] + 1 and
                    v0 < ATLAS_V + 4 * CELL_H and ATLAS_V < v0 + s["height"] + 1):
                sys.exit(f"screen {n} sprite {k} uses texels of the shadow atlas")


def atlas(frames):
    """(32-bit words of the 128 x 96 4-bit atlas, [(u, v, w, h)] per frame in the page)."""
    W, H = 4 * CELL_W, 4 * CELL_H
    tex = [[0] * W for _ in range(H)]
    uv = []
    for k, (w, h, rows) in enumerate(frames):
        cu, cv = (k % 4) * CELL_W, (k // 4) * CELL_H
        if w > CELL_W or h > CELL_H:
            sys.exit(f"frame {k} is {w} x {h}, larger than an atlas cell")
        for y in range(h):
            tex[cv + y][cu:cu + w] = rows[y]
        uv.append((ATLAS_U + cu, ATLAS_V + cv, w, h))
    halfwords = [sum(tex[y][x + i] << (4 * i) for i in range(4)) for y in range(H) for x in range(0, W, 4)]
    return [halfwords[i] | halfwords[i + 1] << 16 for i in range(0, len(halfwords), 2)], uv


def doubled(c):
    """The river's colour doubled (the research's "night_strong"; kept for comparison pictures)."""
    if c == 0:
        return 0
    r, g, b = c & 31, (c >> 5) & 31, (c >> 10) & 31
    return (c & 0x8000) | min(31, 2 * b) << 10 | min(31, 2 * g) << 5 | min(31, 2 * r)


def night_ramp():
    """The night CLUT row: index 0 see-through, the halo nothing, then evenly to NIGHT_MAX (semi-transparent)."""
    out = [0]
    for i in range(1, 16):
        f = min(1.0, max(0.0, (i - NIGHT_FROM) / (NIGHT_FULL - NIGHT_FROM)))
        r, g, b = (int(f * m + 0.5) for m in NIGHT_MAX)
        out.append(0x8000 | b << 10 | g << 5 | r)
    return out


def lap(sh, headings):
    """One lap of a shadow's loop, a tick per entry: [(x, y, frame)] (the shadow's centre in picture pixels)."""
    cx, cy = sh["centre"]
    a, b = sh["axes"]
    w2, p2, w3, p3 = sh["shape"]
    s1, q1, s2, q2 = sh["pace"]
    d = sh["dir"]

    def at(t):
        t *= d   # clockwise on screen (y down) is increasing t
        r = 1 + w2 * math.sin(2 * t + p2) + w3 * math.sin(3 * t + p3)
        return cx + a * r * math.cos(t), cy + b * r * math.sin(t)

    def pace(t):
        return max(0.3, 1 + s1 * math.sin(t + q1) + s2 * math.sin(2 * t + q2))

    n = 4096
    ts = [2 * math.pi * i / n for i in range(n + 1)]
    cum = [0.0]
    for i in range(n):
        (x0, y0), (x1, y1) = at(ts[i]), at(ts[i + 1])
        cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0) / (sh["speed"] * pace((ts[i] + ts[i + 1]) / 2)))
    ticks = round(cum[-1])
    out, cur, j = [], None, 0
    for rep in range(2):   # the second lap keeps the frame chosen at the end of the first (hysteresis wraps)
        lap_out, j = [], 0
        for k in range(ticks):
            target = k * cum[-1] / ticks
            while cum[j + 1] < target:
                j += 1
            t = ts[j] + (ts[j + 1] - ts[j]) * (target - cum[j]) / max(1e-9, cum[j + 1] - cum[j])
            (xa, ya), (xb, yb) = at(t - 0.01), at(t + 0.01)
            head = math.degrees(math.atan2(yb - ya, xb - xa))
            diff = [abs((head - h + 180) % 360 - 180) for h in headings]
            best = min(range(len(diff)), key=diff.__getitem__)
            if cur is None or diff[best] + HYSTERESIS < diff[cur]:
                cur = best
            x, y = at(t)
            lap_out.append((round(x), round(y), cur))
        out = lap_out
    return out


def c_rows(values, per=16, fmt=str):
    return ",\n".join("\t" + ", ".join(fmt(v) for v in values[i:i + per]) for i in range(0, len(values), per))


def code(words, uv, clut, laps, triggers, end):
    first = []
    xy, fr = [], []
    for sh, steps in zip(SHADOWS, laps):
        first += [len(fr), len(steps), sh["scale"]]
        for x, y, f in steps:
            xy += [x, y]
            fr.append(f)
    cl = night_ramp() + clut
    cl32 = [cl[i] | cl[i + 1] << 16 for i in range(0, 32, 2)]
    uvs = [v for f in uv for v in f]
    trig = ", ".join(str(t) for t in triggers)
    depth_x, depth_y, depth_z = SORT_POINT
    return f"""/* dw12 G11: Coelamon's shadows in File City's plaza lake (work/tools/g11_shadows_patch_sources.py). The retail
   river shadow's 16 frames (MAYO05 sprites 48-63, subtractive 4-bit) in an atlas of 128 x 96 texels at texel
   ({ATLAS_U}, {ATLAS_V}) of the plaza's 4-bit page (VRAM x {PAGE_X}), CLUT rows {CLUT_NIGHT} (the river's ramp regraded for the
   night water: the night look) and {CLUT_DUSK} (the river's colours: dusk); uploaded with each plaza screen's map (screens {PLAZA[0]}-{PLAZA[-1]}), drawn
   while any of triggers {trig} is set and {end} is not. Each shadow follows one lap of its own slow loop, a tick per
   entry (centre in picture pixels, frame by heading), its frames scaled by scale / 16. */
uint32_t DW12_SHADOW_TEXELS[{len(words)}] = {{
{c_rows(words, 8, lambda v: f"0x{v:08x}")}
}};
uint32_t DW12_SHADOW_CLUTS[16] = {{
{c_rows(cl32, 8, lambda v: f"0x{v:08x}")}
}};
uint8_t DW12_SHADOW_UV[{len(uvs)}] = {{
{c_rows(uvs)}
}};
int16_t DW12_SHADOW_LAPS[{len(first)}] = {{ {", ".join(str(v) for v in first)} }}; /* first entry, entries, scale */
int16_t DW12_SHADOW_XY[{len(xy)}] = {{
{c_rows(xy)}
}};
uint8_t DW12_SHADOW_FRAME[{len(fr)}] = {{
{c_rows(fr, 32)}
}};
uint16_t DW12_SHADOW_TRIGGERS[{len(triggers)}] = {{ {trig} }};
/* the plaza screen whose map has the art (-1: none), the OT depth (0: not worked out yet), the tick */
int32_t DW12_SHADOW_STATE[4] = {{ -1, 0, 0, 0 }}; /* initialized: new .bss is dropped (G7) */
void dw12ShadowUpload(int32_t mapId);
int32_t dw12ShadowsShown(void);
void dw12RenderShadows(int16_t screenX, int16_t screenY);

/* loadMapObjects, after the map's images are in VRAM: a plaza screen gets the shadow's atlas and CLUT rows */
void dw12ShadowUpload(int32_t mapId)
{{
	RECT rect;

	DW12_SHADOW_STATE[0] = -1;
	if (mapId < {PLAZA[0]} || mapId > {PLAZA[-1]}) {{
		return;
	}}
	setRECT(&rect, {PAGE_X + ATLAS_U // 4}, {ATLAS_V}, {CELL_W}, {4 * CELL_H});
	LoadImage(&rect, (u_long *)DW12_SHADOW_TEXELS);
	DrawSync(0);
	setRECT(&rect, {CLUT_NIGHT * 16}, 486, 32, 1);
	LoadImage(&rect, (u_long *)DW12_SHADOW_CLUTS);
	DrawSync(0);
	DW12_SHADOW_STATE[0] = mapId;
	DW12_SHADOW_STATE[1] = 0;
}}

/* 1 while the shadows swim: the plaza screen with the art, a tower-wins trigger set, Diaboromon not beaten */
int32_t dw12ShadowsShown(void)
{{
	int32_t i;

	if (DW12_SHADOW_STATE[0] != CURRENT_SCREEN || isTriggerSet({end})) {{
		return 0;
	}}
	for (i = 0; i < {len(triggers)}; i++) {{
		if (isTriggerSet(DW12_SHADOW_TRIGGERS[i])) {{
			return 1;
		}}
	}}
	return 0;
}}

/* renderMapOverlays, every frame: each shadow one tick further along its loop */
void dw12RenderShadows(int16_t screenX, int16_t screenY)
{{
	SVECTOR worldPos;
	SVECTOR screen;
	POLY_FT4 *prim;
	uint8_t *uv;
	int32_t depth;
	int32_t clutX;
	int32_t i;
	int32_t k;
	int32_t w;
	int32_t h;
	int32_t x;
	int32_t y;

	DW12_SHADOW_STATE[2]++;
	if (!dw12ShadowsShown()) {{
		return;
	}}
	if (DW12_SHADOW_STATE[1] == 0) {{
		/* the depth of world point ({depth_x}, {depth_y}, {depth_z}), as calcMapObjectOrder works out a map overlay's */
		SetRotMatrix(&GsWSMATRIX);
		SetTransMatrix(&GsWSMATRIX);
		worldPos.vx = {depth_x};
		worldPos.vy = {depth_y};
		worldPos.vz = {depth_z};
		gte_ldv0(&worldPos);
		gte_rtps();
		gte_stsxy(&screen);
		gte_stszotz(&depth);
		depth = depth >> 2;
		if (depth < 0x23) {{
			depth = 0x23;
		}}
		if (depth >= 0x1000) {{
			depth = 0xff6;
		}}
		DW12_SHADOW_STATE[1] = depth;
	}}
	if (HOUR >= 16 && HOUR < 20) {{
		return; /* dusk: no shadows (they show only in the night colours) */
	}}
	clutX = {CLUT_NIGHT * 16};
	for (i = 0; i < {len(SHADOWS)}; i++) {{
		k = DW12_SHADOW_LAPS[i * 3] + DW12_SHADOW_STATE[2] % DW12_SHADOW_LAPS[i * 3 + 1];
		uv = &DW12_SHADOW_UV[DW12_SHADOW_FRAME[k] * 4];
		w = uv[2] * DW12_SHADOW_LAPS[i * 3 + 2] / 16;
		h = uv[3] * DW12_SHADOW_LAPS[i * 3 + 2] / 16;
		x = DW12_SHADOW_XY[k * 2] - w / 2;
		y = DW12_SHADOW_XY[k * 2 + 1] - h / 2;
		if (x + w < screenX - 40 || x > screenX + 360 || y + h < screenY - 60 || y > screenY + 300) {{
			continue;
		}}
		prim = (POLY_FT4 *)GsGetWorkBase();
		SetPolyFT4(prim);
		SetSemiTrans(prim, 1);
		setPosDataPolyFT4(prim, (x - 160) - (screenX - (160 - DRAWING_OFFSET_X)),
		                  (y - 120) - (screenY - (120 - DRAWING_OFFSET_Y)), w, h);
		setRGB0(prim, 128, 128, 128);
		setUVDataPolyFT4(prim, uv[0], uv[1], uv[2], uv[3]);
		prim->tpage = GetTPage(0, 2, {PAGE_X}, 0);
		prim->clut = GetClut(clutX, 486);
		AddPrim(&ACTIVE_ORDERING_TABLE->org[DW12_SHADOW_STATE[1]], prim); /* dw12 G11: Coelamon's shadows */
		prim++;
		GsSetWorkBase((PACKET *)prim);
	}}
}}

"""


def preview(dw1, out, screen_id, ticks, frames, uv, clut, laps):
    import numpy as np
    from PIL import Image, ImageDraw
    names = {168 + k: f"TWNA{2 + k:02d}" for k in range(12)}
    screen, images, (W, H, bg), _ = read_screen(dw1, f"MAP/MAP{screen_id // 15 + 1}/{names[screen_id]}")
    pal = screen["tfs"]["palettes"][2]   # MAP_CLUTS[2]: night
    rgb = np.array([M.ps1_rgb(c) for c in pal], np.int32)[np.frombuffer(bg, np.uint8).reshape(H, W)]
    sub = np.array([[(c & 31) * 8, ((c >> 5) & 31) * 8, ((c >> 10) & 31) * 8] for c in night_ramp()], np.int32)
    tiles = []
    for t in ticks:
        img = rgb.copy()
        for sh, steps in zip(SHADOWS, laps):
            x, y, f = steps[t % len(steps)]
            w, h, rows = frames[f]
            sw, shh = w * sh["scale"] // 16, h * sh["scale"] // 16
            idx = np.array(rows)[(np.arange(shh) * h // shh)[:, None], (np.arange(sw) * w // sw)[None, :]]
            x0, y0 = x - sw // 2, y - shh // 2
            region = img[y0:y0 + shh, x0:x0 + sw]
            region[:] = np.where((idx > 0)[..., None], np.maximum(0, region - sub[idx]), region)
        crop = img[40:260, 420:768]
        im = Image.fromarray(crop.clip(0, 255).astype(np.uint8)).resize((crop.shape[1] * 2, crop.shape[0] * 2),
                                                                         Image.NEAREST)
        d = ImageDraw.Draw(im)
        d.text((4, 4), f"tick {t}", fill=(255, 255, 0))
        tiles.append(im)
    path = Image.fromarray(rgb[40:260, 420:768].clip(0, 255).astype(np.uint8)).resize((696, 440), Image.NEAREST)
    d = ImageDraw.Draw(path)
    for sh, steps in zip(SHADOWS, laps):
        d.line([((x - 420) * 2, (y - 40) * 2) for x, y, _ in steps] + [((steps[0][0] - 420) * 2,
                                                                           (steps[0][1] - 40) * 2)], fill=(255, 220, 0))
    tiles.append(path)
    cols = 3
    sheet = Image.new("RGB", (cols * tiles[0].width, -(-len(tiles) // cols) * tiles[0].height))
    for k, im in enumerate(tiles):
        sheet.paste(im, ((k % cols) * im.width, (k // cols) * im.height))
    sheet.save(out)
    print(f"preview: {out}")


def main():
    a = sys.argv[1:]
    dw1 = Path(a[0])
    triggers = [int(x, 0) for x in opt(a, "--triggers", "794").split(",")]   # 5 tower wins (user, 2026-10-21; was 7)
    end = int(opt(a, "--end-trigger", "789"), 0)
    frames, clut, headings = source_frames(dw1)
    free_check(dw1)
    words, uv = atlas(frames)
    laps = [lap(sh, headings) for sh in SHADOWS]
    if "--preview" in a:
        ticks = [int(x) for x in opt(a, "--ticks", "0,40,80,120,160").split(",")]
        preview(dw1, opt(a, "--preview", ""), int(opt(a, "--screen", "168")), ticks, frames, uv, clut, laps)
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dw1_src_edit as G
    G.root = dw1
    body = code(words, uv, clut, laps, triggers, end)

    def overworld_c(s):
        s = G.rep(s, "void clearMapObjects(LocalMapObjectInstance *instances)\n{",
                  body + "void clearMapObjects(LocalMapObjectInstance *instances)\n{")
        s = G.rep(s, "\tfor (k = 0; k < 10; k++) {\n\t\tMAP_OBJECT_MOVE_TO_DATA[k] = 0;\n\t}\n}\n",
                  "\tfor (k = 0; k < 10; k++) {\n\t\tMAP_OBJECT_MOVE_TO_DATA[k] = 0;\n\t}\n"
                  "\tdw12ShadowUpload(mapId); /* dw12 G11: Coelamon's shadows' art on the plaza */\n}\n")
        return G.rep(s, "\t\tinstances++;\n\t}\n}\n\nvoid renderMist(void)",
                     "\t\tinstances++;\n\t}\n\tdw12RenderShadows(screenX, screenY); /* dw12 G11: Coelamon's shadows */\n"
                     "}\n\nvoid renderMist(void)")

    G.edit("src/main/overworld.c", overworld_c)
    print(f"G11 shadows: {len(SHADOWS)} shadows on screens {PLAZA[0]}-{PLAZA[-1]} (laps of "
          f"{', '.join(str(len(x)) for x in laps)} ticks), triggers {triggers}, off from {end}; frame headings "
          f"{', '.join(str(round(h)) for h in headings)}")


if __name__ == "__main__":
    main()
