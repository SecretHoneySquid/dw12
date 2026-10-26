# G10: source patch for the sixth Digi-Egg (Tsumemon's secret egg, egg slot 5): the hatch shows it in its own colours; the egg box stays at five eggs.
#   python g10_egg_patch_sources.py <dw1 decomp root>      (run after g8_egg_patch_sources.py)
# Needs the TAMA.TMD / TAMA.TIM from dw1_tama.py on the disc: 36 egg objects, egg 6 (objects 30-35) sharing egg 5's
# prims (CLUT row 497), and egg 6's palette in TAMA.TIM row 499.
# The hatch (DOOA_tickRebirth / DOOA_renderRebirth) already reaches egg 6's objects and shards through eggSlot * 6, and
# both the egg and its shards take their CLUT from the prims. So the only change is the palette: when eggSlot is 5,
# row 499 goes over row 497 in VRAM on the hatch's first tick. Until frame 100 the egg is drawn as untextured lines
# (wire threshold MAIN_D_80135324 = 0), so the copy is in place before any texel shows. TAMA.TIM is read again at the
# next death, so row 497 is the fifth egg's again.
# Not here (the caller's): REINCARNATE_BABY_TYPE's sixth entry and DOOA_getSequenceState's pick of slot 5.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402
import dw1_tama as T  # noqa: E402

G.root = Path(sys.argv[1])
SLOT6 = T.ALL_EGGS - 1                       # eggSlot of the sixth egg
SHARES = T.SHARED_PRIMS[SLOT6]               # the egg whose prims (and CLUT row) it uses
if SHARES != len(T.EGG_ICONS):
    raise SystemExit(f"egg 6 is expected to share egg 5's prims (CLUT row {T.MODEL_ROW}), not egg {SHARES + 1}'s")

# G8 first, and the box stays at five eggs
doo2 = (G.root / "src/doo2/doo2.c").read_text(encoding="utf-8")
if "DW12_EGG_ICON_CY[5]" not in doo2 or doo2.count("% 5;") != 2:
    raise SystemExit("src/doo2/doo2.c: the G8 five-egg box is missing; run g8_egg_patch_sources.py first")


def dooa_c(s):
    return G.rep(s, "\tcase 0xc8:\n\t\tseq->phase = 0xc9;\n\t\t/* fall through */\n",
                 "\tcase 0xc8:\n\t\tseq->phase = 0xc9;\n"
                 f"\t\t/* dw12 G10: the sixth egg (slot {SLOT6}, never in the box) shares the fifth egg's prims, which use\n"
                 f"\t\t   CLUT row {T.MODEL_ROW}: its own colours (TAMA.TIM row {T.EGG6_ROW}, dw1_tama.py) go over that row\n"
                 "\t\t   before the egg is drawn textured (frame 100 on). TAMA.TIM is read again at the next death. */\n"
                 f"\t\tif (seq->eggSlot == {SLOT6}) {{\n"
                 "\t\t\tRECT eggClut;\n\n"
                 f"\t\t\tsetRECT(&eggClut, {T.CLUT_X}, {T.EGG6_ROW}, 16, 1);\n"
                 f"\t\t\tMoveImage(&eggClut, {T.CLUT_X}, {T.MODEL_ROW});\n"
                 "\t\t\tDrawSync(0);\n"
                 "\t\t}\n"
                 "\t\t/* fall through */\n")


G.edit("src/dooa/dooa.c", dooa_c)
print(f"G10 source changes applied: egg slot {SLOT6} hatches with TAMA.TIM row {T.EGG6_ROW} copied over row "
      f"{T.MODEL_ROW} (it shares egg {SHARES + 1}'s prims); the box stays at five eggs")
