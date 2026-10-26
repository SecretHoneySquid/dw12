# Read/write PS1 TIM images and DW1 ALLTIM.TIM slots; export paletted TIMs as PNG previews (stdlib only).
import struct
import sys
import zlib
from pathlib import Path

ALLTIM_SLOT = 0x4800


class Tim:
    """pmode: 0=4bpp 1=8bpp 2=16bpp. Rects are VRAM (x, y, w, h) with w in 16-bit units; data is raw bytes."""

    def __init__(self, pmode, image_rect, image, clut_rect=None, clut=None, flag_bits=0):
        self.pmode, self.image_rect, self.image = pmode, image_rect, image
        self.clut_rect, self.clut, self.flag_bits = clut_rect, clut, flag_bits

    @classmethod
    def parse(cls, b, off=0):
        """Returns (Tim, end_offset)."""
        magic, flags = struct.unpack_from("<II", b, off)
        if magic != 0x10:
            raise ValueError(f"not a TIM at {off:#x} (magic {magic:#x})")
        p = off + 8
        clut_rect = clut = None
        # Block data length comes from the block's own length field: DW2 model TIMs declare a 256x1
        # CLUT but carry only 16 entries (their real 4bpp palettes live inside the image rows).
        if flags & 8:
            ln, x, y, w, h = struct.unpack_from("<IHHHH", b, p)
            clut_rect, clut = (x, y, w, h), bytes(b[p + 12:p + ln])
            p += ln
        ln, x, y, w, h = struct.unpack_from("<IHHHH", b, p)
        image = bytes(b[p + 12:p + ln])
        if len(image) != w * h * 2:
            raise ValueError("image block length does not match its rectangle")
        return cls(flags & 7, (x, y, w, h), image, clut_rect, clut, flags & ~0xF), p + ln

    def build(self):
        flags = self.pmode | (8 if self.clut is not None else 0) | self.flag_bits
        out = bytearray(struct.pack("<II", 0x10, flags))
        if self.clut is not None:
            out += struct.pack("<IHHHH", 12 + len(self.clut), *self.clut_rect) + self.clut
        out += struct.pack("<IHHHH", 12 + len(self.image), *self.image_rect) + self.image
        return bytes(out)

    @property
    def width_px(self):
        return self.image_rect[2] * (4, 2, 1)[self.pmode]

    @property
    def height(self):
        return self.image_rect[3]

    def palette(self, row):
        """16 or 256 BGR555 entries of CLUT row `row` as (r, g, b, stp) 0-255 tuples."""
        n = self.clut_rect[2]
        words = struct.unpack_from(f"<{n}H", self.clut, row * n * 2)
        return [((c & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, ((c >> 10) & 31) * 255 // 31, c >> 15)
                for c in words]

    def indices(self):
        """Palette index per pixel, row-major (4bpp: low nibble is the left pixel)."""
        if self.pmode == 0:
            out = bytearray(len(self.image) * 2)
            out[0::2] = bytes(v & 15 for v in self.image)
            out[1::2] = bytes(v >> 4 for v in self.image)
            return bytes(out)
        if self.pmode == 1:
            return self.image
        raise ValueError("indices() needs a paletted TIM")


def read_alltim_slot(alltim, typ):
    """Returns (Tim, raw slot bytes) for DW1 Digimon type `typ`."""
    raw = alltim[typ * ALLTIM_SLOT:(typ + 1) * ALLTIM_SLOT]
    return Tim.parse(raw)[0], raw


def build_alltim_slot(tim, tail=b""):
    """TIM bytes padded to one 0x4800 slot; `tail` (e.g. the original padding) is kept if it fits."""
    data = tim.build()
    if len(data) > ALLTIM_SLOT:
        raise ValueError(f"TIM is {len(data)} B, slot holds {ALLTIM_SLOT}")
    data += tail[:ALLTIM_SLOT - len(data)]
    return data + b"\0" * (ALLTIM_SLOT - len(data))


def write_png(path, width, height, rgb_rows, scale=1):
    """rgb_rows: `height` rows of `width` (r, g, b) tuples, top row first; `scale` = integer upscale."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    raw = bytearray()
    for row in rgb_rows:
        line = bytearray()
        for r, g, b in row:
            line += bytes((r, g, b)) * scale
        raw += (b"\0" + line) * scale
    ihdr = struct.pack(">IIBBBBB", width * scale, height * scale, 8, 2, 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                           + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def read_png(path):
    """(width, height, rows of (r, g, b) tuples) of an 8-bit, non-interlaced RGB or RGBA PNG (alpha dropped)."""
    b = Path(path).read_bytes()
    if b[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: not a PNG")
    pos, idat, w = 8, b"", None
    while pos < len(b):
        n, kind = struct.unpack_from(">I4s", b, pos)
        data = b[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", data)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError(f"{path}: only 8-bit non-interlaced RGB / RGBA PNGs")
            bpp = 3 if ctype == 2 else 4
        elif kind == b"IDAT":
            idat += data
        pos += 12 + n
    raw, stride, prev, rows = zlib.decompress(idat), w * bpp, bytearray(w * bpp), []
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):          # undo the row filter (None, Sub, Up, Average, Paeth)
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
        rows.append([tuple(line[x * bpp:x * bpp + 3]) for x in range(w)])
        prev = line
    return w, h, rows


def tim_to_png(tim, path, clut_row=0, scale=1):
    w, h = tim.width_px, tim.height
    pal = tim.palette(clut_row)
    idx = tim.indices()
    rows = [[pal[idx[y * w + x]][:3] for x in range(w)] for y in range(h)]
    write_png(path, w, h, rows, scale)


def main():
    # Round-trip every ALLTIM slot, optionally exporting one slot as PNG: tim.py <ALLTIM.TIM> [type out.png [row]]
    if len(sys.argv) < 2:
        sys.exit("usage: python tim.py <ALLTIM.TIM> [type out.png [clut_row]]")
    alltim = Path(sys.argv[1]).read_bytes()
    n = len(alltim) // ALLTIM_SLOT
    bad = []
    for t in range(n):
        tim, raw = read_alltim_slot(alltim, t)
        end = len(tim.build())
        if build_alltim_slot(tim, raw[end:]) != raw:
            bad.append(t)
    print(f"ALLTIM round trip: {n - len(bad)}/{n} slots byte-identical" + (f", failed: {bad}" if bad else ""))
    if len(sys.argv) >= 4:
        t, out = int(sys.argv[2]), sys.argv[3]
        row = int(sys.argv[4]) if len(sys.argv) > 4 else 0
        tim, _ = read_alltim_slot(alltim, t)
        tim_to_png(tim, out, row, 2)
        print(f"slot {t}: {tim.width_px}x{tim.height} pmode {tim.pmode}, clut {tim.clut_rect} -> {out} (row {row})")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
