/* HD output of the emulated GPU (gpu.c), adapted from the DW2 PC port's backend/psxgpu_hd.h (CC0, reviewed
 * 2026-10-13: computation, SDL threads and log lines only). The draw / display buffers are drawn a second time
 * at S x S pixels per VRAM pixel ("surfaces"), next to the 1x VRAM, which stays exactly as the PS1 GPU would
 * leave it: textures and palettes are always read from it, the game reads it back (StoreImage), and with scale
 * 1 nothing here runs. gpu.c passes every primitive and every VRAM write on after its 1x work. Left out of the
 * DW2 version: its GPU (SDL_GPU) renderer, 16:9 and sharpening; the precise (PGXP) vertex path is kept unused. */
#ifndef DW1_GPU_HD_H
#define DW1_GPU_HD_H

#include <stdint.h>

/* Drawing state of gpu.c (E1-E6). */
typedef struct {
    int clip_x0, clip_y0, clip_x1, clip_y1; /* draw area, inclusive */
    int ofs_x, ofs_y;
    uint32_t tpage;                         /* E1 bits 0-8 and 11 */
    int dither, draw_disp, flip_x, flip_y;
    int tw_mask_x, tw_mask_y, tw_off_x, tw_off_y;
    int set_mask, check_mask;
    int smooth; /* background art the game marked (Native_MapPrim): 1 a map tile, 2 a map overlay; 0 none */
} GpuState;

/* One polygon vertex in VRAM coordinates (drawing offset applied), colour 8 bits per channel; px, py, pz: a
 * precise position and depth (unused: polygons are passed with precise 0). */
typedef struct {
    int x, y;
    int r, g, b;
    int u, v;
    float px, py, pz;
} GpuVtx;

/* Texture of a primitive: mode 0 4-bit, 1 8-bit, 2 15-bit; page tx / ty, palette cx / cy. */
typedef struct {
    int mode;
    int tx, ty, cx, cy;
    int raw;
} GpuTex;

/* Scale 1..8 (1: off). Surfaces are rebuilt from the 1x VRAM at the next use. */
void GpuHd_SetScale(int scale);
int GpuHd_Scale(void);
int GpuHd_On(void);
/* Drawing threads (0 = one per logical core, at most 8); takes effect when the first HD frame is drawn. */
void GpuHd_SetThreads(int n);
/* Draws everything queued (before the 1x VRAM changes by a transfer: queued primitives see the textures as they
 * were when the packet was sent). */
void GpuHd_Sync(void);

/* A draw or display buffer rect (PutDrawEnv clip, PutDispEnv area). Kept when an existing surface holds it;
 * otherwise the surfaces it overlaps are dropped and it becomes one. */
void GpuHd_Register(int x, int y, int w, int h);
/* The display area (PutDispEnv): registered, and only drawing into it makes the shown picture new (GpuHd_Serial). */
void GpuHd_Display(int x, int y, int w, int h);

/* Primitives, drawn into the surface that holds the current draw area. */
void GpuHd_Triangle(const GpuState *st, const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, int gouraud,
                    const GpuTex *t, int semi, int abr, int precise);
void GpuHd_Rect(const GpuState *st, int x0, int y0, int w, int h, const GpuTex *t, int u0, int v0, int r, int g,
                int b, int semi, int abr);
void GpuHd_Line(const GpuState *st, const GpuVtx *a, const GpuVtx *b, int gouraud, int semi, int abr);

/* Transfers: a fill (colour in VRAM format), or a rect the 1x VRAM just got from the CPU or a VRAM copy
 * (copied into the surfaces, nearest). */
void GpuHd_Fill(int x, int y, int w, int h, uint16_t c);
void GpuHd_Refresh(int x, int y, int w, int h);

/* The display area (x, y, w, h in VRAM) from a surface: w*S x h*S pixels of 0x00RRGGBB into out (NULL: size
 * only). Returns 0 when HD is off or no surface holds the area. */
int GpuHd_ReadDisplay(int x, int y, int w, int h, uint32_t *out, int *ow, int *oh);
/* The surface pixels of the VRAM rect x, y, w, h (everything queued drawn first): a pointer to the pixel of
 * VRAM (x, y) and the row pitch in pixels, for native composites over a finished frame (sdk/wipe.c,
 * sdk/banner.c). NULL when HD is off or no surface holds the rect. */
uint16_t *GpuHd_Pixels(int x, int y, int w, int h, int *pitch);
/* Changes on every surface write or display change (the host skips converting unchanged pictures). */
unsigned GpuHd_Serial(void);

/* Background art (gpu_hd.c, "smooth pages"): primitives the game marks as background tiles or map overlays
 * (Native_MapPrim) are drawn at the HD scale from a filtered copy of their 4- or 8-bit texture page (Catmull-Rom,
 * transparent texels kept hard), rebuilt when the page or its palette changes in VRAM. On by default. */
void GpuHd_SetSmoothMaps(int on);
int GpuHd_SmoothMaps(void);
/* Upscaled background art (gpu_hd.c, "an HD pack", made by work/tools/hd_tiles.py): with smooth maps on, map tiles
 * the pack has are drawn from its pictures (recoloured for the current palette) instead of the filtered copy.
 * SetArtPack: the pack's folder (NULL or "": none; read at first use). SetArt: use it (on by default). ArtPack:
 * whether the folder holds a pack with tiles. */
void GpuHd_SetArtPack(const char *dir);
void GpuHd_SetArt(int on);
int GpuHd_ArtOn(void);
int GpuHd_ArtPack(void);
/* The game's marks, per frame (the kind, 0: unmarked): libgpu.c DrawOTag asks for each packet; GsDrawOt clears
 * them after drawing. */
int GpuHd_IsMapPrim(const void *packet);
void GpuHd_ClearMapPrims(void);

#endif /* DW1_GPU_HD_H */
