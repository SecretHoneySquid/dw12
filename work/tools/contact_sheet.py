# Tiles the native build's test screenshots (8-bit RGB PNGs, filter 0) into one PNG: contact_sheet.py OUT COLS [SCALE] PNG...
import struct
import sys
import zlib


def read_png(path):
    data = open(path, "rb").read()
    pos, idat, w = 8, b"", 0
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h, depth, color = struct.unpack(">IIBB", body[:10])
            assert depth == 8 and color == 2, f"{path}: only 8-bit RGB"
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    rows = []
    for y in range(h):
        row = raw[y * (w * 3 + 1):(y + 1) * (w * 3 + 1)]
        assert row[0] == 0, f"{path}: only filter 0"
        rows.append(row[1:])
    return w, h, rows


def write_png(path, w, h, rows):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    raw = b"".join(b"\0" + r for r in rows)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def main():
    out, cols = sys.argv[1], int(sys.argv[2])
    scale = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 2
    files = sys.argv[4 if len(sys.argv) > 3 and sys.argv[3].isdigit() else 3:]
    tiles = [read_png(f) for f in files]
    tw, th = tiles[0][0] // scale, tiles[0][1] // scale
    rows_n = (len(tiles) + cols - 1) // cols
    W, H = cols * (tw + 2), rows_n * (th + 2)
    canvas = [bytearray(b"\x40" * (W * 3)) for _ in range(H)]
    for k, (w, h, rows) in enumerate(tiles):
        ox, oy = (k % cols) * (tw + 2), (k // cols) * (th + 2)
        for y in range(th):
            src = rows[y * scale]
            line = canvas[oy + y]
            for x in range(tw):
                line[(ox + x) * 3:(ox + x) * 3 + 3] = src[x * scale * 3:x * scale * 3 + 3]
    write_png(out, W, H, [bytes(r) for r in canvas])
    print(f"{out}: {len(tiles)} tiles, {W}x{H}")


if __name__ == "__main__":
    main()
