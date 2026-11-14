# Aim check of the evolution tree (DW1 rules as in g4_evo_sim.py): for every Rookie/Champion and each of its targets, the best odds a player can get by choosing how to raise the partner (weight, care mistakes, discipline, happiness, battles, which stats to push), and what steals the target otherwise.
#   python evo_aim.py <dw1_evo_data.json> [g4_proposal.json | --vanilla] [--json out.json]
# Each choice is scored by how often the target wins over nearby partners (weight +-3, stats +-15 %, now and then an
# off-stat that grew anyway); "aim" is the best choice's share, "thieves" what wins in that choice's misses.
import itertools
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from g4_evo_sim import STATS, choose, new_req, orig_req  # noqa: E402

TRIES = 60
LEVELS = {"Fresh": 1, "In-Training": 2, "Rookie": 3, "Champion": 4, "Ultimate": 5}


def tree(data, prop):
    D = data["digimon"]
    ids = {d["name"]: d["type"] for d in D[:66]} | {x["name"]: x["type"] for x in prop["new"]}
    name = {v: k for k, v in ids.items()}
    lvl = {d["type"]: d["level"] for d in D[:66]} | {x["type"]: LEVELS[x["level"]] for x in prop["new"]}
    reqs = {d["type"]: orig_req(d["requirements"]) for d in D[1:63]}
    for x in prop["new"]:
        if x["level"] in ("Champion", "Ultimate"):
            reqs[x["type"]] = new_req(x["req"], ids)
    for nm, q in prop["existing"]["requirements"].items():
        reqs[ids[nm]] = new_req(q, ids)
    paths = {d["type"]: [t for t in (d["path"] or {"to": []})["to"] if 1 <= t < 66] for d in D[1:63]}
    for src, adds in prop["existing"]["add_to"].items():
        paths[ids[src]] = paths.get(ids[src], []) + [ids[t] for t in adds if ids[t] not in paths.get(ids[src], [])]
    for x in prop["new"]:
        paths[x["type"]] = [ids[t] for t in x["to"]]
    if 180 in name and 180 not in paths[4]:
        paths[4] = paths[4] + [180]   # G1: Betamon -> Veedramon
    for t in list(paths):              # the game keeps the original targets first (g4_patch_sources.py); ties go early
        if t < 180:
            paths[t] = [x for x in paths[t] if x < 180] + [x for x in paths[t] if x >= 180]
    for src, names in prop["existing"].get("order", {}).items():   # g4_patch_sources.py "order"
        if not src.startswith("_"):
            paths[ids[src]] = [ids[n] for n in names]
    return ids, name, lvl, reqs, paths


def stat_profiles(req, level):
    """Stat choices for a target: its required stats raised (evenly, or one pushed further), the rest kept lower."""
    base = 120 if level == 3 else 450
    need = {k: max(int(v * 1.2), base) for k, v in req["stats"].items()}
    out = []
    for low_k in (0.6, 0.3):
        low = int(min(need.values()) * low_k) if need else base
        even = {k: need.get(k, low) for k in STATS}
        out.append(even)
        for k in need:
            p = dict(even)
            p[k] = int(p[k] * 1.4)
            out.append(p)
    return out


def choices(req, level):
    weights = [req["weight"] + d for d in (-3, 0, 3)] if req["weight"] >= 0 else [15, 30, 45]
    cares = [c for c in (0, 1, 3, 5, 8, 10, 15, 20) if (c <= req["care"] if req["max_care"] else c >= req["care"])] or [0]
    for st, w, c, dis, hap, bat in itertools.product(stat_profiles(req, level), weights, cares, (20, 60, 100),
                                                     (-30, 0, 50, 100), (0, 10, 30, 60, 120)):   # -30: unhappy (G10)
        yield st | {"weight": max(1, w), "care": c, "discipline": dis, "happiness": hap, "battles": bat, "techs": 30}


def vary(p, rng):
    q = dict(p)
    q["weight"] = max(1, p["weight"] + rng.randint(-3, 3))
    for k in STATS:
        q[k] = max(1, int(p[k] * rng.uniform(0.85, 1.15)))
    if rng.random() < 0.3:
        k = rng.choice(STATS)
        q[k] = int(q[k] * 1.4)
    return q


def aim(src, t, paths, reqs, level):
    winners = [p for p in choices(reqs[t], level) if choose(src, paths[src], reqs, p) == t]
    if not winners:
        return 0, {}, None
    rng = random.Random(src * 1000 + t)
    best = (-1, {}, None)
    for p in rng.sample(winners, min(len(winners), 40)):
        wins, thieves = 0, {}
        for _ in range(TRIES):
            w = choose(src, paths[src], reqs, vary(p, rng))
            if w == t:
                wins += 1
            else:
                thieves[w] = thieves.get(w, 0) + 1
        if wins > best[0]:
            best = (wins, thieves, p)
    return round(100 * best[0] / TRIES), best[1], best[2]


def main():
    a = sys.argv[1:]
    data = json.loads(Path(a[0]).read_text(encoding="utf-8"))
    prop = {"new": [], "existing": {"add_to": {}, "requirements": {}}} if "--vanilla" in a \
        else json.loads(Path(a[1]).read_text(encoding="utf-8"))
    ids, name, lvl, reqs, paths = tree(data, prop)
    report = {}
    for src in sorted(paths, key=lambda t: (lvl.get(t, 9), t)):   # level 5: Infermon (its once-a-day check, 2026-11-12)
        if lvl.get(src) not in (3, 4, 5) or not paths[src]:
            continue
        rows = []
        for t in paths[src]:
            if reqs.get(t) is None:
                rows.append({"target": name[t], "aim": None})
                continue
            pct, thieves, p = aim(src, t, paths, reqs, lvl[src])
            r = reqs[t]
            rows.append({"target": name[t], "aim": pct,
                         "thieves": {("none" if k is None else name[k]): round(100 * v / TRIES) for k, v in
                                     sorted(thieves.items(), key=lambda kv: -kv[1])[:2]},
                         "recipe": None if p is None else {k: p[k] for k in ("weight", "care", "discipline", "happiness", "battles")},
                         "stats": sorted(r["stats"]), "weight": r["weight"],
                         "care": ("<=" if r["max_care"] else ">=") + str(r["care"]), "daily": bool(r.get("daily"))})
        report[name[src]] = {"level": lvl[src], "targets": rows}
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(report, indent=1), encoding="utf-8")
    for src, v in report.items():
        print(f"{src} ({['', 'Fresh', 'In-Training', 'Rookie', 'Champion', 'Ultimate'][v['level']]}), {len(v['targets'])} targets:")
        for r in v["targets"]:
            if r["aim"] is None:
                print(f"   {r['target']:14s} --  no requirement row")
                continue
            th = ", ".join(f"{k} {p}%" for k, p in r["thieves"].items())
            cond = ("once a day, stats and bonus only" if r["daily"]   # flag 0x40: care and weight not checked
                    else f"w{r['weight']}, care {r['care']}")
            print(f"   {r['target']:14s} aim {r['aim']:3d}%  [{'/'.join(s[:3] for s in r['stats'])}, {cond}]"
                  + (f"  misses go to {th}" if th else ""))


if __name__ == "__main__":
    main()
