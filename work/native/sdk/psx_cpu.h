/* Emulated R3000 register file and memory for retail library code translated to C by
 * work/tools/mips2c.py (the sound library: libsnd + libspu). The translated functions take their
 * arguments in R[4..7] (more on the stack at R[29] + 0x10..) and return in R[2], like the MIPS
 * calling convention. Memory, by 32-bit address (after the DW2 PC port's psyq/snd_native.h):
 * - 0x80000000..0x801FFFFF and the KSEG1 mirror 0xA0000000..: Ps1_Ram (the library's globals sit
 *   at their PS1 addresses of this build; the build loads their initial data at start)
 * - 0x1F800000..0x1F8003FF: the scratchpad; 0x1F801000..0x1F802FFF: hardware registers (SPU,
 *   DMA channel 4: sdk/snd_hw.c)
 * - anything else: a native pointer of this 32-bit build (game buffers handed to the library;
 *   the exe's own data from 0x80200000, past the RAM's 2 MB)
 * Code labels and function pointers keep their retail addresses: psx_call dispatches on them. */
#ifndef DW1_PSX_CPU_H
#define DW1_PSX_CPU_H

#include <stdint.h>

extern uint32_t R[32];
extern uint32_t HI, LO;
extern uint32_t psx_cop0[32]; /* mfc0 / mtc0: plain storage (libpress sets a status bit) */

typedef struct {
    uint32_t addr;
    void (*fn)(void);
    const char *name;
} PsxFn;

typedef struct {
    uint32_t addr;
    const unsigned char *bytes;
    uint32_t size;
} PsxData;

uint32_t MR32(uint32_t a);
uint32_t MR16(uint32_t a);
uint32_t MR8(uint32_t a);
void MW32(uint32_t a, uint32_t v);
void MW16(uint32_t a, uint32_t v);
void MW8(uint32_t a, uint32_t v);

uint32_t psx_lwl(uint32_t rt, uint32_t a);
uint32_t psx_lwr(uint32_t rt, uint32_t a);
void psx_swl(uint32_t a, uint32_t rt);
void psx_swr(uint32_t a, uint32_t rt);
void psx_div(uint32_t a, uint32_t b);
void psx_divu(uint32_t a, uint32_t b);

/* Call a translated function (or a registered native one) by its retail address. */
void psx_call(uint32_t addr);
void psx_trap(const char *fn, const char *what);
void psx_bad_jump(const char *fn, uint32_t target);

/* A native pointer as the 32-bit value the library keeps, and back. */
#define PSX_ADDR(p) ((uint32_t)(uintptr_t)(p))
#define PSX_PTR(v) ((void *)(uintptr_t)(uint32_t)(v))

/* sdk/psx_cpu.c: register the generated tables, set up the library's stack, load its data. */
void Psx_RegisterFunctions(const PsxFn *table);
void Psx_LoadData(const PsxData *table);
void Psx_InitStack(uint32_t top);

#endif /* DW1_PSX_CPU_H */
