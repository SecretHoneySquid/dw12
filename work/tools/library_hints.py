# Library prototype (no game change): every raisable Digimon's evolution requirements in soft wording plus a vague hint, from the decomp's retail evolution tables plus work/species/g4_proposal.json (what the build compiles), with the text box limits checked.
#   python library_hints.py [--out work/out/library_20261112/hints.txt] [--tree <staged build tree>] [--json]
# Data: games/dw1 (retail EVOLUTION_REQS / EVOLUTION_PATHS / DIGIMON_DATA levels / names / EVOLUTION_ITEM_TARGET) with
# the mod's changes applied the way the build does it: G1's Betamon -> Veedramon edge, then g4_patch_sources.py
# (each proposal entry's level, requirement row as req_row writes it, its 'to' list, existing rows replaced,
# 'add_to' edges); species.json "hidden" types are left off the shelves. --tree (default work/native/build/g11_test/src,
# a staged native build tree) is only a cross-check: every row, level and path that differs from what that build
# compiled is listed (a tree older than the proposal differs on purpose). Special evolutions that live in code, not in
# the tables (Kunemon, Numemon, Sukamon, Nanimon, Vademon, the wake-up ones, scripted upgrades, the eggs) are written
# by hand below, each with where it was read. Text limits: dw1_text.py (232 px and 31 units a line; 4 lines a box for
# the narrator, 3 under a speaker's name). Text is game content: the output goes to work/out (ignored by git).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_evo_data as D  # noqa: E402
import dw1_script_asm as A  # noqa: E402
import dw1_text as T  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
STATS = ["hp", "mp", "offense", "defense", "speed", "brain"]
FIELDS = ["digimon"] + STATS + ["care", "weight", "discipline", "happiness", "battles", "techs"]
STAT_NAME = {"hp": "HP", "mp": "MP", "offense": "Offense", "defense": "Defense", "speed": "Speed", "brain": "Brains"}
LEVEL = {1: "Fresh", 2: "In-Training", 3: "Rookie", 4: "Champion", 5: "Ultimate"}
LEVEL_NUM = {v: k for k, v in LEVEL.items()}
SHELVES = ["Fresh", "In-Training", "Rookie", "Champion", "Ultimate", "Mega"]
# DW1 has no Mega level (all are level 5); the mod treats these raisable ones as Megas (NOTES 30.78: the Mega Cup's
# entrants WarGreymon, SaberLeomon, Phoenixmon, H-Kabuterimon; Diaboromon 204 is the raisable one, 206 the boss;
# 2026-11-27: MetalGarurumon 207, Seraphimon 208, Magnadramon 209 raisable, from Garurumon / Angemon / Airdramon)
MEGA = {59, 60, 197, 198, 204, 207, 208, 209}
HOURS = {1: "after 6 hours", 2: "after a day", 3: "after 3 days", 4: "after 6 days", 5: "after 6 days"}
NARRATOR_LINES, SPEAKER_LINES = 4, 3
NUM_ORIGINAL, NUM_PARTNER = 180, 66


def article(word):
    return ("an " if word[0] in "AEIOU" else "a ") + word


def join_or(items, word="or"):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def row(t):
    return t if t < NUM_ORIGINAL else t - NUM_ORIGINAL + NUM_PARTNER   # PARTNER_ROW (params.h, G1)


# ---------------------------------------------------------------- data
def read_tables(tree):
    """names, levels, requirement rows (by partner row), 'to' lists (by partner row) of a decomp tree."""
    names = D.yaml_names((tree / "text/main/main.yaml").read_text(encoding="utf-8"), "DIGIMON_NAMES")
    main_c = (tree / "src/main/main.c").read_text(encoding="utf-8")
    evo_c = (tree / "src/main/evolution.c").read_text(encoding="utf-8")
    level = [D.nums(g)[4] for g in D.groups(D.body(main_c, r"DigimonPara DIGIMON_DATA\[[^\]]+\] = \{"))]
    reqs = []
    for g in D.groups(D.body(evo_c, r"EvoRequirements EVOLUTION_REQS\[[^\]]+\] = \{")):
        v = D.nums(g)
        r = {k: D.s16(x) for k, x in zip(FIELDS, v)}
        r["flags"] = v[13]
        reqs.append(r)
    to = [[]]   # EVOLUTION_PATHS[row - 1]
    for g in D.groups(D.body(evo_c, r"EvolutionPath EVOLUTION_PATHS\[[^\]]+\] = \{")):
        to.append([x for x in D.nums(D.groups(g)[1]) if x != 0xFF])
    return names, level, reqs, to


def req_row(level, q, ids):
    """A proposal requirement as g4_patch_sources.req_row writes it (2026-11-12 version, flag 0x40 'daily')."""
    v = {k: -1 for k in FIELDS}
    flags = 0
    if level in ("Fresh", "In-Training") or not q:
        q = {"care": "-1", "weight": -1}
    elif level == "Rookie":
        for k in q["highest"]:
            v[k] = 1
        v["digimon"] = ids[q["from"]]
    else:
        for k, x in q["stats"].items():
            v[k] = x // 10 if k in ("hp", "mp") else x
        b = q.get("bonus", {})
        if "from" in b:
            v["digimon"] = ids[b["from"]]
        for k in ("discipline", "happiness", "techs"):
            if k in b and not isinstance(b[k], str):
                v[k] = b[k]
        if isinstance(b.get("happiness"), str):   # "<0": below (G10 flag 0x02)
            v["happiness"] = int(b["happiness"][1:])
            flags |= 0x02
        flags |= 0x20 if q.get("all") else 0
        if q.get("daily"):   # care mistakes and weight count as met (flag 0x40)
            flags |= 0x40
            q = {"care": "-1", "weight": -1} | q
        if "battles" in b:
            v["battles"] = int(b["battles"].lstrip("<>="))
            flags |= 1 if b["battles"].startswith("<=") else 0
    v["care"] = int(str(q["care"]).lstrip("<>="))
    flags |= 0x10 if str(q["care"]).startswith("<=") else 0
    v["weight"] = q["weight"]
    v["flags"] = flags
    return v


def load():
    retail = ROOT / "games/dw1"
    names, level, reqs, to = read_tables(retail)
    names, level = names + [""] * (256 - len(names)), level + [0] * (256 - len(level))
    reqs = {t: reqs[t] for t in range(len(reqs))}
    to = {t: to[t] for t in range(1, len(to))}
    prop = json.loads((ROOT / "work/species/g4_proposal.json").read_text(encoding="utf-8"))
    ids = {n: i for i, n in enumerate(names[:NUM_PARTNER])} | {n["name"]: n["type"] for n in prop["new"]}
    # a requirement's "from" may name a retired type, as g4_patch_sources.py allows (2026-11-27: Veemon's and
    # Gazimon's "came from Dorimon"); only the requirement rows see these names
    rids = ids | {n["name"]: n["type"] for n in prop.get("retired", []) if n["name"] not in ids}
    to.setdefault(4, []).append(180)   # G1: Betamon -> Veedramon
    for n in prop["new"]:
        t = n["type"]
        names[t], level[t] = n["name"], LEVEL_NUM[n["level"]]
        reqs[t] = req_row(n["level"], n.get("req") or {}, rids)
        to.setdefault(t, [])
    for n in prop["new"]:
        for x in n.get("to", []):
            if ids[x] not in to[n["type"]]:
                to[n["type"]].append(ids[x])
    for src, adds in prop["existing"]["add_to"].items():
        for x in adds:
            if ids[x] not in to[ids[src]]:
                to[ids[src]].append(ids[x])
    for nm, q in prop["existing"]["requirements"].items():
        reqs[ids[nm]] = req_row("Champion", q, rids)
    for t in range(NUM_PARTNER):
        reqs.setdefault(t, {k: -1 for k in FIELDS} | {"flags": 0})
    species = json.loads((ROOT / "work/species/species.json").read_text(encoding="utf-8"))["species"]
    hidden = {181 + i for i, s in enumerate(species) if s.get("hidden")}
    for i, s in enumerate(species):   # hidden opponent types (MetalGarurumon ...) keep their species.json name
        if 181 + i not in ids.values() and s.get("name"):
            names[181 + i] = s["name"]
    # retail evolution items (the play builds keep them): item 0x47 + i -> EVOLUTION_ITEM_TARGET[i]
    item_c = (retail / "src/main/item.c").read_text(encoding="utf-8")
    targets = D.nums(D.body(item_c, r"uint8_t EVOLUTION_ITEM_TARGET\[\d+\] = \{"))
    item_names = D.yaml_names((retail / "text/main/item.yaml").read_text(encoding="utf-8"), "ITEM_NAMES")
    items = {}
    for i, t in enumerate(targets):
        if t:
            items.setdefault(t, []).append(" ".join(w[:1].upper() + w[1:] for w in item_names[0x47 + i].split()))
    return names, level, reqs, to, items, hidden


def cross_check(tree, names, level, reqs, to):
    """Differences between the derived data and a staged build tree's compiled tables."""
    if not (tree / "src/main/evolution.c").exists():
        return [f"no staged tree at {tree}: not checked"]
    n2, l2, r2, t2 = read_tables(tree)
    out = []
    for t in sorted(reqs):
        if row(t) >= len(r2):
            out.append(f"{names[t]} ({t}): not in the compiled tables")
            continue
        a, b = reqs[t], r2[row(t)]
        d = {k: (a[k], b[k]) for k in FIELDS + ["flags"] if a[k] != b[k]}
        if level[t] in (1, 2):   # fixed evolutions: the row is unused
            d = {}
        elif level[t] == 3:      # the In-Training rule never reads these (retail rows hold -2 / 0 there)
            d = {k: x for k, x in d.items() if k not in ("battles", "techs")}
        if d:
            out.append(f"{names[t]} ({t}) row: derived vs compiled {d}")
        if t < len(l2) and l2[t] != level[t]:
            out.append(f"{names[t]} ({t}) level: derived {level[t]}, compiled {l2[t]}")
        if t in to and row(t) < len(t2) and sorted(to[t]) != sorted(t2[row(t)]) and level[t] < 5:
            out.append(f"{names[t]} ({t}) evolves to: derived {[names[x] for x in to[t]]}, compiled "
                       f"{[n2[x] if x < len(n2) else x for x in t2[row(t)]]}")
    return out


# ---------------------------------------------------------------- soft words
def stat_word(v):   # HP / MP rows are stored /10 already
    return ("some" if v < 100 else "good" if v < 200 else "strong" if v < 300 else "high" if v < 400
            else "very high" if v < 500 else "huge" if v < 600 else "massive")


def vague_word(x):
    return "good" if x < 150 else "strong" if x < 250 else "high" if x < 350 else "great" if x < 500 else "amazing"


def weight_word(w):
    return ("very light" if w <= 7 else "light" if w <= 12 else "slim" if w <= 17 else "on the light side" if w <= 24
            else "average" if w <= 34 else "on the heavy side" if w <= 44 else "heavy" if w <= 54
            else "very heavy")


def care_text(r):
    c, most = r["care"], bool(r["flags"] & 0x10)
    if r["flags"] & 0x40:
        return None   # not checked
    if not most:
        if c <= 0:
            return None   # >= 0: always met
        return ("a few mistakes" if c <= 4 else "several mistakes" if c <= 9 else "many mistakes"
                if c <= 14 else "lots of mistakes")
    return ("no mistakes" if c == 0 else "almost no mistakes" if c == 1 else "very few mistakes"
            if c <= 3 else "few mistakes" if c <= 5 else "not too many mistakes")


def bonus_texts(r, names):
    out = []
    if r["digimon"] != -1:
        out.append(f"came from {names[r['digimon']]}")
    if r["discipline"] != -1:
        d = r["discipline"]
        out.append("perfectly obedient" if d >= 100 else "very obedient" if d >= 90 else "obedient" if d >= 60
                   else "fairly obedient")
    if r["happiness"] != -1:
        h = r["happiness"]
        if r["flags"] & 0x02:   # G10: below the value
            out.append("unhappy" if h <= 0 else "not too happy")
        else:
            out.append("very happy" if h >= 90 else "happy" if h >= 50 else "fairly happy")
    if r["battles"] != -1:
        b = r["battles"]
        if r["flags"] & 0x01:   # at most
            out.append("never fought" if b <= 0 else "hardly any battles" if b <= 5 else "few battles")
        else:
            out.append("a few battles" if b <= 5 else "some battles" if b <= 20 else "many battles" if b <= 60
                       else "a great many battles")
    if r["techs"] != -1:
        n = r["techs"]
        out.append("a great many techniques" if n >= 40 else "many techniques" if n >= 28 else "a good few techniques")
    return out


def stats_text(r):
    """'huge Offense and Defense, high Speed' (grouped by word, strongest first, in stat order)."""
    groups = {}
    for k in STATS:
        if r[k] != -1:
            groups.setdefault(stat_word(r[k]), []).append(k)
    if not groups:
        return None
    order = sorted(groups, key=lambda w: -min(r[k] for k in groups[w]))
    return ", ".join(f"{w} {join_or([STAT_NAME[k] for k in groups[w]], 'and')}" for w in order)


# ---------------------------------------------------------------- special evolutions (code, not tables)
# "full" = the raised page's text instead of the table's, "extra" = a line after it, "vague" = the hint.
SPECIAL = {
    32: {  # evolution.c handleSpecialEvolutions mode 2 (after the sleep fade, partner.c): In-Training on screen 1, 50 %
        "full": ["An In-Training that sleeps in Kunemon's Bed in the Native Forest may wake up as Kunemon, by chance."],
        "vague": "They say a bed in the forest holds a strange spell.",
    },
    11: {  # getRookieEvolutionTarget: no target by 96 hours -> 11 (a Keramon that misses Infermon too)
        "full": ["A Rookie that fits nothing else after 4 days turns into Numemon."],
        "vague": "What a Rookie becomes when nothing else fits.",
    },
    39: {  # partner_impl.c: the virus bar at 16 -> Sukamon (from any type; it goes back later, PSTAT_SUKAMON_BACKUP)
        "full": ["Any Digimon turns into Sukamon when its filth gauge fills up: too many messes away from the toilet."],
        "vague": "Comes from too much mess. Any Digimon can end up as one.",
    },
    53: {  # partner_impl.c:1120: scolding a Rookie with discipline 0 and happiness -100, then mode 3 -> 53
        "full": ["Scold a Rookie that is as disobedient and unhappy as can be, and it may turn into Nanimon."],
        "vague": "Comes from a Rookie that is treated very badly.",
    },
    28: {  # mode 3: a Champion with evoTimer >= 240, 50 % (at 360 hours, or after the scold / praise animation)
        "full": ["A Champion that stays a Champion for 10 days or more may turn into Vademon, by chance."],
        "vague": "Visits Champions that never grow up.",
    },
    7: {  # mode 2: Birdramon (0x15) or Seadramon (0x0a) waking with discipline 100, happiness 100, no tiredness, 30 %
        "extra": "Also: a perfectly obedient, happy, rested Birdramon or Seadramon may become one on waking."},
    58: {  # mode 2: Vegiemon (0x19) waking, battles >= 50, discipline 100, 30 %
        "extra": "Also: a Vegiemon with many battles and perfect obedience may become one on waking."},
    47: {  # mode 2: Drimogemon (0x26) waking, Defense >= 500, discipline 100, 30 %
        "extra": "Also: a Drimogemon with huge Defense and perfect obedience may become one on waking."},
    49: {  # mode 3: Whamon (0x18) or Shellmon (0x23) at exactly 200 hours as a Champion, 30 %
        "extra": "Also: an old Whamon or Shellmon sometimes turns into one."},
    27: {  # script 156 (Factorial Town, Guardromon's remodel, 2000 Bits): a Mamemon partner
        "extra": "Also: Factorial Town can remodel a Mamemon into one."},
    41: {  # script 156: the remodel's failure
        "extra": "Also: a failed remodel in Factorial Town turns a Mamemon into one."},
    198: {  # work/maps/greymon_house.dws: MetalGreymon's upgrade (post-game, Greymon's bigger house)
        "extra": "Also: after the adventure, MetalGreymon can upgrade any Greymon once you have raised a "
                 "MetalGreymon."},
}
SECRET_EGG = {  # g10_line_patch_sources.py: a Numemon losing its last life leaves egg slot 5, one time in five; the
    # Fresh that hatches from it is the line's first (Tsumemon until the 2026-11-12 restage, Kuramon after it)
    "full": "A Numemon that loses its last life sometimes leaves a strange egg behind. {name} hatches from it.",
    "vague": "Some say a Numemon's last breath leaves a strange egg.",
}
EGG = {  # NOTES 22 (rebirth egg box: five eggs, a random one when all lives are lost); 199: the violet fifth egg
    1: "Hatches from one of Jijimon's eggs.", 15: "Hatches from one of Jijimon's eggs.",
    29: "Hatches from one of Jijimon's eggs.", 43: "Hatches from one of Jijimon's eggs.",
    199: "Hatches from the rare violet egg.",
}


# ---------------------------------------------------------------- text
def wrap(text, width=T.LINE_PX):
    words, lines, cur = text.split(), [], ""
    for w in words:
        cand = (cur + " " + w) if cur else w
        if cur and (T.line_px(cand) > width or T.line_units(cand) > T.LINE_UNITS):
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def boxes(paragraphs, max_lines):
    """Paragraphs wrapped and packed into as few boxes as possible, a paragraph split across two boxes only when that
    saves a box (cost: 10 a box, 6 a split)."""
    lines, para = [], []
    for k, p in enumerate(paragraphs):
        for ln in wrap(p):
            lines.append(ln)
            para.append(k)
    n = len(lines)
    best = [(0, n)] * (n + 1)
    for i in range(n - 1, -1, -1):
        best[i] = min((10 + (6 if j < n and para[j - 1] == para[j] else 0) + best[j][0], j)
                      for j in range(i + 1, min(n, i + max_lines) + 1))
    out, i = [], 0
    while i < n:
        out.append(lines[i:best[i][1]])
        i = best[i][1]
    return out


def problems(bx):
    probs = []
    for b in bx:
        for ln in b:
            bad = sorted({c for c in ln if c not in A.CHARS})
            if bad:
                probs.append(f"characters the font lacks {bad}: {ln!r}")
            elif T.line_px(ln) > T.LINE_PX:
                probs.append(f"{T.line_px(ln)} px > {T.LINE_PX}: {ln!r}")
            elif T.line_units(ln) > T.LINE_UNITS:
                probs.append(f"{T.line_units(ln)} units > {T.LINE_UNITS}: {ln!r}")
    return probs


def text_bytes(bx):
    return sum(2 + len(A.encode_text("|".join(b), "x")) + 4 for b in bx)   # TEXT op: 1a 00, text, 0d 00 00 00


class Lib:
    def __init__(self):
        self.names, self.level, self.reqs, self.to, self.items, self.hidden = load()
        self.sources = {}
        for s, ts in self.to.items():
            if s in self.hidden or self.level[s] not in (1, 2, 3, 4, 5):
                continue
            for x in ts:
                if x in self.reqs and self.level[x] >= 1 and x not in self.hidden and (
                        self.level[x] > self.level[s] or (self.level[s] == 5 and s != x)):
                    self.sources.setdefault(x, []).append(s)
        self.secret_fresh = next((t for t in sorted(self.to) if self.level[t] == 1 and t >= 200
                                  and t not in self.hidden), None)
        # raisable: reached from the hatchlings through the tables, plus the code's special cases
        reach, todo = set(), [t for t in (1, 15, 29, 43, 199, self.secret_fresh) if t] + [32, 11, 39, 53, 28]
        while todo:
            t = todo.pop()
            if t in reach or t in self.hidden:
                continue
            reach.add(t)
            todo += [x for x in self.to.get(t, []) if x in self.sources and t in self.sources[x]]
        self.reach = reach
        # the pages' "From:" lists name only sources a player can raise (2026-11-27, agent AK: while Dorimon was
        # retired, SaberLeomon's, Triceramon's and WarGreymon's still named the unreachable Raidramon, Apemon and
        # Flamedramon)
        self.sources = {x: [s for s in ss if s in reach] for x, ss in self.sources.items()}
        # the Diaboromon line (the user, 2026-11-12: hidden from the library until Diaboromon is beaten, trigger 789):
        # the secret egg's hatchling and everything that only grows from the line, up to Diaboromon
        sec, todo = set(), [self.secret_fresh] if self.secret_fresh else []
        while todo:
            t = todo.pop()
            if t in sec:
                continue
            sec.add(t)
            todo += [x for x in self.to.get(t, []) if self.sources.get(x) and set(self.sources[x]) <= sec | {t}]
        self.secret = sec
        self.item_lines = False   # the user, 2026-11-12: "No need to have 'or use item'"

    def shelf(self, t):
        return "Mega" if t in MEGA else LEVEL[self.level[t]]

    def title(self, t):
        sh = self.shelf(t)
        return f"{self.names[t]}, {article(sh)}" + (" Digimon" if sh in ("Fresh", "In-Training") else "")

    def src_level(self, t):
        lv = {self.level[s] for s in self.sources.get(t, [])}
        return LEVEL[max(lv)] if lv else LEVEL[max(self.level[t] - 1, 1)]

    def full_page(self, t):
        """The raised page as paragraphs. The four parts the game counts (calculateRequirementScore: care, weight
        +-5, every listed stat, one bonus) are listed with how many of them it takes."""
        names, r, lv, sp = self.names, self.reqs[t], self.level[t], SPECIAL.get(t, {})
        if "full" in sp:
            return [self.title(t) + "."] + sp["full"]
        if t == self.secret_fresh:
            return [self.title(t) + ".", SECRET_EGG["full"].format(name=names[t])]
        if lv == 1:
            return [self.title(t) + ".", EGG.get(t, "Hatches from an egg.")]
        src = [names[s] for s in self.sources.get(t, [])]
        prev = self.src_level(t)
        when = HOURS[LEVEL_NUM[prev]]
        paras = [self.title(t) + ".", f"From: {join_or(src)}."]
        if lv == 2:
            return [paras[0], f"From: {join_or(src)}, {when}."]
        if lv == 3:   # the In-Training rule: care and 'came from' always count, so weight OR best stat is enough
            best = [STAT_NAME[k] for k in STATS if r[k] == 1]
            if len(best) == 6:
                paras.append(f"{when.capitalize()} it grows into one, whatever its stats.")
            else:
                paras.append(f"{when.capitalize()}, its best stat must be {join_or(best)}, or it must be "
                             f"{weight_word(r['weight'])}. Both is surest.")
        else:
            parts = []
            st = stats_text(r)
            if st:
                parts.append("Stats: " + st)
            if not r["flags"] & 0x40:
                parts.append("Weight: " + weight_word(r["weight"]))
            ct = care_text(r)
            if ct:
                parts.append("Care: " + ct)
            bt = bonus_texts(r, names)
            if bt:
                parts.append("Bonus: " + join_or(bt))
            free = (ct is None) + bool(r["flags"] & 0x40)   # parts that always count (care >= 0; 0x40: care, weight)
            need = (4 if r["flags"] & 0x20 else 3) - free
            n = ["", "one", "two", "three", "four"]
            if need >= len(parts):
                rule = "all of these" if len(parts) > 1 else "this"
            else:
                rule = f"{n[need]} of these {n[len(parts)]}"
            if r["flags"] & 0x40:
                paras.append(f"Checked once a day at any age, it needs {rule}:")
            else:
                paras.append(f"{when.capitalize()}, it needs {rule}:")
            paras += parts
        if "extra" in sp:
            paras.append(sp["extra"])
        if self.item_lines and t in self.items:
            paras.append(f"Or use {join_or(self.items[t])} on {article(prev)}.")
        return paras

    def vague(self, t):
        sp, lv, r = SPECIAL.get(t, {}), self.level[t], self.reqs[t]
        if "vague" in sp:
            return [sp["vague"]]
        if t == self.secret_fresh:
            return [SECRET_EGG["vague"]]
        if lv == 1:
            return [EGG.get(t, "Hatches from an egg.")]
        prev = self.src_level(t)
        if lv == 2:
            return [f"Grows from {article(prev)} Digimon after a few hours."]
        if lv == 3:
            good = [STAT_NAME[k] for k in STATS if r[k] == 1]
            return [f"Grows from {article(prev)} that is good at {join_or(good)}." if len(good) < 6
                    else f"Grows from {article(prev)} of any kind."]
        vals = {k: r[k] for k in STATS if r[k] != -1}
        if not vals:
            return [f"Grows from {article(prev)}."]
        top = max(vals.values())
        tops = [STAT_NAME[k] for k in STATS if vals.get(k) == top]
        what = f"{vague_word(top)} stats all round" if len(tops) >= 4 else f"{vague_word(top)} {join_or(tops, 'and')}"
        mood = ", ".join(w for w, f in (("flawless", 0x20), ("gloomy", 0x02)) if r["flags"] & f)   # G10 flags
        return [f"Grows from {article(mood + ' ' + prev) if mood else article(prev)} with {what}."]


def raised_trigger(t):
    return 0x200 + t if t < 0x3F else 0x2D1 + t - 180 if 180 <= t < 224 else None   # setDigimonRaised (G5)


def resident_line(L, t):
    """The pre-library resident's short version of a Champion's page (one or two speaker boxes)."""
    r, src = L.reqs[t], [L.names[s] for s in L.sources.get(t, [])]
    src_txt = join_or(src) if len(src) <= 3 else f"{src[0]}, {src[1]} and others"
    prose = {"very light": "a very light body", "light": "a light body", "slim": "a slim body",
             "on the light side": "a trim body", "average": "an average weight", "on the heavy side":
             "a sturdy body", "heavy": "a heavy body", "very heavy": "a very heavy body"}
    bits = [x for x in (stats_text(r), prose[weight_word(r["weight"])] if not r["flags"] & 0x40 else None) if x]
    ct = care_text(r)
    if ct:
        bits.append(ct.replace("mistakes", "care mistakes"))
    return [f"{L.names[t]} grows from {src_txt}.", f"It wants {join_or(bits, 'and')}."]


def resident_days(L):
    """Two table Champions a day (pstat 0x6A = DAY 0-29 after STORE_DATE 0x69), cycling."""
    champs = sorted((t for t in L.reach if L.shelf(t) == "Champion" and "full" not in SPECIAL.get(t, {})),
                    key=lambda t: L.names[t])
    pairs = [champs[i:i + 2] for i in range(0, len(champs), 2)]
    return [(d, pairs[d % len(pairs)]) for d in range(30)], len(pairs)


def main():
    a = sys.argv[1:]
    tree = Path(a[a.index("--tree") + 1]) if "--tree" in a else ROOT / "work/native/build/g11_test/src"
    out = Path(a[a.index("--out") + 1]) if "--out" in a else ROOT / "work/out/library_20261112/hints.txt"
    L = Lib()
    diffs = cross_check(tree, L.names, L.level, L.reqs, L.to)
    lines = ["Library hint prototype: generated by work/tools/library_hints.py (no game change).",
             "Data: games/dw1's retail tables + work/species/g4_proposal.json as g4_patch_sources.py applies it.",
             f"Cross-check against {tree}: {len(diffs)} differences (listed at the end).",
             "Limits: 232 px and 31 units a line; the library's pages are narrator boxes (4 lines), the hints and the "
             "resident's lines speaker boxes (3 lines)."]
    flagged, sizes, count, samples = [], {}, {}, {}
    for shelf in SHELVES:
        members = sorted((t for t in L.reach if L.shelf(t) == shelf), key=lambda t: L.names[t])
        lines += ["", "=" * 78, f"SHELF {shelf} ({len(members)})", "=" * 78]
        for t in members:
            fp = boxes(L.full_page(t), NARRATOR_LINES)
            vg = boxes(L.vague(t), SPEAKER_LINES)
            p = problems(fp) + problems(vg)
            sizes[shelf] = sizes.get(shelf, 0) + text_bytes(fp) + text_bytes(vg)
            count[shelf] = count.get(shelf, 0) + 1
            lines.append(f"\n{L.names[t]}  (type {t}, raised flag = trigger {raised_trigger(t)}; page {len(fp)} "
                         f"boxes, {text_bytes(fp)} B; hint {text_bytes(vg)} B)")
            lines.append("  (a) raised: the page (narrator boxes)")
            for k, bx in enumerate(fp):
                lines += [f"    [{k + 1}] {bx[0]}"] + [f"        {ln}" for ln in bx[1:]]
            lines.append("  (b) not raised: the hint (one speaker box)")
            lines += [f"        {ln}" for bx in vg for ln in bx]
            if len(vg) > 1:
                p.append(f"the hint needs {len(vg)} boxes (want 1)")
            if len(fp) > 4:
                p.append(f"the page needs {len(fp)} boxes (want at most 4)")
            for x in p:
                lines.append("  !! " + x)
                flagged.append(f"{L.names[t]}: {x}")
            samples[L.names[t]] = {"type": t, "shelf": shelf, "page": fp, "hint": vg}
    lines += ["", "=" * 78, "SUMMARY", "=" * 78]
    for s in SHELVES:
        lines.append(f"  {s:12} {count.get(s, 0):3} Digimon, text {sizes.get(s, 0):6} B (pages + hints, TEXT ops "
                     "only; one DG script holds at most 16384 B)")
    lines.append(f"  total text {sum(sizes.values())} B")
    partners = [t for t in list(range(1, NUM_PARTNER)) + sorted(x for x in L.reqs if x >= NUM_ORIGINAL)]
    excluded = sorted(set(partners) - L.reach)
    lines.append("  not shelved: " + ", ".join(f"{L.names[t]} ({t})" for t in excluded)
                 + "  [hidden in species.json, or no path leads there]")
    lines.append(f"  flagged: {len(flagged)}")
    lines += ["    " + f for f in flagged]
    days, n_pairs = resident_days(L)
    lines += ["", "=" * 78, f"THE RESIDENT'S DAY LINES (two Champions a day, {n_pairs} pairs, DAY 0-29 cycling)",
              "=" * 78]
    res_bytes, seen = 0, set()
    for d, pair in days:
        lines.append(f"  day {d:2}: " + " + ".join(L.names[t] for t in pair))
        for t in pair:
            if t in seen:
                continue
            seen.add(t)
            bx = boxes(resident_line(L, t), SPEAKER_LINES)
            res_bytes += text_bytes(bx)
            for x in problems(bx) + ([f"{len(bx)} boxes (want at most 2)"] if len(bx) > 2 else []):
                lines.append(f"    !! {L.names[t]}: {x}")
                flagged.append(f"resident {L.names[t]}: {x}")
            lines += [f"      {ln}" for b in bx for ln in b + ["--"]]
    lines.append(f"  text {res_bytes} B")
    lines += ["", f"Cross-check against the staged build tree {tree}:"] + ["  " + d for d in diffs]
    lines.append(f"Flagged in all: {len(flagged)}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(L.reach)} Digimon on {len(SHELVES)} shelves, {len(flagged)} flagged, {len(diffs)} differences from "
          f"the staged tree -> {out}")
    if "--json" in a:
        out.with_suffix(".json").write_text(json.dumps(samples, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
