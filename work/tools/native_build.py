# Build DW1 natively for Windows with the WSL MinGW i686 gcc: stage the decomp sources (plus an optional mod diff), apply the native source fixes, compile against work/native/sdk, link one exe and check its DLL imports.
#   wsl -d Ubuntu-24.04 -- python3 /mnt/c/Users/Bouncy/Desktop/projekt/dw12/work/tools/native_build.py
#       [--patch work/patches/NAME.diff] [--name NAME] [-j 16] [--compile-only] [--only REGEX] [-v]
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import native_layout as L  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DW1 = REPO / "work/dw1"
NATIVE = REPO / "work/native"
SDK = NATIVE / "sdk"
HOST = NATIVE / "host"
SDL = REPO / "work/ext/sdl3/SDL3-3.4.18/i686-w64-mingw32"
PSYQ_INCLUDE = DW1 / "external/psyq_headers/mw_lib41/include"
CC, OBJCOPY, OBJDUMP = "i686-w64-mingw32-gcc", "i686-w64-mingw32-objcopy", "i686-w64-mingw32-objdump"
LD = "i686-w64-mingw32-ld"
# The image starts at the PS1's own RAM address (sdk/include/dw1_native.h): Ps1_Ram is 0x80000000, so PS1
# addresses are native pointers and pointers have the PS1's sign (a large-address-aware 32-bit exe). A
# 24-bit GPU packet link needs every global in one 16 MB window: no ASLR, an image smaller than 16 MB.
IMAGE_BASE = 0x80000000
NETWORK_DLLS = {"ws2_32.dll", "wsock32.dll", "winhttp.dll", "wininet.dll", "urlmon.dll", "dnsapi.dll", "iphlpapi.dll",
                "mswsock.dll", "netapi32.dll", "httpapi.dll", "winsock.dll"}
STAGED = ["src", "include", "text", "tools/gen_text.py", "config/us/overlay.ld", "mk/version/us.mk"]
SKIPPED = {"src/main/_psstart.c"}   # the PS1 C runtime start (MIPS assembly); host/main.c replaces it

COMMON_FLAGS = ["-g", "-fno-omit-frame-pointer", "-fno-strict-aliasing", "-fwrapv", "-fno-common", "-mno-ms-bitfields",
                "-mpreferred-stack-boundary=4", "-fmax-errors=0", "-fno-diagnostics-show-caret"]
GAME_FLAGS = COMMON_FLAGS + [
    "-std=gnu11", "-O1", "-finput-charset=UTF-8", "-fexec-charset=CP932",
    "-fdata-sections", "-malign-data=abi",   # one section per variable, PS1 alignment: native_layout.py
    "-DLANGUAGE_C", "-D_LANGUAGE_C", "-DVERSION_US", "-include", "dw1_native.h",
    "-Wall", "-Wno-unused-variable", "-Wno-unused-but-set-variable", "-Wno-missing-braces", "-Wno-unused-function",
    "-Wno-pointer-sign", "-Wno-parentheses", "-Wno-char-subscripts", "-Wno-builtin-declaration-mismatch",
    "-Wno-unknown-pragmas", "-Wno-unused-label", "-Wno-unused-value", "-Wno-maybe-uninitialized",
    "-Werror=implicit-function-declaration"]
NATIVE_FLAGS = COMMON_FLAGS + ["-std=gnu11", "-O2", "-Wall", "-DDW1_NATIVE_SDK"]

# Native source fixes: fixed PS1 RAM addresses become arena addresses. The masks 0x80000000 are not addresses.
ADDRESS_CAST = re.compile(r"\(\(\s*([A-Za-z_][\w \t]*?\*+)\s*\)\s*(0x80(?!000000)[0-9a-fA-F]{6})\s*\)")
ADDRESS_DEFINE = re.compile(r"^(#define[ \t]+\w+[ \t]+)(0x80(?!000000)[0-9a-fA-F]{6})[ \t]*$", re.M)
# (file, old, new): exact text fixes; each old text must occur exactly once in the staged file.
EXACT_FIXES = [
    ("src/main/game_menu.c", "int32_t strlen(char *s);\n", ""),   # the host <string.h> declares it
    # an overlay load restores the overlay's variables, as the PS1's file read over its area does
    ("src/main/utils2.c", "\tuint8_t *nv;\n\n\tif (!isAsync) {\n",
     "\tuint8_t *nv;\n\n\tPs1_OverlayLoad(REL_BIN_FILES[lib - 1]);\n\tif (!isAsync) {\n"),
    # movies can be skipped (--no-movies: test runs keep their timing)
    ("src/main/utils2.c", "\tMOV_playMovie(movieId);\n", "\tif (Host_MoviesOn())\n\t\tMOV_playMovie(movieId);\n"),
    # getEFEDATEntry is declared void, and its callers read the CdlLOC pointer CdIntToPos leaves in the
    # return register (into its own dead stack frame); return that pointer, to a static
    ("src/main/efe.c", "void getEFEDATEntry();\n", "CdlLOC *getEFEDATEntry();\n"),
    ("src/main/efe.c", "void getEFEDATEntry(int32_t id)\n{\n\tint32_t sector;\n\tCdlLOC loc;\n",
     "CdlLOC *getEFEDATEntry(int32_t id)\n{\n\tint32_t sector;\n\tstatic CdlLOC loc;\n"),
    ("src/main/efe.c", "\tCdIntToPos(sector, &loc);\n", "\treturn CdIntToPos(sector, &loc);\n"),
    # flipTextboxPage ends without a return after it flips: the PS1 then returns the caller's v0, in every
    # caller a box pointer or the menu tick's own address (tickUIBox calls through v0), so the menus count the
    # flip frame as busy, and tickItemKeeperWindow (which tests for 1) does not. 2 gives those same decisions.
    ("src/main/script_common.c", "\tentry->flipCount++;\n\tentry->pageReady = 0;\n}\n",
     "\tentry->flipCount++;\n\tentry->pageReady = 0;\n\treturn 2;\n}\n"),
    # test trace of the battle effect interpreter (work/native/game, DW1_EFE_LOG)
    ("src/btl/battle_effect.c", "\tEFE_SCRIPT_PTR = (int16_t *)script;\n",
     "\tEFE_SCRIPT_PTR = (int16_t *)script;\n\tNative_TraceEFE(EFE_SCRIPT_PTR, -1);\n"),
    ("src/btl/battle_effect.c", "\t\tEFE_SCRIPT_CURRENT_VALUE = **(int16_t **)&EFE_SCRIPT_PTR;\n",
     "\t\tEFE_SCRIPT_CURRENT_VALUE = **(int16_t **)&EFE_SCRIPT_PTR;\n"
     "\t\tNative_TraceEFE(EFE_SCRIPT_PTR, EFE_SCRIPT_CURRENT_VALUE);\n"),
    # test trace of the map script interpreter: each op, each IF condition (work/native/game, DW1_SCRIPT_LOG)
    ("src/main/script_interp.c", "\t\top = *SCRIPT_POINTER++;\n",
     "\t\top = *SCRIPT_POINTER++;\n\t\tNative_TraceScript(ACTIVE_SCRIPT, SCRIPT_POINTER - 1);\n"),
    ("src/main/script_interp.c", "\t\tif (condOp & 0x80) {\n",
     "\t\tNative_TraceScriptCond(condOp, cond);\n\t\tif (condOp & 0x80) {\n"),
    # test log of the battle's tech effects once loaded (work/native/game, DW1_BTL_LOG)
    ("src/main/btl.c", "\thandleBattleIdle(&PARTNER_ENTITY.digimonEntity,\n\t\t\t &PARTNER_ENTITY.digimonEntity.stats, 0);\n"
     "\tGAME_STATE = 2;\n",
     "\tNative_LogBattleLoad(LOAD_EFE_STATE, moveList, efeList);\n\thandleBattleIdle(&PARTNER_ENTITY.digimonEntity,\n"
     "\t\t\t &PARTNER_ENTITY.digimonEntity.stats, 0);\n\tGAME_STATE = 2;\n"),
]


def log(msg):
    print(msg, flush=True)


def units(mk_text):
    """{UNIT: [c files]} from the *_C_SRC lists of mk/version/us.mk."""
    out, lines, i = {}, mk_text.splitlines(), 0
    while i < len(lines):
        m = re.match(r"^(\w+)_C_SRC\s*:=", lines[i])
        if m:
            files = []
            while lines[i].rstrip().endswith("\\"):
                i += 1
                f = lines[i].strip().rstrip("\\").strip()
                if f:
                    files.append(f)
            out[m.group(1)] = files
        i += 1
    return out


def overlay_bases(ld_text):
    """{overlay name: PS1 load address} from config/us/overlay.ld."""
    return {name.lower(): int(addr, 16) for addr, name in
            re.findall(r"OVERLAY\s+(0x[0-9A-Fa-f]+)\s*:\s*NOCROSSREFS\s*\{\s*\.(\w+)\s*\{", ld_text)}


def apply_fixes(root):
    """Rewrite fixed PS1 RAM addresses in the staged sources; returns the list of changes."""
    changes = []
    for p in sorted((root / "src").rglob("*.[ch]")) + sorted((root / "include").rglob("*.h")):
        text = p.read_text(encoding="utf-8", errors="surrogateescape")
        new = ADDRESS_CAST.sub(lambda m: f"(({m.group(1)})PS1_RAM({m.group(2)}))", text)
        new = ADDRESS_DEFINE.sub(lambda m: f"{m.group(1)}((uintptr_t)PS1_RAM({m.group(2)}))", new)
        if new != text:
            n = sum(1 for a, b in zip(text.splitlines(), new.splitlines()) if a != b)
            changes.append(f"{p.relative_to(root)}: {n} line(s)")
            p.write_text(new, encoding="utf-8", errors="surrogateescape")
    for rel, old, new in EXACT_FIXES:
        p = root / rel
        text = p.read_text(encoding="utf-8", errors="surrogateescape")
        if text.count(old) != 1:
            sys.exit(f"native fix for {rel} expects its text once, found {text.count(old)}: {old!r}")
        p.write_text(text.replace(old, new), encoding="utf-8", errors="surrogateescape")
        changes.append(f"{rel}: exact fix")
    return changes


def sync(src_root, dst_root):
    """Copy src_root over dst_root, writing only files whose bytes changed (keeps mtimes for incremental builds)."""
    seen, changed = set(), 0
    for p in src_root.rglob("*"):
        if p.is_file():
            rel = p.relative_to(src_root)
            seen.add(rel)
            d, data = dst_root / rel, p.read_bytes()
            if not d.exists() or d.read_bytes() != data:
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_bytes(data)
                changed += 1
    if dst_root.exists():
        for d in list(dst_root.rglob("*")):
            if d.is_file() and d.relative_to(dst_root) not in seen:
                d.unlink()
    return changed


def stage(out, patch, jobs):
    tmp = Path(tempfile.mkdtemp(prefix="dw1native-"))
    try:
        tar = subprocess.run(["git", "-C", str(DW1), "archive", "--format=tar", "HEAD"] + STAGED,
                             capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(tmp, filter="data")
        if patch:
            r = subprocess.run(["patch", "-p1", "-s", "--no-backup-if-mismatch", "-d", str(tmp), "-i", str(patch)],
                               capture_output=True, text=True)
            if r.returncode:
                sys.exit(f"{patch} does not apply:\n{r.stdout}{r.stderr}")
        yamls = sorted(p for p in (tmp / "text").rglob("*.yaml") if len(p.relative_to(tmp / "text").parts) >= 2)

        def gen(y):
            dst = Path("build/us/psx/generated/text") / y.relative_to(tmp / "text").with_suffix(".h")
            (tmp / dst).parent.mkdir(parents=True, exist_ok=True)
            return y, subprocess.run([sys.executable, "tools/gen_text.py", "us", str(y.relative_to(tmp)), str(dst)],
                                     cwd=tmp, capture_output=True, text=True)
        with ThreadPoolExecutor(jobs) as ex:
            for y, r in ex.map(gen, yamls):
                if r.returncode:
                    sys.exit(f"gen_text failed for {y.relative_to(tmp)}:\n{r.stdout}{r.stderr}")
        changes = apply_fixes(tmp)
        n = sync(tmp, out / "src")
        log(f"staged {'clean decomp' if not patch else patch.name}: {len(yamls)} text headers, "
            f"{len(changes)} files with fixed addresses rewritten, {n} files changed since the last build")
        for c in changes:
            log(f"  address fix: {c}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# SDK data tables the native SDK reads (retail Psy-Q tables inside DW1; generated from the decomp's local asm, never
# committed): (asm file under DW1/asm/us, label, C name).
PSYQ_TABLES = [("main/data/psyq/libgte.data.s", "rsin_tbl", "Psyq_rsin_tbl"),
               ("main/data/psyq/libgte.data.s", "rcossin_tbl", "Psyq_rcossin_tbl"),
               ("main/data/psyq/libgte.data.s", "ratan_tbl", "Psyq_ratan_tbl"),
               ("main/data/psyq/libgte.data.s", "SQRT", "Psyq_SQRT")]
DATA_DIRECTIVE = re.compile(r"^\s*(?:/\*.*?\*/)?\s*\.(word|short|half|byte)\s+(.+?)\s*$")


def asm_label_bytes(path, label):
    """The bytes of one data label in a spimdisasm .s file (.word / .short / .byte with numeric values)."""
    out, inside = bytearray(), False
    for line in Path(path).read_text(errors="replace").splitlines():
        s = line.strip()
        if re.match(rf"^dlabel(?:_section)?\s+{label}$", s):
            inside = True
            continue
        if inside and re.match(rf"^enddlabel(?:_section)?\s+{label}$", s):
            return bytes(out)
        if inside:
            m = DATA_DIRECTIVE.match(line)
            if m:
                size = {"word": 4, "short": 2, "half": 2, "byte": 1}[m.group(1)]
                for v in m.group(2).split(","):
                    out += (int(v.strip(), 0) & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
    sys.exit(f"label {label} not found in {path}")


def gen_tables(out):
    """out/gen/psyq_tables.c from the decomp's asm (written only when it changes)."""
    lines = ["/* Generated by native_build.py from the decomp's asm (retail Psy-Q tables). Not committed. */"]
    for rel, label, cname in PSYQ_TABLES:
        data = asm_label_bytes(DW1 / "asm/us" / rel, label)
        vals = [int.from_bytes(data[i:i + 2], "little", signed=True) for i in range(0, len(data) - 1, 2)]
        lines.append(f"const short {cname}[{len(vals)}] = {{")
        lines += ["    " + ", ".join(str(v) for v in vals[i:i + 16]) + "," for i in range(0, len(vals), 16)]
        lines.append("};")
    text = "\n".join(lines) + "\n"
    dst = out / "gen/psyq_tables.c"
    if not dst.exists() or dst.read_text() != text:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
    return dst


# Retail libraries translated to C (mips2c.py) against this build's ELF: (prefix, asm, data, externs).
# snd: DW1's libsnd + libspu. press: libpress, for DecDCTvlc2 (STR v3 frames) and DecDCTvlcBuild; its
# break_cnt word sits in the code file.
RETAIL = [
    ("snd", ["main/psyq/libsnd.s", "main/psyq/libspu.s"],
     ["main/data/psyq/libsnd.data.s", "main/data/psyq/libsnd.rodata.s", "main/data/psyq/libspu.data.s",
      "main/data/psyq/libspu.rodata.s"],
     ["printf", "InterruptCallback", "VSyncCallback", "EnterCriticalSection", "ExitCriticalSection", "SetRCnt",
      "ResetRCnt", "ResetCallback", "GetVideoMode", "TestEvent", "WaitEvent", "OpenEvent", "EnableEvent",
      "DisableEvent", "DeliverEvent", "DMACallback", "CloseEvent"]),
    ("press", ["main/psyq/libpress.s"],
     ["main/data/psyq/libpress.data.s", "main/data/psyq/libpress.rodata.s", "main/psyq/libpress.s"],
     ["printf", "DMACallback", "ResetCallback"]),
]


def gen_retail(out, elf, prefix, asm_files, data_files, externs):
    """out/gen/<prefix>_gen.c, rewritten only when the translation changes."""
    asm = DW1 / "asm/us"
    tmp = out / f"gen/{prefix}_gen.c.new"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(Path(__file__).parent / "mips2c.py"), str(tmp), str(elf), prefix]
    cmd += [str(asm / p) for p in asm_files]
    for p in data_files:
        cmd += ["--data", str(asm / p)]
    for e in externs:
        cmd += ["--extern", e]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit("mips2c failed:\n" + r.stdout + r.stderr)
    dst = out / f"gen/{prefix}_gen.c"
    if not dst.exists() or dst.read_bytes() != tmp.read_bytes():
        tmp.replace(dst)
    else:
        tmp.unlink()
    return dst


def deps_of(dfile):
    if not dfile.exists():
        return None
    text = dfile.read_text(errors="replace").replace("\\\n", " ")
    first = text.split("\n", 1)[0]
    return [Path(x) for x in first.split(":", 1)[1].split()] if ":" in first else []


def up_to_date(obj, src, dfile, cwd):
    if not obj.exists():
        return False
    deps = deps_of(dfile)
    if deps is None:
        return False
    t = obj.stat().st_mtime
    for d in [src] + deps:
        d = d if d.is_absolute() else cwd / d
        if not d.exists() or d.stat().st_mtime > t:
            return False
    return True


def compile_one(job):
    src, obj, flags, cwd = job
    dfile = obj.with_suffix(".d")
    if up_to_date(obj, cwd / src, dfile, cwd):
        return src, None, ""
    obj.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([CC, "-c"] + flags + ["-MMD", "-MF", str(dfile), "-o", str(obj), str(src)],
                       cwd=cwd, capture_output=True, text=True, errors="replace")
    return src, r.returncode, r.stderr


def main():
    a = sys.argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d   # noqa: E731
    patch = Path(opt("--patch")) if opt("--patch") else None
    if patch and not patch.is_absolute():
        patch = REPO / patch
    name = opt("--name", patch.stem if patch else "vanilla")
    jobs, only, verbose = int(opt("-j", "16")), opt("--only"), "-v" in a
    out = NATIVE / "build" / name
    t0 = time.time()
    stage(out, patch, jobs)
    srcdir = out / "src"
    unit_files = units((srcdir / "mk/version/us.mk").read_text())
    inc = ["-I", str(SDK / "include"), "-I", "include", "-I", "build/us/psx/generated", "-idirafter", str(PSYQ_INCLUDE)]
    jobs_list = []
    unit_files = {u: [f for f in files if f not in SKIPPED] for u, files in unit_files.items()}
    for unit, files in unit_files.items():
        for f in files:
            if only and not re.search(only, f):
                continue
            jobs_list.append((Path(f), out / "obj" / (f + ".o"), GAME_FLAGS + inc, srcdir))
    # native-only code that needs the game's headers (work/native/game)
    for f in sorted((NATIVE / "game").glob("*.c")):
        jobs_list.append((f, out / "obj/native/game" / (f.name + ".o"), GAME_FLAGS + inc, srcdir))
    native_inc = ["-I", str(SDK / "include"), "-I", str(SDK), "-I", str(HOST), "-I", str(SDL / "include"),
                  "-idirafter", str(PSYQ_INCLUDE)]
    for d in (SDK, HOST):
        for f in sorted(d.glob("*.c")):
            if only and not re.search(only, f.name):
                continue
            jobs_list.append((f, out / "obj/native" / d.name / (f.name + ".o"), NATIVE_FLAGS + native_inc, out))
    tables = gen_tables(out)
    jobs_list.append((tables, out / "obj/native/gen/psyq_tables.c.o", NATIVE_FLAGS, out))
    # the PS1 build of the same sources gives every variable's address (g3 builds use their own BUILD_DIR)
    elf = Path(opt("--ps1-elf", str(DW1 / ("build/us_g3/psx/mwcc" if name.startswith("g3") else "build/us/psx/mwcc")
                                    / "SLUS_010.32.elf")))
    for prefix, asm_files, data_files, externs in RETAIL:
        gen = gen_retail(out, elf, prefix, asm_files, data_files, externs)
        jobs_list.append((gen, out / f"obj/native/gen/{gen.name}.o", NATIVE_FLAGS + ["-I", str(SDK), "-w"], out))
    built = failed = 0
    errors, warn_count = {}, Counter()
    (out / "logs").mkdir(parents=True, exist_ok=True)
    stamp, flags_now = out / "flags.txt", "\n".join(GAME_FLAGS + NATIVE_FLAGS + inc + native_inc)
    if not stamp.exists() or stamp.read_text() != flags_now:
        shutil.rmtree(out / "obj", ignore_errors=True)   # compile flags changed: rebuild everything
        stamp.write_text(flags_now)
    with ThreadPoolExecutor(jobs) as ex:
        for src, rc, err in ex.map(compile_one, jobs_list):
            if rc is None:
                continue
            built += 1
            rel = src.relative_to(NATIVE) if src.is_relative_to(NATIVE) else src.name if src.is_absolute() else src
            logname = str(rel).replace("/", "__") + ".log"
            (out / "logs" / logname).write_text(err, encoding="utf-8")
            warn_count[str(src)] = err.count(": warning:")
            if rc:
                failed += 1
                errors[str(src)] = [l for l in err.splitlines() if ": error:" in l or "fatal error" in l]
    log(f"compiled {built} of {len(jobs_list)} files in {time.time() - t0:.1f} s; {failed} failed; "
        f"{sum(warn_count.values())} warnings")
    if errors:
        cats = Counter()
        for f, lines in errors.items():
            for l in lines:
                cats[re.sub(r"'[^']*'", "'X'", l.split("error: ", 1)[-1])[:100]] += 1
        log("errors by kind: " + "; ".join(f"{n}x {c}" for c, n in cats.most_common(15)))
        for f, lines in sorted(errors.items(), key=lambda kv: -len(kv[1]))[:30]:
            log(f"  {f}: {len(lines)} errors")
            for l in lines[:(40 if verbose else 3)]:
                log(f"      {l}")
        sys.exit(1)
    if "--compile-only" in a or only:
        return
    link(out, srcdir, unit_files, elf)


def layout(out, game_objs, elf):
    """Give every game variable its PS1 address (native_layout.py): renamed objects (.lo), a linker
    script and gen/ps1layout.c (overlay windows, heap bounds). Returns (objects, script)."""
    placed, renames, report, bases, sizes, bss_end = L.plan(game_objs, elf)
    verbose = subprocess.run([LD, "--verbose"], capture_output=True, text=True, check=True).stdout
    default = re.search(r"^={10,}\n(.*?)^={10,}", verbose, re.M | re.S).group(1)
    script, regions = L.linker_script(placed, sizes, default)
    (out / "ps1layout.ld").write_text(script)
    jobs = []
    for obj in game_objs:
        extra = ["--redefine-sym", "_main=_dw1_main"] if obj.name == "main.c.o" else []
        new = obj.with_suffix(".lo")
        pairs = renames.get(obj, [])
        jobs.append((obj, pairs, extra, new))

    def do(job):
        obj, pairs, extra, new = job
        args = [OBJCOPY] + extra
        for old, nsec in pairs:
            args += ["--rename-section", f"{old}={nsec}"]
        subprocess.run(args + [str(obj), str(new)], check=True)
        return new
    with ThreadPoolExecutor(16) as ex:
        objs = list(ex.map(do, jobs))
    windows = [r for r in regions if r != "main"]
    c = ["/* Generated by native_build.py: the PS1 layout's overlay windows and heap bounds. */",
         "extern unsigned char Ps1_Ram[];"]
    c += [f"extern unsigned char Ps1_Ovl_{r}[], Ps1_Ovl_{r}_end[];" for r in windows]
    c.append("const struct { const char *name; unsigned char *start, *end; } Ps1_Windows[] = {")
    c += [f'    {{ "{r}", Ps1_Ovl_{r}, Ps1_Ovl_{r}_end }},' for r in windows]
    c += ["    { 0, 0, 0 },", "};",
          "/* __rts_info_t__.h words initializeHeap reads: main's BSS end and the retail stack words. */",
          f'__attribute__((section(".data"))) unsigned long _end = (unsigned long)(Ps1_Ram + {bss_end & 0x1FFFFF:#x});',
          '__attribute__((section(".data"))) unsigned long _stack_addr = (unsigned long)(Ps1_Ram + 0x1FFF00);',
          '__attribute__((section(".data"))) unsigned long _stack_size = 0x40;']
    gen = out / "gen/ps1layout.c"
    gen.write_text("\n".join(c) + "\n")
    gobj = out / "obj/native/gen/ps1layout.c.o"
    r = subprocess.run([CC, "-c"] + NATIVE_FLAGS + ["-o", str(gobj), str(gen)], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)
    n = {k: len(v) for k, v in placed.items()}
    log(f"PS1 layout: {sum(n.values())} variables placed ({', '.join(f'{k} {v}' for k, v in sorted(n.items()))}); "
        f"{len(report)} kept out (layout_report.txt); heap from 0x{bss_end:08X}")
    (out / "layout_report.txt").write_text("\n".join(report) + "\n")
    return objs + [gobj]


def set_aside_running(exe):
    """A running game keeps its exe locked; Windows still lets a running exe be renamed, so the new build can be
    written while the old one plays on. Older set-aside copies are removed when they are free."""
    for old in exe.parent.glob("dw1.exe.old-*"):
        try:
            old.unlink()
        except OSError:
            pass
    if exe.exists():
        try:
            with open(exe, "r+b"):
                return
        except OSError:
            aside = exe.with_name(f"dw1.exe.old-{time.strftime('%H%M%S')}")
            exe.rename(aside)
            log(f"the old exe is in use (a game is running): moved it to {aside.name}")


def link(out, srcdir, unit_files, elf):
    game = []
    for files in unit_files.values():
        game += [out / "obj" / (f + ".o") for f in files]
    objs = layout(out, game, elf)
    for o in list((out / "obj/native").rglob("*.o")):   # objects of native sources since removed
        if o.parent.name in ("sdk", "host", "game") and not (NATIVE / o.parent.name / o.name[:-2]).exists():
            o.unlink()
    objs += sorted(o for o in (out / "obj/native").rglob("*.o") if o.name != "ps1layout.c.o")
    bases = overlay_bases((srcdir / "config/us/overlay.ld").read_text())
    defsyms = [f"-Wl,--defsym=_{n}_START=_Ps1_Ram+0x{b & 0x1FFFFF:x}" for n, b in sorted(bases.items())]
    exe = out / "dw1.exe"
    cmd = [CC, "-o", str(exe)] + [str(o) for o in objs] + defsyms + ["-Wl,-T," + str(out / "ps1layout.ld")] + [
        "-L", str(SDL / "lib"), "-lSDL3", "-lwinmm", "-static-libgcc", "-mwindows", "-Wl,--stack,0x800000",
        f"-Wl,--image-base=0x{IMAGE_BASE:x}", "-Wl,--large-address-aware", "-Wl,--disable-dynamicbase",
        "-Wl,-Map=" + str(out / "dw1.map")]
    set_aside_running(exe)
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    (out / "logs/link.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        undefined = Counter(re.findall(r"undefined reference to `_?([^'`]+)'", r.stderr))
        (out / "undefined.txt").write_text("\n".join(f"{n} {s}" for s, n in undefined.most_common()) + "\n")
        log(f"link failed: {len(undefined)} undefined symbols (full list in {out / 'undefined.txt'})")
        log("  " + " ".join(s for s, _ in undefined.most_common(400)))
        other = [l for l in r.stderr.splitlines() if "undefined reference" not in l and "error" in l.lower()]
        for l in other[:20]:
            log("  " + l)
        sys.exit(1)
    dll = out / "SDL3.dll"
    if not dll.exists() or dll.read_bytes() != (SDL / "bin/SDL3.dll").read_bytes():   # a running game holds it
        shutil.copy2(SDL / "bin/SDL3.dll", dll)
    dump = subprocess.run([OBJDUMP, "-p", str(exe)], capture_output=True, text=True).stdout
    dlls = sorted(set(re.findall(r"DLL Name: (\S+)", dump)), key=str.lower)
    bad = [d for d in dlls if d.lower() in NETWORK_DLLS]
    log(f"linked {exe} ({exe.stat().st_size // 1024} KB); imports: {', '.join(dlls)}")
    if bad:
        sys.exit(f"network DLL imported: {bad}")
    size = re.search(r"^SizeOfImage\s+([0-9a-fA-F]+)", dump, re.M)
    if size is None or int(size.group(1), 16) > 0x1000000:
        sys.exit(f"image size {size.group(1) if size else '?'} does not fit the 16 MB window")
    base = re.search(r"^ImageBase\s+([0-9a-fA-F]+)", dump, re.M)
    if base is None or int(base.group(1), 16) != IMAGE_BASE:
        sys.exit(f"image base {base.group(1) if base else '?'} is not 0x{IMAGE_BASE:x}")


if __name__ == "__main__":
    main()
