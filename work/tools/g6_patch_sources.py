# G6: new techs (ids 122+) from new_techs.json: MOVE_DATA rows and names, EFE blocks read from DW12.BIN, menus accept the ids, evolving into a tech's owner learns and equips it.
#   python g6_patch_sources.py <dw1 decomp root> <new_techs.json> --efe-sector <first DW12.BIN sector of the blocks>
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

FIRST = 122
SPECIALTIES = ["Fire", "Battle", "Air", "Earth", "Ice", "Mech", "Filth"]

a = sys.argv[1:]
G.root = Path(a[0])
techs = sorted(json.loads(Path(a[1]).read_text(encoding="utf-8"))["techs"], key=lambda t: t["id"])
efe_sector = int(a[a.index("--efe-sector") + 1], 0)
if [t["id"] for t in techs] != list(range(FIRST, FIRST + len(techs))) or len(techs) > 6:
    sys.exit("new tech ids must be 122, 123, ... (at most 127: the learned-tech field has 128 bits)")
last = FIRST + len(techs)


def row(t):
    s = t["stats"]
    v = [s["distance"], s["power"], s["mp"], s["iframes"], s["range"], SPECIALTIES.index(s["special"]), s["status"],
         s["accuracy"], s["statusChance"], 0, 0, 0]
    return ("\t{\n\t\t0x%08x, 0x%04x, 0x%02x, 0x%02x, 0x%02x,\n\t\t0x%02x, 0x%02x, 0x%02x, 0x%02x, 0x%02x,\n"
            "\t\t0x%02x, 0x%02x,\n\t},\n") % tuple(v)


def move_data(s):
    s = G.rep(s, "Move MOVE_DATA[122] = {", f"Move MOVE_DATA[{last}] = {{")
    i, j = G.array_body(s, r"Move MOVE_DATA\[\d+\] = \{")
    body = s[i:j].rstrip()
    return s[:i] + body + "\n" + "".join(row(t) for t in techs) + s[j:].lstrip(" \t")


G.edit("src/main/item.c", move_data)
# names: MOVE_NAMES ends with the NULL entry of id 121; the new names follow it
G.edit("text/main/item.yaml", lambda s: G.rep(s, "    - NULL\n\nSTR_IS_SICK:", "    - NULL\n" + "".join(
    f"    - name: STR_MOVE_NAME_{re.sub(r'[^A-Z0-9]+', '_', t['name'].upper()).strip('_')}\n"
    f"      ja: {t.get('ja', t['name'])}\n      en_us: {t['name']}\n" for t in techs) + "\nSTR_IS_SICK:"))
# EFE blocks of the new ids live in DW12.BIN (EFEDAT.EFE has exactly 122 blocks of 10 sectors)
G.edit("src/main/efe.c", lambda s: G.rep(s, "\tsector = EFEDAT_CD_LOCATION[0] + (id * 0xA);",
                                          f"\tif (id >= {FIRST}) {{\n\t\tsector = {efe_sector:#x} + (id - {FIRST}) * 0xA;\n"
                                          "\t} else {\n\t\tsector = EFEDAT_CD_LOCATION[0] + (id * 0xA);\n\t}"))
# the Digimon-raised screen skips tech ids >= 0x79 (121 is the NULL name)
G.edit("src/main/main_menu.c", lambda s: G.rep(s, "if (move >= 0 && move < 0x79) {",
                                                f"if (move >= 0 && (move < 0x79 || (move >= {FIRST} && move < {last}))) {{"))
# evolution: learn the new form's dw12 techs (signature techs) and equip one in the second slot
G.edit("src/evl/evl.c", lambda s: G.rep(
    s, "\tPARTNER_ENTITY.digimonEntity.stats.base.moves[2] = 0xff;\n",
    "\tPARTNER_ENTITY.digimonEntity.stats.base.moves[2] = 0xff;\n"
    "\tfor (i = 0; i < 16; i++) {\n"
    f"\t\tif (DIGIMON_DATA[newId].moves[i] >= {FIRST} && DIGIMON_DATA[newId].moves[i] < {last}) {{\n"
    "\t\t\tlearnMove(DIGIMON_DATA[newId].moves[i]);\n"
    "\t\t\tPARTNER_ENTITY.digimonEntity.stats.base.moves[1] = i + 0x2e;\n"
    "\t\t}\n"
    "\t}\n"))
print(f"G6 source changes applied: {len(techs)} techs ({', '.join(t['name'] for t in techs)}), EFE blocks at sector {efe_sector:#x}")
