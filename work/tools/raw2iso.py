# Convert a raw 2352-byte-sector CD image (Mode 1 or Mode 2 Form 1) to a plain 2048-byte-sector ISO.
import sys

RAW = 2352


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: python raw2iso.py <raw.bin|raw.iso> <out.iso>")
    src, dst = sys.argv[1], sys.argv[2]
    count = 0
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while True:
            sector = fi.read(RAW)
            if not sector:
                break
            if len(sector) != RAW:
                sys.exit(f"{src}: trailing {len(sector)} bytes, not a raw 2352-byte image")
            mode = sector[15]
            # Mode 1: 16-byte sync+header; Mode 2 Form 1: plus an 8-byte subheader.
            start = 16 if mode == 1 else 24
            fo.write(sector[start:start + 2048])
            count += 1
    print(f"wrote {count} sectors ({count * 2048} bytes) to {dst}")


if __name__ == "__main__":
    main()
