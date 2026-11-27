# Library scripts generator: writes the library's event scripts (shelves, paged name menus, each Digimon's page when raised or its hint, the Diaboromon line hidden until trigger 789) and Gabumon's daily Champion line with its pool rule, as .dws files plus a registry fragment, from library_hints.py's data; checks text limits and assembled sizes.
#   python library_dws.py [--out work/out/library_20261112/scripts]
# Output (game text: work/out, ignored by git): LIBRARY.dws (the library room, screen 64 YAKA24's shape remade by
# fcs_looks/library_room.py, with Gabumon as record 0 / talk 5 at the desk), LIBFRESH / LIBROOKIE / LIBCHAMPA / LIBCHAMPB / LIBULT / LIBMEGA.dws (one script per
# shelf, reached by JUMP_TO_FILE: a script holds at most 0x4000 bytes), GABUDAY.dws (the daily Champion, shared by
# every place Gabumon stands: Jijimon's house, the meadow, the library), gabumon_room.dws (override of screen 209, the
# Treasure Hunt room: retail, but Gabumon no longer stands there), registry.json (the rows to merge into
# work/maps/file_city_south.json, with his NPC records in Jijimon's two houses), gated.txt (every text kept back until
# 789) and pool.txt (the daily pool's order).
# Gabumon in Jijimon's house (the user, 2026-11-22): from his recruitment (217) until the meadow opens (MEADOW_OPEN) he
# stands at Jijimon's left in both of Jijimon's houses (218 ROOM08 and the bigger 205 ROOM10: the plaza's door picks
# one), record HOUSE_RECORD, talk HOUSE_TALK. The two hand-written overrides work/maps/jijimon_house.dws and
# jijimon_house2.dws carry house_head() and house_talk() word for word (checked here); his lines are GABUDAY's (caller 1).
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_script_asm as A  # noqa: E402
import dw1_text as T  # noqa: E402
import library_hints as H  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT_REL = "work/out/library_20261112/scripts"
GABU_JOINED, DIABO_BEATEN = 217, 789           # Gabumon's join trigger (200 + type 17); Diaboromon beaten
T_WELCOME = 634                                 # Gabumon's welcome in the finished library said
T_SITE = 635                                    # his first "I'm working on a library!" said (stage 1, the meadow)
PS_DATE, PS_INDEX, PS_POOL, PS_CALLER = 0xE4, 0xE8, 0xE9, 0xEA   # unsaved scratch (STORE_DATE fills 0xE4-0xE7)
HOUSE_TALK = 0x09                               # his talk id in Jijimon's houses (sections 9: free in scripts 178 and 165)
CALLERS = {1: HOUSE_TALK, 2: 0x07, 3: 0x05}     # where he stands -> his talk id: Jijimon's house, the meadow, the library
GABU_NPC = 0x8B                                 # his NPC type (retail room 209's record 1: MAPHEAD 0xD1, LOAD_DIGIMON 0x8B)
HOUSE_RECORD = 4                                # his NPC record in both houses (218: after retail 0-3; 205: after 0-2
#                                                 and the Devimon copy 3), a copy of Jijimon's record 0 (registry
#                                                 "npc_copies") at Jijimon's left as the camera sees it, ~300 away. The
#                                                 game's touch test is boxes of DIGIMON_DATA radius (Tamer 100, Gabumon
#                                                 130, Jijimon 120, Botamon 95): straight in front of Gabumon the Tamer
#                                                 touches neither Jijimon nor (218) Botamon. 205: in front of the toy
#                                                 shelf, a little deeper than Jijimon, so the way past him to the back
#                                                 room (between the bed and him) stays wide: at (-300, 520) it was 40
#                                                 units and a scripted walk stuck (work/out/gabumon_20261122/notes_ac.md)
HOUSES = {218: {"house": "work/maps/jijimon_house.dws", "pos": (-270, 570), "rot": 4000, "retail_records": 4},
          205: {"house": "work/maps/jijimon_house2.dws", "pos": (-270, 640), "rot": 0, "retail_records": 3}}
HOUSE_RANGE = 2000                              # follow mode 2's square: the whole room (he turns to watch the Tamer)
HOUSE_DREAM = 25                                # from this prosperity he also dreams of a library (the user's line)
HOUSE_HELLO = [["Hi there!", "I learn about a new", "digivolution every day."]]   # "!" ends its line: the font sets
#                                                 "! " tight ("Hi!I learn", seen in game 2026-11-22)
HOUSE_DREAM_LINES = [["I've always dreamed about", "opening a library!"], ["But rent is too expensive..."]]
LIB_SCREEN, MEADOW = 244, 239
LOOKS = [(798, "FCSOUTH4", 4), (796, "FCSOUTH3", 3), (793, "FCSOUTH2", 2), (628, "FCSOUTH1", 1)]   # today's rows
DOOR_STEP = 54                                  # the library door's step-on value / FCS01 section (free in FCS01)


def variant_rows():
    """Screen 239's variant rows with the library's looks (the "recipe" files to come from make.py's library pass):
    each look's library copy first, matched only when Gabumon has joined ("also": 217), then the plain look; last,
    look 0's library copy (under construction) on 217 alone; nothing set: the screen's own FCSOUTH, as today."""
    out = []
    for trig, file, n in LOOKS:
        out.append({"trigger": trig, "also": GABU_JOINED, "file": f"{file}L",
                    "recipe": f"work/maps/fc_south_look{n}L.json"})
        out.append({"trigger": trig, "file": file, "recipe": f"work/maps/fc_south_look{n}.json"})
    out.append({"trigger": GABU_JOINED, "file": "FCSOUTHL", "recipe": "work/maps/fc_south_look0L.json"})
    return out
LIBDOOR = 4                                     # the meadow's arrival the library's back door leads to (fcs_looks/library.py:
#                                                 arrival 4, in front of its steps)
OPEN = "pstat[0x01] >= 70 or trigger(717) or trigger(790)"     # the tower finished: FCS01's rule for 628 (look 1+)
MEADOW_OPEN = "pstat[0x01] >= 60 or trigger(717) or trigger(790)"   # market.dws: the hedge path open from 60
# The daily pool's order: the Champions of the Rookies a player meets first. The two starters (New Game gives
# Agumon or Gabumon, main.c), then the eggs' lines in the rebirth box's order (REINCARNATE_BABY_TYPE: Botamon,
# Punimon, Poyomon, Yuramon; then Dodomon, the mod's fifth egg), each In-Training's Rookies in the game's own order
# (retail first), Kunemon (any In-Training in his bed) before the fifth egg; a Champion enters at its first source.
ROOKIE_ORDER = ["Agumon", "Gabumon", "Elecmon", "Penguinmon", "Gomamon", "Patamon",   # (Crabmon retired 2026-11-19:
                # his Champions all enter earlier, so the pool's order is unchanged; Tapirmon, Gizamon, Mushroomon and
                # Candlemon retired 2026-11-27, agent AK: they would KeyError, being unreachable now)
                "Biyomon", "DemiDevimon", "Palmon", "Betamon", "Kunemon",   # (Floramon retired 2026-11-27, round 2)
                "Veemon", "Gazimon"]
CHAMP_SPLIT = "L"                               # the Champion shelf: A-K and L-Z


def recruits():
    """Each recruit's join trigger (devmenu_game.c RECRUITS: the first trigger of each row)."""
    src = (ROOT / "work/native/game/devmenu_game.c").read_text(encoding="utf-8")
    body = src[src.index("} RECRUITS[] = {"):src.index("#define RECRUIT_COUNT")]
    return [(n, int(t)) for n, t in re.findall(r'\{ "(\w+)", \{ (\d+)', body)]


def text_ops(bx, indent="    "):
    return [f'{indent}TEXT "{"|".join(b)}"' for b in bx]


def check_boxes(bx, where, probs):
    for p in H.problems(bx):
        probs.append(f"{where}: {p}")


class Gen:
    def __init__(self):
        self.L = H.Lib()
        self.probs = []
        self.gated = []
        L = self.L
        self.secret_names = {L.names[t] for t in L.secret}

    # ------------------------------------------------------------ pages
    def entry(self, t):
        """@e_<t>: the page (raised) or the hint, narrator boxes, then back (JUMP_RETURN)."""
        L = self.L
        page = H.boxes(L.full_page(t), H.NARRATOR_LINES)
        hint = H.boxes([L.title(t) + "."] + L.vague(t), H.NARRATOR_LINES)
        check_boxes(page, f"{L.names[t]} page", self.probs)
        check_boxes(hint, f"{L.names[t]} hint", self.probs)
        if len(page) > 4:
            self.probs.append(f"{L.names[t]}: page {len(page)} boxes")
        if len(hint) > 1:
            self.probs.append(f"{L.names[t]}: hint {len(hint)} boxes")
        if t not in L.secret:   # no giveaway of the hidden line on any other page
            for bx in page + hint:
                for name in self.secret_names:
                    if re.search(rf"\b{name}\b", " ".join(bx)):
                        self.probs.append(f"{L.names[t]} mentions the hidden {name}")
        else:
            self.gated.append(f"{L.names[t]} ({t}): its menu line, its page (raised) and its hint")
        out = [f"@e_{t}:                          ; {L.names[t]}",
               f"    IF trigger({H.raised_trigger(t)}) else @h_{t}",
               "    SET_DIALOG_OWNER 0xFF"] + text_ops(page) + ["    JUMP_RETURN", f"@h_{t}:",
                                                                 "    SET_DIALOG_OWNER 0xFF"] + text_ops(hint)
        return out + ["    JUMP_RETURN"]

    def menus(self, members, tag, back):
        """Paged name menus (narrator box: 3 names + "More", the last page up to 3 + "Back"); every entry returns
        to its own page. Cancel (Triangle) goes back too, from any page (SELECT's cancel, dw1_script_asm.py)."""
        L, out, pages = self.L, [], []
        rest = list(members)
        while rest:
            if len(rest) <= 3:
                pages.append(rest)
                rest = []
            else:
                pages.append(rest[:3])
                rest = rest[3:]
        for k, pg in enumerate(pages):
            last = k == len(pages) - 1
            labels = [f"@{tag}_{k}_{t}" for t in pg] + ([f"@{tag}_back"] if last else [f"@{tag}_{k + 1}"])
            lines = [L.names[t] for t in pg] + (["Back to the shelves"] if last else ["More"])
            for ln in lines:
                if T.line_px(ln) > T.LINE_PX:
                    self.probs.append(f"menu line too wide: {ln}")
            out += [f"@{tag}_{k}:", "    SET_DIALOG_OWNER 0xFF",
                    f'    SELECT {" ".join(labels)} cancel @{tag}_back "{"|".join(lines)}"']
            for t in pg:
                out += [f"@{tag}_{k}_{t}:", f"    JUMP_AND_LINK @e_{t}", f"    JUMP_TO @{tag}_{k}"]
        out += [f"@{tag}_back:", f"    {back}"]
        return out

    def shelf_script(self, name, title, members):
        L = self.L
        plain = [t for t in members if t not in L.secret]
        back = "JUMP_TO_FILE $ID_LIBRARY 0x61"
        lines = [f"; The library's shelf '{title}' (generated by work/tools/library_hints.py data through",
                 "; work/tools/library_dws.py: do not edit by hand). Reached from LIBRARY's shelf menu (section 0x61) by",
                 "; JUMP_TO_FILE; every entry shows the page when the Digimon has been raised (the chart's raised flag),",
                 "; else its hint, and comes back to the same menu page; Back / Triangle return to the shelf menu.",
                 "", "section 0x100"]
        if plain != members:
            hidden = ", ".join(L.names[t] for t in members if t in L.secret)
            lines += [f"; {hidden}: on this shelf only once Diaboromon is beaten (789)",
                      f"    IF trigger({DIABO_BEATEN}) then @all_0"]
            lines += self.menus(plain, "pl", back) + self.menus(members, "all", back)
        else:
            lines += self.menus(members, "pl", back)
        lines.append("")
        for t in members:
            lines += self.entry(t)
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------ the library room
    def library_script(self, books):
        b = {k: v for k, v in books}
        return "\n".join([
            "; The library (screen 64 YAKA24's shape remade with a desk and props: fcs_looks/library_room.py; generated by",
            "; work/tools/library_dws.py). Gabumon (record 0, talk 5, his Treasure Hunt NPC type 0x8B) stands here once he",
            "; has joined (217) and the library is finished: the tower finished, FCS01's rule for look 1 (prosperity 70,",
            "; or 717 / 790). He stands at the open end of the desk and turns to watch the Tamer (the registry's record:",
            "; follow mode 2, range 1600). Talk: his welcome once (634), today's Champion (GABUDAY), the shelves on offer.",
            "; Press X on the shelves (0x51, the cells along the shelves): the shelf menu without him. 0x52 (the retail way",
            "; out, press X at the back door): back to the meadow. $SCRIPT, $SCREEN and $ID_... are filled in by g9_maps.py.",
            "",
            "section 0x100                       ; map head",
            "    SET_SCRIPT $SCRIPT $SCREEN",
            "    SET_PSTAT 0xF5 0x00",
            "    SET_BGM 0x1C                    ; File City's music",
            f"    IF trigger({GABU_JOINED}) else @head_end",
            f"    IF {OPEN} else @head_end",
            f"    LOAD_DIGIMON 0x{GABU_NPC:02X}",
            f"    SET_DIGIMON 0x{GABU_NPC:02X} 0x00 0x00",
            "@head_end:",
            "    END_SECTION",
            "",
            "section 5                           ; Gabumon",
            "    SET_DIALOG_OWNER 0x05",
            f"    IF trigger({T_WELCOME}) then @g_known",
            f"    SET_TRIGGER {T_WELCOME}",
            '    TEXT "Welcome to the library!|It\'s finally finished!"',
            '    TEXT "Every book here is about|digivolution. Read as many|as you like!"',
            "@g_known:",
            f"    SET_PSTAT 0x{PS_CALLER:02X} 0x03",
            "    JUMP_TO_FILE $ID_GABUDAY 0x100",
            "",
            "section 0x60                        ; back from GABUDAY: the shelves on offer",
            "    SET_DIALOG_OWNER 0x05",
            '    TEXT "Want to look something up?"',
            "    SELECT @g_read @g_no cancel @g_no \"Read the shelves|Not now\"",
            "@g_no:",
            "    END_SECTION",
            "@g_read:",
            "    JUMP_TO @shelves",
            "",
            "section 0x61                        ; the shelf menu (the shelf scripts come back here)",
            "@shelves:",
            "    SET_DIALOG_OWNER 0xFF",
            "    SELECT @s_fresh @s_rookie @s_champ @s_more cancel end \"Fresh and In-Training|Rookie|Champion|More shelves\"",
            "@s_more:                            ; Triangle on these two: Back",
            "    SET_DIALOG_OWNER 0xFF",
            "    SELECT @s_ult @s_mega @shelves \"Ultimate|Mega|Back\"",
            "@s_champ:",
            "    SET_DIALOG_OWNER 0xFF",
            "    SELECT @s_champa @s_champb @shelves \"Champions A to K|Champions L to Z|Back\"",
            f"@s_fresh:\n    JUMP_TO_FILE $ID_{b['fresh']} 0x100",
            f"@s_rookie:\n    JUMP_TO_FILE $ID_{b['rookie']} 0x100",
            f"@s_champa:\n    JUMP_TO_FILE $ID_{b['champa']} 0x100",
            f"@s_champb:\n    JUMP_TO_FILE $ID_{b['champb']} 0x100",
            f"@s_ult:\n    JUMP_TO_FILE $ID_{b['ult']} 0x100",
            f"@s_mega:\n    JUMP_TO_FILE $ID_{b['mega']} 0x100",
            "",
            "section 0x51                        ; the shelves (press X)",
            "    SET_DIALOG_OWNER 0xFF",
            '    TEXT "Shelves full of books|about digivolution."',
            "    JUMP_TO @shelves",
            "",
            "section 0x52                        ; the door at the back (press X): out to the meadow",
            f"    WARP_TO 0x{MEADOW:02X} 0x{LIBDOOR:02X} 0xFF",
            "    END_SECTION",
        ]) + "\n"

    # ------------------------------------------------------------ Gabumon's daily Champion
    def pool(self):
        L = self.L
        by_name = {L.names[t]: t for t in L.reach}
        champs = [t for t in L.reach if L.shelf(t) == "Champion" and t not in L.secret]
        order = []
        for rk in ROOKIE_ORDER:
            if rk not in by_name:   # a Rookie the current tree does not let a player raise: skipped
                continue
            for x in L.to.get(by_name[rk], []):
                if x in champs and x not in order:
                    order.append(x)
        order += sorted((t for t in champs if t not in order and "full" not in H.SPECIAL.get(t, {})),
                        key=lambda t: L.names[t])
        order += sorted((t for t in champs if t not in order), key=lambda t: L.names[t])   # code-only: last
        return order

    def daily_line(self, t):
        L = self.L
        if "full" in H.SPECIAL.get(t, {}):
            paras = [f"Today's digivolution: {L.names[t]}!"] + H.SPECIAL[t]["full"]
        else:
            paras = [f"Today's digivolution: {L.names[t]}!"] + H.resident_line(L, t)
        bx = H.boxes(paras, H.SPEAKER_LINES)
        check_boxes(bx, f"daily {L.names[t]}", self.probs)
        for name in self.secret_names:
            if re.search(rf"\b{name}\b", " ".join(" ".join(b) for b in bx)):
                self.probs.append(f"daily {L.names[t]} mentions the hidden {name}")
        return bx

    def gabuday_script(self):
        L, order = self.L, self.pool()
        n = len(order)
        rec = recruits()
        lines = [
            "; Gabumon's daily Champion (generated by work/tools/library_dws.py): one Champion's requirements a day,",
            "; from a pool as big as the number of Digimon that have joined the city (the RECRUITS join triggers,",
            f"; at most {n}), in the order of pool.txt. The day: STORE_DATE 0x{PS_DATE:02X} (year 0x{PS_DATE:02X},",
            f"; day 0-29 0x{PS_DATE + 1:02X}): index = (year x 30 + day) mod pool, the same all day. Entered by",
            f"; JUMP_TO_FILE from wherever he stands, with pstat 0xEA = 1 (Jijimon's house, talk {HOUSE_TALK}: a greeting",
            f"; first, and from {HOUSE_DREAM} prosperity his library dream after the Champion), 2 (the meadow, talk 7) or 3",
            "; (the library, talk 5: it goes back to LIBRARY section 0x60 afterwards). Scratch pstats 0xE4-0xEA (unsaved).",
            "",
            "section 0x100",
            f"    SWITCH 0x{PS_CALLER:02X} @own1 @own1 @own2 @own3",
        ]
        for bx in (HOUSE_HELLO, HOUSE_DREAM_LINES):
            check_boxes(bx, "Gabumon in Jijimon's house", self.probs)
            if any(len(b) > H.SPEAKER_LINES for b in bx):
                self.probs.append(f"Gabumon in Jijimon's house: a box of more than {H.SPEAKER_LINES} lines")
        for k, tid in CALLERS.items():
            lines += [f"@own{k}:", f"    SET_DIALOG_OWNER 0x{tid:02X}"] + (text_ops(HOUSE_HELLO) if k == 1 else []) \
                + ["    JUMP_TO @go"]
        lines += ["@go:", f"    SET_PSTAT 0x{PS_POOL:02X} 0x00            ; recruits"]
        for k, (nm, trig) in enumerate(rec):
            lines += [f"    IF trigger({trig}) else @r{k}            ; {nm}", f"    ADD_TO_PSTAT 0x{PS_POOL:02X} 0x01",
                      f"@r{k}:"]
        lines += [f"    IF pstat[0x{PS_POOL:02X}] <= {n} then @pool_ok", f"    SET_PSTAT 0x{PS_POOL:02X} {n}",
                  "@pool_ok:", f"    IF pstat[0x{PS_POOL:02X}] >= 1 then @pool_some", f"    SET_PSTAT 0x{PS_POOL:02X} 1",
                  "@pool_some:", f"    BYTES 25 {PS_DATE:02x}                 ; STORE_DATE 0x{PS_DATE:02X}: year, day, hour, minute",
                  f"    SET_PSTAT 0x{PS_INDEX:02X} 0x00",
                  "@years:", f"    IF pstat[0x{PS_DATE:02X}] == 0 then @days", f"    REDUCE_PSTAT 0x{PS_DATE:02X} 0x01",
                  f"    ADD_TO_PSTAT 0x{PS_INDEX:02X} 30", "    JUMP_AND_LINK @mod", "    JUMP_TO @years",
                  "@days:", f"    IF pstat[0x{PS_DATE + 1:02X}] == 0 then @pick", f"    REDUCE_PSTAT 0x{PS_DATE + 1:02X} 0x01",
                  f"    ADD_TO_PSTAT 0x{PS_INDEX:02X} 0x01", "    JUMP_AND_LINK @mod", "    JUMP_TO @days",
                  "@pick:", f"    SWITCH 0x{PS_INDEX:02X} " + " ".join(f"@c{k}" for k in range(n)),
                  "    JUMP_TO @c0",
                  f"@mod:                               ; pstat 0x{PS_INDEX:02X} mod the pool (0x{PS_POOL:02X})",
                  f"    SWITCH 0x{PS_POOL:02X} @m1 " + " ".join(f"@m{k}" for k in range(1, n + 1)), "    JUMP_RETURN"]
        for k in range(1, n + 1):
            lines += [f"@m{k}:", f"    IF pstat[0x{PS_INDEX:02X}] < {k} then @mret", f"    REDUCE_PSTAT 0x{PS_INDEX:02X} {k}",
                      f"    JUMP_TO @m{k}"]
        lines += ["@mret:", "    JUMP_RETURN"]
        for k, t in enumerate(order):
            lines += [f"@c{k}:                               ; {L.names[t]}"] + text_ops(self.daily_line(t)) + \
                     ["    JUMP_TO @done"]
        lines += ["@done:", f"    IF pstat[0x{PS_CALLER:02X}] == 3 else @not_lib", "    JUMP_TO_FILE $ID_LIBRARY 0x60",
                  "@not_lib:                           ; Jijimon's house: the library dream, from the city's prosperity",
                  f"    IF pstat[0x{PS_CALLER:02X}] == 1 and pstat[0x01] >= {HOUSE_DREAM} else @end"] \
            + text_ops(HOUSE_DREAM_LINES) + ["@end:", "    END_SECTION"]
        return "\n".join(lines) + "\n", order

    # ------------------------------------------------------------ room 209: retail without Gabumon
    def room_script(self):
        return "\n".join([
            "; The Treasure Hunt room (screen 209, ROOM14), generated by work/tools/library_dws.py: retail, but Gabumon is",
            "; no longer placed here (retail places him, record 1, once he has joined, 217). Since 2026-11-22 he stands at",
            "; Jijimon's left in Jijimon's house until the meadow opens (jijimon_house.dws / jijimon_house2.dws), then",
            "; outside his library in the meadow (stage 1), then inside it (LIBRARY). Drimogemon's better finds go by",
            "; trigger 217 (script 169), not by where Gabumon stands. The room's events are retail script 169's.",
            "",
            "section 0x100                       ; map head, as MAPHEAD.SCN section 209 without Gabumon",
            "#lift 0 $SCREEN x",
            "#sub ~SET_SCRIPT 169 ~SET_SCRIPT $SCRIPT ~",
            f"#sub ~    IF trigger\\({GABU_JOINED}\\) else (@\\w+)\\n    LOAD_DIGIMON 0x{GABU_NPC:02X}\\n"
            f"    SET_DIGIMON 0x{GABU_NPC:02X} 0x01 0x00\\n~~",
            "",
            "#lift-script 169 r",
        ]) + "\n"

    # ------------------------------------------------------------ Jijimon's two houses (before the meadow opens)
    def house_head(self):
        """The lines both houses' map heads carry (after the residents): Gabumon placed from 217 until the meadow opens."""
        return "\n".join([
            f"    ; Gabumon (work/tools/library_dws.py house_head): from his recruitment ({GABU_JOINED}) until the meadow opens,",
            f"    ; at Jijimon's left (record {HOUSE_RECORD}: the registry's npc_copies, talk {HOUSE_TALK}, watching the Tamer)",
            f"    IF trigger({GABU_JOINED}) else @gabu_no",
            f"    IF {MEADOW_OPEN} then @gabu_no",
            f"    LOAD_DIGIMON 0x{GABU_NPC:02X}",
            f"    SET_DIGIMON 0x{GABU_NPC:02X} {HOUSE_RECORD} 0",
            "@gabu_no:",
        ]) + "\n"

    def house_talk(self):
        """Both houses' talk section for him: his lines are GABUDAY's (caller 1: the greeting, today's Champion, from
        HOUSE_DREAM prosperity the library dream)."""
        return "\n".join([
            f"section 0x{HOUSE_TALK:X}                         ; Gabumon (work/tools/library_dws.py house_talk): GABUDAY, caller 1",
            f"    SET_PSTAT 0x{PS_CALLER:02X} 0x01",
            "    JUMP_TO_FILE $ID_GABUDAY 0x100",
        ]) + "\n"

    def house_npc_copy(self, screen):
        h = HOUSES[screen]
        return {"from": 0, "set": {"type": GABU_NPC, "x": h["pos"][0], "z": h["pos"][1], "rot_y": h["rot"],
                                   "follow_mode": 2, "tracking_range": HOUSE_RANGE, "script": HOUSE_TALK}}

    def check_houses(self):
        """The two hand-written house overrides carry house_head() and house_talk() word for word, and the registry
        (work/maps/file_city_south.json) gives each house record HOUSE_RECORD as house_npc_copy()."""
        reg = json.loads((ROOT / "work/maps/file_city_south.json").read_text(encoding="utf-8"))
        for screen, h in HOUSES.items():
            src = (ROOT / h["house"]).read_text(encoding="utf-8").replace("\r\n", "\n")
            for part, text in (("house_head", self.house_head()), ("house_talk", self.house_talk())):
                if text not in src:
                    self.probs.append(f"{h['house']}: {part}() is not in it word for word")
            o = [o for o in reg.get("overrides", []) if o.get("screen") == screen]
            copies = o[0].get("npc_copies", []) if o else []
            retail = h["retail_records"]   # the screen's retail NPC records; the copies come after them
            if len(copies) <= HOUSE_RECORD - retail or copies[HOUSE_RECORD - retail] != self.house_npc_copy(screen):
                self.probs.append(f"registry: screen {screen}'s record {HOUSE_RECORD} is not house_npc_copy({screen})")

    # ------------------------------------------------------------ the meadow (stage 1): a draft, not wired
    def meadow_draft(self):
        """FCS01.dws lines for the meadow (a draft: wired in once the user has picked the building): the library
        only with Gabumon (the user, 2026-11-14: "only library if recruit gabumon"). The library's pictures are
        separate look files (FCSOUTHL, FCSOUTH1L-4L) picked before the plain ones by rows with a second trigger
        ("also": 217, the look picker's second required trigger, g9_patch_sources.py 2026-11-14); no head lines."""
        rows = "\n".join(f";   {json.dumps(r)}" for r in variant_rows())
        return "\n".join([
            "; DRAFT, not in any registry. Lines for FCS01.dws (File City South) once the building is picked.",
            "; The registry's variant rows for screen 239, in this order (each library row before its plain look; a",
            "; row with \"also\" matches only when both triggers are set; nothing set: the screen's own FCSOUTH):",
            rows,
            "; Without Gabumon (217) every look is today's file: no building, no door cells, no record placed.",
            "",
            "; --- in section 0x100 after SET_SCRIPT: Gabumon outside at 60-69 (record 2, talk 7, his room-209 NPC type)",
            f";     IF trigger({GABU_JOINED}) else @gabu_end",
            f";     IF {OPEN} then @gabu_end",
            f";     IF {MEADOW_OPEN} else @gabu_end",
            f";     LOAD_DIGIMON 0x{GABU_NPC:02X}",
            f";     SET_DIGIMON 0x{GABU_NPC:02X} 0x02 0x00",
            "; @gabu_end:",
            "",
            "section 7                           ; Gabumon by the building site (stage 1)",
            "    SET_DIALOG_OWNER 0x07",
            "    TEXT \"I'm working on a library!|It's going to be amazing.\"",
            f"    IF trigger({T_SITE}) then @site_known",
            f"    SET_TRIGGER {T_SITE}",
            '    TEXT "Every book in it will be|about digivolution. Until|it opens, ask me anything!"',
            "@site_known:",
            f"    SET_PSTAT 0x{PS_CALLER:02X} 0x02",
            "    JUMP_TO_FILE $ID_GABUDAY 0x100",
            "",
            f"section {DOOR_STEP}                          ; the library's door (step-on; its cells are only in the L looks)",
            f"    IF {OPEN} else @lib_shut",
            f"    WARP_TO 0x{LIB_SCREEN:02X} 0x00 0xFF          ; into the library",
            "    END_SECTION",
            "@lib_shut:                          ; look 0: the site, the door boarded up (as the tower's, section 53)",
            "    SET_DIALOG_OWNER 0xFD",
            "    TEXT \"It isn't finished yet.\"",
            "; (then the Tamer a step back, as section 53 does for the boarded tower door)",
            "    END_SECTION",
        ]) + "\n"


def main():
    a = sys.argv[1:]
    out = Path(a[a.index("--out") + 1]) if "--out" in a else ROOT / OUT_REL
    out.mkdir(parents=True, exist_ok=True)
    g = Gen()
    L = g.L
    shelf = {s: sorted((t for t in L.reach if L.shelf(t) == s), key=lambda t: L.names[t]) for s in H.SHELVES}
    fresh = shelf["Fresh"] + shelf["In-Training"]
    champs = shelf["Champion"]
    books = [("fresh", "LIBFRESH", "Fresh and In-Training", fresh), ("rookie", "LIBROOKIE", "Rookie", shelf["Rookie"]),
             ("champa", "LIBCHAMPA", "Champions A to K", [t for t in champs if L.names[t][0] < CHAMP_SPLIT]),
             ("champb", "LIBCHAMPB", "Champions L to Z", [t for t in champs if L.names[t][0] >= CHAMP_SPLIT]),
             ("ult", "LIBULT", "Ultimate", shelf["Ultimate"]), ("mega", "LIBMEGA", "Mega", shelf["Mega"])]
    files = {}
    for key, name, title, members in books:
        files[name] = g.shelf_script(name, title, members)
    files["LIBRARY"] = g.library_script([(k, n) for k, n, _, _ in books])
    files["GABUDAY"], order = g.gabuday_script()
    files["gabumon_room"] = g.room_script()
    g.check_houses()
    files["meadow_gabumon_DRAFT"] = g.meadow_draft()
    sizes = {}
    for name, text in files.items():
        (out / f"{name}.dws").write_text(text, encoding="utf-8", newline="\n")
        if "#lift" in text or name.endswith("DRAFT"):
            continue
        body = re.sub(r"\$ID_\w+|\$SCRIPT|\$SCREEN", "1", text)
        try:
            data, _ = A.assemble(body, name, pad=False, max_size=None)
        except Exception as e:   # noqa: BLE001
            g.probs.append(f"{name}: does not assemble: {e}")
            continue
        sizes[name] = len(data)
        if len(data) > A.MAX_SIZE:
            g.probs.append(f"{name}: {len(data)} bytes > {A.MAX_SIZE}")
    reg = {
        "_note": "rows to merge into work/maps/file_city_south.json for the library (generated by library_dws.py); "
                 "LIBRARY.dws's way out goes to the meadow's arrival LIBDOOR; the room: work/out/library_room/LIBRARY "
                 "(fcs_looks/library_room.py A), Gabumon at the desk's open end",
        "screens": [{"screen": LIB_SCREEN, "file": "LIBRARY", "map": "work/out/library_room/LIBRARY",
                     "name": "Library", "script": f"{OUT_REL}/LIBRARY.dws",
                     "npcs": [{"from": 209, "slot": 1, "pos": [-320, 255], "rotation": 3072,
                               "set": {"script": 5, "follow_mode": 2, "tracking_range": 1600}}]}],
        "overrides": [{"screen": 209, "script": f"{OUT_REL}/gabumon_room.dws"}],
        "_house_note": f"Jijimon's houses: each override's npc_copies gets this record (number {HOUSE_RECORD}, after the "
                       "screen's retail records and 205's Devimon copy); their .dws carry house_head() / house_talk()",
        "house_npc_copies": {str(s): g.house_npc_copy(s) for s in HOUSES},
        "scripts": [{"name": n, "script": f"{OUT_REL}/{n}.dws"} for _, n, _, _ in books]
        + [{"name": "GABUDAY", "script": f"{OUT_REL}/GABUDAY.dws"}],
    }
    (out / "registry.json").write_text(json.dumps(reg, indent=1) + "\n", encoding="utf-8", newline="\n")
    (out / "fcs_variants_DRAFT.json").write_text(json.dumps({"_note": "DRAFT, not wired: screen 239's \"variants\" "
                                                              "once the library's look files exist", "variants":
                                                              variant_rows()}, indent=1) + "\n", encoding="utf-8",
                                                  newline="\n")
    gated = list(g.gated)
    (out / "gated.txt").write_text("Kept back until Diaboromon is beaten (trigger 789):\n" +
                                   "\n".join("  " + x for x in gated) + "\n", encoding="utf-8", newline="\n")
    (out / "pool.txt").write_text("Gabumon's daily pool, in order (the pool is the first N, N = Digimon recruited):\n" +
                                  "\n".join(f"  {k + 1:2}. {L.names[t]}" for k, t in enumerate(order)) + "\n",
                                  encoding="utf-8", newline="\n")
    for name, n in sizes.items():
        print(f"  {name:10} {n:6} B")
    print(f"pool {len(order)} Champions; gated {len(gated)}; problems {len(g.probs)}")
    for p in g.probs:
        print("  !! " + p)
    return 1 if g.probs else 0


if __name__ == "__main__":
    sys.exit(main())
