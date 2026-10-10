# Extract DW2 (USA) files by numeric ID from a raw .bin using the exe's file table, verifying each against the DW2-PC SHA-256 manifest.
import hashlib
import struct
import sys
from pathlib import Path

RAW = 2352
FILE_COUNT = 0xE5B
EXE_LBA_TABLE = 0x33F94     # s32[FILE_COUNT] in SLUS_011.93 (doc/PACK_FORMAT.md)
EXE_SECTOR_TABLE = 0x37900  # u16[FILE_COUNT]


class Disc:
    def __init__(self, path):
        self.f = open(path, "rb")

    def raw(self, lba, count):
        self.f.seek(lba * RAW)
        return self.f.read(count * RAW)

    def data(self, lba, count):
        r = self.raw(lba, count)
        return b"".join(r[i * RAW + 24:i * RAW + 24 + 2048] for i in range(count))

    def iso_root_file(self, name):
        pvd = self.data(16, 1)
        lba, size = struct.unpack_from("<I", pvd, 158)[0], struct.unpack_from("<I", pvd, 166)[0]
        d = self.data(lba, (size + 2047) // 2048)
        p = 0
        while p < len(d):
            ln = d[p]
            if ln == 0:
                p = (p // 2048 + 1) * 2048
                continue
            nm = d[p + 33:p + 33 + d[p + 32]].decode("ascii", "replace").split(";")[0]
            if nm == name:
                flba, fsize = struct.unpack_from("<I", d, p + 2)[0], struct.unpack_from("<I", d, p + 10)[0]
                return self.data(flba, (fsize + 2047) // 2048)[:fsize]
            p += ln
        raise SystemExit(f"{name} not in the ISO root")

    def files(self, exe):
        lbas = struct.unpack_from(f"<{FILE_COUNT}i", exe, EXE_LBA_TABLE)
        counts = struct.unpack_from(f"<{FILE_COUNT}H", exe, EXE_SECTOR_TABLE)
        for i in range(FILE_COUNT):
            raw = self.raw(lbas[i], counts[i])
            form2 = any(raw[k * RAW + 18] & 0x20 for k in range(counts[i]))
            if form2:  # XA audio / STR: keep the 2336-byte sector bodies, as dw2pack does
                body = b"".join(raw[k * RAW + 16:(k + 1) * RAW] for k in range(counts[i]))
            else:
                body = b"".join(raw[k * RAW + 24:k * RAW + 24 + 2048] for k in range(counts[i]))
            yield i, lbas[i], counts[i], form2, body


def read_manifest(path):
    m = {}
    for line in Path(path).read_text().splitlines():
        parts = line.split("#", 1)[0].split()
        if parts:
            m["exe" if parts[0] == "exe" else int(parts[0], 16)] = parts[1]
    return m


def main():
    if len(sys.argv) < 3:
        sys.exit("usage: python dw2_extract.py <DW2.bin> <pack_manifest.txt> [out_dir]\n"
                 "  verifies all files; with out_dir also writes SLUS_011.93 and every data (Form 1) file as <id>.bin")
    disc, manifest = Disc(sys.argv[1]), read_manifest(sys.argv[2])
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    exe = disc.iso_root_file("SLUS_011.93")
    exe_ok = hashlib.sha256(exe).hexdigest() == manifest["exe"]
    print(f"SLUS_011.93: {len(exe)} B, manifest {'OK' if exe_ok else 'MISMATCH'}")
    if out:
        out.mkdir(parents=True, exist_ok=True)
        (out / "SLUS_011.93").write_bytes(exe)
    bad, n_form2, n_written, total = [], 0, 0, 0
    for i, lba, count, form2, body in disc.files(exe):
        if hashlib.sha256(body).hexdigest() != manifest[i]:
            bad.append(f"{i:#05x}")
        n_form2 += form2
        total += len(body)
        if out and not form2:
            (out / f"{i:03X}.bin").write_bytes(body)
            n_written += 1
    print(f"files: {FILE_COUNT}, Form 2 (XA/STR): {n_form2}, manifest mismatches: {len(bad)}" + (f" {bad[:20]}" if bad else ""))
    if out:
        print(f"wrote {n_written} data files + SLUS_011.93 to {out}")
    sys.exit(0 if exe_ok and not bad else 1)


if __name__ == "__main__":
    main()
