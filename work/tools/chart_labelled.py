# Draw the one-screen evolution chart with every Digimon's name under its icon (from chart_icons.json and SBOY.TIM), for looking at outside the game.
#   python chart_labelled.py <chart_icons.json> <dw1 disks/us> <out.png>
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
import tim as T  # noqa: E402

LEVEL_NAMES = {1: "Fresh", 2: "In-Training", 3: "Rookie", 4: "Champion", 5: "Ultimate"}
FRAME_RGB = {1: (165, 90, 115), 2: (110, 45, 90), 3: (15, 80, 130), 4: (0, 135, 65), 5: (175, 100, 45)}
PITCH, CELL_W, CELL_H, ICON = 20, 104, 92, 56     # chart pitch -> output cell size, icon size (3.5x)


def main():
    if len(sys.argv) != 4:
        sys.exit("usage: chart_labelled.py <chart_icons.json> <dw1 disks/us> <out.png>")
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    sheet = T.Tim.parse((Path(sys.argv[2]) / "ETCDAT/SBOY.TIM").read_bytes(), 0)[0]
    idx = sheet.indices()
    pals = [sheet.palette(k) for k in range(16)]
    pals += [[((w & 31) * 255 // 31, ((w >> 5) & 31) * 255 // 31, ((w >> 10) & 31) * 255 // 31, w >> 15) for w in pal]
             for pal in data.get("hand_palettes", [])]
    # the new icons: unpack the uploaded VRAM rects (4 pixels per halfword) into a u, v -> index lookup
    uploaded = {}
    for rect, hw in ((data["rect_a"], data["icons_a"]), (data["rect_b"], data["icons_b"])):
        u0, v0, w, h = rect
        for y in range(h):
            for x in range(0, w, 4):
                word = hw[y * (w // 4) + x // 4] if y * (w // 4) + x // 4 < len(hw) else 0
                for k in range(4):
                    uploaded[(u0 + x + k, v0 + y)] = (word >> (4 * k)) & 15

    def texel(b, x, y):
        if b["type"] >= 180:
            return uploaded.get((b["u"] + x, b["v"] + y), 0)
        return idx[(b["v"] + y) * sheet.width_px + b["u"] + x]

    boxes = data["boxes"]
    xs = sorted({b["posX"] for b in boxes})
    gx = {}                       # chart column -> output column, with a gap between level frames
    col = 0
    for i, x in enumerate(xs):
        if i and x - xs[i - 1] > PITCH:
            col += 0.35
        gx[x] = col
        col += 1
    top = min(b["posY"] for b in boxes)
    rows = max((b["posY"] - top) // PITCH for b in boxes) + 1
    W, H = int((col + 0.2) * CELL_W) + 20, rows * CELL_H + 70
    img = Image.new("RGB", (W, H), (36, 40, 56))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 13)
        head = ImageFont.truetype("arialbd.ttf", 16)
    except OSError:
        font = head = ImageFont.load_default()
    for lvl in sorted({b["level"] for b in boxes}):
        cs = [gx[b["posX"]] for b in boxes if b["level"] == lvl]
        x0, x1 = 10 + min(cs) * CELL_W - 6, 10 + (max(cs) + 1) * CELL_W - 2
        d.rectangle((x0, 40, x1, H - 8), fill=FRAME_RGB[lvl])
        d.text(((x0 + x1) // 2, 22), LEVEL_NAMES[lvl], font=head, fill=(255, 255, 255), anchor="mm")
    for b in boxes:
        cx, cy = 10 + gx[b["posX"]] * CELL_W, 48 + (b["posY"] - top) // PITCH * CELL_H
        ox = int(cx + (CELL_W - 8 - ICON) / 2)
        d.rectangle((ox - 3, cy - 3, ox + ICON + 2, cy + ICON + 2), fill=(135, 135, 135), outline=(60, 60, 60))
        s = ICON / 16
        for y in range(16):
            for x in range(16):
                c = texel(b, x, y)
                if c:
                    d.rectangle((ox + int(x * s), cy + int(y * s), ox + int((x + 1) * s) - 1, cy + int((y + 1) * s) - 1),
                                fill=pals[b["clut"]][c][:3])
        d.text((int(cx + (CELL_W - 8) / 2), cy + ICON + 14), b["name"], font=font, fill=(255, 255, 255), anchor="mm")
    img.save(sys.argv[3])
    print(f"{len(boxes)} Digimon -> {sys.argv[3]} ({W}x{H})")


if __name__ == "__main__":
    main()
