# Run the native DW1 exe for a test (Windows python): its output and screenshots go to a fresh folder; prints the log tail and the shots.
#   python native_run.py <out dir> [--visible] [--name vanilla] [--disc PATH] [--timeout 120] -- <dw1 options: --shot 300,600 --quit-at 900 --press 400:start:5 ...>
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    a = sys.argv[1:]
    if not a or "--" not in a:
        sys.exit("usage: native_run.py <out dir> [--name N] [--disc PATH] [--timeout S] -- <dw1 options>")
    ours, theirs = a[:a.index("--")], a[a.index("--") + 1:]
    out = Path(ours[0]).resolve()
    opt = lambda k, d=None: ours[ours.index(k) + 1] if k in ours else d   # noqa: E731
    name, timeout = opt("--name", "vanilla"), int(opt("--timeout", "120"))
    disc = opt("--disc", str(ROOT / "Digimon World (USA).cue"))
    exe = ROOT / "work/native/build" / name / "dw1.exe"
    out.mkdir(parents=True, exist_ok=True)
    cmd = [str(exe), "--disc", disc, "--shot-dir", str(out)] + ([] if "--visible" in ours else ["--hidden", "--fast"])
    if "--movies" not in theirs:   # tests skip the movies unless they ask for them
        cmd.append("--no-movies")
    if "--save-dir" not in theirs:   # tests never touch the real save folder (%APPDATA%\DW1-Native)
        (out / "cards").mkdir(exist_ok=True)
        cmd += ["--save-dir", str(out / "cards")]
    cmd += theirs
    with open(out / "out.txt", "w", encoding="utf-8") as f:
        try:
            r = subprocess.run(cmd, cwd=out, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
            code = r.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    log = (out / "out.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    print(f"exit {code}; {len(log)} log lines")
    print("\n".join(log[-40:]))
    shots = sorted(out.glob("shot_*.png"))
    print("shots: " + " ".join(p.name for p in shots))


if __name__ == "__main__":
    main()
