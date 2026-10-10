# Read-only summary of DW1 Digimon assets (MMD/TMD/anim tables and ALLTIM.TIM slots) from a dumpsxiso extract; prints stats, writes nothing.
import struct
import sys
from collections import Counter
from pathlib import Path

SLOT = 0x4800


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def tim_info(b, o=0):
    """Parse a TIM header at offset o: returns dict with pmode, clut rect, image rect (w in halfwords)."""
    magic, flags = struct.unpack_from("<II", b, o)
    if magic != 0x10:
        return None
    info = {"pmode": flags & 7, "has_clut": bool(flags & 8)}
    p = o + 8
    if info["has_clut"]:
        ln, x, y, w, h = struct.unpack_from("<IHHHH", b, p)
        info["clut"] = (x, y, w, h)
        p += ln
    ln, x, y, w, h = struct.unpack_from("<IHHHH", b, p)
    info["img"] = (x, y, w, h)
    info["end"] = p + ln - o
    return info


def tmd_info(b, base):
    """Summarize a Sony TMD at offset base (FIXP=0: object offsets relative to the object table)."""
    tid, flags, nobj = struct.unpack_from("<III", b, base)
    objs = base + 12
    modes, cbas, tsbs = Counter(), Counter(), Counter()
    umin = vmin = 255
    umax = vmax = 0
    verts = prims = 0
    max_verts = 0
    for i in range(nobj):
        vt, nv, nt, nn, pt, npr, scale = struct.unpack_from("<IIIIIIi", b, objs + i * 28)
        verts += nv
        max_verts = max(max_verts, nv)
        p = objs + pt
        for _ in range(npr):
            olen, ilen, flag, mode = struct.unpack_from("<BBBB", b, p)
            modes[mode] += 1
            if mode & 4:  # textured
                quad = bool(mode & 8)
                uvs = [(b[p + 4], b[p + 5]), (b[p + 8], b[p + 9]), (b[p + 12], b[p + 13])]
                if quad:
                    uvs.append((b[p + 16], b[p + 17]))
                cbas[struct.unpack_from("<H", b, p + 6)[0]] += 1
                tsbs[struct.unpack_from("<H", b, p + 10)[0]] += 1
                for u, v in uvs:
                    umin, umax, vmin, vmax = min(umin, u), max(umax, u), min(vmin, v), max(vmax, v)
            prims += 1
            p += 4 + ilen * 4
    return {"id": tid, "flags": flags, "nobj": nobj, "verts": verts, "max_verts_obj": max_verts,
            "prims": prims, "modes": modes, "cbas": cbas, "tsbs": tsbs, "uv": (umin, umax, vmin, vmax)}


def anim_info(b, base, end):
    """Anim table: u32 offsets relative to table start; the smallest non-zero offset bounds the table."""
    first = (end - base) // 4
    i = 0
    while i < first:  # stop once we reach the earliest animation's data
        o = u32(b, base + 4 * i)
        if o:
            first = min(first, o // 4)
        i += 1
    offs = [u32(b, base + 4 * i) for i in range(first)]
    present = [i for i, o in enumerate(offs) if o]
    heads = {i: struct.unpack_from("<H", b, base + offs[i])[0] for i in present}
    return {"slots": first, "present": present,
            "scaled": [i for i, h in heads.items() if h & 0x8000],
            "frames": {i: h & 0x7FFF for i, h in heads.items()}}


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: python dw1_probe.py <disks/us dir> [NAME TYPE]   e.g. ... AGUM 3")
    disk = Path(sys.argv[1])
    alltim = (disk / "CHDAT" / "ALLTIM.TIM").read_bytes()

    # Every MMD on the disc: budget numbers.
    rows = []
    for f in sorted(disk.glob("CHDAT/MMD*/*.MMD")):
        b = f.read_bytes()
        t = tmd_info(b, u32(b, 0))
        rows.append((f.name, len(b), t["nobj"], t["verts"], t["prims"], t["max_verts_obj"], t["uv"], t["flags"],
                     set(t["modes"])))
    print(f"MMD files: {len(rows)}")
    for key, idx in (("size", 1), ("objects", 2), ("verts", 3), ("prims", 4), ("max verts/object", 5)):
        top = max(rows, key=lambda r: r[idx])
        print(f"  max {key:17s} {top[idx]:>7}  ({top[0]})")
    print("  TMD flags seen:", sorted({r[7] for r in rows}))
    print("  prim modes seen:", sorted({hex(m) for r in rows for m in r[8]}))
    print("  UV extent over all: u %d..%d, v %d..%d" % (
        min(r[6][0] for r in rows), max(r[6][1] for r in rows), min(r[6][2] for r in rows), max(r[6][3] for r in rows)))

    # Every ALLTIM slot header.
    kinds = Counter()
    for t in range(len(alltim) // SLOT):
        ti = tim_info(alltim, t * SLOT)
        kinds["empty" if ti is None else (ti["pmode"], ti.get("clut"), ti["img"][2:], ti["end"])] += 1
    print(f"ALLTIM slots: {len(alltim) // SLOT}")
    for k, n in kinds.most_common(8):
        print(f"  {n:3d} x  (pmode, clut x/y/w/h, img w/h, tim bytes) = {k}")

    if len(sys.argv) >= 4:
        name, typ = sys.argv[2].upper(), int(sys.argv[3])
        b = (disk / "CHDAT" / f"MMD{typ // 30}" / f"{name}.MMD").read_bytes()
        t = tmd_info(b, u32(b, 0))
        a = anim_info(b, u32(b, 4), len(b))
        ti = tim_info(alltim, typ * SLOT)
        print(f"--- {name} (type {typ}): MMD {len(b)} B, tmd@{u32(b, 0):#x}, anim@{u32(b, 4):#x}")
        print(f"  TMD id={t['id']:#x} flags={t['flags']} nobj={t['nobj']} verts={t['verts']} prims={t['prims']}")
        print(f"  modes={dict(t['modes'])}")
        print(f"  CBAs={ {hex(k): v for k, v in t['cbas'].items()} }")
        print(f"  TSBs={ {hex(k): v for k, v in t['tsbs'].items()} }  uv u{t['uv'][0]}..{t['uv'][1]} v{t['uv'][2]}..{t['uv'][3]}")
        print(f"  anim slots={a['slots']} present={len(a['present'])} scaled={a['scaled']}")
        print(f"  frames={a['frames']}")
        print(f"  TIM slot: {ti}")


if __name__ == "__main__":
    main()
