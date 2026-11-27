# G16: a finisher that heals its user instead of hitting (species.json "finisher_heal": Seraphimon's Hand of Fate).
#   python g16_heal_finisher_patch_sources.py <dw1 decomp root> <species.json>
# The user (2026-11-18): "0x1C should be utilized in his ult animation imo. he jumps up and flashes, and heals himself
# fully both hp and mp"; asked whether it should still hit the player's Digimon: "why would he hit himself with his
# ult? He hsould just heal lol". His finisher animation (slot 0x35) is his own jump (dw1_sera_fixes.py); this is the
# game side. How a finisher runs (games/dw1, read 2026-11-18; the arena std_main.c, the field battle_main.c and Battle
# Mode vs_main.c / vs_combat.c are the same code):
#   - An opponent's finisher is stats.base.moves[3] (arena: std_setup.c, the first tech 0x3A-0x70 in the type's move
#     list: Seraphimon's Hand of Fate 0x52, slot 0x35). The AI (STD_tickEnemyAI) queues it as soon as the fighter is
#     free and its gauge is full (finisherProgress == finisherGoal, 3000 - speed; +1 a tick, +4 % after each of its
#     attacks, +6 % for each hit it takes, +8 % for each it lands), then STD_startQueuedMove holds frame 0 of the
#     slot for 80 ticks under the finisher aura with every other fighter's AI stopped (NO_AI_FLAG), restarts the
#     slot and calls STD_setupMoveExecution, which starts the tech's effect script (STD_startEFE(effectSlot[3])). The
#     script makes the attack objects whose hits deal the damage (STD_tickAttackHits -> STD_calculateDamage ->
#     hpDamageBuffer); the move ends with its animation (STD_tickFighterAction). A hit on the user cancels it.
#   - Here: for a type listed in species.json "finisher_heal", {STD,BTL,VS} setup skips the effect script for its
#     finisher (no shot, no attack object: no damage to anyone) and each tick of its attack ({STD,BTL}_tickAttackState,
#     VS__tickDigimonAttacking) calls dw12HealFinisherTick: on the finisher animation's frame `tick` + 1 (stream frames
#     count from 1; `tick` is the pose's 0-based tick in the frames file) it flashes the screen white (fadeFromWhite,
#     the game's own white fade: scripts use it), adds the healing items' sparkles (addHealingParticleEffect) and green
#     +HP / +MP numbers (addEntityText colour 0xB, icons 1 / 2, as a Double Floppy in battle), and sets HP and MP to
#     their maximums with nothing pending (hpDamageBuffer / mpDamageBuffer 0: the bars show it at once). Every other
#     type, Angemon's Hand of Fate included, runs as before (the checks are by entity type).
# The functions live in main (src/main/btl.c, as G14's camera: STD_REL.BIN has a few hundred bytes left in its retail
# sectors); the overlays get a call each.
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

a = sys.argv[1:]
if len(a) != 2:
    sys.exit("usage: g16_heal_finisher_patch_sources.py <dw1 decomp root> <species.json>")
G.root = Path(a[0])
species = json.loads(Path(a[1]).read_text(encoding="utf-8"))["species"]
rows = []
for i, sp in enumerate(species):
    fh = sp.get("finisher_heal")
    if not fh:
        continue
    tick, flash = int(fh["tick"]), int(fh.get("flash", 12))
    if not (0 <= tick < 0x7FFF and 1 <= flash <= 60):
        sys.exit(f"{sp['stem']}: finisher_heal tick {tick} / flash {flash} out of range")
    rows.append((181 + i, tick + 1, flash, sp["stem"]))
if not rows:
    sys.exit("G16: no species.json entry has finisher_heal")

table = "".join(f"\t{{ {t}, {f}, {fl} }},   /* {stem} */\n" for t, f, fl, stem in rows)
CODE = f"""
/* dw12 G16 (work/tools/g16_heal_finisher_patch_sources.py): finishers that heal their user instead of hitting
   (species.json "finisher_heal"). Per type: the type, the frame of its finisher animation (anim.animFrame, from 1)
   on which it heals, the white flash's length in frames. */
static const int16_t DW12_HEAL_FINISHERS[{len(rows)}][3] = {{
{table}}};
static int16_t DW12_HEAL_LAST_FRAME[4];   /* per fighter: the frame seen last tick (a held frame heals once) */

void fadeFromWhite(int16_t frames);
int32_t addHealingParticleEffect(Entity *entity, int32_t hasParticle2);
void addEntityText(Entity *entity, int16_t slotId, int16_t color, int32_t value, uint8_t icon);
int32_t dw12HealFinisher(Entity *entity, int32_t tech);
void dw12HealFinisherTick(Entity *entity, int32_t id);

static const int16_t *dw12HealRow(Entity *entity)
{{
	int32_t i;

	for (i = 0; i < {len(rows)}; i++) {{
		if (entity->type == DW12_HEAL_FINISHERS[i][0]) {{
			return DW12_HEAL_FINISHERS[i];
		}}
	}}
	return NULL;
}}

/* 1: this is a heal type's finisher (no effect script: no shot, no damage) */
int32_t dw12HealFinisher(Entity *entity, int32_t tech)
{{
	return tech >= 0x3a && tech < 0x71 && dw12HealRow(entity) != NULL;
}}

/* Each tick of fighter `id`'s attack: on a heal type's finisher frame, the flash, the sparkles, the numbers, and HP
   and MP to their maximums. */
void dw12HealFinisherTick(Entity *entity, int32_t id)
{{
	const int16_t *row;
	DigimonEntity *d;
	FighterData *f;
	int32_t last;
	int32_t hp;
	int32_t mp;

	if (id < 0 || id >= 4) {{
		return;
	}}
	last = DW12_HEAL_LAST_FRAME[id];
	DW12_HEAL_LAST_FRAME[id] = entity->anim.animFrame;
	row = dw12HealRow(entity);
	if (row == NULL || entity->anim.animFrame != row[1] || last == row[1]) {{
		return;
	}}
	if (dw12HealFinisher(entity, entityGetTechFromAnim(entity, entity->anim.animId)) == 0) {{
		return;
	}}
	d = (DigimonEntity *)entity;
	f = &COMBAT_DATA_PTR->fighter[id];
	hp = d->stats.base.hp - (d->stats.current.currentHP - f->hpDamageBuffer);
	mp = d->stats.base.mp - (d->stats.current.currentMP - f->mpDamageBuffer);
	d->stats.current.currentHP = d->stats.base.hp;
	d->stats.current.currentMP = d->stats.base.mp;
	f->hpDamageBuffer = 0;
	f->mpDamageBuffer = 0;
	fadeFromWhite(row[2]);
	addHealingParticleEffect(entity, 1);
	if (hp > 0) {{
		addEntityText(entity, id, 0xb, hp, 1);
	}}
	if (mp > 0) {{
		addEntityText(entity, id, 0xb, mp, 2);
	}}
}}
"""

PROTO = ("int32_t dw12HealFinisher(Entity *entity, int32_t tech);   /* dw12 G16 (main, btl.c) */\n"
         "void dw12HealFinisherTick(Entity *entity, int32_t id);\n")
G.edit("src/main/btl.c", lambda s: s.rstrip("\n") + "\n" + CODE)


def setup(prefix):
    """The effect script's start in the move's setup: skipped for a heal finisher."""
    return lambda s: G.rep(s, f"\tif (i != 4) {{\n\t\tdigimon->stats.current.efeSubEffect = {prefix}_startEFE(fighter->effectSlot[i]);\n",
                           f"\tif (i != 4 && dw12HealFinisher(&digimon->entity, tech) == 0) {{   /* dw12 G16: a heal finisher "
                           f"has no effect script */\n\t\tdigimon->stats.current.efeSubEffect = {prefix}_startEFE(fighter->effectSlot[i]);\n")


def std_main(s):
    s = G.rep(s, "void STD_tickAttackState(Entity *entity, DigimonEntity *target, int32_t id);\n",
              "void STD_tickAttackState(Entity *entity, DigimonEntity *target, int32_t id);\n" + PROTO)
    s = setup("STD")(s)
    return G.rep(s, "void STD_tickAttackState(Entity *entity, DigimonEntity *target, int32_t id)\n{\n\tint32_t i;\n"
                    "\tEntity *other;\n\n",
                 "void STD_tickAttackState(Entity *entity, DigimonEntity *target, int32_t id)\n{\n\tint32_t i;\n"
                 "\tEntity *other;\n\n\tdw12HealFinisherTick(entity, id);   /* dw12 G16 */\n")


def battle_main(s):
    s = G.rep(s, "void BTL_tickAttackState(Entity *entity, DigimonEntity *target, int32_t id);\n",
              "void BTL_tickAttackState(Entity *entity, DigimonEntity *target, int32_t id);\n" + PROTO)
    s = setup("BTL")(s)
    return G.rep(s, "void BTL_tickAttackState(Entity *entity, DigimonEntity *target, int32_t id)\n{\n\tint32_t i;\n"
                    "\tEntity *other;\n\n",
                 "void BTL_tickAttackState(Entity *entity, DigimonEntity *target, int32_t id)\n{\n\tint32_t i;\n"
                 "\tEntity *other;\n\n\tdw12HealFinisherTick(entity, id);   /* dw12 G16 */\n")


def vs_main(s):
    s = G.rep(s, "int32_t VS_startEFE(int32_t script);\n", "int32_t VS_startEFE(int32_t script);\n" + PROTO)
    return setup("VS")(s)


def vs_combat(s):
    s = G.rep(s, "void VS__tickDigimonAttackingLogic(int32_t fighterId);\n",
              "void VS__tickDigimonAttackingLogic(int32_t fighterId);\n" + PROTO)
    return G.rep(s, "void VS__tickDigimonAttacking(Entity *entity, DigimonEntity *target,\n"
                    "                              int32_t fighterId)\n{\n\tlong i;\n\tEntity *other;\n\n",
                 "void VS__tickDigimonAttacking(Entity *entity, DigimonEntity *target,\n"
                 "                              int32_t fighterId)\n{\n\tlong i;\n\tEntity *other;\n\n"
                 "\tdw12HealFinisherTick(entity, fighterId);   /* dw12 G16 */\n")


G.edit("src/std/std_main.c", std_main)
G.edit("src/btl/battle_main.c", battle_main)
G.edit("src/vs/vs_main.c", vs_main)
G.edit("src/vs/vs_combat.c", vs_combat)
print("G16: heal finishers for " + ", ".join(f"{stem} (type {t}, frame {fr}, flash {fl})" for t, fr, fl, stem in rows))
