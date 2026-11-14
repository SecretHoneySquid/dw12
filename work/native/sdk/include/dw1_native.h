/* Native build of DW1: included before every C file (-include dw1_native.h).
 *
 * Memory model:
 * - A 32-bit, large-address-aware exe whose image base is the PS1's RAM address, 0x80000000, with
 *   no ASLR (work/tools/native_build.py). Ps1_Ram is the image base: main's variables sit at their
 *   PS1 addresses (from 0x80010000; the first page is the exe header), so a PS1 address is the
 *   native pointer, and pointers are negative as int32 like on the PS1. Code and the rest of the
 *   exe follow from 0x80200000; each overlay's variables have a window of their own.
 * - The game keeps pointers in 32-bit ints and packs 24-bit links into GPU packets, so every
 *   global lies in the one 16 MB window from 0x80000000: (0x80000000 | link) is the pointer again.
 * - Ps1_Ram also holds what the game addresses by fixed PS1 address: overlay files (their embedded
 *   textures and models), the heap, and buffers such as 0x80038000 or the OTs at 0x8008C000.
 */
#ifndef DW1_NATIVE_H
#define DW1_NATIVE_H

#include <stdint.h>

#define DW1_NATIVE 1

#define PS1_RAM_SIZE 0x200000
#define PS1_SCRATCHPAD_SIZE 0x400

extern unsigned char Ps1_Ram[PS1_RAM_SIZE];
extern unsigned char Ps1_Scratchpad[PS1_SCRATCHPAD_SIZE];

/* sdk/ps1mem.c: snapshot the overlay windows (before the game starts); restore one when the game
 * loads its overlay file ("BTL_REL.BIN" ...), like the PS1's reload over the overlay area. */
void Ps1_Init(void);
void Ps1_OverlayLoad(const char *file);
/* host/main.c: 1 when STR movies play (the default; --no-movies skips them, as test runs do). */
int Host_MoviesOn(void);
/* game/test_hooks_game.c: test logs called from the staged game sources (native_build.py). */
void Native_LogBattleLoad(int state, short *moves, short *effects);
void Native_LogDamage(const void *attacker, const void *defender, int move, int before, int after);
void Native_LogPoison(const void *entity, int dmg);
void Native_LogLoadSlide(int type, int entity, int steps, int done);
void Native_TraceEFE(const void *ip, int value);
void Native_TraceHit(int kind, int a, int b, int c);
void Native_TraceScript(const unsigned char *script, const unsigned char *ip);
void Native_TraceScriptCond(int cond_op, int cond);
/* game/ps1_registers.c: values the PS1 code takes from a register the C source never sets (EXACT_FIXES). */
int Native_PartnerObjectSlot(void);
int Native_NPCStartAnimationA1(unsigned char scriptId, int anim);
/* sdk/wipe.c: the mod's screen-change wipe on instant loads (native_build.py MOD_FIXES). Snapshot keeps
 * the frame drawn last; Show puts its columns [a0, a1) (rows when `rows` is set; from the picture's left or
 * top edge) over the frame being built and a thin soft line centred on column (row) `line`; GsDrawOt applies
 * both after the frame. */
void Native_WipeSnapshot(void);
void Native_WipeShow(int rows, int a0, int a1, int line);
void Native_WipeLogDirection(int screen, int rotation, int dx, int dy, int pad, int dir); /* DW1_WIPE_LOG */
/* sdk/banner.c: the area-name banner. Begin saves and clears the text area's first row; the game then draws the
 * name there (drawString(name, 0, 0)); End copies it out as pixels in the text colour r, g, b (0x80 = the
 * palette's own), puts the row back and returns the text's width. Show places the copy's top-left on the picture
 * this frame; GsDrawOt applies it after the frame. */
void Native_BannerBegin(void);
int Native_BannerEnd(int r, int g, int b);
void Native_BannerShow(int x, int y);
void Native_BannerApply(void);
/* sdk/gpu_hd.c: the game marks a primitive it just queued as background art, kind 1 a map tile, 2 a map overlay
 * (EXACT_FIXES in native_build.py); the HD drawing takes such primitives from a smooth copy of their texture page. */
void Native_MapPrim(void *prim, int kind);
void Native_WipeApply(void);
/* game/model_room.c: room for partner models larger than the PS1 had (the mod's new species can keep their full
 * models): the partner's MMD buffer and the evolution / hatch staging area (TIM + MMD) the staged sources use
 * instead of PARTNER_MODEL_BUFFER (0x18800 B) and the fixed address 0x80020000 (native_build.py EXACT_FIXES), and
 * the evolution scene's shard scratch instead of EVL_D_80066274 (5436 B; MOD_FIXES, with the G10 bound check). */
#define NATIVE_MODEL_ROOM 0x80000
#define NATIVE_SHARD_ROOM 0x10000
extern unsigned char Native_PartnerModelBuffer[NATIVE_MODEL_ROOM];
extern unsigned char Native_EvoModelBuffer[0x4800 + NATIVE_MODEL_ROOM + 0x800];
extern unsigned char Native_ShardScratch[NATIVE_SHARD_ROOM];

/* The exe after the PS1's 2 MB: native code and data (native_build.py). */
#define NATIVE_IMAGE_START 0x80200000u
#define NATIVE_IMAGE_END 0x81000000u

/* A PS1 RAM address (KSEG0, KUSEG or KSEG1) inside the arena. */
#define PS1_RAM(addr) ((void *)(Ps1_Ram + ((uint32_t)(addr) & (PS1_RAM_SIZE - 1))))
/* A 24-bit GPU packet link back to a pointer in the 16 MB window that holds every global. */
#define PS1_LINK_PTR(link) \
    ((void *)(((uintptr_t)Ps1_Ram & ~(uintptr_t)0xFFFFFF) | ((uintptr_t)(link) & 0xFFFFFF)))

#endif /* DW1_NATIVE_H */
