# G7: walking screen changes use a wipe instead of the 2 x 20-tick fade: a line sweeps across in the direction of travel while the Tamer runs, the load happens under full cover, the line sweeps on to reveal the new screen (work/TRANSITIONS_PLAN.md).
#   python g7_patch_sources.py <dw1 decomp root> [--npc-textures npc_textures.json]
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dw1_src_edit as G  # noqa: E402

G.root = Path(sys.argv[1])

BLOCK = '''/* dw12 G7: walking screen changes wipe instead of fading (work/TRANSITIONS_PLAN.md). DW12_WIPE_ENABLED = 0
   restores the original fades, so both can be compared from the emulator. The wipe is drawn like the fade
   (renderFade: textured quads with the fade texel, subtractive darkens, additive is the bright line). */
#define DW12_WIPE_OBJ 0xfd0
#define DW12_WIPE_OUT 8         /* ticks to cover the screen */
#define DW12_WIPE_IN 8          /* ticks to reveal the new one */
#define DW12_NAME_TICKS 40      /* area name banner, only when the area name changes */

int8_t DW12_WIPE_ENABLED = 1;   /* initialized: the linker script drops new .bss */
int8_t DW12_WIPE_MODE = 1;      /* 1 covering, 2 revealing, 0 done (object only times the name banner) */
int8_t DW12_WIPE_RTL = 1;       /* 1: the line runs right to left */
int16_t DW12_WIPE_STEP = 1;
int16_t DW12_NAME_TIMER = 1;
int16_t DW12_NAME_MAP = 1;
extern int32_t DW12_PROF[8];
void dw12WipeRect(int32_t x0, int32_t x1, int32_t level, int32_t mode);
void dw12RenderWipe(int32_t instanceId);
void dw12TickWipe(int32_t instanceId);
int32_t dw12WipeDirection(void);
void dw12TickChangeMap(void);

void dw12WipeRect(int32_t x0, int32_t x1, int32_t level, int32_t mode)
{
	POLY_FT4 *prim;

	if (x0 < -160) {
		x0 = -160;
	}
	if (x1 > 160) {
		x1 = 160;
	}
	if (x1 <= x0 || level <= 0) {
		return;
	}
	prim = (POLY_FT4 *)GsGetWorkBase();
	SetPolyFT4(prim);
	SetSemiTrans(prim, 1);
	prim->tpage = GetTPage(0, mode, 896, 448);
	prim->clut = GetClut(256, 502);
	setXYWH(prim, x0, -120, x1 - x0, 240);
	setUVWH(prim, 250, 509, 2, 2);
	setRGB0(prim, level, level, level);
	AddPrim(&ACTIVE_ORDERING_TABLE->org[1], prim);
	prim++;
	GsSetWorkBase((PACKET *)prim);
}

void dw12RenderWipe(int32_t instanceId)
{
	int32_t n;
	int32_t x;
	int32_t side;
	int32_t k;

	if (DW12_WIPE_MODE == 0) {
		return;
	}
	n = (DW12_WIPE_MODE == 1) ? DW12_WIPE_OUT : DW12_WIPE_IN;
	x = 320 * DW12_WIPE_STEP / n;
	if (x > 320) {
		x = 320;
	}
	x = DW12_WIPE_RTL ? 160 - x : x - 160;
	/* covered side of the line: +1 = right of it (behind the line while covering, ahead of it while revealing) */
	side = ((DW12_WIPE_MODE == 1) == (DW12_WIPE_RTL != 0)) ? 1 : -1;
	/* drawn in reverse order of adding: the line ends up on top */
	dw12WipeRect(x - 2, x + 2, 160, 1);
	dw12WipeRect(x - 6, x - 2, 56, 1);
	dw12WipeRect(x + 2, x + 6, 56, 1);
	for (k = 0; k < 6; k++) {
		if (side > 0) {
			dw12WipeRect(x - 4 * (k + 1), x - 4 * k, 160 - 22 * (k + 1), 2);
		} else {
			dw12WipeRect(x + 4 * k, x + 4 * (k + 1), 160 - 22 * (k + 1), 2);
		}
	}
	if (side > 0) {
		dw12WipeRect(x, 160, 160, 2);
	} else {
		dw12WipeRect(-160, x, 160, 2);
	}
}

void dw12TickWipe(int32_t instanceId)
{
	/* the wipe runs itself like the fade (renderFadeIn): a map's head script may take the Tamer out of the
	   screen-change state, and the screen must still be revealed */
	if (DW12_WIPE_MODE == 1 && DW12_WIPE_STEP < DW12_WIPE_OUT) {
		DW12_WIPE_STEP++;
	} else if (DW12_WIPE_MODE == 2) {
		DW12_WIPE_STEP++;
		if (DW12_WIPE_STEP >= DW12_WIPE_IN) {
			DW12_WIPE_MODE = 0;
			FADE_PROTECTION = 0;
		}
	}
	if (DW12_NAME_TIMER > 0) {
		DW12_NAME_TIMER--;
		if (DW12_NAME_TIMER == 0) {
			removeObject(0xfa1, DW12_NAME_MAP);
		}
	}
	if (DW12_WIPE_MODE == 0 && DW12_NAME_TIMER <= 0) {
		removeObject(DW12_WIPE_OBJ, 0);
	}
}

int32_t dw12WipeDirection(void)
{
	SVECTOR a;
	SVECTOR b;
	long sa;
	long sb;
	long p;
	long flag;
	VECTOR *loc;
	int32_t ry;
	int32_t dx;

	loc = &TAMER_ENTITY.entity.posData->location;
	ry = TAMER_ENTITY.entity.posData->rotation.vy;
	a.vx = loc->vx;
	a.vy = loc->vy;
	a.vz = loc->vz;
	b.vx = loc->vx - ((rsin(ry) * 200) >> 12);    /* 200 units ahead (DW1 forward is -z) */
	b.vy = loc->vy;
	b.vz = loc->vz - ((rcos(ry) * 200) >> 12);
	SetRotMatrix(&GsWSMATRIX);
	SetTransMatrix(&GsWSMATRIX);
	RotTransPers(&a, &sa, &p, &flag);
	RotTransPers(&b, &sb, &p, &flag);
	dx = (int16_t)sb - (int16_t)sa;
	if (dx > 8) {
		return 1;                                  /* heading right: the camera "pans" right, line runs right to left */
	}
	if (dx < -8) {
		return 0;
	}
	return (int16_t)sa > 0;                        /* into or out of the screen: by which half he is in */
}

void dw12TickChangeMap(void)
{
	int32_t newArea;

	switch (TAMER_SUB_STATE) {
	case 0:
		FADE_PROTECTION = 1;
		DW12_WIPE_RTL = dw12WipeDirection();
		DW12_WIPE_MODE = 1;
		DW12_WIPE_STEP = 0;
		DW12_NAME_TIMER = 0;
		removeObject(DW12_WIPE_OBJ, 0);
		addObject(DW12_WIPE_OBJ, 0, (TickFunction)dw12TickWipe, (RenderFunction)dw12RenderWipe);
		startAnimationTamer(3);
		TAMER_SUB_STATE = 1;
		break;
	case 1:
		if (DW12_WIPE_STEP >= DW12_WIPE_OUT) {
			TAMER_SUB_STATE = 2;   /* full cover is on screen; the load runs next tick under it */
		}
		break;
	case 2:
		newArea = MAP_ENTRIES[TARGET_MAP].loadingName != MAP_ENTRIES[CURRENT_SCREEN].loadingName;
		removeObject(DW12_WIPE_OBJ, 0);
		changeMap(TARGET_MAP, CURRENT_EXIT);
		DW12_PROF[7] = VSync(-1);
		STORED_TAMER_POS = TAMER_ENTITY.entity.posData->location;
		DW12_WIPE_MODE = 2;
		DW12_WIPE_STEP = 0;
		addObject(DW12_WIPE_OBJ, 0, (TickFunction)dw12TickWipe, (RenderFunction)dw12RenderWipe);
		if (newArea) {
			addMapNameObject(TARGET_MAP);
			DW12_NAME_MAP = TARGET_MAP;
			DW12_NAME_TIMER = DW12_NAME_TICKS;
		}
		TAMER_SUB_STATE = 3;
		break;
	case 3:
		if (DW12_WIPE_MODE == 0) {   /* the wipe object finished the reveal */
			tamerSetState(0);
			partnerSetState(1);
			checkMapInteraction();
			STORED_TAMER_POS = TAMER_ENTITY.entity.posData->location;
			startGameTime();
		}
		break;
	}
}

'''


def tamer(s):
    s = G.rep(s, "void tamerTickChangeMap(void)\n{\n\tswitch (TAMER_SUB_STATE) {",
              BLOCK + "void tamerTickChangeMap(void)\n{\n\tif (DW12_WIPE_ENABLED != 0) {\n\t\tdw12TickChangeMap();\n"
              "\t\treturn;\n\t}\n\tswitch (TAMER_SUB_STATE) {")
    return s


G.edit("src/main/tamer.c", tamer)

# load profiling: VSync counts (60/s) at each step of a screen change, read by redux_transition_log.lua.
# [0] changeMap start  [1] loadMap start  [2] .MAP read done  [3] map entities / NPC models done
# [4] map sounds done  [5] .TFS read start  [6] .TFS read done  [7] changeMap returned (G7 wipe only)
PROF = "int32_t DW12_PROF[8] = { 1 }; /* dw12 G7: load profiling (VSync counts); initialized: new .bss is dropped */\n"


def map_c(s):
    s = G.rep(s, "void loadMap(int16_t mapId)\n{", PROF + "void loadMap(int16_t mapId)\n{")   # before its first use
    s = G.rep(s, "void changeMap(int16_t mapId, int16_t exitId)\n{\n\tunloadMap();",
              "void changeMap(int16_t mapId, int16_t exitId)\n{\n\tDW12_PROF[0] = VSync(-1);\n\tunloadMap();")
    s = G.rep(s, "\toffsets = (int32_t *)GENERAL_BUFFER_PTR;\n\tif (SKIP_MAP_FILE_READ == 0) {",
              "\tDW12_PROF[1] = VSync(-1);\n\toffsets = (int32_t *)GENERAL_BUFFER_PTR;\n\tif (SKIP_MAP_FILE_READ == 0) {")
    s = G.rep(s, "\t\treadFile(path, (void *)offsets);\n", "\t\treadFile(path, (void *)offsets);\n\t\tDW12_PROF[2] = VSync(-1);\n")
    s = G.rep(s, "\t\tresult = getMapSoundId(mapId);\n\t\tloadMapSounds(result);\n",
              "\t\tDW12_PROF[3] = VSync(-1);\n\t\tresult = getMapSoundId(mapId);\n\t\tloadMapSounds(result);\n"
              "\t\tDW12_PROF[4] = VSync(-1);\n")
    s = G.rep(s, "\treadFile(path, GENERAL_BUFFER_PTR);\n}",
              "\tDW12_PROF[5] = VSync(-1);\n\treadFile(path, GENERAL_BUFFER_PTR);\n\tDW12_PROF[6] = VSync(-1);\n}")
    return s


G.edit("src/main/map.c", map_c)

# read log: every CD read (file.c readFile / readFileSectors, the script's readFileSection, the async read queue) with
# its file name and start / end VSync count, in a 32-entry ring buffer for redux_transition_log.lua
READS = r'''/* dw12 G7: CD read log for load profiling (redux_transition_log.lua); initialized: new .bss is dropped */
typedef struct {
	char name[16];
	int32_t start;
	int32_t end;
} Dw12Read;

Dw12Read DW12_READS[32] = { { "", 1, 1 } };
int32_t DW12_READ_COUNT[4] = { 1 }; /* an array: this file's small data (.sdata) is dropped by the linker */
void dw12LogRead(char *path, int32_t start);

void dw12LogRead(char *path, int32_t start)
{
	Dw12Read *r;
	char *p;
	int32_t i;

	r = &DW12_READS[DW12_READ_COUNT[0] & 31];
	p = path;
	for (i = 0; path[i] != 0; i++) {
		if (path[i] == '\\' || path[i] == '/') {
			p = &path[i + 1];
		}
	}
	for (i = 0; i < 15 && p[i] != 0 && p[i] != ';'; i++) {
		r->name[i] = p[i];
	}
	r->name[i] = 0;
	r->start = start;
	r->end = VSync(-1);
	DW12_READ_COUNT[0]++;
}

'''
PROTO = "void dw12LogRead(char *path, int32_t start);\n"


def file_c(s):
    s = G.rep(s, "int32_t readFile(char *path, void *buffer)\n{\n\tFileLookup lookup;\n\tint32_t result;\n\n",
              READS + "int32_t readFile(char *path, void *buffer)\n{\n\tFileLookup lookup;\n\tint32_t result;\n"
              "\tint32_t dw12Start;\n\n\tdw12Start = VSync(-1);\n")
    s = G.rep(s, "\t\t\twhile ((result = CdReadSync(0, NULL)) > 0);\n\t\t} while (result != 0);\n\t}\n}\n\nint32_t loadTIMFile",
              "\t\t\twhile ((result = CdReadSync(0, NULL)) > 0);\n\t\t} while (result != 0);\n\t}\n"
              "\tdw12LogRead(path, dw12Start);\n}\n\nint32_t loadTIMFile")
    s = G.rep(s, "\t\t\tint32_t sectors)\n{\n\tFileLookup lookup;\n\tint32_t result;\n\n",
              "\t\t\tint32_t sectors)\n{\n\tFileLookup lookup;\n\tint32_t result;\n\tint32_t dw12Start;\n\n"
              "\tdw12Start = VSync(-1);\n")
    s = G.rep(s, "\t\t\t} while (CdRead(sectors, buffer, CdlModeSpeed) == 0);\n"
              "\t\t\twhile ((result = CdReadSync(0, NULL)) > 0);\n\t\t} while (result != 0);\n\t}\n}",
              "\t\t\t} while (CdRead(sectors, buffer, CdlModeSpeed) == 0);\n"
              "\t\t\twhile ((result = CdReadSync(0, NULL)) > 0);\n\t\t} while (result != 0);\n\t}\n"
              "\tdw12LogRead(path, dw12Start);\n}")
    return s


def script_interp(s):
    s = G.rep(s, "void readFileSection(char *filename, void *dest, uint32_t offset,\n                     uint32_t size)\n{\n"
              "\tCdlFILE file;\n\tchar path[64];\n\tuint8_t mode;\n\tint32_t sector;\n\n",
              PROTO + "void readFileSection(char *filename, void *dest, uint32_t offset,\n                     uint32_t size)\n{\n"
              "\tCdlFILE file;\n\tchar path[64];\n\tuint8_t mode;\n\tint32_t sector;\n\tint32_t dw12Start;\n\n"
              "\tdw12Start = VSync(-1);\n")
    return G.rep(s, "\twhile (CdReadSync(0, 0) > 0)\n\t\t;\n}", "\twhile (CdReadSync(0, 0) > 0)\n\t\t;\n"
                 "\tdw12LogRead(filename, dw12Start);\n}")


def file_queue(s):
    # async reads: logged from issue to completion (the queue keeps running while the game ticks)
    s = G.rep(s, "void tickFileReadQueue(int32_t unused)\n{", PROTO + "int32_t DW12_QUEUE_START[4] = { 1 };\n"
              "void tickFileReadQueue(int32_t unused)\n{")
    s = G.rep(s, "\t\t\t\t(u_long *)req->targetBuffer, CdlModeSpeed) == 0);\n\n\t\treq->state = 1;",
              "\t\t\t\t(u_long *)req->targetBuffer, CdlModeSpeed) == 0);\n\t\tDW12_QUEUE_START[0] = VSync(-1);\n\n"
              "\t\treq->state = 1;")
    return G.rep(s, "\t\tresult = CdReadSync(1, NULL);\n\t\tif (result == 0) {\n",
                 "\t\tresult = CdReadSync(1, NULL);\n\t\tif (result == 0) {\n"
                 "\t\t\tdw12LogRead(req->filename, DW12_QUEUE_START[0]);\n")


def with_libetc(fn):
    """VSync is declared in libetc.h, which these files do not include (the build requires prototypes)."""
    return lambda s: fn(G.rep(s, "#include <libcd.h>\n", "#include <libcd.h>\n#include <libetc.h>\n"))


G.edit("src/main/file.c", with_libetc(file_c))
G.edit("src/main/script_interp.c", with_libetc(script_interp))
G.edit("src/main/file_queue.c", with_libetc(file_queue))

print("G7 source changes applied: walking screen changes wipe (DW12_WIPE_ENABLED toggles the original fades)")

# NPC loading: with --npc-textures, each Digimon's texture slot is read from DW12NPC.BIN, directly in front of its
# model (g3_build.py), so loadMMD's two reads are back to back instead of two long seeks
if "--npc-textures" in sys.argv:
    tex = {int(k): v for k, v in json.loads(Path(sys.argv[sys.argv.index("--npc-textures") + 1]).read_text()).items()}
    count = max(tex) + 1
    table = ",\n".join("\t" + ", ".join(f"0x{tex.get(t, 0):06x}" for t in range(r, min(r + 8, count)))
                       for r in range(0, count, 8))
    READ_SECTORS = r"""/* dw12 G7: read sectors at an absolute disc position (texture slots in DW12NPC.BIN) */
void dw12ReadSectors(int32_t sector, void *buffer, int32_t count);

void dw12ReadSectors(int32_t sector, void *buffer, int32_t count)
{
	CdlLOC pos;
	int32_t result;
	int32_t dw12Start;

	dw12Start = VSync(-1);
	CdIntToPos(sector, &pos);
	do {
		do {
			while (CdControl(CdlSetloc, (u_char *)&pos, NULL) == 0);
		} while (CdRead(count, buffer, CdlModeSpeed) == 0);
		while ((result = CdReadSync(0, NULL)) > 0);
	} while (result != 0);
	dw12LogRead("npc texture slot", dw12Start);   /* > 8 bytes: this file's small data is dropped */
}

"""

    def file_c2(s):
        return G.rep(s, "int32_t loadTIMFile(char *path, void *buffer)\n{", READ_SECTORS +
                     "int32_t loadTIMFile(char *path, void *buffer)\n{")

    def model_c(s):
        decl = (f"/* dw12 G7: disc sector of each type's texture slot in DW12NPC.BIN (0 = read ALLTIM.TIM) */\n"
                f"int32_t DW12_TEX_SECTOR[{count}] = {{\n{table}\n}};\n"
                "void dw12ReadSectors(int32_t sector, void *buffer, int32_t count);\n")
        s = G.rep(s, "void loadDigimonTexture(int32_t digiType, char *path,\n                        ModelComponent *component)\n{",
                  decl + "void loadDigimonTexture(int32_t digiType, char *path,\n                        ModelComponent *component)\n{")
        return G.rep(s, "\treadFileSectors(fileName, buffer, digiType * 9, 9);\n\tuploadModelTexture(buffer, component);",
                     f"\tif (digiType >= 0 && digiType < {count} && DW12_TEX_SECTOR[digiType] != 0) {{\n"
                     "\t\tdw12ReadSectors(DW12_TEX_SECTOR[digiType], buffer, 9);\n\t} else {\n"
                     "\t\treadFileSectors(fileName, buffer, digiType * 9, 9);\n\t}\n\tuploadModelTexture(buffer, component);")

    G.edit("src/main/file.c", file_c2)
    G.edit("src/main/model.c", model_c)
    print(f"G7 NPC loading: {len(tex)} texture slots read beside their models")



# The fifth NPC species' palette (2026-10-20, the HUD colour bug): loadMMD / loadMMDAsync give NPC model slot k its
# texture CLUT block (16 x 16) at (32 + 16k, 488); slot 4's (96, 488) is SYSTEM_W.TIM's CLUT block (ETCTIM.BIN, loaded
# only at game start and when a game loads): renderStatusBars reads (96, 498 / 500 / 503) and the menus' type / tech
# icons rows 488-490. A screen with five NPC species (File City's plaza in the roof scene, the market at night with
# Myotismon) overwrote it for the rest of the session: olive bars, dark green faces. Slot 4 gets (240, 488) instead
# (clutPage 0x7A0F), free in 54 VRAM dumps (no disc TIM, no code there; 176 is battle effect slots 12-15, 288 / 304
# STDDAT); slots 0-3 are unchanged. Everything else follows clutPage: the CLUT upload (uploadModelTexture), the model
# primitives (clutPage - 0x7A00) and the flattened sprite (clutPage + 0x3C0).
def npc_clut(s):
    old = "\t\tm->clutPage = ((((k << 4) + 0x20) >> 4) & 0x3F) | 0x7A00;\n"
    new = ("\t\tm->clutPage = k == 4 ? 0x7A0F : (((((k << 4) + 0x20) >> 4) & 0x3F) | 0x7A00); "
           "/* dw12 G7: slot 4 at (240, 488), not the HUD's (96, 488) */\n")
    return G.rep(s, old, new, count=2)


G.edit("src/main/model.c", npc_clut)
print("G7 NPC palettes: model slot 4's CLUT at (240, 488) (slots 0-3 at 32 + 16k, 488 as before)")
