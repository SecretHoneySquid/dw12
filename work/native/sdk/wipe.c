/* The mod's screen-change wipe on instant loads (native only; the game side is a MOD_FIXES entry in
 * work/tools/native_build.py). On the PS1 the line first covers the old screen with black while the map
 * loads, then uncovers the new one. Here the map loads in no time, so one sweep goes straight from the old
 * screen to the new one: the old screen's last frame is kept, and each frame of the sweep shows it on the
 * side the line has not reached yet, with a thin soft line on the boundary. The line is vertical for travel
 * to the left or right and horizontal for travel up or down. Both are written into the frame right after the
 * frame's ordering table is drawn, so the window and test screenshots show the same picture. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include <libgte.h>
#include <libgpu.h>
#include <libgs.h>

#include "dw1_native.h"
#include "gpu.h"
#include "host.h"

/* The line: the brightness of the columns (or rows) across the boundary, in 1/256. It scales what lies there,
 * so it fades dark ground as much as bright ground (the GPU's subtractive black turned dark grass pitch black). */
static const int LINE[] = { 192, 128, 128, 192 };
#define LINE_W ((int)(sizeof LINE / sizeof LINE[0]))

static uint16_t snap[640 * 480];
static int snap_w, snap_h;
static int show, show_rows, show_a0, show_a1, show_line, logged;

void Native_WipeSnapshot(void)
{
    /* The frame drawn last is in the current drawing area: the game shows each frame one loop after
     * drawing it (GsSwapDispBuff shows the buffer drawn before, GsDrawOt then draws into the other one). */
    snap_w = GsDRAWENV.clip.w < 640 ? GsDRAWENV.clip.w : 640;
    snap_h = GsDRAWENV.clip.h < 480 ? GsDRAWENV.clip.h : 480;
    Gpu_StoreImage(GsDRAWENV.clip.x, GsDRAWENV.clip.y, snap_w, snap_h, snap);
    show = 0;
    logged = 0;
}

void Native_WipeShow(int rows, int a0, int a1, int line)
{
    show = 1;
    show_rows = rows;
    show_a0 = a0;
    show_a1 = a1;
    show_line = line;
    if (!logged && getenv("DW1_WIPE_LOG") != NULL) {
        /* the old screen lies ahead of the line: a line at its far end comes from the right or the bottom */
        printf("[wipe] VBlank %u: sweep starts, from the %s\n", (unsigned)Host_VBlankCount(),
               rows ? (line == a1 ? "bottom" : "top") : (line == a1 ? "right" : "left"));
    }
    logged = 1;
}

void Native_WipeLogDirection(int screen, int rotation, int dx, int dy, int pad, int dir)
{
    static const char *const SIDE[] = { "left", "right", "top", "bottom" };
    if (getenv("DW1_WIPE_LOG") != NULL) {
        printf("[wipe] VBlank %u: leaving screen %d: facing %d, heading on screen %+d %+d, D-pad 0x%04X: from the %s\n",
               (unsigned)Host_VBlankCount(), screen, rotation, dx, dy, pad & 0xF000, SIDE[dir & 3]);
    }
}

static uint16_t scale(uint16_t c, int k)
{
    return (uint16_t)((c & 0x8000) | ((((c >> 10) & 31) * k) >> 8) << 10 | ((((c >> 5) & 31) * k) >> 8) << 5 |
                      (((c & 31) * k) >> 8));
}

static uint16_t *pixel(int x, int y)
{
    return &Gpu_Vram[(GsDRAWENV.clip.y + y) & (GPU_VRAM_H - 1)][(GsDRAWENV.clip.x + x) & (GPU_VRAM_W - 1)];
}

void Native_WipeApply(void)
{
    int n, a0, a1, x, y, i;

    if (!show) {
        return;
    }
    show = 0;
    if (GsDRAWENV.clip.w != snap_w || GsDRAWENV.clip.h != snap_h) {
        return; /* another picture size: the new screen alone */
    }
    n = show_rows ? snap_h : snap_w;
    a0 = show_a0 < 0 ? 0 : show_a0;
    a1 = show_a1 > n ? n : show_a1;
    for (y = 0; y < snap_h; y++) {
        for (x = 0; x < snap_w; x++) {
            int a = show_rows ? y : x;
            if (a >= a0 && a < a1) {
                *pixel(x, y) = snap[y * snap_w + x];
            }
        }
    }
    for (i = 0; i < LINE_W; i++) {
        int a = show_line - LINE_W / 2 + i;
        if (a < 0 || a >= n) {
            continue;
        }
        if (show_rows) {
            for (x = 0; x < snap_w; x++) *pixel(x, a) = scale(*pixel(x, a), LINE[i]);
        } else {
            for (y = 0; y < snap_h; y++) *pixel(a, y) = scale(*pixel(a, y), LINE[i]);
        }
    }
}
