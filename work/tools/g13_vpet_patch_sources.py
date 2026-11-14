# G13: the new Digimon's V-pet sprites (vpet_sprites.py) in the game: the battle's flat "pixelated" sprite read from
# wherever each new species' texture holds it, and own colour sprites in the tournament bracket.
#   python g13_vpet_patch_sources.py <dw1 decomp root> <species.json> <vpet dir>
# The user, 2026-11-03: "Now we just need to fix the icons of the new digimons, then how they look when pixelated in
# battle" (auto-generated from the models, the user's choice). model.c renderFlatDigimon draws a flattened Digimon as
# 15 x 15 frames of its own texture (idle 0 / 1 at u 0xE0 / 0xF0, v 0x60; attack 2, hit 3 at v 0x70; CLUT row 15):
# a new species has them where its texture had free texels (vpet_sprites.py apply), DW12_FLAT_UV per type. The
# bracket (std_main.c STD_renderBracketDigimon) draws a type's 32 x 32 block of STDTIM.BIN's sprite sheet (types
# 1-111, 64 a page): a new Digimon's colour block goes into the second page's empty blocks 52-59 (tiles 117-124 in its
# layout) with its palette in that page's unused CLUT rows 8-15, uploaded when first drawn after the sheet loads.
# Battle Mode (vs_select.c / vs_scene.c) draws the top two 16 x 16 frames of a type's 32 x 32 block of 16TAISEN.TIM
# (VRAM 896, 0; CLUT rows 0-4 at 288, 480): the bottom halves are never drawn there, so dw12VsIconsLoad puts every new
# type's two idle frames into the bottom half of block (type - 180) whenever the sheet is loaded (VS__loadTextures,
# and vs_scene.c VS_loadVSAssets, which loads STDTIM.BIN over it and then 16TAISEN again), with its palette at
# (288 / 304, 496 + k % 16): STDTIM's CLUTs there cover rows 480-495 only, and rows 496-511 are empty on the select
# screen and in a fight (VRAM dumps, 2026-11-04). The user, 2026-11-04: "icons everywhere". Veedramon (G1, type 180)
# is included as VEED (its sprites from vpet_sprites.py veed).
# Needs G12 (dw12StdTile). Without a vpet dir nothing changes (new types keep their templates' sprites).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

a = sys.argv[1:]
if len(a) != 3:
    sys.exit("usage: g13_vpet_patch_sources.py <dw1 decomp root> <species.json> <vpet dir>")
G.root = Path(a[0])
species = [{"stem": "VEED"}] + json.loads(Path(a[1]).read_text(encoding="utf-8"))["species"]   # G1's 180 first
vpet = Path(a[2])
FIRST = 180
SLOT_BLOCK, SLOT_TILE, SLOT_CLUT_ROW = 52, 117, 8   # the bracket's 8 dynamic slots: blocks 52-59 of page 2
if not vpet.is_dir():
    print(f"G13 V-pet sprites: no {vpet}, skipped")
    sys.exit(0)

uvs, pixels, cluts, have = [], [], [], []
for sp in species:
    jp = vpet / f"{sp['stem']}.json"
    s = json.loads(jp.read_text(encoding="utf-8")) if jp.exists() else None
    uvs.append(s["flat_uv"] if s and s.get("flat_uv") else [[0xFF, 0xFF]] * 4)
    if s:
        rows = s["bracket"]
        packed = bytes(rows[y][x] | (rows[y][x + 1] << 4) for y in range(32) for x in range(0, 32, 2))
        pixels.append([int.from_bytes(packed[i:i + 4], "little") for i in range(0, 512, 4)])
        pal = s["bracket_palette"]
        cluts.append([pal[i] | (pal[i + 1] << 16) for i in range(0, 16, 2)])
        have.append(sp["stem"])
    else:
        pixels.append([0] * 128)
        cluts.append([0] * 8)
n = len(species)


def words(rows):
    return ",\n".join("\t{ " + ", ".join(f"0x{w:08x}" for w in r) + " }" for r in rows)


DATA = f"""/* dw12 G13 (work/tools/g13_vpet_patch_sources.py): the new Digimon's V-pet sprites (vpet_sprites.py, rendered from
   their models). DW12_FLAT_UV: per new type, (u, v) of its flat sprite's frames (idle, idle 2, attack, hit) in its
   own texture, 0xFF when it has none; DW12_VPET_BRACKET / _CLUT: its colour bracket block (32 x 32, 4-bit, frames
   as the flat ones) and palette, uploaded by std_main.c dw12StdIcon */
uint8_t DW12_FLAT_UV[{n}][4][2] = {{
{",".join(chr(10) + chr(9) + "{ " + ", ".join(f"{{ {u}, {v} }}" for u, v in f) + " }" for f in uvs)}
}};
uint32_t DW12_VPET_BRACKET[{n}][128] = {{
{words(pixels)}
}};
uint32_t DW12_VPET_BRACKET_CLUT[{n}][8] = {{
{words(cluts)}
}};

"""

FLAT_OLD = """	setUVWH(prim,
	        ((entity->flatSprite % 2) == 0) ? 0xE0 : 0xF0,
	        (entity->flatSprite < 2) ? model->pixelOffsetY + 0x60 : model->pixelOffsetY + 0x70,
	        0xF, 0xF);
"""
FLAT_NEW = f"""	if (entity->type >= {FIRST} && entity->type < {FIRST + n} && DW12_FLAT_UV[entity->type - {FIRST}][0][0] != 0xFF) {{
		/* dw12 G13: a new Digimon's frames sit where its texture had room */
		setUVWH(prim, DW12_FLAT_UV[entity->type - {FIRST}][entity->flatSprite & 3][0],
		        model->pixelOffsetY + DW12_FLAT_UV[entity->type - {FIRST}][entity->flatSprite & 3][1], 0xF, 0xF);
	}} else {{
		setUVWH(prim,
		        ((entity->flatSprite % 2) == 0) ? 0xE0 : 0xF0,
		        (entity->flatSprite < 2) ? model->pixelOffsetY + 0x60 : model->pixelOffsetY + 0x70,
		        0xF, 0xF);
	}}
"""


def model_c(s):
    s = G.rep(s, "void renderFlatDigimon(Entity *entity)\n{", DATA + ICON_FN + "void renderFlatDigimon(Entity *entity)\n{")
    return G.rep(s, FLAT_OLD, FLAT_NEW)


# in main (model.c), not the arena overlay: STD_REL.BIN has no room left in its retail sectors
ICON_FN = f"""/* dw12 G13: the new Digimon's own bracket sprites (DW12_VPET_BRACKET): up to 8 at a time in the arena sheet's
   empty blocks {SLOT_BLOCK}-{SLOT_BLOCK + 7} of its second page (tiles {SLOT_TILE}-{SLOT_TILE + 7} in std_main.c STD_renderBracketDigimon's layout),
   each with its palette in that page's unused CLUT rows {SLOT_CLUT_ROW}-{SLOT_CLUT_ROW + 7}; uploaded when first drawn after the sheet was
   loaded (std_setup.c calls dw12StdIconsReset); a type without one, or a ninth, keeps `fallback` (its template's) */
int16_t DW12_STD_ICON_TYPE[8] = {{ -1, -1, -1, -1, -1, -1, -1, -1 }};
void dw12StdIconsReset(void);
int32_t dw12StdIcon(int32_t type, int32_t fallback);

void dw12StdIconsReset(void)
{{
	int32_t i;

	for (i = 0; i < 8; i++) {{
		DW12_STD_ICON_TYPE[i] = -1;
	}}
}}

int32_t dw12StdIcon(int32_t type, int32_t fallback)
{{
	RECT r;
	int32_t i;

	if (type < {FIRST} || type >= {FIRST + n} || DW12_VPET_BRACKET_CLUT[type - {FIRST}][0] == 0) {{
		return fallback;
	}}
	for (i = 0; i < 8; i++) {{
		if (DW12_STD_ICON_TYPE[i] == type) {{
			return {SLOT_TILE} + i;
		}}
	}}
	for (i = 0; i < 8 && DW12_STD_ICON_TYPE[i] != -1; i++) {{
	}}
	if (i == 8) {{
		return fallback;
	}}
	DW12_STD_ICON_TYPE[i] = type;
	setRECT(&r, 0x3c0 + (({SLOT_BLOCK} + i) % 8) * 8, (({SLOT_BLOCK} + i) / 8) * 32, 8, 32);
	LoadImage(&r, (u_long *)DW12_VPET_BRACKET[type - {FIRST}]);
	setRECT(&r, 0x130, 0x1e0 + {SLOT_CLUT_ROW} + i, 16, 1);
	LoadImage(&r, (u_long *)DW12_VPET_BRACKET_CLUT[type - {FIRST}]);
	return {SLOT_TILE} + i;
}}

/* dw12 G13: Battle Mode's sprites of the new Digimon (see g13_vpet_patch_sources.py): the top half of each one's
   bracket block (its two idle frames) into the bottom half of 16TAISEN block (type - {FIRST}), its palette at
   (288 + k / 16 * 16, 496 + k % 16); called after each load of the sheet (VS__loadTextures, VS_loadVSAssets) */
void dw12VsIconsLoad(void);
int32_t dw12VsIconSlot(int32_t type);

void dw12VsIconsLoad(void)
{{
	RECT r;
	int32_t k;

	for (k = 0; k < {n}; k++) {{
		if (DW12_VPET_BRACKET_CLUT[k][0] == 0) {{
			continue;
		}}
		setRECT(&r, 0x380 + (k % 8) * 8, (k / 8) * 32 + 16, 8, 16);
		LoadImage(&r, (u_long *)DW12_VPET_BRACKET[k]);
		setRECT(&r, 0x120 + (k / 16) * 16, 0x1f0 + k % 16, 16, 1);
		LoadImage(&r, (u_long *)DW12_VPET_BRACKET_CLUT[k]);
	}}
	DrawSync(0);
}}

int32_t dw12VsIconSlot(int32_t type)
{{
	if (type < {FIRST} || type >= {FIRST + n} || DW12_VPET_BRACKET_CLUT[type - {FIRST}][0] == 0) {{
		return -1;
	}}
	return type - {FIRST};
}}

"""


def std_main(s):
    s = G.rep(s, "void STD_renderBracketDigimon(int16_t id)\n{",
              "int32_t dw12StdIcon(int32_t type, int32_t fallback);\n\nvoid STD_renderBracketDigimon(int16_t id)\n{")
    s = G.rep(s, "\ttile = dw12StdTile(PARTICIPANT_TYPES[id]);\n",
              "\ttile = dw12StdIcon(PARTICIPANT_TYPES[id], dw12StdTile(PARTICIPANT_TYPES[id]));\n")
    return G.rep(s, "STD_DIGIMON_SPRITE_CLUT[tile] + 0x1e0",
                 f"(tile < 112 ? STD_DIGIMON_SPRITE_CLUT[tile] : tile - {SLOT_TILE} + {SLOT_CLUT_ROW}) + 0x1e0")


def std_setup(s):
    s = G.rep(s, "void STD_loadTIMToVRAM(char *path);\n", "void STD_loadTIMToVRAM(char *path);\nvoid dw12StdIconsReset(void);\n")
    return G.rep(s, "\tSTD_loadTIMToVRAM(STD_PATH_STDDAT_STDTIM_BIN);\n",
                 "\tSTD_loadTIMToVRAM(STD_PATH_STDDAT_STDTIM_BIN);\n\tdw12StdIconsReset();   /* dw12 G13: the sheet reloaded */\n")


VS_SLOT = """		if ((dw12k = dw12VsIconSlot(type)) >= 0) {   /* dw12 G13: a new Digimon's own sprite (dw12VsIconsLoad) */
			prim->clut = GetClut(0x120 + (dw12k / 16) * 16, 0x1f0 + dw12k % 16);
"""


def vs_select(s):
    s = G.rep(s, "void VS__loadTextures(void);\n",
              "void VS__loadTextures(void);\nvoid dw12VsIconsLoad(void);\nint32_t dw12VsIconSlot(int32_t type);\n")
    s = G.rep(s, "\tloadTIMFile(VS__PATH_STDDAT_16TAISEN_TIM, GENERAL_BUFFER);\n",
              "\tloadTIMFile(VS__PATH_STDDAT_16TAISEN_TIM, GENERAL_BUFFER);\n\tdw12VsIconsLoad();   /* dw12 G13 */\n")
    s = G.rep(s, "\tuint8_t spriteV;\n", "\tuint8_t spriteV;\n\tint32_t dw12k;\n")
    return G.rep(s, "\t\twidth = (spriteU != 0xf0) ? 16 : 15;\n",
                 VS_SLOT + "\t\t\tspriteU = (dw12k % 8) * 32 + st->unk4 * 16;\n\t\t\tspriteV = (dw12k / 8) * 32 + 16;\n\t\t}\n"
                 "\t\twidth = (spriteU != 0xf0) ? 16 : 15;\n")


def vs_scene(s):
    s = G.rep(s, "void VS_loadVSAssets(int32_t arena);\n",
              "void VS_loadVSAssets(int32_t arena);\nvoid dw12VsIconsLoad(void);\nint32_t dw12VsIconSlot(int32_t type);\n")
    s = G.rep(s, "\tloadTIMFile(VS_PATH_STDDAT_16TAISEN_TIM, GENERAL_BUFFER);\n",   # after STDTIM.BIN over it
              "\tloadTIMFile(VS_PATH_STDDAT_16TAISEN_TIM, GENERAL_BUFFER);\n\tdw12VsIconsLoad();   /* dw12 G13 */\n")
    s = G.rep(s, "\tuint8_t type;\n", "\tuint8_t type;\n\tint32_t dw12k;\n")
    return G.rep(s, "\t\tw = (u != 0xf0) ? 0x10 : 0xf;\n",
                 VS_SLOT + "\t\t\tu = (dw12k % 8) << 5;\n\t\t\tv = ((dw12k / 8) << 5) + 16;\n\t\t}\n"
                 "\t\tw = (u != 0xf0) ? 0x10 : 0xf;\n")


G.edit("src/main/model.c", model_c)
G.edit("src/std/std_main.c", std_main)
G.edit("src/std/std_setup.c", std_setup)
G.edit("src/vs/vs_select.c", vs_select)
G.edit("src/vs/vs_scene.c", vs_scene)
placed = sum(1 for f in uvs if f[0][0] != 0xFF)
print(f"G13 V-pet sprites: {len(have)} of {n} new types; flat sprites placed for {placed}; bracket blocks "
      f"{SLOT_BLOCK}-{SLOT_BLOCK + 7} (tiles {SLOT_TILE}-{SLOT_TILE + 7}); Battle Mode sprites for {len(have)}")
