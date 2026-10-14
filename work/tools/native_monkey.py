# Crash hunt for the native DW1 exe (Windows python): parallel runs with random play (--monkey) and random warps from a save; reports each crash with its backtrace resolved to source lines.
#   python native_monkey.py <out dir> --card PATH [--name g3_wipe] [--disc PATH] [--seeds 1-16] [--vblanks 60000] [--warp-every 2500] [--hd N] [--hd-pack DIR] [--threads N] [-j 8]
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
from native_tour import LOAD, parse_range  # noqa: E402


def wsl_path(p):
    p = str(Path(p).resolve()).replace("\\", "/")
    return f"/mnt/{p[0].lower()}{p[2:]}"


def resolve(exe, addrs):
    if not addrs:
        return []
    r = subprocess.run(["wsl", "-d", "Ubuntu-24.04", "--", "i686-w64-mingw32-addr2line", "-f", "-C", "-p", "-e",
                        wsl_path(exe)] + addrs, capture_output=True, text=True)
    return [re.sub(r" at /mnt/\S+/src/", " at ", line) for line in r.stdout.splitlines()]


def run(exe, disc, card, out, seed, vblanks, warp_every, hd, pack=None, threads=None):
    d = out / f"seed{seed:03d}"
    if d.exists():
        shutil.rmtree(d)
    (d / "cards").mkdir(parents=True)
    shutil.copy(card, d / "cards/card1.mcd")
    cmd = [str(exe), "--disc", disc, "--hidden", "--fast", "--no-movies", "--save-dir", str(d / "cards"),
           "--shot-dir", str(d)] + LOAD
    cmd += ["--monkey", f"{seed}:1200", "--warp-every", str(warp_every), "--log-pos", "600",
            "--quit-at", str(vblanks), "--watchdog", "15"] + (["--hd", hd] if hd else []) + (["--hd-pack", str(Path(pack).resolve())] if pack else [])
    cmd += ["--threads", threads] if threads else []   # HD drawing threads (fewer: lighter on the PC)
    with open(d / "out.txt", "w", encoding="utf-8") as f:
        try:
            code = subprocess.run(cmd, cwd=d, stdout=f, stderr=subprocess.STDOUT, timeout=900).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    log = (d / "out.txt").read_text(encoding="utf-8", errors="replace")
    screens = re.findall(r"\[pos\] VBlank (\d+): (?:day \d+ \d+:\d+, )?screen (\d+)", log)
    crash = d / "dw1_crash.txt"
    return seed, code, screens[-1] if screens else None, crash.read_text(errors="replace") if crash.exists() else ""


def main():
    a = sys.argv[1:]
    if not a or "--card" not in a:
        sys.exit("usage: native_monkey.py <out dir> --card PATH [--name N] [--disc PATH] [--seeds 1-16] "
                 "[--vblanks 60000] [--warp-every 2500] [--hd N] [--hd-pack DIR] [--threads N] [-j 8]")
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d   # noqa: E731
    out = Path(a[0]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    name = opt("--name", "g3_wipe")
    exe = ROOT / "work/native/build" / name / "dw1.exe"
    disc = str(Path(opt("--disc", str(ROOT / "work/out" / name / f"{name}.cue"))).resolve())   # runs start elsewhere
    seeds = parse_range(opt("--seeds", "1-16"))
    vblanks, warp_every = int(opt("--vblanks", "60000")), int(opt("--warp-every", "2500"))
    with ThreadPoolExecutor(int(opt("-j", "8"))) as ex:
        results = list(ex.map(lambda s: run(exe, disc, opt("--card"), out, s, vblanks, warp_every, opt("--hd"), opt("--hd-pack"), opt("--threads")), seeds))
    lines = []
    for seed, code, last, crash in results:
        where = f"last seen VBlank {last[0]} on screen {last[1]}" if last else "no position"
        lines.append(f"seed {seed}: exit {code}, {where}")
        if crash:
            addrs = re.findall(r"^\s+(0x[0-9A-F]{8})$", crash, re.M)[:12]
            head = crash.splitlines()[0] if crash else ""
            lines.append(f"  {head}")
            lines += [f"    {x}" for x in resolve(exe, addrs)]
    (out / "monkey.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
