# G11: retail's arena exit drew an ordering table that loops (after every cup, won or lost).
#   python g11_otfix_patch_sources.py <dw1 decomp root>
# The cup runs inside one frame of the field's gameLoop (main.c): gameLoop clears its ordering table, tickScript runs
# the cup's script command (utils2.c startTournament), and STD_tournamentMain draws all of the cup's frames itself
# (STD_battleTickFrame: each clears GS_ORDERING_TABLE[buffer], links DR_OFFSETS[buffer] at slot 0x20, swaps and draws).
# When the cup returns, the rest of that gameLoop frame (renderObjects, applyDrawOffset, GsDrawOt) goes on with the
# cup's last ACTIVE_FRAMEBUFFER / ACTIVE_ORDERING_TABLE: a table already drawn and never cleared again.
# applyDrawOffset then links DR_OFFSETS[buffer] at slot 0x20 a second time; AddPrim sets its link to the slot's link,
# which is DR_OFFSETS[buffer] itself, so the packet links to itself and the list never ends.
# The native port's DrawOTag stops after 0x100000 packets ("list loops? Stopped."). A PS1's GPU DMA follows the
# links for ever, so the next DrawSync(0) can only end by libgpu's GPU-timeout reset (up to 240 VBlanks), or never if
# the DMA starves the CPU.
# The field battle's return (tamer.c startBattle, retail) re-establishes the frame after BTL_battleMain. The cup's
# return now does the same: the next buffer's work base and a cleared table (that buffer's last drawing ended at the
# cup's last DrawSync(0)). The rest of the frame then draws once into that buffer, and the buffers keep alternating.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

G.root = Path(sys.argv[1])


def utils2(s):
    s = G.rep(s, "void startTournament(void)\n{",
              "extern int32_t ACTIVE_FRAMEBUFFER;   /* dw12 G11 (main.c) */\n"
              "extern GsOT GS_ORDERING_TABLE[2];\n"
              "extern PACKET GS_WORK_BASES[2][0x14000];\n\n"
              "void startTournament(void)\n{")
    return G.rep(s, "\tresult = STD_tournamentMain(&t.cup);\n\tthunkReinitializeAfterTournament();\n",
                 "\tresult = STD_tournamentMain(&t.cup);\n\tthunkReinitializeAfterTournament();\n"
                 "\t/* dw12 G11: the rest of gameLoop's frame draws into a fresh table of the next buffer, as\n"
                 "\t   startBattle does after a field battle; it went on in the cup's last table, already drawn, and\n"
                 "\t   linked DR_OFFSETS there twice: a packet linked to itself, an endless GPU list */\n"
                 "\tACTIVE_FRAMEBUFFER = GsGetActiveBuff();\n"
                 "\tGsSetWorkBase(GS_WORK_BASES[ACTIVE_FRAMEBUFFER]);\n"
                 "\tGsClearOt(0, 0, GS_ORDERING_TABLE + ACTIVE_FRAMEBUFFER);\n"
                 "\tACTIVE_ORDERING_TABLE = GS_ORDERING_TABLE + ACTIVE_FRAMEBUFFER;\n")


G.edit("src/main/utils2.c", utils2)
print("G11 ordering-table fix: after a cup, gameLoop's frame goes on in a cleared table of the next buffer "
      "(no self-linked DR_OFFSETS at the arena's exit)")
