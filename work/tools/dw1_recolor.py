# Stage A4 smoke test: write a copy of ALLTIM.TIM with one Digimon's palettes recoloured (red/blue swapped), plus a PNG preview.
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tim as T  # noqa: E402


def swap_red_blue(clut):
    out = []
    for c in struct.unpack(f"<{len(clut) // 2}H", clut):
        if c & 0x7FFF == 0:  # keep fully transparent / black-with-STP entries exactly as they are
            out.append(c)
            continue
        r, g, b, stp = c & 31, (c >> 5) & 31, (c >> 10) & 31, c & 0x8000
        out.append(stp | (r << 10) | (g << 5) | b)
    return struct.pack(f"<{len(out)}H", *out)


def main():
    if len(sys.argv) != 4:
        sys.exit("usage: python dw1_recolor.py <ALLTIM.TIM> <type> <out dir>")
    src, typ, out = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
    alltim = bytearray(src.read_bytes())
    tim, raw = T.read_alltim_slot(alltim, typ)
    end = len(tim.build())
    tim.clut = swap_red_blue(tim.clut)
    alltim[typ * T.ALLTIM_SLOT:(typ + 1) * T.ALLTIM_SLOT] = T.build_alltim_slot(tim, raw[end:])
    out.mkdir(parents=True, exist_ok=True)
    (out / "ALLTIM.TIM").write_bytes(alltim)
    T.tim_to_png(tim, out / f"slot{typ}_recolored_row0.png", 0, 2)
    changed = sum(1 for a, b in zip(src.read_bytes(), alltim) if a != b)
    print(f"slot {typ}: {tim.clut_rect[3]} CLUT rows recoloured; {changed} bytes changed; wrote {out / 'ALLTIM.TIM'}")


if __name__ == "__main__":
    main()
