# Play a native DW1 build in a window (Windows python): picks the build's disc, keeps its saves in %APPDATA%\DW1-Native\saves\<build>, and can import a PCSX-Redux memory card first.
#   python work/tools/native_play.py [--name g3_wipe] [--import-card work/vendor/pcsx-redux-data/memcard1.mcd] [--disc PATH] [-- <more dw1 options>]
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    a = sys.argv[1:]
    ours, theirs = (a[:a.index("--")], a[a.index("--") + 1:]) if "--" in a else (a, [])
    opt = lambda k, d=None: ours[ours.index(k) + 1] if k in ours else d   # noqa: E731
    name = opt("--name", "g3_wipe")
    exe = ROOT / "work/native/build" / name / "dw1.exe"
    if not exe.exists():
        sys.exit(f"{exe} is missing: build it with work/tools/native_build.py")
    default_disc = ROOT / "work/out" / name / f"{name}.cue" if name != "vanilla" else ROOT / "Digimon World (USA).cue"
    disc = Path(opt("--disc", str(default_disc)))
    if not disc.exists():
        sys.exit(f"disc image {disc} is missing: pass --disc PATH (a .cue with its .bin)")
    saves = Path(os.environ["APPDATA"]) / "DW1-Native/saves" / name
    saves.mkdir(parents=True, exist_ok=True)
    card = opt("--import-card")
    if card:
        dst = saves / "card1.mcd"
        if dst.exists():
            backup = saves / f"card1.mcd.bak-{time.strftime('%Y%m%d-%H%M%S')}"
            shutil.copy2(dst, backup)
            print(f"kept the previous card as {backup}", flush=True)
        shutil.copy2(card, dst)
        print(f"imported {card} as {dst}", flush=True)
    print(f"playing {exe.name} ({name}) with {disc}, saves in {saves}", flush=True)
    print("keys: arrows move, X cross, C circle, Z square, V triangle, Q/E L1/R1, 1/3 L2/R2, Enter start, "
          "Backspace select, F11 fullscreen; gamepads work too", flush=True)
    subprocess.run([str(exe), "--disc", str(disc), "--save-dir", str(saves)] + theirs, cwd=exe.parent)


if __name__ == "__main__":
    main()
