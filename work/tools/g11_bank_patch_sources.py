# G11: Digimon routine 13 puts the items a won fight dropped on the current screen into the Item Bank (pstat 0xFE = how many), for the mod's scripted fights that warp or reload right after the win.
#   python g11_bank_patch_sources.py <dw1 decomp root>
# Why: a won battle's drops lie on the ground (battle_ui.c handleBattleEndBox -> item.c spawnDroppedItems into
# DROPPED_ITEMS[11]) until the Tamer walks over them (tamer.c checkItemPickup, only while walking), and every screen
# change clears them (map.c changeMap -> clearDroppedItems). The Battle Tower (TOWER.dws: WARP_TO after the win) and
# the Rift Chamber (CHAMBER.dws: reload after the win) lost them; the Data Arena (DATAARENA.dws) banks them too.
# The Item Bank is the Item Keeper's count per item id 0-127 in the saved script state (SCRIPT_STATE smth[0x54 + item],
# shop/script_menu.c itemKeeperFillItemList / keeperMove*), at most 99 each: an item whose count is 99 already stays
# on the ground. The scripts call it as
#   SET_PSTAT 0xFE 0; CALL_DIGIMON_ROUTINE 0x0D; IF pstat[0xFE] == 0 then @none; TEXT "The dropped items have been|..."
# What it changes: include/dw/item.h (the prototype), src/main/item.c (dw12BankDrops at the end), src/main/partner.c
# (callDigimonRoutine case 13). Applies after G11's vision patch (routines 11 and 12) or without it.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

G.root = Path(sys.argv[1])
ROUTINE = 13

CODE = """
/* dw12 G11 (work/tools/g11_bank_patch_sources.py): Digimon routine 13. The items lying on this screen (a won fight's
   drops: the mod's scripted fights warp or reload right after the win, and a screen change clears them) go into the
   Item Bank: the Item Keeper's count per item (SCRIPT_STATE smth[0x54 + item]), at most 99 each; one that does not fit
   stays on the ground. pstat 0xFE = how many went in (the script's line shows only then). */
void dw12BankDrops(void)
{
	int32_t i;
	int32_t moved;
	int32_t type;
	uint8_t *bank;

	moved = 0;
	bank = &SCRIPT_STATE_PTR->smth[0x54];
	for (i = 0; i < 11; i++) {
		type = DROPPED_ITEMS[i].worldItem.type;
		if (type < 0 || type >= 0x80 || bank[type] >= 99) {   /* 0xFF: a free slot (item 0 is Small Recovery) */
			continue;
		}
		bank[type]++;
		deleteDroppedItem(i);
		moved++;
	}
	writePStat(0xfe, moved);
}
"""


def partner_c(s):
    anchor = "\tdefault:\n\t\tbreak;\n\t}\n}\n\nint32_t getScriptSyncBit(void)"
    G.rep(s, anchor, anchor)   # exactly once
    at = s.index(anchor)
    # retail's case 10 falls into default: end it first when no patch (G11's vision) has
    end = "" if s[:at].endswith("\t\tbreak;\n") else "\t\tbreak;\n"
    case = (f"{end}\tcase {ROUTINE}: /* dw12 G11: the fight's drops on the ground into the Item Bank (dw12BankDrops) */\n"
            "\t\tdw12BankDrops();\n\t\tbreak;\n")
    return s[:at] + case + s[at:]


G.edit("include/dw/item.h", lambda s: G.rep(s, "void clearDroppedItems(void);\n",
                                             "void clearDroppedItems(void);\n"
                                             "void dw12BankDrops(void); /* dw12 G11: Digimon routine 13 */\n"))
G.edit("src/main/item.c", lambda s: s.rstrip("\n") + "\n" + CODE)
G.edit("src/main/partner.c", partner_c)
print(f"G11 bank: Digimon routine {ROUTINE} moves the items on the ground into the Item Bank (pstat 0xFE = count)")
