# The map overlay pieces for the native port's AI upscaling (the parts drawn over the background: walls in front, flames, water, cut-outs): extracts each piece of every map's images with its palette, and packs the upscaled ones beside the tiles.
#   python hd_pieces.py extract <out dir> [--disc PATH] [--maps 2,28 | --all]
#   python hd_pieces.py pack <extract dir> <upscaled dir> <pack dir> [--scale 4]
# extract writes <map>_<key>.png (the piece through its palette, empty texels filled from their neighbours, PAD
# texels of edge around it) and .json (map, hash, size, palette, which texels are empty). pack crops the edge off and
# writes <pack>/<map>/<key>.png and <key>.pal (the palette, 16 or 256 colours) and "P <hash> <map> <key>" lines in
# index.txt (gpu_hd.c finds a piece by the hash of its texels in VRAM). All output is game art: keep it out of git.
import json
import multiprocessing
import re
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dw1_disc import iso_files  # noqa: E402
from hd_tiles import ROOT, read, rgb  # noqa: E402
from tim import Tim  # noqa: E402

PAD = 8              # texels of edge given to the upscaler around a piece (cropped off again)
AREA_X, AREA_W = 384, 384   # the map images in VRAM: x 384..767 (16-bit words), y 0..255


def map_entries():
    """[(screen, name, n8, n4)] from MAP_ENTRIES (map.c): filename, 8-bit and 4-bit image counts."""
    src = (ROOT / "work/dw1/src/main/map.c").read_text()
    body = src[src.index("MapEntry MAP_ENTRIES"):]
    out = []
    for i, m in enumerate(re.finditer(r'\{\s*"(\w*)",((?:\s*0x[0-9a-fA-F]+,?){6})\s*\}', body)):
        v = [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", m.group(2))]
        out.append((i, m.group(1), v[0], v[1]))
    return out


def fnv64(w, h, data):
    """The key gpu_hd.c finds a piece by: FNV-1a 64 over its width and height (2 bytes each, little-endian) and its
    texel values, one byte each, row by row."""
    x = 0xCBF29CE484222325
    for b in struct.pack("<HH", w, h) + bytes(data):
        x = ((x ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return x


def pieces_of_map(disc, files, screen, name, n8, n4):
    """[(hash, w, h, indices (h, w) uint8, palette [colours], mode)] of one map; mode 1 8-bit, 0 4-bit."""
    folder = f"MAP/MAP{screen // 15 + 1}/{name}"
    mp, tfs = read(disc, files, folder + ".MAP"), read(disc, files, folder + ".TFS")
    offs = struct.unpack_from(f"<{n8 + n4 + 2}I", mp, 0)
    vram = np.zeros((512, 1024), np.uint16)
    clut8 = {}       # CLUT row y -> 256 colours (loadMapImage1: not when the TIM's CLUT is at y 480)
    clut4 = None     # the first 4-bit image's CLUT rows, 16 colours each (loadMapImage2, id 0)
    for k in range(n8 + n4):
        t, _ = Tim.parse(mp, offs[1 + k])
        x, y, w, h = t.image_rect
        vram[y:y + h, x:x + w] = np.frombuffer(t.image, "<u2").reshape(h, w)
        if t.clut is not None:
            colours = list(struct.unpack(f"<{len(t.clut) // 2}H", t.clut))
            if k < n8 and t.clut_rect[1] != 480:
                clut8[t.clut_rect[1]] = colours[:256]
            if k == n8 and clut4 is None:
                clut4 = colours
    ncl = struct.unpack_from("<I", tfs, 4)[0]
    map_pal = list(struct.unpack_from("<256H", tfs, 8)) if ncl else None
    objoff = offs[1 + n8 + n4]
    out, seen = [], set()
    for i in range(struct.unpack_from("<h", mp, objoff)[0]):
        tex_x, tex_y, w, h, _, _, _, clut, _ = struct.unpack_from("<9h", mp, objoff + 2 + i * 18)
        # buildMapOverlayPrim: a piece reaching a page edge is drawn a texel short each way
        u0, v0 = tex_x % 256, tex_y % 256
        if not (u0 + w < 256 and v0 + h < 256):
            w, h = w - 1, h - 1
        if w <= 0 or h <= 0 or u0 + w > 256 or v0 + h > 256:
            continue
        if clut < 16 and clut != -1:   # 4-bit, CLUT (clut * 16, 486)
            mode, px = 0, AREA_X + (tex_x // 256) * 64
            pal = clut4[clut * 16:(clut + 1) * 16] if clut4 is not None and len(clut4) >= (clut + 1) * 16 else None
        else:                           # 8-bit, the map palette (0, 480) or (0, clut + 468)
            mode, px = 1, AREA_X + (tex_x // 256) * 128
            pal = map_pal if clut == -1 else clut8.get(clut + 468)
        if pal is None:
            continue
        cols = np.arange(u0, u0 + w)
        words = vram[v0:v0 + h, :][:, px + cols // (2 if mode else 4)]
        shift = (cols & 1) * 8 if mode else (cols & 3) * 4
        idx = ((words >> shift) & (0xFF if mode else 0xF)).astype(np.uint8)
        key = fnv64(w, h, idx.tobytes())
        if (key, tuple(pal)) in seen:
            continue
        seen.add((key, tuple(pal)))
        out.append((key, w, h, idx, pal, mode))
    return out


def picture(idx, pal):
    """The piece through its palette as RGB, empty texels (colour 0, or black with the semi-transparent bit) filled
    from their neighbours so the upscaler sees no dark rim; and the mask of art texels."""
    lut = np.array([rgb(c) for c in pal], np.float32)
    empty = np.array([(c & 0x7FFF) == 0 for c in pal])
    img = lut[idx]
    art = ~empty[idx]
    if not art.any():
        return None, art
    filled = art.copy()
    h, w = idx.shape
    for _ in range(64):   # grow the art into the empty texels, a ring at a time
        if filled.all():
            break
        fp = np.pad(filled, 1)
        ip = np.pad(img * filled[..., None], ((1, 1), (1, 1), (0, 0)))
        acc = np.zeros_like(img)
        n = np.zeros(idx.shape, np.float32)
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                if dy == 1 and dx == 1:
                    continue
                acc += ip[dy:dy + h, dx:dx + w]
                n += fp[dy:dy + h, dx:dx + w]
        grow = ~filled & (n > 0)
        img[grow] = acc[grow] / n[grow][:, None]
        filled |= grow
    return img, art


def extract_map(job):
    disc, screen, name, n8, n4, out = job
    files = iso_files(disc, by_path=True)
    stem = f"MAP{screen // 15 + 1}_{name}"
    n = 0
    for key, w, h, idx, pal, mode in pieces_of_map(disc, files, screen, name, n8, n4):
        img, art = picture(idx, pal)
        if img is None:
            continue
        palkey = f"{fnv64(len(pal), 0, struct.pack(f'<{len(pal)}H', *pal)) & 0xFFFFFFFF:08x}"
        fname = f"{stem}_{key:016x}_{palkey}"
        padded = np.pad(img, ((PAD, PAD), (PAD, PAD), (0, 0)), mode="edge")
        Image.fromarray(np.clip(padded + 0.5, 0, 255).astype(np.uint8)).save(out / f"{fname}.png")
        (out / f"{fname}.json").write_text(json.dumps({"map": stem, "hash": f"{key:016x}", "pal": palkey, "w": w,
                                                       "h": h, "mode": mode, "palette": pal}))
        n += 1
    return f"{screen:3d} {stem}: {n} pieces"


def extract(a):
    out = Path(a[0])
    out.mkdir(parents=True, exist_ok=True)
    disc = a[a.index("--disc") + 1] if "--disc" in a else str(ROOT / "Digimon World (USA).bin")
    files = iso_files(disc, by_path=True)
    jobs, done = [], set()
    want = {int(v) for v in a[a.index("--maps") + 1].split(",")} if "--maps" in a else None
    if want is None and "--all" not in a:
        sys.exit("extract: --maps 2,28,... or --all")
    for screen, name, n8, n4 in map_entries():
        path = f"MAP/MAP{screen // 15 + 1}/{name}.MAP"
        if not name or (n8 == 0 and n4 == 0) or path not in files or path in done or (want and screen not in want):
            continue
        done.add(path)
        jobs.append((disc, screen, name, n8, n4, out))
    with multiprocessing.Pool(12) as pool:
        for msg in pool.imap(extract_map, jobs):
            print(msg)


def pack_piece(job):
    meta, up, out, scale = job
    m = json.loads(meta.read_text())
    big = up / meta.with_suffix(".png").name
    if not big.exists():
        return None
    img = Image.open(big).convert("RGB")
    w, h = m["w"], m["h"]
    if img.size != ((w + 2 * PAD) * scale, (h + 2 * PAD) * scale):
        return f"{big}: {img.size}, not {scale}x the piece; skipped"
    d = out / m["map"]
    d.mkdir(exist_ok=True)
    name = f"{m['hash']}_{m['pal']}"
    img.crop((PAD * scale, PAD * scale, (PAD + w) * scale, (PAD + h) * scale)).save(d / f"{name}.png")
    (d / f"{name}.pal").write_bytes(struct.pack(f"<{len(m['palette'])}H", *m["palette"]))
    return f"P {m['hash']} {m['map']} {name}"


def pack(a):
    src, up, out = Path(a[0]), Path(a[1]), Path(a[2])
    scale = int(a[a.index("--scale") + 1]) if "--scale" in a else 4
    out.mkdir(parents=True, exist_ok=True)
    lines = []
    with multiprocessing.Pool(12) as pool:
        for r in pool.imap(pack_piece, [(m, up, out, scale) for m in sorted(src.glob("*.json"))]):
            if r is None:
                continue
            if r.startswith("P "):
                lines.append(r)
            else:
                print(r)
    index = out / "index.txt"
    head = index.read_text().splitlines() if index.exists() else ["dw1 hd backgrounds 1", f"scale {scale}"]
    head = [l for l in head if not l.startswith("P ")]
    index.write_text("\n".join(head + sorted(lines)) + "\n")
    print(f"{len(lines)} pieces packed into {out}")


def main():
    a = sys.argv[1:]
    if a[:1] == ["extract"] and len(a) > 1:
        extract(a[1:])
    elif a[:1] == ["pack"] and len(a) > 3:
        pack(a[1:])
    else:
        sys.exit("".join(open(__file__).readlines()[1:4]))


if __name__ == "__main__":
    main()
