# G11: retail's shop "how many" box cleared part of the field's background: a black box on the ground (US text bug).
#   python g11_textclip_patch_sources.py <dw1 decomp root>
# The text area is 256 x 256 4-bit texels at VRAM (704, 256), 64 x 256 VRAM words (font.c); the field's background
# tiles sit right of it, 4 x 3 slots of 64 x 128 words from (768, 0) (map.c setupMap: tile (x, y) at x % 4 * 64 + 768,
# y % 3 * 128). US drawString2's tab codes 0x16-0x1C (script_textbox.c) clear a fixed width from the pen position, not up
# to their column, so a pen far right clears past the text area's right edge. The shop's amount line (script_common.c
# updateItemMenuAmountBoxString: name, 0x18, price, 0x19, amount, 0x1A, total) has the pen at 172 px when 0x1A clears
# 180 px: words 747-791, 24 words (48 texels) x 12 rows into slot (768, 256), on text row 0 (or row 4, the other
# page). The tile in that slot (column x % 4 == 0, row y % 3 == 2 of what is on screen) keeps a 48 x 12 hole of texel
# 0 (black) until the camera moves far enough for the game to upload it again. In the market (screen 181) the stall's
# counter has tile (4, 2) there: the hole lies on the ground under the circuit traces, about 1100 units right of the
# manhole (the user's screenshot, 2026-11-23). Native and PS1 alike (it is a VRAM fill).
# Fix: clearTextSubArea keeps every clear inside the text area (words 704-767, rows 256-511); inside it nothing changes.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

G.root = Path(sys.argv[1])


def font(s):
    return G.rep(s, "\trect->x = (rect->x / 4) + TEXT_VRAM_X;\n\trect->y = rect->y + TEXT_VRAM_Y;\n\trect->w >>= 2;\n"
                    "\tClearImage(rect, 0, 0, 0);\n}\n",
                 "\trect->x = (rect->x / 4) + TEXT_VRAM_X;\n\trect->y = rect->y + TEXT_VRAM_Y;\n\trect->w >>= 2;\n"
                 "\t/* dw12 G11: only the text area. drawString2's tab codes (US) clear a fixed width from the pen, so the\n"
                 "\t   shop's amount line cleared 24 words past its right edge, into a background tile's slot at\n"
                 "\t   (768, 256): a black box on the field until that tile was loaded again */\n"
                 "\tif (rect->x < TEXT_VRAM_X) {\n"
                 "\t\trect->w -= TEXT_VRAM_X - rect->x;\n"
                 "\t\trect->x = TEXT_VRAM_X;\n"
                 "\t}\n"
                 "\tif (rect->x + rect->w > TEXT_VRAM_X + TEXT_AREA_SIZE / 4) {\n"
                 "\t\trect->w = TEXT_VRAM_X + TEXT_AREA_SIZE / 4 - rect->x;\n"
                 "\t}\n"
                 "\tif (rect->y + rect->h > TEXT_VRAM_Y + TEXT_AREA_SIZE) {\n"
                 "\t\trect->h = TEXT_VRAM_Y + TEXT_AREA_SIZE - rect->y;\n"
                 "\t}\n"
                 "\tif (rect->w <= 0 || rect->h <= 0) {\n"
                 "\t\treturn;\n"
                 "\t}\n"
                 "\tClearImage(rect, 0, 0, 0);\n}\n")


G.edit("src/main/font.c", font)
print("G11 text-area clip: text clears stay inside the text area (no black box on the field after a shop's amount box)")
