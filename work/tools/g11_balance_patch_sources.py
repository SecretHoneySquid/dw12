# G11: battle balance in BTL_calculateDamage (a partner Mega at Offense 999 deals x1.10 and at Defense 999 takes
# x0.90, the final boss DIAX deals x1.20, optional per-boss and per-screen factors), the final boss's techniques
# anchored at his claw when an effect has no row for him, the enemy HP number in 5 digits from 10000, and the Battle
# Tower's stat rewards (x10, HP and MP x100) and technique learning (at least 25 %): battle_ui_c; and the opponents'
# speed in the hit roll (--enemy-speed, default 80 %).
#   python g11_balance_patch_sources.py <dw1 decomp root> <species.json> [--mega T,T,...] [--gain 110] [--guard 90]
#          [--boss TYPE:PERCENT] [--boss-guard TYPE:PERCENT] [--screen-boss SCREEN:TYPE:PERCENT]
#          [--anchor TYPE:BONE[:X:Y:Z] | --anchor none] [--enemy-speed PERCENT] [--off]
# The user's design (2026-10-27): Megas the player raised get a little edge once their stat reaches the cap, and the
# final boss hits harder. Defaults: Megas HerculesKabuterimon (retail type 60) and the mod's SaberLeomon, WarGreymon
# and Diaboromon (SABR, WARG, DIAB; their types from species.json's order, 181 + index), only as the partner
# (ENTITY_TABLE[1]); Megadramon (an Ultimate), the enemy Machinedramon and the boss DIAX are not partner Megas; the
# boss DIAX (type from species.json too) x1.20. --boss-guard TYPE:PERCENT: an enemy of TYPE takes PERCENT of each hit
# (default DIAX:90; "-1:100" none); --screen-boss SCREEN:TYPE:PERCENT: TYPE deals PERCENT on map screen SCREEN only
# (default 242:70:55: the Rift Chamber's WaruMonzaemon, whose record is at the caps there; Toy Town's on screen 151
# stays retail; "-1:-1:100" none). The 2026-10-27 tuning (the user: "how about we win with about 5 items"; NOTES
# §30.65): a maxed WarGreymon beats Diaboromon (15000 HP) with about 5 items, a maxed MetalGreymon WaruMonzaemon with
# about 3 Large Recoveries. --off builds the hook with every factor 100 (for comparison runs).
# Where: BTL_calculateDamage (btl/battle_main.c) works out a hit's damage from attacker->stats.base.off and
# defender->stats.base.def (the battle's values: buff techs raise them up to 999, BTL_buffStats) and the move; the
# factors apply to its result, after the finisher and random factors and before its own clamps (at least 1, at most
# 9999), rounding down (integer x * percent / 100). Every hit of a technique or a finisher goes through it, and a
# guarded melee hit's chip damage too (BTL_tickAttackHits takes 10-30 % of it); poison ticks (max HP %) and script
# damage (script_interp.c) do not. The factors live in main (item.c's end: always loaded) and BTL only gets one call,
# so the battle overlay grows by a few bytes (BTL_REL.BIN must keep its retail sector count).
# --anchor (default DIAX's type, bone 10: his right claw): a technique's effect script starts with
# BTL_checkTechCompatibility (btl/battle_effect.c), which looks the attacker's template type (getOriginalType: 26,
# SkullGreymon, for DIAB and DIAX) up in the effect's list of {type, bone, x, y, z} rows; with no row the technique is
# cancelled (EFE_ACTIVE_SECTION -1: the animation plays, nothing happens). Poison Claw's list has no 26. For the
# anchor's own type (the entity's real type, not the template's: SkullGreymon and DIAB keep their lists as they are)
# a missing row falls back to the anchor's bone and offset instead. DW12_TECH_ANCHOR's first value can be poked to -2
# to see the retail behaviour without a rebuild. --anchor none leaves the function retail.
# --enemy-speed (the user, 2026-11-10, on missing fast opponents: "opponents speed is penaltied invisibly by 20%"):
# the hit roll (BTL_calculateHitChance, btl/battle_main.c: field, story and Battle Tower fights; STD's copy,
# std/std_main.c STD_applyPartnerStatsToFighter: tournaments and the Mega Cup) is accuracy - accuracy / 2 x (defender
# speed - attacker speed / 10) / 999, that term x 1.2 against a defender in its battle stance (NOTES §30.86); every
# fighter there that is not the partner (ENTITY_TABLE[1]) counts with PERCENT of its speed, as defender and as
# attacker. The stat itself, its display and everything else that reads speed stay. Battle Mode (VS: two players'
# Digimon) is left retail. DW12_ENEMY_HIT_SPEED can be poked to 100 to compare without a rebuild.
# The enemy HP number over each enemy's bar (BTL_renderEnemyHPBars: drawEntityText with 4 digits, a 4-entry digit
# buffer) becomes dw12DrawEnemyHP (utils2.c's end): the same digits in a 5-digit field 7 pixels further left, so
# values under 10000 sit exactly where they did (leading zeros are not drawn) and 15000 shows in full.
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

FIRST_TYPE = 181
RETAIL_MEGAS = {"HERCULESKABUTERIMON": 60}
MOD_MEGAS = ("SABR", "WARG", "DIAB")
BOSS = "DIAX"
BOSS_CLAW = 10   # DIAX's right claw (his skeleton: work/out/species/DIAX)


def opt(a, k, d):
    return a[a.index(k) + 1] if k in a else d


a = sys.argv[1:]
G.root = Path(a[0])
cfg = json.loads(Path(a[1]).read_text(encoding="utf-8"))
stems = [sp["stem"] for sp in cfg["species"]]
types = {s: FIRST_TYPE + i for i, s in enumerate(stems)}
default_megas = list(RETAIL_MEGAS.values()) + [types[s] for s in MOD_MEGAS if s in types]
megas = [int(x, 0) for x in opt(a, "--mega", ",".join(map(str, default_megas))).split(",")]
gain, guard = int(opt(a, "--gain", "110")), int(opt(a, "--guard", "90"))
boss_type, boss_pct = (int(x, 0) for x in opt(a, "--boss", f"{types.get(BOSS, 206)}:120").split(":"))
bguard_type, bguard_pct = (int(x, 0) for x in opt(a, "--boss-guard", f"{types.get(BOSS, 206)}:90").split(":"))
scr_screen, scr_type, scr_pct = (int(x, 0) for x in opt(a, "--screen-boss", "242:70:55").split(":"))
anchor = opt(a, "--anchor", f"{types.get(BOSS, 206)}:{BOSS_CLAW}")
anchor = None if anchor == "none" else [int(x, 0) for x in anchor.split(":")]
if anchor is not None:
    anchor = (anchor + [0, 0, 0])[:5]
enemy_speed = int(opt(a, "--enemy-speed", "80"))
if "--off" in a:
    gain = guard = boss_pct = bguard_pct = scr_pct = enemy_speed = 100

CODE = f"""
/* dw12 G11 (work/tools/g11_balance_patch_sources.py): the battle balance BTL_calculateDamage applies to its result.
   A partner Mega (types below, only as ENTITY_TABLE[1]) at Offense 999 deals {gain} %, at Defense 999 takes {guard} %;
   the final boss (type {boss_type}) deals {boss_pct} %; DW12_BALANCE_X: an enemy of type [0] takes [1] %, type [3] deals
   [4] % on map screen [2] (-1: none). The stats are the ones the damage formula reads (stats.base: the battle's
   values). Rounds down; a hit that did damage keeps at least 1. */
extern uint8_t CURRENT_SCREEN;
int16_t DW12_BALANCE_MEGAS[{len(megas)}] = {{ {", ".join(str(t) for t in megas)} }};
int32_t DW12_BALANCE[4] = {{ {gain}, {guard}, {boss_type}, {boss_pct} }}; /* initialized: new .bss is dropped (G7) */
int32_t DW12_BALANCE_X[5] = {{ {bguard_type}, {bguard_pct}, {scr_screen}, {scr_type}, {scr_pct} }};
int32_t dw12IsBalanceMega(int32_t type);
int32_t dw12BalanceDamage(DigimonEntity *attacker, DigimonEntity *defender, int32_t dmg);

int32_t dw12IsBalanceMega(int32_t type)
{{
	int32_t i;

	for (i = 0; i < {len(megas)}; i++) {{
		if (DW12_BALANCE_MEGAS[i] == type) {{
			return 1;
		}}
	}}
	return 0;
}}

int32_t dw12BalanceDamage(DigimonEntity *attacker, DigimonEntity *defender, int32_t dmg)
{{
	if (dmg <= 0) {{
		return dmg;
	}}
	if ((Entity *)attacker == ENTITY_TABLE[1] && attacker->stats.base.off >= 999 &&
	    dw12IsBalanceMega(attacker->entity.type)) {{
		dmg = dmg * DW12_BALANCE[0] / 100;
	}}
	if ((Entity *)defender == ENTITY_TABLE[1] && defender->stats.base.def >= 999 &&
	    dw12IsBalanceMega(defender->entity.type)) {{
		dmg = dmg * DW12_BALANCE[1] / 100;
	}}
	if (attacker->entity.type == DW12_BALANCE[2]) {{
		dmg = dmg * DW12_BALANCE[3] / 100;
	}}
	if ((Entity *)defender != ENTITY_TABLE[1] && defender->entity.type == DW12_BALANCE_X[0]) {{
		dmg = dmg * DW12_BALANCE_X[1] / 100;
	}}
	if (CURRENT_SCREEN == DW12_BALANCE_X[2] && attacker->entity.type == DW12_BALANCE_X[3]) {{
		dmg = dmg * DW12_BALANCE_X[4] / 100;
	}}
	if (dmg < 1) {{
		dmg = 1;
	}}
	return dmg;
}}

/* dw12 G11: the speed the hit roll uses: an opponent's (not ENTITY_TABLE[1]) at {enemy_speed} % (the user, 2026-11-10) */
int32_t DW12_ENEMY_HIT_SPEED = {enemy_speed};
int32_t dw12HitSpeed(DigimonEntity *d);

int32_t dw12HitSpeed(DigimonEntity *d)
{{
	if ((Entity *)d == ENTITY_TABLE[1]) {{
		return d->stats.base.speed;
	}}
	return d->stats.base.speed * DW12_ENEMY_HIT_SPEED / 100;
}}
"""

if anchor is not None:
    CODE += f"""
/* dw12 G11: a technique effect with no row for type {anchor[0]} (BTL_checkTechCompatibility) uses this one instead of
   being cancelled: {{ type, bone, x, y, z }} (EfeTechBoneOffset); poke the type to -2 for the retail behaviour. */
int16_t DW12_TECH_ANCHOR[5] = {{ {", ".join(str(v) for v in anchor)} }};
void *dw12TechAnchor(int32_t type, void *entry);

void *dw12TechAnchor(int32_t type, void *entry)
{{
	if (type == DW12_TECH_ANCHOR[0]) {{
		return DW12_TECH_ANCHOR;
	}}
	return entry;
}}
"""

HP_CODE = """
/* dw12 G11 (work/tools/g11_balance_patch_sources.py): the enemy HP number over its bar, drawEntityText's digits in a
   5-digit field (a 6-entry buffer: drawEntityText has 4) 7 pixels further left, so values under 10000 land where the
   4-digit field put them (no leading zeros) and 10000-32767 show in full. */
void dw12DrawEnemyHP(int32_t x, int32_t y, int32_t value);

void dw12DrawEnemyHP(int32_t x, int32_t y, int32_t value)
{
	POLY_FT4 *prim;
	int32_t i;
	int32_t count;
	int32_t buf[6];

	prim = (POLY_FT4 *)GsGetWorkBase();

	convertValueToDigits(5, value, &count, buf);

	for (i = count - 1; i >= 0; i--) {
		setEntityTextDigit(prim, 256, 484);
		setRGB0(prim, TEXT_COLORS[0].r, TEXT_COLORS[0].g, TEXT_COLORS[0].b);
		setUVDataPolyFT4(prim, buf[i] * 8, 0xb7, 8, 8);
		setPosDataPolyFT4(prim, x - 7 + ((4 - i) * 7), y, 8, 8);
		AddPrim(ACTIVE_ORDERING_TABLE->org + 7, prim++);
	}

	GsSetWorkBase((PACKET *)prim);
}
"""


HIT_ROLL = "(defender->stats.base.speed - (attacker->stats.base.speed / 10)) / 999;\n"
HIT_ROLL_NEW = "(dw12HitSpeed(defender) - (dw12HitSpeed(attacker) / 10)) / 999; /* dw12 G11: opponents' speed */\n"


def battle_main_c(s):
    s = G.rep(s, "int32_t BTL_calculateDamage(DigimonEntity *attacker, DigimonEntity *defender, int16_t move);\n",
              "int32_t BTL_calculateDamage(DigimonEntity *attacker, DigimonEntity *defender, int16_t move);\n"
              "int32_t dw12BalanceDamage(DigimonEntity *attacker, DigimonEntity *defender, int32_t dmg); /* dw12 G11 (item.c) */\n"
              "int32_t dw12HitSpeed(DigimonEntity *d); /* dw12 G11 (item.c) */\n"
              "void dw12DrawEnemyHP(int32_t x, int32_t y, int32_t value); /* dw12 G11 (utils2.c) */\n")
    s = G.rep(s, "\tx = MOVE_DATA[move].accuracy / 2 * " + HIT_ROLL, "\tx = MOVE_DATA[move].accuracy / 2 * " + HIT_ROLL_NEW)
    s = G.rep(s, "\t\tdrawEntityText(0, 4, x + 0x21, y - 9, stats->current.currentHP, 7);\n",
              "\t\tdw12DrawEnemyHP(x + 0x21, y - 9, stats->current.currentHP); /* dw12 G11: 5 digits from 10000 */\n")
    return G.rep(s, "\t\tdmg = dmg * (randomLimit(0x15) + 0x5a) / 100;\n\t}\n\tif (dmg <= 0) {\n\t\tdmg = 1;\n\t}\n"
                    "\tif (dmg >= 10000) {\n\t\tdmg = 9999;\n\t}\n\treturn dmg;\n}\n",
                 "\t\tdmg = dmg * (randomLimit(0x15) + 0x5a) / 100;\n\t}\n"
                 "\tdmg = dw12BalanceDamage(attacker, defender, dmg); /* dw12 G11: Megas at the caps, the final boss */\n"
                 "\tif (dmg <= 0) {\n\t\tdmg = 1;\n\t}\n"
                 "\tif (dmg >= 10000) {\n\t\tdmg = 9999;\n\t}\n\treturn dmg;\n}\n")


def battle_effect_c(s):
    s = G.rep(s, "void BTL_checkTechCompatibility(void);\n",
              "void BTL_checkTechCompatibility(void);\nvoid *dw12TechAnchor(int32_t type, void *entry); /* dw12 G11 (item.c) */\n")
    return G.rep(s, "\twhile (entry->type != type) {\n\t\tif (entry->type < 0) {\n"
                    "\t\t\tEFE_ACTIVE_SECTION = -1;\n\t\t\tEFE_SCRIPT_PTR = NULL;\n\t\t\tbreak;\n\t\t}\n",
                 "\twhile (entry->type != type) {\n\t\tif (entry->type < 0) {\n"
                 "\t\t\t/* dw12 G11: the final boss's own anchor when the effect has no row for him */\n"
                 "\t\t\tentry = (EfeTechBoneOffset *)dw12TechAnchor(EFE_SCRIPT_CONTEXT->sourceEntity->type, entry);\n"
                 "\t\t\tif (entry->type < 0) {\n\t\t\t\tEFE_ACTIVE_SECTION = -1;\n\t\t\t\tEFE_SCRIPT_PTR = NULL;\n\t\t\t}\n"
                 "\t\t\tbreak;\n\t\t}\n")


TOWER_SCREEN = 241   # the Battle Tower's ring (BTOWER; its floors' arena versions are the same screen)


def battle_ui_c(s):
    """The Battle Tower's stat rewards (the user, 2026-10-28: "the stats received when clearing the battle tower should
    be 10x ... 10 in each, but 100 in hp and mp"): battleStatsGainsAndDrops' gains (one point or so a stat, by the
    strongest enemy's stat against the partner's, else a chance by the fight's events) times 10, HP and MP times 100,
    for fights on the tower's screen only. The results box shows them in 3 digits there (2 cut 100 to '10'), and
    the count-up into the stats takes 10 at a time while 20 or more are left (one at a time, 240 ticks of its sound
    for a floor's +100 / +100 / +10 x 4; other battles' gains stay under 20, so they count as before)."""
    s = G.rep(s, "\t\tif (randomLimit(100) < chance) {\n\t\t\tSTATS_GAINS[i] = 1;\n\t\t}\n\t}\n\n\tfor (i = 0; i < 3; i++) {\n",
              "\t\tif (randomLimit(100) < chance) {\n\t\t\tSTATS_GAINS[i] = 1;\n\t\t}\n\t}\n\n"
              f"\tif (CURRENT_SCREEN == {TOWER_SCREEN}) {{   /* dw12 G11: the Battle Tower's rewards x10, HP and MP x100 */\n"
              "\t\tfor (i = 0; i < 6; i++) {\n\t\t\tSTATS_GAINS[i] *= (i < 2) ? 100 : 10;\n\t\t}\n\t}\n\n"
              "\tfor (i = 0; i < 3; i++) {\n")
    s = G.rep(s, "\t\t\tplaySound(0, 0x16);\n\t\t\tSTATS_GAINS[i]--;\n\t\t\tINITIAL_COMBAT_STATS[0][i] += 1;\n",
              "\t\t\tplaySound(0, 0x16);\n"
              "\t\t\t{   /* dw12 G11: 10 at a time while 20 or more are left (the Battle Tower's big rewards) */\n"
              "\t\t\t\tint32_t step = (STATS_GAINS[i] >= 20) ? 10 : 1;\n\n"
              "\t\t\t\tSTATS_GAINS[i] -= step;\n\t\t\t\tINITIAL_COMBAT_STATS[0][i] += step;\n\t\t\t}\n")
    s = G.rep(s, "\t\t\t     2, STATS_GAINS[i], 6 - depth);\n",
              f"\t\t\t     (CURRENT_SCREEN == {TOWER_SCREEN}) ? 3 : 2, STATS_GAINS[i], 6 - depth);   /* dw12 G11 */\n")
    # learning a technique an enemy used (battleMoveLearning: MOVE_LEARN_CHANCES[move][which of the partner's three
    # specialties it is], 9-40 % / 6-30 % / 0-22 %): in the tower at least 25 % (the user, 2026-10-28: "There should
    # also be a larger chance of learning moves in the tower ... Let's make it 25%"); 0 (never that way) stays 0
    s = G.rep(s, "\tuint8_t foundIdx;\n\tint32_t j;\n\tint16_t moveId;\n",
              "\tuint8_t foundIdx;\n\tint32_t j;\n\tint16_t moveId;\n\tint32_t chance;   /* dw12 G11 */\n")
    return G.rep(s, "\t\tif (MOVE_LEARN_CHANCES[moveId][foundIdx] > randomLimit(100)) {\n",
                 "\t\tchance = MOVE_LEARN_CHANCES[moveId][foundIdx];\n"
                 f"\t\tif (CURRENT_SCREEN == {TOWER_SCREEN} && chance != 0 && chance < 25) {{   /* dw12 G11: the Battle Tower */\n"
                 "\t\t\tchance = 25;\n\t\t}\n"
                 "\t\tif (chance > randomLimit(100)) {\n")


def std_main_c(s):
    s = G.rep(s, "int32_t STD_calculateDamage(DigimonEntity *attacker, DigimonEntity *defender, int16_t move);\n",
              "int32_t STD_calculateDamage(DigimonEntity *attacker, DigimonEntity *defender, int16_t move);\n"
              "int32_t dw12HitSpeed(DigimonEntity *d); /* dw12 G11 (item.c) */\n")
    return G.rep(s, "\tx = (MOVE_DATA[move].accuracy / 2) * " + HIT_ROLL, "\tx = (MOVE_DATA[move].accuracy / 2) * " + HIT_ROLL_NEW)


G.edit("src/btl/battle_main.c", battle_main_c)
G.edit("src/std/std_main.c", std_main_c)
G.edit("src/main/battle_ui.c", battle_ui_c)
if anchor is not None:
    G.edit("src/btl/battle_effect.c", battle_effect_c)
G.edit("src/main/item.c", lambda s: s.rstrip("\n") + "\n" + CODE)
G.edit("src/main/utils2.c", lambda s: s.rstrip("\n") + "\n" + HP_CODE)
names = {v: k for k, v in types.items()}
listed = ", ".join("%d (%s)" % (t, names.get(t, "retail")) for t in megas)
print(f"G11 balance: Megas {listed} as the partner: Off 999 -> {gain} %, Def 999 -> {guard} % taken; "
      f"type {boss_type} ({names.get(boss_type, '?')}) deals {boss_pct} %"
      + (f"; type {bguard_type} takes {bguard_pct} %" if bguard_type >= 0 else "")
      + (f"; type {scr_type} deals {scr_pct} % on screen {scr_screen}" if scr_screen >= 0 else "")
      + (f"; techniques without a row for type {anchor[0]}: bone {anchor[1]} ({anchor[2]}, {anchor[3]}, {anchor[4]})"
         if anchor else "") + "; enemy HP in 5 digits; Battle Tower stat rewards x10, HP and MP x100, techniques learned at 25 % or more"
      + f"; opponents' speed in the hit roll {enemy_speed} %")
