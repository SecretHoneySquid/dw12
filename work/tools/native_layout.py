# PS1 memory layout for the native DW1 build: places every game variable at its PS1 address (main's inside Ps1_Ram, which is the PS1's own 0x80000000, each overlay's in its own window) so out-of-bounds reads and writes hit the same neighbours as on the PS1. Used by native_build.py.
import re
import struct
import subprocess
from pathlib import Path

OBJDUMP, OBJCOPY = "i686-w64-mingw32-objdump", "i686-w64-mingw32-objcopy"
MAIN_SECTIONS = {".header", ".main", ".sbss", ".bss"}
SECTION = re.compile(r"^\s*\d+\s+(\.(?:data|bss|rdata)\$(\S+))\s+([0-9a-f]+)\s.*?2\*\*(\d+)\s*$", re.M)


def read_elf(path):
    """PS1 ELF -> ({name: (addr, size, section, is_global)}, {section: (addr, size)}, symbols by name for NOTYPE)."""
    d = Path(path).read_bytes()
    shoff, = struct.unpack_from("<I", d, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 0x2E)
    secs = [struct.unpack_from("<IIIIIIIIII", d, shoff + i * shentsize) for i in range(shnum)]
    shstr = secs[shstrndx]

    def sname(off, strsec):
        start = strsec[4] + off
        return d[start:d.index(b"\0", start)].decode("latin-1")

    names = [sname(s[0], shstr) for s in secs]
    sections = {names[i]: (s[3], s[5]) for i, s in enumerate(secs) if s[3]}
    symtab = next(s for s in secs if s[1] == 2)
    strtab = secs[symtab[6]]
    objects, plain = {}, {}
    for k in range(symtab[5] // 16):
        st_name, value, size, info, other, shndx = struct.unpack_from("<IIIBBH", d, symtab[4] + k * 16)
        name = sname(st_name, strtab)
        typ, bind = info & 15, info >> 4
        if typ == 1 and 0 < shndx < len(names) and not name.startswith("@"):   # STT_OBJECT, named
            if name in objects and bind != 1:
                continue   # a global wins over a local of the same name
            objects[name] = (value, size, names[shndx], bind == 1)
        elif typ == 0:
            plain[name] = value
    return objects, sections, plain


def native_sections(obj):
    """[(section name, variable name, size, alignment)] of an object's per-variable data sections."""
    out = subprocess.run([OBJDUMP, "-h", str(obj)], capture_output=True, text=True).stdout
    return [(m.group(1), m.group(2), int(m.group(3), 16), 1 << int(m.group(4))) for m in SECTION.finditer(out)]


def region_of(section):
    return "main" if section in MAIN_SECTIONS else section.lstrip(".").lower()


def plan(objs, elf_path):
    """Placements {region: [(offset, size, obj, section, name)]}, renames {obj: [(old, new)]}, report lines."""
    objects, sections, plain = read_elf(elf_path)
    bases = {region_of(s): a for s, (a, _) in sections.items() if region_of(s) != "main"}
    candidates, report = {}, []
    for obj in objs:
        for sec, name, size, align in native_sections(obj):
            if name not in objects:
                continue
            addr, ps1_size, ps1_sec, _ = objects[name]
            region = region_of(ps1_sec)
            # PE sections are padded to 4 bytes: only a larger padded size is a real difference (jmp_buf)
            if size > (ps1_size + 3) & ~3:
                report.append(f"{name}: native {size:#x} bytes > PS1 {ps1_size:#x}, kept out of the layout")
                continue
            off = addr - 0x80000000 if region == "main" else addr - bases[region]
            if off % align:
                report.append(f"{name}: PS1 offset {off:#x} not {align}-aligned like its section, kept out")
                continue
            candidates.setdefault(region, []).append((off, size, obj, sec, name, ps1_size))
    placed, renames = {}, {}
    for region, items in candidates.items():
        items.sort()
        kept = []
        for item in items:
            # packed small variables can collide through the padding: keep the larger (buffers matter most)
            if kept and item[0] < kept[-1][0] + kept[-1][1]:
                loser = item if item[5] <= kept[-1][5] else kept.pop()
                report.append(f"{loser[4]}: shares 4 bytes with a neighbour at {region}+{loser[0]:#x}, kept out")
                if loser is item:
                    continue
                if kept and item[0] < kept[-1][0] + kept[-1][1]:
                    report.append(f"{item[4]}: overlaps at {region}+{item[0]:#x}, kept out")
                    continue
            kept.append(item)
        for off, size, obj, sec, name, _ in kept:
            new = f".ps1{region}${name}"
            placed.setdefault(region, []).append((off, size, obj, new, name))
            renames.setdefault(obj, []).append((sec, new))
    sizes = {region_of(s): sz for s, (_, sz) in sections.items() if region_of(s) != "main"}
    return placed, renames, report, bases, sizes, plain.get("main_BSS_END")


def rename(obj, pairs, out_obj):
    args = [OBJCOPY]
    for old, new in pairs:
        args += ["--rename-section", f"{old}={new}"]
    subprocess.run(args + [str(obj), str(out_obj)], check=True)


PS1_RAM_START = 0x1000    # Ps1_Ram[0..0xFFF] is the PE header page; the game's RAM starts at 0x80010000 anyway
CODE_START = 0x200000     # the rest of the image follows the PS1's 2 MB


def linker_script(placed, sizes, default):
    """ld's default PE script (`ld --verbose`) with the PS1's RAM at the image base: Ps1_Ram is
    __image_base__ (the PS1's 0x80000000), .ps1main holds main's variables at their PS1 addresses,
    the default sections follow from base + 2 MB, and one .ps1<overlay> window per overlay follows .bss."""
    text = re.search(r"^[ \t]*\.text[ \t]+__image_base__[^\n]*:[ \t]*$", default, re.M)
    if text is None:
        raise SystemExit("ld's default script has no .text line to move")
    main = ["  _Ps1_Ram = __image_base__;", f"  .ps1main __image_base__ + {PS1_RAM_START:#x} :", "  {"]
    for off, size, obj, sec, name in placed.get("main", []):
        main.append(f"    . = {off - PS1_RAM_START:#x}; *({sec})")
    main += [f"    . = {0x200000 - PS1_RAM_START:#x};", "  }", f"  .text __image_base__ + {CODE_START:#x} :"]
    script = default[:text.start()] + "\n".join(main) + default[text.end():]
    windows = []
    regions = ["main"] + sorted(r for r in placed if r != "main")
    for region in regions[1:]:
        windows += [f"  .ps1{region} BLOCK(__section_alignment__) :", "  {", f"    _Ps1_Ovl_{region} = .;"]
        windows += [f"    . = {off:#x}; *({sec})" for off, size, obj, sec, name in placed[region]]
        windows += [f"    . = {(sizes[region] + 15) & ~15:#x};", f"    _Ps1_Ovl_{region}_end = .;", "  }"]
    bss = re.search(r"^[ \t]*\.bss BLOCK\(__section_alignment__\) :\s*\{[^}]*\}[ \t]*\n", script, re.M)
    if bss is None:
        raise SystemExit("ld's default script has no .bss block to follow")
    script = script[:bss.end()] + "\n".join(windows) + "\n" + script[bss.end():]
    return script, regions
