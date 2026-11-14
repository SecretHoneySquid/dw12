# Background art for the native port's AI upscaling: rebuilds screens' full backgrounds from the disc (.MAP layout + .TFS tiles), and cuts upscaled ones into the tile pack the game loads.
#   python hd_tiles.py extract <out dir> [--disc PATH] [--maps 2,112,171 | --all] [--g9 DIR]
#   python hd_tiles.py merge <pack dir> <small pack dir>   (a few maps' pack added to the full one: new tiles and pieces)
#   python hd_tiles.py pack <extract dir> <upscaled dir> <pack dir> [--scale 4]
# extract writes NAME.png (the background through palette 0, transparent texels black) and NAME.json (grid, tile hashes,
# palettes) per map file; pack wants NAME.png at the scale in the upscaled dir and writes NAME/<tile hash>.png,
# NAME/palettes.bin and index.txt. --g9 DIR: a mod build's G9 container (DIR/g9_manifest.json, DIR/DW12MAP.BIN): a
# map file it replaces is read from there (the mod's edited pictures, e.g. the market's path, market_gate.py), so
# their new tiles get art; merge then adds those tiles to the full pack without rewriting it (pack writes index.txt
# from scratch, and the full pack's index also holds hd_pieces.py's overlay lines). All output is game art: keep it
# out of git (work/out is ignored).
import hashlib
import json
import multiprocessing
import re
import struct
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dw1_disc import iso_files, read_sector  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TILE = 128
TILE_BYTES = TILE * TILE  # 8-bit texels


def map_entries():
    """[(screen id, map file name or '')] from MAP_ENTRIES in the decomp's map.c (as map_list.py)."""
    src = (ROOT / "work/dw1/src/main/map.c").read_text()
    body = src[src.index("MapEntry MAP_ENTRIES"):]
    return [(i, m.group(1)) for i, m in enumerate(re.finditer(r'\{\s*"(\w*)",((?:\s*0x[0-9a-fA-F]+,?){6})\s*\}', body))]


def fnv64(data):
    """FNV-1a 64 of the tile's bytes: the key the game finds a tile's art by (gpu_hd.c computes it on VRAM)."""
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def rgb(c):
    """PS1 15-bit colour to 8-bit RGB."""
    r, g, b = c & 31, (c >> 5) & 31, (c >> 10) & 31
    return (r << 3 | r >> 2, g << 3 | g >> 2, b << 3 | b >> 2)


def read(disc, files, path):
    lba, size, _ = files[path]
    with open(disc, "rb") as f:
        return b"".join(read_sector(f, lba + k) for k in range((size + 2047) // 2048))[:size]


def extract_map(disc, files, screen, name, out, seen=None, stem=None, g9=None):
    folder = f"MAP/MAP{screen // 15 + 1}/{name}"   # buildMapPath: MAP<screen / 15 + 1>
    if folder + ".MAP" not in files or folder + ".TFS" not in files:
        return None   # a screen entry the game never loads (no files in its folder)
    mp, tfs = read(disc, files, folder + ".MAP"), read(disc, files, folder + ".TFS")
    if g9:   # the mod's replacements (by file name, as the file table finds them)
        man, box = g9
        for ext in ("MAP", "TFS"):
            if f"{name}.{ext}" in man["files"]:
                sec, size = man["files"][f"{name}.{ext}"]
                data = box[sec * 2048:sec * 2048 + size]
                mp, tfs = (data, tfs) if ext == "MAP" else (mp, data)
    if seen is not None:   # the same files in another folder: upscaled once
        key = hashlib.sha1(mp + tfs).hexdigest()
        if key in seen:
            print(f"{screen:3d} {folder}: same files as {seen[key]}")
            return None
        seen[key] = folder
    # loadMapSetup: 6 view, 3 x 6 light, 3 ambient, 1 projection, 4 + 4 region words, then width, height, tiles
    setup = struct.unpack_from("<I", mp, 0)[0]
    w, h = struct.unpack_from("<ii", mp, setup + 36 * 4)
    grid = list(struct.unpack_from(f"<{w * h}i", mp, setup + 38 * 4))
    # setupMap: word 1 = palettes, 256 colours each, then per non-empty grid cell 1 word + 128 x 128 texels
    ncl = struct.unpack_from("<I", tfs, 4)[0]
    pals = [list(struct.unpack_from("<256H", tfs, 8 + i * 512)) for i in range(ncl)]
    pos = 8 + ncl * 512
    if pos + sum(t != -1 for t in grid) * (4 + TILE_BYTES) != len(tfs):
        print(f"{name}: {len(tfs)} bytes, not the {w} x {h} grid's tiles; skipped")
        return None
    lut = [rgb(c) for c in pals[0]]
    img = Image.new("RGB", (w * TILE, h * TILE))
    cells = []
    for i, t in enumerate(grid):
        if t == -1:
            cells.append(None)
            continue
        data = tfs[pos + 4:pos + 4 + TILE_BYTES]
        pos += 4 + TILE_BYTES
        tile = Image.frombytes("P", (TILE, TILE), data)
        tile.putpalette([v for c in lut for v in c])
        img.paste(tile.convert("RGB"), ((i % w) * TILE, (i // w) * TILE))
        cells.append(f"{fnv64(data):016x}")
    stem = stem or name
    img.save(out / f"{stem}.png")
    (out / f"{stem}.json").write_text(json.dumps({"screen": screen, "name": stem, "width": w, "height": h,
                                                   "cells": cells, "palettes": pals}))
    return w, h, ncl


def extract(a):
    out = Path(a[0])
    out.mkdir(parents=True, exist_ok=True)
    disc = a[a.index("--disc") + 1] if "--disc" in a else str(ROOT / "Digimon World (USA).bin")
    files = iso_files(disc, by_path=True)
    entries = [(s, n) for s, n in map_entries() if n]
    if "--maps" in a:
        want = {int(v) for v in a[a.index("--maps") + 1].split(",")}
        entries = [(s, n) for s, n in entries if s in want]
    elif "--all" not in a:
        sys.exit("extract: --maps 2,112,... or --all")
    g9 = None
    if "--g9" in a:
        d = Path(a[a.index("--g9") + 1])
        g9 = (json.loads((d / "g9_manifest.json").read_text(encoding="utf-8")), (d / "DW12MAP.BIN").read_bytes())
    done, seen = set(), {}
    for screen, name in entries:
        folder = f"MAP{screen // 15 + 1}"
        if (folder, name) in done:
            continue
        done.add((folder, name))
        # pack names are folder_name: the same name can be different files in different folders
        r = extract_map(disc, files, screen, name, out, seen, f"{folder}_{name}" if "--all" in a else name, g9)
        if r:
            print(f"{screen:3d} {folder}/{name}: {r[0]} x {r[1]} tiles, {r[2]} palettes")


def pack_map(job):
    """One map's tiles into the pack: (index lines, message)."""
    meta, up, out, scale = job
    m = json.loads(meta.read_text())
    name, w = m["name"], m["width"]
    big = up / f"{name}.png"
    if not big.exists():
        return [], None
    img = Image.open(big).convert("RGB")
    if img.size != (w * TILE * scale, m["height"] * TILE * scale):
        return [], f"{big}: {img.size}, not {scale}x the background; skipped"
    d = out / name
    d.mkdir(exist_ok=True)
    (d / "palettes.bin").write_bytes(b"".join(struct.pack("<256H", *p) for p in m["palettes"]))
    n, index = TILE * scale, []
    for i, key in enumerate(m["cells"]):
        if key is None:
            continue
        x, y = (i % w) * n, (i // w) * n
        img.crop((x, y, x + n, y + n)).save(d / f"{key}.png")
        index.append(f"{key} {name}")
    return index, f"{name}: {len(index)} tiles"


def pack(a):
    src, up, out = Path(a[0]), Path(a[1]), Path(a[2])
    scale = int(a[a.index("--scale") + 1]) if "--scale" in a else 4
    out.mkdir(parents=True, exist_ok=True)
    index = []
    with multiprocessing.Pool(int(a[a.index("--jobs") + 1]) if "--jobs" in a else 12) as pool:
        for lines, msg in pool.imap(pack_map, [(m, up, out, scale) for m in sorted(src.glob("*.json"))]):
            index += lines
            if msg:
                print(msg)
    (out / "index.txt").write_text(f"dw1 hd backgrounds 1\nscale {scale}\n" + "\n".join(index) + "\n")


def merge(a):
    """The small pack's tiles into the full one: tile pictures the full pack lacks, and their index lines."""
    full, small = Path(a[0]), Path(a[1])
    lines = (full / "index.txt").read_text().splitlines()
    have = {ln.split()[0] for ln in lines[2:] if ln and not ln.startswith("P ")}
    have_p = {ln for ln in lines[2:] if ln.startswith("P ")}
    add, npieces = [], 0
    for ln in (small / "index.txt").read_text().splitlines()[2:]:
        if not ln or ln in have_p:
            continue
        if ln.startswith("P "):   # an overlay piece (hd_pieces.py): "P <hash> <map> <name>", <name>.png and .pal
            _, key, name, pname = ln.split()
            d = full / name
            d.mkdir(exist_ok=True)
            if not (d / "palettes.bin").exists():   # gpu_hd.c skips a map's lines without it
                (d / "palettes.bin").write_bytes((small / name / "palettes.bin").read_bytes())
            for ext in (".png", ".pal"):
                (d / f"{pname}{ext}").write_bytes((small / name / f"{pname}{ext}").read_bytes())
            add.append(ln)
            have_p.add(ln)
            npieces += 1
            continue
        key, name = ln.split()
        if key in have:
            continue
        # gpu_hd.c recolours a tile through its folder's palettes.bin: a map remade with other palettes (File City
        # South's looks, 2026-11-10: the old palettes turned the new tiles' ground bright green) gets a folder of its
        # own, NAME_2, NAME_3, ... (the first with the same palettes, else a new one); gpu_hd.c's ArtMap keeps at
        # most 15 characters of a folder name (longer ones are skipped), so a long NAME loses its "MAPnn_" prefix
        pals = (small / name / "palettes.bin").read_bytes()
        folder, k = name, 1
        while (full / folder / "palettes.bin").exists() and (full / folder / "palettes.bin").read_bytes() != pals:
            k += 1
            folder = f"{name}_{k}"
            if len(folder) > 15:
                folder = f"{name.split('_', 1)[-1]}_{k}"[-15:]
        d = full / folder
        d.mkdir(exist_ok=True)
        if not (d / "palettes.bin").exists():
            (d / "palettes.bin").write_bytes(pals)
        (d / f"{key}.png").write_bytes((small / name / f"{key}.png").read_bytes())
        ln = f"{key} {folder}"
        add.append(ln)
        have.add(key)
    if add:
        (full / "index.txt").write_text("\n".join(lines + add) + "\n")
    print(f"merge: {len(add) - npieces} new tiles and {npieces} new overlay pieces into {full}")


def main():
    a = sys.argv[1:]
    if a[:1] == ["extract"] and len(a) > 1:
        extract(a[1:])
    elif a[:1] == ["merge"] and len(a) > 2:
        merge(a[1:])
    elif a[:1] == ["pack"] and len(a) > 3:
        pack(a[1:])
    else:
        sys.exit("".join(open(__file__).readlines()[1:3]))


if __name__ == "__main__":
    main()
