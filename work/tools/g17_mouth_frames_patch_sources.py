# G17: painted mouths that move, for the added Digimon whose mouth is painted on the face (2026-11-19, agent N; the
# user: "gomamon doesnt have a mouth. its just closed all the time. looks a bit uncanny"; on the frames and GIFs:
# "looks good", "looks good on both!"). The jawed species move their jaw bone in the animations instead
# (species_mouth.py); these have no jaw, so their mouth changes the way retail DW1 changes painted mouths and eyes:
# a stored frame copied over the face inside the Digimon's own texture (anim.c tickAnimation case 0x3000, MoveImage).
#   python g17_mouth_frames_patch_sources.py <dw1 decomp root> <species.json> <species build dir>
# Frames: work/tools/species_mouth_frames.py (species.json "mouth_frames"; the build JSON's "mouth_frames" record:
# face rect, frame places in the texture, the default face, a crc this refuses to build past when the texture
# changed since). The schedule is made here from each build's own animations (species_mouth_frames.schedule: the
# profile's rules or the template's retail mouth copies, on the slots' sound cues), so a rebuilt slot keeps its mouth
# in time. Game code (src/main/anim.c, both builds; beside G15's sleep eyes, on anchors of its own):
#   - startAnimation, any slot of an added type with frames: the slot's start frame (its held face, or the default);
#   - tickAnimation: the frames the slot's events give for the frame just played; on a loop's jump back, the events of
#     the frame it left and of the frame it jumped to (retail's ops run for both in that tick).
# A one-shot holds its last frame and its face until the next startAnimation (as G15's closed eyes).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_mmd as M  # noqa: E402
import dw1_src_edit as G  # noqa: E402
import species_mouth_frames as F  # noqa: E402

FIRST_TYPE = 181

root, species_json, build = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
G.root = root
cfg = json.loads(species_json.read_text(encoding="utf-8"))

types, srcs, slots, slot_ev, events, notes = [], [], [], [], [], []
for sp in cfg["species"]:
    d = build / sp["stem"]
    meta = json.loads((d / f"{sp['stem']}.json").read_text(encoding="utf-8"))
    rec = meta.get("mouth_frames")
    if "mouth_frames" not in sp:
        if rec:
            sys.exit(f"{sp['stem']}: its build JSON has mouth_frames but species.json has none: run "
                     f"species_mouth_frames.py apply or remove the record")
        types.append((0, 0, 0, 0, 0, 0, 0, 0, 0))
        continue
    if not rec:
        sys.exit(f"{sp['stem']}: species.json asks for mouth_frames, its build JSON has none: run "
                 f"species_mouth_frames.py apply (then vpet_sprites.py apply)")
    err = F.check(d, sp["stem"])
    if err:
        sys.exit(f"{sp['stem']}: {err}: run species_mouth_frames.py apply (then vpet_sprites.py apply) for it")
    x, y, w, h = rec["dst"]
    if x % 4 or w % 4 or not (0 < w <= 256 and 0 < h <= 128):
        sys.exit(f"{sp['stem']}: bad face rect {rec['dst']}")
    names = [n for n in F.ORDER if n in rec["frames"]]
    ids = {n: k for k, n in enumerate(names)}
    first = len(srcs)
    for n in names:
        fx, fy = rec["frames"][n]
        if fx % 4:
            sys.exit(f"{sp['stem']}: frame {n} at x {fx}, not a multiple of 4")
        srcs.append(((fx // 4) << 8) | fy)
    sch = F.schedule(meta, M.Mmd.parse((d / f"{sp['stem']}.MMD").read_bytes()), rec)
    slot0 = len(slots)
    for slot, (start, ev) in sorted(sch.items()):
        if any(not 1 <= f <= 0xFFF for f, _ in ev):
            sys.exit(f"{sp['stem']}: slot {slot:#x} has an event frame past 4095")
        slots.append((slot, ids[start], len(ev)))
        slot_ev.append(len(events))
        events += [f | (ids[n] << 12) for f, n in ev]
    if len(srcs) > 255 or len(names) > 15 or len(sch) > 255:
        sys.exit("too many mouth frames or slots for the table's bytes")
    types.append((x // 4, y, w // 4, h, first, len(names), ids[rec["default"]], len(sch), slot0))
    notes.append(f"{sp['stem']} {len(names)} frames, {len(sch)} slots, {sum(len(e) for _, e in sch.values())} events"
                 f" ({rec['timing']}, default {rec['default']})")

if len(events) > 65535 or len(slots) > 65535:
    sys.exit("mouth tables too big")
src_rows = ", ".join(f"0x{s:04x}" for s in srcs) or "0"
slot_rows = "".join(f"\t{{ 0x{s:02x}, {st}, {n} }},\n" for s, st, n in slots) or "\t{ 0xff, 0, 0 },\n"
sev_rows = ", ".join(map(str, slot_ev)) or "0"
ev_rows = ",\n\t".join(", ".join(f"0x{e:04x}" for e in events[i:i + 12]) for i in range(0, len(events), 12)) or "0"
type_rows = "".join(f"\t{{ {', '.join(map(str, t))} }},   /* {FIRST_TYPE + k} */\n" for k, t in enumerate(types))
CODE = f"""
/* dw12 G17 (work/tools/g17_mouth_frames_patch_sources.py): painted mouths that move, for the added Digimon whose
   mouth is painted on the face. As retail changes faces (case 0x3000 below): a stored frame copied over the face
   rect inside the Digimon's own texture. Frames from work/tools/species_mouth_frames.py; a type: the face rect (x and
   w in 16-bit units, y and h in rows), its frames in DW12_MOUTH_SRC ((x << 8) | y), the default face's frame (the
   texture's own), its slots in DW12_MOUTH_SLOTS (slot, start frame, event count; the events from DW12_MOUTH_SLOT_EV
   in DW12_MOUTH_EV: animFrame | frame << 12). A slot without an entry shows the default throughout. */
typedef struct {{
	uint8_t x, y, w, h;
	uint8_t first, count, def, nslots;
	uint16_t slot0;
}} Dw12MouthType;

static const uint16_t DW12_MOUTH_SRC[{max(1, len(srcs))}] = {{ {src_rows} }};

static const uint8_t DW12_MOUTH_SLOTS[{max(1, len(slots))}][3] = {{
{slot_rows}}};

static const uint16_t DW12_MOUTH_SLOT_EV[{max(1, len(slot_ev))}] = {{ {sev_rows} }};

static const uint16_t DW12_MOUTH_EV[{max(1, len(events))}] = {{
	{ev_rows}
}};

static const Dw12MouthType DW12_MOUTH_TYPES[{len(types)}] = {{
{type_rows}}};

static void dw12MouthCopy(EntityAnim *anim, const Dw12MouthType *t, int32_t id)
{{
	RECT rect;
	int32_t src;

	src = DW12_MOUTH_SRC[t->first + id];
	setRECT(&rect, anim->textureX + (src >> 8), anim->textureY + (src & 0xff), t->w, t->h);
	MoveImage(&rect, anim->textureX + t->x, anim->textureY + t->y);
}}

static const Dw12MouthType *dw12MouthOf(Entity *entity, EntityAnim *anim, int32_t *slot)
{{
	const Dw12MouthType *t;
	int32_t i;

	*slot = -1;
	if (entity->type < {FIRST_TYPE} || entity->type >= {FIRST_TYPE + len(types)}) {{
		return 0;
	}}
	t = &DW12_MOUTH_TYPES[entity->type - {FIRST_TYPE}];
	if (t->count == 0) {{
		return 0;
	}}
	for (i = 0; i < t->nslots; i++) {{
		if (DW12_MOUTH_SLOTS[t->slot0 + i][0] == anim->animId) {{
			*slot = t->slot0 + i;
			break;
		}}
	}}
	return t;
}}

static void dw12MouthStart(Entity *entity, EntityAnim *anim)
{{
	const Dw12MouthType *t;
	int32_t k;

	t = dw12MouthOf(entity, anim, &k);
	if (t != 0) {{
		dw12MouthCopy(anim, t, k >= 0 ? DW12_MOUTH_SLOTS[k][1] : t->def);
	}}
}}

static void dw12MouthEvents(const Dw12MouthType *t, EntityAnim *anim, int32_t k, int32_t frame)
{{
	const uint16_t *e;
	int32_t i;

	e = &DW12_MOUTH_EV[DW12_MOUTH_SLOT_EV[k]];
	for (i = 0; i < DW12_MOUTH_SLOTS[k][2]; i++, e++) {{
		if ((*e & 0xfff) == frame) {{
			dw12MouthCopy(anim, t, *e >> 12);
		}}
	}}
}}

static void dw12MouthTick(Entity *entity, EntityAnim *anim, int32_t before, int32_t frame)
{{
	const Dw12MouthType *t;
	int32_t k;

	t = dw12MouthOf(entity, anim, &k);
	if (t == 0 || k < 0) {{
		return;
	}}
	if (before != frame) {{   /* a loop jumped back this tick: the frame it left, then the one it went to */
		dw12MouthEvents(t, anim, k, before);
	}}
	dw12MouthEvents(t, anim, k, frame);
}}

"""

WHILE = "\twhile (*framePtr == anim->loopEndFrame) {\n"


def anim_c(s):
    s = G.rep(s, "void animateEntityTexture(Entity *entity, EntityAnim *anim)\n{\n",
              CODE + "void animateEntityTexture(Entity *entity, EntityAnim *anim)\n{\n")
    s = G.rep(s, "\tanim->animInstrPtr = instrPtr;\n}\n",
              "\tanim->animInstrPtr = instrPtr;\n"
              "\tdw12MouthStart(entity, anim);   /* dw12 G17: an added Digimon's painted mouth, every slot */\n}\n")
    # the op loop in a block of its own that keeps the frame it started on (no global state: the PS1 link drops this
    # object's .sbss), then the mouth's events for the frame(s) just played
    s = G.rep(s, WHILE, "\t{   /* dw12 G17: the frame before the ops (a loop's end jumps back) */\n"
                        "\tint32_t dw12MouthBefore = *framePtr;\n\n" + WHILE)
    i = s.index(WHILE)
    j = s.index("\n\t}\n", i) + len("\n\t}\n")   # the end of the op loop (its inner blocks sit deeper)
    return s[:j] + "\tdw12MouthTick(entity, anim, dw12MouthBefore, *framePtr);   /* dw12 G17: painted mouths */\n" \
        "\t}\n" + s[j:]


G.edit("src/main/anim.c", anim_c)
print(f"G17: painted mouths for {len(notes)} types: " + "; ".join(notes) +
      f" ({len(srcs)} frames, {len(slots)} slot entries, {len(events)} events)")
