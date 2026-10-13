/* Emulated PS1 GPU: 1024x512 16-bit VRAM, the GP0 command set, the drawing state and the display
 * area. Software rasterizer. Adapted from the DW2 PC port's backend/psxgpu.c (CC0, reviewed
 * 2026-10-13: no I/O beyond log lines); its HD renderer hooks are left out for now. */
#ifndef DW1_GPU_H
#define DW1_GPU_H

#include <stdint.h>

#define GPU_VRAM_W 1024
#define GPU_VRAM_H 512

extern uint16_t Gpu_Vram[GPU_VRAM_H][GPU_VRAM_W];

/* GP1(0)-like reset of the drawing state; display off when `display` is set. */
void Gpu_Reset(int display);
/* GP0 command words (one OT packet body); several commands may follow each other. */
void Gpu_Gp0(const uint32_t *words, int count);
/* VRAM transfers (not clipped by the draw area; coordinates wrap). */
void Gpu_Fill(int x, int y, int w, int h, uint32_t rgb24);
void Gpu_LoadImage(int x, int y, int w, int h, const uint16_t *src);
void Gpu_StoreImage(int x, int y, int w, int h, uint16_t *dst);
void Gpu_MoveImage(int sx, int sy, int dx, int dy, int w, int h);
/* Display area (GP1 05-08) and display enable (GP1 03). */
void Gpu_SetDisplay(int x, int y, int w, int h, int rgb24);
/* The next packets are background art (gpu_hd.h smooth pages); libgpu.c DrawOTag sets it per packet. */
void Gpu_SetSmooth(int on);
void Gpu_SetDisplayEnable(int on);
int Gpu_DisplayOn(void);
/* The visible picture as 0x00RRGGBB, w x h: at most 640 x 480, or that times the HD scale (gpu_hd.h); out must
 * hold Gpu_DisplaySize's w x h. Returns 0 when the display is off. */
void Gpu_DisplaySize(int *w, int *h);
int Gpu_ReadDisplay(uint32_t *out, int *w, int *h);
/* The current display area (for the host's window aspect). */
void Gpu_DisplayArea(int *x, int *y, int *w, int *h);

#endif /* DW1_GPU_H */
