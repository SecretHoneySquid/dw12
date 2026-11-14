# Cuts the "Digimon World Halloween" teaser from test-run footage (shot_NNNNN.png every 2 VBlanks + audio.wav per run) into a 1080p MP4.
#   python -P -E make_trailer.py <runs dir: one folder per capture run> <out.mp4> [--preview N: every Nth frame, no video]
# Footage: work/native host test hooks (--hd 4 --shot-every 2:FROM:TO --wav), one run per scene (the edit below names
# the runs and VBlank ranges). The 4:3 picture is scaled to 1440 x 1080 between blurred, darkened copies of itself;
# captions and cards in Impact / Bahnschrift (Windows fonts). Audio: each run's WAV, placed by VBlank (samples per
# VBlank = the run's WAV length / its VBlanks), mixed with short fades. Encoded with imageio-ffmpeg's ffmpeg (the
# user allowed it for this video, 2026-11-06). Needs numpy and Pillow (user-site packages: -P -E, not -I).
import math
import random
import subprocess
import sys
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS, RATE = 1920, 1080, 30, 44100
FONT_BIG = "C:/Windows/Fonts/impact.ttf"
FONT_SMALL = "C:/Windows/Fonts/bahnschrift.ttf"
ORANGE, PURPLE, WHITE = (255, 140, 20), (170, 60, 255), (245, 245, 245)

# The edit: ("clip", run, first VBlank, last VBlank, caption or None, options) or ("card", kind, seconds, options).
# Options: fade_in / fade_out (seconds, from / to black), audio (run, first VBlank) to play instead of the clip's own,
# gain, glitch (seconds of glitch at the start), tint.
EDIT = [
    ("clip", "cap_mkt", 1690, 1846, None, {"fade_in": 0.8}),
    ("clip", "cap_mkt", 1872, 1962, None, {}),
    ("card", "text", 1.8, {"lines": ["SOMETHING IS WRONG", "IN FILE CITY..."], "fade_in": 0.3, "fade_out": 0.3}),
    ("clip", "cap_rift", 1540, 1700, None, {"fade_in": 0.3, "fade_out": 0.4, "tint": (90, 20, 140, 0.18)}),
    ("card", "title", 3.2, {"glitch": 0.5}),
    ("clip", "cap_cup_a", 4300, 4420, "NEW MEGAS", {}),
    ("clip", "cap_cup_a", 4548, 4690, "NEW FINISHERS", {}),
    ("clip", "cap_cup_b", 5600, 5690, None, {}),
    ("clip", "cap_cup_c", 6100, 6200, None, {}),
    ("clip", "cap_cup_b", 5336, 5446, None, {}),
    ("clip", "cap_tower", 1390, 1490, "NEW AREAS", {"audio": ("cap_cup_b", 5446)}),
    ("clip", "cap_shop", 1384, 1474, None, {"audio": ("cap_cup_b", 5546)}),
    ("clip", "cap_cup_d", 6440, 6570, None, {}),
    ("clip", "cap_cup_d", 6790, 6910, None, {"fade_out": 0.4}),
    ("card", "text", 1.6, {"lines": ["THE CITY IS CHANGING..."], "fade_in": 0.3, "fade_out": 0.2}),
    ("clip", "cap_mkt", 1930, 1962, None, {"glitch": 1.1, "tint": (120, 0, 30, 0.25)}),
    ("card", "end", 4.5, {"fade_in": 0.3, "fade_out": 0.8}),
]
# music beds under the cards and the spooky shots: (start of edit entry, end entry (exclusive), run, first VBlank, gain)
BEDS = [(0, 5, "aud_mkt", 1500, 2.2), (14, 17, "aud_mkt", 2400, 2.2)]   # aud_mkt: the night market, sound only
STING = ("cap_cup_a", 4612, 4700, 1.0)   # under the title card: the finisher's hit


def font(path, size):
    return ImageFont.truetype(path, size)


class Run:
    def __init__(self, root, name):
        self.dir = Path(root) / name
        self.frames = {int(p.stem[5:]): p for p in self.dir.glob("shot_*.png")}
        with wave.open(str(self.dir / "audio.wav")) as w:
            self.audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 2).astype(np.float32)
        # samples per VBlank: the WAV's length over the VBlank the run quit at (its log: "[test] VBlank N: quitting")
        quit_at = next(int(line.split()[2].rstrip(":")) for line in (self.dir / "out.txt").read_text().splitlines()
                       if line.startswith("[test] VBlank") and line.endswith("quitting"))
        self.per_vblank = len(self.audio) / quit_at

    def frame(self, v):
        v = min(self.frames, key=lambda k: abs(k - v))
        return Image.open(self.frames[v]).convert("RGB")

    def samples(self, v, n):
        a = int(v * self.per_vblank)
        out = self.audio[a:a + n]
        return np.pad(out, ((0, n - len(out)), (0, 0)))


def frame_1080(pic):
    """The 4:3 picture at 1440 x 1080, between blurred, darkened copies of itself."""
    bg = pic.resize((W, W * pic.height // pic.width), Image.BILINEAR)
    top = (bg.height - H) // 2
    bg = bg.crop((0, top, W, top + H)).filter(ImageFilter.GaussianBlur(28))
    bg = Image.eval(bg, lambda c: c * 35 // 100)
    fg = pic.resize((H * pic.width // pic.height, H), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, 0))
    return bg


def glow_text(img, xy, text, f, fill, glow, radius=10, anchor="mm", stroke=3):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, text, font=f, fill=glow + (255,), anchor=anchor, stroke_width=stroke + 4,
                               stroke_fill=glow + (255,))
    layer = layer.filter(ImageFilter.GaussianBlur(radius))
    img.alpha_composite(layer)
    ImageDraw.Draw(img).text(xy, text, font=f, fill=fill + (255,), anchor=anchor, stroke_width=stroke,
                             stroke_fill=(0, 0, 0, 255))


def caption(img, text, t):
    """Lower-left caption sliding in over the first 0.25 s."""
    k = min(1.0, t / 0.25)
    rgba = img.convert("RGBA")
    bar = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(bar)
    x = int(-500 + 500 * (1 - (1 - k) ** 3))
    d.rectangle((x + 230, 880, x + 230 + 14, 980), fill=ORANGE + (255,))
    rgba.alpha_composite(bar)
    glow_text(rgba, (x + 268, 930), text, font(FONT_BIG, 92), WHITE, PURPLE, radius=12, anchor="lm")
    return rgba.convert("RGB")


def glitch(img, strength, rnd):
    """Horizontal slices shifted and the red / blue channels split."""
    a = np.asarray(img).copy()
    for _ in range(int(6 + 18 * strength)):
        y = rnd.randrange(0, H - 8)
        h = rnd.randrange(4, 60)
        a[y:y + h] = np.roll(a[y:y + h], int(rnd.randrange(-80, 80) * strength), axis=1)
    s = int(12 * strength) + 2
    out = a.copy()
    out[..., 0] = np.roll(a[..., 0], s, axis=1)
    out[..., 2] = np.roll(a[..., 2], -s, axis=1)
    return Image.fromarray(out)


def tint(img, rgba):
    r, g, b, k = rgba
    return Image.blend(img, Image.new("RGB", img.size, (r, g, b)), k)


def card(kind, t, dur, opt, rnd):
    img = Image.new("RGBA", (W, H), (6, 3, 12, 255))
    vign = Image.new("L", (W, H), 0)
    ImageDraw.Draw(vign).ellipse((-300, -350, W + 300, H + 350), fill=90)
    vign = vign.filter(ImageFilter.GaussianBlur(160))
    img = Image.composite(Image.new("RGBA", (W, H), (40, 12, 70, 255)), img, vign)
    if kind == "text":
        lines = opt["lines"]
        for i, line in enumerate(lines):
            y = H // 2 + (i - (len(lines) - 1) / 2) * 110
            glow_text(img, (W // 2, int(y)), line, font(FONT_BIG, 96), WHITE, PURPLE, radius=14)
    elif kind in ("title", "end"):
        grow = 1.0 + 0.04 * (t / dur)
        glow_text(img, (W // 2, int(H * 0.36)), "DIGIMON WORLD", font(FONT_BIG, int(120 * grow)), WHITE, PURPLE,
                  radius=16)
        glow_text(img, (W // 2, int(H * 0.56)), "HALLOWEEN", font(FONT_BIG, int(250 * grow)), ORANGE, (200, 40, 0),
                  radius=26, stroke=5)
        if kind == "end":
            d = ImageDraw.Draw(img)
            d.text((W // 2, int(H * 0.76)), "A fan mod of Digimon World (PS1)", font=font(FONT_SMALL, 46),
                   fill=(220, 220, 230, 255), anchor="mm")
            glow_text(img, (W // 2, int(H * 0.86)), "COMING SOON", font(FONT_BIG, 72), ORANGE, (120, 30, 0),
                      radius=10)
    out = img.convert("RGB")
    if opt.get("glitch") and t < opt["glitch"]:
        out = glitch(out, 1.0 - t / opt["glitch"], rnd)
    elif kind in ("title", "end") and rnd.random() < 0.05:   # a rare flicker
        out = glitch(out, 0.3, rnd)
    return out


def fade(img, t, dur, opt):
    k = 1.0
    if opt.get("fade_in"):
        k = min(k, t / opt["fade_in"])
    if opt.get("fade_out"):
        k = min(k, (dur - t) / opt["fade_out"])
    k = max(0.0, min(1.0, k))
    return img if k >= 1.0 else Image.eval(img, lambda c: int(c * k))


def build(root, out, preview):
    runs = {}

    def run(name):
        if name not in runs:
            runs[name] = Run(root, name)
        return runs[name]

    rnd = random.Random(31)
    # timeline: (start second, duration) per edit entry
    starts, t0 = [], 0.0
    for e in EDIT:
        dur = (e[3] - e[2]) / 60.0 if e[0] == "clip" else e[2]
        starts.append((t0, dur))
        t0 += dur
    total = t0
    n_frames = int(round(total * FPS))
    print(f"{len(EDIT)} shots, {total:.1f} s, {n_frames} frames")

    # ---- audio
    mix = np.zeros((int(total * RATE) + RATE, 2), np.float32)

    def place(t, r, v, seconds, gain, fin=0.04, fout=0.06):
        n = int(seconds * RATE)
        a = run(r).samples(v, n) * gain
        ramp = np.ones(n, np.float32)
        fi, fo = max(1, int(fin * RATE)), max(1, int(fout * RATE))
        ramp[:fi] = np.linspace(0, 1, fi)
        ramp[-fo:] = np.minimum(ramp[-fo:], np.linspace(1, 0, fo))
        s = int(t * RATE)
        mix[s:s + n] += a * ramp[:, None]

    in_bed = set()
    for a, b, r, v, gain in BEDS:
        t, end = starts[a][0], starts[b - 1][0] + starts[b - 1][1]
        place(t, r, v, end - t, gain, fin=0.6, fout=0.8)
        in_bed |= set(range(a, b))
    for i, e in enumerate(EDIT):
        if e[0] != "clip" or i in in_bed:
            continue
        r, v = e[5].get("audio", (e[1], e[2]))
        place(starts[i][0], r, v, starts[i][1], e[5].get("gain", 1.0))
    ti = next(i for i, e in enumerate(EDIT) if e[0] == "card" and e[1] == "title")
    r, v0, v1, gain = STING
    place(starts[ti][0] + 0.05, r, v0, (v1 - v0) / 60.0, gain, fin=0.01, fout=0.5)
    peak = np.abs(mix).max() or 1.0
    mix = np.clip(mix * min(1.0, 30000.0 / peak), -32767, 32767).astype(np.int16)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wav_path = out.with_suffix(".wav")
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(mix[:int(total * RATE)].tobytes())

    # ---- video
    def frames():
        for f in range(n_frames):
            if preview and f % preview:
                continue
            t = f / FPS
            i = max(k for k, (s, _) in enumerate(starts) if s <= t + 1e-9)
            e, (s, dur) = EDIT[i], starts[i]
            lt = t - s
            if e[0] == "clip":
                opt = e[5]
                img = frame_1080(run(e[1]).frame(e[2] + lt * 60.0))
                if opt.get("tint"):
                    img = tint(img, opt["tint"])
                if opt.get("glitch") and lt < opt["glitch"]:
                    img = glitch(img, 0.4 + 0.6 * rnd.random(), rnd)
                if e[4]:
                    img = caption(img, e[4], lt)
            else:
                opt = e[3]
                img = card(e[1], lt, dur, opt, rnd)
            yield f, fade(img, lt, dur, opt)

    if preview:
        for f, img in frames():
            img.resize((W // 3, H // 3)).save(out.parent / f"preview_{f:04d}.png")
        print(f"preview frames in {out.parent}")
        return
    writer = imageio_ffmpeg.write_frames(str(out), (W, H), fps=FPS, codec="libx264", quality=None, macro_block_size=8,
                                         output_params=["-crf", "18", "-preset", "slow", "-movflags", "+faststart"],
                                         audio_path=str(wav_path), audio_codec="aac")
    writer.send(None)
    for f, img in frames():
        writer.send(np.asarray(img, np.uint8).tobytes())
        if f % 150 == 0:
            print(f"frame {f} / {n_frames}")
    writer.close()
    probe = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(out)], capture_output=True,
                           text=True).stderr
    print("\n".join(line.strip() for line in probe.splitlines() if "Duration" in line or "Stream" in line))


def main():
    a = sys.argv[1:]
    preview = int(a[a.index("--preview") + 1]) if "--preview" in a else 0
    a = [x for i, x in enumerate(a) if x != "--preview" and (i == 0 or a[i - 1] != "--preview")]
    if len(a) != 2:
        sys.exit("usage: make_trailer.py <runs dir> <out.mp4> [--preview N]")
    build(a[0], a[1], preview)


if __name__ == "__main__":
    main()
