# Monte Carlo of DW1's Rookie->Champion and Champion->Ultimate choice (calculateRequirementScore + get*EvolutionTarget) before/after the G4 proposal: win shares per source, starved or dominating targets.
#   python g4_evo_sim.py <dw1_evo_data.json> <g4_proposal.json> [samples=20000]
import json
import random
import sys
from pathlib import Path

STATS = ["hp", "mp", "offense", "defense", "speed", "brain"]


def orig_req(r):
    if not r or (r["hp"] == -1 and r["care"] == -1 and r["digimon"] == -1):
        return None
    return {"stats": {k: r[k] for k in STATS if r[k] != -1}, "care": r["care"], "max_care": r["max_care"],
            "weight": r["weight"], "from": r["digimon"], "discipline": r["discipline"], "happiness": r["happiness"],
            "battles": r["battles"], "max_battles": r["max_battles"], "techs": r["techs"]}


def new_req(q, ids):
    b = q.get("bonus", {})
    bat = b.get("battles")
    hap = b.get("happiness", -1)   # G10: "<N" = below N
    daily = bool(q.get("daily"))   # 2026-11-12 (flag 0x40): care mistakes and weight not checked (count as met)
    care = q.get("care", "-1")
    return {"stats": {k: (v // 10 if k in ("hp", "mp") else v) for k, v in q["stats"].items()}, "daily": daily,
            "care": int(care.lstrip("<>=")), "max_care": care.startswith("<="), "weight": q.get("weight", -1),
            "from": ids.get(b.get("from"), -1), "discipline": b.get("discipline", -1),
            "happiness": int(hap[1:]) if isinstance(hap, str) else hap, "happiness_below": isinstance(hap, str),
            "battles": int(bat.lstrip("<>=")) if bat else -1, "max_battles": bool(bat and bat.startswith("<=")),
            "techs": b.get("techs", -1), "all": bool(q.get("all"))}


def points(req, cur, p):
    pts = (p["care"] <= req["care"]) if req["max_care"] else (p["care"] >= req["care"])
    pts += abs(p["weight"] - req["weight"]) <= 5
    if req.get("daily"):   # flag 0x40 (Infermon -> Diaboromon): care and weight count as met
        pts = 2
    pts += all(p[k] >= v for k, v in req["stats"].items())
    happy = (p["happiness"] < req["happiness"]) if req.get("happiness_below") else (p["happiness"] >= req["happiness"])
    bonus = (req["from"] != -1 and cur == req["from"]) or (req["discipline"] != -1 and p["discipline"] >= req["discipline"]) \
        or (req["happiness"] != -1 and happy) \
        or (req["techs"] != -1 and p["techs"] >= req["techs"])
    if req["battles"] != -1:
        bonus = bonus or ((p["battles"] <= req["battles"]) if req["max_battles"] else (p["battles"] >= req["battles"]))
    pts += bonus
    return 0 if req.get("all") and pts < 4 else pts   # G10 flag 0x20: every part needed


def choose(cur, targets, reqs, p):
    """getRookieEvolutionTarget / getChampionEvolutionTarget, including their quirk: statTotal and statCount are only
    reset when a candidate becomes the new best, so a losing candidate's (already divided) average carries into the
    next candidate's sum and count."""
    best, score, total, count = None, 0, 0, 0
    for t in targets:
        r = reqs.get(t)
        if r is None or points(r, cur, p) < 3:
            continue
        for k in STATS:
            if k in r["stats"]:
                total += p[k]
                count += 1
        total = int(total / count) if count else total   # C division (the game would divide by 0 for a row with no stats)
        if score < total:
            best, score, total, count = t, total, 0, 0
    return best


def sample(level, rng):
    """A plausible partner at evolution time (stats in requirement units: HP/MP /10). Wide on purpose."""
    if level == 3:   # Rookie at ~day 6-8 of raising
        st = {"hp": rng.randint(50, 250), "mp": rng.randint(50, 250)} | {k: rng.randint(30, 250) for k in STATS[2:]}
        return st | {"care": rng.choice([0, 0, 1, 1, 2, 3, 4, 5, 6, 8]), "weight": rng.randint(5, 45),
                     "discipline": rng.randint(0, 100), "happiness": rng.randint(-20, 100), "battles": rng.randint(0, 30),
                     "techs": rng.randint(5, 40)}
    st = {"hp": rng.randint(200, 900), "mp": rng.randint(200, 900)} | {k: rng.randint(100, 700) for k in STATS[2:]}
    return st | {"care": rng.choice([0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 18]), "weight": rng.randint(5, 70),
                 "discipline": rng.randint(0, 100), "happiness": rng.randint(-20, 100), "battles": rng.randint(0, 120),
                 "techs": rng.randint(15, 60)}


def main():
    a = sys.argv[1:]
    data = json.loads(Path(a[0]).read_text(encoding="utf-8"))
    prop = json.loads(Path(a[1]).read_text(encoding="utf-8"))
    n = int(a[2]) if len(a) > 2 else 20000
    D = data["digimon"]
    ids = {d["name"]: d["type"] for d in D[:66]} | {x["name"]: x["type"] for x in prop["new"]}
    name = {v: k for k, v in ids.items()}
    lvl = {d["type"]: d["level"] for d in D[:66]} | {x["type"]: {"Fresh": 1, "In-Training": 2, "Rookie": 3, "Champion": 4, "Ultimate": 5}[x["level"]]
                                                     for x in prop["new"]}
    reqs_before = {d["type"]: orig_req(d["requirements"]) for d in D[1:63]}
    paths_before = {d["type"]: [t for t in (d["path"] or {"to": []})["to"] if 1 <= t < 66] for d in D[1:63]}
    reqs_after = dict(reqs_before)
    for x in prop["new"]:
        if x["level"] in ("Champion", "Ultimate"):   # Rookies use the In-Training rule; Fresh / In-Training rows are unused
            reqs_after[x["type"]] = new_req(x["req"], ids)
    for nm, q in prop["existing"]["requirements"].items():
        reqs_after[ids[nm]] = new_req(q, ids)
    paths_after = {k: list(v) for k, v in paths_before.items()}
    for src, adds in prop["existing"]["add_to"].items():
        paths_after[ids[src]] += [ids[t] for t in adds]
    for x in prop["new"]:
        paths_after[x["type"]] = [ids[t] for t in x["to"]]
    paths_after[4] = paths_after[4] + ([180] if 180 not in paths_after[4] else [])   # G1: Betamon -> Veedramon
    paths_before[4] = paths_before[4]

    rng = random.Random(12)
    report = {}
    for src in sorted(paths_after):   # level 5: an Ultimate with a target (Infermon, checked once a day since 2026-11-12)
        if lvl.get(src) not in (3, 4, 5) or not paths_after[src]:
            continue
        rows = {}
        for tag, paths, reqs in (("before", paths_before, reqs_before), ("after", paths_after, reqs_after)):
            if src not in paths or not paths[src]:
                continue
            wins = {}
            r2 = random.Random(src)
            for _ in range(n):
                p = sample(lvl[src], r2)
                w = choose(src, paths[src], reqs, p)
                wins[w] = wins.get(w, 0) + 1
            rows[tag] = {name.get(k, "no evolution" if k is None else k): round(100 * v / n, 1) for k, v in
                         sorted(wins.items(), key=lambda kv: -kv[1])}
        report[name[src]] = rows
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
