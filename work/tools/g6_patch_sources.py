# G6: new techs (ids 122+) from new_techs.json: MOVE_DATA rows and names, EFE blocks read from DW12.BIN, menus accept the ids, evolving into a tech's owner learns and equips it.
#   python g6_patch_sources.py <dw1 decomp root> <new_techs.json> --efe-sector <first DW12.BIN sector of the blocks>
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

FIRST = 122
SPECIALTIES = ["Fire", "Battle", "Air", "Earth", "Ice", "Mech", "Filth"]

a = sys.argv[1:]
G.root = Path(a[0])
techs = sorted(json.loads(Path(a[1]).read_text(encoding="utf-8"))["techs"], key=lambda t: t["id"])
efe_sector = int(a[a.index("--efe-sector") + 1], 0)
if [t["id"] for t in techs] != list(range(FIRST, FIRST + len(techs))) or len(techs) > 6:
    sys.exit("new tech ids must be 122, 123, ... (at most 127: the learned-tech field has 128 bits)")
last = FIRST + len(techs)


def row(t):
    s = t["stats"]
    v = [s["distance"], s["power"], s["mp"], s["iframes"], s["range"], SPECIALTIES.index(s["special"]), s["status"],
         s["accuracy"], s["statusChance"], 0, 0, 0]
    return ("\t{\n\t\t0x%08x, 0x%04x, 0x%02x, 0x%02x, 0x%02x,\n\t\t0x%02x, 0x%02x, 0x%02x, 0x%02x, 0x%02x,\n"
            "\t\t0x%02x, 0x%02x,\n\t},\n") % tuple(v)


def move_data(s):
    s = G.rep(s, "Move MOVE_DATA[122] = {", f"Move MOVE_DATA[{last}] = {{")
    i, j = G.array_body(s, r"Move MOVE_DATA\[\d+\] = \{")
    body = s[i:j].rstrip()
    return s[:i] + body + "\n" + "".join(row(t) for t in techs) + s[j:].lstrip(" \t")


G.edit("src/main/item.c", move_data)
# names: MOVE_NAMES ends with the NULL entry of id 121; the new names follow it
G.edit("text/main/item.yaml", lambda s: G.rep(s, "    - NULL\n\nSTR_IS_SICK:", "    - NULL\n" + "".join(
    f"    - name: STR_MOVE_NAME_{re.sub(r'[^A-Z0-9]+', '_', t['name'].upper()).strip('_')}\n"
    f"      ja: {t.get('ja', t['name'])}\n      en_us: {t['name']}\n" for t in techs) + "\nSTR_IS_SICK:"))
# EFE blocks of the new ids live in DW12.BIN (EFEDAT.EFE has exactly 122 blocks of 10 sectors)
G.edit("src/main/efe.c", lambda s: G.rep(s, "\tsector = EFEDAT_CD_LOCATION[0] + (id * 0xA);",
                                          f"\tif (id >= {FIRST}) {{\n\t\tsector = {efe_sector:#x} + (id - {FIRST}) * 0xA;\n"
                                          "\t} else {\n\t\tsector = EFEDAT_CD_LOCATION[0] + (id * 0xA);\n\t}"))
# the Digimon-raised screen skips tech ids >= 0x79 (121 is the NULL name)
G.edit("src/main/main_menu.c", lambda s: G.rep(s, "if (move >= 0 && move < 0x79) {",
                                                f"if (move >= 0 && (move < 0x79 || (move >= {FIRST} && move < {last}))) {{"))
# evolution: learn the new form's dw12 techs (signature techs) and equip one in the second slot
G.edit("src/evl/evl.c", lambda s: G.rep(
    s, "\tPARTNER_ENTITY.digimonEntity.stats.base.moves[2] = 0xff;\n",
    "\tPARTNER_ENTITY.digimonEntity.stats.base.moves[2] = 0xff;\n"
    "\tfor (i = 0; i < 16; i++) {\n"
    f"\t\tif (DIGIMON_DATA[newId].moves[i] >= {FIRST} && DIGIMON_DATA[newId].moves[i] < {last}) {{\n"
    "\t\t\tlearnMove(DIGIMON_DATA[newId].moves[i]);\n"
    "\t\t\tPARTNER_ENTITY.digimonEntity.stats.base.moves[1] = i + 0x2e;\n"
    "\t\t}\n"
    "\t}\n"))
print(f"G6 source changes applied: {len(techs)} techs ({', '.join(t['name'] for t in techs)}), EFE blocks at sector {efe_sector:#x}")

# tech chart page 2 (L1/R1 in the Tech view's grid): the new techs in their specialty rows, like the retail grid
# (display row = specialty: Fire, Battle, Air, Earth, Ice, Mech, Filth); every cell <-> tech lookup goes through
# dw12TechAtCell, so equipping, the info panel and the equipped markers work on both pages
grid = [[-1] * 8 for _ in range(7)]
for t in techs:
    r = SPECIALTIES.index(t["stats"]["special"])
    grid[r][grid[r].index(-1)] = t["id"]
grid_c = ",\n".join("\t{ " + ", ".join(str(v) for v in row) + " }" for row in grid)
chart = f'''/* dw12 G6: tech chart page 2 (L1/R1) with the new techs, one row per specialty like the retail grid. */
int16_t DW12_TECH_GRID[7][8] = {{
{grid_c}
}};
uint16_t DW12_TECH_CLUTS[7] = {{ 0x7a06, 0x7a06, 0x7a46, 0x7a46, 0x7a46, 0x7a86, 0x7a06 }};
int8_t DW12_TECH_PAGE;
int32_t dw12TechAtCell(int32_t column, int32_t row);
void dw12RenderTechPage(void);

int32_t dw12TechAtCell(int32_t column, int32_t row)
{{
	if (DW12_TECH_PAGE != 0) {{
		return DW12_TECH_GRID[row][column];
	}}
	if (row == 1) {{
		row = 5;
	}} else if (row == 2) {{
		row = 1;
	}} else if (row == 3) {{
		row = 4;
	}} else if (row == 4) {{
		row = 2;
	}} else if (row == 5) {{
		row = 3;
	}}
	return column + row * 8 + (row == 6);
}}

void dw12RenderTechPage(void)
{{
	int32_t row;
	int32_t col;
	int32_t id;
	int32_t i;
	int32_t known;
	int32_t special;
	int32_t blink;

	for (row = 0; row < 7; row++) {{
		for (col = 0; col < 8; col++) {{
			id = DW12_TECH_GRID[row][col];
			known = 0;
			if (id >= 0) {{
				for (i = 0; i < 3; i++) {{
					if (EQUIPPED_MOVES[i] == id) {{
						renderBox(col * 0x12 - 0x2a, row * 0xf - 7, 0xc, 0xc, 200, 0, 0x28, 1, 4);
					}}
				}}
				for (i = 0; i < 16; i++) {{
					if (DIGIMON_DATA[ENTITY_TABLE[1]->type].moves[i] == id) {{
						known = 1;
					}}
				}}
			}}
			if (known == 0) {{
				renderBox(col * 0x12 - 0x2a, row * 0xf - 7, 0xc, 0xc, 0x68, 0x68, 0x68, 3, 4);
			}}
			if (id >= 0 && hasMove(id) == 1) {{
				special = MOVE_DATA[id].special;
				blink = (PLAYTIME_FRAMES % 0x14 < 10) ? 0 : 0xc;
				renderRectPolyFT4(col * 0x12 - 0x2a, special * 0xf - 7, 0xc, 0xc, blink + (special * 0x18 + 0x24),
				                  0x80, 5, DW12_TECH_CLUTS[special], 4, 0);
			}}
		}}
	}}
}}

'''
VANILLA_MAP = ("\trow = (MOVE_SELECT_BOX_Y - 0x6f) / 15;\n\tif (row == 1) {\n\t\trow = 5;\n\t} else if (row == 2) {\n\t\trow = 1;\n"
               "\t} else if (row == 3) {\n\t\trow = 4;\n\t} else if (row == 4) {\n\t\trow = 2;\n\t} else if (row == 5) {\n"
               "\t\trow = 3;\n\t}\n\tmoveId = column + row * 8;\n")


def tech_chart(s):
    s = G.rep(s, "void tickDigimonMenu(void)\n{", chart + "void tickDigimonMenu(void)\n{")
    s = G.rep(s, "\t\tpreviousX = MOVE_SELECT_BOX_X;\n",
              "\t\tif (CHANGED_INPUT & 0xc) { /* dw12: L1/R1 switch tech chart pages */\n\t\t\tDW12_TECH_PAGE ^= 1;\n"
              "\t\t\tplaySound(0, 2);\n\t\t}\n\t\tpreviousX = MOVE_SELECT_BOX_X;\n")
    # getEquippedSlot / equipMove: the cell's tech through dw12TechAtCell (an empty page-2 cell has none)
    s = G.rep(s, VANILLA_MAP + "\tif (moveId >= 0x30) {\n\t\tmoveId++;\n\t}\n\tfor (slot = 0; slot < 3; slot++) {",
              "\trow = (MOVE_SELECT_BOX_Y - 0x6f) / 15;\n\tif (dw12TechAtCell(column, row) < 0) {\n\t\treturn -1;\n\t}\n"
              "\tmoveId = dw12TechAtCell(column, row);\n\tfor (slot = 0; slot < 3; slot++) {")
    s = G.rep(s, VANILLA_MAP + "\tif (row == 6) {\n\t\tmoveId++;\n\t}\n\tif (hasMove(moveId) == 0) {",
              "\trow = (MOVE_SELECT_BOX_Y - 0x6f) / 15;\n\tif (dw12TechAtCell(column, row) < 0) {\n\t\tplaySound(0, 4);\n"
              "\t\treturn;\n\t}\n\tmoveId = dw12TechAtCell(column, row);\n\tif (hasMove(moveId) == 0) {")
    # info panel (its row/col names are swapped: row = column)
    s = G.rsub(s, r"\tcol = \(MOVE_SELECT_BOX_Y - 0x6f\) / 15;\n.*?\tmoveId = col \* 8 \+ row;\n\tif \(col == 6\) \{\n\t\tmoveId\+\+;\n\t\}\n\n\tif \(hasMove\(moveId\)\) \{",
               "\tcol = (MOVE_SELECT_BOX_Y - 0x6f) / 15;\n\tmoveId = dw12TechAtCell(row, col);\n\n"
               "\tif (dw12TechAtCell(row, col) >= 0 && hasMove(moveId)) {", 1, re.S)
    return G.rep(s, "\tfor (i = 0; i < 3; i++) {\n\t\tif (EQUIPPED_MOVES[i] < 0x3a) {",
                 "\tif (DW12_TECH_PAGE != 0) {\n\t\tdw12RenderTechPage();\n\t\treturn;\n\t}\n"
                 "\tfor (i = 0; i < 3; i++) {\n\t\tif (EQUIPPED_MOVES[i] < 0x3a) {")


G.edit("src/main/game_menu.c", tech_chart)
print(f"G6 tech chart page 2: {sum(v >= 0 for row in grid for v in row)} techs")
