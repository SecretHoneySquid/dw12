# Apply the G3 source changes on top of G1: one new partner type per built species (181+, own skeleton/MMD/texture slot), cloned from its template type.
#   python g3_patch_sources.py <dw1 root> <species.json> <species build dir> --mmd STEM=SECTOR:SIZE ... [--evo-item-test]
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

FIRST_TYPE = 0xB5    # 181; 180 is G1's Veedramon
G1_TYPES = 181       # NUM_DIGIMON after G1
G1_FILES = 820       # FILE_OFFSET_TABLE size after G1

root, species_json, build = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
opts = sys.argv[4:]
G.root = root
cfg = json.loads(species_json.read_text(encoding="utf-8"))
metas = [json.loads((build / sp["stem"] / f"{sp['stem']}.json").read_text()) for sp in cfg["species"]]
n = len(metas)
types = [FIRST_TYPE + i for i in range(n)]
mmd = {}
for k, v in enumerate(opts):
    if v == "--mmd":
        stem, val = opts[k + 1].split("=")
        mmd[stem] = tuple(int(x, 0) for x in val.split(":"))
missing = [m["stem"] for m in metas if m["stem"] not in mmd]
if missing:
    raise SystemExit(f"no --mmd STEM=SECTOR:SIZE for {missing}")


TAKEN = set(re.findall(r"^    - name: (\w+)$", (root / "text/main/main.yaml").read_text(encoding="utf-8"), re.M))


CNAMES = {sp["stem"]: sp["cname"] for sp in cfg["species"] if sp.get("cname")}
# species.json "drop": [item id, chance 0-100] replaces the template's battle drop (DIGIMON_DATA dropItem / dropChance;
# battle_ui.c drops it when dropChance > randomLimit(100), so 100 always)
SPECIALTY_IDS = {"Fire": 0, "Battle": 1, "Air": 2, "Earth": 3, "Ice": 4, "Mech": 5, "Filth": 6}
# species.json "level" (3 Rookie, 4 Champion, 5 Ultimate) / "specialties" (names, up to 3; 0xff fills)
LEVELS = {sp["stem"]: (sp.get("level"), None if "specialties" not in sp else
                       [SPECIALTY_IDS[x] for x in sp["specialties"]] + [0xFF] * (3 - len(sp["specialties"])))
          for sp in cfg["species"] if "level" in sp or "specialties" in sp}
DROPS = {sp["stem"]: tuple(sp["drop"]) for sp in cfg["species"] if sp.get("drop")}
for _stem, (_item, _chance) in DROPS.items():
    if not (0 <= _item < 0x80 and 0 <= _chance <= 100):
        raise SystemExit(f"{_stem}: \"drop\" wants [item id 0-127, chance 0-100], got {[_item, _chance]}")


def cname(m):
    """C identifier for the name macro / skeleton: species.json "cname" when given (a second type with the same shown
    name, e.g. the final boss DIAX 'Diaboromon' as DIABOROMON_BOSS), else the name in capitals (with _DW12 when a
    retail type has it, e.g. the enemy DemiMeramon's DEMIMERAMON)."""
    if m["stem"] in CNAMES:
        return CNAMES[m["stem"]]
    c = re.sub(r"[^A-Z0-9]", "", m["name"].upper())
    return c + "_DW12" if c in TAKEN else c


_dup = sorted({c for c in map(cname, metas) if [cname(m) for m in metas].count(c) > 1} | ({c for c in CNAMES.values()} & TAKEN))
if _dup:
    raise SystemExit(f"C names used twice (give one species a \"cname\" in species.json): {_dup}")


# --- counts
G.edit("include/dw/params.h", lambda s: G.rep(s, f"#define NUM_DIGIMON\t\t{G1_TYPES} ", f"#define NUM_DIGIMON\t\t{G1_TYPES + n} "))
G.edit("src/main/file_table_us.c", lambda s: G.rep(s, f"FileEntry FILE_OFFSET_TABLE[{G1_FILES}] = {{",
                                                     f"FileEntry FILE_OFFSET_TABLE[{G1_FILES + n}] = {{"))


# --- DIGIMON_DATA: the template's row with its own name, bone count, size and the standard tech list
def digimon_data(s):
    decl = r"DigimonPara DIGIMON_DATA\[NUM_DIGIMON\] = \{"
    a, b = G.array_body(s, decl)
    tmpl_rows = G.groups(s[a:b])
    rows = []
    for t, m in zip(types, metas):
        row = tmpl_rows[m["template"]]
        row = G.rsub(row, r"DIGIMON_PARA_NAME\(\w+\)(\s*)0x[0-9a-f]{8},(\s*)0x[0-9a-f]{4},(\s*)0x[0-9a-f]{4},",
                     lambda x: f"DIGIMON_PARA_NAME({cname(m)}){x.group(1)}0x{m['bone_count']:08x},{x.group(2)}"
                               f"0x{m['radius']:04x},{x.group(3)}0x{m['height']:04x},", 1)
        if m["stem"] in LEVELS:   # species.json "level" / "specialties" (else the template's; G4 sets them for the
            level, specs = LEVELS[m["stem"]]   # proposal's partners, not for opponent-only Digimon: the Mega Cup's)
            # height, type, level, { specialties }
            def lv(x, level=level, specs=specs):
                return (x.group(1) + (f"0x{level:02x}" if level is not None else x.group(2)) + x.group(3)
                        + ("{ " + ", ".join(f"0x{v:02x}" for v in specs) + " }" if specs is not None else x.group(4)))
            row = G.rsub(row, r"(0x[0-9a-f]{4},\s*0x[0-9a-f]{2},\s*)(0x[0-9a-f]{2})(,\s*)(\{[^{}]*\})", lv, 1)
        if m["stem"] in DROPS:   # species.json "drop": [item id, chance in percent] (else the template's)
            item, chance = DROPS[m["stem"]]
            row = G.rsub(row, r"(\{\s*0x[0-9a-f]{2},\s*0x[0-9a-f]{2},\s*0x[0-9a-f]{2}\s*\},\s*)"
                              r"0x[0-9a-f]{2}(,\s*)0x[0-9a-f]{2},",
                         lambda x: f"{x.group(1)}0x{item:02x}{x.group(2)}0x{chance:02x},", 1)
        moves_block = next(g for g in G.groups(row[1:-1]) if len(G.flat(g[1:-1])) == 16)
        moves = G.flat(moves_block[1:-1])
        # the builder's tech list, in its animation-slot order (slot 0x2E + i plays techs[i])
        mine = [f"0x{t:02x}" for t in m["techs"]] if "techs" in m else [moves[p] for p in m["tech_positions"]]
        mine += ["0xff"] * (16 - len(mine))
        new_block = "{\n\t\t\t" + ", ".join(mine[:8]) + ",\n\t\t\t" + ", ".join(mine[8:]) + ",\n\t\t}"
        rows.append(f"/* dw12 type {t}: {m['name']} (template type {m['template']}) */ " + row.replace(moves_block, new_block))
    return G.append_rows(s, decl, rows)


G.edit("src/main/main.c", digimon_data)


# --- skeletons, file names
def model_tables(s):
    arrays = ""
    for m in metas:
        bones = "".join(f"\t{{ 0x{o & 0xff:02x}, 0x{p & 0xff:02x} }},\n" for o, p in m["skeleton"])
        arrays += f"SkeletonBone SKELETON_DW12_{cname(m)}[{m['bone_count']}] = {{\n{bones}}};\n\n"
    names = "".join(f'char STR_DIGIMON_FILE_NAME_{m["stem"]}[] = "{m["stem"]}";\n' for m in metas)
    s = G.rep(s, "SkeletonBone *DIGIMON_SKELETONS[NUM_DIGIMON] = {", arrays + "SkeletonBone *DIGIMON_SKELETONS[NUM_DIGIMON] = {")
    s = G.rep(s, "char *PTR_DIGIMON_FILE_NAMES[NUM_DIGIMON] = {", names + "\nchar *PTR_DIGIMON_FILE_NAMES[NUM_DIGIMON] = {")
    s = G.append_rows(s, r"SkeletonBone \*DIGIMON_SKELETONS\[NUM_DIGIMON\] = \{", [f"SKELETON_DW12_{cname(m)}" for m in metas])
    # renderDigimon: a bone's world matrix (workm) is computed only for bones with a mesh and their parents; a new
    # species' tech anchors (dw1_new_species.py) are meshless leaves, so theirs stayed stale, and the arena / battle
    # cameras, buff rings and the evolution effect read bone 1's (an anchor on WarGreymon, Magnadramon and 6 more):
    # the arena camera looked at the ground for a moment (user playtest 2026-11-01)
    s = G.rep(s, "\t\tif (pos->obj.tmd == NULL) {\n\t\t\tcontinue;\n\t\t}\n\t\tGsGetLws(pos->obj.coord2, &lw, &ls);\n",
              "\t\tif (pos->obj.tmd == NULL) {\n"
              f"\t\t\tif (i != 0 && ENTITY_TABLE[instanceId]->type >= 0x{FIRST_TYPE:x}) {{   /* dw12 G3: meshless tech anchors' workm */\n"
              "\t\t\t\tGsGetLw(&pos->posMatrix, &lw);\n\t\t\t}\n"
              "\t\t\tcontinue;\n\t\t}\n\t\tGsGetLws(pos->obj.coord2, &lw, &ls);\n")
    return G.append_rows(s, r"char \*PTR_DIGIMON_FILE_NAMES\[NUM_DIGIMON\] = \{", [f"STR_DIGIMON_FILE_NAME_{m['stem']}" for m in metas])


G.edit("src/main/model.c", model_tables)


# --- template types; status-bubble anchors: new skeletons get their own row (bone 0, above the head)
def map_c(s):
    s = G.append_rows(s, r"int16_t ORIGINAL_DIGIMON_TYPES\[NUM_DIGIMON\] = \{", [f"0x{m['template']:04x}" for m in metas])
    decl = r"SVECTOR CONDITION_FX_OFFSETS\[177\] = \{"
    a, b = G.array_body(s, decl)
    filler = G.groups(s[a:b])[0]
    fx = [f"{{ 0x{c & 0xffff:04x}, 0x{d & 0xffff:04x}, 0x{e & 0xffff:04x}, 0x{f & 0xffff:04x} }}" for c, d, e, f in
          (m["condition_fx"] for m in metas)]
    s = G.append_rows(s, decl, [filler + " /* dw12: 177..180 unused (180 uses its template's) */"] * 4 + fx)
    s = G.rep(s, "SVECTOR CONDITION_FX_OFFSETS[177] = {", "SVECTOR CONDITION_FX_OFFSETS[NUM_DIGIMON] = {")
    return G.rep(s, "\toffset = &CONDITION_FX_OFFSETS[getOriginalType(entity->type)];",
                 "\t/* dw12: types > 180 have their own skeleton, so their own anchor row */\n"
                 "\toffset = &CONDITION_FX_OFFSETS[entity->type > NUM_ORIGINAL_DIGIMON ? entity->type : getOriginalType(entity->type)];")


G.edit("src/main/map.c", map_c)


# --- partner rows (care data, voice banks, requirements, stat gains) copied from each template
def partner_rows(s):
    a, b = G.array_body(s, r"RaiseData RAISE_DATA\[NUM_PARTNER_ROWS\] = \{")
    raise_rows = G.groups(s[a:b])
    # care data (sleep, hunger, weight...) from "raise_template" when the builder set one (dw1_species_rigid.py)
    s = G.append_rows(s, r"RaiseData RAISE_DATA\[NUM_PARTNER_ROWS\] = \{",
                      [raise_rows[m.get("raise_template", m["template"])] for m in metas])
    a, b = G.array_body(s, r"int8_t ITEM_TAKE_DISTANCE\[NUM_PARTNER_ROWS\] = \{")
    dist = G.flat(s[a:b])
    return G.append_rows(s, r"int8_t ITEM_TAKE_DISTANCE\[NUM_PARTNER_ROWS\] = \{", [dist[m["template"]] for m in metas])


G.edit("src/main/partner_impl.c", partner_rows)


def sound_rows(s):
    for decl in (r"uint8_t DIGIMON_VLALL_SOUND_ID\[NUM_PARTNER_ROWS\] = \{", r"uint8_t DIGIMON_VBALL_SOUND_ID\[NUM_DIGIMON\] = \{"):
        a, b = G.array_body(s, decl)
        vals = G.flat(s[a:b])
        s = G.append_rows(s, decl, [f"{vals[m['template']]}\t/* dw12: {m['name']} */" for m in metas])
    return s


G.edit("src/main/sound.c", sound_rows)


def evo_rows(s):
    a, b = G.array_body(s, r"EvoRequirements EVOLUTION_REQS\[NUM_PARTNER_ROWS\] = \{")
    reqs = G.groups(s[a:b])
    s = G.append_rows(s, r"EvoRequirements EVOLUTION_REQS\[NUM_PARTNER_ROWS\] = \{", [reqs[m["template"]] for m in metas])
    a, b = G.array_body(s, r"EvoStatsGains EVOLUTION_STATS_GAINS\[NUM_PARTNER_ROWS\] = \{")
    gains = G.groups(s[a:b])
    s = G.append_rows(s, r"EvoStatsGains EVOLUTION_STATS_GAINS\[NUM_PARTNER_ROWS\] = \{",
                      [re.sub(r"0x[0-9a-f]{4}(\s*\})$", f"0x{t:04x}\\1", gains[m["template"]]) for t, m in zip(types, metas)])
    none5, none6 = ", ".join(["0xff"] * 5), ", ".join(["0xff"] * 6)
    filler = f"{{\n\t\t{{ {none5} }},\n\t\t{{ {none6} }},\n\t}}"  # no evolution graph yet (G4)
    return G.append_rows(s, r"EvolutionPath EVOLUTION_PATHS\[NUM_PARTNER_ROWS - 1\] = \{", [filler] * n)


G.edit("src/main/evolution.c", evo_rows)


# --- files
def ftable(s):
    lines = "".join(f'\t{{ 0x{mmd[m["stem"]][0]:08x}, 0x{mmd[m["stem"]][1]:08x}, "{m["stem"]}.MMD" }}, /* dw12 type {t} */\n'
                    for t, m in zip(types, metas))
    return G.rep(s, '\t{ 0x00000000, 0x00000000, "NULL" },', lines + '\t{ 0x00000000, 0x00000000, "NULL" },')


G.edit("src/main/file_table_us.c", ftable)

# --- names
G.edit("text/main/main.yaml", lambda s: s.rstrip("\n") + "\n" + "".join(
    f"    - name: {cname(m)}\n      ja: {sp.get('ja', m['name'])}\n      en_us: {m['name']}\n" for m, sp in zip(metas, cfg["species"])))

# --- retired species (species.json "retired_to": a type number; Crabmon, 2026-11-19): the entry stays in the list so no
# later type renumbers (a hidden stub: its model, data and texture slot are still built), and loading a save turns a
# partner of that type into its stand-in before anything reads the type. Equipped techs follow their tech id into the
# stand-in's list (or drop when it has none), and a lost finisher is picked as initializePartner picks one (the highest
# list entry in 0x3A..0x70); G6's guards run after this on the stand-in's list. Battle Mode's registrations are left
# as they are (the stub still loads). A save without such a partner is not touched.
RETIRED = [(t, int(sp["retired_to"])) for t, sp in zip(types, cfg["species"]) if sp.get("retired_to") is not None]
for _t, _to in RETIRED:
    if not (0 < _to < FIRST_TYPE + n) or _to in {t for t, _ in RETIRED}:
        raise SystemExit(f"type {_t}: \"retired_to\" {_to} is not a live type")
if RETIRED:
    # the native test menu (game/devmenu_game.c, game/anim_viewer_game.c) offers no retired type: "Evolve into" and
    # the Anims page's Digimon row skip it (2026-11-22, agent AA); a macro only, so the PS1 build is unchanged
    G.edit("include/dw/params.h", lambda s: G.rep(
        s, "#define TEMPLATE_TYPE(type)\t((type) < NUM_ORIGINAL_DIGIMON ? (type) : ORIGINAL_DIGIMON_TYPES[type])\n",
        "#define TEMPLATE_TYPE(type)\t((type) < NUM_ORIGINAL_DIGIMON ? (type) : ORIGINAL_DIGIMON_TYPES[type])\n"
        "/* dw12 G3: retired types (species.json \"retired_to\"): hidden stubs that nothing offers any more */\n"
        "#define DW12_RETIRED_TYPE(type)\t(" + " || ".join(f"(type) == {t}" for t, _ in RETIRED) + ")\n"))
    _pairs = ", ".join(f"{{ {t}, {to} }}" for t, to in RETIRED)
    G.edit("src/main/main_menu.c", lambda s: G.rep(
        s, "\tint32_t i;\n\n\tSAVED_STATE.playerPos = savegame->tamerPosition;\n",
        "\tint32_t i;\n\n"
        "\t{ /* dw12 G3: a saved partner of a retired type (species.json \"retired_to\") loads as its stand-in */\n"
        f"\t\tstatic const int16_t retired[{len(RETIRED)}][2] = {{ {_pairs} }};\n"
        "\t\tuint8_t *eq = savegame->stats.base.moves;\n"
        "\t\tint32_t k, j, tech;\n"
        f"\t\tfor (k = 0; k < {len(RETIRED)}; k++) {{\n"
        "\t\t\tif (savegame->partnerType != retired[k][0])\n"
        "\t\t\t\tcontinue;\n"
        "\t\t\tfor (i = 0; i < 4; i++) {\n"
        "\t\t\t\tif (eq[i] == 0xff)\n"
        "\t\t\t\t\tcontinue;\n"
        "\t\t\t\ttech = (eq[i] >= 0x2e && eq[i] < 0x2e + 16) ? DIGIMON_DATA[retired[k][0]].moves[eq[i] - 0x2e] : 0xff;\n"
        "\t\t\t\teq[i] = 0xff;\n"
        "\t\t\t\tfor (j = 0; tech != 0xff && j < 16; j++) {\n"
        "\t\t\t\t\tif (DIGIMON_DATA[retired[k][1]].moves[j] == tech) {\n"
        "\t\t\t\t\t\teq[i] = j + 0x2e;\n"
        "\t\t\t\t\t\tbreak;\n"
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t\tfor (j = 15; eq[3] == 0xff && j >= 0; j--) {\n"
        "\t\t\t\ttech = DIGIMON_DATA[retired[k][1]].moves[j];\n"
        "\t\t\t\tif (tech != 0xff && tech >= 0x3a && tech < 0x71)\n"
        "\t\t\t\t\teq[3] = j + 0x2e;\n"
        "\t\t\t}\n"
        "\t\t\tsavegame->partnerType = retired[k][1];\n"
        "\t\t\tbreak;\n"
        "\t\t}\n"
        "\t}\n"
        "\tSAVED_STATE.playerPos = savegame->tamerPosition;\n"))

# --- optional test: evolution items turn any partner into a new type (no level check for new types). Stable numbers
# (2026-11-27, agent AK; they followed list order before, so hiding a species moved every later item): each species
# keeps its own item for good, species.json "evo_item" (G1's Veedramon 0x47). A "hidden" species (retired or never
# offered: G11's vision egg, the boss) gets none: its number keeps its retail target and text, and is never given to
# another species (a new species takes a number no species has had: the next after the highest).
EVO_ITEM_LO, EVO_ITEM_HI = 0x47, 0x47 + 44 - 1   # EVOLUTION_ITEM_TARGET[44]
ITEMS = {0x47: (0xB4, "Veedramon")}              # item -> (type, name)
_owner = {0x47: "VEED (G1)"}
for t, m, sp in zip(types, metas, cfg["species"]):
    if sp.get("evo_item") is None:
        continue
    it = int(sp["evo_item"], 16)
    if not EVO_ITEM_LO <= it <= EVO_ITEM_HI or it in _owner:
        raise SystemExit(f"{sp['stem']}: evo_item {sp['evo_item']} out of 0x47..0x72 or already {_owner.get(it)}'s")
    _owner[it] = sp["stem"]
    if not sp.get("hidden"):
        ITEMS[it] = (t, m["name"])
NO_ITEM = [m["name"] for m, sp in zip(metas, cfg["species"]) if not sp.get("hidden") and sp.get("evo_item") is None]
if "--evo-item-test" in opts:
    def items(s):
        a, b = G.array_body(s, r"uint8_t EVOLUTION_ITEM_TARGET\[44\] = \{")
        vals = G.flat(s[a:b])
        for it, (t, _) in ITEMS.items():
            vals[it - EVO_ITEM_LO] = f"0x{t:02x}"
        body = "\n" + "".join("\t" + ", ".join(vals[i:i + 8]) + ",\n" for i in range(0, len(vals), 8))
        s = s[:a] + body + s[b:]
        return G.rep(s, "\t\tif (level != DIGIMON_DATA[ENTITY_TABLE[1]->type].level) {",
                     "\t\tif (level != DIGIMON_DATA[ENTITY_TABLE[1]->type].level && EVOLUTION_ITEM_TARGET[item - 0x47] < NUM_ORIGINAL_DIGIMON) {")
    G.edit("src/main/item.c", items)
    # Test targets bypass the game's same/+2/-1 stage refusal; normal evolution items retain it.
    def allow_new_targets(s):
        old = (
            "		} else if ((DIGIMON_DATA[PARTNER_ENTITY.digimonEntity.entity.type].level ==\n"
            "			    DIGIMON_DATA[ITEM_EVOLUTION_TARGET(item)].level) ||\n"
            "			   (DIGIMON_DATA[PARTNER_ENTITY.digimonEntity.entity.type].level + 2 ==\n"
            "			    DIGIMON_DATA[ITEM_EVOLUTION_TARGET(item)].level) ||\n"
            "			   (DIGIMON_DATA[PARTNER_ENTITY.digimonEntity.entity.type].level - 1 ==\n"
            "			    DIGIMON_DATA[ITEM_EVOLUTION_TARGET(item)].level)) {\n"
            "			return 1;"
        )
        new = (
            "		} else if (ITEM_EVOLUTION_TARGET(item) < NUM_ORIGINAL_DIGIMON && ((DIGIMON_DATA[PARTNER_ENTITY.digimonEntity.entity.type].level ==\n"
            "			    DIGIMON_DATA[ITEM_EVOLUTION_TARGET(item)].level) ||\n"
            "			   (DIGIMON_DATA[PARTNER_ENTITY.digimonEntity.entity.type].level + 2 ==\n"
            "			    DIGIMON_DATA[ITEM_EVOLUTION_TARGET(item)].level) ||\n"
            "			   (DIGIMON_DATA[PARTNER_ENTITY.digimonEntity.entity.type].level - 1 ==\n"
            "			    DIGIMON_DATA[ITEM_EVOLUTION_TARGET(item)].level))) {\n"
            "			return 1;"
        )
        return G.rep(s, old, new)

    G.edit("src/main/partner_impl.c", allow_new_targets)

    # The re-targeted items' descriptions name their new Digimon (the item menu showed "Digivolve to Birdramon!" on
    # an item that gives Gazimon). ITEM_DESCS entries are in item order, NULL entries included (gen_text.py).

    def descriptions(s):
        head = s.index("\nITEM_DESCS:\n")
        nxt = re.search(r"\n[A-Z_]+:\n", s[head + 1:])
        end = head + 1 + nxt.start() + 1 if nxt else len(s)
        sec = s[head:end]
        starts = [m.start() for m in re.finditer(r"^    - ", sec, re.M)] + [len(sec)]
        for it, (_, name) in sorted(ITEMS.items()):
            a, b = starts[it], starts[it + 1]
            entry = sec[a:b]
            if "en_us: Digivolve to " not in entry:
                sys.exit(f"ITEM_DESCS entry 0x{it:02x} is not an evolution item's: {entry.splitlines()[0]}")
            new = re.sub(r"^      en_us: .*$", f"      en_us: Digivolve to {name}!", entry, count=1, flags=re.M)
            sec = sec[:a] + new + sec[b:]
            delta = len(new) - len(entry)
            starts = [p + delta if p > a else p for p in starts]
        return s[:head] + sec + s[end:]

    G.edit("text/main/item.yaml", descriptions)

print(f"G3 source changes applied: types {types[0]}..{types[-1]} ({', '.join(m['stem'] for m in metas)})"
      + (("; evolution items " + ", ".join(f"0x{it:02x} {t}" for it, (t, _) in sorted(ITEMS.items()))
          + (f" (no item: {', '.join(NO_ITEM)})" if NO_ITEM else "")) if "--evo-item-test" in opts else "")
      + "".join(f"; type {t} ({m['name']}) hidden" for t, m, sp in zip(types, metas, cfg["species"]) if sp.get("hidden"))
      + "".join(f"; type {t} retired: a saved partner loads as type {to}" for t, to in RETIRED))
