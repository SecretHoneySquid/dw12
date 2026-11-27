# Apply the G4 design on top of G1+G3: levels, specialties, evolution requirements, stat gains and evolution paths from work/species/g4_proposal.json (+ the raised-flag bounds fix).
#   python g4_patch_sources.py <dw1 root> <g4_proposal.json>
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

LEVEL = {"Fresh": 1, "In-Training": 2, "Rookie": 3, "Champion": 4, "Ultimate": 5}
SPECIALTY = {"Fire": 0, "Battle": 1, "Air": 2, "Earth": 3, "Ice": 4, "Mech": 5, "Filth": 6}
STATS = ["hp", "mp", "offense", "defense", "speed", "brain"]
NUM_ORIGINAL, NUM_PARTNER = 180, 66

root, prop = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
G.root = root
new = {n["name"]: n for n in prop["new"]}


def row_index(t):
    """PARTNER_ROW(type) (G1)."""
    return t if t < NUM_ORIGINAL else t - NUM_ORIGINAL + NUM_PARTNER


# type ids of every partner Digimon by name (originals from the clean names list, new ones from the proposal)
names_yaml = (root / "text/main/main.yaml").read_text(encoding="utf-8")
part = names_yaml[names_yaml.index("DIGIMON_NAMES:\n"):]
end = re.search(r"\n\S", part)
part = part[:end.start()] if end else part
orig_names = [re.search(r"en_us: (.*)", e).group(1).strip() for e in re.split(r"\n    - ", part)[1:]]
ids = {nm: i for i, nm in enumerate(orig_names[:66])} | {n["name"]: n["type"] for n in prop["new"]}
# a requirement's "from" may name a retired type (2026-11-27, agent AK: Veemon's and Gazimon's "came from Dorimon"
# bonus, kept while Dorimon is retired: it can no longer be met); evolution lists may not (the check below)
RETIRED = {n["name"]: n["type"] for n in prop.get("retired", []) if n["name"] not in ids}


def from_id(nm):
    if nm in ids:
        return ids[nm]
    if nm in RETIRED:
        return RETIRED[nm]
    raise SystemExit(f"unknown Digimon name {nm!r} in a requirement's 'from'")


for nm in [n for n in new] + [t for n in new.values() for t in n["to"]] + list(prop["existing"]["add_to"]) \
        + [t for v in prop["existing"]["add_to"].values() for t in v] + list(prop["existing"]["requirements"]):
    if nm not in ids:
        raise SystemExit(f"unknown Digimon name {nm!r}")


def h16(v):
    return f"0x{v & 0xffff:04x}"


def req_row(level, q):
    """EvoRequirements initializer: digimon, hp, mp, off, def, spd, brn, care, weight, discipline, happiness, battles,
    techs (s16, -1 = none), flags (0x10 = care is a maximum, 0x01 = battles is a maximum; G10: 0x02 = happiness must be
    below the value, "happiness": "<0"; 0x20 = every part needed, "all": true; 0x40 = care mistakes and weight not
    checked, "daily": true, 2026-11-12), pad."""
    v = {"digimon": -1, "care": -1, "weight": -1, "discipline": -1, "happiness": -1, "battles": -1, "techs": -1}
    v |= {k: -1 for k in STATS}
    flags = 0
    if level in ("Fresh", "In-Training") or not q:   # unused: a fixed evolution (getFreshEvolutionTarget)
        q = {"care": "-1", "weight": -1}
    elif level == "Rookie":   # In-Training rule: 1 = "this stat may be the highest"
        for k in q["highest"]:
            v[k] = 1
        v["digimon"] = from_id(q["from"])
    else:
        for k, x in q["stats"].items():
            v[k] = x // 10 if k in ("hp", "mp") else x
        b = q.get("bonus", {})
        if "from" in b:
            v["digimon"] = from_id(b["from"])
        for k in ("discipline", "happiness", "techs"):
            if k in b:
                v[k] = b[k]
        if isinstance(b.get("happiness"), str):   # "<0": below (G10 flag 0x02; -1 would read as "none")
            if not b["happiness"].startswith("<") or b["happiness"].startswith("<="):
                raise SystemExit(f"happiness {b['happiness']!r}: a number (at least) or '<N' (below)")
            v["happiness"] = int(b["happiness"][1:])
            flags |= 0x02
        flags |= 0x20 if q.get("all") else 0
        if q.get("daily"):   # 2026-11-12, Infermon -> Diaboromon: care mistakes and weight are not checked (flag 0x40,
            flags |= 0x40    # g10_line_patch_sources.py: both count as met); the once-a-day timing is level 5's
            q = {"care": "-1", "weight": -1} | q
        if "battles" in b:
            v["battles"] = int(b["battles"].lstrip("<>="))
            flags |= 1 if b["battles"].startswith("<=") else 0
    v["care"] = int(q["care"].lstrip("<>="))
    flags |= 0x10 if q["care"].startswith("<=") else 0
    v["weight"] = q["weight"]
    a = [v["digimon"], v["hp"], v["mp"], v["offense"], v["defense"], v["speed"], v["brain"]]
    b2 = [v["care"], v["weight"], v["discipline"], v["happiness"], v["battles"], v["techs"]]
    return ("{\n\t\t" + ", ".join(h16(x) for x in a) + ",\n\t\t" + ", ".join(h16(x) for x in b2)
            + f", 0x{flags:02x},\n\t\t0x00,\n\t}}")


def replace_group(s, decl, index, text):
    a, b = G.array_body(s, decl)
    body = s[a:b]
    rows, depth, start, spans = [], 0, None, []
    for k, c in enumerate(body):
        if c == "{":
            if depth == 0:
                start = k
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                spans.append((start, k + 1))
    if index >= len(spans):
        raise SystemExit(f"{decl}: no row {index} ({len(spans)} rows)")
    s0, s1 = spans[index]
    return s[:a] + body[:s0] + text + body[s1:] + s[b:]


def get_group(s, decl, index):
    a, b = G.array_body(s, decl)
    return G.groups(s[a:b])[index]


# --- DIGIMON_DATA: level and specialties of the new types (rows were appended by G1/G3 with a "dw12 type N" tag)
def digimon_data(s):
    for n in prop["new"]:
        tag = re.search(rf"/\* dw12 type {n['type']}\b[^*]*\*/ \{{", s)
        if not tag:
            raise SystemExit(f"DIGIMON_DATA row for type {n['type']} not found")
        i = tag.end() - 1
        j = s.index("\n\t},", i)
        row = s[i:j]
        sp = [SPECIALTY[x] for x in n["specialties"]] + [0xFF] * (3 - len(n["specialties"]))
        new_row = G.rsub(row, r"(DIGIMON_PARA_NAME\(\w+\)\s*0x\w+,\s*0x\w+,\s*0x\w+,\s*0x\w+,\s*)0x\w+(,\s*)\{[^}]*\}",
                         lambda m: f"{m.group(1)}0x{LEVEL[n['level']]:02x}{m.group(2)}{{ "
                                   + ", ".join(f"0x{x:02x}" for x in sp) + " }", 1)
        techs = [f"0x{int(t, 16):02x}" for t in n["techs"]] + ["0xff"] * (16 - len(n["techs"]))
        new_row = G.rsub(new_row, r"\{\s*(?:0x[0-9a-f]{2},\s*){16}\}",
                         "{\n\t\t\t" + ", ".join(techs[:8]) + ",\n\t\t\t" + ", ".join(techs[8:]) + ",\n\t\t}", 1)
        s = s[:i] + new_row + s[j:]
    return s


G.edit("src/main/main.c", digimon_data)


# --- evolution tables
def evolution(s):
    reqs = r"EvoRequirements EVOLUTION_REQS\[NUM_PARTNER_ROWS\] = \{"
    gains = r"EvoStatsGains EVOLUTION_STATS_GAINS\[NUM_PARTNER_ROWS\] = \{"
    paths = r"EvolutionPath EVOLUTION_PATHS\[NUM_PARTNER_ROWS - 1\] = \{"
    for n in prop["new"]:
        r = row_index(n["type"])
        s = replace_group(s, reqs, r, req_row(n["level"], n["req"]))
        if "gains" in n:
            g = n["gains"]
            s = replace_group(s, gains, r, "{ " + ", ".join(h16(g[k]) for k in STATS) + f", 0x{n['type']:04x} }}")
    for nm, q in prop["existing"]["requirements"].items():
        s = replace_group(s, reqs, ids[nm], req_row("Champion", q))

    # graph: start from the current lists (originals + G1's Betamon -> Veedramon), add the proposal's edges
    def read(t):
        g = get_group(s, paths, row_index(t) - 1)
        f, to = G.groups(g[1:-1])
        return [int(x, 16) for x in G.flat(f[1:-1])], [int(x, 16) for x in G.flat(to[1:-1])]

    lists = {}
    for t in list(range(1, 63)) + [n["type"] for n in prop["new"]]:
        lists[t] = read(t)
    edges = [(ids[n["name"]], ids[t]) for n in prop["new"] for t in n["to"]]
    edges += [(ids[src], ids[t]) for src, adds in prop["existing"]["add_to"].items() for t in adds]
    # 'to' order matters: equal candidates keep the earlier one (In-Training: strict '<'; Rookie/Champion also through
    # the running-average quirk). Keep the original targets first, in their order, and append the new ones after them
    # (empty slots are skipped by the game, so compacting changes nothing for the originals).
    for t, (fr, to) in lists.items():
        used = [x for x in to if x != 0xFF]
        if t < NUM_ORIGINAL:   # originals: their own targets first (G1 had put Veedramon first in Betamon's list)
            used = [x for x in used if x < NUM_ORIGINAL] + [x for x in used if x >= NUM_ORIGINAL]
        lists[t] = (fr, used + [0xFF] * (len(to) - len(used)))
    # "order": an original Digimon's own targets in another order (ties go to the earlier one; the order alone made
    # some original targets unreachable, work/tools/evo_aim.py); it must name exactly the targets the list has
    for src, names in prop["existing"].get("order", {}).items():
        if src.startswith("_"):   # a note
            continue
        fr, to = lists[ids[src]]
        used = [x for x in to if x != 0xFF]
        want = [ids[n] for n in names]
        if sorted(want) != sorted(used):
            raise SystemExit(f"order for {src}: {names} is not a reordering of its targets {used}")
        lists[ids[src]] = (fr, want + [0xFF] * (len(to) - len(want)))
    skipped = []
    for src, dst in edges:
        fr, to = lists[src]
        if dst not in to:
            if 0xFF not in to:
                raise SystemExit(f"type {src} has no free evolution slot for {dst}")
            to[to.index(0xFF)] = dst
        fr2, _ = lists[dst]
        if src not in fr2:
            if 0xFF in fr2:
                fr2[fr2.index(0xFF)] = src
            else:
                skipped.append((src, dst))   # 'from' is only shown by the evolution chart screen (types 1..62)
    for t, (fr, to) in lists.items():
        text = ("{\n\t\t{ " + ", ".join(f"0x{x:02x}" for x in fr) + " },\n\t\t{ "
                + ", ".join(f"0x{x:02x}" for x in to) + " },\n\t}")
        s = replace_group(s, paths, row_index(t) - 1, text)
    print(f"evolution graph: {len(edges)} edges; 'from' lists full (chart only) for {len(skipped)}: {skipped}")
    return s


G.edit("src/main/evolution.c", evolution)

# --- raised flags exist for types < 0x3F only (setDigimonRaised ignores the rest); hasDigimonRaised had no bound,
# so for new types it read unrelated story triggers 0x200 + type and could drop them from evolution tie-breaks
G.edit("src/main/script_common.c", lambda s: G.rep(
    s, "{\n\treturn isTriggerSet(digimonId + 0x200);\n}",
    "{\n\tif (digimonId >= 0x3f) { /* dw12: no raised flag beyond the original partners */\n\t\treturn 0;\n\t}\n"
    "\treturn isTriggerSet(digimonId + 0x200);\n}"))

print(f"G4 source changes applied: {len(prop['new'])} types (levels, specialties, techs, requirements, gains, paths), "
      f"{len(prop['existing']['requirements'])} original requirement rows, raised-flag bound")
