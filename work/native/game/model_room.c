/* Room for partner models larger than the PS1 had: the staged model.c, evl.c and dooa.c load the partner's MMD
 * here instead of PARTNER_MODEL_BUFFER (0x18800 B, at its PS1 address among main's variables) and stage an evolving
 * or hatching Digimon's TIM + MMD here instead of the fixed address 0x80020000, where a bigger model would run over
 * whatever follows (native_build.py EXACT_FIXES); an evolution's shards (each shattered part's vertices and primitive
 * centres, 6 B each) go here instead of EVL_D_80066274's 5436 B (MOD_FIXES, builds with the G10 bound check).
 * Native globals, so inside the 16 MB pointer window. */
#include "dw1_native.h"

unsigned char Native_PartnerModelBuffer[NATIVE_MODEL_ROOM] __attribute__((aligned(16)));
unsigned char Native_EvoModelBuffer[0x4800 + NATIVE_MODEL_ROOM + 0x800] __attribute__((aligned(16)));
unsigned char Native_ShardScratch[NATIVE_SHARD_ROOM] __attribute__((aligned(16)));
