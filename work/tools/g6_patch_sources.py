# G6: new techs (ids 122+, and unused retail ids taken over) from new_techs.json: MOVE_DATA rows and names, EFE blocks read from DW12.BIN, menus accept the ids, evolving into a tech's owner (or loading a save of one) learns it.
#   python g6_patch_sources.py <dw1 decomp root> <new_techs.json> --efe-sector <first DW12.BIN sector of the blocks>
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

FIRST = 122
# retail ids no Digimon's tech list, script or battle code uses (2026-10-31: DIGIMON_DATA, the decomp's sources; 121,
# the NULL name, is the flattened sprite's attack, battle_main.c): ids 122-127 are all taken, and more than 128 would
# change the save's learned-tech field. 110 Glacial Blast (an all-zero row), 112 High Electro Shocker.
REUSABLE = (110, 112)
SPECIALTIES = ["Fire", "Battle", "Air", "Earth", "Ice", "Mech", "Filth"]

a = sys.argv[1:]
G.root = Path(a[0])
cfg = json.loads(Path(a[1]).read_text(encoding="utf-8"))
techs = sorted(cfg["techs"], key=lambda t: t["id"])
# retail techs rebalanced in place ({"id", "name", "status", "statusChance"}; 2026-11-04: the stun chances)
retail_changes = cfg.get("retail_changes", [])
if any(t["id"] >= FIRST or t["id"] in REUSABLE for t in retail_changes):
    sys.exit("retail_changes: retail ids only (not a new or taken-over tech)")
efe_sector = int(a[a.index("--efe-sector") + 1], 0)
new = [t for t in techs if t["id"] >= FIRST]
reused = [t for t in techs if t["id"] < FIRST]
if [t["id"] for t in new] != list(range(FIRST, FIRST + len(new))) or len(new) > 6:
    sys.exit("new tech ids must be 122, 123, ... (at most 127: the learned-tech field has 128 bits)")
if any(t["id"] not in REUSABLE for t in reused):
    sys.exit(f"a tech id below {FIRST} must be one of the unused retail ids {REUSABLE}")
# "finisher": true (a taken-over id in the finishers' range, 0x3a-0x70): a Digimon's finisher like the retail ones (full
# gauge, the finisher damage formula, moves[3]), never learned, equipped or on the tech chart (2026-11-04: WarGreymon's
# Terra Force finisher, id 110, beside his regular Terra Force, 112)
if any(t.get("finisher") and not (t in reused and 0x3a <= t["id"] < 0x71) for t in techs):
    sys.exit("finisher: only a taken-over id in the finishers' range (0x3a-0x70)")
learnable = [t for t in reused if not t.get("finisher")]
last = FIRST + len(new)


def is_dw12(x):
    """C condition: x is one of these techs (a regular one: learned on evolving / loading)."""
    return f"({x} >= {FIRST} && {x} < {last})" + "".join(f" || {x} == {t['id']}" for t in learnable)


def us_rows(body):
    """(start, end) of each {...} row of an array body as the US build sees it: MOVE_DATA has a JP-only row in an
    #if VERSION_IS(JP) / #else / #endif, so from id 30 on the k-th row in the text is not tech k."""
    out, depth, start, skip, at = [], 0, None, [], 0
    for line in body.splitlines(keepends=True):
        t = line.strip()
        if t.startswith("#if"):
            skip.append("VERSION_IS(JP)" in t and "!" not in t)
        elif t.startswith("#else"):
            skip[-1] = not skip[-1]
        elif t.startswith("#endif"):
            skip.pop()
        elif not any(skip):
            for k, c in enumerate(line):
                if c == "{":
                    if depth == 0:
                        start = at + k
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        out.append((start, at + k + 1))
        at += len(line)
    return out


def row(t):
    s = t["stats"]
    v = [s["distance"], s["power"], s["mp"], s["iframes"], s["range"], SPECIALTIES.index(s["special"]), s["status"],
         s["accuracy"], s["statusChance"], 0, 0, 0]
    return ("\t{\n\t\t0x%08x, 0x%04x, 0x%02x, 0x%02x, 0x%02x,\n\t\t0x%02x, 0x%02x, 0x%02x, 0x%02x, 0x%02x,\n"
            "\t\t0x%02x, 0x%02x,\n\t},\n") % tuple(v)


def tweaked(text, t):
    """A retail row with new_techs.json "retail_changes" applied (statusChance; the row's status checked)."""
    v = [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", text)]
    if len(v) != 12 or ("status" in t and v[6] != t["status"]):
        sys.exit(f"MOVE_DATA[{t['id']}] ({t.get('name')}): not the row expected")
    v[8] = t["statusChance"]
    return ("{\n\t\t0x%08x, 0x%04x, 0x%02x, 0x%02x, 0x%02x,\n\t\t0x%02x, 0x%02x, 0x%02x, 0x%02x, 0x%02x,\n"
            "\t\t0x%02x, 0x%02x,\n\t}") % tuple(v)


def move_data(s):
    s = G.rep(s, "Move MOVE_DATA[122] = {", f"Move MOVE_DATA[{last}] = {{")
    i, j = G.array_body(s, r"Move MOVE_DATA\[\d+\] = \{")
    body = s[i:j]
    rows = us_rows(body)
    if len(rows) != FIRST:
        sys.exit(f"MOVE_DATA: {len(rows)} US rows, expected {FIRST}")
    edits = [(t["id"], lambda text, t=t: row(t).strip().rstrip(",")) for t in reused] \
        + [(t["id"], lambda text, t=t: tweaked(text, t)) for t in retail_changes]
    for k, fn in sorted(edits, key=lambda e: -e[0]):   # rows replaced in place (from the end: offsets hold)
        a, b = rows[k]
        body = body[:a] + fn(body[a:b]) + body[b:]
    body = body.rstrip()
    return s[:i] + body + "\n" + "".join(row(t) for t in new) + s[j:].lstrip(" \t")


G.edit("src/main/item.c", move_data)
# names: MOVE_NAMES ends with the NULL entry of id 121; the new names follow it
def name_entry(t):
    return (f"    - name: STR_MOVE_NAME_{re.sub(r'[^A-Z0-9]+', '_', t['name'].upper()).strip('_')}\n"
            f"      ja: {t.get('ja', t['name'])}\n      en_us: {t['name']}\n")


def move_names(s):
    s = G.rep(s, "    - NULL\n\nSTR_IS_SICK:", "    - NULL\n" + "".join(name_entry(t) for t in new) + "\nSTR_IS_SICK:")
    a = s.index("MOVE_NAMES:\n")
    b = s.index("\nSTR_IS_SICK:", a)
    starts = [a + m.start() for m in re.finditer(r"(?m)^    - ", s[a:b])]   # one entry per tech id
    for t in sorted(reused, key=lambda t: -t["id"]):   # a taken-over id's name in place
        s = s[:starts[t["id"]]] + name_entry(t) + s[starts[t["id"] + 1]:]
    return s


G.edit("text/main/item.yaml", move_names)
# EFE blocks of the new ids live in DW12.BIN (EFEDAT.EFE has exactly 122 blocks of 10 sectors)
# (the 122+ blocks first, then the taken-over ids' in id order: g3_build.py)
G.edit("src/main/efe.c", lambda s: G.rep(s, "\tsector = EFEDAT_CD_LOCATION[0] + (id * 0xA);",
                                          f"\tif (id >= {FIRST}) {{\n\t\tsector = {efe_sector:#x} + (id - {FIRST}) * 0xA;\n"
                                          + "".join(f"\t}} else if (id == {t['id']}) {{\n\t\tsector = "
                                                    f"{efe_sector + (len(new) + k) * 0xA:#x};\n" for k, t in enumerate(reused))
                                          + "\t} else {\n\t\tsector = EFEDAT_CD_LOCATION[0] + (id * 0xA);\n\t}"))
# the Digimon-raised screen skips tech ids >= 0x79 (121 is the NULL name)
G.edit("src/main/main_menu.c", lambda s: G.rep(s, "if (move >= 0 && move < 0x79) {",
                                                f"if (move >= 0 && (move < 0x79 || (move >= {FIRST} && move < {last}))) {{"))
# evolution: learn the new form's dw12 techs (signature techs) and equip one in the second slot
G.edit("src/evl/evl.c", lambda s: G.rep(
    s, "\tPARTNER_ENTITY.digimonEntity.stats.base.moves[2] = 0xff;\n",
    "\tPARTNER_ENTITY.digimonEntity.stats.base.moves[2] = 0xff;\n"
    "\tfor (i = 0; i < 16; i++) {\n"
    f"\t\tif ({is_dw12('DIGIMON_DATA[newId].moves[i]')}) {{\n"
    "\t\t\tlearnMove(DIGIMON_DATA[newId].moves[i]);\n"
    "\t\t\tPARTNER_ENTITY.digimonEntity.stats.base.moves[1] = i + 0x2e;\n"
    "\t\t}\n"
    "\t}\n"))
# a taken-over id below 0x71 sits in the finishers' range (0x3a-0x70): every battle module (battle, arena std, versus
# vs), evolution and the partner's setup test that range to tell a finisher (used only with a full gauge, its own
# damage formula, no MP, chosen as moves[3]) from a regular tech, and BTL_isMoveUsable refused Terra Force, so the
# partner never used it (2026-10-31 [verified: test run, only Tremar]). Each test leaves the taken-over ids out; 35
# tests in five forms, counted per file so that a change in the sources stops the build instead of missing one. A
# "finisher" id stays in the range.
FINISHER_TESTS = {"btl/battle_main.c": 10, "std/std_main.c": 10, "std/std_setup.c": 2, "vs/vs_combat.c": 1,
                  "vs/vs_demo.c": 3, "vs/vs_main.c": 7, "evl/evl.c": 1, "main/partner_impl.c": 1}


def not_finisher(s):
    ids = [t["id"] for t in learnable if 0x3a <= t["id"] < 0x71]
    if not ids:
        return s, 0
    ne = lambda x, p: "".join(f" && {p}{x} != {i}{')' if p else ''}" for i in ids)   # noqa: E731
    eq = lambda x, p: "".join(f" || {p}{x} == {i}{')' if p else ''}" for i in ids)   # noqa: E731
    forms = [
        (r"\((\w+) >= 0x3a\) && \(\1 < 0x71\)", lambda m: m.group(0) + ne(m.group(1), "(")),
        (r"\b(\w+) >= 0x3a && \1 < 0x71\b", lambda m: m.group(0) + ne(m.group(1), "")),
        (r"\((\w+) < 0x3a\) \|\| \(\1 >= 0x71\)", lambda m: m.group(0) + eq(m.group(1), "(")),
        (r"if \((DIGIMON_DATA\[\w+\]\.moves\[i\]) >= 0x71\)", lambda m: m.group(0)[:-1] + eq(m.group(1), "") + ")"),
        (r"(DIGIMON_DATA\[.+?\]\.moves\[i\]) >= 0x3a &&\n(\s+)\1 < 0x71\)",
         lambda m: m.group(0)[:-1] + ne(m.group(1), "") + ")"),
    ]
    n = 0
    for pat, fn in forms:
        s, k = re.subn(pat, fn, s)
        n += k
    return s, n


if any(0x3a <= t["id"] < 0x71 for t in learnable):
    for rel, want in FINISHER_TESTS.items():
        def fix(s, rel=rel, want=want):
            s, n = not_finisher(s)
            if n != want:
                sys.exit(f"{rel}: {n} finisher-range tests, expected {want}")
            return s
        G.edit(f"src/{rel}", fix)
    print(f"G6: ids {', '.join(str(t['id']) for t in learnable)} left out of the finisher range in "
          f"{sum(FINISHER_TESTS.values())} tests")

# loading a save: the partner learns the dw12 techs of its species' list it lacks (one added to the list after it
# evolved: WarGreymon's Terra Force, 2026-10-31; evolving is the only other way to learn them)
G.edit("src/main/main_menu.c", lambda s: G.rep(G.rep(
    s, "\tmemcpy(&PARTNER_ENTITY.learnedMoves, savegame->partnerData, 0x10);\n",
    "\tmemcpy(&PARTNER_ENTITY.learnedMoves, savegame->partnerData, 0x10);\n"
    "\tfor (i = 0; i < 16; i++) { /* dw12: signature techs added to the partner's list after it evolved */\n"
    f"\t\tif ({is_dw12('DIGIMON_DATA[savegame->partnerType].moves[i]')}) {{\n"
    "\t\t\tlearnMove(DIGIMON_DATA[savegame->partnerType].moves[i]);\n"
    "\t\t}\n"
    "\t}\n"),
    "void loadSavegame(SavegamePayload *savegame)\n{",   # (no header declares it: each caller does, as here)
    "void learnMove(int32_t move);\n\nvoid loadSavegame(SavegamePayload *savegame)\n{"))
# loading a save: an equipped tech slot that no longer names a tech in the type's list (a tech taken off a list after
# the save was made moves the later slots down one: Diaboromon's Dynamite Kick, 2026-11-18, agent L) is unequipped,
# and a finisher lost that way is picked again as initializePartner picks it (the highest list entry in 0x3A..0x70).
# A valid save is left as it is: every equipped slot of it names a tech.
G.edit("src/main/main_menu.c", lambda s: G.rep(
    s, "\tCURRENT_FRAME = savegame->currentFrame;\n",
    "\t{ /* dw12: equipped tech slots past the type's list drop (a tech taken off the list after the save) */\n"
    "\t\tuint8_t *eq = savegame->stats.base.moves;\n"
    "\t\tuint8_t *list = DIGIMON_DATA[savegame->partnerType].moves;\n"
    "\t\tint32_t lostFinisher = 0;\n"
    "\t\tfor (i = 0; i < 4; i++) {\n"
    "\t\t\tif (eq[i] != 0xff && (eq[i] < 0x2e || eq[i] >= 0x2e + 16 || list[eq[i] - 0x2e] == 0xff)) {\n"
    "\t\t\t\teq[i] = 0xff;\n"
    "\t\t\t\tif (i == 3)\n"
    "\t\t\t\t\tlostFinisher = 1;\n"
    "\t\t\t}\n"
    "\t\t}\n"
    "\t\tfor (i = 15; lostFinisher && i >= 0; i--) {\n"
    "\t\t\tif (list[i] != 0xff && list[i] >= 0x3a && list[i] < 0x71) {\n"
    "\t\t\t\teq[3] = i + 0x2e;\n"
    "\t\t\t\tbreak;\n"
    "\t\t\t}\n"
    "\t\t}\n"
    "\t}\n"
    "\tCURRENT_FRAME = savegame->currentFrame;\n"))
print(f"G6 source changes applied: {len(techs)} techs ({', '.join(t['name'] for t in techs)}), EFE blocks at sector {efe_sector:#x}"
      + "".join(f"; {t['name']} status chance {t['statusChance']}%" for t in retail_changes))

# tech chart page 2 (L1/R1 in the Tech view's grid): the new techs in their specialty rows, like the retail grid
# (display row = specialty: Fire, Battle, Air, Earth, Ice, Mech, Filth); every cell <-> tech lookup goes through
# dw12TechAtCell, so equipping, the info panel and the equipped markers work on both pages
grid = [[-1] * 8 for _ in range(7)]
for t in techs:
    if t.get("finisher"):
        continue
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
