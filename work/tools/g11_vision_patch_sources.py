# G11: crater visions: Digimon routine 11 plays DW1's real evolution scene from F to T (T = pstat 0xFE, F from a table) with the partner swapped out for F, and puts the real partner back, unchanged, while the screen is still dark.
#   python g11_vision_patch_sources.py <dw1 decomp root> <species.json> [--egg-type N | --no-egg]
# Applies after G1-G10 (needs the Diaboromon line: stems TSUM, KERA, INFE, DIAB; type = 181 + list position, as
# g3_patch_sources.py numbers them). The table: Keramon <- Tsumemon, Infermon <- Keramon, Diaboromon <- Infermon, and
# Tsumemon <- the hidden egg stand-in (type 205 when species.json has it; --egg-type sets another, --no-egg drops it).
#
# A script calls it like a scripted evolution (routine 10):
#   SET_PSTAT 0xF7 <tile x>; SET_PSTAT 0xF8 <tile z>   (where F appears, a collision tile; 0xFF: where the partner is)
#   SET_PSTAT 0xFE <T>; CALL_DIGIMON_ROUTINE 0x0B; ...; WAIT_FOR_ENTITY 0xFF
# after a fade to white (CALL_ROUTINE 0x2D), since the partner turns into F at once: the white stays up until the
# scene's 3D part begins and fades then (evl.c state 1), so F is never seen in the field.
#
# What it changes (partner.c unless said):
# - callDigimonRoutine case 11 -> dw12VisionStart: saves PARTNER_ENTITY (stats, moves, learnedMoves with unk1 / unk2,
#   name, lives, entity flags), PARTNER_PARA, position and rotation, HAS_USED_EVOITEM, HAS_IMMORTAL_HOUR /
#   IMMORTAL_HOUR, STOP_DISTANCE_TIMER, EVOLUTION_TARGET, T's raised trigger (0x200 + T, or 0x2D1 + T - 180 for the
#   mod's types) and PARTNER_MODEL.useCount; loads F into the partner slot at the spot, facing the Tamer; sets
#   DW12_VISION = 1, EVOLUTION_TARGET = T and partner state 13 (partnerTickEvolving).
# - partnerTickEvolving: with DW12_VISION set it starts the sequence (getEvoSequenceState) where F stands, without
#   the walk to the Tamer; at the end dw12VisionFinish gives back the saved EVOLUTION_TARGET and clears the flag.
# - evl.c EVL_applyEvolution: with DW12_VISION set only the model changes to T (dw12VisionSwapModel: no stats, para,
#   techs, raised flag, Tamer level, lifetime bonus, evolution timer).
# - evl.c EVL_tickEvoSequence state 3 (the camera is back, the field and the other entities not yet shown):
#   dw12VisionRestore loads the real partner's MMD again (thunkLoadMMD, 3), initializeDigimonObject, puts every saved
#   value back, loadPartnerSounds (VLALL bank 3, VBALL bank 4: the scene loaded T's) and sets DW12_VISION = 2.
# - partner_impl.c initializePartner: DW12_VISION = 0 (a reset during a vision must not leak into the next game).
# - callDigimonRoutine case 12 -> dw12VisionHold: called by the crater script first thing, before its flash (the op
#   itself, CALL_DIGIMON_ROUTINE, pauses the game: scriptPauseGame puts the Tamer in state 6 and the partner in 11, so
#   both stop where they are), it notes the Tamer's position and facing; dw12VisionRestore puts them back (the scene
#   turns the Tamer to the partner), and in a vision the scene skips the partner's "evolved" animation (0xB) and ends
#   at once: the field comes back exactly as it was when the flash began (the user, 2026-10-19).
# - partner.h: DW12_VISION, DW12_VISION_ROUTINE (11) and the functions (the native test hooks use them).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

a = sys.argv[1:]
G.root = Path(a[0])
stems = [sp["stem"] for sp in json.loads(Path(a[1]).read_text(encoding="utf-8"))["species"]]
need = ("TSUM", "KERA", "INFE", "DIAB")
if any(s not in stems for s in need):
    sys.exit("species.json lacks the Diaboromon line (TSUM, KERA, INFE, DIAB): nothing to do")
TSUM, KERA, INFE, DIAB = (181 + stems.index(s) for s in need)
last = 180 + len(stems)
if "--no-egg" in a:
    EGG = None
elif "--egg-type" in a:
    EGG = int(a[a.index("--egg-type") + 1], 0)
else:
    EGG = 205 if last >= 205 else None
if EGG is not None and not (TSUM < EGG <= last):
    sys.exit(f"egg stand-in type {EGG} is not one of the mod's types (181..{last})")
# (to, from). The line's restage (the user, 2026-11-12: "make egg->kuramon the first one"): with Kuramon in
# species.json five visions, egg -> Kuramon -> Tsumemon -> Keramon -> Infermon -> Diaboromon (FCS01.dws picks the tier)
KURA = 181 + stems.index("KURA") if "KURA" in stems else None
VISIONS = [(KERA, TSUM), (INFE, KERA), (DIAB, INFE)]
if KURA is not None:
    VISIONS += [(TSUM, KURA)] + ([(KURA, EGG)] if EGG is not None else [])
elif EGG is not None:
    VISIONS += [(TSUM, EGG)]
ROUTINE = 11
HOLD = 12

HEADER = f"""
/* dw12 G11: crater visions (g11_vision_patch_sources.py): Digimon routine {ROUTINE} plays the evolution scene from a
   stand-in to pstat 0xFE's type and then puts the real partner back as it was. DW12_VISION: 0 none, 1 playing (the
   scene only swaps the model), 2 the real partner is back (the scene's last animation still runs). */
#define DW12_VISION_ROUTINE {ROUTINE}
#define DW12_VISION_HOLD_ROUTINE {HOLD}
extern int8_t DW12_VISION;
extern int8_t DW12_VISION_HELD;
int32_t dw12VisionFrom(int32_t to);
void dw12VisionStart(void);
void dw12VisionHold(void);
void dw12VisionSwapModel(void);
void dw12VisionRestore(void);
void dw12VisionFinish(void);
"""

table = ", ".join(f"{t}, {f}" for t, f in VISIONS)
CODE = f"""
/* dw12 G11: crater visions (g11_vision_patch_sources.py; partner.h has the overview) */
extern ModelComponent PARTNER_MODEL;
extern int32_t HAS_IMMORTAL_HOUR;
extern int8_t IMMORTAL_HOUR;
extern uint8_t HAS_USED_EVOITEM;
int32_t loadPartnerSounds(int32_t type);
int32_t isTriggerSet(uint16_t trigger);
void setTrigger(uint16_t trigger);
void unsetTrigger(uint16_t trigger);

int8_t DW12_VISION;
int16_t DW12_VISION_FROM[] = {{ {table}, -1 }}; /* (to, from) pairs */
PartnerEntity DW12_VISION_PARTNER;
PartnerPara DW12_VISION_PARA;
VECTOR DW12_VISION_LOCATION;
SVECTOR DW12_VISION_ROTATION;
int32_t DW12_VISION_VALUES[8]; /* immortal hour flag, hour, stop timer, evolution target, evolution item, raised
                                  trigger (-1: none), its old state, model use count */
int8_t DW12_VISION_HELD;
VECTOR DW12_VISION_TAMER_LOCATION;
SVECTOR DW12_VISION_TAMER_ROTATION;

/* Routine 12, before the flash: the game is paused (the op did that), the Tamer's place and facing noted. */
void dw12VisionHold(void)
{{
	DW12_VISION_TAMER_LOCATION = TAMER_ENTITY.entity.posData->location;
	DW12_VISION_TAMER_ROTATION = TAMER_ENTITY.entity.posData->rotation;
	DW12_VISION_HELD = 1;
}}

int32_t dw12VisionFrom(int32_t to)
{{
	int32_t i;

	for (i = 0; DW12_VISION_FROM[i] >= 0; i += 2) {{
		if (DW12_VISION_FROM[i] == to) {{
			return DW12_VISION_FROM[i + 1];
		}}
	}}
	return -1;
}}

/* The partner slot shows `type` at pos / rot (its own MMD read into the partner buffer, as initializePartner does). */
void dw12VisionPlace(int32_t type, VECTOR *pos, SVECTOR *rot);

void dw12VisionPlace(int32_t type, VECTOR *pos, SVECTOR *rot)
{{
	removeEntity(PARTNER_ENTITY.digimonEntity.entity.type, 1);
	ENTITY_TABLE[1] = NULL;
	thunkLoadMMD(type, 3);
	ENTITY_TABLE[1] = (Entity *)&PARTNER_ENTITY;
	initializeDigimonObject(type, 1, partnerTick);
	setEntityPosition(1, pos->vx, pos->vy, pos->vz);
	setEntityRotation(1, rot->vx, rot->vy, rot->vz);
	setupEntityMatrix(1);
	startAnimation(ENTITY_TABLE[1], 0);
}}

void dw12VisionStart(void)
{{
	int32_t to;
	int32_t from;
	int32_t trigger;
	uint8_t tileX;
	uint8_t tileZ;
	VECTOR pos;
	Entity *entity;

	to = readPStat(PSTAT_254);
	from = dw12VisionFrom(to);
	SOME_SCRIPT_SYNC_BIT = 1; /* nothing to wait for unless the vision starts */
	if (from < 0 || DW12_VISION != 0 || PARTNER_STATE == 13 || ENTITY_TABLE[1] != (Entity *)&PARTNER_ENTITY) {{
		if (FADE_OUT_CURRENT != 0) {{ /* the crater script's white flash: the scene would have faded it */
			fadeFromWhite(16);
		}}
		DW12_VISION_HELD = 0;
		return;
	}}
	entity = &PARTNER_ENTITY.digimonEntity.entity;
	DW12_VISION_PARTNER = PARTNER_ENTITY;
	DW12_VISION_PARA = PARTNER_PARA;
	DW12_VISION_LOCATION = entity->posData->location;
	DW12_VISION_ROTATION = entity->posData->rotation;
	DW12_VISION_VALUES[0] = HAS_IMMORTAL_HOUR;
	DW12_VISION_VALUES[1] = IMMORTAL_HOUR;
	DW12_VISION_VALUES[2] = STOP_DISTANCE_TIMER;
	DW12_VISION_VALUES[3] = EVOLUTION_TARGET;
	DW12_VISION_VALUES[4] = HAS_USED_EVOITEM;
	/* as setDigimonRaised numbers them (the scene skips it in a vision; kept in case) */
	trigger = -1;
	if ((uint32_t)to < 0x3f) {{
		trigger = to + 0x200;
	}} else if ((uint32_t)(to - 180) < 44) {{
		trigger = to - 180 + 0x2d1;
	}}
	DW12_VISION_VALUES[5] = trigger;
	DW12_VISION_VALUES[6] = trigger >= 0 ? isTriggerSet(trigger) : 0;
	DW12_VISION_VALUES[7] = PARTNER_MODEL.useCount;

	/* F appears on the collision tile pstats 0xF7 / 0xF8 name (0xFF: where the partner stands), facing the Tamer */
	pos = DW12_VISION_LOCATION;
	tileX = readPStat(0xf7);
	tileZ = readPStat(0xf8);
	if (tileX < 100 && tileZ < 100) {{
		pos.vx = (tileX - 50) * 100 + 50;
		pos.vz = (50 - tileZ) * 100 - 50;
	}}
	dw12VisionPlace(from, &pos, &DW12_VISION_ROTATION);
	entityLookAtLocation(entity, &TAMER_ENTITY.entity.posData->location);
	setupEntityMatrix(1);

	DW12_VISION = 1;
	EVOLUTION_TARGET = to;
	partnerSetState(13);
	SOME_SCRIPT_SYNC_BIT = 0;
}}

/* EVL_applyEvolution in a vision: the model becomes T (staged by the scene), as initializeEvolvedPartner does, and
   nothing else changes. */
void dw12VisionSwapModel(void)
{{
	int32_t type;
	VECTOR pos;
	SVECTOR rot;

	type = EVO_SEQUENCE_DATA.digimonId;
	pos = PARTNER_ENTITY.digimonEntity.entity.posData->location;
	rot = PARTNER_ENTITY.digimonEntity.entity.posData->rotation;
	removeEntity(PARTNER_ENTITY.digimonEntity.entity.type, 1);
	ENTITY_TABLE[1] = NULL;
	removeObject((int16_t)type, 1);
	applyMMD(type, 3, &EVO_SEQUENCE_DATA.modelData);
	ENTITY_TABLE[1] = (Entity *)&PARTNER_ENTITY;
	initializeDigimonObject(type, 1, partnerTick);
	setEntityPosition(1, pos.vx, pos.vy, pos.vz);
	setEntityRotation(1, rot.vx, rot.vy, rot.vz);
	setupEntityMatrix(1);
	startAnimation(ENTITY_TABLE[1], 0);
}}

/* The scene's state 3, before the field and the other entities show again: the real partner back as it was. */
void dw12VisionRestore(void)
{{
	Entity entity;
	int32_t type;

	if (DW12_VISION != 1) {{
		return;
	}}
	type = DW12_VISION_PARTNER.digimonEntity.entity.type;
	dw12VisionPlace(type, &DW12_VISION_LOCATION, &DW12_VISION_ROTATION);
	entity = PARTNER_ENTITY.digimonEntity.entity; /* set up afresh for its model */
	entity.isOnMap = DW12_VISION_PARTNER.digimonEntity.entity.isOnMap;
	entity.isOnScreen = DW12_VISION_PARTNER.digimonEntity.entity.isOnScreen;
	entity.flatSprite = DW12_VISION_PARTNER.digimonEntity.entity.flatSprite;
	entity.flatTimer = DW12_VISION_PARTNER.digimonEntity.entity.flatTimer;
	PARTNER_ENTITY = DW12_VISION_PARTNER;
	PARTNER_ENTITY.digimonEntity.entity = entity;
	PARTNER_PARA = DW12_VISION_PARA;
	HAS_IMMORTAL_HOUR = DW12_VISION_VALUES[0];
	IMMORTAL_HOUR = (int8_t)DW12_VISION_VALUES[1];
	STOP_DISTANCE_TIMER = (int8_t)DW12_VISION_VALUES[2];
	HAS_USED_EVOITEM = (uint8_t)DW12_VISION_VALUES[4];
	if (DW12_VISION_VALUES[5] >= 0) {{
		if (DW12_VISION_VALUES[6]) {{
			setTrigger((uint16_t)DW12_VISION_VALUES[5]);
		}} else {{
			unsetTrigger((uint16_t)DW12_VISION_VALUES[5]);
		}}
	}}
	PARTNER_MODEL.useCount = DW12_VISION_VALUES[7];
	loadPartnerSounds(type); /* the scene loaded T's voice (bank 3) and battle sounds (bank 4) */
	startAnimation(&PARTNER_ENTITY.digimonEntity.entity, 0);
	if (DW12_VISION_HELD) {{ /* the Tamer where he stood at the flash, facing the same way (the scene turned him) */
		TAMER_ENTITY.entity.posData->location = DW12_VISION_TAMER_LOCATION;
		TAMER_ENTITY.entity.posData->rotation = DW12_VISION_TAMER_ROTATION;
		setupEntityMatrix(0);
		startAnimation(&TAMER_ENTITY.entity, 0);
	}}
	DW12_VISION = 2;
}}

/* partnerTickEvolving at the end of a vision. */
void dw12VisionFinish(void)
{{
	if (DW12_VISION == 1) {{
		dw12VisionRestore();
	}}
	EVOLUTION_TARGET = (int16_t)DW12_VISION_VALUES[3];
	DW12_VISION = 0;
	DW12_VISION_HELD = 0;
}}
"""


def partner_h(s):
    return G.rsub(s, r"\n#endif\s*$", HEADER.replace("\\", "\\\\") + "\n#endif\n", 1)


def partner_c(s):
    s = G.rep(s, "#include <dw/map.h>\n", "#include <dw/map.h>\n#include <dw/model.h>\n")
    # routine 11 beside routine 10 (a scripted evolution)
    s = G.rep(s, "\t\tEVOLUTION_TARGET = readPStat(PSTAT_254);\n\t\tpartnerSetState(13);\n\t\tSOME_SCRIPT_SYNC_BIT = 0;\n"
                 "\tdefault:\n",
              "\t\tEVOLUTION_TARGET = readPStat(PSTAT_254);\n\t\tpartnerSetState(13);\n\t\tSOME_SCRIPT_SYNC_BIT = 0;\n"
              "\t\tbreak;\n"
              f"\tcase {ROUTINE}: /* dw12 G11: a vision of pstat 0xFE's evolution (dw12VisionStart) */\n"
              "\t\tdw12VisionStart();\n\t\tbreak;\n"
              f"\tcase {HOLD}: /* dw12 G11: before a vision's flash: the Tamer's place noted (dw12VisionHold) */\n"
              "\t\tdw12VisionHold();\n\t\tbreak;\n\tdefault:\n")
    # a vision starts where the stand-in stands: no walk to the Tamer
    s = G.rep(s, "\t\tsetFishingDisabled();\n\t\tunsetCameraFollowPlayer();\n"
                 "\t\tentityLookAtLocation(&TAMER_ENTITY.entity,\n"
                 "                                     &PARTNER_ENTITY.digimonEntity.entity.posData->location);\n"
                 "\t\tstartAnimation(&PARTNER_ENTITY.digimonEntity.entity, 2);\n\t\tPARTNER_SUB_STATE = 1;\n",
              "\t\tsetFishingDisabled();\n\t\tunsetCameraFollowPlayer();\n"
              "\t\tentityLookAtLocation(&TAMER_ENTITY.entity,\n"
              "                                     &PARTNER_ENTITY.digimonEntity.entity.posData->location);\n"
              "\t\tif (DW12_VISION != 0) { /* dw12 G11: a vision starts where the stand-in is */\n"
              "\t\t\tgetEvoSequenceState((PartnerEntity*)ENTITY_TABLE[1], GENERAL_BUFFER_PTR, &PARTNER_PARA,\n"
              "\t\t\t                    EVOLUTION_TARGET, 0);\n"
              "\t\t\tEVO_SEQUENCE_UNUSED = 0;\n\t\t\tPARTNER_SUB_STATE = 2;\n\t\t\tbreak;\n\t\t}\n"
              "\t\tstartAnimation(&PARTNER_ENTITY.digimonEntity.entity, 2);\n\t\tPARTNER_SUB_STATE = 1;\n")
    s = G.rep(s, "\t\t\tstartGameTime();\n\t\t\tEVOLUTION_TARGET = -1;\n",
              "\t\t\tstartGameTime();\n\t\t\tEVOLUTION_TARGET = -1;\n"
              "\t\t\tif (DW12_VISION != 0) { /* dw12 G11: the vision is over */\n\t\t\t\tdw12VisionFinish();\n\t\t\t}\n")
    s = G.rep(s, "VECTOR TOILET_TARGET_POS2;\n", "VECTOR TOILET_TARGET_POS2;\n" + CODE)
    return s


def evl_c(s):
    s = G.rep(s, "\tEvoStatsGains *gains;\n\n\tgains = &EVOLUTION_STATS_GAINS[",
              "\tEvoStatsGains *gains;\n\n"
              "\tif (DW12_VISION != 0) { /* dw12 G11: a vision only shows the new Digimon (no stats, techs, raised flag,\n"
              "\t                          Tamer level or lifetime) */\n"
              "\t\tdw12VisionSwapModel();\n\t\treturn;\n\t}\n"
              "\tgains = &EVOLUTION_STATS_GAINS[")
    # the user (2026-10-18): "Just flash, 3d scene, done": the crater script's white flash stays up while the scene
    # blacks out the field (state 0, 32 frames: the stand-in would be seen there) and fades when the 3D scene begins
    s = G.rep(s, "\t\tdata->state = 1;\n\t\tEVL_setOtherEntitiesVisible(0);\n",
              "\t\tdata->state = 1;\n"
              "\t\tif (DW12_VISION != 0 && FADE_OUT_CURRENT != 0) { /* dw12 G11: out of the white flash */\n"
              "\t\t\tfadeFromWhite(16);\n\t\t}\n"
              "\t\tEVL_setOtherEntitiesVisible(0);\n")
    # and behind that white the field's 32-frame fade to black (map and Digimon palettes) needn't be watched: done at
    # once (both Digimon palette banks; the even frame 0x20 below does bank 0), so the white lasts about a second
    s = G.rep(s, "\tcase 0:\n\t\tif (frame < 0x20) {\n\t\t\talpha = lerp(0, 0xff, 0, 0x20, frame);\n",
              "\tcase 0:\n"
              "\t\tif (DW12_VISION != 0 && FADE_OUT_CURRENT != 0 && frame < 0x20) { /* dw12 G11: behind the white */\n"
              "\t\t\tEVL_fadeClutBank1((int16_t *)EVL_D_8006569C, partner, EVL_D_800679E4, 0, 0x20, 0x20);\n"
              "\t\t\tdata->timer = frame = 0x20;\n\t\t}\n"
              "\t\tif (frame < 0x20) {\n\t\t\talpha = lerp(0, 0xff, 0, 0x20, frame);\n")
    s = G.rep(s, "#include <dw/partner.h>\n", "#include <dw/partner.h>\n"
              "void fadeFromWhite(int16_t frames); /* dw12 G11 */\nextern int16_t FADE_OUT_CURRENT;\n")
    # in a vision the field comes back as it was: no "evolved" animation (0xB), and the scene ends at once (state 4
    # waited for that animation; the user: no emote, no "mini cutscene" of the Tamer looking at the partner)
    s = G.rep(s, "\t\tstartAnimation(&PARTNER_ENTITY.digimonEntity.entity, 0xb);\n",
              "\t\tif (DW12_VISION == 0) { /* dw12 G11: no \"evolved\" animation after a vision */\n"
              "\t\t\tstartAnimation(&PARTNER_ENTITY.digimonEntity.entity, 0xb);\n\t\t}\n")
    s = G.rep(s, "\tcase 4:\n\t\tif (partner->digimonEntity.entity.anim.animFrame == "
                 "partner->digimonEntity.entity.anim.frameCount) {\n",
              "\tcase 4:\n\t\tif ((DW12_VISION != 0) || /* dw12 G11: a vision ends at once */\n"
              "\t\t    (partner->digimonEntity.entity.anim.animFrame == "
              "partner->digimonEntity.entity.anim.frameCount)) {\n")
    return G.rep(s, "\tcase 3:\n\t\tdata->state = 4;\n",
                 "\tcase 3:\n"
                 "\t\tif (DW12_VISION != 0) { /* dw12 G11: the real partner back before the field shows again */\n"
                 "\t\t\tdw12VisionRestore();\n\t\t}\n"
                 "\t\tdata->state = 4;\n")


G.edit("include/dw/partner.h", partner_h)
G.edit("src/main/partner.c", partner_c)
G.edit("src/evl/evl.c", evl_c)
# a vision goes straight into the scene: no "!" bubble, no animation 1, no two waits of 55 frames (the user: "skip the
# bubble above the head ... Just flash, 3d scene, done"); a few frames for the overlay and the voice to load
G.edit("src/main/evl.c", lambda s: G.rep(G.rep(
    s, "#include \"common.h\"\n", "#include \"common.h\"\n\nextern int8_t DW12_VISION; /* dw12 G11 */\n"),
    "\tswitch (data->state) {\n\tcase 0:\n\t\tif ((evoSequenceAlwaysTrue(500) == 1) && (data->timer > 55)) {\n",
    "\tif (DW12_VISION != 0) { /* dw12 G11: a vision goes straight into the scene */\n"
    "\t\tif ((data->timer > 8) && (IS_LOAD_EVL_COMPLETE == 0)) {\n"
    "\t\t\tremoveObject(0x809, instanceId);\n\t\t\tstopBGM();\n\t\t\tEVL_initEvoSequence();\n\t\t\treturn;\n\t\t}\n"
    "\t\t++data->timer;\n\t\treturn;\n\t}\n"
    "\tswitch (data->state) {\n\tcase 0:\n\t\tif ((evoSequenceAlwaysTrue(500) == 1) && (data->timer > 55)) {\n"))
# the crater's touch cells (step-on 60 in File City South, screen 239: the vision plays when you step on the crack or
# against the crater's edge) answer X like the rim (press-X 90) around them: on the frame X is pressed, section 90
# runs instead of 60 (the user, 2026-10-19: the vision "should only play if you actually touch the crack or the wall")
TOUCH_SCREEN, TOUCH_VALUE, TALK_SECTION = 239, 60, 90
G.edit("src/main/tamer.c", lambda s: G.rep(
    s, "\t} else if ((trigger > 50) && (trigger < 80)) {\n\t\tif (IS_SCRIPT_PAUSED == 1) {\n"
       "\t\t\tcallScriptSection(CURRENT_SCRIPT_ID, trigger, 0);\n\t\t}\n",
    "\t} else if ((trigger > 50) && (trigger < 80)) {\n\t\tif (IS_SCRIPT_PAUSED == 1) {\n"
    f"\t\t\tif ((trigger == {TOUCH_VALUE}) && (CURRENT_SCREEN == {TOUCH_SCREEN}) &&\n"
    "\t\t\t    ((CHANGED_INPUT & CONFIRM_BUTTON) != 0)) { /* dw12 G11: X on the crater's touch cells */\n"
    f"\t\t\t\tcallScriptSection(CURRENT_SCRIPT_ID, {TALK_SECTION}, 0);\n"
    "\t\t\t} else {\n\t\t\t\tcallScriptSection(CURRENT_SCRIPT_ID, trigger, 0);\n\t\t\t}\n\t\t}\n"))
G.edit("src/main/partner_impl.c", lambda s: G.rep(
    s, "\tthunkLoadMMD(type, 3);\n\tENTITY_TABLE[1] = (Entity *)&PARTNER_ENTITY;\n\tinitializeDigimonObject(type, 1, partnerTick);\n",
    "\tDW12_VISION = 0; /* dw12 G11: no vision carried over from before a reset */\n"
    "\tDW12_VISION_HELD = 0;\n"
    "\tthunkLoadMMD(type, 3);\n\tENTITY_TABLE[1] = (Entity *)&PARTNER_ENTITY;\n\tinitializeDigimonObject(type, 1, partnerTick);\n"))

print(f"G11 visions: Digimon routine {ROUTINE}; " + ", ".join(f"{f} -> {t}" for t, f in VISIONS)
      + ("" if EGG is not None else " (no egg stand-in yet)"))
