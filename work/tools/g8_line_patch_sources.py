# G8: the fifth egg's line in the game code: Dodomon (Fresh) grows into Dorimon (In-Training), hatches with Botamon's starting stats, and Kunemon's bed takes Dorimon like the other In-Training (plus DemiMeramon's flame frames while it is in the game).
#   python g8_line_patch_sources.py <dw1 decomp root> <species.json>
# Types come from species.json (stems DODO, DRMN and, when listed, DMER; type = 181 + list position, as
# g3_patch_sources.py numbers them).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

G.root = Path(sys.argv[1])
stems = [sp["stem"] for sp in json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))["species"]]
if "DODO" not in stems or "DRMN" not in stems:
    sys.exit("species.json lists no DODO / DRMN: nothing to do")
DODO, DRMN = 181 + stems.index("DODO"), 181 + stems.index("DRMN")
# Dorimon retired (species.json "retired_to"; 2026-11-27, agent AK, the user: "remove dorimon"): Dodomon has no target
# until the user picks one, so it never grows (an explicit -1: getFreshEvolutionTarget leaves 'result' unset
# otherwise), and Kunemon's bed no longer lists the stub
GONE = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))["species"][stems.index("DRMN")].get("retired_to") is not None

# Fresh -> In-Training is fixed per baby (getFreshEvolutionTarget); Kunemon's bed (screen 1) takes any In-Training
if GONE:
    G.edit("src/main/evolution.c", lambda s: G.rep(
        s, "  if (currentDigimon == 0x2b)\n    result = 0x2c;\n",
        f"  if (currentDigimon == 0x2b)\n    result = 0x2c;\n  if (currentDigimon == {DODO}) /* dw12 G8: Dodomon; Dorimon "
        "retired: no target yet, never grows */\n    return -1;\n"))
else:
    G.edit("src/main/evolution.c", lambda s: G.rep(G.rep(
        s, "  if (currentDigimon == 0x2b)\n    result = 0x2c;\n",
        f"  if (currentDigimon == 0x2b)\n    result = 0x2c;\n  if (currentDigimon == {DODO}) /* dw12 G8: Dodomon */\n"
        f"    result = {DRMN};\n"),
        "        (type == 0x02 || type == 0x1E || type == 0x10 || type == 0x2c) &&",
        f"        (type == 0x02 || type == 0x1E || type == 0x10 || type == 0x2c || type == {DRMN}) &&"))

# a hatched baby starts with fixed base stats (plus the inherited share); Dodomon takes Botamon's
G.edit("src/main/partner_impl.c", lambda s: G.rep(
    s, "\tif (type == 43)\n\t\tsetReincarnateStats(100, 120, 8, 8, 8, 8);\n",
    "\tif (type == 43)\n\t\tsetReincarnateStats(100, 120, 8, 8, 8, 8);\n"
    f"\tif (type == {DODO}) /* dw12 G8: Dodomon, as Botamon */\n\t\tsetReincarnateStats(90, 110, 10, 11, 9, 10);\n"))

# DemiMeramon (retired for now, species.json "retired"): its flame's texture frames cycle by type like the enemy's
if "DMER" in stems:
    DMER = 181 + stems.index("DMER")
    G.edit("src/main/anim.c", lambda s: G.rep(s, "\tcase 0x7f:\n\t\ttexX = 0x2c;\n",
                                              f"\tcase 0x7f:\n\tcase {DMER}: /* dw12 G8: DemiMeramon partner */\n\t\ttexX = 0x2c;\n"))

print((f"G8 line: Dodomon {DODO} never grows (Dorimon {DRMN} retired), hatch stats" if GONE else
       f"G8 line: Dodomon {DODO} -> Dorimon {DRMN} (Fresh evolution, hatch stats, Kunemon's bed)")
      + (" + DemiMeramon's flame frames" if "DMER" in stems else ""))
