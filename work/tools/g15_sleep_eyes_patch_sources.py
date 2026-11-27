# G15: the added Digimon close their eyes in their sleep (slot 0x09) and open them again for every other slot.
#   python g15_sleep_eyes_patch_sources.py <dw1 decomp root> <species.json> <species build dir>
# Retail DW1 changes a face with texture copies in the animations (anim.c tickAnimation case 0x3000: MoveImage within
# the Digimon's own texture, from a stored eye or mouth frame onto the face), and every slot sets its face on its
# first frame, so whatever ends a sleep (the morning's idle, a scene, a battle) opens the eyes again. The added
# species' animations carry no copies (g3_build.py drops their templates'), and giving every slot one would not fit
# the PS1 budget (Veemon has 162 bytes left), so game code does it, from what work/tools/species_eyes.py recorded in
# each build JSON ("sleep_eyes": per type the face pieces, where their open / half-closed / closed frames are stored):
#   - startAnimation, every slot: the open eyes back (one copy per piece; the open frame is stored, as retail's are);
#   - tickAnimation, slot 0x09: half closed on tick 1, closed in the middle (or species.json "close"), half open 5
#     ticks later and closed 4 after that when that ends 6 ticks before the slot ends (species_eyes.sleep_ticks: the
#     same rule). The partner falls asleep on the slot (partner.c partnerTickSleep: the fade starts 5 ticks before its
#     end and the slot holds its last frame), so the eyes stay shut until the next startAnimation.
# Frames are stored in the species' texture (MoveImage, as retail) or, for eyes too big for its free texels
# (Tsumemon's, Kuramon's, Infermon's, SaberLeomon's), after the model file's last animation (LoadImage from the
# loaded model: entity->animPtr + offset, found in the file as g3_build.py puts it on the disc; the PS1 model
# buffers hold the whole file). Refuses a species whose stored frames do not match the crc
# species_eyes.py recorded (a rebuild or splice since then: run species_eyes.py apply and vpet_sprites.py apply).
# 2026-11-19 (the user: "faint animation also eyes open"): the faint, slot 0x2B, closes them too: half closed on the
# way down, shut where the face lands (species_eyes.faint_ticks: timed from the build's own 0x2B here at every build,
# so a replaced faint keeps its eyes right); the slot holds its last frame, and the next slot (the get-up 0x2C or
# whatever comes) opens them in startAnimation as before. DW2 keeps the eyes closed for its whole knock-down.
# Changes src/main/anim.c only (both builds: the native port compiles the same source; its MoveImage / LoadImage are
# VRAM copies with the HD refresh).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402
import dw1_src_edit as G  # noqa: E402
import species_eyes as E  # noqa: E402

FIRST_TYPE = 181

root, species_json, build = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
G.root = root
cfg = json.loads(species_json.read_text(encoding="utf-8"))

types, pieces, notes = [], [], []
for i, sp in enumerate(cfg["species"]):
    d = build / sp["stem"]
    meta = json.loads((d / f"{sp['stem']}.json").read_text(encoding="utf-8"))
    info = meta.get("sleep_eyes")
    if "sleep_eyes" not in sp:
        if info:
            sys.exit(f"{sp['stem']}: its build JSON has sleep_eyes but species.json has none: run species_eyes.py "
                     f"or remove the record")
        types.append((0, 0, 0, 0, 0, 0))
        continue
    if not info:
        sys.exit(f"{sp['stem']}: species.json asks for sleep_eyes, its build JSON has none: run species_eyes.py apply")
    err = E.check(d, sp["stem"])
    if err:
        sys.exit(f"{sp['stem']}: {err}: run species_eyes.py apply (then vpet_sprites.py apply) for it")
    opts = sp["sleep_eyes"]
    half = all("half" in p for p in info["pieces"])
    mmd = info["store"] == "mmd"
    flags = (1 if half else 0) | (2 if opts.get("flutter", True) else 0) | (4 if mmd else 0)
    close = int(opts.get("close") or 0)
    if not 0 <= close < 256:
        sys.exit(f"{sp['stem']}: sleep_eyes close {close}")
    faint = {n: f for f, n in E.faint_ticks(M.Mmd.parse((d / f"{sp['stem']}.MMD").read_bytes()), meta,
                                             info["pieces"], half)}
    f_half, f_shut = faint.get("half", 0), faint.get("closed", 0)
    if not (0 <= f_half < 256 and 0 <= f_shut < 256):
        sys.exit(f"{sp['stem']}: faint eye frames {faint} past 255")
    base = 0
    if mmd:   # the frames' block in the model file as it goes on the disc (g3_build.species_mmd drops template copies)
        disc = M.strip_texmove_mmd((d / f"{sp['stem']}.MMD").read_bytes(), meta["bone_count"])[0]
        got = E.frames_block(disc)
        if not got:
            sys.exit(f"{sp['stem']}: no eye frames in its model file: run species_eyes.py apply")
        base = got[0]
        if base % 4:
            sys.exit(f"{sp['stem']}: the eye frames in its model file are not 4-byte aligned")
    first = len(pieces)
    for p in info["pieces"]:
        x, y, w, h = p["dst"]
        if x % 4 or w % 4 or not (0 < w <= 256 and 0 < h <= 128):
            sys.exit(f"{sp['stem']}: bad face rect {p['dst']}")
        src = []
        for n in ("open", "half", "closed"):
            if n not in p:
                src.append(-1)
            elif mmd:
                if (base + p[n]) % 4:
                    sys.exit(f"{sp['stem']}: model-file frame offset {base + p[n]} not 4-byte aligned")
                src.append(base + p[n])
            else:
                src.append(((p[n][0] // 4) << 8) | p[n][1])
        pieces.append((x // 4, y, w // 4, h, src))
    if len(pieces) - first > 255 or first > 255:
        sys.exit("too many eye pieces for the table's bytes")
    types.append((first, len(pieces) - first, flags, close, f_half, f_shut))
    notes.append(f"{sp['stem']} {len(pieces) - first}{' (model file)' if mmd else ''} faint {f_half}/{f_shut}")

rows = "".join(f"\t{{ {x}, {y}, {w}, {h}, {{ {s[0]}, {s[1]}, {s[2]} }} }},\n" for x, y, w, h, s in pieces)
trows = "".join(f"\t{{ {', '.join(map(str, t))} }},   /* {181 + k} */\n" for k, t in enumerate(types))
CODE = f"""
/* dw12 G15 (work/tools/g15_sleep_eyes_patch_sources.py): the added Digimon close their eyes in their sleep (slot 9)
   and open them for every other slot, as retail's texture copies do (case 0x3000 below: a stored eye frame copied
   over the face). Frames and pieces from work/tools/species_eyes.py. A piece: the face rect (x and w in 16-bit
   units, y and h in rows of the Digimon's texture) and its open, half-closed and closed frames: (x << 8) | y in the
   texture (MoveImage), or for a type with flag 4 the byte offset of LoadImage data from the loaded model's
   animation table; -1 none. A type: first piece, count, flags (1 half-closed frames, 2 flutter, 4 frames in the
   model file), the tick the eyes shut (0: the middle of the sleep), and in the faint (slot 0x2B) the frames they go
   half closed and shut (0: none; timed from the slot by species_eyes.faint_ticks). */
typedef struct {{
	uint8_t x, y, w, h;
	int32_t src[3];
}} Dw12EyePiece;

static const Dw12EyePiece DW12_EYE_PIECES[{max(1, len(pieces))}] = {{
{rows or chr(9) + '{ 0, 0, 0, 0, { -1, -1, -1 } },' + chr(10)}}};

static const uint8_t DW12_EYE_TYPES[{len(types)}][6] = {{
{trows}}};

static void dw12SleepEyes(Entity *entity, EntityAnim *anim, int32_t state)
{{
	const uint8_t *t;
	const Dw12EyePiece *p;
	RECT rect;
	int32_t i;
	int32_t src;

	if (entity->type < {FIRST_TYPE} || entity->type >= {FIRST_TYPE + len(types)}) {{
		return;
	}}
	t = DW12_EYE_TYPES[entity->type - {FIRST_TYPE}];
	for (i = 0, p = &DW12_EYE_PIECES[t[0]]; i < t[1]; i++, p++) {{
		src = p->src[state];
		if (src < 0) {{
			continue;
		}}
		if (t[2] & 4) {{
			setRECT(&rect, anim->textureX + p->x, anim->textureY + p->y, p->w, p->h);
			LoadImage(&rect, (u_long *)((uint8_t *)entity->animPtr + src));
		}} else {{
			setRECT(&rect, anim->textureX + (src >> 8), anim->textureY + (src & 0xff), p->w, p->h);
			MoveImage(&rect, anim->textureX + p->x, anim->textureY + p->y);
		}}
	}}
}}

static void dw12SleepEyesTick(Entity *entity, EntityAnim *anim, int32_t frame)
{{
	const uint8_t *t;
	int32_t close;

	if (entity->type < {FIRST_TYPE} || entity->type >= {FIRST_TYPE + len(types)}) {{
		return;
	}}
	t = DW12_EYE_TYPES[entity->type - {FIRST_TYPE}];
	if (t[1] == 0) {{
		return;
	}}
	if (anim->animId == 0x2b) {{   /* the faint: half closed on the way down, shut where the face lands */
		if (frame == t[5]) {{
			dw12SleepEyes(entity, anim, 2);
		}} else if ((t[2] & 1) && frame == t[4]) {{
			dw12SleepEyes(entity, anim, 1);
		}}
		return;
	}}
	close = t[3] != 0 ? t[3] : (anim->frameCount + 1) / 2;
	if (frame == close) {{
		dw12SleepEyes(entity, anim, 2);
	}} else if ((t[2] & 1) && frame == 1) {{
		dw12SleepEyes(entity, anim, 1);
	}} else if ((t[2] & 3) == 3 && close + 9 <= anim->frameCount - 6) {{
		if (frame == close + 5) {{
			dw12SleepEyes(entity, anim, 1);
		}} else if (frame == close + 9) {{
			dw12SleepEyes(entity, anim, 2);
		}}
	}}
}}

"""


def anim_c(s):
    s = G.rep(s, "void startAnimation(entity, animId)\n", CODE + "void startAnimation(entity, animId)\n")
    s = G.rep(s, "\tanim->textureY = model->pixelOffsetY + 0x100;\n",
              "\tanim->textureY = model->pixelOffsetY + 0x100;\n"
              "\tdw12SleepEyes(entity, anim, 0);   /* dw12 G15: an added Digimon's open eyes, every slot */\n")
    return G.rep(s, "\tif (*framePtr == anim->frameCount)\n\t\tanim->animFlag &= 0xfe;\n",
                 "\tif (anim->animId == 9 || anim->animId == 0x2b) {\n"
                 "\t\tdw12SleepEyesTick(entity, anim, *framePtr);   /* dw12 G15: the sleep, the faint */\n\t}\n\n"
                 "\tif (*framePtr == anim->frameCount)\n\t\tanim->animFlag &= 0xfe;\n")


G.edit("src/main/anim.c", anim_c)
print(f"G15: sleep and faint eyes for {len(notes)} types ({len(pieces)} pieces): " + ", ".join(notes))
