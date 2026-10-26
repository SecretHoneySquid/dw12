# G10: Tsumemon's line in the game code: a Numemon that loses its last life leaves Tsumemon's secret egg (egg slot 5) one time in five, Tsumemon (Fresh) grows straight into Keramon (Rookie) with Botamon's hatch stats, and evolution requirements learn two flags (0x20: every part needed; 0x02: happiness below the value), and the evolution scene's shards stop at their scratch buffer's end (big models overran it).
#   python g10_line_patch_sources.py <dw1 decomp root> <species.json> [--chance PERCENT]
# Applies after G8 (g8_egg_patch_sources.py, g8_line_patch_sources.py) and G4 (requirement rows with these flags come
# from g4_patch_sources.py). Types come from species.json (stems TSUM, KERA; type = 181 + list position, as
# g3_patch_sources.py numbers them). --chance: the secret egg's odds in percent (default 20; a test build can use 100).
# The sixth egg's model, palette and shards in the hatch scene: g10_egg_patch_sources.py.
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

a = sys.argv[1:]
G.root = Path(a[0])
species = json.loads(Path(a[1]).read_text(encoding="utf-8"))["species"]
stems = [sp["stem"] for sp in species]
if "TSUM" not in stems or "KERA" not in stems:
    sys.exit("species.json lists no TSUM / KERA: nothing to do")
TSUM, KERA = 181 + stems.index("TSUM"), 181 + stems.index("KERA")
# "hidden" species (G11: the crater visions' egg, a Fresh on Botamon's rows) never grow: getFreshEvolutionTarget left
# their result unset (a garbage type) and zeroed the evolution timer
HIDDEN = [(181 + i, sp.get("name", sp["stem"])) for i, sp in enumerate(species) if sp.get("hidden")]
CHANCE = int(a[a.index("--chance") + 1]) if "--chance" in a else 20
NUMEMON = 11


def dooa_c(s):
    s = G.rsub(s, r"int16_t REINCARNATE_BABY_TYPE\[5\] = \{ ([^}]*) \};[^\n]*",
               rf"int16_t REINCARNATE_BABY_TYPE[6] = {{ \1, {TSUM} }}; /* dw12 G8: fifth egg; G10: sixth (never in the box) */",
               1)
    # no lives left: no egg box, the game picks. The partner is still the one that died (reincarnatePartner comes at
    # the hatch), so its type is known here.
    return G.rep(s, "\tif (partner->lives == 0) {\n\t\tsequence->eggSlot = rand() % 5;\n\t}\n",
                 "\tif (partner->lives == 0) {\n"
                 "\t\t/* dw12 G10: a Numemon that lost its last life leaves Tsumemon's secret egg (slot 5) */\n"
                 f"\t\tif (partner->digimonEntity.entity.type == {NUMEMON} && rand() % 100 < {CHANCE}) {{\n"
                 "\t\t\tsequence->eggSlot = 5;\n\t\t} else {\n\t\t\tsequence->eggSlot = rand() % 5;\n\t\t}\n\t}\n")


G.edit("include/dw/dooa.h", lambda s: G.rep(s, "extern int16_t REINCARNATE_BABY_TYPE[5];",
                                            "extern int16_t REINCARNATE_BABY_TYPE[6];"))
G.edit("src/dooa/dooa.c", dooa_c)


def evolution_c(s):
    for t, nm in HIDDEN:   # first, so the evolution timer (the real partner's, in a vision) is left alone
        s = G.rep(s, "int16_t getFreshEvolutionTarget(int32_t currentDigimon) {\n  int32_t result;\n",
                  "int16_t getFreshEvolutionTarget(int32_t currentDigimon) {\n  int32_t result;\n\n"
                  f"  if (currentDigimon == {t}) /* dw12 G11: {nm} (hidden) never grows */\n    return -1;\n")
    # Fresh -> next level is fixed per baby (getFreshEvolutionTarget); Tsumemon skips In-Training
    s = G.rep(s, "  if (currentDigimon == 0x2b)\n    result = 0x2c;\n",
              f"  if (currentDigimon == 0x2b)\n    result = 0x2c;\n  if (currentDigimon == {TSUM}) /* dw12 G10: Tsumemon, "
              f"straight to Keramon */\n    result = {KERA};\n")
    # requirement flags: 0x02 = happiness must be below the value (unhappy: the red face, happiness < 0),
    # 0x20 = care mistakes, weight, stats and the bonus are all needed (DW1 needs any three)
    s = G.rep(s, "  if (reqs->happiness != -1 && partner->happiness >= reqs->happiness)\n    isBonusFulfilled = 1;\n",
              "  if (reqs->happiness != -1 &&\n"
              "      ((reqs->flags & 0x02) ? partner->happiness < reqs->happiness /* dw12 G10: below */\n"
              "                            : partner->happiness >= reqs->happiness))\n    isBonusFulfilled = 1;\n")
    return G.rep(s, "  reqPoints += isBonusFulfilled;\n",
                 "  reqPoints += isBonusFulfilled;\n"
                 "  if ((reqs->flags & 0x20) && reqPoints < 4) /* dw12 G10: every part needed */\n    reqPoints = 0;\n")


G.edit("src/main/evolution.c", evolution_c)

# the evolution scene's shards copy each bone's vertices and primitive centres (6 B each) into a 5436 B scratch
# (EVL_D_80066274) that never rewinds during one evolution; the bone order table EVL_D_80067994 sits 484 B after it.
# The glTF Digimon (Keramon 1581 entries, the limit is 906) ran past both: garbage bones, a crash. A bone that no
# longer fits now vanishes without shards (the death scene's shards already check their buffer: DOOA).
G.edit("src/evl/evl.c", lambda s: G.rep(
    s, "\tif (slot == 30) {\n\t\treturn -1;\n\t}\n\n\tcalculateBoneMatrix(entity, bone, &m1);\n",
    "\tif (slot == 30) {\n\t\treturn -1;\n\t}\n"
    "\t/* dw12 G10: room left in the shard scratch (EVL_D_80066274, 5436 B; it never rewinds in one evolution) */\n"
    "\tif (out + (int32_t)(obj->vern + obj->primn) * (int32_t)sizeof(EvlModelVertex) > (int32_t)EVL_D_80066274 + 5436) {\n"
    "\t\treturn -1;\n\t}\n\n\tcalculateBoneMatrix(entity, bone, &m1);\n"))

# a hatched baby starts with fixed base stats (plus the inherited share); Tsumemon takes Botamon's
G.edit("src/main/partner_impl.c", lambda s: G.rep(
    s, "\tif (type == 43)\n\t\tsetReincarnateStats(100, 120, 8, 8, 8, 8);\n",
    "\tif (type == 43)\n\t\tsetReincarnateStats(100, 120, 8, 8, 8, 8);\n"
    f"\tif (type == {TSUM}) /* dw12 G10: Tsumemon, as Botamon */\n\t\tsetReincarnateStats(90, 110, 10, 11, 9, 10);\n"))

print(f"G10 line: Numemon's last life -> egg 6 ({CHANCE} %) -> Tsumemon {TSUM} -> Keramon {KERA}; requirement flags "
      f"0x02 (happiness below), 0x20 (all parts)" + "".join(f"; {nm} ({t}) never grows" for t, nm in HIDDEN))
