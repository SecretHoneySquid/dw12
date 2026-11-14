# G11: retail US text layout bugs in game code: the battle-end "MP Consumption Bonus" message (a soft-lock), the sleep menu's cut "Save and go to sleep" and a destination in Birdramon's menu running into its price.
#   python g11_textfix_patch_sources.py <dw1 decomp root>
# MP Consumption Bonus (battle_hud.c BTL_appendMPBonusText, US): when the partner's Brains passes 700 / 800 / 900 / 999
# in a battle, the battle-end box gets BTL_STR_MP_CONSUMPTION_BONUS + BTL_STR_REDUCED_BY + "5" / "10" / "15" / "20" +
# "%!#W" and counts 4 rows (BATTLE_END_BOX_LINE_COUNT += 4, the JP text's R / W / R / W). The US strings have one row
# end (the final #W), so BTL_isEndBoxTextFinished never sees 4 rows drawn: the box never closes. On the way the one row
# runs past the 156-px box ("MP Consumption Bonu"), '%' has no US glyph, and the US drawer (BTL_drawBattleEndText) ends
# at ASCII '0' instead of the string's end (a JP leftover: JP digits are full-width, so '0' never came up there), so
# "10" and "20" stop it at once, and after "5" / "15" it reads past the text's end into the buffer's stale bytes
# (BTL_END_BOX_TEXTBUFFER, initialized with code bytes that hold a '0' early on). Retail US has all of this (same code,
# strings and overlay data). Now four rows that fit the box, as the JP text has them: "MP Consumption" / "Bonus
# learned!" / "MP cost down by" / "<n> percent!" (no '%'), and the US drawer ends at the string's end (NUL), so a '0'
# is drawn like any digit. Well-formed messages never reach their end there (the box closes on the last row's wait).
# Sleep menu (main_menu.c renderSleepMenu + MENU_HIGHLIGHTS[11], US): rows 84 px wide, so "Save and go to sleep"
# (144 px) shows "Save and go"; the rows are 148 px now and the box and the cursor bar wider, centred as before.
# Birdramon's destinations (script_common.c calculateBirdramonMenuStrings, US): each row is the arrival screen's area
# name, then the price at 160 px; "Great Canyon Top Area" is wider and the price was drawn over its end. The menu has
# its own names now, "Great Canyon" for that one (the area's other screens' name), the rest as the area names.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

G.root = Path(sys.argv[1])


def battle_hud(s):
    old = ("\tstrcat(BTL_END_BOX_TEXTBUFFER, BTL_STR_MP_CONSUMPTION_BONUS);\n#if VERSION_IS(US)\n"
           "\tstrcat(BTL_END_BOX_TEXTBUFFER, BTL_STR_REDUCED_BY);\n#endif\n\tstrcat(BTL_END_BOX_TEXTBUFFER, buf);\n"
           "\tstrcat(BTL_END_BOX_TEXTBUFFER, BTL_STR_MP_BONUS_PERCENT);\n\tBATTLE_END_BOX_LINE_COUNT += 4;\n")
    new = ("#if VERSION_IS(US)\n"
           "\t/* dw12 G11: four rows for the four counted (the US text had one, so the box never closed), each within\n"
           "\t   the 156-px box; \"percent\" (the US font has no '%') */\n"
           "\tstrcat(BTL_END_BOX_TEXTBUFFER, \"#C1MP Consumption#RBonus learned!#WMP cost down by#R\");\n"
           "\tstrcat(BTL_END_BOX_TEXTBUFFER, buf);\n"
           "\tstrcat(BTL_END_BOX_TEXTBUFFER, \" percent!#W\");\n"
           "#else\n"
           "\tstrcat(BTL_END_BOX_TEXTBUFFER, BTL_STR_MP_CONSUMPTION_BONUS);\n\tstrcat(BTL_END_BOX_TEXTBUFFER, buf);\n"
           "\tstrcat(BTL_END_BOX_TEXTBUFFER, BTL_STR_MP_BONUS_PERCENT);\n"
           "#endif\n\tBATTLE_END_BOX_LINE_COUNT += 4;\n")
    s = G.rep(s, old, new)
    # the US drawer: end at the string's end, not at '0' (the JP branch's switch keeps its own '0' case)
    return G.rep(s, "\t\tc = *BATTLE_END_CURSOR;\n\t\tif (c == '0') {\n",
                 "\t\tc = *BATTLE_END_CURSOR;\n"
                 "\t\tif (c == '\\0') { /* dw12 G11: was '0' (a JP leftover): \"10\" / \"20\" stopped the text */\n")


def main_menu(s):
    old = ("\trenderText(cur++, 0x76, 0x6A, 0, 0, 0x54, 0xC, 0);\n\trenderText(cur++, 0x76, 0x7A, 0, 0xC, 0x54, 0xC, 0);\n"
           "\tGsSetWorkBase((PACKET *)cur);\n\trenderMenuBox(0x6C, 0x65, 0x68, 0x26);\n")
    new = ("#if VERSION_IS(US)\n"
           "\t/* dw12 G11: rows 148 px wide (were 84: \"Save and go to sleep\" showed \"Save and go\"), centred */\n"
           "\trenderText(cur++, 0x56, 0x6A, 0, 0, 0x94, 0xC, 0);\n\trenderText(cur++, 0x56, 0x7A, 0, 0xC, 0x94, 0xC, 0);\n"
           "\tGsSetWorkBase((PACKET *)cur);\n\trenderMenuBox(0x4C, 0x65, 0xA8, 0x26);\n"
           "#else\n" + old + "#endif\n")
    s = G.rep(s, old, new)
    # the US MENU_HIGHLIGHTS (the last of the three tables), entry 11: the cursor bar over the wider rows
    hl = "\t{\n\t\t0x00,\n\t\t{ 0x02, 0x00, 0x00, 0x00, 0x00 },\n\t\t0x0010,\n\t\t0x0076,\n\t\t0x006a,\n\t\t0x0054,\n\t\t0x000c,\n\t},\n"
    at = s.rindex("MenuHighlight MENU_HIGHLIGHTS[")
    if s.count(hl, at) != 1:
        sys.exit("main_menu.c: the US sleep menu highlight (MENU_HIGHLIGHTS[11]) not found once")
    i = s.index(hl, at)
    hl_new = hl.replace("\t\t0x0076,\n", "\t\t0x0056,   /* dw12 G11: the wider sleep menu */\n").replace(
        "\t\t0x0054,\n", "\t\t0x0094,\n")
    return s[:i] + hl_new + s[i + len(hl):]


def script_common(s):
    old = ("\tnameId = BIRDRA_TRANSPORT_TARGETS[raw].mapId;\n\tnameId = MAP_ENTRIES[nameId].loadingName;\n"
           "\tstrcpy(out, MAP_NAME_PTR[nameId]);\n\tlen = strlen(MAP_NAME_PTR[nameId]);\n")
    new = ("#if VERSION_IS(US)\n"
           "\t/* dw12 G11: the menu's own names, in BIRDRA_TRANSPORT_TARGETS' order: the area name \"Great Canyon Top\n"
           "\t   Area\" ran into the price, which code 0x1b puts at 160 px (\"Great Canyon Top A1000\") */\n"
           "\t{   /* a block: the PS1's compiler takes declarations only at a block's start */\n"
           "\t\tstatic char *names[6] = { \"Great Canyon\", \"Gear Savanna\", \"Ancient Dino Region\", \"Freezeland\",\n"
           "\t\t                          \"Misty Trees\", \"Beetle Land\" };\n"
           "\t\tstrcpy(out, names[raw]);\n\t\tlen = strlen(names[raw]);\n\t}\n"
           "#else\n" + old + "#endif\n")
    return G.rep(s, old, new)


G.edit("src/btl/battle_hud.c", battle_hud)
G.edit("src/main/main_menu.c", main_menu)
G.edit("src/main/script_common.c", script_common)
print("G11 text fixes: the MP Consumption Bonus message (4 rows, \"percent\"; the US drawer ends at NUL, not '0'), "
      "the sleep menu 148 px wide, Birdramon's destinations")
