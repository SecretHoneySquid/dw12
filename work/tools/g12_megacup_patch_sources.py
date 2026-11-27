# G12: the Mega Cup (arena cup 23: a line-up of Megas, open once Machinedramon is beaten) and the new Digimon (types 180+) let into the retail cups that fit them; the arena's type-indexed tables made safe for types past 111.
#   python g12_megacup_patch_sources.py <dw1 decomp root> <species.json> <g4_proposal.json> [--daily]
# --daily (g3_build.py --mega-cup-daily; the user, 2026-10-31: "make the mega tournament every day just now for test
# purposes"): the cup on every day's schedule (a full day's last cup gives way), and today's cups open to sign up
# for at any hour (fillEnabledTournamentTable flags today's cells only until 10 am).
# The user, 2026-10-31: "Seems like warGraymon cant attend the arena ... Let's add a mega tournament"; contenders,
# entry, opening and prize chosen by the user (NOTES 30.78). Every cup reads its record from the arena script's
# section 0xA (getCupDataJumpTable(10, cup): 0 info text, 1 requirements, 2 the over-levelled types, 3 the
# eligible types, 4 the opponent pool); the scripts that hold those records cannot move (their records are data at
# fixed offsets), so cup 23 and the new types are answered in C before each read: initTournamentInfo,
# isTournamentEnabled, tournamentCheckEligible, tournamentCheckFair (dget.c) and startTournament (utils2.c).
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_script_asm as A  # noqa: E402
import dw1_src_edit as G  # noqa: E402

a = sys.argv[1:]
daily = "--daily" in a
a = [x for x in a if x != "--daily"]
if len(a) != 3:
    sys.exit("usage: g12_megacup_patch_sources.py <dw1 root> <species.json> <g4_proposal.json> [--daily]")
G.root = Path(a[0])
species = json.loads(Path(a[1]).read_text(encoding="utf-8"))["species"]
proposal = json.loads(Path(a[2]).read_text(encoding="utf-8"))
TYPE = {sp["stem"]: 181 + i for i, sp in enumerate(species)}
NUM_DIGIMON = 181 + len(species)

MEGA = 23                       # the new cup's id (retail 0-22)
MEGA_WON = 768                  # its won trigger (a cup's is id + 15: 38 is the tournament-day reminder; 765-769
#                                 were free, NOTES; 765-767 the market's since)
BEATEN_GAME = 50                # TRIGGER_BEATEN_GAME_ONCE: set when Machinedramon falls (script 184 section 0x33)
MEGA_BASE = 0x17C               # STD_OPPONENT_BASE_STATS: Grade S 300, Beetle Cup 350; x2.5 at level 5, capped 999
ROUND_BASE, ROUND_CAP = 750, 949   # Mega Cup stats per round (std_setup): Grade S's at level 5 (300 x2.5), +-30 %, below 950
ROUND_MAX = (1, 2, 4)              # ... with this many random stats at 999 in the first match, the second and the final
MEGA_DAYS = (9, 19, 29)         # schedule rows (DAY % 30) that get the cup in their first free slot
# the opponents: ten Megas; a partner that is one of them is left out and 7 are drawn (startTournament)
POOL = [115, 65, 59, 60, TYPE["SABR"], TYPE["WARG"], TYPE["DIAB"], TYPE["MGRU"], TYPE["SERA"], TYPE["MAGN"]]
ENTRANTS = [59, 60, TYPE["SABR"], TYPE["WARG"], TYPE["MAGN"], TYPE["MGRU"], TYPE["SERA"], TYPE["DIAB"]]
#           Phoenixmon, HerculesKabuterimon, SaberLeomon, WarGreymon, Magnadramon, MetalGarurumon, Seraphimon,
#           Diaboromon (the user, 2026-11-12: "Yes", with the line's restage; he was an opponent only)
INFO = ("- Mega Cup -|Contest for the|mightiest Mega Digimon||Single matches, 3 rounds,|8 contestants. Megas only,|"
        "once Machinedramon falls.")

# --- the new Digimon in the retail cups (rules read off the retail lists, 2026-10-31): Grades D-R take every
# Rookie / Champion / Ultimate (Grade D marks Champions and Ultimates over-levelled, Grade C Ultimates); a new
# Digimon is in no version (Version 0 Cup: "not in Versions 1 to 4"); the element cups go by the first specialty;
# the body cups by hand
CUPS = ["D", "C", "B", "A", "S", "R", "V1", "V2", "V3", "V4", "V0", "Fire", "Battle", "Air", "Ice", "Earth", "Mech",
        "Filth", "Dino", "Wing", "Animal", "Human", "Beetle", "Mega"]
ELEMENT_CUP = {"Fire": 11, "Battle": 12, "Air": 13, "Ice": 14, "Earth": 15, "Mech": 16, "Filth": 17}
BODY = {"Veedramon": ["Dino"], "Veemon": ["Dino"], "Gazimon": ["Animal"], "Gizamon": ["Animal"],
        "Flamedramon": ["Dino", "Human"], "Raidramon": ["Animal"], "Gomamon": ["Animal"], "Kiwimon": ["Wing"],
        "Triceramon": ["Dino"], "Tapirmon": ["Animal"], "Apemon": ["Animal"], "Dolphmon": ["Animal"],
        "DemiDevimon": ["Wing"], "SaberLeomon": ["Animal"], "WarGreymon": ["Dino", "Human"], "Diaboromon": ["Human"]}
LEVEL = {"Fresh": 1, "In-Training": 2, "Rookie": 3, "Champion": 4, "Ultimate": 5}
hidden = {181 + i for i, sp in enumerate(species) if sp.get("hidden")}
# hidden Digimon that can still be a partner (the test menu's Mega line) and enter the cups, with their body cups: they
# are not on the chart, so not in the proposal; level and specialties from species.json (the user, 2026-11-01:
# "Magnadramon cant join any tourneys"; then yes to MetalGarurumon and Seraphimon too); body cups as their templates'
# (script 213 section 0xA entry 3): Megadramon's Dino, Wing; Garurumon's Animal; Angemon's Wing, Human
HIDDEN_ENTRANTS = {"MAGN": ["Dino", "Wing"], "MGRU": ["Animal"], "SERA": ["Wing", "Human"]}
BODY.update({sp["name"]: HIDDEN_ENTRANTS[sp["stem"]] for sp in species if sp["stem"] in HIDDEN_ENTRANTS})
LEVEL_NAMES = {v: k for k, v in LEVEL.items()}
# (2026-11-27, agent AK: the three are raisable now, with proposal entries; a species with one is counted from there
# only, its body cups still from HIDDEN_ENTRANTS)
extra = [{"type": TYPE[sp["stem"]], "name": sp["name"], "level": LEVEL_NAMES[sp["level"]],
          "specialties": sp["specialties"]} for sp in species if sp["stem"] in HIDDEN_ENTRANTS
         and TYPE[sp["stem"]] not in {n["type"] for n in proposal["new"]}]
elig, fair = [0] * (NUM_DIGIMON - 180), [0] * (NUM_DIGIMON - 180)
rows = []
for n in proposal["new"] + extra:
    t, lv = n["type"], LEVEL[n["level"]]
    if (t in hidden and n not in extra) or lv < 3:
        continue
    bits = {0, 1, 2, 3, 4, 5, 10, ELEMENT_CUP[n["specialties"][0]]}
    bits |= {CUPS.index(b) for b in BODY.get(n["name"], [])}
    if t in ENTRANTS:
        bits.add(MEGA)
    elig[t - 180] = sum(1 << b for b in bits)
    fair[t - 180] = (1 if lv >= 4 else 0) | (2 if lv == 5 else 0)
    rows.append(f"{n['name']} ({t}): " + ", ".join(CUPS[b] for b in sorted(bits)))

text = A.encode_text(INFO, "Mega Cup info") + A.END_TEXT
c_bytes = lambda bs: ", ".join(f"0x{b:02x}" for b in bs)   # noqa: E731
DECL = """int32_t dw12CupEligible(uint8_t cup, int32_t type);
int32_t dw12CupFair(uint8_t cup, int32_t type);
"""
CODE = f"""
/* dw12 G12 (work/tools/g12_megacup_patch_sources.py): the Mega Cup (cup {MEGA}) and the new Digimon in the retail
   cups. The cup records live in the arena script at fixed offsets (getCupDataJumpTable(10, cup)), so these answer
   for cup {MEGA} and for types 180+ before a record is read; -1: not ours, read the record. */
uint8_t DW12_MEGA_CUP_POOL[] = {{ {c_bytes(POOL)}, 0xfe }};
uint8_t DW12_MEGA_CUP_INFO[] = {{ {c_bytes(text)} }};
uint32_t DW12_CUP_ELIGIBLE[{len(elig)}] = {{ {", ".join(f"0x{v:08x}" for v in elig)} }};   /* bit n: cup n */
uint8_t DW12_CUP_FAIR[{len(fair)}] = {{ {c_bytes(fair)} }};   /* 1: over-levelled in Grade D, 2: in Grade C */

{DECL}
int32_t dw12CupEligible(uint8_t cup, int32_t type)
{{
	if (cup == {MEGA}) {{
		return {" || ".join(f"type == {t}" for t in ENTRANTS)};
	}}
	if (type >= 180 && type < {NUM_DIGIMON}) {{
		return (DW12_CUP_ELIGIBLE[type - 180] >> cup) & 1;
	}}
	return -1;
}}

int32_t dw12CupFair(uint8_t cup, int32_t type)
{{
	if (cup == {MEGA}) {{
		return 0;
	}}
	if (type >= 180 && type < {NUM_DIGIMON}) {{
		return cup < 2 ? (DW12_CUP_FAIR[type - 180] >> cup) & 1 : 0;
	}}
	return -1;
}}
"""
G.edit("src/main/tournament.c", lambda s: s.rstrip("\n") + "\n" + CODE)

# the schedule screen: the info box, the cup's opening, who may enter, who is over-levelled
def dget(s):
    s = G.rep(s, "void showMapHeadTextbox(int32_t, int32_t, int32_t, int32_t);\n",
              "void showMapHeadTextbox(int32_t, int32_t, int32_t, int32_t);\n" + DECL
              + "extern uint8_t DW12_MEGA_CUP_INFO[];   /* dw12 G12 (tournament.c) */\n")
    s = G.rep(s, "\tjumpTable = getCupDataJumpTable(10, entry);\n\tSCRIPT_POINTER = getCupDataJumpTableEntry(jumpTable, 0) + 2;\n",
              f"\tif (entry == {MEGA}) {{ /* dw12 G12: the Mega Cup's text is not in the script */\n"
              "\t\tSCRIPT_POINTER = DW12_MEGA_CUP_INFO;\n\t} else {\n"
              "\t\tjumpTable = getCupDataJumpTable(10, entry);\n"
              "\t\tSCRIPT_POINTER = getCupDataJumpTableEntry(jumpTable, 0) + 2;\n\t}\n")
    s = G.rep(s, "\tjumpTable = getCupDataJumpTable(10, value);\n\ttypePtr = getCupDataJumpTableEntry(jumpTable, 2) + 2;\n",
              "\tif (dw12CupFair(value, PARTNER_ENTITY.digimonEntity.entity.type) >= 0) { /* dw12 G12 */\n"
              "\t\treturn dw12CupFair(value, PARTNER_ENTITY.digimonEntity.entity.type);\n\t}\n"
              "\tjumpTable = getCupDataJumpTable(10, value);\n\ttypePtr = getCupDataJumpTableEntry(jumpTable, 2) + 2;\n")
    s = G.rep(s, "\tscriptEntry = getCupDataJumpTable(10, tournament);\n\treqSection = getCupDataJumpTableEntry(scriptEntry, 1) + 2;\n",
              f"\tif (tournament == {MEGA}) {{ /* dw12 G12: the Mega Cup opens once Machinedramon is beaten */\n"
              f"\t\treturn isTriggerSet({BEATEN_GAME});\n\t}}\n"
              "\tscriptEntry = getCupDataJumpTable(10, tournament);\n\treqSection = getCupDataJumpTableEntry(scriptEntry, 1) + 2;\n")
    if daily:   # today's cells open to sign up for at any hour (retail: until 10 am)
        s = G.rep(s, "\tif (minutesOfDay() <= 600) {\n\t\tj = 0;\n", "\tif (1) { /* dw12 G12 --daily (testing) */\n\t\tj = 0;\n")
    return G.rep(s, "\tjumpTable = getCupDataJumpTable(10, tournament);\n\ttypePtr = getCupDataJumpTableEntry(jumpTable, 3) + 2;\n",
                 "\tif (dw12CupEligible(tournament, PARTNER_ENTITY.digimonEntity.entity.type) >= 0) { /* dw12 G12 */\n"
                 "\t\treturn dw12CupEligible(tournament, PARTNER_ENTITY.digimonEntity.entity.type);\n\t}\n"
                 "\tjumpTable = getCupDataJumpTable(10, tournament);\n\ttypePtr = getCupDataJumpTableEntry(jumpTable, 3) + 2;\n")


G.edit("src/dget/dget.c", dget)


# the opponents (the Mega Cup's own pool, not filtered by File City's recruits) and the cup's won trigger
def utils2(s):
    s = G.rep(s, "void startTournament(void)\n{", "extern uint8_t DW12_MEGA_CUP_POOL[];   /* dw12 G12 (tournament.c) */\n\n"
              "void startTournament(void)\n{")
    s = G.rep(s, "\tjumpTable = getCupDataJumpTable(10, id);\n\tp = getCupDataJumpTableEntry(jumpTable, 4) + 2;\n",
              f"\tif (id == {MEGA}) {{ /* dw12 G12: the Mega Cup's Megas */\n\t\tp = DW12_MEGA_CUP_POOL;\n\t}} else {{\n"
              "\t\tjumpTable = getCupDataJumpTable(10, id);\n\t\tp = getCupDataJumpTableEntry(jumpTable, 4) + 2;\n\t}\n")
    s = G.rep(s, "\t\tif (id != 0x16) {\n", f"\t\tif (id != 0x16 && id != {MEGA}) {{\n")
    return G.rep(s, "\t\tsetTrigger(id + 15);\n", f"\t\tsetTrigger(id == {MEGA} ? {MEGA_WON} : id + 15);\n")


G.edit("src/main/utils2.c", utils2)
# loading / saving keeps the registration triggers only for a valid cup id
G.edit("src/main/main.c", lambda s: G.rep(s, "\tif ((pp < 0) || (pp >= 0x17)) {", f"\tif ((pp < 0) || (pp >= 0x{MEGA + 1:02x})) {{"))


# the cup's name ({1203} in the arena's lines) and its days
def script_common(s):
    s = G.rep(s, "char *TOURNAMENT_NAMES[23] = {", "char *TOURNAMENT_NAMES[24] = {")
    s = G.rep(s, "\tSTR_TOURNAMENT_NAME_BEETLE_CUP,\n};", "\tSTR_TOURNAMENT_NAME_BEETLE_CUP,\n\tSTR_TOURNAMENT_NAME_MEGA_CUP,\n};")
    # the schedule's one-letter label per cell (buildScheduleEntries: TOURNAMENT_GRADES[cup]; without a 24th entry
    # it read past the table and crashed opening the schedule, 2026-10-31); "U" for Ultra: M is the Mech Cup's
    s = G.rep(s, "char *TOURNAMENT_GRADES[23] = {", "char *TOURNAMENT_GRADES[24] = {")
    s = G.rep(s, "\tSTR_TOURNAMENT_GRADE_BT,\n#else\n", "\tSTR_TOURNAMENT_GRADE_BT,\n\tSTR_TOURNAMENT_GRADE_MEGA,\n#else\n")
    s = G.rep(s, "\tSTR_TOURNAMENT_GRADE_Q,\n#endif\n};", "\tSTR_TOURNAMENT_GRADE_Q,\n\tSTR_TOURNAMENT_GRADE_MEGA,\n#endif\n};")
    i, j = G.array_body(s, r"uint8_t TOURNAMENT_SCHEDULE\[180\] = \{")
    vals = [int(v, 16) for v in G.flat(s[i:j])]
    for d in (range(30) if daily else MEGA_DAYS):
        row = vals[d * 6:d * 6 + 6]
        if 0xff not in row:
            if not daily:
                sys.exit(f"schedule day {d} has no free slot")
            vals[d * 6 + 5] = MEGA   # --daily: a full day's last cup gives way
            continue
        vals[d * 6 + row.index(0xff)] = MEGA
    body = "\n" + "".join("\t" + ", ".join(f"0x{v:02x}" for v in vals[k:k + 8]) + ",\n" for k in range(0, 180, 8))
    return s[:i] + body + s[j:]


G.edit("src/main/script_common.c", script_common)
G.edit("text/main/script_common.yaml", lambda s: G.rep(G.rep(
    s, "    STR_TOURNAMENT_NAME_BEETLE_CUP:\n      ja: ビートルカップ\n      en_us: Beetle Cup\n",
    "    STR_TOURNAMENT_NAME_BEETLE_CUP:\n      ja: ビートルカップ\n      en_us: Beetle Cup\n"
    "    STR_TOURNAMENT_NAME_MEGA_CUP:\n      ja: メガカップ\n      en_us: Mega Cup\n"),
    "    STR_TOURNAMENT_GRADE_BT:\n      ja: ＢＴ\n      en_us: NULL\n      en_eu: BT\n",
    "    STR_TOURNAMENT_GRADE_BT:\n      ja: ＢＴ\n      en_us: NULL\n      en_eu: BT\n"
    "    STR_TOURNAMENT_GRADE_MEGA:\n      ja: ＭＧ\n      en_us: U\n      en_eu: MG\n"))


# the arena (STD overlay): the cup's grade picture (Grade S's) and opponent base stats; the line-up kept as it is
# (retail swaps MetalEtemon, Gigadramon and MegaSeadramon for Etemon, Megadramon and Digitamamon)
def std_setup(s):
    s = G.rep(s, "\t0x00fa, 0x00fa, 0x00fa, 0x00fa, 0x00fa, 0x00fa, 0x015e, 0x0000,\n};",
              f"\t0x00fa, 0x00fa, 0x00fa, 0x00fa, 0x00fa, 0x00fa, 0x015e, 0x{MEGA_BASE:04x},\n}};")
    s = G.rep(s, "char *STD_GRADES[23] = {", "char *STD_GRADES[24] = {")
    i, j = G.array_body(s, r"char \*STD_GRADES\[24\] = \{")
    s = s[:i] + s[i:j].rstrip() + "\n\tSTD_PATH_GRADE_STDDAT_GRADE_GRADES_TIM, /* dw12 G12: the Mega Cup */\n" + s[j:]
    # STD_initializeOpponent runs before each match with slot = the round (0-2): the Mega Cup's opponents get ROUND_MAX
    # random stats at 999 (HP / MP 9999) and the others Grade S's 750 +-30 % (HP / MP x10), kept below 950 (user:
    # MetalEtemon had 999 in all but one; "1 999 for first battle, then 2 999 for second, then 999 in 4 stats in the final")
    s = G.rep(s, "\tif (stats->base.mp >= 0x2710) {\n\t\tstats->base.mp = 0x270f;\n\t}\n",
              "\tif (stats->base.mp >= 0x2710) {\n\t\tstats->base.mp = 0x270f;\n\t}\n"
              f"\tif (tier == {MEGA}) {{   /* dw12 G12: the Mega Cup's rounds */\n"
              "\t\tint16_t *pick[6];\n\t\tint32_t k;\n\t\tint32_t v;\n\t\tint32_t left;\n"
              "\t\tpick[0] = &stats->base.hp;\n\t\tpick[1] = &stats->base.mp;\n\t\tpick[2] = &stats->base.off;\n"
              "\t\tpick[3] = &stats->base.def;\n\t\tpick[4] = &stats->base.speed;\n\t\tpick[5] = &stats->base.brain;\n"
              "\t\tfor (k = 0; k < 6; k++) {\n"
              f"\t\t\tv = {ROUND_BASE} * (130 - randomLimit(61)) / 100;\n"
              f"\t\t\tif (v > {ROUND_CAP}) {{\n\t\t\t\tv = {ROUND_CAP};\n\t\t\t}}\n"
              "\t\t\t*pick[k] = k < 2 ? v * 10 : v;\n\t\t}\n"
              f"\t\tleft = slot == 0 ? {ROUND_MAX[0]} : (slot == 1 ? {ROUND_MAX[1]} : {ROUND_MAX[2]});\n"
              "\t\twhile (left > 0) {\n\t\t\tk = randomLimit(6);\n"
              "\t\t\tif (*pick[k] != (k < 2 ? 9999 : 999)) {\n\t\t\t\t*pick[k] = k < 2 ? 9999 : 999;\n\t\t\t\tleft--;\n\t\t\t}\n"
              "\t\t}\n\t}\n")
    return G.rep(s, "\tfor (n = 1; n < 8; n++) {\n\t\tif (arg[n] == 0x40) {",
                 f"\tfor (n = 1; n < 8 && arg[0] != {MEGA}; n++) {{\n\t\tif (arg[n] == 0x40) {{")


G.edit("src/std/std_setup.c", std_setup)

# the bracket's icons, sprite palettes, projectile icons and (JP only) katakana names are tables for types 0-111; a type past that
# (Machinedramon 115, the enemy copies 112-179, the new Digimon) read beyond them. dw12StdTile gives such a type the
# icon of a look-alike: an enemy copy its partner twin's, Machinedramon Megadramon's, a new Digimon its template's
# (ORIGINAL_DIGIMON_TYPES). Own icons for the new Digimon are a later step.
names_yaml = (G.root / "text/main/main.yaml").read_text(encoding="utf-8")
part = names_yaml[names_yaml.index("DIGIMON_NAMES:\n"):]
end = re.search(r"\n\S", part)
part = part[:end.start()] if end else part
en = [(re.search(r"en_us: (.*)", e).group(1).strip() if re.search(r"en_us: (.*)", e) else "")
      for e in re.split(r"\n    - ", part)[1:]]
LOOKALIKE = {115: 54}   # Machinedramon -> Megadramon
twin = []
for t in range(112, 180):
    if t in LOOKALIKE:
        twin.append(LOOKALIKE[t])
        continue
    same = [k for k in range(1, 112) if en[k] and en[k] == en[t]]
    twin.append(same[0] if same else 54)
STD_FN = f"""/* dw12 G12: the bracket tables (icons, sprite palettes, names) cover types 0-111 only */
extern int16_t ORIGINAL_DIGIMON_TYPES[];
uint8_t DW12_STD_TWIN[68] = {{ {c_bytes(twin)} }};

int32_t dw12StdTile(int32_t type)
{{
	if (type < 112) {{
		return type;
	}}
	if (type < 180) {{
		return DW12_STD_TWIN[type - 112];
	}}
	type = ORIGINAL_DIGIMON_TYPES[type];
	return type > 0 && type < 112 ? type : 54;
}}

"""


def std_main(s):
    s = G.rep(s, "void STD_renderBracketGlyph(int16_t x, int16_t y, uint8_t n, int32_t layer)\n{",
              STD_FN + "void STD_renderBracketGlyph(int16_t x, int16_t y, uint8_t n, int32_t layer)\n{")
    s = G.rep(s, "\ttile = PARTICIPANT_TYPES[id];\n", "\ttile = dw12StdTile(PARTICIPANT_TYPES[id]);\n")
    s = G.rsub(s, r"STD_INTRO_DIGIMON_NAMES\[ENTITY_TABLE\[id\]->type\]",
               "STD_INTRO_DIGIMON_NAMES[dw12StdTile(ENTITY_TABLE[id]->type)]", 3)
    s = G.rsub(s, r"STD_INTRO_DIGIMON_NAMES\[PARTICIPANT_TYPES\[i\]\]",
               "STD_INTRO_DIGIMON_NAMES[dw12StdTile(PARTICIPANT_TYPES[i])]", 5)
    s = G.rsub(s, r"STD_BRACKET_PROJECTILE_ICONS\[PARTICIPANT_TYPES\[id\]\]",   # the bracket's projectile icons
               "STD_BRACKET_PROJECTILE_ICONS[dw12StdTile(PARTICIPANT_TYPES[id])]", 4)
    return G.rep(s, "void STD_renderIntroName(int32_t id);\n",
                 "void STD_renderIntroName(int32_t id);\nint32_t dw12StdTile(int32_t type);\n")


G.edit("src/std/std_main.c", std_main)
print(f"G12 Mega Cup: cup {MEGA}, opponents {POOL} (7 drawn), entrants {ENTRANTS}, opens with trigger {BEATEN_GAME}, "
      f"won -> trigger {MEGA_WON}, days {'all (--daily: today open all day)' if daily else list(MEGA_DAYS)}, "
      f"stats per round {ROUND_BASE} +-30 % (<= {ROUND_CAP}) with {ROUND_MAX} at 999; new Digimon in the retail cups: "
      + "; ".join(rows))
