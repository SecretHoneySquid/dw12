# Screen tour of the native DW1 exe (Windows python): one run per screen, in parallel, each loading a save, warping to the screen and taking screenshots; reports crashes and stalls and tiles the shots.
#   python native_tour.py <out dir> --card PATH [--name vanilla] [--disc PATH] [--screens 0-254] [-j 8] [-- <more dw1 options>]
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
import contact_sheet  # noqa: E402

# The user's save loads into Jijimon's house by VBlank 1100 (title, Continue, slot 1, confirm).
LOAD = ["--press", "150:start:3", "--press", "300:down:3", "--press", "340:cross:3", "--press", "560:cross:3",
        "--press", "900:cross:4", "--press", "1000:cross:4"]
WARP_AT, SHOTS, QUIT = 1200, (1300, 1500), 1520


def parse_range(text):
    out = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def run(exe, disc, card, out, screen, extra=()):
    d = out / f"s{screen:03d}"
    if d.exists():
        shutil.rmtree(d)
    (d / "cards").mkdir(parents=True)
    shutil.copy(card, d / "cards/card1.mcd")
    cmd = [str(exe), "--disc", disc, "--hidden", "--fast", "--no-movies", "--save-dir", str(d / "cards"),
           "--shot-dir", str(d)]
    cmd += LOAD + ["--warp", f"{WARP_AT}:{screen}:0", "--log-pos", "100", "--shot", ",".join(map(str, SHOTS)),
                   "--quit-at", str(QUIT)] + list(extra)
    with open(d / "out.txt", "w", encoding="utf-8") as f:
        try:
            code = subprocess.run(cmd, cwd=d, stdout=f, stderr=subprocess.STDOUT, timeout=180).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    log = (d / "out.txt").read_text(encoding="utf-8", errors="replace")
    reached = re.findall(r"\[pos\] VBlank (\d+): (?:day \d+ \d+:\d+, )?screen (\d+), game state (-?\d+), "
                         r"Tamer state (-?\d+)", log)
    last = reached[-1] if reached else None
    status = "ok"
    if code != 0:
        status = f"exit {code}"
    elif "warp from" not in log:
        status = "no warp"
    elif last is None or int(last[1]) != screen:
        status = f"ended on screen {last[1] if last else '?'}"
    return screen, status, last, sorted(d.glob("shot_*.png"))


def main():
    a = sys.argv[1:]
    if not a or "--card" not in a:
        sys.exit("usage: native_tour.py <out dir> --card PATH [--name N] [--disc PATH] [--screens 0-254] [-j 8]")
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d   # noqa: E731
    out = Path(a[0]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    exe = ROOT / "work/native/build" / opt("--name", "vanilla") / "dw1.exe"
    disc = str(Path(opt("--disc", str(ROOT / "Digimon World (USA).cue"))).resolve())   # runs start elsewhere
    screens = parse_range(opt("--screens", "0-254"))
    extra = a[a.index("--") + 1:] if "--" in a else []   # more dw1 options for every run (--hd 2 --hd-pack DIR)
    with ThreadPoolExecutor(int(opt("-j", "8"))) as ex:
        results = list(ex.map(lambda s: run(exe, disc, opt("--card"), out, s, extra), screens))
    lines, tiles = [], []
    for screen, status, last, shots in results:
        state = f"VBlank {last[0]}, game state {last[2]}, Tamer state {last[3]}" if last else "no position"
        lines.append(f"screen {screen:3d}: {status} ({state})")
        if shots:
            tiles.append(str(shots[-1]))
    (out / "tour.txt").write_text("\n".join(lines) + "\n")
    bad = [l for l in lines if ": ok " not in l]
    print(f"{len(results)} screens, {len(results) - len(bad)} ok")
    print("\n".join(bad))
    for k in range(0, len(tiles), 30):
        sheet = out / f"sheet_{k // 30:02d}.png"
        sys.argv = ["contact_sheet.py", str(sheet), "6", "2"] + tiles[k:k + 30]
        contact_sheet.main()


if __name__ == "__main__":
    main()
