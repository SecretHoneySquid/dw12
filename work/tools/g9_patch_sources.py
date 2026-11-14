# G9: new screens in the game code: their MAP_ENTRIES rows, loading names, file table rows (new files, and DG.SCN / retail maps moved into DW12MAP.BIN), DG.SCN read through the file table, runMapHeadScript sending a new screen to its own script's map head, the daily counters mod scripts ask for, screen variants (loadMap picks a screen's map + background file by triggers and readMapTFS keeps reading that pick), NPC record overlays (loadMapDigimon swaps in records by trigger and hour), and the optional reset of a lost or fled story battle's set party (pstat 0xFA).
#   python g9_patch_sources.py <dw1 decomp root> <g9_manifest.json> --base SECTOR
# SECTOR: where DW12MAP.BIN's contents start on the disc (inside DW12.BIN, after the tech blocks: g3_build.py places
# them); the manifest's sector offsets count from it.
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

a = sys.argv[1:]
G.root = Path(a[0])
man = json.loads(Path(a[1]).read_text(encoding="utf-8"))
base = int(a[a.index("--base") + 1], 0)
HEAD_SECTION = 0x100
NAME_WIDTH = 24   # US loading names are centred in 24 characters ("      Native Forest     ")


def row(name):
    sec, size = man["files"][name]
    return f'{{ 0x{base + sec:08x}, 0x{size:08x}, "{name}" }}'


# --- file table: moved files keep their row, new files go before the terminator
def ftable(s):
    alias_rows = []   # a retail file under a variant's name: the retail row's own sector and size
    for alias, name in man.get("aliases", {}).items():
        m = re.search(rf'\{{ (0x[0-9a-f]{{8}}), (0x[0-9a-f]{{8}}), "{re.escape(name)}" \}}', s)
        if not m:
            sys.exit(f"file table: no row {name} for {alias}")
        alias_rows.append(f'{{ {m.group(1)}, {m.group(2)}, "{alias}" }}')
    for name in man["repoint"]:
        s = G.rsub(s, rf'\{{ 0x[0-9a-f]{{8}}, 0x[0-9a-f]{{8}}, "{re.escape(name)}" \}}', row(name), 1)
    if man["add"] or alias_rows:
        n = int(re.search(r"FileEntry FILE_OFFSET_TABLE\[(\d+)\] = \{", s).group(1))
        s = G.rsub(s, r"FileEntry FILE_OFFSET_TABLE\[\d+\] = \{", f"FileEntry FILE_OFFSET_TABLE[{n + len(man['add']) + len(alias_rows)}] = {{", 1)
        rows = "".join(f"\t{row(k)}, /* dw12 G9 */\n" for k in man["add"])
        rows += "".join(f"\t{r}, /* dw12 G9: a retail file under a variant's name */\n" for r in alias_rows)
        s = G.rep(s, '\t{ 0x00000000, 0x00000000, "NULL" },', rows + '\t{ 0x00000000, 0x00000000, "NULL" },')
    return s


G.edit("src/main/file_table_us.c", ftable)


# --- screens: MAP_ENTRIES rows (the free ones are empty) and new loading names
def map_c(s):
    body_at = s.index("MapEntry MAP_ENTRIES[255] = {")
    rows = list(re.finditer(r'\{\s*"(\w*)",((?:\s*0x[0-9a-fA-F]+,?){6})\s*\}', s[body_at:]))
    for sc in sorted(man["screens"], key=lambda r: -r["screen"]):   # from the back: earlier spans stay valid
        m = rows[sc["screen"]]
        if m.group(1):
            sys.exit(f"MAP_ENTRIES[{sc['screen']}] is {m.group(1)}, not free")
        vals = [sc["images8"], sc["images4"], sc["flags"], sc["doors"], sc["toilet"], sc["loading_name"]]
        new = '{\n\t\t"' + sc["file"] + '", /* dw12 G9 */\n' + "".join(f"\t\t0x{v & 0xFF:02x},\n" for v in vals) + "\t}"
        s = s[:body_at + m.start()] + new + s[body_at + m.end():]
    if man["names"]:
        s = G.rep(s, "char *MAP_NAME_PTR[70] = {", f"char *MAP_NAME_PTR[{70 + len(man['names'])}] = {{")
        extra = "".join(f"\tSTR_MAP_NAME_DW12_{k},\n" for k in range(len(man["names"])))
        s = G.rep(s, "\tSTR_MAP_NAME_AMIDA_FOREST,\n};", "\tSTR_MAP_NAME_AMIDA_FOREST,\n" + extra + "};")
    if man.get("variants"):
        s = map_variants(s, man["variants"])
    return s


def map_variants(s, variants):
    """Screen variants: loadMap picks a screen's map and background file by triggers (the first row whose trigger is
    set; none = the screen's own file) and keeps the pick, so readMapTFS (the background re-read after battles,
    evolutions, menus) reads the same look until the next map load."""
    # 2026-11-14 (the library: only with Gabumon): a row may name a second trigger, "also", that must be set too.
    # Only when some row has one does the table get the field; without, the code is exactly as before.
    also = any(v.get("also") for v in variants)
    rows = "".join(f'\t{{ {v["screen"]}, {v["trigger"]}, ' + (f'{v.get("also", 0)}, ' if also else "")
                   + f'"{v["file"]}" }},\n' for v in variants)
    code = ("/* dw12 G9: screen variants (g9 registry \"variants\"): when a screen loads, the first row whose trigger is "
            "set gives\n * its map and background file. The pick is kept for the background re-reads (readMapTFS after "
            "battles,\n * evolutions, menus) until the next map load, so the picture always matches the loaded map. */\n"
            + ("/* A row's 'also' (not 0): a second trigger that must be set too. */\n" if also else "")
            + "typedef struct {\n\tint16_t screen;\n\tuint16_t trigger;\n" + ("\tuint16_t also;\n" if also else "")
            + "\tchar *file;\n} Dw12MapVariant;\n\n"
            f"Dw12MapVariant DW12_MAP_VARIANTS[{len(variants)}] = {{\n{rows}}};\n"
            "int16_t DW12_MAP_VARIANT_SCREEN = -1; /* initialized: new .bss is dropped (G7) */\n"
            "char *DW12_MAP_VARIANT_FILE = \"\";\n\n"
            "void dw12PickMapFile(int32_t mapId);\nchar *dw12MapFile(int32_t mapId);\n\n"
            "void dw12PickMapFile(int32_t mapId)\n{\n\tint32_t i;\n\n\tDW12_MAP_VARIANT_SCREEN = mapId;\n"
            "\tDW12_MAP_VARIANT_FILE = MAP_ENTRIES[mapId].filename;\n"
            f"\tfor (i = 0; i < {len(variants)}; i++) {{\n"
            "\t\tif (DW12_MAP_VARIANTS[i].screen == mapId && isTriggerSet(DW12_MAP_VARIANTS[i].trigger)"
            + (" &&\n\t\t    (DW12_MAP_VARIANTS[i].also == 0 || isTriggerSet(DW12_MAP_VARIANTS[i].also))" if also else "")
            + ") {\n"
            "\t\t\tDW12_MAP_VARIANT_FILE = DW12_MAP_VARIANTS[i].file;\n\t\t\tbreak;\n\t\t}\n\t}\n}\n\n"
            "char *dw12MapFile(int32_t mapId)\n{\n\tif (mapId == DW12_MAP_VARIANT_SCREEN) {\n"
            "\t\treturn DW12_MAP_VARIANT_FILE;\n\t}\n\treturn MAP_ENTRIES[mapId].filename;\n}\n\n")
    s = G.rep(s, "void loadMap(int16_t mapId)\n{", code + "void loadMap(int16_t mapId)\n{")
    s = G.rep(s, "\toffsets = (int32_t *)GENERAL_BUFFER_PTR;\n\tif (SKIP_MAP_FILE_READ == 0) {\n"
                 "\t\tbuildMapPath(path, MAP_ENTRIES[mapId].filename, MAP_FILE_EXT_MAP, mapId);",
              "\toffsets = (int32_t *)GENERAL_BUFFER_PTR;\n\tdw12PickMapFile(mapId); /* dw12 G9: screen variants */\n"
              "\tif (SKIP_MAP_FILE_READ == 0) {\n\t\tbuildMapPath(path, dw12MapFile(mapId), MAP_FILE_EXT_MAP, mapId);")
    s = G.rep(s, "\tbuildMapPath(path, MAP_ENTRIES[mapId].filename, MAP_FILE_EXT_TFS, mapId);",
              "\tbuildMapPath(path, dw12MapFile(mapId), MAP_FILE_EXT_TFS, mapId); /* dw12 G9: the loaded look */")
    return s


if man["screens"] or man["names"]:   # nothing to change for a text-only build
    G.edit("src/main/map.c", map_c)

if man["names"]:
    def centred(t):
        if len(t) > NAME_WIDTH:
            sys.exit(f"loading name {t!r}: more than {NAME_WIDTH} characters")
        left = (NAME_WIDTH - len(t) + 1) // 2
        return " " * left + t + " " * (NAME_WIDTH - len(t) - left)
    entries = "".join(f"    STR_MAP_NAME_DW12_{k}:\n      ja: {json.dumps(t)}\n      en_us: {json.dumps(centred(t))}\n"
                      f"      en_eu: {json.dumps(t)}\n" for k, t in enumerate(man["names"]))
    G.edit("text/main/map.yaml", lambda s: G.rep(
        s, '      en_us: "      Amida Forest      "\n      en_eu: Amida Forest\n',
        '      en_us: "      Amida Forest      "\n      en_eu: Amida Forest\n' + entries))


# --- scripts: DG.SCN found through FILE_OFFSET_TABLE (its grown copy has no ISO path); new screens' map heads
def script_interp(s):
    s = G.rep(s, "\tif (LOAD_FILE_SECTION_STARTPOS == 0) {\n\t\tpath[0] = '\\\\';\n\t\tstrcpy(&path[1], filename);\n"
                 "\t\tstrcat(path, MAIN_D_801345F0);\n\t\tif (CdSearchFile(&file, path) == 0) {\n\t\t\treturn;\n\t\t}\n",
              "\tif (LOAD_FILE_SECTION_STARTPOS == 0) {\n"
              "\t\t/* dw12 G9: through FILE_OFFSET_TABLE like readFile (the mod's grown DG.SCN has no ISO path) */\n"
              "\t\tstrcpy(path, filename);\n\t\tif (lookupFileTable(&dw12Lookup, path) == 0) {\n\t\t\treturn;\n\t\t}\n"
              "\t\tfile.pos = dw12Lookup.pos;\n")
    s = G.rep(s, "{\n\tCdlFILE file;\n\tchar path[64];\n\tuint8_t mode;\n",
              "{\n\tCdlFILE file;\n\tFileLookup dw12Lookup;\n\tchar path[64];\n\tuint8_t mode;\n")
    red = {int(k): v for k, v in man.get("redirects", {str(r["screen"]): r["script"] for r in man["screens"]}).items()}
    if red:
        lo, hi = min(red), max(red)
        table = ", ".join(str(red.get(n, 0)) for n in range(lo, hi + 1))
        s = G.rep(s, "// clang-format off\nvoid runMapHeadScript(section)\n\tuint8_t section;\n// clang-format on\n{\n"
                     "\tcallScriptSection(0, section, 1);\n\ttickScript();\n}",
                  f"/* dw12 G9: screens added by the mod, and retail screens it takes over, have their map head in "
                  f"their own script (section "
                  f"0x{HEAD_SECTION:X}) */\nuint16_t DW12_SCREEN_SCRIPT[{hi - lo + 1}] = {{ {table} }};\n\n"
                  "// clang-format off\nvoid runMapHeadScript(section)\n\tuint8_t section;\n// clang-format on\n{\n"
                  "\t/* dw12 G9: the arrival exit for map heads (pstat 0xD1: no retail or mod script uses it; not\n"
                  "\t * saved, >= 0x23): Jijimon's houses tell the door (exit 0) from the lost-life / rescue scenes\n"
                  "\t * (DOOA / MURD setDeathMap: exit 1) */\n"
                  "\twritePStat(0xd1, CURRENT_EXIT);\n"
                  f"\tif (section >= {lo} && section <= {hi} && DW12_SCREEN_SCRIPT[section - {lo}] != 0) {{\n"
                  f"\t\tcallScriptSection(DW12_SCREEN_SCRIPT[section - {lo}], 0x{HEAD_SECTION:X}, 1);\n"
                  "\t} else {\n\t\tcallScriptSection(0, section, 1);\n\t}\n\ttickScript();\n}")
    if man.get("battle_party_reset"):   # a lost or fled story battle leaves its set party (pstat 0xFA) behind
        s = G.rep(s, "\t\t\toutcome = startBattle(MAIN_D_80134F9C);\n\t\t\twritePStat(0xff, outcome);\n",
                  "\t\t\toutcome = startBattle(MAIN_D_80134F9C);\n\t\t\twritePStat(0xff, outcome);\n"
                  "\t\t\tif (outcome == -1 || outcome == 0) {\n"
                  "\t\t\t\t/* dw12 G9: lost or fled: the script does not come back to clear its set party, and a\n"
                  "\t\t\t\t * later wild battle would read it (the Battle Tower's fights can be lost) */\n"
                  "\t\t\t\twritePStat(0xfa, 0);\n\t\t\t}\n")
    return s


G.edit("src/main/script_interp.c", script_interp)


# --- NPC record overlays (registry "npc_overlays"): records swapped in at map load by trigger and hour
def npc_overlays(s, rows):
    """loadMapDigimon reads the map's NPC records into MAP_DIGIMON_TABLE / NPC_ENTITIES; at its end each overlay row
    whose screens, triggers and hours hold replaces its slot's record with its own (same field order as the .MAP),
    so the map head can place a Digimon the screen's file does not have (SET_DIGIMON checks the slot's type)."""
    data, table = [], []
    for r in rows:
        trig = (r["triggers"] + [0xFFFF] * 4)[:4]
        also = (r.get("also", []) + [0xFFFF] * 4)[:4]   # rows made before "also": none (no condition)
        until = (r["until"] + [0xFFFF] * 2)[:2]
        came = ([v for pair in r["from"] for v in pair] + [0xFF] * 8)[:8]
        table.append(f"\t{{ {r['first']}, {r['last']}, {r['slot']}, {r['hours'][0]}, {r['hours'][1]}, 0, "
                     f"{{ {', '.join(str(t) for t in until)} }}, {{ {', '.join(str(t) for t in trig)} }}, "
                     f"{{ {', '.join(str(v) for v in came)} }}, {len(data)}, {r['flag']}, "
                     f"{{ {', '.join(str(t) for t in also)} }} }},\n")
        data += r["record"]
    words = ",\n".join("\t" + ", ".join(str(v) for v in data[i:i + 16]) for i in range(0, len(data), 16))
    code = ("/* dw12 G9: NPC record overlays (g9 registry \"npc_overlays\", g9_maps.py): when a screen first..last loads with\n"
            " * one of the row's triggers set (0xffff: unused; none: always), one of its `also` triggers set too (none: no\n"
            " * condition), none of its `until` triggers set, the hour in\n"
            " * from..to-1 (wrapping past midnight; from == to: all day) and, when it has `came` ranges (pairs, 0xff:\n"
            " * unused), the Tamer coming from a screen in one of them (PREVIOUS_SCREEN: changeMap sets it before the map\n"
            " * head's SET_SCRIPT loads the map), slot's record is replaced by the row's (the .MAP's field order, from data).\n"
            " * The map head places it under the same conditions; a row's flag pstat (-1: none) says whether it applied. */\n"
            "typedef struct {\n\tuint8_t first;\n\tuint8_t last;\n\tuint8_t slot;\n\tuint8_t hourFrom;\n\tuint8_t hourTo;\n"
            "\tuint8_t pad;\n\tuint16_t until[2];\n\tuint16_t triggers[4];\n\tuint8_t came[8];\n\tint16_t data;\n"
            "\tint16_t flag;\n\tuint16_t also[4];\n} Dw12NpcOverlay;\n\n"
            "extern uint8_t PREVIOUS_SCREEN;\nvoid writePStat(int32_t id, int32_t value);\n"
            f"Dw12NpcOverlay DW12_NPC_OVERLAYS[{len(rows)}] = {{\n{''.join(table)}}};\n"
            f"int16_t DW12_NPC_OVERLAY_DATA[{len(data)}] = {{\n{words}\n}};\n"
            "void dw12ReadNpcRecord(int16_t *rec, int32_t slot);\nvoid dw12ApplyNpcOverlays(int32_t mapId);\n\n"
            "/* one NPC record into slot, as loadMapDigimon reads the map's */\n"
            "void dw12ReadNpcRecord(int16_t *rec, int32_t slot)\n{\n\tStats *stats;\n\tMapDigimonPath *path;\n"
            "\tint32_t count;\n\tint32_t j;\n\n"
            "\tMAP_DIGIMON_TABLE[slot].typeId = *rec++;\n\tMAP_DIGIMON_TABLE[slot].followMode = *rec++;\n"
            "\tMAP_DIGIMON_TABLE[slot].posX = *rec++;\n\tMAP_DIGIMON_TABLE[slot].posY = *rec++;\n"
            "\tMAP_DIGIMON_TABLE[slot].posZ = *rec++;\n\tMAP_DIGIMON_TABLE[slot].rotX = *rec++;\n"
            "\tMAP_DIGIMON_TABLE[slot].rotY = *rec++;\n\tMAP_DIGIMON_TABLE[slot].rotZ = *rec++;\n"
            "\tMAP_DIGIMON_TABLE[slot].trackingRange = *rec++;\n\tNPC_ENTITIES[slot].unk2 = *rec++;\n"
            "\tNPC_ENTITIES[slot].scriptId = *rec++;\n\tstats = &NPC_ENTITIES[slot].digimonEntity.stats;\n"
            "\tstats->base.hp = *rec++;\n\tstats->base.mp = *rec++;\n\tstats->current.currentHP = *rec++;\n"
            "\tstats->current.currentMP = *rec++;\n\tstats->base.off = *rec++;\n\tstats->base.def = *rec++;\n"
            "\tstats->base.speed = *rec++;\n\tstats->base.brain = *rec++;\n\tNPC_ENTITIES[slot].bits = *rec++;\n"
            "\tstats->current.chargeMode = *rec++;\n\tNPC_ENTITIES[slot].unk1 = *rec++;\n"
            "\tfor (j = 0; j < 4; j++) {\n\t\tstats->base.moves[j] = *rec++;\n\t}\n"
            "\tfor (j = 0; j < 4; j++) {\n\t\tstats->base.movesPrio[j] = *rec++;\n\t}\n"
            "\tNPC_ENTITIES[slot].flee.vx = *rec++;\n\tNPC_ENTITIES[slot].flee.vy = *rec++;\n"
            "\tNPC_ENTITIES[slot].flee.vz = *rec++;\n\tMAP_DIGIMON_TABLE[slot].animation = 0;\n"
            "\tpath = &MAP_DIGIMON_TABLE[slot].path;\n\tcount = *rec++;\n"
            "\tfor (j = 0; j < 8; j++) {\n\t\tpath->aiSections[j] = *rec++;\n\t}\n"
            "\tfor (j = 0; j < 8; j++) {\n\t\tif (j < count) {\n\t\t\tpath->waypoints[j].vx = *rec++;\n"
            "\t\t\tpath->waypoints[j].vy = *rec++;\n\t\t\tpath->waypoints[j].vz = *rec++;\n\t\t} else {\n"
            "\t\t\tpath->waypoints[j].vx = path->waypoints[j].vy = path->waypoints[j].vz = 0;\n\t\t}\n\t}\n"
            "\tpath->activeSection = 0;\n}\n\n"
            "void dw12ApplyNpcOverlays(int32_t mapId)\n{\n\tDw12NpcOverlay *row;\n\tint32_t i;\n\tint32_t k;\n"
            "\tint32_t on;\n\n"
            "\tif ((MAP_ENTRIES[mapId].flags & 0x80) == 0) {\n\t\treturn;\n\t}\n"
            f"\tfor (i = 0; i < {len(rows)}; i++) {{\n\t\trow = &DW12_NPC_OVERLAYS[i];\n"
            "\t\tif (mapId < row->first || mapId > row->last) {\n\t\t\tcontinue;\n\t\t}\n"
            "\t\ton = row->triggers[0] == 0xffff;\n\t\tfor (k = 0; k < 4; k++) {\n"
            "\t\t\tif (row->triggers[k] != 0xffff && isTriggerSet(row->triggers[k])) {\n\t\t\t\ton = 1;\n\t\t\t}\n\t\t}\n"
            "\t\tif (row->also[0] != 0xffff) {\n\t\t\tk = 0;\n"
            "\t\t\twhile (k < 4 && !(row->also[k] != 0xffff && isTriggerSet(row->also[k]))) {\n\t\t\t\tk++;\n\t\t\t}\n"
            "\t\t\ton = on && k < 4;\n\t\t}\n"
            "\t\tfor (k = 0; k < 2; k++) {\n"
            "\t\t\tif (row->until[k] != 0xffff && isTriggerSet(row->until[k])) {\n\t\t\t\ton = 0;\n\t\t\t}\n\t\t}\n"
            "\t\tif (row->came[0] != 0xff) {\n\t\t\tk = 0;\n"
            "\t\t\twhile (k < 8 && row->came[k] != 0xff &&\n"
            "\t\t\t       !(PREVIOUS_SCREEN >= row->came[k] && PREVIOUS_SCREEN <= row->came[k + 1])) {\n"
            "\t\t\t\tk += 2;\n\t\t\t}\n"
            "\t\t\ton = on && k < 8 && row->came[k] != 0xff;\n\t\t}\n"
            "\t\tif (row->hourFrom < row->hourTo) {\n\t\t\ton = on && HOUR >= row->hourFrom && HOUR < row->hourTo;\n"
            "\t\t} else if (row->hourFrom > row->hourTo) {\n"
            "\t\t\ton = on && (HOUR >= row->hourFrom || HOUR < row->hourTo);\n\t\t}\n"
            "\t\tif (on) {\n\t\t\tdw12ReadNpcRecord(&DW12_NPC_OVERLAY_DATA[row->data], row->slot);\n\t\t}\n"
            "\t\tif (row->flag >= 0) {\n\t\t\twritePStat(row->flag, on);\n\t\t}\n\t}\n}\n\n")
    head = "void loadMapDigimon(int16_t *data, int16_t mapId)\n{"
    s = G.rep(s, head, code + head)
    return G.rep(s, "\t\t\tpath->activeSection = 0;\n\t\t}\n\t}\n}\n\nvoid loadNPCModel(",
                 "\t\t\tpath->activeSection = 0;\n\t\t}\n\t}\n"
                 "\tdw12ApplyNpcOverlays(mapId); /* dw12 G9: NPC record overlays */\n}\n\nvoid loadNPCModel(")


if man.get("npc_overlays"):
    G.edit("src/main/overworld.c", lambda s: npc_overlays(s, man["npc_overlays"]))


# --- the registry's daily counters: counted up at midnight with the game's own (pstats 0x1C-0x1F, stuck at 0xFF)
if man.get("daily_pstats"):
    adds = "".join(f"\tv = readPStat(0x{p:02x});\n\tif (v != 0xff) {{\n\t\tv++;\n\t\twritePStat(0x{p:02x}, v);\n\t}}\n"
                   for p in man["daily_pstats"])
    G.edit("src/main/script_common.c", lambda s: G.rep(
        s, "\tv = readPStat(2);\n\tif (v != 0xff) {\n\t\tv &= 0x7f;",
        "\t/* dw12 G9: the mod's daily counters */\n" + adds + "\tv = readPStat(2);\n\tif (v != 0xff) {\n\t\tv &= 0x7f;"))
print(f"G9: {len(man['screens'])} new screens ({', '.join(str(r['screen']) for r in man['screens'])}), "
      f"{len(man['names'])} new names, {len(man['add'])} new files, moved: {', '.join(man['repoint']) or 'none'}")
