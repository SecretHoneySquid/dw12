# G8: source patches for a fifth Digi-Egg in the rebirth egg box (DOO2 menu, DOOA hatch type and random egg); the 4 original eggs stay as they were.
#   python g8_egg_patch_sources.py <dw1 decomp root> [--baby5 TYPE]      (TYPE: the fifth egg's baby, default 1 = Botamon)
# Needs the TAMA.TMD / TAMA.TIM from dw1_tama.py on the disc (30 egg objects; CLUT rows 497 / 498 for the fifth egg).
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402
import dw1_tama as T  # noqa: E402

G.root = Path(sys.argv[1])
a = sys.argv[2:]
BABY5 = int(a[a.index("--baby5") + 1], 0) if "--baby5" in a else 1
ART5 = T.EGG_ICONS[T.PATTERN_SLOT]   # the fifth icon reuses this picture with its own palette row

TABLES = f"""/* dw12 G8: per-slot icon v and palette row (u comes from EGG_ICONS); the fifth egg's icon reuses picture {ART5}
   with TAMA.TIM row {T.ICON_ROW} (dw1_tama.py). Arrays of more than 8 bytes: .data of this overlay */
int16_t DW12_EGG_ICON_V[5] = {{ 0, 0, 0, 0, 0 }};
int16_t DW12_EGG_ICON_CY[5] = {{ 492, 493, 494, 495, {T.ICON_ROW} }};
"""


def doo2_h(s):
    return G.rep(s, "\tint8_t icon[4];\n} Doo2EggIcons;", "\tint8_t icon[5]; /* dw12 G8: five eggs */\n} Doo2EggIcons;")


def doo2_c(s):
    # the box grows by one icon (36 px) to the left and right: icons at -72..72, 16 px margin as before
    s = G.rep(s, "RECT MAIN_D_80134B90 = { -84, -70, 168, 80 };", "RECT MAIN_D_80134B90 = { -102, -70, 204, 80 };")
    s = G.rep(s, "Doo2EggIcons EGG_ICONS = { { 0, 2, 3, 1 } };",
              f"Doo2EggIcons EGG_ICONS = {{ {{ 0, 2, 3, 1, {ART5} }} }};\n" + TABLES)
    s = G.rep(s, "\tfor (i = 0; i < 4; i++) {\n\t\tDOO2_EGG_ICON_SPRITE.x = (i * 36) - 54;\n"
                 "\t\tDOO2_EGG_ICON_SPRITE.u = (icons.icon[i] * 32) + 96;\n\t\tDOO2_EGG_ICON_SPRITE.cy = i + 492;\n",
              "\tfor (i = 0; i < 5; i++) {\n\t\tDOO2_EGG_ICON_SPRITE.x = (i * 36) - 72;\n"
              "\t\tDOO2_EGG_ICON_SPRITE.u = (icons.icon[i] * 32) + 96;\n\t\tDOO2_EGG_ICON_SPRITE.v = DW12_EGG_ICON_V[i];\n"
              "\t\tDOO2_EGG_ICON_SPRITE.cy = DW12_EGG_ICON_CY[i];\n")
    s = G.rep(s, "\tDOO2_EGG_CURSOR_SPRITE.x = (panel->eggSlot * 36) - 54;",
              "\tDOO2_EGG_CURSOR_SPRITE.x = (panel->eggSlot * 36) - 72;")
    s = G.rep(s, "\t\tseq->eggSlot = (seq->eggSlot + 1) % 4;", "\t\tseq->eggSlot = (seq->eggSlot + 1) % 5;")
    s = G.rep(s, "\t\tseq->eggSlot = (seq->eggSlot + 3) % 4;", "\t\tseq->eggSlot = (seq->eggSlot + 4) % 5;")
    return s


def dooa_h(s):
    # 10 bytes: no longer small data (-G 8), so it moves from main's .sdata to DOOA's .data
    return G.rep(s, "extern int16_t REINCARNATE_BABY_TYPE[4];", "extern int16_t REINCARNATE_BABY_TYPE[5];")


def dooa_c(s):
    s = G.rep(s, "int16_t REINCARNATE_BABY_TYPE[4] = { 1, 15, 29, 43 };",
              f"int16_t REINCARNATE_BABY_TYPE[5] = {{ 1, 15, 29, 43, {BABY5} }}; /* dw12 G8: fifth egg */")
    # all lives lost: no egg box, the game picks the egg
    return G.rep(s, "\t\tsequence->eggSlot = rand() % 4;", "\t\tsequence->eggSlot = rand() % 5;")


G.edit("include/dw/doo2.h", doo2_h)
G.edit("src/doo2/doo2.c", doo2_c)
G.edit("include/dw/dooa.h", dooa_h)
G.edit("src/dooa/dooa.c", dooa_c)
print(f"G8 source changes applied: five eggs in the rebirth box (fifth: picture {ART5}, rows {T.MODEL_ROW}/{T.ICON_ROW}), "
      f"fifth egg hatches type {BABY5}")
