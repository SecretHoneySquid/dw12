# Verify sync, header address and EDC checksum of every sector in a raw 2352-byte CD image (dump integrity check).
import os
import struct
import sys
from concurrent.futures import ProcessPoolExecutor

RAW = 2352
SYNC = b"\x00" + b"\xff" * 10 + b"\x00"


def _table():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0xD8018001 if c & 1 else c >> 1  # CD-ROM EDC polynomial, LSB first
        t.append(c)
    return t


T = _table()


def edc(data):
    c = 0
    for b in data:
        c = (c >> 8) ^ T[(c ^ b) & 0xFF]
    return c


def bcd(v):
    return (v // 10) * 16 + v % 10


def check_range(args):
    path, first, count = args
    res = {"form1": 0, "form2": 0, "form2_no_edc": 0, "mode1": 0, "bad_sync": [], "bad_addr": [], "bad_edc": []}
    with open(path, "rb") as f:
        f.seek(first * RAW)
        for lba in range(first, first + count):
            s = f.read(RAW)
            if s[:12] != SYNC:
                res["bad_sync"].append(lba)
                continue
            m, sec, fr = divmod(lba + 150, 75 * 60)[0], ((lba + 150) // 75) % 60, (lba + 150) % 75
            if s[12:15] != bytes((bcd(m), bcd(sec), bcd(fr))):
                res["bad_addr"].append(lba)
            mode = s[15]
            if mode == 1:
                res["mode1"] += 1
                ok = edc(s[0:2064]) == struct.unpack_from("<I", s, 2064)[0]
            elif s[18] & 0x20:  # Mode 2 Form 2: EDC over subheader+2324 data, 0 means "not computed"
                res["form2"] += 1
                stored = struct.unpack_from("<I", s, 2348)[0]
                if stored == 0:
                    res["form2_no_edc"] += 1
                    continue
                ok = edc(s[16:2348]) == stored
            else:  # Mode 2 Form 1: EDC over subheader+2048 data
                res["form1"] += 1
                ok = edc(s[16:2072]) == struct.unpack_from("<I", s, 2072)[0]
            if not ok:
                res["bad_edc"].append(lba)
    return res


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python bin_edc_check.py <image.bin>")
    path = sys.argv[1]
    size = os.path.getsize(path)
    if size % RAW:
        sys.exit(f"{path}: size {size} is not a multiple of {RAW}")
    total = size // RAW
    workers = os.cpu_count() or 4
    step = (total + workers * 4 - 1) // (workers * 4)
    jobs = [(path, i, min(step, total - i)) for i in range(0, total, step)]
    agg = {"form1": 0, "form2": 0, "form2_no_edc": 0, "mode1": 0, "bad_sync": [], "bad_addr": [], "bad_edc": []}
    with ProcessPoolExecutor(workers) as ex:
        for r in ex.map(check_range, jobs):
            for k, v in r.items():
                agg[k] += v
    print(f"sectors: {total}  mode2/form1: {agg['form1']}  mode2/form2: {agg['form2']} "
          f"(no EDC stored: {agg['form2_no_edc']})  mode1: {agg['mode1']}")
    for k in ("bad_sync", "bad_addr", "bad_edc"):
        v = agg[k]
        print(f"{k}: {len(v)}" + (f"  first: {v[:10]}" if v else ""))
    sys.exit(1 if agg["bad_sync"] or agg["bad_edc"] else 0)


if __name__ == "__main__":
    main()
