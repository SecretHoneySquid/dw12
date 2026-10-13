/* Psy-Q libpress (MDEC). DecDCTvlc2 and DecDCTvlcBuild are DW1's own retail code translated to C
 * (gen/press_gen.c, mips2c.py): DW1's movies are STR version 3 frames, whose DC values the retail
 * decoder predicts per block type. The MDEC itself (DecDCTin / DecDCTout: run-length codes to
 * pixels) is sdk/mdec.c, from the DW2 PC port (CC0). DecDCTout decodes `size` words of macroblocks
 * at once and then runs the DecDCToutCallback handler before it returns. DW1's handler
 * (MOV_onSliceDecoded) uploads the slice and issues the next DecDCTout itself: a call from inside
 * the handler decodes at once but only marks one more completion, which runs after the handler
 * returns (no recursion), so a whole frame is decoded by the time the first DecDCTout returns.
 * Signatures are ABI-compatible with the Psy-Q headers. */
#include <stdint.h>

#include "mdec.h"
#include "psx_cpu.h"

extern const PsxData press_data[];
void press_DecDCTvlc2(void);
void press_DecDCTvlcBuild(void);

static void (*out_cb)(void);
static int in_cb, pending, loaded;

/* The retail library's data (its VLC source table, break_cnt, save_regs) at its PS1 addresses. */
static void load(void)
{
    if (!loaded) {
        loaded = 1;
        Psx_LoadData(press_data);
    }
}

void DecDCTReset(int mode)
{
    (void)mode;
}

/* mode bit 0: 24-bit output, bit 1: 15-bit output with the mask bit set. */
void DecDCTin(unsigned long *buf, int mode)
{
    Mdec_Start((const uint32_t *)buf, mode & 1, (mode >> 1) & 1);
}

void DecDCTout(unsigned long *buf, int size)
{
    Mdec_Out((uint32_t *)buf, size);
    if (out_cb == 0) {
        return;
    }
    if (in_cb) {
        pending = 1;
        return;
    }
    do {
        pending = 0;
        in_cb = 1;
        out_cb();
        in_cb = 0;
    } while (pending && out_cb != 0);
}

int DecDCToutCallback(void (*func)(void))
{
    out_cb = func;
    return 0;
}

/* 0 when the frame is done, 1 when the output limit (break_cnt) stopped it. */
int DecDCTvlc2(unsigned long *bs, unsigned long *buf, unsigned short *table)
{
    load();
    R[4] = PSX_ADDR(bs);
    R[5] = PSX_ADDR(buf);
    R[6] = PSX_ADDR(table);
    press_DecDCTvlc2();
    return (int)R[2];
}

void DecDCTvlcBuild(unsigned short *table)
{
    load();
    R[4] = PSX_ADDR(table);
    press_DecDCTvlcBuild();
}
