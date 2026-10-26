# DW1 screen files (.MAP + .TFS) <-> an editable folder (screen.json, background.png, collision.png, images/*.tim); decode, encode, and a byte-exact round trip over every map on a disc (stdlib only).
#   python dw1_map.py decode <screen id | MAP/MAPn/NAME> <out dir> [--disc PATH]
#   python dw1_map.py encode <dir> <out.MAP> <out.TFS>
#   python dw1_map.py check [--disc PATH] [-j 4]
# Layouts after the decomp: loadMap / loadMapSetup / setupMap (map.c), loadMapObjects (overworld.c), loadMapEntities
# (tamer.c), loadMapDigimon (overworld.c), loadMapCollisionData (map_collision.c). The output is game art when it comes
# from the disc: keep it in work/out (ignored by git).
import json
import math
import re
import struct
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import png8  # noqa: E402
from dw1_disc import iso_files, read_sector  # noqa: E402
from tim import Tim  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DISC = ROOT / "Digimon World (USA).bin"
TILE = 128
GRID = 100   # collision: 100 x 100 cells of 100 units, (0, 0) at the centre (getTileTrigger)

SETUP_WORDS = ["vpx", "vpy", "vpz", "vrx", "vry", "vrz"]   # GsRVIEW2, stored halved (the game doubles them)
LIGHT_WORDS = ["vx", "vy", "vz", "r", "g", "b"]
SPRITE_FIELDS = ["tex_x", "tex_y", "width", "height", "some_x", "some_y", "some_z", "clut", "transparency"]
NPC_HEAD = ["type", "follow_mode", "x", "y", "z", "rot_x", "rot_y", "rot_z", "tracking_range", "unk2", "script",
            "hp", "mp", "current_hp", "current_mp", "offense", "defense", "speed", "brain", "bits", "charge_mode",
            "unk1", "move0", "move1", "move2", "move3", "prio0", "prio1", "prio2", "prio3", "flee_x", "flee_y",
            "flee_z"]
EXIT_FIELDS = ["spawn_x", "spawn_y", "spawn_z", "rotation", "target_screen", "target_exit"]   # MapWarps, 10 each


def map_entries():
    """[{screen, name, images8, images4, flags, doors, toilet, loading_name}] from MAP_ENTRIES in the decomp's map.c."""
    src = (ROOT / "work/dw1/src/main/map.c").read_text(encoding="utf-8")
    body = src[src.index("MapEntry MAP_ENTRIES"):]
    out = []
    for i, m in enumerate(re.finditer(r'\{\s*"(\w*)",((?:\s*0x[0-9a-fA-F]+,?){6})\s*\}', body)):
        v = [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", m.group(2))]
        out.append({"screen": i, "name": m.group(1), "images8": v[0], "images4": v[1], "flags": v[2], "doors": v[3],
                    "toilet": v[4], "loading_name": v[5]})
    return out


def entry_json(e):
    """A MAP_ENTRIES row as screen.json keeps it (flags split: music 0x1f, no day/night 0x40, NPC data 0x80)."""
    return {"name": e["name"], "music": e["flags"] & 0x1F, "indoor": bool(e["flags"] & 0x40),
            "npcs": bool(e["flags"] & 0x80), "flags_other": e["flags"] & 0x20, "doors": e["doors"],
            "toilet": e["toilet"], "loading_name": e["loading_name"]}


# ---------- camera: world <-> background pixels (GsSetRefView2 + projection; see map_view.py) ----------

def ground_point(setup):
    """A function background pixel (x, y) -> the world (x, z) on the ground (y = 0) seen there, or None."""
    v = [setup["view"][k] * 2 for k in SETUP_WORDS]
    vp, vr = v[0:3], v[3:6]
    d = [vr[i] - vp[i] for i in range(3)]
    ln = math.sqrt(sum(c * c for c in d))
    horiz = math.hypot(d[0], d[2])
    sx, cx = -(vp[1] - vr[1]) / ln, horiz / ln
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    sy, cy = (d[0] / horiz, d[2] / horiz) if horiz else (0, 1)
    ry = [[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]]
    r = [[sum(rx[i][k] * ry[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    h = setup["projection"]
    w2, h2 = setup["width"] * TILE / 2, setup["height"] * TILE / 2

    def unproject(px, py):
        dv = ((px - w2) / h, (py - h2) / h, 1.0)
        dw = [sum(r[i][j] * dv[i] for i in range(3)) for j in range(3)]   # R transposed: view -> world
        if abs(dw[1]) < 1e-9:
            return None
        s = -vp[1] / dw[1]
        return (vp[0] + s * dw[0], vp[2] + s * dw[2]) if s > 0 else None
    return unproject


def cell_at(x, z):
    """The collision cell (tx, tz) holding world (x, z) (getTileTrigger), or None off the grid."""
    tx, tz = math.floor(x / 100) + 50, 49 - math.floor(z / 100)
    return (tx, tz) if 0 <= tx < GRID and 0 <= tz < GRID else None


def camera_matrix(setup):
    """(rotation r, translation t, projection h, picture centre w2, h2): view = r . world + t, then pixel =
    (w2 + h * x / z, h2 + h * y / z)."""
    v = [setup["view"][k] * 2 for k in SETUP_WORDS]   # loadMapSetup doubles the stored values
    vp, vr = v[0:3], v[3:6]
    d = [vr[i] - vp[i] for i in range(3)]
    ln = math.sqrt(sum(c * c for c in d))
    horiz = math.hypot(d[0], d[2])
    sx, cx = -(vp[1] - vr[1]) / ln, horiz / ln          # GsSetRefView2: rotate about x, then about y
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    sy, cy = (d[0] / horiz, d[2] / horiz) if horiz else (0, 1)
    ry = [[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]]
    r = [[sum(rx[i][k] * ry[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    t = [-sum(r[i][j] * vp[j] for j in range(3)) for i in range(3)]
    return r, t, setup["projection"], setup["width"] * TILE / 2, setup["height"] * TILE / 2


def camera(setup):
    """A function world (x, y, z) -> background pixel (x, y), or None behind the camera."""
    r, t, h, w2, h2 = camera_matrix(setup)

    def project(p):
        q = [sum(r[i][j] * p[j] for j in range(3)) + t[i] for i in range(3)]
        if q[2] <= 1:
            return None
        return w2 + h * q[0] / q[2], h2 + h * q[1] / q[2]
    return project


def cell_corners(tx, tz):
    x0, z1 = (tx - 50) * 100, (50 - tz) * 100
    return [(x0, 0, z1), (x0 + 100, 0, z1), (x0 + 100, 0, z1 - 100), (x0, 0, z1 - 100)]


def cell_centre(tx, tz):
    return ((tx - 50) * 100 + 50, 0, (50 - tz) * 100 - 50)


def read_file(disc, files, path):
    lba, size, _ = files[path]
    with open(disc, "rb") as f:
        return b"".join(read_sector(f, lba + k) for k in range((size + 2047) // 2048))[:size]


def ps1_rgb(c):
    r, g, b = c & 31, (c >> 5) & 31, (c >> 10) & 31
    return (r << 3 | r >> 2, g << 3 | g >> 2, b << 3 | b >> 2)


# ---------- .MAP sections: parse(data, off) -> (value, end), build(value) -> bytes ----------

def parse_setup(d, off):
    w = list(struct.unpack_from("<36i", d, off))
    view = dict(zip(SETUP_WORDS, w[0:6]))
    lights = [dict(zip(LIGHT_WORDS, w[6 + 6 * i:12 + 6 * i])) for i in range(3)]
    width, height = struct.unpack_from("<ii", d, off + 36 * 4)
    tiles = list(struct.unpack_from(f"<{width * height}i", d, off + 38 * 4))
    # loadMapSetup also returns the word after the grid (the next section's first word); loadMap ignores it
    return {"view": view, "lights": lights, "ambient": w[24:27], "projection": w[27], "regions_a": w[28:32],
            "regions_b": w[32:36], "width": width, "height": height, "tiles": tiles}, off + (38 + width * height) * 4


def build_setup(s):
    w = [s["view"][k] for k in SETUP_WORDS] + [v for li in s["lights"] for v in (li[k] for k in LIGHT_WORDS)]
    w += list(s["ambient"]) + [s["projection"]] + list(s["regions_a"]) + list(s["regions_b"])
    w += [s["width"], s["height"]] + list(s["tiles"])
    return struct.pack(f"<{len(w)}i", *w)


def parse_objects(d, off):
    p = off
    n = struct.unpack_from("<h", d, p)[0]
    p += 2
    sprites = []
    for _ in range(n):
        sprites.append(dict(zip(SPRITE_FIELDS, struct.unpack_from("<9h", d, p))))
        p += 18
    m = struct.unpack_from("<h", d, p)[0]
    p += 2
    inst = []
    for _ in range(m):
        v = struct.unpack_from("<19h", d, p)
        p += 38
        inst.append({"frames": list(v[0:8]), "times": list(v[8:16]), "x": v[16], "y": v[17], "flag": v[18]})
    return {"sprites": sprites, "instances": inst}, p


def build_objects(o):
    out = struct.pack("<h", len(o["sprites"])) + b"".join(struct.pack("<9h", *(s[k] for k in SPRITE_FIELDS))
                                                          for s in o["sprites"])
    out += struct.pack("<h", len(o["instances"]))
    for i in o["instances"]:
        out += struct.pack("<19h", *i["frames"], *i["times"], i["x"], i["y"], i["flag"])
    return out


def parse_entities(d, off, limit):
    v = struct.unpack_from("<60h", d, off)
    exits = [{k: v[j * 10 + i] for j, k in enumerate(EXIT_FIELDS)} for i in range(10)]
    p = off + 120
    n = struct.unpack_from("<h", d, p)[0]
    p += 2
    npcs = []
    for _ in range(n):   # loadMapDigimon reads these only when the screen's flags have 0x80; the files carry them
        if p + 2 * (len(NPC_HEAD) + 9) > limit:
            break
        head = struct.unpack_from(f"<{len(NPC_HEAD)}h", d, p)
        p += 2 * len(NPC_HEAD)
        count = struct.unpack_from("<h", d, p)[0]
        ai = list(struct.unpack_from("<8h", d, p + 2))
        p += 18
        way = struct.unpack_from(f"<{3 * count}h", d, p)
        p += 6 * count
        npc = dict(zip(NPC_HEAD, head))
        npc["ai_sections"], npc["waypoints"] = ai, [list(way[i:i + 3]) for i in range(0, len(way), 3)]
        npcs.append(npc)
    return {"exits": exits, "npc_count": n, "npcs": npcs}, p


def build_entities(e):
    out = struct.pack("<60h", *(x[k] for k in EXIT_FIELDS for x in e["exits"]))
    out += struct.pack("<h", e.get("npc_count", len(e["npcs"])))
    for n in e["npcs"]:
        out += struct.pack(f"<{len(NPC_HEAD)}h", *(n[k] for k in NPC_HEAD))
        out += struct.pack("<9h", len(n["waypoints"]), *n["ai_sections"])
        out += b"".join(struct.pack("<3h", *w) for w in n["waypoints"])
    return out


# ---------- whole files ----------

def decode_map(mp, tfs):
    """(screen dict, {image file name: TIM bytes}, background (w, h, indices) or None, collision bytes)."""
    first = struct.unpack_from("<I", mp, 0)[0]
    k = first // 4                       # header words: setup, images..., objects (with images), entities, collision
    offs = list(struct.unpack_from(f"<{k}I", mp, 0))
    if min(offs) != first or first % 4:
        raise ValueError("header does not end where the first section starts")
    n_img = k - 4 if k > 3 else 0
    names = ["setup"] + [f"image{i}" for i in range(n_img)] + (["objects"] if n_img else []) + ["entities", "collision"]
    if len(names) != k:
        raise ValueError(f"{k} header words")
    order = sorted(range(k), key=lambda i: offs[i])
    nxt = {i: (offs[order[j + 1]] if j + 1 < k else len(mp)) for j, i in enumerate(order)}
    screen, images, tails = {"layout": [names[i] for i in order]}, {}, {}
    images8 = 0
    for i, name in enumerate(names):
        o, limit = offs[i], nxt[i]
        if name == "setup":
            screen["setup"], end = parse_setup(mp, o)
        elif name.startswith("image"):
            t, end = Tim.parse(mp, o)
            fname = f"{'8bpp' if t.pmode == 1 else '4bpp'}_{i - 1}.tim"
            images[fname] = mp[o:end]
            images8 += t.pmode == 1
        elif name == "objects":
            screen["objects"], end = parse_objects(mp, o)
        elif name == "entities":
            screen["entities"], end = parse_entities(mp, o, limit)
        else:
            end = o + GRID * GRID
            collision = mp[o:end]
        if end > limit:
            raise ValueError(f"{name} runs {end - limit} bytes into the next section")
        if limit > end:
            tail = mp[end:limit]
            tails[name] = {"zeros": len(tail)} if not any(tail) else {"hex": tail.hex()}
    screen["images"] = list(images)
    screen["images8"] = images8
    screen["tails"] = tails
    # .TFS (setupMap): word 0 (skipped), palette count, 256 colours each, then per non-empty cell 1 word + texels
    s = screen["setup"]
    word0, ncl = struct.unpack_from("<II", tfs, 0)
    pals = [list(struct.unpack_from("<256H", tfs, 8 + i * 512)) for i in range(ncl)]
    p, w, h = 8 + ncl * 512, s["width"], s["height"]
    bg = bytearray(w * TILE * h * TILE)
    words = []
    for i, t in enumerate(s["tiles"]):
        if t == -1:
            continue
        words.append(struct.unpack_from("<I", tfs, p)[0])
        cell = tfs[p + 4:p + 4 + TILE * TILE]
        if len(cell) != TILE * TILE:
            raise ValueError("TFS ends inside a tile")
        p += 4 + TILE * TILE
        x0, y0 = (i % w) * TILE, (i // w) * TILE
        for r in range(TILE):
            row = (y0 + r) * w * TILE + x0
            bg[row:row + TILE] = cell[r * TILE:(r + 1) * TILE]
    screen["tfs"] = {"word0": word0, "palettes": pals, "tile_words": words}
    if p != len(tfs):
        screen["tfs"]["tail"] = tfs[p:].hex()
    return screen, images, (w * TILE, h * TILE, bytes(bg)), collision


def encode_map(screen, images, background, collision):
    """(.MAP bytes, .TFS bytes) from decode_map's parts."""
    built = {"setup": build_setup(screen["setup"]), "entities": build_entities(screen["entities"]),
             "collision": bytes(collision)}
    if len(built["collision"]) != GRID * GRID:
        raise ValueError(f"collision must be {GRID} x {GRID}")
    for i, fname in enumerate(screen["images"]):
        built[f"image{i}"] = images[fname]
    if screen["images"]:
        built["objects"] = build_objects(screen["objects"])
    names = ["setup"] + [f"image{i}" for i in range(len(screen["images"]))] + \
        (["objects"] if screen["images"] else []) + ["entities", "collision"]
    layout = screen.get("layout", names)
    pos, offs, body = 4 * len(names), {}, b""
    for name in layout:   # a decoded map keeps its own gaps; a new one gets 4-byte alignment
        tails = screen.get("tails")
        tail = tails.get(name) if tails is not None else {"zeros": -len(built[name]) % 4}
        part = built[name] + (bytes(tail["zeros"]) if tail and "zeros" in tail else
                              bytes.fromhex(tail["hex"]) if tail else b"")
        offs[name] = pos
        body += part
        pos += len(part)
    mp = struct.pack(f"<{len(names)}I", *(offs[n] for n in names)) + body
    t, s = screen["tfs"], screen["setup"]
    w, h, bg = background
    if (w, h) != (s["width"] * TILE, s["height"] * TILE):
        raise ValueError(f"background is {w} x {h}, the grid wants {s['width'] * TILE} x {s['height'] * TILE}")
    tfs = struct.pack("<II", t["word0"], len(t["palettes"])) + b"".join(struct.pack("<256H", *pal) for pal in t["palettes"])
    cells = [i for i, v in enumerate(s["tiles"]) if v != -1]
    words = t.get("tile_words") or [0] * len(cells)
    for k, i in enumerate(cells):
        x0, y0 = (i % s["width"]) * TILE, (i // s["width"]) * TILE
        tfs += struct.pack("<I", words[k]) + b"".join(bg[(y0 + r) * w + x0:(y0 + r) * w + x0 + TILE] for r in range(TILE))
    tfs += bytes.fromhex(t.get("tail", ""))
    return mp, tfs


def dumps(v, ind=0):
    """JSON with lists of numbers and small flat objects on one line (screen.json stays readable and diffable)."""
    scalar = lambda x: not isinstance(x, (dict, list))  # noqa: E731
    if isinstance(v, list) and all(scalar(x) for x in v):
        return json.dumps(v)
    if isinstance(v, dict) and len(v) <= 12 and all(scalar(x) or (isinstance(x, list) and len(x) <= 8 and
                                                                   all(scalar(y) for y in x)) for x in v.values()):
        return json.dumps(v)
    pad, inner, nl = " " * ind, " " * (ind + 1), "\n"
    if isinstance(v, list):
        return "[" + nl + ("," + nl).join(inner + dumps(x, ind + 1) for x in v) + nl + pad + "]" if v else "[]"
    if isinstance(v, dict):
        return ("{" + nl + ("," + nl).join(f"{inner}{json.dumps(k)}: {dumps(x, ind + 1)}" for k, x in v.items()) +
                nl + pad + "}")
    return json.dumps(v)


def write_dir(out, screen, images, background, collision):
    out = Path(out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    for fname, data in images.items():
        (out / "images" / fname).write_bytes(data)
    pal = [ps1_rgb(c) for c in screen["tfs"]["palettes"][0]] if screen["tfs"]["palettes"] else None
    w, h, bg = background
    png8.write(out / "background.png", w, h, bg, pal or [(i, i, i) for i in range(256)])
    png8.write(out / "collision.png", GRID, GRID, collision)
    (out / "screen.json").write_text(dumps(screen) + chr(10), encoding="utf-8")


def read_dir(d):
    d = Path(d)
    screen = json.loads((d / "screen.json").read_text(encoding="utf-8"))
    images = {f: (d / "images" / f).read_bytes() for f in screen["images"]}
    pal = [ps1_rgb(c) for c in screen["tfs"]["palettes"][0]] if screen["tfs"]["palettes"] else None
    w, h, bg, _ = png8.read(d / "background.png", match=pal)
    cw, ch, coll, _ = png8.read(d / "collision.png")
    if (cw, ch) != (GRID, GRID):
        raise ValueError(f"collision.png is {cw} x {ch}, not {GRID} x {GRID}")
    return screen, images, (w, h, bg), coll


def map_paths(files):
    return sorted(p[:-4] for p in files if p.startswith("MAP/") and p.endswith(".MAP") and p[:-4] + ".TFS" in files)


def resolve(arg, files):
    """(disc path stem 'MAP/MAPn/NAME', MAP_ENTRIES row or None) for a screen id or a path."""
    if arg.isdigit():
        e = map_entries()[int(arg)]
        if not e["name"]:
            sys.exit(f"screen {arg} has no map file")
        return f"MAP/MAP{e['screen'] // 15 + 1}/{e['name']}", e
    stem = arg[:-4] if arg.upper().endswith((".MAP", ".TFS")) else arg
    folder, name = stem.rsplit("/", 1)
    rows = [e for e in map_entries() if e["name"] == name and f"MAP/MAP{e['screen'] // 15 + 1}" == folder]
    return stem, rows[0] if rows else None


def check_one(job):
    disc, stem = job
    files = iso_files(disc, by_path=True)
    mp, tfs = read_file(disc, files, stem + ".MAP"), read_file(disc, files, stem + ".TFS")
    try:
        parts = decode_map(mp, tfs)
        with tempfile.TemporaryDirectory() as tmp:   # through the files too: PNG and JSON keep every value
            write_dir(tmp, *parts)
            mp2, tfs2 = encode_map(*read_dir(tmp))
    except Exception as ex:  # noqa: BLE001 (report every map)
        return stem, f"error: {ex}"
    if mp2 != mp:
        n = next((i for i in range(min(len(mp), len(mp2))) if mp[i] != mp2[i]), min(len(mp), len(mp2)))
        return stem, f".MAP differs at 0x{n:x} ({len(mp)} -> {len(mp2)} bytes)"
    if tfs2 != tfs:
        return stem, f".TFS differs ({len(tfs)} -> {len(tfs2)} bytes)"
    s = parts[0]
    return stem, (f"ok: {s['setup']['width']}x{s['setup']['height']} tiles, {len(s['images'])} images, "
                  f"{len(s.get('objects', {}).get('sprites', []))} sprites, {len(s['entities']['npcs'])} NPCs")


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("decode", "encode", "check"):
        sys.exit("usage: dw1_map.py decode <screen | MAP/MAPn/NAME> <out dir> | encode <dir> <.MAP> <.TFS> | check [--disc PATH]")
    disc = a[a.index("--disc") + 1] if "--disc" in a else str(DISC)
    if a[0] == "decode":
        files = iso_files(disc, by_path=True)
        stem, entry = resolve(a[1], files)
        screen, images, bg, coll = decode_map(read_file(disc, files, stem + ".MAP"), read_file(disc, files, stem + ".TFS"))
        if entry:
            screen = {"entry": entry_json(entry), **screen}
            if entry["images8"] != screen["images8"] or entry["images4"] != len(screen["images"]) - screen["images8"]:
                print(f"note: MAP_ENTRIES says {entry['images8']} + {entry['images4']} images, the file has "
                      f"{screen['images8']} + {len(screen['images']) - screen['images8']}")
        write_dir(a[2], screen, images, bg, coll)
        print(f"{stem} -> {a[2]}")
    elif a[0] == "encode":
        mp, tfs = encode_map(*read_dir(a[1]))
        Path(a[2]).write_bytes(mp)
        Path(a[3]).write_bytes(tfs)
        print(f"{a[1]} -> {a[2]} ({len(mp)} B), {a[3]} ({len(tfs)} B)")
    else:
        stems = map_paths(iso_files(disc, by_path=True))
        jobs = int(a[a.index("-j") + 1]) if "-j" in a else 4
        with Pool(jobs) as pool:
            results = pool.map(check_one, [(disc, s) for s in stems])
        bad = [(s, r) for s, r in results if not r.startswith("ok")]
        for s, r in bad:
            print(f"{s}: {r}")
        print(f"{len(results) - len(bad)} of {len(results)} maps round-trip byte for byte")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
