/* The area-name banner of the native screen-change sweep (the game side is a MOD_FIXES entry in
 * work/tools/native_build.py): a small box that drops down from the top when the Tamer enters a new area.
 * The game draws the box (its own dialogue-box frame) and draws the name into its text area as usual; the text
 * area is shared with dialogue boxes and menus, so the name is copied out as pixels at once and the text area
 * put back as it was. Each frame the copy is written over the box, right after the frame's ordering table, as
 * renderString would draw it (the font palette, unshaded, opaque). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <libgte.h>
#include <libgpu.h>
#include <libgs.h>

#include "dw1_native.h"
#include "gpu.h"
#include "gpu_hd.h"
#include "host.h"

/* the game's text area (font.c): 256 x 256 4-bit texels at VRAM (704, 256); the font palette at (208, 488) */
#define TEXT_X 704
#define TEXT_Y 256
#define TEXT_WORDS 64
#define ROWS 12
#define CLUT_X 208
#define CLUT_Y 488

static uint16_t saved[TEXT_WORDS * ROWS];
static uint16_t pix[256 * ROWS]; /* 0: transparent */
static int width, show, show_x, show_y;

void Native_BannerBegin(void)
{
    Gpu_StoreImage(TEXT_X, TEXT_Y, TEXT_WORDS, ROWS, saved);
    Gpu_Fill(TEXT_X, TEXT_Y, TEXT_WORDS, ROWS, 0);
}

int Native_BannerEnd(int r, int g, int b)
{
    uint16_t drawn[TEXT_WORDS * ROWS];
    int x, y, left = 256, right = -1;

    Gpu_StoreImage(TEXT_X, TEXT_Y, TEXT_WORDS, ROWS, drawn);
    Gpu_LoadImage(TEXT_X, TEXT_Y, TEXT_WORDS, ROWS, saved);
    memset(pix, 0, sizeof pix);
    for (y = 0; y < ROWS; y++) {
        for (x = 0; x < 256; x++) {
            int i = (drawn[y * TEXT_WORDS + x / 4] >> ((x & 3) * 4)) & 15;
            uint16_t c = Gpu_Vram[CLUT_Y][CLUT_X + i];
            int cr = ((c & 31) * r) >> 7, cg = (((c >> 5) & 31) * g) >> 7, cb = (((c >> 10) & 31) * b) >> 7;
            if (c == 0) {
                continue; /* the GPU's transparent texel */
            }
            cr = cr > 31 ? 31 : cr;
            cg = cg > 31 ? 31 : cg;
            cb = cb > 31 ? 31 : cb;
            pix[y * 256 + x] = (uint16_t)(0x8000 | cb << 10 | cg << 5 | cr); /* bit 15 marks a text pixel */
            if (x < left) left = x;
            if (x > right) right = x;
        }
    }
    /* the US area names are padded with spaces for centring ("        Green Gym       "): keep the visible part */
    width = right < left ? 0 : right - left + 1;
    for (y = 0; y < ROWS && left > 0; y++) {
        memmove(&pix[y * 256], &pix[y * 256 + left], (size_t)width * sizeof pix[0]);
    }
    show = 0;
    if (getenv("DW1_WIPE_LOG") != NULL) {
        printf("[wipe] VBlank %u: area-name banner, %d px\n", (unsigned)Host_VBlankCount(), width);
    }
    return width;
}

void Native_BannerShow(int x, int y)
{
    show = 1;
    show_x = x;
    show_y = y;
}

void Native_BannerApply(void)
{
    uint16_t *hd;
    int x, y, k, pitch;

    if (!show) {
        return;
    }
    show = 0;
    /* the HD surface of the drawing area (gpu_hd.h), when on: each text pixel is a k x k block there, as the
     * game's own text, whose font is read from the 1x VRAM */
    hd = GpuHd_Pixels(GsDRAWENV.clip.x, GsDRAWENV.clip.y, GsDRAWENV.clip.w, GsDRAWENV.clip.h, &pitch);
    k = GpuHd_Scale();
    for (y = 0; y < ROWS; y++) {
        int py = show_y + y;
        if (py < 0 || py >= GsDRAWENV.clip.h) continue;
        for (x = 0; x < width; x++) {
            int px = show_x + x, i, j;
            uint16_t c = pix[y * 256 + x];
            if (c == 0 || px < 0 || px >= GsDRAWENV.clip.w) continue;
            Gpu_Vram[(GsDRAWENV.clip.y + py) & (GPU_VRAM_H - 1)][(GsDRAWENV.clip.x + px) & (GPU_VRAM_W - 1)] =
                (uint16_t)(c & 0x7FFF);
            for (j = 0; hd != NULL && j < k; j++) {
                for (i = 0; i < k; i++) {
                    hd[(size_t)(py * k + j) * pitch + px * k + i] = (uint16_t)(c & 0x7FFF);
                }
            }
        }
    }
}
