# Apply the G1 source changes to a clean DW1 decomp tree: new partner type 180 "Veedramon" (Greymon's rig), compact partner rows, unsigned evolution IDs.
#   python g1_patch_sources.py <dw1 root> [--veed SECTOR:SIZE] [--alltim SECTOR:SIZE] [--size NAME=SIZE ...] [--test-starter]
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as E  # noqa: E402
from dw1_src_edit import append_rows, array_body, edit, flat, groups, rep, rsub  # noqa: E402,F401

NEW_TYPE = 0xB4      # first new Digimon type (180)
CLONE_OF = 5         # Greymon: rows copied for stats, care data, requirements, sounds
EVOLVES_FROM = 4     # Betamon gains type 180 as an evolution target (Agumon's 6 slots are full)
PARTNER_TABLES = ["RAISE_DATA", "EVOLUTION_REQS", "EVOLUTION_STATS_GAINS", "ITEM_TAKE_DISTANCE", "DIGIMON_VLALL_SOUND_ID"]

root = Path(sys.argv[1])
E.root = root
opts = sys.argv[2:]


def opt(name):
    if name in opts:
        a, b = opts[opts.index(name) + 1].split(":")
        return int(a, 0), int(b, 0)
    return 0, 0


def clean():
    out = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--", "src", "include", "text"],
                         capture_output=True, text=True).stdout
    if out.strip():
        raise SystemExit("decomp sources are not clean; run: git checkout -- src include text\n" + out)


clean()
veed, alltim = opt("--veed"), opt("--alltim")

# --- 1. counts and the partner-row mapping
edit("include/dw/params.h", lambda s: rsub(
    s, r"#define NUM_DIGIMON\t\t180\n#define NUM_PARTNER_DIGIMON\t66\n",
    "#define NUM_DIGIMON\t\t181 /* dw12: 180 original types + new types */\n"
    "#define NUM_PARTNER_DIGIMON\t66\n"
    "#define NUM_ORIGINAL_DIGIMON\t180\n"
    "/* dw12: partner tables keep their 66 original rows, then one row per new type (types >= 180) */\n"
    "#define NUM_PARTNER_ROWS\t(NUM_PARTNER_DIGIMON + NUM_DIGIMON - NUM_ORIGINAL_DIGIMON)\n"
    "#define PARTNER_ROW(type)\t((type) < NUM_ORIGINAL_DIGIMON ? (type) : (type) - NUM_ORIGINAL_DIGIMON + NUM_PARTNER_DIGIMON)\n"
    "#define EVO_PATH_NONE\t\t0xFF\n"
    "/* dw12: a new type borrows cosmetic per-type data (bubble anchor, tech effects, training anims, VS icon)\n"
    "   from its template original type, stored in ORIGINAL_DIGIMON_TYPES (map.c) */\n"
    "extern int16_t ORIGINAL_DIGIMON_TYPES[];\n"
    "#define TEMPLATE_TYPE(type)\t((type) < NUM_ORIGINAL_DIGIMON ? (type) : ORIGINAL_DIGIMON_TYPES[type])\n", 1))

# --- 2. table sizes
edit("src/main/main.c", lambda s: rep(s, "DigimonPara DIGIMON_DATA[180] = {", "DigimonPara DIGIMON_DATA[NUM_DIGIMON] = {"))
edit("src/main/model.c", lambda s: rep(rep(s, "SkeletonBone *DIGIMON_SKELETONS[180] = {", "SkeletonBone *DIGIMON_SKELETONS[NUM_DIGIMON] = {"),
                                       "char *PTR_DIGIMON_FILE_NAMES[180] = {", "char *PTR_DIGIMON_FILE_NAMES[NUM_DIGIMON] = {"))
edit("src/main/map.c", lambda s: rep(s, "int16_t ORIGINAL_DIGIMON_TYPES[180] = {", "int16_t ORIGINAL_DIGIMON_TYPES[NUM_DIGIMON] = {"))
edit("src/main/partner_impl.c", lambda s: rep(rep(s, "RaiseData RAISE_DATA[66] = {", "RaiseData RAISE_DATA[NUM_PARTNER_ROWS] = {"),
                                              "int8_t ITEM_TAKE_DISTANCE[66] = {", "int8_t ITEM_TAKE_DISTANCE[NUM_PARTNER_ROWS] = {"))
edit("include/dw/partner.h", lambda s: rep(rep(s, "extern RaiseData RAISE_DATA[66];", "extern RaiseData RAISE_DATA[NUM_PARTNER_ROWS];"),
                                           "#include <dw/types.h>\n", "#include <dw/params.h>\n#include <dw/types.h>\n"))
edit("src/main/partner.c", lambda s: rep(s, "extern int8_t ITEM_TAKE_DISTANCE[66];", "extern int8_t ITEM_TAKE_DISTANCE[NUM_PARTNER_ROWS];"))
edit("src/main/evolution.c", lambda s: rep(rep(rep(s,
     "EvoRequirements EVOLUTION_REQS[63] = {", "EvoRequirements EVOLUTION_REQS[NUM_PARTNER_ROWS] = {"),
     "EvoStatsGains EVOLUTION_STATS_GAINS[66] = {", "EvoStatsGains EVOLUTION_STATS_GAINS[NUM_PARTNER_ROWS] = {"),
     "EvolutionPath EVOLUTION_PATHS[62] = {", "EvolutionPath EVOLUTION_PATHS[NUM_PARTNER_ROWS - 1] = {"))
edit("include/dw/evl.h", lambda s: rep(rep(rep(rep(s,
     "extern EvolutionPath EVOLUTION_PATHS[62];", "extern EvolutionPath EVOLUTION_PATHS[NUM_PARTNER_ROWS - 1];"),
     "extern EvoRequirements EVOLUTION_REQS[63];", "extern EvoRequirements EVOLUTION_REQS[NUM_PARTNER_ROWS];"),
     "\tint8_t from[5];", "\tuint8_t from[5];"), "\tint8_t to[6];", "\tuint8_t to[6];"))
edit("src/main/sound.c", lambda s: rep(rep(s,
     "uint8_t DIGIMON_VLALL_SOUND_ID[NUM_PARTNER_DIGIMON] = {", "uint8_t DIGIMON_VLALL_SOUND_ID[NUM_PARTNER_ROWS] = {"),
     "if ((type > 0) && (type < 66)) {", "if ((type > 0) && (PARTNER_ROW(type) < NUM_PARTNER_ROWS)) {"))
edit("src/main/file_table_us.c", lambda s: rep(s, "FileEntry FILE_OFFSET_TABLE[819] = {", "FileEntry FILE_OFFSET_TABLE[820] = {"))
# loadVLALL (voice bank after evolution / reincarnation) has its own partner-range check
edit("src/main/sound_async.c", lambda s: rep(s, "if ((idx >= 1) && (idx <= 0x41)) {",
                                             "if ((idx >= 1) && (PARTNER_ROW(idx) < NUM_PARTNER_ROWS)) {"))

# --- 3. index every partner table through PARTNER_ROW()
wrapped = 0
for p in list((root / "src").rglob("*.c")) + list((root / "include").rglob("*.h")):
    if "_bss_" in p.name or p.name.startswith("file_table_"):
        continue
    s = p.read_text(encoding="utf-8")
    t = s
    for name in PARTNER_TABLES:
        def wrap(m, name=name):
            inner = m.group(1)
            if not inner.strip() or inner.startswith(("NUM_", "PARTNER_ROW(")):
                return m.group(0)
            return f"{name}[PARTNER_ROW({inner})]"
        t, n = re.subn(rf"\b{name}\[((?:[^\[\]]|\[[^\[\]]*\])*)\]", wrap, t)
        wrapped += sum(1 for _ in re.finditer(rf"\b{name}\[PARTNER_ROW\(", t)) - sum(1 for _ in re.finditer(rf"\b{name}\[PARTNER_ROW\(", s))
    if t != s:
        p.write_text(t, encoding="utf-8")
print(f"partner-table index sites wrapped: {wrapped}")

# --- 4. evolution code: unsigned path entries, int32 target/currentBest, PARTNER_ROW for path rows
def evo(s):
    s = rsub(s, r"int8_t \*targetPtr;", "uint8_t *targetPtr;", 3)
    s = rsub(s, r"\*targetPtr == -1", "*targetPtr == EVO_PATH_NONE", 3)
    s = rsub(s, r"EVOLUTION_PATHS\[currentDigimon - 1\]", "EVOLUTION_PATHS[PARTNER_ROW(currentDigimon) - 1]", 3)
    s = rsub(s, r"int8_t calculateRequirementScore\(int32_t current, int8_t target,(\s+)int8_t isMaxCM, int8_t isMaxBattles,(\s+)int8_t currentBest\)",
             r"int8_t calculateRequirementScore(int32_t current, int32_t target,\1int8_t isMaxCM, int8_t isMaxBattles,\2int32_t currentBest)", 2)
    return s
edit("src/main/evolution.c", evo)

# --- 5. evolution chart: only ids 1..62 have chart boxes; 0xFF (none) and new types are skipped
def chart(s):
    s = rep(s, "#include <text/main/game_menu.h>\n",
            "#include <text/main/game_menu.h>\n\n/* dw12: the chart has boxes for types 1..62 only */\n#define EVO_CHART_ID_OK(id) ((id) > 0 && (id) <= 0x3e)\n")
    for f in ("from[i]", "to[i]"):
        s = rep(s, f"if (EVOLUTION_PATHS[CHART_SELECTED_DIGIMON - 1].{f} != -1) {{",
                f"if (EVO_CHART_ID_OK(EVOLUTION_PATHS[CHART_SELECTED_DIGIMON - 1].{f})) {{")
    for f in ("from[j]", "to[j]"):
        s = rep(s, f"if (EVOLUTION_PATHS[CHART_SELECTED_DIGIMON - 1].{f} > 0) {{",
                f"if (EVO_CHART_ID_OK(EVOLUTION_PATHS[CHART_SELECTED_DIGIMON - 1].{f})) {{")
        s = rep(s, f"id = EVOLUTION_PATHS[CHART_SELECTED_DIGIMON - 1].{f};\n\t\tif (id > 0) {{",
                f"id = EVOLUTION_PATHS[CHART_SELECTED_DIGIMON - 1].{f};\n\t\tif (EVO_CHART_ID_OK(id)) {{")
    return s
edit("src/main/game_menu.c", chart)

# --- 6. model loader accepts the new types
edit("src/main/model.c", lambda s: rsub(s, r">= 0x[bB]4\b", ">= NUM_DIGIMON", 4))

# --- 6b. async model loads (evolution, reincarnation) locate the MMD through FILE_OFFSET_TABLE, like the sync loads.
# The queue's own CdSearchFile needs a real ISO path ("CHDAT/MMD6/VEED.MMD" does not exist), so it retried forever.
edit("src/main/model.c", lambda s: rep(
    s, "\taddFileReadRequestPath(path, (uint8_t *)buffer, readComplete, 0, 0);\n",
    "\t{\n"
    "\t\t/* dw12: use FILE_OFFSET_TABLE, not the queue's CdSearchFile (new types have no ISO path) */\n"
    "\t\tFileLookup lookup;\n\n"
    "\t\tlookupFileTable(&lookup, path);\n"
    "\t\taddFileReadRequest(path, (uint8_t *)buffer, readComplete, 0, 0, &lookup.pos, lookup.size);\n"
    "\t}\n"))

# --- 7. data rows for type 180
def digimon_data(s):
    a, b = array_body(s, r"DigimonPara DIGIMON_DATA\[NUM_DIGIMON\] = \{")
    row = groups(s[a:b])[CLONE_OF].replace("DIGIMON_PARA_NAME(GREYMON)", "DIGIMON_PARA_NAME(VEEDRAMON)")
    return append_rows(s, r"DigimonPara DIGIMON_DATA\[NUM_DIGIMON\] = \{", ["/* dw12 type 180 */ " + row])
edit("src/main/main.c", digimon_data)

def model_tables(s):
    s = rep(s, "char *PTR_DIGIMON_FILE_NAMES[NUM_DIGIMON] = {",
            'char STR_DIGIMON_FILE_NAME_VEED[] = "VEED";\n\nchar *PTR_DIGIMON_FILE_NAMES[NUM_DIGIMON] = {')
    s = append_rows(s, r"SkeletonBone \*DIGIMON_SKELETONS\[NUM_DIGIMON\] = \{", ["SKELETON_GREYMON"])
    return append_rows(s, r"char \*PTR_DIGIMON_FILE_NAMES\[NUM_DIGIMON\] = \{", ["STR_DIGIMON_FILE_NAME_VEED"])
edit("src/main/model.c", model_tables)
# ORIGINAL_DIGIMON_TYPES[180] = its template (Greymon), and getOriginalType() accepts new types (retail rejects > 0xB0)
edit("src/main/map.c", lambda s: rep(append_rows(s, r"int16_t ORIGINAL_DIGIMON_TYPES\[NUM_DIGIMON\] = \{", [f"0x{CLONE_OF:04x}"]),
                                     "if ((type < 0) || (type > 0xb0)) {",
                                     "if ((type < 0) || (type > 0xb0 && type < NUM_ORIGINAL_DIGIMON) || (type >= NUM_DIGIMON)) {"))

# training animation ids (67 rows) and VS sprite icons are per type: use the template type
for rel, n in (("src/trn/trn_off.c", 5), ("src/trn2/trn2_off.c", 3)):
    edit(rel, lambda s, n=n: rsub(s, r"(TRN2?_TRAINING_ANIM_IDS)\[PARTNER_ENTITY\.digimonEntity\.entity\.type\]",
                                  r"\1[TEMPLATE_TYPE(PARTNER_ENTITY.digimonEntity.entity.type)]", n))
for rel in ("src/vs/vs_select.c", "src/vs/vs_scene.c"):
    def vs(s):
        s = rsub(s, r"\b((?:VS_)?DIGIMON_SPRITE_CLUT)\[type\]", r"\1[TEMPLATE_TYPE(type)]", 1)
        return rsub(s, r"\(\(type - 3\) (%|/) (32|8)\)", r"((TEMPLATE_TYPE(type) - 3) \1 \2)", 2)
    edit(rel, vs)

def partner_rows(s):
    a, b = array_body(s, r"RaiseData RAISE_DATA\[NUM_PARTNER_ROWS\] = \{")
    s = append_rows(s, r"RaiseData RAISE_DATA\[NUM_PARTNER_ROWS\] = \{", [groups(s[a:b])[CLONE_OF]])
    a, b = array_body(s, r"int8_t ITEM_TAKE_DISTANCE\[NUM_PARTNER_ROWS\] = \{")
    return append_rows(s, r"int8_t ITEM_TAKE_DISTANCE\[NUM_PARTNER_ROWS\] = \{", [flat(s[a:b])[CLONE_OF]])
edit("src/main/partner_impl.c", partner_rows)

def sound_rows(s):
    for decl in (r"uint8_t DIGIMON_VLALL_SOUND_ID\[NUM_PARTNER_ROWS\] = \{", r"uint8_t DIGIMON_VBALL_SOUND_ID\[NUM_DIGIMON\] = \{"):
        a, b = array_body(s, decl)
        s = append_rows(s, decl, [flat(s[a:b])[CLONE_OF] + "\t/* dw12: Veedramon (Greymon's) */"])
    return s
edit("src/main/sound.c", sound_rows)

def evo_rows(s):
    a, b = array_body(s, r"EvoRequirements EVOLUTION_REQS\[NUM_PARTNER_ROWS\] = \{")
    reqs = groups(s[a:b])
    s = append_rows(s, r"EvoRequirements EVOLUTION_REQS\[NUM_PARTNER_ROWS\] = \{", [reqs[0]] * 3 + [reqs[CLONE_OF]])  # rows 63..65 unused, 66 = type 180
    a, b = array_body(s, r"EvoStatsGains EVOLUTION_STATS_GAINS\[NUM_PARTNER_ROWS\] = \{")
    gain = groups(s[a:b])[CLONE_OF]
    gain = re.sub(r"0x[0-9a-f]{4}(\s*\})$", f"0x{NEW_TYPE:04x}\\1", gain)
    s = append_rows(s, r"EvoStatsGains EVOLUTION_STATS_GAINS\[NUM_PARTNER_ROWS\] = \{", [gain])
    a, b = array_body(s, r"EvolutionPath EVOLUTION_PATHS\[NUM_PARTNER_ROWS - 1\] = \{")
    paths = groups(s[a:b])
    none5, none6 = ", ".join(["0xff"] * 5), ", ".join(["0xff"] * 6)
    filler = f"{{\n\t\t{{ {none5} }},\n\t\t{{ {none6} }},\n\t}}"
    mine = f"{{\n\t\t{{ 0x{EVOLVES_FROM:02x}, 0xff, 0xff, 0xff, 0xff }},\n\t\t{{ {none6} }},\n\t}}"
    s = append_rows(s, r"EvolutionPath EVOLUTION_PATHS\[NUM_PARTNER_ROWS - 1\] = \{", [filler] * 3 + [mine])
    # give the source Digimon a path to the new type: first free 'to' slot
    a, b = array_body(s, r"EvolutionPath EVOLUTION_PATHS\[NUM_PARTNER_ROWS - 1\] = \{")
    body = s[a:b]
    rows = groups(body)
    src = rows[EVOLVES_FROM - 1]
    inner = groups(src[1:-1])
    to = inner[1]
    if "0xff" not in to:
        raise SystemExit(f"type {EVOLVES_FROM} has no free evolution slot")
    new_src = src.replace(to, to.replace("0xff", f"0x{NEW_TYPE:02x}", 1))
    start = a + body.index(src)
    return s[:start] + new_src + s[start + len(src):]
edit("src/main/evolution.c", evo_rows)

# --- 8. files: VEED.MMD entry, ALLTIM.TIM repointed to the grown copy
def ftable(s):
    s = rep(s, '\t{ 0x00000000, 0x00000000, "NULL" },',
            f'\t{{ 0x{veed[0]:08x}, 0x{veed[1]:08x}, "VEED.MMD" }}, /* dw12 type 180 */\n\t{{ 0x00000000, 0x00000000, "NULL" }},')
    if alltim[1]:
        s = rsub(s, r'\{ 0x000003b6, 0x0032a000, "ALLTIM.TIM" \}', f'{{ 0x{alltim[0]:08x}, 0x{alltim[1]:08x}, "ALLTIM.TIM" }}', 1)
    # --size NAME=SIZE: files rebuilt with a new byte size but the same sector count (e.g. overlays)
    # --file NAME=SECTOR:SIZE: files moved to the end of the disc (outgrew their sectors)
    for k, v in enumerate(opts):
        if v == "--size":
            name, size = opts[k + 1].split("=")
            s = rsub(s, rf'(\{{ 0x[0-9a-f]{{8}}, )0x[0-9a-f]{{8}}(, "{re.escape(name)}" \}})', rf"\g<1>0x{int(size, 0):08x}\2", 1)
        if v == "--file":
            name, val = opts[k + 1].split("=")
            sec, size = (int(x, 0) for x in val.split(":"))
            s = rsub(s, rf'\{{ 0x[0-9a-f]{{8}}, 0x[0-9a-f]{{8}}, "{re.escape(name)}" \}}', f'{{ 0x{sec:08x}, 0x{size:08x}, "{name}" }}', 1)
    return s
edit("src/main/file_table_us.c", ftable)

# --- 9. name
edit("text/main/main.yaml", lambda s: s.rstrip("\n") + "\n    - name: VEEDRAMON\n      ja: ブイドラモン\n      en_us: Veedramon\n")

# --- 10. optional test starter: a new game begins with type 180
if "--test-starter" in opts:
    edit("src/main/main.c", lambda s: rep(rep(s, "partnerId = 0x3;", f"partnerId = 0x{NEW_TYPE:x};"),
                                          "partnerId = 0x11;", f"partnerId = 0x{NEW_TYPE:x};"))
    # initializePartner only gives Agumon (3) / Gabumon (0x11) a first tech; give the test starter Agumon's
    # (tech slot 0 = Spit Fire, also slot 0 of Greymon's list), otherwise its attack animation is anim 0 (idle)
    edit("src/main/partner_impl.c", lambda s: rep(s, "\tif (type == 3) {\n\t\tPARTNER_ENTITY.digimonEntity.stats.base.moves[0] = 0x2e;",
                                                  f"\tif (type == 3 || type == 0x{NEW_TYPE:x}) {{ /* dw12 test starter */\n\t\tPARTNER_ENTITY.digimonEntity.stats.base.moves[0] = 0x2e;"))
# --- 11. optional evolution test: the Grey Claws item (0x47) evolves a Rookie into type 180 instead of Greymon
if "--evo-item-test" in opts:
    edit("src/main/item.c", lambda s: rep(s, "uint8_t EVOLUTION_ITEM_TARGET[44] = {\n\t0x05, 0x09,",
                                          f"uint8_t EVOLUTION_ITEM_TARGET[44] = {{\n\t0x{NEW_TYPE:02x}, 0x09,"))
print("G1 source changes applied" + (" (test starter)" if "--test-starter" in opts else "")
      + (" (Grey Claws -> type 180)" if "--evo-item-test" in opts else "")
      + f"; VEED.MMD {veed}, ALLTIM.TIM {alltim if alltim[1] else 'unchanged'}")
