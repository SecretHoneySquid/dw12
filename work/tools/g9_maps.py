# G9 build step for new screens: encodes each registered screen (dw1_map folder) and its script, edits exits of retail screens that lead to them, appends the scripts to a copy of DG.SCN, and packs it all into DW12MAP.BIN (g3_build.py appends it to DW12.BIN) with a manifest for g9_patch_sources.py (with the NPC record overlays it resolves).
#   python g9_maps.py <registry.json | -> <out dir> [--disc PATH] [--text DIR]
# --text DIR: the dialogue rewrite (dw1_text.py: DIR/*.json over work/out/text/boxes.json): every retail script with
# rewritten boxes is rebuilt, DG.SCN is laid out anew (scripts change size) and a rewritten MAPHEAD.SCN joins the
# container; lifts (#lift, #lift-script) read the rewritten scripts.
# Registry (paths relative to the repo root):
#   {"first_script": 222,
#    "screens": [{"screen": 239, "file": "DW12T01", "map": "<dw1_map folder>" or "recipe": "<map_kitbash recipe>",
#                 "script": "<.dws>", "name": "Test Cave" (a new loading name) or "name_id": 16 (an existing one)}],
#    "links": [{"screen": 28 or "screens": [180, 181, ...], "exit": 2, "to": [239, 0],
#               "cells": [[x, z, w, h], ...] (collision cells) or "rect": [x, y, w, h], "rows": 2 (picture pixels:
#               the 2 nearest walkable rows of cells seen in it, per column),
#               "spawn": [x, y, z, rotation] or "spawn_at": [x, y, rotation] (a picture pixel on the ground),
#               "art": "<folder>" (optional: per screen n, <folder>/s<n> holds an edited picture and gate.json's
#               "opened" cells, made beforehand, e.g. by market_gate.py: the screen's .TFS is replaced too),
#               "variants": [{"trigger": 627, "retail": true, "suffix": "O"}] (optional: while the trigger is set,
#               each screen loads its untouched retail files, named <file><suffix> in the file table at the retail
#               file's own sectors: no new data; the manifest's "aliases")}]}
#    "overrides": [{"screen": 218, "script": "<.dws>"}]}   a retail screen whose map head (section 0x100) and events
#               come from a mod script instead of MAPHEAD.SCN (its SET_SCRIPT names the mod script); with
#               "npc_types": {"1": 130} its .MAP is rebuilt with those NPC records' types changed (SET_DIGIMON needs
#               the record's type, so the map head loads the new type), with "npc_copies": [{"from": 1, "set":
#               {"type": 130}}] with more records, each a copy of one of its own with fields changed (appended in
#               order: slots 3, 4, ... after 3 records); two records may share a talk id when the head places only one
#               (scriptIdToEntityId matches placed NPCs only); "screens": [180, ..., 203] instead of "screen": the
#               same .dws for each of them, one script per screen (SCREEN<n>, its own $SCREEN: a map head sets its
#               screen with SET_SCRIPT, which readMapTFS and warps go by); "coll_cells": [{"screens": [168, 173]
#               (first, last; left out: all of the override's), "value": 84, "cells": [[tx, tz, w, h], ...]}] paints
#               collision cells (only walkable ones) with a step-on (51-79: its section runs while the Tamer stands
#               there) or press-X (80-109: its section runs when X is pressed there) value; the .MAP is rebuilt
#               (the value must be new on that screen)
#    "scripts": [{"name": "TRICUST1", "script": "<.dws>", "params": {"RETAIL": 199}}]   more scripts, no map head
#               ($RETAIL etc. filled in from params), reached by JUMP_TO_FILE
#    "npc_overlays": [{"screens": [180, 203] (first, last), "triggers": [783] (any one set; none: always),
#               "also": [781, 782, 783] (a second group: one of these must be set too; left out: no condition),
#               "until": 789 or [789, 788] (off once any is set), "hours": [20, 16] (from, to: 20:00-15:59, wrapping;
#               equal or left out: all day), "from": [112, [180, 203]] (only when the Tamer comes from one of these
#               screens: PREVIOUS_SCREEN, set by changeMap before the map head loads the map; left out: any),
#               "flag": 219 (a pstat set to 1 when the row applied, 0 when not: the map head and the screen's
#               events can test it), "slot": 7, "npc": a map_kitbash.copy_npcs spec}]   NPC records swapped in at
#               map load (g9_patch_sources.py: the end of loadMapDigimon) while the row's conditions hold, no new map
#               files; the screen's map head places the record (SET_DIGIMON needs its type) under the same conditions
#    "replace": [{"id": 214, "script": "<.dws>"}]   a retail script (not a screen's) replaced, keeping its id (the
#               .dws usually '#lift-script's it and '#sub's in a change; no map head needed)
#    "daily_pstats": [208]   pstats the game counts up once a day, as 0x1C-0x1F (g9_patch_sources.py)
#    "battle_party_reset": true   START_BATTLE clears the set party (pstat 0xFA) when the battle is lost or fled: the
#               script that set it never runs on to clear it, and a later wild battle would read the stale party
#    "screen_art": [{"screen": 7, "map": "<dw1_map folder>"}]   (2026-11-25, the Drill Tunnel sign) a retail screen's
#               picture (.TFS tiles) and map images (the TIMs in its .MAP) from an edited dw1_map folder, its setup,
#               objects, NPCs, exits and collision kept from the disc; the folder's art.json "base" must be the sha1 of
#               the retail .MAP + .TFS it was made from. Its .MAP and .TFS go at the container's end (no other file
#               moves) and their file table rows are repointed. Not for a screen another row rebuilds.
# A new screen can also be "copy": 49 (a retail screen's map under the new name) with "exits": {"0": [239, 1]} and
# "npc_types": {"0": 191} changed, or with "npcs": [...] (all its NPC records replaced: map_kitbash.copy_npcs specs,
# e.g. {"from": 2, "slot": 0, "at": [x, y], "rotation": 2048, "stay": false, "set": {"script": 6}}), "coll_values":
# {"51": 128} (collision values replaced) and "entry": {"npcs": true} (screen.json entry fields).
# A new screen's "coll_cells": [{"value": 54, "cells": [[tx, tz, w, h], ...]}] paints walkable cells of its collision
# with a step-on / press-X value (as an override's; its variants take the screen's unless they have their own).
# Screen variants (a new screen's other looks): "variants": [{"trigger": 799, "file": "FCSOUTH4", "recipe": ...} or
# "map": ...] on a screen: when the screen loads, the first variant whose trigger is set gives its map and background
# file instead of the screen's own (g9_patch_sources.py: map.c picks it in loadMap and keeps it for the background
# re-reads after battles and evolutions until the next load). Variants share the screen's MAP_ENTRIES row and
# script: same image counts and NPC flag. A variant's optional "also": a second trigger that must be set too (the row
# matches only with both; 2026-11-14, the library's looks only with Gabumon, 217); rows without it work as before.
# Script ids: first_script on, the new screens', then the overrides', then the "scripts"; in any .dws $ID_<file or
# name> is that script's id (an override's name is SCREEN<n>), and $SCRIPT and $SCREEN its own id and screen,
# and '#lift SCRIPT SECTION PREFIX' copies a retail section (dw1_script_lift.py).
# Its section 0x100 is the screen's map head (g9_patch_sources.py makes runMapHeadScript call it).
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_map as M  # noqa: E402
import dw1_script_asm as A  # noqa: E402
import dw1_script_lift as L  # noqa: E402
import dw1_text as X  # noqa: E402
import map_kitbash as K  # noqa: E402
from dw1_disc import iso_files  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FREE_SCREENS = set(range(239, 247)) | {250, 251, 252}   # MAP_ENTRIES rows with no map file
TABLE_ENTRIES = 0x800 // 4                               # DG.SCN's offset table fills the file's first 2048 bytes
LIMITS = {"tiles": 35, "sprites": 180, "instances": 188, "npcs": 8, "waypoints": 8, "palettes": 3}
HEAD_SECTION = 0x100


def sector_pad(b):
    return b + bytes(-len(b) % 2048)


def check_screen(name, screen, coll):
    s, problems = screen["setup"], []
    if s["width"] * s["height"] > LIMITS["tiles"]:
        problems.append(f"{s['width']} x {s['height']} tiles (the game holds {LIMITS['tiles']})")
    obj = screen.get("objects", {"sprites": [], "instances": []})
    if len(obj["sprites"]) > LIMITS["sprites"] or len(obj["instances"]) > LIMITS["instances"]:
        problems.append(f"{len(obj['sprites'])} sprites / {len(obj['instances'])} instances")
    npcs = screen["entities"]["npcs"]
    if len(npcs) > LIMITS["npcs"] or any(len(n["waypoints"]) > LIMITS["waypoints"] for n in npcs):
        problems.append("more than 8 NPCs or 8 waypoints")
    if not 1 <= len(screen["tfs"]["palettes"]) <= LIMITS["palettes"]:
        problems.append(f"{len(screen['tfs']['palettes'])} palettes")
    if len(coll) != M.GRID * M.GRID:
        problems.append("collision is not 100 x 100")
    if problems:
        sys.exit(f"{name}: " + "; ".join(problems))


def entry_row(screen, file_name, name_id):
    e = screen["entry"]
    n8 = screen["images8"]
    flags = e["music"] | (0x40 if e["indoor"] else 0) | (0x80 if e["npcs"] else 0) | e.get("flags_other", 0)
    return {"file": file_name, "images8": n8, "images4": len(screen["images"]) - n8, "flags": flags,
            "doors": e["doors"], "toilet": e["toilet"], "loading_name": name_id}


def paint_cells(coll, entries, name):
    """A new screen's (or variant's) \"coll_cells\": [{\"value\": 54, \"cells\": [[tx, tz, w, h], ...]}]: walkable cells
    painted with a step-on (51-79) or press-X (80-109) value new on that screen (a wall stays a wall)."""
    for cc in entries:
        v = cc["value"]
        if not 51 <= v < 110:
            sys.exit(f"{name}: coll_cells value {v} is not a step-on (51-79) or press-X (80-109) one")
        if any(c == v for c in coll):
            sys.exit(f"{name} already has cells of value {v}")
        grid, painted = bytearray(coll), 0
        for x, z, w, h in cc["cells"]:
            for i in (tz * M.GRID + tx for tz in range(z, z + h) for tx in range(x, x + w)):
                if grid[i] == 0:
                    grid[i] = v
                    painted += 1
        if not painted:
            sys.exit(f"{name}: none of the coll_cells for value {v} is walkable")
        coll = bytes(grid)
        print(f"{name}: {painted} cells of value {v}")
    return coll


def link_cells(screen, coll, link, k):
    """The collision cells a link turns into exit k: its cell rectangles, or the `rows` nearest walkable rows (per
    column) of the cells seen in its picture rectangle."""
    if "cells" in link:
        return [tz * M.GRID + tx for x, z, w, h in link["cells"] for tz in range(z, z + h) for tx in range(x, x + w)]
    seen = [i for i in K.cells_in(screen["setup"], link["rect"]) if coll[i] in (0, 110 + k)]
    cols = {}
    for i in seen:
        cols.setdefault(i % M.GRID, []).append(i // M.GRID)
    rows = link.get("rows", 2)   # nearest = largest tz (z falls towards the camera)
    return [tz * M.GRID + tx for tx, tzs in cols.items() for tz in sorted(tzs)[-rows:]]


def apply_art(screen, bg, coll, art, n):
    """A link's edited picture for retail screen n (art/s<n>: a dw1_map folder and gate.json): its picture, the
    cells it opened made walkable, and its map images when gate.json says "images" (overlay pieces edited to match).
    Refuses art made from another picture."""
    d = ROOT / art / f"s{n}"
    if not (d / "gate.json").exists():
        sys.exit(f"link art for screen {n} is missing ({d}): make it first (work/tools/market_gate.py)")
    info = json.loads((d / "gate.json").read_text(encoding="utf-8"))
    if info["base"] != K.look_base_hash(screen, bg):
        sys.exit(f"link art {d} was made from another picture of screen {n}: remake it")
    _, aimages, abg, _ = M.read_dir(d)
    if abg[:2] != bg[:2]:
        sys.exit(f"link art {d}: picture size differs")
    coll = bytearray(coll)
    for i in info["opened"]:
        if coll[i] == 0x80:
            coll[i] = 0
    return abg, bytes(coll), (aimages if info.get("images") else None)


def apply_link(screen, coll, link, n):
    """Retail screen n with exit link['exit'] leading to link['to'] over the link's cells (walkable ones only)."""
    k = link["exit"]
    if not 0 <= k < 10:
        sys.exit(f"link from {n}: exit {k} (0..9)")
    ex = screen["entities"]["exits"][k]
    used = any(v == 110 + k for v in coll)
    if used and (ex["target_screen"], ex["target_exit"]) != tuple(link["to"]):
        print(f"note: screen {n} exit {k} led to {ex['target_screen']}:{ex['target_exit']}; now {link['to']}")
    ex["target_screen"], ex["target_exit"] = link["to"]
    if "spawn" in link:   # where you arrive on this screen when another screen's exit targets exit k
        ex["spawn_x"], ex["spawn_y"], ex["spawn_z"], ex["rotation"] = link["spawn"]
    if "spawn_at" in link:
        px, py, rot = link["spawn_at"]
        gx, gz = M.ground_point(screen["setup"])(px, py)
        ex["spawn_x"], ex["spawn_y"], ex["spawn_z"], ex["rotation"] = round(gx), 0, round(gz), rot
    coll, painted = bytearray(coll), 0
    for i in link_cells(screen, coll, link, k):   # only walkable cells become the exit (a wall stays a wall)
        if coll[i] in (0, 110 + k):
            coll[i] = 110 + k
            painted += 1
    if not painted:
        sys.exit(f"link from {n}: none of its cells is walkable")
    return screen, bytes(coll), painted


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit("usage: g9_maps.py <registry.json> <out dir> [--disc PATH]")
    reg = json.loads(Path(a[0]).read_text(encoding="utf-8")) if a[0] != "-" else {}
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    disc = a[a.index("--disc") + 1] if "--disc" in a else str(M.DISC)
    files = iso_files(disc, by_path=True)
    entries = M.map_entries()
    retail_names = {e["name"] for e in entries if e["name"]}

    built, screens, scripts, names, retail = {}, [], [], [], None
    rewritten = {}
    if "--text" in a:   # the dialogue rewrite: retail scripts with their boxes rewritten
        boxes = json.loads((ROOT / "work/out/text/boxes.json").read_text(encoding="utf-8"))
        fixed = {}
        for f in sorted(Path(a[a.index("--text") + 1]).glob("*.json")):
            fixed.update(json.loads(f.read_text(encoding="utf-8")))
        problems = [f"{bid}: {p}" for bid, new in fixed.items() for p in X.check_one(
            next(b for b in boxes if b["id"] == bid), new)] if fixed else []
        if problems:
            sys.exit("text: " + "; ".join(problems[:5]) + f" ({len(problems)} problems; run dw1_text.py check)")
        retail = L.retail_scripts(disc)
        by_script = {}
        for b in boxes:
            by_script.setdefault(b["script"], []).append(b)
        for k in sorted({int(i.split(":")[0]) for i in fixed}):
            rewritten[k] = X.apply_script(retail[k], by_script[k], fixed)
            limit = X.MAPHEAD_MAX if k == 0 else X.SCRIPT_MAX
            if len(rewritten[k]) > limit:
                sys.exit(f"text: script {k} is {len(rewritten[k])} bytes, more than {limit}")
            retail[k] = rewritten[k]
        print(f"text: {len(fixed)} boxes rewritten in {len(rewritten)} scripts")

    first = reg.get("first_script", 222)

    def override_screens(o):
        return o.get("screens", [o.get("screen")])
    ids = {}   # every mod script's id by name, known before any is built: $ID_<name> in any .dws
    for name in ([sc["file"] for sc in reg.get("screens", [])]
                 + [f"SCREEN{n}" for o in reg.get("overrides", []) for n in override_screens(o)]
                 + [x["name"] for x in reg.get("scripts", [])]):
        if name in ids:
            sys.exit(f"script name {name} twice")
        ids[name] = first + len(ids)

    def script_of(path, sid, n, params=None, head=True):
        nonlocal retail
        src = (ROOT / path).read_text(encoding="utf-8")
        for m in sorted(set(re.findall(r"\$ID_(\w+)", src)), key=len, reverse=True):
            if m not in ids:
                sys.exit(f"{path}: $ID_{m}: no such mod script ({', '.join(ids)})")
            src = src.replace(f"$ID_{m}", str(ids[m]))
        for k, v in (params or {}).items():
            src = src.replace(f"${k}", str(v))
        src = src.replace("$SCRIPT", str(sid)).replace("$SCREEN", str(n))
        if retail is None and "#lift" in src:
            retail = L.retail_scripts(disc)
        data, _ = A.assemble(A.preprocess(src, lambda s_, sec, pre: L.lift_section(retail[s_], sec, pre),
                                          lambda s_, pre: L.lift(retail[s_], pre, relocatable=True)[0]),
                             Path(path).name)
        if head and not A.find_section(data, HEAD_SECTION):
            sys.exit(f"{path}: no section 0x100 (the screen's map head)")
        return data

    new_names = set()

    def new_name(fname):
        if fname in retail_names or fname in new_names or len(fname) > 9 or not fname.isalnum() or fname != fname.upper():
            sys.exit(f"{fname}: a new file name must be new, upper case, letters and digits, at most 9 characters")
        new_names.add(fname)

    def screen_files(sc, fname):
        """A registered screen's (or variant's) map: a recipe, a retail copy or a dw1_map folder."""
        if "recipe" in sc:   # built from retail pieces (map_kitbash.py); the folder is kept for viewing
            screen, images, bg, coll = K.build(json.loads((ROOT / sc["recipe"]).read_text(encoding="utf-8")), disc)
            M.write_dir(out / fname, screen, images, bg, coll)
        elif "copy" in sc:   # a retail screen under a new name: its exits, NPCs, collision values, entry changed
            e = entries[sc["copy"]]
            stem = f"MAP/MAP{sc['copy'] // 15 + 1}/{e['name']}"
            screen, images, bg, coll = M.decode_map(M.read_file(disc, files, stem + ".MAP"),
                                                    M.read_file(disc, files, stem + ".TFS"))
            screen = {"entry": M.entry_json(e), **screen}
            screen["entry"].update(sc.get("entry", {}))
            for k, to in sc.get("exits", {}).items():
                screen["entities"]["exits"][int(k)].update(target_screen=to[0], target_exit=to[1])
            if "npcs" in sc:
                npcs = K.copy_npcs(sc["npcs"], screen["setup"], disc, files, kit_cache)
                screen["entities"].update(npcs=npcs, npc_count=len(npcs))
            for k, t in sc.get("npc_types", {}).items():
                screen["entities"]["npcs"][int(k)]["type"] = t
            if sc.get("coll_values"):
                swap = {int(k): v for k, v in sc["coll_values"].items()}
                coll = bytes(swap.get(v, v) for v in coll)
            M.write_dir(out / fname, screen, images, bg, coll)
        else:
            screen, images, bg, coll = M.read_dir(ROOT / sc["map"])
            if "npcs" in sc:   # NPC records copied from retail screens, as for a copy (positions: "pos" world x, z)
                npcs = K.copy_npcs(sc["npcs"], screen["setup"], disc, files, kit_cache)
                screen["entities"].update(npcs=npcs, npc_count=len(npcs))
        check_screen(fname, screen, coll)
        return screen, images, bg, coll

    kit_cache, variants, aliases = {}, [], {}
    for i, sc in enumerate(reg.get("screens", [])):
        n, fname = sc["screen"], sc["file"]
        if n not in FREE_SCREENS:
            sys.exit(f"screen {n} is not a free MAP_ENTRIES row ({sorted(FREE_SCREENS)})")
        new_name(fname)
        screen, images, bg, coll = screen_files(sc, fname)
        coll = paint_cells(coll, sc.get("coll_cells", []), fname)
        mp, tfs = M.encode_map(screen, images, bg, coll)
        built[f"{fname}.MAP"], built[f"{fname}.TFS"] = mp, tfs
        for v in sc.get("variants", []):   # other looks of this screen, picked by trigger at load (map.c)
            new_name(v["file"])
            vs, vi, vb, vc = screen_files(v, v["file"])
            vc = paint_cells(vc, v.get("coll_cells", sc.get("coll_cells", [])), v["file"])   # the screen's, unless its own
            if (entry_row(vs, "", 0) | {"loading_name": 0}) != (entry_row(screen, "", 0) | {"loading_name": 0}):
                sys.exit(f"variant {v['file']} of screen {n}: its MAP_ENTRIES row (image counts, flags) differs")
            built[f"{v['file']}.MAP"], built[f"{v['file']}.TFS"] = M.encode_map(vs, vi, vb, vc)
            variants.append({"screen": n, "trigger": v["trigger"], "file": v["file"]}
                            | ({"also": v["also"]} if v.get("also") else {}))
            print(f"screen {n} variant {v['file']}: trigger {v['trigger']}"
                  + (f" and {v['also']}" if v.get("also") else ""))
        sid = ids[fname]
        data = script_of(sc["script"], sid, n)
        scripts.append(data)
        if "name" in sc:
            name_id = 70 + len(names)       # new loading names follow the 70 retail ones (MAP_NAME_PTR)
            names.append(sc["name"])
        else:
            name_id = sc.get("name_id", screen["entry"]["loading_name"])
        screens.append({"screen": n, "script": sid, **entry_row(screen, fname, name_id)})
        print(f"screen {n}: {fname} ({len(mp)} + {len(tfs)} B), script {sid} ({len(data)} B), name {name_id}")

    redirects = {sc["screen"]: sc["script"] for sc in screens}
    for o in reg.get("overrides", []):   # retail screens taken over by a mod script (head and events)
        for n in override_screens(o):
            sid = ids[f"SCREEN{n}"]
            if not entries[n]["name"]:
                sys.exit(f"override: screen {n} has no map file")
            data = script_of(o["script"], sid, n)
            if len(data) > X.SCRIPT_MAX:
                sys.exit(f"override: screen {n}: {len(data)} bytes, more than {X.SCRIPT_MAX}")
            scripts.append(data)
            redirects[n] = sid
            print(f"override: screen {n} ({entries[n]['name']}) -> script {sid} ({len(data)} B)")
    for x in reg.get("scripts", []):   # scripts with no map head, reached by JUMP_TO_FILE from the others
        sid = ids[x["name"]]
        data = script_of(x["script"], sid, -1, x.get("params"), head=False)
        if len(data) > X.SCRIPT_MAX:
            sys.exit(f"script {x['name']}: {len(data)} bytes, more than {X.SCRIPT_MAX}")
        scripts.append(data)
        print(f"script {x['name']} -> {sid} ({len(data)} B)")
    if [first + k for k in range(len(scripts))] != sorted(ids.values()):
        sys.exit("script ids out of step")

    repoint = []
    for o, n in [(o, n) for o in reg.get("overrides", []) for n in override_screens(o)]:   # retail screens whose
        cells_here = [cc for cc in o.get("coll_cells", [])                                  # NPC records or
                      if cc.get("screens", [n, n])[0] <= n <= cc.get("screens", [n, n])[1]]   # collision cells change
        if not (o.get("npc_types") or o.get("npc_copies") or cells_here):
            continue
        e = entries[n]
        stem = f"MAP/MAP{n // 15 + 1}/{e['name']}"
        screen, images, bg, coll = M.decode_map(M.read_file(disc, files, stem + ".MAP"),
                                                M.read_file(disc, files, stem + ".TFS"))
        for k, t in o.get("npc_types", {}).items():
            was = screen["entities"]["npcs"][int(k)]["type"]
            screen["entities"]["npcs"][int(k)]["type"] = t
            print(f"override: screen {n} ({e['name']}) NPC record {k}: type {was} -> {t}")
        npcs = screen["entities"]["npcs"]
        for c in o.get("npc_copies", []):
            rec = json.loads(json.dumps(npcs[c["from"]]))
            rec.update(c.get("set", {}))
            npcs.append(rec)
            print(f"override: screen {n} ({e['name']}) NPC record {len(npcs) - 1}: a copy of {c['from']} with "
                  + ", ".join(f"{k} {v}" for k, v in c.get("set", {}).items()))
        if len(npcs) > LIMITS["npcs"]:
            sys.exit(f"override: screen {n}: {len(npcs)} NPC records, more than {LIMITS['npcs']}")
        for cc in cells_here:   # step-on (51-79) / press-X (80-109) cells: only walkable ones (a wall stays a wall)
            v = cc["value"]
            if not 51 <= v < 110:
                sys.exit(f"override: screen {n}: coll_cells value {v} is not a step-on (51-79) or press-X (80-109) one")
            if any(c == v for c in coll):
                sys.exit(f"override: screen {n} already has cells of value {v}")
            grid, painted = bytearray(coll), 0
            for x, z, w, h in cc["cells"]:
                for i in (tz * M.GRID + tx for tz in range(z, z + h) for tx in range(x, x + w)):
                    if grid[i] == 0:
                        grid[i] = v
                        painted += 1
            if not painted:
                sys.exit(f"override: screen {n}: none of the coll_cells for value {v} is walkable")
            coll = bytes(grid)
            print(f"override: screen {n} ({e['name']}): {painted} cells of value {v}")
        screen["entities"]["npc_count"] = len(npcs)
        built[f"{e['name']}.MAP"], _ = M.encode_map(screen, images, bg, coll)
        repoint.append(f"{e['name']}.MAP")
    for link in reg.get("links", []):   # retail screens whose exits lead to new ones: rebuilt under their own name
        for n in link.get("screens", [link.get("screen")]):
            e = entries[n]
            stem = f"MAP/MAP{n // 15 + 1}/{e['name']}"
            key = f"{e['name']}.MAP"
            src_map = built[key] if key in built else M.read_file(disc, files, stem + ".MAP")
            screen, images, bg, coll = M.decode_map(src_map, M.read_file(disc, files, stem + ".TFS"))
            if "art" in link:
                bg, coll, aimages = apply_art(screen, bg, coll, link["art"], n)
                images = aimages or images
            screen, coll, painted = apply_link(screen, coll, link, n)
            built[key], tfs = M.encode_map(screen, images, bg, coll)
            keys = [key] + ([f"{e['name']}.TFS"] if "art" in link else [])
            if "art" in link:
                built[keys[1]] = tfs
            for k in keys:
                if k not in repoint:
                    repoint.append(k)
            print(f"link: screen {n} ({e['name']}) exit {link['exit']} -> {link['to']} over {painted} cells"
                  + (f", picture from {link['art']}" if "art" in link else ""))
            for v in link.get("variants", []):   # the retail look while a trigger is set (map.c picks it)
                if not v.get("retail"):
                    sys.exit(f"link from {n}: its variants are retail ones (\"retail\": true)")
                vname = e["name"] + v["suffix"]
                new_name(vname)
                for ext in ("MAP", "TFS"):
                    aliases[f"{vname}.{ext}"] = f"{e['name']}.{ext}"
                variants.append({"screen": n, "trigger": v["trigger"], "file": vname})
                print(f"link: screen {n} variant {vname} (retail {e['name']}): trigger {v['trigger']}")

    overlays = []   # NPC records swapped in at map load by trigger and hour (g9_patch_sources.py, loadMapDigimon)
    for k, ov in enumerate(reg.get("npc_overlays", [])):
        lo, hi = ov["screens"]
        e = entries[lo]
        if not lo <= hi or any(not entries[n]["name"] or not entries[n]["flags"] & 0x80 for n in range(lo, hi + 1)):
            sys.exit(f"npc_overlays[{k}]: screens {lo}-{hi} must all have map files with NPCs")
        if not 0 <= ov["slot"] < LIMITS["npcs"] or len(ov.get("triggers", [])) > 4 or len(ov.get("also", [])) > 4:
            sys.exit(f"npc_overlays[{k}]: slot 0..7 and at most 4 triggers (and 4 'also' triggers)")
        hours = ov.get("hours", [0, 0])
        if not all(0 <= h < 24 for h in hours):
            sys.exit(f"npc_overlays[{k}]: hours 0..23")
        until = ov.get("until", [])
        until = until if isinstance(until, list) else [until]
        came = [x if isinstance(x, list) else [x, x] for x in ov.get("from", [])]
        flag = ov.get("flag", -1)
        if len(until) > 2 or len(came) > 4 or not all(0 <= a <= b < 255 for a, b in came) or not -1 <= flag < 256:
            sys.exit(f"npc_overlays[{k}]: at most 2 'until' triggers, 4 'from' screen ranges (0..254), flag a pstat")
        stem = f"MAP/MAP{lo // 15 + 1}/{e['name']}"
        setup = M.decode_map(M.read_file(disc, files, stem + ".MAP"), M.read_file(disc, files, stem + ".TFS"))[0]["setup"]
        rec = K.copy_npcs([ov["npc"]], setup, disc, files, kit_cache)[0]
        words = M.build_entities({"exits": [{f: 0 for f in M.EXIT_FIELDS}] * 10, "npcs": [rec]})[122:]
        overlays.append({"first": lo, "last": hi, "slot": ov["slot"], "triggers": ov.get("triggers", []),
                         "also": ov.get("also", []),
                         "until": until, "hours": hours, "from": came, "flag": flag,
                         "record": list(struct.unpack(f"<{len(words) // 2}h", words))})
        print(f"npc overlay: screens {lo}-{hi} slot {ov['slot']} type {rec['type']} talk {rec['script']} "
              f"(triggers {ov.get('triggers', [])}" + (f" and one of {ov['also']}" if ov.get("also") else "")
              + f", until {until}, hours {hours[0]}-{hours[1]}"
              + (f", from {came}" if came else "") + (f", flag pstat {flag:#04x}" if flag >= 0 else "") + ")")

    for rp in reg.get("replace", []):   # a retail script swapped for a mod script (no map head; it keeps its id, so
        sid = rp["id"]                  # every JUMP_TO_FILE to it lands in the new one): the arena's prizes, G12
        rewritten[sid] = script_of(rp["script"], sid, -1, head=False)
        if len(rewritten[sid]) > X.SCRIPT_MAX:
            sys.exit(f"{rp['script']}: {len(rewritten[sid])} bytes, more than {X.SCRIPT_MAX}")
        print(f"script {sid} replaced by {rp['script']} ({len(rewritten[sid])} bytes)")

    if scripts or rewritten:   # DG.SCN laid out anew: retail scripts (rewritten ones too), then the new ones
        old = M.read_file(disc, files, "SCN/DG.SCN")
        table = list(struct.unpack_from(f"<{TABLE_ENTRIES}I", old, 0))
        if table[first] != len(old) or any(table[k + 1] < table[k] for k in range(first)):
            sys.exit(f"DG.SCN: script {first} is not the first free one")
        if first + len(scripts) + 1 > TABLE_ENTRIES:
            sys.exit("DG.SCN: the offset table is full")
        dg = bytearray(old[:table[0]])   # the table's sectors (unused entries after the last keep their bytes)
        bodies = [rewritten.get(k) if k else None for k in range(first)]
        bodies = [b if b is not None else old[table[k]:table[k + 1]] for k, b in enumerate(bodies)] + scripts
        for k, data in enumerate(bodies):
            table[k] = len(dg)
            dg += sector_pad(data)
        table[len(bodies)] = len(dg)
        struct.pack_into(f"<{len(bodies) + 1}I", dg, 0, *table[:len(bodies) + 1])
        built["DG.SCN"] = bytes(dg)
        repoint.append("DG.SCN")
    if 0 in rewritten:   # the map heads (read whole by readFile through the file table)
        built["MAPHEAD.SCN"] = rewritten[0]
        repoint.append("MAPHEAD.SCN")
    for sa in reg.get("screen_art", []):   # retail screens' pictures redrawn (after all else: no other file moves)
        n = sa["screen"]
        e = entries[n]
        stem = f"MAP/MAP{n // 15 + 1}/{e['name']}"
        keys = [f"{e['name']}.MAP", f"{e['name']}.TFS"]
        if any(k in built for k in keys) or any(v["screen"] == n for v in variants):
            sys.exit(f"screen_art: screen {n} ({e['name']}) is rebuilt or has variants by another registry row")
        rmp, rtfs = M.read_file(disc, files, stem + ".MAP"), M.read_file(disc, files, stem + ".TFS")
        d = ROOT / sa["map"]
        info = json.loads((d / "art.json").read_text(encoding="utf-8"))
        if info.get("base") != hashlib.sha1(rmp + rtfs).hexdigest():
            sys.exit(f"screen_art {d} was made from other files than the retail {e['name']}: remake it")
        screen, images, bg, coll = M.decode_map(rmp, rtfs)
        _, aimages, abg, _ = M.read_dir(d)
        if abg[:2] != bg[:2] or {k: len(v) for k, v in aimages.items()} != {k: len(v) for k, v in images.items()}:
            sys.exit(f"screen_art {d}: its picture or map images differ in size from the retail {e['name']}'s")
        built[keys[0]], built[keys[1]] = M.encode_map(screen, aimages, abg, coll)
        repoint += keys
        print(f"screen art: screen {n} ({e['name']}) picture and map images from {sa['map']}")

    box, where = bytearray(), {}
    for key, data in built.items():
        where[key] = [len(box) // 2048, len(data)]
        box += sector_pad(data)
    (out / "DW12MAP.BIN").write_bytes(box)
    manifest = {"container": "DW12MAP.BIN", "files": where, "repoint": repoint,
                "add": [k for k in built if k not in repoint], "screens": screens, "names": names,
                "redirects": {str(k): v for k, v in sorted(redirects.items())},
                "daily_pstats": reg.get("daily_pstats", []), "variants": variants, "aliases": aliases,
                "battle_party_reset": bool(reg.get("battle_party_reset")), "npc_overlays": overlays}
    (out / "g9_manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"DW12MAP.BIN: {len(box)} B, {len(built)} files ({len(screens)} new screens, {len(repoint)} replaced files)")


if __name__ == "__main__":
    main()
