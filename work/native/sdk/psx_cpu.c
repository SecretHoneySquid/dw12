/* The emulated R3000 state and memory model under translated retail library code (psx_cpu.h). */
#include <stdio.h>
#include <string.h>

#include "dw1_native.h"
#include "psx_cpu.h"

uint32_t R[32];
uint32_t HI, LO;
uint32_t psx_cop0[32];

uint32_t Snd_HwRead(uint32_t a, int size);
void Snd_HwWrite(uint32_t a, uint32_t v, int size);

static int is_hw(uint32_t a) { return a >= 0x1F801000u && a < 0x1F803000u; }
static int is_scratch(uint32_t a) { return (a & 0xFFFFFC00u) == 0x1F800000u; }
static int is_ram(uint32_t a) { return (a & 0xDFE00000u) == 0x80000000u; }

static void *host(uint32_t a)
{
    if (is_ram(a)) return Ps1_Ram + (a & 0x1FFFFF);
    if (is_scratch(a)) return Ps1_Scratchpad + (a & 0x3FF);
    return PSX_PTR(a);
}

uint32_t MR32(uint32_t a)
{
    uint32_t v;
    if (is_hw(a)) return Snd_HwRead(a, 4);
    memcpy(&v, host(a), 4);
    return v;
}

uint32_t MR16(uint32_t a)
{
    uint16_t v;
    if (is_hw(a)) return Snd_HwRead(a, 2) & 0xFFFF;
    memcpy(&v, host(a), 2);
    return v;
}

uint32_t MR8(uint32_t a)
{
    if (is_hw(a)) return (Snd_HwRead(a & ~1u, 2) >> ((a & 1) * 8)) & 0xFF;
    return *(uint8_t *)host(a);
}

void MW32(uint32_t a, uint32_t v)
{
    if (is_hw(a)) {
        Snd_HwWrite(a, v, 4);
        return;
    }
    memcpy(host(a), &v, 4);
}

void MW16(uint32_t a, uint32_t v)
{
    uint16_t h = (uint16_t)v;
    if (is_hw(a)) {
        Snd_HwWrite(a, h, 2);
        return;
    }
    memcpy(host(a), &h, 2);
}

void MW8(uint32_t a, uint32_t v)
{
    if (is_hw(a)) {
        Snd_HwWrite(a, v & 0xFF, 1);
        return;
    }
    *(uint8_t *)host(a) = (uint8_t)v;
}

/* Unaligned word access (little endian): lwl loads the bytes from the aligned word up to a into
 * the top of rt, lwr from a to the end of the aligned word into the bottom. */
uint32_t psx_lwl(uint32_t rt, uint32_t a)
{
    uint32_t w = MR32(a & ~3u);
    int k = a & 3;
    return (rt & (0x00FFFFFFu >> (k * 8))) | (w << ((3 - k) * 8));
}

uint32_t psx_lwr(uint32_t rt, uint32_t a)
{
    uint32_t w = MR32(a & ~3u);
    int k = a & 3;
    return (rt & ~(0xFFFFFFFFu >> (k * 8))) | (w >> (k * 8));
}

void psx_swl(uint32_t a, uint32_t rt)
{
    uint32_t w = MR32(a & ~3u);
    int k = a & 3;
    w = (w & ~(0xFFFFFFFFu >> ((3 - k) * 8))) | (rt >> ((3 - k) * 8));
    MW32(a & ~3u, w);
}

void psx_swr(uint32_t a, uint32_t rt)
{
    uint32_t w = MR32(a & ~3u);
    int k = a & 3;
    w = (w & ~(0xFFFFFFFFu << (k * 8))) | (rt << (k * 8));
    MW32(a & ~3u, w);
}

/* R3000 division: no trap; by zero the quotient is -1 (1 for a negative dividend) and the
 * remainder the dividend; INT_MIN / -1 gives INT_MIN rem 0. */
void psx_div(uint32_t a, uint32_t b)
{
    int32_t x = (int32_t)a, y = (int32_t)b;
    if (y == 0) {
        LO = x >= 0 ? 0xFFFFFFFFu : 1u;
        HI = a;
    } else if (x == INT32_MIN && y == -1) {
        LO = a;
        HI = 0;
    } else {
        LO = (uint32_t)(x / y);
        HI = (uint32_t)(x % y);
    }
}

void psx_divu(uint32_t a, uint32_t b)
{
    if (b == 0) {
        LO = 0xFFFFFFFFu;
        HI = a;
    } else {
        LO = a / b;
        HI = a % b;
    }
}

/* ---- function dispatch ---- */

static const PsxFn *tables[8];
static int ntables;

void Psx_RegisterFunctions(const PsxFn *table)
{
    if (ntables < 8) tables[ntables++] = table;
}

void psx_call(uint32_t addr)
{
    int t;
    for (t = 0; t < ntables; t++) {
        const PsxFn *f;
        for (f = tables[t]; f->fn != NULL; f++) {
            if (f->addr == addr) {
                f->fn();
                return;
            }
        }
    }
    /* a native function pointer handed to the library as a 32-bit value */
    if (addr >= NATIVE_IMAGE_START && addr < NATIVE_IMAGE_END) {
        ((void (*)(void))PSX_PTR(addr))();
        return;
    }
    printf("[psx] call to unknown address 0x%08X ignored\n", addr);
}

void psx_trap(const char *fn, const char *what)
{
    static int count;
    if (count++ < 20) printf("[psx] %s: %s\n", fn, what);
}

void psx_bad_jump(const char *fn, uint32_t target)
{
    printf("[psx] %s: computed jump to 0x%08X outside its labels\n", fn, target);
}

void Psx_LoadData(const PsxData *table)
{
    const PsxData *d;
    for (d = table; d->bytes != NULL; d++) {
        if (is_ram(d->addr)) memcpy(Ps1_Ram + (d->addr & 0x1FFFFF), d->bytes, d->size);
    }
}

void Psx_InitStack(uint32_t top)
{
    R[29] = top;
}
