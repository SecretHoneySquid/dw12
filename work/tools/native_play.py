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
    redux_card = ROOT / "work/vendor/pcsx-redux-data/memcard1.mcd"
    if not card and not (saves / "card1.mcd").exists() and redux_card.exists():
        card = str(redux_card)   # first run of this build: start from the emulator's card (never overwrites)
        print("no card yet for this build: importing your PCSX-Redux memory card", flush=True)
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
          "Backspace select, F11 or Alt+Enter fullscreen, F1 test menu (items, stats, evolution); gamepads work too.\n"
          "player 2 (Battle Mode): I J K L move, number pad 2/6/4/8 (or N M B H) cross/circle/square/triangle, "
          "Space start.\n"
          f"keys, window size and picture style: {Path(os.environ['APPDATA']) / 'DW1-Native/settings.ini'} "
          "(written on the first run)", flush=True)
    cmd = [str(exe), "--disc", str(disc), "--save-dir", str(saves)] + theirs
    pack = ROOT / "work/out/hd/pack"   # the AI-upscaled backgrounds (hd_tiles.py), shared by every build
    if (pack / "index.txt").exists() and "--hd-pack" not in theirs:
        cmd += ["--hd-pack", str(pack)]
    if "--detach" in ours:
        # started from play_dw1.bat: no console window stays open; the game's log goes to %APPDATA%\DW1-Native\dw1.log
        log = open(Path(os.environ["APPDATA"]) / "DW1-Native/dw1.log", "w")
        subprocess.Popen(cmd, cwd=exe.parent, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         creationflags=subprocess.DETACHED_PROCESS)
        return
    subprocess.run(cmd, cwd=exe.parent)


if __name__ == "__main__":
    main()
