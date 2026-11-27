# Build DW1 natively for Windows with the WSL MinGW i686 gcc: stage the decomp sources (plus an optional mod diff), apply the native source fixes, compile against work/native/sdk, link one exe and check its DLL imports.
#   wsl -d Ubuntu-24.04 -- python3 /mnt/c/Users/Bouncy/Desktop/projekt/dw12/work/tools/native_build.py
#       [--patch work/patches/NAME.diff] [--name NAME] [-j 16] [--compile-only] [--only REGEX] [-v]
import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import native_layout as L  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DW1 = REPO / "work/dw1"
NATIVE = REPO / "work/native"
SDK = NATIVE / "sdk"
HOST = NATIVE / "host"
SDL = REPO / "work/ext/sdl3/SDL3-3.4.18/i686-w64-mingw32"
PSYQ_INCLUDE = DW1 / "external/psyq_headers/mw_lib41/include"
CC, OBJCOPY, OBJDUMP = "i686-w64-mingw32-gcc", "i686-w64-mingw32-objcopy", "i686-w64-mingw32-objdump"
LD = "i686-w64-mingw32-ld"
# The image starts at the PS1's own RAM address (sdk/include/dw1_native.h): Ps1_Ram is 0x80000000, so PS1
# addresses are native pointers and pointers have the PS1's sign (a large-address-aware 32-bit exe). A
# 24-bit GPU packet link needs every global in one 16 MB window: no ASLR, an image smaller than 16 MB.
IMAGE_BASE = 0x80000000
NETWORK_DLLS = {"ws2_32.dll", "wsock32.dll", "winhttp.dll", "wininet.dll", "urlmon.dll", "dnsapi.dll", "iphlpapi.dll",
                "mswsock.dll", "netapi32.dll", "httpapi.dll", "winsock.dll"}
STAGED = ["src", "include", "text", "tools/gen_text.py", "config/us/overlay.ld", "mk/version/us.mk"]
SKIPPED = {"src/main/_psstart.c"}   # the PS1 C runtime start (MIPS assembly); host/main.c replaces it

COMMON_FLAGS = ["-g", "-fno-omit-frame-pointer", "-fno-strict-aliasing", "-fwrapv", "-fno-common", "-mno-ms-bitfields",
                "-mpreferred-stack-boundary=4", "-fmax-errors=0", "-fno-diagnostics-show-caret"]
GAME_FLAGS = COMMON_FLAGS + [
    "-std=gnu11", "-O1", "-finput-charset=UTF-8", "-fexec-charset=CP932",
    "-fdata-sections", "-malign-data=abi",   # one section per variable, PS1 alignment: native_layout.py
    "-DLANGUAGE_C", "-D_LANGUAGE_C", "-DVERSION_US", "-include", "dw1_native.h",
    "-Wall", "-Wno-unused-variable", "-Wno-unused-but-set-variable", "-Wno-missing-braces", "-Wno-unused-function",
    "-Wno-pointer-sign", "-Wno-parentheses", "-Wno-char-subscripts", "-Wno-builtin-declaration-mismatch",
    "-Wno-unknown-pragmas", "-Wno-unused-label", "-Wno-unused-value", "-Wno-maybe-uninitialized",
    "-Werror=implicit-function-declaration"]
NATIVE_FLAGS = COMMON_FLAGS + ["-std=gnu11", "-O2", "-Wall", "-DDW1_NATIVE_SDK"]

# Native source fixes: fixed PS1 RAM addresses become arena addresses. The masks 0x80000000 are not addresses.
ADDRESS_CAST = re.compile(r"\(\(\s*([A-Za-z_][\w \t]*?\*+)\s*\)\s*(0x80(?!000000)[0-9a-fA-F]{6})\s*\)")
ADDRESS_DEFINE = re.compile(r"^(#define[ \t]+\w+[ \t]+)(0x80(?!000000)[0-9a-fA-F]{6})[ \t]*$", re.M)
# (file, old, new): exact text fixes; each old text must occur exactly once in the staged file.
EXACT_FIXES = [
    ("src/main/game_menu.c", "int32_t strlen(char *s);\n", ""),   # the host <string.h> declares it
    # drawString2 (US) moves a full-width space (0x8140) by the advance of the glyph before it, which a line's first
    # space doesn't have: the PS1 kept it in $s6, 0 from the start code (_psstart; no caller up to main sets it), so
    # the line starts at the left. Native, it was an unset local: the stack's leftovers moved lines that start with a
    # space (" !!! " in the Amida Forest, 18:6/15/24) to random places, a new one on each redraw
    ("src/main/script_textbox.c", "\tuint16_t adv;\n#endif\n\tuint16_t glyph;\n",
     "\tuint16_t adv = 0;   /* native: the PS1's $s6 */\n#endif\n\tuint16_t glyph;\n"),
    # setupMap sets MAP_CLUTS only for the screen's own palettes; dusk and night (updateTimeOfDay) load [1] and [2].
    # MIHA03 (screen 21, unused: no exit or script leads there, only the test menu's warp list) has one palette, so
    # those kept the last screen's pointers, into GENERAL_BUFFER's new map data: noise at dusk and night. A screen
    # with fewer than three palettes now uses its first for the others (day colours all day)
    ("src/main/map.c", "\t\tMAP_CLUTS[i] = data;\n\t\tdata += 128;\n\t}\n",
     "\t\tMAP_CLUTS[i] = data;\n\t\tdata += 128;\n\t}\n"
     "\tfor (; i < 3; i++) {\n\t\tMAP_CLUTS[i] = MAP_CLUTS[0];   /* native: a screen with fewer palettes */\n\t}\n"),
    # room for partner models larger than the PS1 had (game/model_room.c): the partner's MMD buffer, and the
    # evolution / hatch staging area (TIM + MMD), which on the PS1 sits at the fixed address 0x80020000 (as the
    # address rewrite in apply_fixes leaves it)
    ("src/main/model.c", "extern uint8_t PARTNER_MODEL_BUFFER[];\n",
     "extern uint8_t PARTNER_MODEL_BUFFER[];\n#define PARTNER_MODEL_BUFFER Native_PartnerModelBuffer   /* native */\n"),
    ("src/evl/evl.c", "#define EVL_MMD_BUFFER\t((uintptr_t)PS1_RAM(0x80020000))\n",
     "#define EVL_MMD_BUFFER\t((int32_t)Native_EvoModelBuffer)   /* native */\n"),
    ("src/dooa/dooa.c", "#define DOOA_MMD_BUFFER\t\t((uintptr_t)PS1_RAM(0x80020000))\n",
     "#define DOOA_MMD_BUFFER\t\t((int32_t)Native_EvoModelBuffer)   /* native */\n"),
    # partner skeletons of up to 40 bones (the PS1's 34; the evolution's shard order EVL_D_80067994 and
    # PARTNER_WIREFRAME_SUB already hold 40): room for more tech anchors (dw1_new_species.py NATIVE_PARTNER_BONES);
    # bigger than their PS1 slots, native_layout.py keeps them out of the PS1 layout
    ("src/main/main.c", "MomentumData PARTNER_MOMENTUM_DATA[34];\nPositionData PARTNER_POSITION_DATA[34];\n",
     "MomentumData PARTNER_MOMENTUM_DATA[40];   /* native: 34 */\nPositionData PARTNER_POSITION_DATA[40];\n"),
    # an overlay load restores the overlay's variables, as the PS1's file read over its area does
    ("src/main/utils2.c", "\tuint8_t *nv;\n\n\tif (!isAsync) {\n",
     "\tuint8_t *nv;\n\n\tPs1_OverlayLoad(REL_BIN_FILES[lib - 1]);\n\tif (!isAsync) {\n"),
    # the F1 menu's fixed prosperity (game/devmenu_game.c Dev_SetProsperity): while pstat 0x0F has bit 0x80 set (a
    # saved pstat no script or game code uses: 0x00-0x22 go into the save), every recount of the city's prosperity
    # (at load, at save, Recruit all) gives its low 7 bits instead, so a value set for testing survives saving,
    # loading and restarting; Dev_ClearProsperity clears 0x0F and recounts
    ("src/main/main.c", "\twritePStat(1, pp);\n\tpp = readPStat(3);\n",
     "\twritePStat(1, pp);\n\tif (readPStat(0x0f) & 0x80) {\n"
     "\t\twritePStat(1, readPStat(0x0f) & 0x7f);   /* native: the F1 menu's fixed prosperity */\n\t}\n"
     "\tpp = readPStat(3);\n"),
    # movies can be skipped (--no-movies: test runs keep their timing)
    ("src/main/utils2.c", "\tMOV_playMovie(movieId);\n", "\tif (Host_MoviesOn())\n\t\tMOV_playMovie(movieId);\n"),
    # getEFEDATEntry is declared void, and its callers read the CdlLOC pointer CdIntToPos leaves in the
    # return register (into its own dead stack frame); return that pointer, to a static
    ("src/main/efe.c", "void getEFEDATEntry();\n", "CdlLOC *getEFEDATEntry();\n"),
    ("src/main/efe.c", "void getEFEDATEntry(int32_t id)\n{\n\tint32_t sector;\n\tCdlLOC loc;\n",
     "CdlLOC *getEFEDATEntry(int32_t id)\n{\n\tint32_t sector;\n\tstatic CdlLOC loc;\n"),
    ("src/main/efe.c", "\tCdIntToPos(sector, &loc);\n", "\treturn CdIntToPos(sector, &loc);\n"),
    # flipTextboxPage ends without a return after it flips: the PS1 then returns the caller's v0, in every
    # caller a box pointer or the menu tick's own address (tickUIBox calls through v0), so the menus count the
    # flip frame as busy, and tickItemKeeperWindow (which tests for 1) does not. 2 gives those same decisions.
    ("src/main/script_common.c", "\tentry->flipCount++;\n\tentry->pageReady = 0;\n}\n",
     "\tentry->flipCount++;\n\tentry->pageReady = 0;\n\treturn 2;\n}\n"),
    # Values the PS1 takes from a register the C never sets (work/tools/native_call_audit.py finds such calls; the
    # PS1 values are worked out from its machine code, game/ps1_registers.c). On the PC these read stray stack words.
    # praise and scold: the US code calls handlePraiseScold() without its state (4 scold, 15 praise); the PS1 still
    # has partnerTickPraiseScold's own argument in a0 there (a scold counted as a praise on the PC: discipline -5)
    ("src/main/partner.c", "\t\t\thandlePraiseScold();\n", "\t\t\thandlePraiseScold(partnerState);\n"),
    # getFreshEvolutionTarget leaves its result unset for any type but the four babies (the PS1 returns a register);
    # the game only asks for those, the test menu's preview asks for any Fresh (mod babies included)
    ("src/main/evolution.c", "int16_t getFreshEvolutionTarget(int32_t currentDigimon) {\n  int32_t result;\n",
     "int16_t getFreshEvolutionTarget(int32_t currentDigimon) {\n  int32_t result = -1;\n"),
    # a deserved scold (ITEM_SCOLD_FLAG 1: the partner refused an item, or pooped outside a toilet) never sets
    # happinessDelta: the PS1 adds register s1 (the partner's slot in WORLD_OBJECTS there)
    ("src/main/partner_impl.c", "\t\t\tdisciplineDelta = 8;\n\t\t\tITEM_SCOLD_FLAG = 2;\n",
     "\t\t\tdisciplineDelta = 8;\n\t\t\tITEM_SCOLD_FLAG = 2;\n\t\t\thappinessDelta = Native_PartnerObjectSlot();\n"),
    # renderString's shadow (9th argument) left out: in renderCardCount the PS1 reads the slot that holds the saved
    # return address (non-zero: a shadow); in renderEvoChartDetail the slot the line drawing above set to 0
    ("src/main/game_menu.c", "\trenderString(0, 0x6b, 0x4c, 0xc, 0xc, 0xd8, 0xc, 0);\n",
     "\trenderString(0, 0x6b, 0x4c, 0xc, 0xc, 0xd8, 0xc, 0, 1);\n"),
] + [("src/main/game_menu.c", call, call.replace(", 4);", ", 4, 0);")) for call in (
    "renderString(3, -0x14, -0x4f, 0x24, 0xc, 0, 0x18, 4);", "renderString(0, -0x5b, 0x3a, 0x2e, 0xc, 0x24, 0x18, 4);",
    "renderString(0, -0x63, 0x3a, 0x3e, 0xc, 0x52, 0x18, 4);", "renderString(0, -0x5b, 0x3a, 0x2f, 0xc, 0, 0x24, 4);",
    "renderString(0, -0x64, 0x3a, 0x41, 0xc, 0x2f, 0x24, 4);", "renderString(0, -0x64, 0x3a, 0x41, 0xc, 0, 0x3c, 4);",
    "renderString(0, -0x5c - ((len - 4) * 6), 0x4d, 0x78, 0xc, 0, 0x30, 4);")] + [
    # setActiveAnim(0xc) without the animation (this file declares it with one parameter): the PS1 passes a1 as
    # scriptNPCStartAnimation leaves it
    ("src/main/script_interp.c", "void setActiveAnim(int32_t state);\n", "void setActiveAnim(uint8_t scriptId, int8_t animId);\n"),
    ("src/main/script_interp.c", "\t\tscriptNPCStartAnimation(actorId, (animationId + 1) << 1);\n\t\tsetActiveAnim(0xc);\n",
     "\t\tscriptNPCStartAnimation(actorId, (animationId + 1) << 1);\n"
     "\t\tsetActiveAnim(0xc, Native_NPCStartAnimationA1(actorId, (animationId + 1) << 1));\n"),
    ("src/main/script_interp.c", "\t\tscriptNPCStartAnimation(actorId, animationId);\n\t\tsetActiveAnim(0xc);\n",
     "\t\tscriptNPCStartAnimation(actorId, animationId);\n"
     "\t\tsetActiveAnim(0xc, Native_NPCStartAnimationA1(actorId, animationId));\n"),
    # an animation's texture copy (eye and mouth frames): MoveImage's x and y both come from one word, x read
    # before the ++ that y does; C leaves the order of arguments open, the PS1 compiler goes left to right, gcc
    # did y first, so x came from the next word and the frames landed beside the eyes
    ("src/main/anim.c", "\t\t\tMoveImage(&rect,\n\t\t\t\t  anim->textureX + ((**instrPtrPtr & 0xff00) >> 8),\n"
     "\t\t\t\t  anim->textureY + (*(*instrPtrPtr)++ & 0xff));\n",
     "\t\t\t{\n\t\t\t\tint32_t dx = anim->textureX + ((**instrPtrPtr & 0xff00) >> 8);\n"
     "\t\t\t\tint32_t dy = anim->textureY + (*(*instrPtrPtr)++ & 0xff);\n"
     "\t\t\t\tMoveImage(&rect, dx, dy);\n\t\t\t}\n"),
    # A finisher's move once its charge-up ends (NO_AI_FLAG set, timer at 0) is started without `tech` being set; the
    # PS1 then reads the caller's s3 (and only for MOVE_DATA[tech].unk3 & 2: a short flee block). Use the queued move
    # itself: deterministic and inside MOVE_DATA (the PC read a stray stack word, any index). Battle, arena, VS.
] + [(f, fn + "\n{\n\tint16_t tech;\n\n\tif (NO_AI_FLAG != 0) {\n",
      fn + "\n{\n\tint16_t tech = entityGetTechFromAnim(&digimon->entity, fighter->queuedAnim);\n\n\tif (NO_AI_FLAG != 0) {\n")
     for f, fn in (("src/btl/battle_main.c", "void BTL_startQueuedMove(DigimonEntity *digimon, DigimonEntity *target, "
                                             "FighterData *fighter)"),
                   ("src/std/std_main.c", "void STD_startQueuedMove(DigimonEntity *digimon, DigimonEntity *target, "
                                          "FighterData *fighter)"),
                   ("src/vs/vs_main.c", "void VS_startFighterMove(DigimonEntity *digimon, DigimonEntity *target, "
                                        "FighterData *fighter)"))] + [
    # Battle Mode's input tick calls VS___tickVSInput() without the player: the PS1 passes its own a0, the input
    # object's instance id (the tick functions get it from tickObjects)
    ("src/vs/vs_combat.c", "void VS__tickVSInput(void);\n", "void VS__tickVSInput(int32_t instanceId);\n"),
    ("src/vs/vs_combat.c", "void VS__tickVSInput(void)\n{\n\tif (GAME_STATE == 4) {\n\t\tVS___tickVSInput();\n",
     "void VS__tickVSInput(int32_t instanceId)\n{\n\tif (GAME_STATE == 4) {\n\t\tVS___tickVSInput(instanceId);\n"),
    # test trace of the battle effect interpreter (work/native/game, DW1_EFE_LOG)
    ("src/btl/battle_effect.c", "\tEFE_SCRIPT_PTR = (int16_t *)script;\n",
     "\tEFE_SCRIPT_PTR = (int16_t *)script;\n\tNative_TraceEFE(EFE_SCRIPT_PTR, -1);\n"),
    ("src/btl/battle_effect.c", "\t\tEFE_SCRIPT_CURRENT_VALUE = **(int16_t **)&EFE_SCRIPT_PTR;\n",
     "\t\tEFE_SCRIPT_CURRENT_VALUE = **(int16_t **)&EFE_SCRIPT_PTR;\n"
     "\t\tNative_TraceEFE(EFE_SCRIPT_PTR, EFE_SCRIPT_CURRENT_VALUE);\n"),
    # test trace of the map script interpreter: each op, each IF condition (work/native/game, DW1_SCRIPT_LOG)
    ("src/main/script_interp.c", "\t\top = *SCRIPT_POINTER++;\n",
     "\t\top = *SCRIPT_POINTER++;\n\t\tNative_TraceScript(ACTIVE_SCRIPT, SCRIPT_POINTER - 1);\n"),
    ("src/main/script_interp.c", "\t\tif (condOp & 0x80) {\n",
     "\t\tNative_TraceScriptCond(condOp, cond);\n\t\tif (condOp & 0x80) {\n"),
    # HD backgrounds: the map tiles and map overlays (not snowflakes) are marked as background art, which the HD
    # drawing takes from a smooth copy of their texture page (sdk/gpu_hd.c)
    ("src/main/map.c", "\t\t\tAddPrim(&ot[0xfff], prim);\n", "\t\t\tAddPrim(&ot[0xfff], prim);\n\t\t\tNative_MapPrim(prim, 1);\n"),
    ("src/main/overworld.c", "\t\t\t\tAddPrim(&org[instances->orderValue], prim);\n",
     "\t\t\t\tAddPrim(&org[instances->orderValue], prim);\n"
     "\t\t\t\tif ((instances->flag & 0x80) == 0) {\n\t\t\t\t\tNative_MapPrim(prim, 2);\n\t\t\t\t}\n"),
    # test log of tech timing (work/native/game, DW1_HIT_LOG): each animation start at slot 0x2E+ (techs, VBlank) and
    # each attack object a battle effect creates (the hit), to compare an animation's strike with its damage
    ("src/main/anim.c", "\tanim->loopEndFrame = 1;\n\tanim->animId = animId;\n",
     "\tNative_TraceHit(1, (int)entity->type, animId, boneCount);\n\tanim->loopEndFrame = 1;\n\tanim->animId = animId;\n"),
    ("src/main/graphics.c", "\tif (i == 0x10) {\n\t\treturn 0;\n\t}\n\tATTACK_OBJECTS[i].victimId = victimId;\n",
     "\tif (i == 0x10) {\n\t\treturn 0;\n\t}\n\tNative_TraceHit(2, casterId, victimId, effectId);\n"
     "\tATTACK_OBJECTS[i].victimId = victimId;\n"),
    # test log of the battle's tech effects once loaded (work/native/game, DW1_BTL_LOG)
    ("src/main/btl.c", "\thandleBattleIdle(&PARTNER_ENTITY.digimonEntity,\n\t\t\t &PARTNER_ENTITY.digimonEntity.stats, 0);\n"
     "\tGAME_STATE = 2;\n",
     "\tNative_LogBattleLoad(LOAD_EFE_STATE, moveList, efeList);\n\thandleBattleIdle(&PARTNER_ENTITY.digimonEntity,\n"
     "\t\t\t &PARTNER_ENTITY.digimonEntity.stats, 0);\n\tGAME_STATE = 2;\n"),
]

# Native changes to mod code (work/tools/g*_patch_sources.py): (file, marker, old, new), applied when the file has the
# marker (a build with that mod code), else skipped.
SWEEP_RENDER = '''/* native (work/tools/native_build.py): the map loads in no time, so there is no black cover. One sweep goes
   from the old screen to the new one: behind the line the new screen, ahead of it the old screen's last frame,
   which sdk/wipe.c draws into this frame after its ordering table. */
#define DW12_SWEEP 10           /* ticks for the line to cross the screen */
#define DW12_WALK_PAUSE 30      /* VBlanks (0.5 s) without walking after a change: a direction still held from the
                                   last screen does not walk the Tamer straight on (tamerTickWalkingState) */
int32_t DW12_WALK_PAUSE_FROM = -1000;   /* VSync count of the last change */
int8_t DW12_SWEEP_DIR = 0;              /* the side the new screen comes in from: 0 left, 1 right, 2 top, 3 bottom */
int32_t DW12_DPAD = 0;                  /* the D-pad the player last walked with (PadRead bits), and when */
int32_t DW12_DPAD_AT = -1000;
#define DW12_DPAD_RECENT 180            /* VBlanks (3 s): long enough for an exit script's walk to its warp point */
extern int32_t DRAWING_OFFSET_X;
extern int32_t DRAWING_OFFSET_Y;
void dw12RenderSweep(void);

int32_t dw12WalkPaused(void)
{
	return VSync(-1) - DW12_WALK_PAUSE_FROM < DW12_WALK_PAUSE;
}

/* tamerTickWalkingState, every frame the player walks: the D-pad is screen-relative in DW1, so it says which way
   on screen the player goes */
void dw12NoteDpad(void)
{
	if ((POLLED_INPUT & 0xf000) != 0) {
		DW12_DPAD = POLLED_INPUT & 0xf000;
		DW12_DPAD_AT = VSync(-1);
	}
}

/* The side the new screen comes in from: the side the player walked toward on screen (left, right, top, bottom).
   It is the D-pad the player last walked with: an exit that runs a script walks the Tamer on to its warp point
   first, so his facing at the change can point another way (File City's way to the forest ends walking down).
   A diagonal picks the screen edge of the two that the Tamer is nearer. Without recent walking (a story warp)
   his heading decides, projected on screen: up or down when that is the larger move. */
int32_t dw12SweepDirection(void)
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
	int32_t dy;
	int32_t vertical;
	int32_t horizontal;
	int32_t sx;
	int32_t sy;
	int32_t dir;

	loc = &TAMER_ENTITY.entity.posData->location;
	ry = TAMER_ENTITY.entity.posData->rotation.vy;
	a.vx = loc->vx;
	a.vy = loc->vy;
	a.vz = loc->vz;
	b.vx = loc->vx - ((rsin(ry) * 200) >> 12);
	b.vy = loc->vy;
	b.vz = loc->vz - ((rcos(ry) * 200) >> 12);
	SetRotMatrix(&GsWSMATRIX);
	SetTransMatrix(&GsWSMATRIX);
	RotTransPers(&a, &sa, &p, &flag);
	RotTransPers(&b, &sb, &p, &flag);
	dx = (int16_t)sb - (int16_t)sa;
	dy = (int16_t)(sb >> 16) - (int16_t)(sa >> 16);   /* screen y grows downward */
	if (VSync(-1) - DW12_DPAD_AT < DW12_DPAD_RECENT) {
		vertical = (DW12_DPAD & 0x1000) ? 2 : (DW12_DPAD & 0x4000) ? 3 : -1;
		horizontal = (DW12_DPAD & 0x8000) ? 0 : (DW12_DPAD & 0x2000) ? 1 : -1;
		dir = vertical < 0 ? horizontal : vertical;
		if (vertical >= 0 && horizontal >= 0) {
			/* the Tamer on the picture (the GTE projects around the drawing origin) */
			sx = (int16_t)sa + DRAWING_OFFSET_X;
			sy = (int16_t)(sa >> 16) + DRAWING_OFFSET_Y;
			sx = horizontal == 0 ? sx : 320 - sx;          /* distance to the left or right edge */
			sy = vertical == 2 ? sy : 240 - sy;            /* distance to the top or bottom edge */
			dir = sy * 320 < sx * 240 ? vertical : horizontal;   /* nearer, in screen proportion */
		}
		Native_WipeLogDirection(CURRENT_SCREEN, ry, dx, dy, DW12_DPAD, dir);
		return dir;
	}
	dir = dw12WipeDirection();   /* 1: right, 0: left */
	if ((dy < 0 ? -dy : dy) > (dx < 0 ? -dx : dx) && (dy > 8 || dy < -8)) {
		dir = dy > 0 ? 3 : 2;
	}
	Native_WipeLogDirection(CURRENT_SCREEN, ry, dx, dy, 0, dir);
	return dir;
}

void dw12RenderSweep(void)
{
	int32_t n;
	int32_t p;

	if (GAME_STATE != 0) {
		return;   /* not the field any more (a battle): the sweep ends (dw12TickWipe) */
	}
	n = DW12_SWEEP_DIR >= 2 ? 240 : 320;    /* picture rows or columns to cross */
	p = n * DW12_WIPE_STEP / DW12_SWEEP;    /* how far the line has come */
	/* the old screen ahead of the line; sdk/wipe.c draws the line too */
	if (DW12_SWEEP_DIR & 1) {
		Native_WipeShow(DW12_SWEEP_DIR >= 2, 0, n - p, n - p);   /* from the right or the bottom */
	} else {
		Native_WipeShow(DW12_SWEEP_DIR >= 2, p, n, p);           /* from the left or the top */
	}
}

/* 1 while a sweep runs (its object, which steps it, still exists) */
int32_t dw12SweepRunning(void)
{
	int32_t i;

	if (DW12_WIPE_MODE != 3) {
		return 0;
	}
	for (i = 0; i < NUM_WORLD_OBJECTS; i++) {
		if (WORLD_OBJECTS[i].objectId == DW12_WIPE_OBJ) {
			return 1;
		}
	}
	return 0;
}

/* The area name, in a small dialogue-style box that drops down from the top once the sweep is done, stays 2 s and
   slides back up (the PS1 showed the name on its black loading screen). sdk/banner.c keeps the name's pixels: the
   text area it is drawn into is shared with dialogue boxes and menus. */
#define DW12_BANNER_OBJ 0xfd1
#define DW12_BANNER_IN 6        /* ticks to drop in (and to slide out) */
#define DW12_BANNER_HOLD 40     /* ticks fully shown (2 s) */
int16_t DW12_BANNER_T = 0;
int16_t DW12_BANNER_W = 0;      /* the name's width in pixels */
extern char *MAP_NAME_PTR[];
void renderUIBoxBorder(RECT *rect, int32_t layer);
void drawLine2P(int32_t color, int32_t x0, int32_t y0, int32_t x1, int32_t y1, int32_t layer, int32_t blend);

void dw12TickBanner(int32_t instanceId)
{
	DW12_BANNER_T++;
	if (GAME_STATE != 0 || DW12_BANNER_T >= DW12_SWEEP + 2 * DW12_BANNER_IN + DW12_BANNER_HOLD) {
		removeObject(DW12_BANNER_OBJ, 0);
	}
}

void dw12RenderBanner(int32_t instanceId)
{
	RECT r;
	GsBOXF box;
	int32_t t;
	int32_t hidden;

	t = DW12_BANNER_T - DW12_SWEEP;   /* after the sweep */
	if (t < 0 || GAME_STATE != 0) {
		return;
	}
	if (t < DW12_BANNER_IN) {
		hidden = DW12_BANNER_IN - t;                               /* dropping in */
	} else if (t < DW12_BANNER_IN + DW12_BANNER_HOLD) {
		hidden = 0;
	} else {
		hidden = t - DW12_BANNER_IN - DW12_BANNER_HOLD + 1;        /* sliding out */
	}
	/* UI layers draw around the screen centre (main.c applyDrawOffset) */
	r.w = DW12_BANNER_W + 16;
	r.h = 20;
	r.x = -(r.w / 2);
	if (r.x < -78) {
		r.x = -78;   /* a long name: right of the clock (top left, to x 77) */
	}
	r.y = -116 - (r.h + 4) * hidden * hidden / (DW12_BANNER_IN * DW12_BANNER_IN);   /* eased */
	/* as renderUIBoxStatic draws a dialogue box (colour 1, see-through) */
	renderUIBoxBorder(&r, 1);
	drawLine2P(0x20202, r.x + 3, r.y + 3, r.x + 3, r.y + r.h - 3, 1, 0);
	drawLine2P(0x20202, r.x + r.w - 4, r.y + 3, r.x + r.w - 4, r.y + r.h - 3, 1, 0);
	box.attribute = 0x40000000;
	box.r = 0x2d;
	box.g = 0x38;
	box.b = 0x40;
	box.x = r.x + 4;
	box.y = r.y + 3;
	setWH(&box, r.w - 8, r.h - 3);
	GsSortBoxFill(&box, ACTIVE_ORDERING_TABLE, 1);
	Native_BannerShow(r.x + 8 + 160, r.y + 4 + 120);   /* the name, in picture coordinates */
}

void dw12StartBanner(int32_t mapId)
{
	removeObject(DW12_BANNER_OBJ, 0);
	Native_BannerBegin();
	drawString(MAP_NAME_PTR[MAP_ENTRIES[mapId].loadingName], 0, 0);
	DW12_BANNER_W = Native_BannerEnd(0x80, 0x80, 0x80);   /* TEXT_COLORS[0], as renderMapName */
	DW12_BANNER_T = 0;
	addObject(DW12_BANNER_OBJ, 0, (TickFunction)dw12TickBanner, (RenderFunction)dw12RenderBanner);
}

/* Keeps the old screen's last frame, loads the new map now and starts the sweep; the area-name banner when the
   area changes (and a script change asks for the name). */
void dw12StartSweep(int32_t mapId, int32_t exitId, int32_t showName)
{
	int32_t newArea;

	FADE_PROTECTION = 1;
	DW12_SWEEP_DIR = dw12SweepDirection();   /* on the old map, before it goes */
	removeObject(DW12_WIPE_OBJ, 0);
	Native_WipeSnapshot();
	newArea = MAP_ENTRIES[mapId].loadingName != MAP_ENTRIES[CURRENT_SCREEN].loadingName;
	changeMap(mapId, exitId);
	if (newArea && showName) {
		dw12StartBanner(mapId);
	}
	DW12_PROF[7] = VSync(-1);
	DW12_WALK_PAUSE_FROM = VSync(-1);
	STORED_TAMER_POS = TAMER_ENTITY.entity.posData->location;
	DW12_WIPE_MODE = 3;
	/* a walking exit changes the map during tickObjects, after gameLoop set the camera's origin and view, so this
	   loop's frame of the new map is drawn with the old ones: step 0 keeps that frame under the old screen and the
	   line (-1: the new object ticks this loop). A scripted change (tickScript, before) only loses one frame. */
	DW12_WIPE_STEP = -1;
	addObject(DW12_WIPE_OBJ, 0, (TickFunction)dw12TickWipe, (RenderFunction)dw12RenderWipe);
}

/* A scripted map change (WARP_TO: doors, step-on exits, story moves; map.c scriptTickChangeMap) sweeps like a
   walking exit instead of fading. 0 while the last sweep still runs. */
int32_t dw12ScriptSweep(int16_t mapId, int16_t exitId, int32_t showName)
{
	if (dw12SweepRunning()) {
		return 0;
	}
	stopGameTime();   /* as fadeToBlack */
	dw12StartSweep(mapId, exitId, showName == 1);
	return 1;
}

'''
WIPE_RENDER_HEAD = ("void dw12RenderWipe(int32_t instanceId)\n{\n\tint32_t n;\n\tint32_t x;\n\tint32_t side;\n\tint32_t k;\n\n"
                    "\tif (DW12_WIPE_MODE == 0) {\n\t\treturn;\n\t}\n")
WIPE_TICK = ("\tif (DW12_WIPE_MODE == 1 && DW12_WIPE_STEP < DW12_WIPE_OUT) {\n\t\tDW12_WIPE_STEP++;\n"
             "\t} else if (DW12_WIPE_MODE == 2) {\n\t\tDW12_WIPE_STEP++;\n\t\tif (DW12_WIPE_STEP >= DW12_WIPE_IN) {\n")
WIPE_START = ("\tcase 0:\n\t\tFADE_PROTECTION = 1;\n\t\tDW12_WIPE_RTL = dw12WipeDirection();\n\t\tDW12_WIPE_MODE = 1;\n"
              "\t\tDW12_WIPE_STEP = 0;\n\t\tDW12_NAME_TIMER = 0;\n\t\tremoveObject(DW12_WIPE_OBJ, 0);\n"
              "\t\taddObject(DW12_WIPE_OBJ, 0, (TickFunction)dw12TickWipe, (RenderFunction)dw12RenderWipe);\n"
              "\t\tstartAnimationTamer(3);\n\t\tTAMER_SUB_STATE = 1;\n\t\tbreak;\n")
SWEEP_START = '''	case 0:
		if (dw12SweepRunning()) {
			break;   /* an exit right after a change: the last sweep ends first, else its line is frozen in */
		}
		dw12StartSweep(TARGET_MAP, CURRENT_EXIT, 1);   /* native: one sweep, no black cover */
		TAMER_SUB_STATE = 3;
		break;
'''
SCRIPT_CHANGE = ("int32_t scriptTickChangeMap(int16_t mapId, int16_t exitId, int32_t showName)\n{\n"
                 "\tswitch (SCRIPT_MAP_CHANGE_STATE) {\n\tcase 0:\n\t\tfadeToBlack(20);\n")
SCRIPT_SWEEP = '''int32_t dw12ScriptSweep(int16_t mapId, int16_t exitId, int32_t showName);
extern int8_t DW12_WIPE_ENABLED;
extern int16_t FADE_IN_CURRENT;

int32_t scriptTickChangeMap(int16_t mapId, int16_t exitId, int32_t showName)
{
	switch (SCRIPT_MAP_CHANGE_STATE) {
	case 0:
		/* native (work/tools/native_build.py): the map loads in no time, so no fades: one sweep as for walking
		   exits (tamer.c dw12ScriptSweep), the area name in its banner. While a fade runs (the screen is already black after
		   fleeing a battle, which warps back through here) the original fade does the change. */
		if (DW12_WIPE_ENABLED != 0 && FADE_OUT_CURRENT == 0 && FADE_IN_CURRENT == 0) {
			PREVIOUS_EXIT = CURRENT_EXIT;
			if (dw12ScriptSweep(mapId, exitId, showName) == 0) {
				break;   /* the last sweep still runs */
			}
			tamerSetState(6);
			if (IS_SCRIPT_PAUSED == 1) {
				partnerSetState(1);
				tamerSetState(0);
				setCameraFollowPlayer();
			}
			checkMapInteraction();
			return 1;
		}
		fadeToBlack(20);
'''
WALK_HEAD = "void tamerTickWalkingState(void)\n{\n\tint16_t rotation;\n\tint16_t quadrant;\n\n\ttickTamerWaypoints();\n"
WALK_DPAD = "\t\tsetPartnerIdling();\n\t\treturn;\n\t}\n\n\tif (((POLLED_INPUT & 0x1000) != 0) ||\n"
WALK_END = "\t}\n\n\tcheckItemPickup();\n\tcheckMapInteraction();\n"
# A slide (ENTITY_MOVE_TO types 8 / 9, ENTITY_MOVE_TO_AXIS 0xe; not the camera ones 10, 11, 0xf, not walks) ticked
# while a screen-change sweep still runs (dw12SweepRunning, tamer.c: walking exits and scripted WARP_TOs alike) was
# started by the new screen's load: its section 0xFE runs right away, and nothing else can start a script then (the
# walk pause, no talking). Retail ran such a slide under the black of the change; here it is ticked to its end at
# once with the game's own tick function (the same steps, so the same end spot, tickEntityMoveTo's one-step
# overshoot included), at most 1024 steps (a slide whose step rounds to 0 never ends, in retail too: left as it is).
MOVE_SLIDE_HELPER = '''int32_t dw12SweepRunning(void);   /* native (tamer.c) */
int32_t dw12LoadSlide(ScriptCameraMovement *movement);

/* native (work/tools/native_build.py): 1 when this slide was run to its end now, under a screen-change sweep */
int32_t dw12LoadSlide(ScriptCameraMovement *movement)
{
	int32_t n;
	int32_t done;

	if ((movement->type != 8 && movement->type != 9 && movement->type != 0xe) || !dw12SweepRunning()) {
		return 0;
	}
	done = 0;
	for (n = 0; n < 1024 && !done; n++) {
		if (movement->type == 8) {
			done = tickEntityMoveTo(movement->entityId, 0xff, movement->posX, movement->posY, movement->speed, 0);
		} else if (movement->type == 9) {
			done = tickEntityMoveTo(movement->entityId, movement->target, 0, 0, movement->speed, 0);
		} else {
			done = tickEntityMoveToAxis(movement->entityId, movement->posX, movement->target, movement->speed, 0);
		}
	}
	Native_LogLoadSlide(movement->type, movement->entityId, n, done);
	return done;
}

'''

MOD_FIXES = [
    # an evolution's shards go to a larger native scratch (game/model_room.c), so the new species' full models
    # shatter whole instead of losing every part past EVL_D_80066274's 5436 B (G10's bound check moves with it)
    ("src/evl/evl.c", "dw12 G10: room left in the shard scratch", "\tEVL_setScratchTop((int32_t)EVL_D_80066274);\n",
     "\tEVL_setScratchTop((int32_t)Native_ShardScratch);   /* native */\n"),
    ("src/evl/evl.c", "dw12 G10: room left in the shard scratch", "> (int32_t)EVL_D_80066274 + 5436) {\n",
     "> (int32_t)Native_ShardScratch + NATIVE_SHARD_ROOM) {   /* native */\n"),
    # walking pauses for 0.5 s after a screen change (dw12WalkPaused): only the walking code loses the D-pad
    ("src/main/tamer.c", "void dw12TickChangeMap(void)", WALK_HEAD,
     "int32_t dw12WalkPaused(void);\nvoid dw12NoteDpad(void);\n\n" +
     WALK_HEAD.replace("\tint16_t quadrant;\n", "\tint16_t quadrant;\n\tuint32_t held;\n")),
    ("src/main/tamer.c", "void dw12TickChangeMap(void)", WALK_DPAD,
     WALK_DPAD.replace("\n\tif (((POLLED_INPUT", "\n\theld = POLLED_INPUT;\n\tif (dw12WalkPaused()) {\n"
                       "\t\tPOLLED_INPUT &= ~0xf000;   /* native: no walking just after a screen change */\n\t}\n"
                       "\tdw12NoteDpad();   /* native: which way the player walks, for the screen-change sweep */\n"
                       "\tif (((POLLED_INPUT")),
    ("src/main/tamer.c", "void dw12TickChangeMap(void)", WALK_END,
     WALK_END.replace("\tcheckItemPickup();\n", "\tPOLLED_INPUT = held;\n\tcheckItemPickup();\n")),
    # G7 wipe (g7_patch_sources.py) on instant loads: one sweep from the old screen to the new one (mode 3)
    ("src/main/tamer.c", "void dw12TickChangeMap(void)", WIPE_RENDER_HEAD,
     SWEEP_RENDER + WIPE_RENDER_HEAD + "\tif (DW12_WIPE_MODE == 3) {\n\t\tdw12RenderSweep();\n\t\treturn;\n\t}\n"),
    ("src/main/tamer.c", "void dw12TickChangeMap(void)", WIPE_TICK,
     WIPE_TICK.replace("(DW12_WIPE_MODE == 2)", "(DW12_WIPE_MODE == 2 || DW12_WIPE_MODE == 3)")
     .replace(">= DW12_WIPE_IN)", ">= (DW12_WIPE_MODE == 3 ? DW12_SWEEP : DW12_WIPE_IN) || "
              "(DW12_WIPE_MODE == 3 && GAME_STATE != 0))")),
    ("src/main/tamer.c", "void dw12TickChangeMap(void)", WIPE_START, SWEEP_START),
    # scripted map changes (doors, step-on exits such as Green Gym to File City) sweep too
    ("src/main/map.c", "int32_t DW12_PROF[8]", SCRIPT_CHANGE, SCRIPT_SWEEP),
    # G11's shadows in the plaza's lake are map overlays to the HD drawing too (a smooth copy of their page, as the
    # river shadows of Coelamon's screen they come from)
    ("src/main/overworld.c", "dw12 G11: Coelamon's shadows",
     "\t\tAddPrim(&ACTIVE_ORDERING_TABLE->org[DW12_SHADOW_STATE[1]], prim); /* dw12 G11: Coelamon's shadows */\n",
     "\t\tAddPrim(&ACTIVE_ORDERING_TABLE->org[DW12_SHADOW_STATE[1]], prim); /* dw12 G11: Coelamon's shadows */\n"
     "\t\tNative_MapPrim(prim, 2);   /* native */\n"),
    # G11's eyes in the Battle Tower's crowd: map overlays to the HD drawing too (the picture's eyes were before)
    ("src/main/overworld.c", "dw12 G11: the tower's eyes",
     "\t\tAddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: the tower's eyes */\n",
     "\t\tAddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: the tower's eyes */\n"
     "\t\tNative_MapPrim(prim, 2);   /* native */\n"),
    # G11's falling data in the Data Arena: map overlays to the HD drawing too (D77's streak sprites, as the eyes)
    ("src/main/overworld.c", "dw12 G11: the arena's falling data",
     "\t\t\tAddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: the arena's falling data */\n",
     "\t\t\tAddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: the arena's falling data */\n"
     "\t\t\tNative_MapPrim(prim, 2);   /* native */\n"),
    # G11's ground details in File City (the crack's puddle): map overlays to the HD drawing too, as the shadows
    ("src/main/overworld.c", "dw12 G11: File City's ground details",
     "\tAddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: File City's ground details */\n",
     "\tAddPrim(&ACTIVE_ORDERING_TABLE->org[0xffe], prim); /* dw12 G11: File City's ground details */\n"
     "\tNative_MapPrim(prim, 2);   /* native */\n"),
    # test log of G11's balance factors: each hit's damage before and after them (work/native/game, DW1_DMG_LOG)
    ("src/btl/battle_main.c", "dw12 G11: Megas at the caps, the final boss",
     "\tdmg = dw12BalanceDamage(attacker, defender, dmg); /* dw12 G11: Megas at the caps, the final boss */\n",
     "\t{\n\t\tint32_t dw12Before = dmg;   /* native */\n"
     "\t\tdmg = dw12BalanceDamage(attacker, defender, dmg); /* dw12 G11: Megas at the caps, the final boss */\n"
     "\t\tNative_LogDamage(attacker, defender, move, dw12Before, dmg);   /* native */\n\t}\n"),
    # ... and each poison tick (retail code: max HP x 1-3 %, not through the factors), in the same log
    ("src/btl/battle_main.c", "dw12 G11: Megas at the caps, the final boss",
     "\t\t\t\tdmg = stats->base.hp * (randomLimit(3) + 1) / 100;\n",
     "\t\t\t\tdmg = stats->base.hp * (randomLimit(3) + 1) / 100;\n"
     "\t\t\t\tNative_LogPoison(entity, dmg);   /* native */\n"),
    # the sweep of a screen change shows the new screen at once, where the PS1 was black for a second: a slide that a
    # screen's load starts (section 0xFE: ENTITY_MOVE_TO, ENTITY_MOVE_TO_ENTITY, ENTITY_MOVE_TO_AXIS, no camera) and
    # that retail ran under that black runs to its end in its first tick instead (the market's Betamon leaving the
    # fountain, 2026-10-27; MOVE_SLIDE_HELPER)
    ("src/main/script_interp.c", "dw12LogRead", "void tickScriptedMovement(int32_t slot)\n{",
     MOVE_SLIDE_HELPER + "void tickScriptedMovement(int32_t slot)\n{"),
    ("src/main/script_interp.c", "dw12LogRead",
     "\tScriptCameraMovement *movement = &SCRIPT_MOVEMENT[slot];\n\tint32_t done;\n\n\tswitch (movement->type) {\n",
     "\tScriptCameraMovement *movement = &SCRIPT_MOVEMENT[slot];\n\tint32_t done;\n\n"
     "\tif (dw12LoadSlide(movement)) {\n\t\tdone = 1;   /* native: run to its end under the sweep */\n"
     "\t} else switch (movement->type) {\n"),
]


def log(msg):
    print(msg, flush=True)


def units(mk_text):
    """{UNIT: [c files]} from the *_C_SRC lists of mk/version/us.mk."""
    out, lines, i = {}, mk_text.splitlines(), 0
    while i < len(lines):
        m = re.match(r"^(\w+)_C_SRC\s*:=", lines[i])
        if m:
            files = []
            while lines[i].rstrip().endswith("\\"):
                i += 1
                f = lines[i].strip().rstrip("\\").strip()
                if f:
                    files.append(f)
            out[m.group(1)] = files
        i += 1
    return out


def overlay_bases(ld_text):
    """{overlay name: PS1 load address} from config/us/overlay.ld."""
    return {name.lower(): int(addr, 16) for addr, name in
            re.findall(r"OVERLAY\s+(0x[0-9A-Fa-f]+)\s*:\s*NOCROSSREFS\s*\{\s*\.(\w+)\s*\{", ld_text)}


def apply_fixes(root):
    """Rewrite fixed PS1 RAM addresses in the staged sources; returns the list of changes."""
    changes = []
    for p in sorted((root / "src").rglob("*.[ch]")) + sorted((root / "include").rglob("*.h")):
        text = p.read_text(encoding="utf-8", errors="surrogateescape")
        new = ADDRESS_CAST.sub(lambda m: f"(({m.group(1)})PS1_RAM({m.group(2)}))", text)
        new = ADDRESS_DEFINE.sub(lambda m: f"{m.group(1)}((uintptr_t)PS1_RAM({m.group(2)}))", new)
        if new != text:
            n = sum(1 for a, b in zip(text.splitlines(), new.splitlines()) if a != b)
            changes.append(f"{p.relative_to(root)}: {n} line(s)")
            p.write_text(new, encoding="utf-8", errors="surrogateescape")
    fixes = [(rel, None, old, new) for rel, old, new in EXACT_FIXES] + MOD_FIXES
    for rel, marker, old, new in fixes:
        p = root / rel
        text = p.read_text(encoding="utf-8", errors="surrogateescape")
        if marker is not None and marker not in text:
            continue   # a build without that mod code
        if text.count(old) != 1:
            sys.exit(f"native fix for {rel} expects its text once, found {text.count(old)}: {old!r}")
        p.write_text(text.replace(old, new), encoding="utf-8", errors="surrogateescape")
        changes.append(f"{rel}: exact fix")
    return changes


def sync(src_root, dst_root):
    """Copy src_root over dst_root, writing only files whose bytes changed (keeps mtimes for incremental builds)."""
    seen, changed = set(), 0
    for p in src_root.rglob("*"):
        if p.is_file():
            rel = p.relative_to(src_root)
            seen.add(rel)
            d, data = dst_root / rel, p.read_bytes()
            if not d.exists() or d.read_bytes() != data:
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_bytes(data)
                changed += 1
    if dst_root.exists():
        for d in list(dst_root.rglob("*")):
            if d.is_file() and d.relative_to(dst_root) not in seen:
                d.unlink()
    return changed


def stage(out, patch, jobs):
    tmp = Path(tempfile.mkdtemp(prefix="dw1native-"))
    try:
        tar = subprocess.run(["git", "-C", str(DW1), "archive", "--format=tar", "HEAD"] + STAGED,
                             capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(tmp, filter="data")
        if patch:
            r = subprocess.run(["patch", "-p1", "-s", "--no-backup-if-mismatch", "-d", str(tmp), "-i", str(patch)],
                               capture_output=True, text=True)
            if r.returncode:
                sys.exit(f"{patch} does not apply:\n{r.stdout}{r.stderr}")
        yamls = sorted(p for p in (tmp / "text").rglob("*.yaml") if len(p.relative_to(tmp / "text").parts) >= 2)

        def gen(y):
            dst = Path("build/us/psx/generated/text") / y.relative_to(tmp / "text").with_suffix(".h")
            (tmp / dst).parent.mkdir(parents=True, exist_ok=True)
            return y, subprocess.run([sys.executable, "tools/gen_text.py", "us", str(y.relative_to(tmp)), str(dst)],
                                     cwd=tmp, capture_output=True, text=True)
        with ThreadPoolExecutor(jobs) as ex:
            for y, r in ex.map(gen, yamls):
                if r.returncode:
                    sys.exit(f"gen_text failed for {y.relative_to(tmp)}:\n{r.stdout}{r.stderr}")
        changes = apply_fixes(tmp)
        n = sync(tmp, out / "src")
        log(f"staged {'clean decomp' if not patch else patch.name}: {len(yamls)} text headers, "
            f"{len(changes)} files with fixed addresses rewritten, {n} files changed since the last build")
        for c in changes:
            log(f"  address fix: {c}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# SDK data tables the native SDK reads (retail Psy-Q tables inside DW1; generated from the decomp's local asm, never
# committed): (asm file under DW1/asm/us, label, C name).
PSYQ_TABLES = [("main/data/psyq/libgte.data.s", "rsin_tbl", "Psyq_rsin_tbl"),
               ("main/data/psyq/libgte.data.s", "rcossin_tbl", "Psyq_rcossin_tbl"),
               ("main/data/psyq/libgte.data.s", "ratan_tbl", "Psyq_ratan_tbl"),
               ("main/data/psyq/libgte.data.s", "SQRT", "Psyq_SQRT")]
DATA_DIRECTIVE = re.compile(r"^\s*(?:/\*.*?\*/)?\s*\.(word|short|half|byte)\s+(.+?)\s*$")


def asm_label_bytes(path, label):
    """The bytes of one data label in a spimdisasm .s file (.word / .short / .byte with numeric values)."""
    out, inside = bytearray(), False
    for line in Path(path).read_text(errors="replace").splitlines():
        s = line.strip()
        if re.match(rf"^dlabel(?:_section)?\s+{label}$", s):
            inside = True
            continue
        if inside and re.match(rf"^enddlabel(?:_section)?\s+{label}$", s):
            return bytes(out)
        if inside:
            m = DATA_DIRECTIVE.match(line)
            if m:
                size = {"word": 4, "short": 2, "half": 2, "byte": 1}[m.group(1)]
                for v in m.group(2).split(","):
                    out += (int(v.strip(), 0) & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
    sys.exit(f"label {label} not found in {path}")


def gen_tables(out):
    """out/gen/psyq_tables.c from the decomp's asm (written only when it changes)."""
    lines = ["/* Generated by native_build.py from the decomp's asm (retail Psy-Q tables). Not committed. */"]
    for rel, label, cname in PSYQ_TABLES:
        data = asm_label_bytes(DW1 / "asm/us" / rel, label)
        vals = [int.from_bytes(data[i:i + 2], "little", signed=True) for i in range(0, len(data) - 1, 2)]
        lines.append(f"const short {cname}[{len(vals)}] = {{")
        lines += ["    " + ", ".join(str(v) for v in vals[i:i + 16]) + "," for i in range(0, len(vals), 16)]
        lines.append("};")
    text = "\n".join(lines) + "\n"
    dst = out / "gen/psyq_tables.c"
    if not dst.exists() or dst.read_text() != text:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
    return dst


def gen_warps(out):
    """out/gen/warps_gen.c: the test menu's Warp list. Places first (one per area name, File City through Jijimon's
    house so the town's stage is the game's own choice, then screens the mod adds), then every screen. Rows and names
    from this build's sources (mod screens included), each screen's arrival exit from the retail disc (the first exit
    with an arrival point; 0 for files the disc does not have). Written only when it changes; not committed."""
    sys.path.insert(0, str(REPO / "work/tools"))
    import dw1_map as M
    from dw1_disc import iso_files
    src = re.sub(r"/\*.*?\*/", "", (out / "src/src/main/map.c").read_text(encoding="utf-8"), flags=re.S)
    ptr = src[src.index("char *MAP_NAME_PTR"):]
    ptr = ptr[:ptr.index("};")]
    ids, skip = [], False
    for line in ptr.splitlines()[1:]:
        t = line.strip()
        if t.startswith("#if !VERSION_IS(US)"):
            skip = True
        elif t.startswith("#else") or t.startswith("#endif"):
            skip = False
        elif t.startswith("STR_MAP_NAME_") and not skip:
            ids.append(t.rstrip(","))
    yaml = (out / "src/text/main/map.yaml").read_text(encoding="utf-8")
    text = dict(re.findall(r"\n    (STR_MAP_NAME_\w+):\n(?:      .*\n)*?      en_us: \"?(.*?)\"?\n", yaml))
    names = [text.get(i, i).strip() for i in ids]
    body = src[src.index("MapEntry MAP_ENTRIES"):]
    rows = [(n, m.group(1), int(re.findall(r"0x[0-9a-fA-F]+", m.group(2))[5], 16))
            for n, m in enumerate(re.finditer(r'\{\s*"(\w*)",((?:\s*0x[0-9a-fA-F]+,?){6})', body))]
    disc = REPO / "Digimon World (USA).bin"
    files = iso_files(str(disc), by_path=True) if disc.exists() else {}
    by_name = {path.rsplit("/", 1)[-1]: path for path in files}   # the game finds files by name only
    exits = {}
    for n, f, _ in rows:
        stem = by_name.get(f"{f}.MAP")
        if not f:
            continue
        exits[n] = 0
        if stem:
            mp = M.read_file(str(disc), files, stem)
            k = struct.unpack_from("<I", mp, 0)[0] // 4
            offs = struct.unpack_from(f"<{k}I", mp, 0)
            v = struct.unpack_from("<60h", mp, offs[k - 2])   # MapWarps: spawn x[10], y[10], z[10], ...
            exits[n] = next((i for i in range(10) if v[i] or v[20 + i]), 0)
    lname = {n: ln for n, _, ln in rows}
    name = lambda n: names[lname[n]] if lname[n] < len(names) else f"#{lname[n]}"  # noqa: E731
    retail = {n for n, f, _ in rows if f and f"{f}.MAP" in by_name}
    # the committed map.c (g3_build may have the working tree patched while this runs)
    map_c = subprocess.run(["git", "-C", str(DW1), "show", "HEAD:src/main/map.c"], capture_output=True, text=True,
                           encoding="utf-8").stdout
    clean = re.findall(r'\{\s*"(\w*)",', map_c.split("MapEntry MAP_ENTRIES")[1])
    added = {n for n, f, _ in rows if f and n not in retail and (n >= len(clean) or clean[n] != f)}   # rows the mod adds
    rows = [r for r in rows if r[0] in retail or r[0] in added or not r[1]]   # retail rows without a file: no warp
    places, seen = [], set()
    for n, f, ln in rows:
        if not f or ln in seen or n not in retail:
            continue
        seen.add(ln)
        if name(n) == "File City":
            places.append((218, exits.get(218, 0), "File City (Jijimon's house)"))
        elif name(n) != "Jijimon's house":
            places.append((n, exits[n], name(n)))
    places += [(n, exits[n], f"New: {name(n)} ({f})") for n, f, _ in rows if n in added]
    every = [(n, exits[n], f"{n:3d} {f:<9s} {name(n)}") for n, f, _ in rows if f]
    allw = places + every
    esc = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
    lines = ["/* Generated by native_build.py (gen_warps): the test menu's Warp list. Not committed. */",
             f"const int DW12_WARP_COUNT = {len(allw)};", f"const int DW12_WARP_PLACES = {len(places)};",
             "const short DW12_WARP_SCREEN[] = { " + ", ".join(str(w[0]) for w in allw) + " };",
             "const signed char DW12_WARP_EXIT[] = { " + ", ".join(str(w[1]) for w in allw) + " };",
             "const char *const DW12_WARP_LABEL[] = {"] + [f'    "{esc(w[2])}",' for w in allw] + ["};"]
    out_text = "\n".join(lines) + "\n"
    dst = out / "gen/warps_gen.c"
    if not dst.exists() or dst.read_text() != out_text:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(out_text)
    return dst


def gen_anim_review(out):
    """out/gen/anim_review_gen.c: the review list of the test menu's Anims page ('Play the fixed animations', host/
    devmenu.c), from work/species/anim_review.json (its _comment explains the entries). One row per slot: the type
    (a species.json stem is 181 + its place in the list, as the builder numbers them; or the entry's own "type"), the
    slot (0xFE: every tech slot of the type, expanded by the menu), the tour part (group), pending or fixed, the note.
    A missing file gives an empty list; an entry the generator cannot read is left out with a warning. Written only
    when it changes; not committed."""
    import json
    src = REPO / "work/species/anim_review.json"
    stems = {}
    try:
        for i, sp in enumerate(json.loads((REPO / "work/species/species.json").read_text(encoding="utf-8"))["species"]):
            stems[sp["stem"].upper()] = 181 + i
    except (OSError, ValueError, KeyError) as e:
        log(f"anim review: species.json unreadable ({e}); only numeric types")
    entries = []
    if src.exists():
        try:
            entries = json.loads(src.read_text(encoding="utf-8")).get("entries", [])
        except ValueError as e:
            log(f"anim review: {src} is not valid JSON ({e}); the list is empty in this build")
    else:
        log(f"anim review: no {src}; the list is empty in this build")
    ascii_ = lambda t: "".join(c if 32 <= ord(c) < 127 else "?" for c in str(t))  # noqa: E731
    rows, groups = [], []
    for k, e in enumerate(entries):
        stem = ascii_(e.get("species", "")).upper()
        typ = e.get("type")
        if typ is None:
            typ = stems.get(stem)
        try:
            typ = int(str(typ), 0)
        except (TypeError, ValueError):
            log(f"anim review: entry {k + 1}: unknown species {stem or e!r}, left out")
            continue
        slots = e.get("slot", e.get("slots"))
        slots = slots if isinstance(slots, list) else [slots]
        group = ascii_(e.get("group", "Other"))
        if group not in groups:
            groups.append(group)
        for s in slots:
            if str(s).lower() == "techs":
                v = 0xFE
            else:
                try:
                    v = int(str(s), 0)
                except ValueError:
                    log(f"anim review: entry {k + 1}: slot {s!r} is not a number or 'techs', left out")
                    continue
                if not 0 <= v < 0x3E:
                    log(f"anim review: entry {k + 1}: slot {s!r} out of range, left out")
                    continue
            rows.append((typ, v, groups.index(group), 1 if str(e.get("status", "")).lower() == "pending" else 0,
                         stem or str(typ), ascii_(e.get("note", ""))))
    esc = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
    col = lambda i, f="{}": ", ".join(f.format(r[i]) for r in rows) if rows else "0"  # noqa: E731
    lines = ["/* Generated by native_build.py (gen_anim_review) from work/species/anim_review.json: the test menu's",
             "   review list. Not committed. */",
             f"const int DW12_REVIEW_COUNT = {len(rows)};", f"const int DW12_REVIEW_GROUPS = {len(groups)};",
             "const char *const DW12_REVIEW_GROUP_NAME[] = { " + "".join(f'"{esc(g)}", ' for g in groups) + "0 };",
             "const short DW12_REVIEW_TYPE[] = { " + col(0) + " };",
             "const unsigned char DW12_REVIEW_SLOT[] = { " + col(1, "0x{:02X}") + " };",
             "const signed char DW12_REVIEW_GROUP[] = { " + col(2) + " };",
             "const unsigned char DW12_REVIEW_PENDING[] = { " + col(3) + " };",
             "const char *const DW12_REVIEW_STEM[] = {"] + [f'    "{esc(r[4])}",' for r in rows] + ["    0,", "};",
             "const char *const DW12_REVIEW_NOTE[] = {"] + [f'    "{esc(r[5])}",' for r in rows] + ["    0,", "};"]
    text = "\n".join(lines) + "\n"
    dst = out / "gen/anim_review_gen.c"
    if not dst.exists() or dst.read_text() != text:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
    log(f"anim review: {len(rows)} slots in {len(groups)} parts from {src.name}")
    return dst


# Retail libraries translated to C (mips2c.py) against this build's ELF: (prefix, asm, data, externs).
# snd: DW1's libsnd + libspu. press: libpress, for DecDCTvlc2 (STR v3 frames) and DecDCTvlcBuild; its
# break_cnt word sits in the code file.
RETAIL = [
    ("snd", ["main/psyq/libsnd.s", "main/psyq/libspu.s"],
     ["main/data/psyq/libsnd.data.s", "main/data/psyq/libsnd.rodata.s", "main/data/psyq/libspu.data.s",
      "main/data/psyq/libspu.rodata.s"],
     ["printf", "InterruptCallback", "VSyncCallback", "EnterCriticalSection", "ExitCriticalSection", "SetRCnt",
      "ResetRCnt", "ResetCallback", "GetVideoMode", "TestEvent", "WaitEvent", "OpenEvent", "EnableEvent",
      "DisableEvent", "DeliverEvent", "DMACallback", "CloseEvent"]),
    ("press", ["main/psyq/libpress.s"],
     ["main/data/psyq/libpress.data.s", "main/data/psyq/libpress.rodata.s", "main/psyq/libpress.s"],
     ["printf", "DMACallback", "ResetCallback"]),
]


def gen_retail(out, elf, prefix, asm_files, data_files, externs):
    """out/gen/<prefix>_gen.c, rewritten only when the translation changes."""
    asm = DW1 / "asm/us"
    tmp = out / f"gen/{prefix}_gen.c.new"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(Path(__file__).parent / "mips2c.py"), str(tmp), str(elf), prefix]
    cmd += [str(asm / p) for p in asm_files]
    for p in data_files:
        cmd += ["--data", str(asm / p)]
    for e in externs:
        cmd += ["--extern", e]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit("mips2c failed:\n" + r.stdout + r.stderr)
    dst = out / f"gen/{prefix}_gen.c"
    if not dst.exists() or dst.read_bytes() != tmp.read_bytes():
        tmp.replace(dst)
    else:
        tmp.unlink()
    return dst


def deps_of(dfile):
    if not dfile.exists():
        return None
    text = dfile.read_text(errors="replace").replace("\\\n", " ")
    first = text.split("\n", 1)[0]
    return [Path(x) for x in first.split(":", 1)[1].split()] if ":" in first else []


def up_to_date(obj, src, dfile, cwd):
    if not obj.exists():
        return False
    deps = deps_of(dfile)
    if deps is None:
        return False
    t = obj.stat().st_mtime
    for d in [src] + deps:
        d = d if d.is_absolute() else cwd / d
        if not d.exists() or d.stat().st_mtime > t:
            return False
    return True


def compile_one(job):
    src, obj, flags, cwd = job
    dfile = obj.with_suffix(".d")
    if up_to_date(obj, cwd / src, dfile, cwd):
        return src, None, ""
    obj.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([CC, "-c"] + flags + ["-MMD", "-MF", str(dfile), "-o", str(obj), str(src)],
                       cwd=cwd, capture_output=True, text=True, errors="replace")
    return src, r.returncode, r.stderr


def main():
    a = sys.argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d   # noqa: E731
    patch = Path(opt("--patch")) if opt("--patch") else None
    if patch and not patch.is_absolute():
        patch = REPO / patch
    name = opt("--name", patch.stem if patch else "vanilla")
    jobs, only, verbose = int(opt("-j", "16")), opt("--only"), "-v" in a
    out = NATIVE / "build" / name
    t0 = time.time()
    stage(out, patch, jobs)
    srcdir = out / "src"
    unit_files = units((srcdir / "mk/version/us.mk").read_text())
    inc = ["-I", str(SDK / "include"), "-I", "include", "-I", "build/us/psx/generated", "-idirafter", str(PSYQ_INCLUDE)]
    jobs_list = []
    unit_files = {u: [f for f in files if f not in SKIPPED] for u, files in unit_files.items()}
    for unit, files in unit_files.items():
        for f in files:
            if only and not re.search(only, f):
                continue
            jobs_list.append((Path(f), out / "obj" / (f + ".o"), GAME_FLAGS + inc, srcdir))
    # native-only code that needs the game's headers (work/native/game)
    for f in sorted((NATIVE / "game").glob("*.c")):
        jobs_list.append((f, out / "obj/native/game" / (f.name + ".o"), GAME_FLAGS + inc, srcdir))
    native_inc = ["-I", str(SDK / "include"), "-I", str(SDK), "-I", str(HOST), "-I", str(SDL / "include"),
                  "-idirafter", str(PSYQ_INCLUDE)]
    for d in (SDK, HOST):
        for f in sorted(d.glob("*.c")):
            if only and not re.search(only, f.name):
                continue
            jobs_list.append((f, out / "obj/native" / d.name / (f.name + ".o"), NATIVE_FLAGS + native_inc, out))
    tables = gen_tables(out)
    jobs_list.append((tables, out / "obj/native/gen/psyq_tables.c.o", NATIVE_FLAGS, out))
    warps = gen_warps(out)
    jobs_list.append((warps, out / "obj/native/gen/warps_gen.c.o", NATIVE_FLAGS, out))
    review = gen_anim_review(out)
    jobs_list.append((review, out / "obj/native/gen/anim_review_gen.c.o", NATIVE_FLAGS, out))
    # the PS1 build of the same sources gives every variable's address (g3 builds use their own BUILD_DIR)
    # the disc's own copy (g3_build.py keeps it beside the disc) before the shared build folder, which holds whichever
    # disc was built last
    saved = REPO / "work/out" / name / "SLUS_010.32.elf"
    shared = DW1 / ("build/us_g3/psx/mwcc" if name.startswith("g3") else "build/us/psx/mwcc") / "SLUS_010.32.elf"
    elf = Path(opt("--ps1-elf", str(saved if saved.exists() else shared)))
    if "--ps1-elf" not in sys.argv and not saved.exists() and name != "vanilla":
        print(f"warning: no {saved}; using {shared}, the ELF of the last disc built (rebuild the {name} disc first if "
              f"that was another one)", flush=True)
    for prefix, asm_files, data_files, externs in RETAIL:
        gen = gen_retail(out, elf, prefix, asm_files, data_files, externs)
        jobs_list.append((gen, out / f"obj/native/gen/{gen.name}.o", NATIVE_FLAGS + ["-I", str(SDK), "-w"], out))
    built = failed = 0
    errors, warn_count = {}, Counter()
    (out / "logs").mkdir(parents=True, exist_ok=True)
    stamp, flags_now = out / "flags.txt", "\n".join(GAME_FLAGS + NATIVE_FLAGS + inc + native_inc)
    if not stamp.exists() or stamp.read_text() != flags_now:
        shutil.rmtree(out / "obj", ignore_errors=True)   # compile flags changed: rebuild everything
        stamp.write_text(flags_now)
    with ThreadPoolExecutor(jobs) as ex:
        for src, rc, err in ex.map(compile_one, jobs_list):
            if rc is None:
                continue
            built += 1
            rel = src.relative_to(NATIVE) if src.is_relative_to(NATIVE) else src.name if src.is_absolute() else src
            logname = str(rel).replace("/", "__") + ".log"
            (out / "logs" / logname).write_text(err, encoding="utf-8")
            warn_count[str(src)] = err.count(": warning:")
            if rc:
                failed += 1
                errors[str(src)] = [l for l in err.splitlines() if ": error:" in l or "fatal error" in l]
    log(f"compiled {built} of {len(jobs_list)} files in {time.time() - t0:.1f} s; {failed} failed; "
        f"{sum(warn_count.values())} warnings")
    if errors:
        cats = Counter()
        for f, lines in errors.items():
            for l in lines:
                cats[re.sub(r"'[^']*'", "'X'", l.split("error: ", 1)[-1])[:100]] += 1
        log("errors by kind: " + "; ".join(f"{n}x {c}" for c, n in cats.most_common(15)))
        for f, lines in sorted(errors.items(), key=lambda kv: -len(kv[1]))[:30]:
            log(f"  {f}: {len(lines)} errors")
            for l in lines[:(40 if verbose else 3)]:
                log(f"      {l}")
        sys.exit(1)
    if "--compile-only" in a or only:
        return
    link(out, srcdir, unit_files, elf)


def layout(out, game_objs, elf):
    """Give every game variable its PS1 address (native_layout.py): renamed objects (.lo), a linker
    script and gen/ps1layout.c (overlay windows, heap bounds). Returns (objects, script)."""
    placed, renames, report, bases, sizes, bss_end = L.plan(game_objs, elf)
    verbose = subprocess.run([LD, "--verbose"], capture_output=True, text=True, check=True).stdout
    default = re.search(r"^={10,}\n(.*?)^={10,}", verbose, re.M | re.S).group(1)
    script, regions = L.linker_script(placed, sizes, default)
    (out / "ps1layout.ld").write_text(script)
    jobs = []
    for obj in game_objs:
        extra = ["--redefine-sym", "_main=_dw1_main"] if obj.name == "main.c.o" else []
        new = obj.with_suffix(".lo")
        pairs = renames.get(obj, [])
        jobs.append((obj, pairs, extra, new))

    def do(job):
        obj, pairs, extra, new = job
        args = [OBJCOPY] + extra
        for old, nsec in pairs:
            args += ["--rename-section", f"{old}={nsec}"]
        subprocess.run(args + [str(obj), str(new)], check=True)
        return new
    with ThreadPoolExecutor(16) as ex:
        objs = list(ex.map(do, jobs))
    windows = [r for r in regions if r != "main"]
    c = ["/* Generated by native_build.py: the PS1 layout's overlay windows and heap bounds. */",
         "extern unsigned char Ps1_Ram[];"]
    c += [f"extern unsigned char Ps1_Ovl_{r}[], Ps1_Ovl_{r}_end[];" for r in windows]
    c.append("const struct { const char *name; unsigned char *start, *end; } Ps1_Windows[] = {")
    c += [f'    {{ "{r}", Ps1_Ovl_{r}, Ps1_Ovl_{r}_end }},' for r in windows]
    c += ["    { 0, 0, 0 },", "};",
          "/* __rts_info_t__.h words initializeHeap reads: main's BSS end and the retail stack words. */",
          f'__attribute__((section(".data"))) unsigned long _end = (unsigned long)(Ps1_Ram + {bss_end & 0x1FFFFF:#x});',
          '__attribute__((section(".data"))) unsigned long _stack_addr = (unsigned long)(Ps1_Ram + 0x1FFF00);',
          '__attribute__((section(".data"))) unsigned long _stack_size = 0x40;']
    gen = out / "gen/ps1layout.c"
    gen.write_text("\n".join(c) + "\n")
    gobj = out / "obj/native/gen/ps1layout.c.o"
    r = subprocess.run([CC, "-c"] + NATIVE_FLAGS + ["-o", str(gobj), str(gen)], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)
    n = {k: len(v) for k, v in placed.items()}
    log(f"PS1 layout: {sum(n.values())} variables placed ({', '.join(f'{k} {v}' for k, v in sorted(n.items()))}); "
        f"{len(report)} kept out (layout_report.txt); heap from 0x{bss_end:08X}")
    (out / "layout_report.txt").write_text("\n".join(report) + "\n")
    return objs + [gobj]


def set_aside_running(exe):
    """A running game keeps its exe locked; Windows still lets a running exe be renamed, so the new build can be
    written while the old one plays on. Older set-aside copies are removed when they are free."""
    for old in exe.parent.glob("dw1.exe.old-*"):
        try:
            old.unlink()
        except OSError:
            pass
    if exe.exists():
        try:
            with open(exe, "r+b"):
                return
        except OSError:
            aside = exe.with_name(f"dw1.exe.old-{time.strftime('%H%M%S')}")
            exe.rename(aside)
            log(f"the old exe is in use (a game is running): moved it to {aside.name}")


def link(out, srcdir, unit_files, elf):
    game = []
    for files in unit_files.values():
        game += [out / "obj" / (f + ".o") for f in files]
    objs = layout(out, game, elf)
    for o in list((out / "obj/native").rglob("*.o")):   # objects of native sources since removed
        if o.parent.name in ("sdk", "host", "game") and not (NATIVE / o.parent.name / o.name[:-2]).exists():
            o.unlink()
    objs += sorted(o for o in (out / "obj/native").rglob("*.o") if o.name != "ps1layout.c.o")
    bases = overlay_bases((srcdir / "config/us/overlay.ld").read_text())
    defsyms = [f"-Wl,--defsym=_{n}_START=_Ps1_Ram+0x{b & 0x1FFFFF:x}" for n, b in sorted(bases.items())]
    exe = out / "dw1.exe"
    cmd = [CC, "-o", str(exe)] + [str(o) for o in objs] + defsyms + ["-Wl,-T," + str(out / "ps1layout.ld")] + [
        "-L", str(SDL / "lib"), "-lSDL3", "-lwinmm", "-static-libgcc", "-mwindows", "-Wl,--stack,0x800000",
        f"-Wl,--image-base=0x{IMAGE_BASE:x}", "-Wl,--large-address-aware", "-Wl,--disable-dynamicbase",
        # no .reloc: the exe only works at IMAGE_BASE (PS1 addresses are its pointers; checked below), so relocations
        # are dead weight, and their 99 KB pushed the image past the 16 MB window (G12's Mega Cup, 2026-10-31)
        "-Wl,--disable-reloc-section",
        "-Wl,-Map=" + str(out / "dw1.map")]
    set_aside_running(exe)
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    (out / "logs/link.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        undefined = Counter(re.findall(r"undefined reference to `_?([^'`]+)'", r.stderr))
        (out / "undefined.txt").write_text("\n".join(f"{n} {s}" for s, n in undefined.most_common()) + "\n")
        log(f"link failed: {len(undefined)} undefined symbols (full list in {out / 'undefined.txt'})")
        log("  " + " ".join(s for s, _ in undefined.most_common(400)))
        other = [l for l in r.stderr.splitlines() if "undefined reference" not in l and "error" in l.lower()]
        for l in other[:20]:
            log("  " + l)
        sys.exit(1)
    dll = out / "SDL3.dll"
    if not dll.exists() or dll.read_bytes() != (SDL / "bin/SDL3.dll").read_bytes():   # a running game holds it
        shutil.copy2(SDL / "bin/SDL3.dll", dll)
    dump = subprocess.run([OBJDUMP, "-p", str(exe)], capture_output=True, text=True).stdout
    dlls = sorted(set(re.findall(r"DLL Name: (\S+)", dump)), key=str.lower)
    bad = [d for d in dlls if d.lower() in NETWORK_DLLS]
    log(f"linked {exe} ({exe.stat().st_size // 1024} KB); imports: {', '.join(dlls)}")
    if bad:
        sys.exit(f"network DLL imported: {bad}")
    size = re.search(r"^SizeOfImage\s+([0-9a-fA-F]+)", dump, re.M)
    if size is None or int(size.group(1), 16) > 0x1000000:
        sys.exit(f"image size {size.group(1) if size else '?'} does not fit the 16 MB window")
    base = re.search(r"^ImageBase\s+([0-9a-fA-F]+)", dump, re.M)
    if base is None or int(base.group(1), 16) != IMAGE_BASE:
        sys.exit(f"image base {base.group(1) if base else '?'} is not 0x{IMAGE_BASE:x}")


if __name__ == "__main__":
    main()
