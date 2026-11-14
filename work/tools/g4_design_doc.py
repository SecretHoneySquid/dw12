# Render the G4 design (proposal JSON + extracted DW1 data) to Markdown, checking it against DW1's evolution rules (slot limits, first-tech rule, tech compatibility, In-Training outcome simulation).
#   python g4_design_doc.py <dw1_evo_data.json> <g4_proposal.json> <out.md> [g4_evo_sim.json]
import json
import sys
from pathlib import Path

STATS = ["hp", "mp", "offense", "defense", "speed", "brain"]
SHORT = {"hp": "HP", "mp": "MP", "offense": "Off", "defense": "Def", "speed": "Spd", "brain": "Brn"}
FIRST_TECH = {"Fire": 0, "Battle": 40, "Air": 8, "Earth": 32, "Ice": 16, "Mech": 24, "Filth": 49}   # evl.c moveBase
LEVEL_NO = {"Fresh": 1, "In-Training": 2, "Rookie": 3, "Champion": 4, "Ultimate": 5}


def main():
    a = sys.argv[1:]
    if len(a) not in (3, 4):
        sys.exit("usage: g4_design_doc.py <dw1_evo_data.json> <g4_proposal.json> <out.md> [g4_evo_sim.json]")
    sim_odds = json.loads(Path(a[3]).read_text(encoding="utf-8")) if len(a) > 3 else None
    data = json.loads(Path(a[0]).read_text(encoding="utf-8"))
    prop = json.loads(Path(a[1]).read_text(encoding="utf-8"))
    D, M = data["digimon"], data["moves"]
    partners = [d for d in D[1:66] if d["level"] in (1, 2, 3, 4, 5) and d["name"] != "WereGarurumon"]
    by_name = {d["name"]: d for d in partners}
    new = {n["name"]: n for n in prop["new"]}
    problems = []

    def level_of(name):
        return new[name]["level"] if name in new else by_name[name]["level_name"]

    # dw12 techs (ids 122+, new_techs.json beside the proposal) carry their own anchors for the owners' templates
    nt_path = Path(a[1]).with_name("new_techs.json")
    for t in (json.loads(nt_path.read_text(encoding="utf-8"))["techs"] if nt_path.exists() else []):
        M += [None] * (t["id"] + 1 - len(M))
        M[t["id"]] = {"id": t["id"], "name": t["name"], "power": t["stats"]["power"], "mp": t["stats"]["mp"],
                      "range": t["stats"]["range"], "specialty": t["stats"]["special"], "status": t["stats"]["status"],
                      "accuracy": t["stats"]["accuracy"], "efe_types": [e["type"] for e in t["anchors"]]}

    def tech(t):
        return M[t]["name"]

    # ---------- requirement formatting (original rows and proposals share one format)
    def fmt_orig(d):
        r = d["requirements"]
        if not r or (r["hp"] == -1 and r["care"] == -1 and r["digimon"] == -1):
            return None
        out = {"care": ("<=" if r["max_care"] else ">=") + str(r["care"]), "weight": r["weight"], "bonus": []}
        if d["level"] == 3:
            out["stats"] = "highest: " + "/".join(SHORT[k] for k, rk in zip(STATS, ["hp", "mp", "offense", "defense", "speed", "brain"])
                                                  if r[rk] == 1)
        else:
            out["stats"] = ", ".join(f"{SHORT[k]} {r[k] * 10 if k in ('hp', 'mp') else r[k]}" for k in STATS if r[k] not in (-1, 0)) or "-"
        if r["digimon"] != -1:
            out["bonus"].append("from " + D[r["digimon"]]["name"])
        if r["discipline"] != -1:
            out["bonus"].append(f"discipline {r['discipline']}")
        if r["happiness"] != -1:
            out["bonus"].append(f"happiness {r['happiness']}")
        if r["battles"] != -1 and r["battles"] >= 0:
            out["bonus"].append(("max " if r["max_battles"] else "") + f"{r['battles']} battles")
        if r["techs"] > 0:
            out["bonus"].append(f"{r['techs']} techs")
        return out

    def fmt_new(n, req):
        if not req:   # a fixed evolution (G10: Tsumemon -> Keramon, getFreshEvolutionTarget)
            return {"care": "-", "weight": None, "bonus": [], "stats": "fixed: from " +
                    ", ".join(m["name"] for m in new.values() if n["name"] in m["to"])}
        out = {"care": req.get("care", "-"), "weight": req.get("weight"), "bonus": [], "all": bool(req.get("all")),
               "daily": bool(req.get("daily"))}   # daily (flag 0x40, 2026-11-12): care and weight not checked
        if n["level"] == "Rookie":
            out["stats"] = "highest: " + "/".join(SHORT[k] for k in req["highest"])
            out["bonus"].append("from " + req["from"])
        else:
            out["stats"] = ", ".join(f"{SHORT[k]} {req['stats'][k]}" for k in STATS if k in req["stats"])
            b = req.get("bonus", {})
            if "from" in b:
                out["bonus"].append("from " + b["from"])
            if "discipline" in b:
                out["bonus"].append(f"discipline {b['discipline']}")
            if "happiness" in b:   # a number: at least; "<N": below (G10)
                h = b["happiness"]
                out["bonus"].append(f"happiness below {h[1:]}" if isinstance(h, str) else f"happiness {h}")
            if "battles" in b:
                out["bonus"].append(("max " if b["battles"].startswith("<=") else "") + b["battles"].lstrip("<>=") + " battles")
            if "techs" in b:
                out["bonus"].append(f"{b['techs']} techs")
        return out

    def care_txt(c):
        return c if c == "-" else ("max " if c.startswith("<=") else "min ") + c.lstrip("<>=")

    def weight_txt(w):
        return "-" if w is None else f"{w} ({max(1, w - 5)}–{w + 5})"

    def row(r):
        bonus = " or ".join(r["bonus"]) or "-"
        if r.get("daily"):   # flag 0x40 + level 5's once-a-day check (Infermon -> Diaboromon)
            bonus += " (checked once a day: the stats and this, both needed; no care or weight condition)"
        elif r.get("all"):   # G10 flag 0x20
            bonus += " (all four needed)"
        return f"{r['stats']} | {care_txt(r['care'])} | {weight_txt(r['weight'])} | {bonus}"

    # ---------- evolution graph after the proposal
    to_after = {d["name"]: list(D[t]["name"] for t in (d["path"] or {"to": []})["to"] if 1 <= t < 66) for d in partners}
    for src, adds in prop["existing"]["add_to"].items():
        to_after[src] = to_after[src] + adds
    for n in new.values():
        to_after[n["name"]] = list(n["to"])
    to_after["Betamon"] = [x for x in to_after["Betamon"]]
    if "Veedramon" not in to_after["Betamon"]:
        to_after["Betamon"].insert(4, "Veedramon")   # G1 path (already in the game)
    from_after = {}
    for src, tos in to_after.items():
        for t in tos:
            from_after.setdefault(t, []).append(src)
    for src, tos in to_after.items():
        if len(tos) > 6:
            problems.append(f"{src} has {len(tos)} evolution targets (max 6)")
        for t in tos:
            ls, lt = LEVEL_NO.get(level_of(src)), LEVEL_NO.get(level_of(t))
            if ls and lt and lt != ls + 1 and not new.get(src, {}).get("skips_level"):   # G10: Tsumemon, by design
                problems.append(f"{src} ({level_of(src)}) -> {t} ({level_of(t)}) skips or repeats a level")
    for n in new.values():
        if n["level"] not in ("Fresh", "Rookie") and not from_after.get(n["name"]):   # a Fresh hatches from an egg
            problems.append(f"{n['name']} cannot be reached")

    # ---------- techs: compatibility with the template's effects, first-tech rule, list sizes
    def mark(n, t):
        own = D[n["template"]]["moves"]
        if t in own:
            return "✓"
        if n["template"] in M[t]["efe_types"]:
            return "~"
        return "✗"

    for n in new.values():
        ts = [int(x, 16) for x in n["techs"]]
        base = FIRST_TECH[n["specialties"][0]]
        # below Rookie the game equips the first tech whatever the specialty (evl.c: level < 3 -> moves[0] = 0x2e)
        if n["level"] not in ("Fresh", "In-Training") and not any(base <= t <= base + 8 for t in ts[:-1] + ts[-1:]):
            problems.append(f"{n['name']}: no {n['specialties'][0]} tech (ids {base}..{base + 8}); evolution would equip an empty slot")
        bad = [tech(t) for t in ts if mark(n, t) == "✗"]
        if bad:
            problems.append(f"{n['name']}: techs not usable with template {D[n['template']]['name']}'s effects: {bad}")
        if len(ts) > 16:
            problems.append(f"{n['name']}: {len(ts)} techs (max 16)")

    # ---------- In-Training -> Rookie simulation (calculateRequirementScore + getInTrainingEvolutionTarget)
    def rookie_req(name):
        if name in new:
            r = new[name]["req"]
            return set(r["highest"]), r["weight"]
        r = by_name[name]["requirements"]
        return {k for k in STATS if r[k] == 1}, r["weight"]

    sim = {}
    for it in ("Koromon", "Tsunomon", "Tokomon", "Tanemon"):
        grid = {}
        for stat in STATS:
            cells = []
            for w in (5, 10, 15, 20, 25, 30):
                best, best_score = None, 0
                for cand in to_after[it]:
                    flags, rw = rookie_req(cand)
                    score = 1 + (abs(w - rw) <= 5) + (stat in flags) + 1   # care >= 0, weight, highest stat, from In-Training
                    if best_score < score and score >= 3:
                        best, best_score = cand, score
                cells.append(best)
            grid[stat] = cells
        sim[it] = grid
        reach = {c for cells in grid.values() for c in cells}
        for cand in to_after[it]:
            if cand not in reach:
                problems.append(f"{it}: {cand} never wins at weights 5..30")

    # ---------- document
    L = []
    w = L.append
    w("# G4 design: evolution chart, requirements and tech lists (draft)\n")
    w("Generated by `work/tools/g4_design_doc.py` from `work/species/g4_proposal.json` (the proposal) and the DW1 decomp "
      "data (`work/tools/dw1_evo_data.py`). Edit the JSON and regenerate; the checks below rerun every time.\n")
    w("## How DW1 picks an evolution (verified in `src/main/evolution.c`)\n")
    w("- A Digimon can only become one of the up to **6 targets** in its path list. Each target has one requirement row.")
    w("- The row gives **4 points**: care mistakes, weight (requirement ±5), stats, and a bonus. The bonus is met by any "
      "one of its conditions.")
    w("- **In-Training → Rookie:** the stat point is \"the partner's highest stat is one of these\". The first target "
      "with the highest score wins, and it needs at least 3 points.")
    w("- **Rookie → Champion, Champion → Ultimate:** the stat point needs every listed stat at or above its minimum. "
      "Among targets with 3+ points, the one whose required stats have the highest average wins. A target only needs "
      "3 of the 4 points, so meeting every requirement of the one you want does not guarantee it: a Digimon you also "
      "qualify for can win if its stats average higher. Example: an Agumon with every Greymon requirement but HP 2000 "
      "becomes Tyrannomon, because Tyrannomon's average (HP/10 and Def) is higher; at HP 900 it becomes Greymon.")
    w("- Two quirks in that code: the running average is only reset when a target takes the lead, so a losing target's "
      "average leaks into the next one's; and a target you have raised before scores 0 against a leader you haven't. "
      "Nothing is random; the same partner always gets the same result.")
    w("- The original Rookies all require weight 15 and score their care and bonus points automatically. So a new Rookie "
      "under the same In-Training only wins in its own **weight band**: light (requirement 5, weight 1–10) or heavy "
      "(requirement 25, weight 20–30). At exactly 10 or 20 both bands count, and an original Rookie with the same stat wins "
      "the tie because it is earlier in the list.")
    w("- On evolving, the game equips a tech of the Digimon's first specialty from its tech list, so every list needs one "
      "(the Flamedramon Tech-menu crash).")
    w("- New types use their animation template's tech effects, so their techs must be ones the template can use: "
      "✓ = in the template's own list (certain), ~ = the effect file lists the template type (very likely; the scan agrees "
      "with 602 of 608 known pairs, verify in game), ✗ = not usable.\n")

    w("## Checks\n")
    w("\n".join(f"- ⚠ {p}" for p in problems) if problems else "- All checks pass: path slots ≤ 6, levels step by one, "
      "every new type is reachable, every tech list has a first-specialty tech and only usable techs, and every new "
      "Rookie wins somewhere in the In-Training simulation.")
    w("")

    w("## Proposed evolution chart\n")
    w("New types in **bold**. Existing paths are unchanged; only targets are added.\n")
    w("| Digimon | Level | Evolves from | Evolves to |")
    w("|---|---|---|---|")
    order = ["In-Training", "Rookie", "Champion", "Ultimate"]
    names = sorted({*to_after, *from_after}, key=lambda x: (order.index(level_of(x)) if level_of(x) in order else 9,
                                                            x not in new, x))
    touched = set(new) | set(prop["existing"]["add_to"]) | {t for n in new.values() for t in n["to"]} | \
        {t for adds in prop["existing"]["add_to"].values() for t in adds} | set(prop["existing"]["requirements"])
    for nm in names:
        if nm not in touched or level_of(nm) not in order:
            continue
        b = (lambda x: f"**{x}**" if x in new else x)
        w(f"| {b(nm)} | {level_of(nm)} | {', '.join(b(x) for x in from_after.get(nm, [])) or '-'} | "
          f"{', '.join(b(x) for x in to_after.get(nm, [])) or '-'} |")
    w("")

    w("## In-Training outcomes after the change (simulated)\n")
    w("Which Rookie each In-Training becomes, by the partner's highest stat (rows) and weight (columns), assuming the "
      "usual 0+ care mistakes. New Rookies in **bold**.\n")
    for it, grid in sim.items():
        w(f"**{it}**\n")
        w("| Highest stat | wt 5 | wt 10 | wt 15 | wt 20 | wt 25 | wt 30 |")
        w("|---|---|---|---|---|---|---|")
        for stat, cells in grid.items():
            w(f"| {SHORT[stat]} | " + " | ".join(f"**{c}**" if c in new else (c or "-") for c in cells) + " |")
        w("")

    if sim_odds:
        w("## Balance: evolution odds (simulated)\n")
        w("Share of 20,000 random partners (stats, care mistakes, weight, discipline, happiness, battles, techs drawn "
          "from wide ranges; `work/tools/g4_evo_sim.py`) that become each target, run on the real DW1 rules. The absolute "
          "numbers depend on those made-up ranges, so compare rows against each other: original DW1 Rookies stall "
          "(\"none\") 18–42 % of the time and Champions 75–99 %. Original Agumon -> Greymon is 1.5 %, so DW1 has rare "
          "outcomes on purpose.\n")
        w("| Evolving Digimon | Before (DW1) | After |")
        w("|---|---|---|")
        for src, rows in sim_odds.items():
            if rows.get("before") == rows.get("after"):
                continue
            f = (lambda r: ", ".join(f"{k.replace('no evolution', 'none')} {v}%" for k, v in r.items()) if r else "(new)")
            w(f"| {'**' + src + '**' if src in new else src} | {f(rows.get('before'))} | {f(rows.get('after'))} |")
        w("")

    for lvl in ("Rookie", "Champion", "Ultimate"):
        rows = [n for n in prop["new"] if n["level"] == lvl]
        w(f"## New {lvl}s: requirements\n")
        w("| Digimon | Stats | Care mistakes | Weight | Bonus (any one) | For comparison: a DW1 row of this level |")
        w("|---|---|---|---|---|---|")
        for n in rows:
            r = fmt_new(n, n["req"])
            ref = D[n["template"]] if D[n["template"]]["level_name"] == lvl else by_name[{"Ultimate": "MetalGreymon"}.get(lvl, "Greymon")]
            rr = fmt_orig(ref)
            w(f"| **{n['name']}** | {row(r)} | {ref['name']}: {row(rr).replace(' | ', '; ')} |")
        w("")
        w(f"## New {lvl}s: specialties, techs and stat gains\n")
        w("| Digimon | Specialties | Techs (✓ certain, ~ verify in game) | Finisher | Stat gains on evolving into it |")
        w("|---|---|---|---|---|")
        for n in rows:
            ts = [int(x, 16) for x in n["techs"]]
            g = n.get("gains") or {k: D[n["gains_from"]]["gains"][k] for k in STATS}
            src = "" if "gains" in n else f" (as {D[n['gains_from']]['name']})"
            w(f"| **{n['name']}** | {'/'.join(n['specialties'])} | "
              f"{', '.join(f'{tech(t)} {mark(n, t)}' for t in ts[:-1])} | {tech(ts[-1])} {mark(n, ts[-1])} | "
              f"{', '.join(f'{SHORT[k]} +{g[k]}' for k in STATS)}{src} |")
        w("")

    w("## Changes to original Digimon\n")
    for nm, r in prop["existing"]["requirements"].items():
        w(f"- **{nm}** gets a requirement row: {row(fmt_new({'level': 'Champion'}, r))}. {r.get('_why', '')}")
    for nm, adds in prop["existing"]["add_to"].items():
        w(f"- {nm} ({level_of(nm)}) gains targets: {', '.join(adds)} → {len(to_after[nm])}/6 slots used.")
    w("")

    w("## Reference: all original DW1 partners\n")
    w("Requirements are the targets' rows, as stored in `EVOLUTION_REQS`. HP/MP are shown in real units. "
      "\"-\" means the Digimon has no row and is only reached some other way.\n")
    for lvl in (2, 3, 4, 5):
        w(f"### {['', '', 'In-Training', 'Rookie', 'Champion', 'Ultimate'][lvl]}\n")
        w("| Digimon | Specialties | Stats | Care mistakes | Weight | Bonus (any one) | Evolves to | Techs (finisher last) |")
        w("|---|---|---|---|---|---|---|---|")
        for d in partners:
            if d["level"] != lvl:
                continue
            r = fmt_orig(d)
            req = (f"{r['stats']} | {care_txt(r['care'])} | {weight_txt(r['weight'])} | {' or '.join(r['bonus']) or '-'}"
                   if r else "- | - | - | -")
            tos = ", ".join(D[t]["name"] if t < 66 else str(t) for t in (d["path"] or {"to": []})["to"] if 1 <= t < 66) or "-"
            w(f"| {d['name']} | {'/'.join(s for s in d['specials'] if s)} | {req} | {tos} | "
              f"{', '.join(tech(t) for t in d['moves'])} |")
        w("")

    w("## Implementation notes (for after approval)\n")
    w("- Each tech in a list plays its own animation slot (`0x2E` + list position). DW2 has only 4 skill-cast animations "
      "per Digimon, so several techs reuse the same DW2 body motion. Each tech still gets its own copy timed like the "
      "template's version of that tech, so its effect stays in sync. Measured: 8–12 tech copies fit the 100,352-byte "
      "model limit for every species tried, but big models need lower animation precision. That loss should be applied "
      "only to the tech animations (todo), not to idle and walk.")
    w("- Techs marked ~ (in the effect data, not in the template's own list) have no template timing; they borrow the "
      "nearest same-specialty tech's timing. Verify those in game first.")
    w("- Triceramon and SaberLeomon become Ultimates (level 5) although their animation templates are Champions. Their "
      "care data still comes from the template.")
    w("- The tie-break between equal candidates calls `hasDigimonRaised()` on the target type. Its bounds for types ≥ 180 "
      "must be checked before wiring the paths.")
    w("- The in-game evolution chart screen has fixed boxes for types 1–62, so the new Digimon won't appear on it "
      "(separate task).")
    Path(a[2]).write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {a[2]}; {len(problems)} problem(s)" + ("".join(f"\n  - {p}" for p in problems)))


if __name__ == "__main__":
    main()
