# G11: the Battle Tower's host touched by the rift: in the tower room (241) and the final area's Rift Chamber (242) WaruMonzaemon's palette is turned into the shadow bear (draft W1 of waru_drafts.py) as his texture is uploaded, green, purple from 9 wins (trigger 798, with the crater's look 4; it was 10 wins).
#   python g11_rift_patch_sources.py <dw1 decomp root> [--type 70] [--screens 241,242] [--late-trigger 798]
# Applies after G9 (needs DW12_MAP_VARIANT_SCREEN, the screen loadMap is loading: set before the map's NPCs load,
# where CURRENT_SCREEN is still the old screen). model.c uploadModelTexture: when the component's type is the host and
# the loading screen is the tower room, his CLUT rows are recoloured in the read buffer before LoadImage. The rules are
# colour transforms of his own palette (no game colours in the code): his TIM's five 16-colour rows (ALLTIM slot 70):
# 0 head (eyes 7-9), 1 fur and belly greys, 2 tail (reds 1-5), 3 bow (reds 1-5) and the belly light (yellows 11-14),
# 4 claws. DARK: the colour's brightness times k / 1000, a cold grey; DEEP: the rift's colour, dim; GLOW: the rift's
# colour, bright. Waru elsewhere keeps his own look (other screens load his untouched palette).
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

a = sys.argv[1:]
G.root = Path(a[0])


def opt(k, d):
    return int(a[a.index(k) + 1], 0) if k in a else d


TYPE, LATE = opt("--type", 70), opt("--late-trigger", 798)
# the tower room (241) and WaruMonzaemon's Rift Chamber in the final area (242; 2026-10-21: he waits there as the
# last guard); --screen N (one screen) as before, --screens A,B for several
SCREENS = [int(x, 0) for x in a[a.index("--screens") + 1].split(",")] if "--screens" in a else \
    [opt("--screen", 241)] if "--screen" in a else [241, 242]
SCREEN = " || ".join(f"DW12_MAP_VARIANT_SCREEN == {n}" for n in SCREENS)
# (row, first, last, mode, k): mode 0 DARK, 1 DEEP, 2 GLOW (waru_drafts.py palettes("W1"), in the same order)
RULES = [(0, 1, 6, 0, 380), (1, 0, 6, 0, 380), (1, 7, 11, 0, 418), (1, 12, 13, 0, 380), (2, 6, 6, 0, 380),
         (2, 11, 13, 0, 380), (3, 0, 0, 0, 418), (3, 6, 10, 0, 418), (2, 7, 10, 0, 304), (4, 7, 15, 0, 380),
         (2, 1, 5, 1, 0), (3, 1, 5, 1, 0), (4, 0, 6, 0, 700), (0, 7, 9, 2, 0), (3, 11, 14, 2, 0)]
rows = ",\n".join("\t{ %d, %d, %d, %d, %d }" % r for r in RULES)

CODE = f"""/* dw12 G11: the Battle Tower's host touched by the rift (work/tools/g11_rift_patch_sources.py): in the tower room
   and the Rift Chamber (screens {", ".join(map(str, SCREENS))}) WaruMonzaemon's (type {TYPE}) palette becomes the shadow bear as it is uploaded: fur, tail and claws
   dark and cold, bow and tail deep, eyes and belly light in the rift's colour (green; purple from trigger {LATE}, 10
   wins). Rules: (row, first index, last index, mode 0 dark / 1 deep / 2 glow, dark brightness x 1000). */
typedef struct {{
\tuint8_t row;
\tuint8_t first;
\tuint8_t last;
\tuint8_t mode;
\tint16_t k;
}} Dw12RiftRule;

Dw12RiftRule DW12_RIFT_RULES[{len(RULES)}] = {{
{rows}
}};
extern int16_t DW12_MAP_VARIANT_SCREEN;
int32_t isTriggerSet(uint16_t trigger);
void dw12RiftClut(uint16_t *clut, int32_t width, int32_t height);

void dw12RiftClut(uint16_t *clut, int32_t width, int32_t height)
{{
\tint32_t i;
\tint32_t n;
\tint32_t w;
\tint32_t c[3];
\tint32_t o[3];
\tint32_t lum;
\tint32_t s;
\tint32_t j;
\tint32_t lr;
\tint32_t lg;
\tint32_t lb;
\tDw12RiftRule *rule;

\tif (isTriggerSet({LATE})) {{
\t\tlr = 150;
\t\tlg = 50;
\t\tlb = 235;
\t}} else {{
\t\tlr = 60;
\t\tlg = 230;
\t\tlb = 110;
\t}}
\tfor (i = 0; i < {len(RULES)}; i++) {{
\t\trule = &DW12_RIFT_RULES[i];
\t\tif (rule->row >= height || rule->last >= width) {{
\t\t\tcontinue;
\t\t}}
\t\tfor (n = rule->first; n <= rule->last; n++) {{
\t\t\tw = clut[rule->row * width + n];
\t\t\tif (w == 0) {{
\t\t\t\tcontinue;   /* transparent stays transparent */
\t\t\t}}
\t\t\tfor (j = 0; j < 3; j++) {{
\t\t\t\tc[j] = (w >> (5 * j)) & 31;
\t\t\t\tc[j] = (c[j] << 3) | (c[j] >> 2);
\t\t\t}}
\t\t\tlum = (c[0] * 77 + c[1] * 141 + c[2] * 38) >> 8;
\t\t\tif (rule->mode == 0) {{
\t\t\t\ts = lum * rule->k / 1000;
\t\t\t\to[0] = s * 210 >> 8;
\t\t\t\to[1] = s * 220 >> 8;
\t\t\t\to[2] = s;
\t\t\t}} else if (rule->mode == 1) {{
\t\t\t\ts = 154 + lum;   /* 0.6 + brightness, in 256ths */
\t\t\t\to[0] = lr * 90 / 256 * s / 256;
\t\t\t\to[1] = lg * 90 / 256 * s / 256;
\t\t\t\to[2] = lb * 90 / 256 * s / 256;
\t\t\t}} else {{
\t\t\t\ts = 141 + lum * 115 / 255;   /* 0.55 + 0.45 brightness, in 256ths, times 1.1 */
\t\t\t\to[0] = lr * s * 11 / 2560;
\t\t\t\to[1] = lg * s * 11 / 2560;
\t\t\t\to[2] = lb * s * 11 / 2560;
\t\t\t}}
\t\t\tfor (j = 0; j < 3; j++) {{
\t\t\t\to[j] = o[j] > 255 ? 31 : o[j] >> 3;
\t\t\t}}
\t\t\tw = (w & 0x8000) | o[0] | (o[1] << 5) | (o[2] << 10);
\t\t\tif ((w & 0x7fff) == 0) {{
\t\t\t\tw |= 0x0421;   /* not 0: that is see-through */
\t\t\t}}
\t\t\tclut[rule->row * width + n] = w;
\t\t}}
\t}}
}}

"""


def model_c(s):
    head = "void uploadModelTexture(void *textureData, ModelComponent *component)\n{"
    s = G.rep(s, head, CODE + head)
    # the CLUT upload inside uploadModelTexture (other upload functions have the same lines)
    at = s.index(head)
    old = "\tif ((img.pmode >> 3) & 1) {\n\t\tsetRECT(&rect, img.cx, img.cy, img.cw, img.ch);"
    body_end = s.index("\n}\n", at)
    if s.count(old, at, body_end) != 1:
        sys.exit("uploadModelTexture: its CLUT upload not found")
    new = (f"\tif (((img.pmode >> 3) & 1) && component->digiType == {TYPE} && ({SCREEN})) {{\n"
           "\t\tdw12RiftClut((uint16_t *)img.clut, img.cw, img.ch); /* dw12 G11: the rift's host */\n\t}\n" + old)
    return s[:at] + s[at:body_end].replace(old, new) + s[body_end:]


G.edit("src/main/model.c", model_c)
print(f"G11 rift host: type {TYPE} recoloured on screens {SCREENS} (purple from trigger {LATE})")
