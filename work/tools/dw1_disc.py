# DW1 disc helpers: rewrite a dumpsxiso XML with file replacements, and verify a raw image's file layout against FILE_OFFSET_TABLE.
import os
import re
import struct
import sys
from pathlib import Path

RAW = 2352


def make_xml(src_xml, out_xml, replacements, additions=None, relocations=None):
    """Copy src_xml with every source/license path made absolute; ISO paths in `replacements` get new sources.
    `additions` {ROOTNAME: file} are appended as new root files just before the trailing 150-sector dummy,
    so every existing file keeps its LBA."""
    src_xml = Path(src_xml).resolve()
    base = src_xml.parent
    text = src_xml.read_text(encoding="utf-8")
    used = set()

    def fix(m):
        attr, rel = m.group(1), m.group(2)
        key = rel.lstrip("./")
        if key in replacements:
            used.add(key)
            new = Path(replacements[key]).resolve()
            st = (base / rel).stat()  # mkpsxiso stamps the source mtime into the directory record
            os.utime(new, (st.st_atime, st.st_mtime))
            return f'{attr}="{new}"'
        return f'{attr}="{(base / rel).resolve()}"'

    text = re.sub(r'\b(source|file)="([^"]+)"', fix, text)
    missing = set(replacements) - used
    if missing:
        raise SystemExit(f"not in the XML: {sorted(missing)}")
    tail_files = dict(additions or {})
    for key, new in (relocations or {}).items():
        # Leave a same-sized dummy where the file was (nothing after it moves), and append the file at the end.
        orig = base / key
        m = re.search(rf'<file name="{re.escape(Path(key).name)}" source="{re.escape(str(orig.resolve()))}"[^>]*/>', text)
        if not m:
            raise SystemExit(f"not in the XML: {key}")
        sectors = (orig.stat().st_size + 2047) // 2048
        text = text[:m.start()] + f'<dummy sectors="{sectors}" type="0"/>' + text[m.end():]
        if "/" in key:
            raise SystemExit("relocation supports root files only")
        new = Path(new).resolve()
        st = orig.stat()
        os.utime(new, (st.st_atime, st.st_mtime))
        tail_files[Path(key).name] = new
    if tail_files:
        tail = text.rfind('<dummy sectors="150"')
        if tail < 0:
            raise SystemExit("no trailing dummy in the XML")
        indent = text[text.rfind("\n", 0, tail) + 1:tail]
        new = "".join(f'<file name="{n}" source="{Path(p).resolve()}" type="data"/>\n{indent}' for n, p in tail_files.items())
        text = text[:tail] + new + text[tail:]
    Path(out_xml).write_text(text, encoding="utf-8")


def read_sector(f, lba):
    f.seek(lba * RAW)
    s = f.read(RAW)
    return s[24:24 + 2048]  # Mode 2 Form 1 user data


def iso_files(image, by_path=False):
    """{name: (lba, size, path)} for every file in the image's ISO9660 tree (names without ;1); by_path: keyed by
    the path instead, so files with the same name in different directories are all there."""
    out = {}
    with open(image, "rb") as f:
        pvd = read_sector(f, 16)
        if pvd[1:6] != b"CD001":
            raise SystemExit(f"{image}: no ISO9660 volume descriptor at sector 16")
        root_lba, root_size = struct.unpack_from("<I", pvd, 156 + 2)[0], struct.unpack_from("<I", pvd, 156 + 10)[0]

        def walk(lba, size, prefix):
            data = b"".join(read_sector(f, lba + i) for i in range((size + 2047) // 2048))
            p = 0
            while p < len(data):
                ln = data[p]
                if ln == 0:  # records never cross sectors: skip to the next one
                    p = (p // 2048 + 1) * 2048
                    continue
                ext, sz, flags, nl = struct.unpack_from("<I", data, p + 2)[0], struct.unpack_from("<I", data, p + 10)[0], data[p + 25], data[p + 32]
                name = data[p + 33:p + 33 + nl]
                if name not in (b"\0", b"\1"):
                    name = name.decode("ascii").split(";")[0]
                    if flags & 2:
                        walk(ext, sz, prefix + name + "/")
                    else:
                        out.setdefault(prefix + name if by_path else name, (ext, sz, prefix + name))
                p += ln

        walk(root_lba, root_size, "")
    return out


def file_table(dw1_root):
    c = (Path(dw1_root) / "src/main/file_table_us.c").read_text(encoding="utf-8")
    return [(int(s, 16), int(z, 16), n) for s, z, n in re.findall(r'\{\s*(0x[0-9a-f]+),\s*(0x[0-9a-f]+),\s*"([^"]+)"\s*\}', c)]


# Retail quirks, identical on the original disc: a leftover PSX.EXE entry with no file, and the size-0 terminator.
EXPECTED_ABSENT = {"PSX.EXE", "NULL"}
CONTAINERS = {"DW12.BIN", "DW12NPC.BIN"}  # dw12 packs new files here; table entries point inside it (no ISO directory entry each)


def exe_file_table(image, dw1_root):
    """FILE_OFFSET_TABLE as stored in the image's own SLUS_010.32: [(sector, size, name)] up to the size-0 terminator."""
    lba, size, _ = iso_files(image)["SLUS_010.32"]
    with open(image, "rb") as f:
        exe = b"".join(read_sector(f, lba + i) for i in range((size + 2047) // 2048))[:size]
    t_addr = struct.unpack_from("<I", exe, 0x18)[0]
    off = lambda a: a - t_addr + 0x800  # noqa: E731
    # Find the table by its first row {0x17, 0x44, "SYSTEM.CNF"}: a grown exe moves it away from the retail address.
    p = -1
    while True:
        p = exe.find(struct.pack("<II", 0x17, 0x44), p + 1)
        if p < 0:
            raise SystemExit("FILE_OFFSET_TABLE not found in the exe")
        ptr = struct.unpack_from("<I", exe, p + 8)[0]
        if 0 <= off(ptr) < len(exe) and exe[off(ptr):off(ptr) + 11] == b"SYSTEM.CNF\x00":
            break
    out = []
    while True:
        sector, sz, name_ptr = struct.unpack_from("<III", exe, p)
        name = exe[off(name_ptr):exe.index(b"\x00", off(name_ptr))].decode("ascii")
        out.append((sector, sz, name))
        if sz == 0:
            return out
        p += 12


def verify(image, dw1_root):
    """Check every FILE_OFFSET_TABLE entry (read from the image's exe) against the ISO file at that sector."""
    iso, table = iso_files(image), exe_file_table(image, dw1_root)
    by_lba = {lba: (name, sz, path) for name, (lba, sz, path) in iso.items()}
    bad, ok, notes, moved = [], 0, [], []
    for sector, size, name in table:
        if name in EXPECTED_ABSENT and name not in iso:
            notes.append(name)
            continue
        if sector not in by_lba or (by_lba[sector][0] in CONTAINERS and name not in CONTAINERS):
            box = next(((n, lba, sz) for n, (lba, sz, _) in iso.items()
                        if n in CONTAINERS and lba <= sector and (sector - lba) * 2048 + size <= sz), None)
            if box:
                moved.append(f"{name} -> {box[0]}+{(sector - box[1]) * 2048:#x}")
            else:
                bad.append(f"{name}: table sector {sector:#x} is not the start of any file")
            continue
        iso_name, sz, path = by_lba[sector]
        raw_ok = name.endswith(".STR") and size == (sz // 2048) * 2336  # movies: table holds raw 2336-byte size
        if sz != size and not raw_ok:
            bad.append(f"{name}: table size {size:#x} != {path} size {sz:#x}")
        elif iso_name != name:
            moved.append(f"{name} -> {path}")
        else:
            ok += 1
    print(f"FILE_OFFSET_TABLE (from the image's exe): {ok}/{len(table)} entries match their own file"
          + (f"; relocated: {', '.join(moved)}" if moved else "")
          + f"; expected retail quirks: {', '.join(notes) or 'none'}; problems: {len(bad)}")
    for b in bad[:20]:
        print("  " + b)
    return not bad


def diff(orig, new):
    """Report which files (and sector ranges inside them) differ between two raw images of the same length."""
    files = sorted((lba, (sz + 2047) // 2048, path) for lba, sz, path in iso_files(orig).values())
    changed = {}
    with open(orig, "rb") as fa, open(new, "rb") as fb:
        lba = 0
        while True:
            x, y = fa.read(RAW * 1024), fb.read(RAW * 1024)
            if not x and not y:
                break
            if len(x) != len(y):  # images of different length: compare the common part, count the rest
                extra = (max(len(x), len(y)) - min(len(x), len(y))) // RAW
                changed.setdefault(f"(sectors only in the {'new' if len(y) > len(x) else 'original'} image)", []).append(extra)
                x, y = x[:min(len(x), len(y))], y[:min(len(x), len(y))]
            if x != y:
                for i in range(max(len(x), len(y)) // RAW):
                    if x[i * RAW:(i + 1) * RAW] != y[i * RAW:(i + 1) * RAW]:
                        s = lba + i
                        hit = next(((f0, p) for f0, n, p in files if f0 <= s < f0 + max(n, 1)), None)
                        if hit:
                            changed.setdefault(hit[1], []).append(s - hit[0])
                        else:  # system area, volume descriptors or directory records
                            changed.setdefault("(outside files: absolute LBAs)", []).append(s)
            lba += 1024
    if not changed:
        print("images are identical")
    for path, secs in changed.items():
        print(f"{path}: {len(secs)} sector(s) differ, file-relative sectors {secs[:12]}{' ...' if len(secs) > 12 else ''}")
    return changed


def main():
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "xml":
        reps = dict(r.split("=", 1) for r in a[3:] if not r.startswith(("+", "MOVE:")))
        adds = dict(r[1:].split("=", 1) for r in a[3:] if r.startswith("+"))
        moves = dict(r[5:].split("=", 1) for r in a[3:] if r.startswith("MOVE:"))
        make_xml(a[1], a[2], reps, adds, moves)
    elif len(a) == 3 and a[0] == "verify":
        sys.exit(0 if verify(a[1], a[2]) else 1)
    elif len(a) == 3 and a[0] == "diff":
        diff(a[1], a[2])
    else:
        sys.exit("usage: dw1_disc.py xml <src.xml> <out.xml> [ISO/PATH=new_file ...]\n"
                 "       dw1_disc.py verify <image.bin> <dw1 decomp root>\n"
                 "       dw1_disc.py diff <original.bin> <new.bin>")


if __name__ == "__main__":
    main()
