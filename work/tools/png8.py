# Stdlib PNG for exact 8-bit data (map backgrounds, collision grids): write indexed or greyscale PNGs and read them back as bytes, plus RGB(A) PNGs matched against a palette.
import struct
import zlib
from pathlib import Path

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def write(path, width, height, pixels, palette=None, transparent=None):
    """An 8-bit PNG of `pixels` (width * height bytes, row by row): indexed with `palette` [(r, g, b)], greyscale
    without one. `transparent`: a palette index drawn see-through."""
    pixels = bytes(pixels)
    if len(pixels) != width * height:
        raise ValueError(f"{len(pixels)} pixels for {width} x {height}")
    ctype = 3 if palette is not None else 0
    out = SIGNATURE + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, ctype, 0, 0, 0))
    if palette is not None:
        out += _chunk(b"PLTE", b"".join(bytes(c[:3]) for c in palette))
        if transparent is not None:
            out += _chunk(b"tRNS", bytes(255 if i != transparent else 0 for i in range(transparent + 1)))
    raw = b"".join(b"\0" + pixels[y * width:(y + 1) * width] for y in range(height))
    out += _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b"")
    Path(path).write_bytes(out)


def _unfilter(raw, width, height, bpp):
    stride, prev, rows = width * bpp, bytearray(width * bpp), []
    for y in range(height):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):          # None, Sub, Up, Average, Paeth
            a = line[i - bpp] if i >= bpp else 0
            c = prev[i - bpp] if i >= bpp else 0
            up = prev[i]
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + up) & 255
            elif f == 3:
                line[i] = (line[i] + (a + up) // 2) & 255
            elif f == 4:
                p = a + up - c
                pa, pb, pc = abs(p - a), abs(p - up), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else up if pb <= pc else c)) & 255
        rows.append(bytes(line))
        prev = line
    return rows


def read(path, match=None):
    """(width, height, pixels bytes, palette or None) of an 8-bit non-interlaced PNG. Indexed: the indices and its
    palette. Greyscale: the grey values. RGB / RGBA: each pixel's index in `match` [(r, g, b)] (exact colours; an
    editor that saved the file as RGB), else a ValueError."""
    b = Path(path).read_bytes()
    if b[:8] != SIGNATURE:
        raise ValueError(f"{path}: not a PNG")
    pos, idat, palette = 8, b"", None
    while pos < len(b):
        n, kind = struct.unpack_from(">I4s", b, pos)
        data = b[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", data)
            if depth != 8 or interlace or ctype not in (0, 2, 3, 4, 6):
                raise ValueError(f"{path}: only 8-bit non-interlaced PNGs (depth {depth}, type {ctype})")
        elif kind == b"PLTE":
            palette = [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]
        elif kind == b"IDAT":
            idat += data
        pos += 12 + n
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    rows = _unfilter(zlib.decompress(idat), w, h, bpp)
    if ctype in (0, 3):
        return w, h, b"".join(rows), palette if ctype == 3 else None
    if ctype == 4:   # grey + alpha: the grey
        return w, h, b"".join(r[::2] for r in rows), None
    if match is None:
        raise ValueError(f"{path}: an RGB PNG; save it indexed (or greyscale) or give the palette to match")
    lut = {tuple(c[:3]): i for i, c in reversed(list(enumerate(match)))}
    out = bytearray()
    for y, r in enumerate(rows):
        for x in range(w):
            c = tuple(r[x * bpp:x * bpp + 3])
            if c not in lut:
                raise ValueError(f"{path}: colour {c} at ({x}, {y}) is not in the palette")
            out.append(lut[c])
    return w, h, bytes(out), None
