# Comparison pictures of the native build's drawing (Windows python): replays scenes from a save at the PS1's 1x, at HD with blocky backgrounds and at HD with smooth backgrounds, and writes labelled side-by-side PNGs (full screen and a zoomed detail).
#   python native_compare.py <out dir> --card PATH [--name g3_wipe] [--disc PATH] [--hd 3] [--scenes green_gym,battle]
#                            [--modes original,hd,smooth] [--pack LABEL=DIR ...]   (--pack: upscaled backgrounds, gpu_hd.h)
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]

# The user's save loads into Jijimon's house by VBlank 1100 (title, Continue, slot 1, confirm).
LOAD = ["--press", "150:start:3", "--press", "300:down:3", "--press", "340:cross:3", "--press", "560:cross:3",
        "--press", "900:cross:4", "--press", "1000:cross:4"]


def presses(start, step, count, button="cross"):
    out = []
    for k in range(count):
        out += ["--press", f"{start + k * step}:{button}:3"]
    return out


# name: (title, extra options, VBlank of the shot, zoomed detail as a 1x box x0, y0, x1, y1)
SCENES = {
    "green_gym": ("Green Gym", ["--warp", "1200:112:0"], 1300, (110, 60, 230, 150)),
    "native_forest": ("Native Forest", ["--warp", "1200:2:0"], 1300, (0, 120, 120, 210)),
    "file_city": ("File City", ["--warp", "1200:171:0"], 1300, (150, 0, 270, 90)),
    "jijimon_house": ("Jijimon's house", ["--warp", "1200:218:0"], 1300, (180, 90, 300, 180)),
    "battle": ("A battle (Palmon)", ["--warp", "1200:2:0", "--seek", "1250:4:400"] + presses(1700, 60, 41), 2280,
               (40, 30, 160, 120)),
    "night": ("File City at night", ["--time", "1150:21:00", "--warp", "1200:171:0"], 1300, (150, 0, 270, 90)),
    "shop": ("A shop's Buy list", ["--warp", "1200:131:0", "--section", "1350:0x52"] + presses(1420, 40, 8) +
             ["--press", "1790:down:80", "--press", "1880:cross:3"], 1780, (90, 20, 210, 110)),
}
MODES = [("original", "Original (PS1 resolution)", ["--hd", "1"]),
         ("hd", "HD (blocky backgrounds)", None),
         ("smooth", "HD + smooth backgrounds", None)]


def run(exe, disc, card, d, scene, mode_args):
    if d.exists():
        shutil.rmtree(d)
    (d / "cards").mkdir(parents=True)
    shutil.copy(card, d / "cards/card1.mcd")
    title, extra, shot, box = SCENES[scene]
    cmd = [str(exe), "--disc", disc, "--hidden", "--fast", "--no-movies", "--save-dir", str(d / "cards"),
           "--shot-dir", str(d), "--watchdog", "15"] + mode_args + LOAD + extra + ["--shot", str(shot),
                                                                                    "--quit-at", str(shot + 5)]
    with open(d / "out.txt", "w", encoding="utf-8") as f:
        subprocess.run(cmd, cwd=d, stdout=f, stderr=subprocess.STDOUT, timeout=600)
    png = d / f"shot_{shot:05d}.png"
    return Image.open(png).convert("RGB") if png.exists() else None


def font(size):
    for name in ("segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def panel(img, label, w, h, f):
    out = Image.new("RGB", (w, h + 44), (24, 24, 28))
    out.paste(img, (0, 44))
    ImageDraw.Draw(out).text((12, 8), label, fill=(235, 235, 235), font=f)
    return out


def side_by_side(panels, gap=12):
    w = sum(p.width for p in panels) + gap * (len(panels) - 1)
    out = Image.new("RGB", (w, max(p.height for p in panels)), (60, 60, 66))
    x = 0
    for p in panels:
        out.paste(p, (x, 0))
        x += p.width + gap
    return out


def main():
    a = sys.argv[1:]
    if not a or "--card" not in a:
        sys.exit("usage: native_compare.py <out dir> --card PATH [--name g3_wipe] [--disc PATH] [--hd 3] [--scenes a,b]")
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d   # noqa: E731
    out = Path(a[0]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    name = opt("--name", "g3_wipe")
    exe = ROOT / "work/native/build" / name / "dw1.exe"
    disc = str(Path(opt("--disc", str(ROOT / "work/out" / name / f"{name}.cue"))).resolve())   # runs start elsewhere
    k = int(opt("--hd", "3"))
    scenes = opt("--scenes", ",".join(SCENES)).split(",")
    want = opt("--modes", "original,hd,smooth").split(",")
    modes = [(m, label, args if args else ["--hd", str(k), "--backgrounds", "sharp" if m == "hd" else "smooth"])
             for m, label, args in MODES if m in want]
    packs = [a[i + 1] for i, v in enumerate(a) if v == "--pack"]
    for j, pk in enumerate(packs):   # LABEL=DIR: the scenes with that HD pack's upscaled backgrounds
        label, d = pk.split("=", 1)
        modes.append((f"pack{j}", f"HD + {label}", ["--hd", str(k), "--backgrounds", "upscaled", "--hd-pack",
                                                     str(Path(d).resolve())]))
    jobs = [(s, m, label, args) for s in scenes for m, label, args in modes]
    work = out / "runs"
    with ThreadPoolExecutor(4) as ex:
        shots = list(ex.map(lambda j: run(exe, disc, opt("--card"), work / f"{j[0]}_{j[1]}", j[0], j[3]), jobs))
    f = font(22)
    for i, s in enumerate(scenes):
        title, _, _, box = SCENES[s]
        num = list(SCENES).index(s) + 1   # files numbered by the scene, whatever subset ran
        imgs = shots[i * len(modes):(i + 1) * len(modes)]
        if any(im is None for im in imgs):
            print(f"{s}: a run made no picture, see {work}")
            continue
        w, h = 320 * k, 240 * k
        full = [im.resize((w, h), Image.NEAREST) for im in imgs]   # the 1x picture as a window shows it
        labels = [f"{title}: {label}" if j == 0 else label for j, (_, label, _) in enumerate(modes)]
        side_by_side([panel(im, lb, w, h, f) for im, lb in zip(full, labels)]).save(out / f"{num:02d}_{s}.png")
        zb = tuple(v * k for v in box)
        zw, zh = (zb[2] - zb[0]) * 2, (zb[3] - zb[1]) * 2
        zoom = [im.crop(zb).resize((zw, zh), Image.NEAREST) for im in full]
        side_by_side([panel(im, lb, zw, zh, f) for im, lb in zip(zoom, labels)]).save(out / f"{num:02d}_{s}_zoom.png")
        print(f"{out / f'{num:02d}_{s}.png'} and _zoom")
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
