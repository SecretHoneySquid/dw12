/* Psy-Q libgpu (Run-time Library 4.1, as linked into DW1) on the emulated GPU (gpu.c). Drawing
 * runs at once: DrawSync has nothing to wait for. DrawOTag walks the 24-bit packet links through
 * the 16 MB window of the native globals (dw1_native.h) and hands each packet body to GP0.
 * Based on the DW2 PC port's psyq/libgpu.c (CC0); DW1's library differs in places (SetDefDrawEnv's
 * NTSC dither limit, the TIM reader), which follow DW1's retail code. */
#include <stdio.h>
#include <string.h>

#include <libgpu.h>

#include "gpu.h"
#include "gpu_hd.h"
#include "host.h"

static int graph_debug;
static u_long *tim_ptr;

static u_long draw_mode(int dfe, int dtd, int tpage)
{
    return 0xE1000000 | (dtd ? 0x200 : 0) | (dfe ? 0x400 : 0) | (tpage & 0x9FF);
}

static u_long tex_window(const RECT *tw)
{
    if (tw == NULL) {
        return 0;
    }
    return 0xE2000000 | (((tw->y & 0xFF) >> 3) << 15) | (((tw->x & 0xFF) >> 3) << 10) |
           ((((~(tw->h - 1)) & 0xFF) >> 3) << 5) | (((~(tw->w - 1)) & 0xFF) >> 3);
}

static void set_len_code(void *p, int len, int code)
{
    u_char *b = p;
    b[3] = (u_char)len;
    b[7] = (u_char)code;
}

/* ---- control ---- */

int ResetGraph(int mode)
{
    /* 0: full reset (display off), 3: reset keeping the environments, 1: cancel drawing. */
    if (mode == 0 || mode == 3) {
        Gpu_Reset(mode == 0);
    }
    return 0;
}

int SetGraphDebug(int level)
{
    int old = graph_debug;
    graph_debug = level;
    return old;
}

int GetGraphDebug(void)
{
    return graph_debug;
}

void SetDispMask(int mask)
{
    Gpu_SetDisplayEnable(mask != 0);
}

int DrawSync(int mode)
{
    (void)mode;
    return 0; /* drawing is done when the call that issued it returns */
}

/* ---- VRAM transfers ---- */

int ClearImage(RECT *rect, u_char r, u_char g, u_char b)
{
    Gpu_Fill(rect->x, rect->y, rect->w, rect->h, r | (g << 8) | (b << 16));
    return 0;
}

int ClearImage2(RECT *rect, u_char r, u_char g, u_char b)
{
    return ClearImage(rect, r, g, b);
}

/* An image address below 8 MB is the PS1's RAM mirror (a NULL image: updateTileRow tests one map
 * tile and uploads another's, which may have none); it reads RAM there, as the PS1's DMA does. */
int LoadImage(RECT *rect, u_long *p)
{
    if ((uintptr_t)p < 0x800000u) {
        p = (u_long *)PS1_RAM(p);
    }
    Gpu_LoadImage(rect->x, rect->y, rect->w, rect->h, (const uint16_t *)p);
    return 0;
}

int StoreImage(RECT *rect, u_long *p)
{
    Gpu_StoreImage(rect->x, rect->y, rect->w, rect->h, (uint16_t *)p);
    return 0;
}

int MoveImage(RECT *rect, int x, int y)
{
    Gpu_MoveImage(rect->x, rect->y, x, y, rect->w, rect->h);
    return 0;
}

u_short LoadClut(u_long *clut, int x, int y)
{
    RECT r;
    r.x = (short)x;
    r.y = (short)y;
    r.w = 256;
    r.h = 1;
    LoadImage(&r, clut);
    return GetClut(x, y);
}

u_short LoadTPage(u_long *pix, int tp, int abr, int x, int y, int w, int h)
{
    RECT r;
    r.x = (short)x;
    r.y = (short)y;
    r.w = (short)(tp == 0 ? w / 4 : tp == 1 ? w / 2 : w);
    r.h = (short)h;
    LoadImage(&r, pix);
    return GetTPage(tp, abr, x, y);
}

/* ---- ordering tables ---- */

u_long *ClearOTag(u_long *ot, int n)
{
    int i;
    for (i = 0; i < n - 1; i++) {
        ot[i] = (u_long)(uintptr_t)&ot[i + 1] & 0xFFFFFF;
    }
    ot[n - 1] = 0xFFFFFF;
    return ot;
}

/* Reverse ordering table: ot[0] is the end tag, ot[i] links to ot[i - 1]. */
u_long *ClearOTagR(u_long *ot, int n)
{
    int i;
    for (i = n - 1; i > 0; i--) {
        ot[i] = (u_long)(uintptr_t)&ot[i - 1] & 0xFFFFFF;
    }
    ot[0] = 0xFFFFFF;
    return ot;
}

/* Packet list walk: tag = len << 24 | next (24 bits, 0xFFFFFF ends the list). */
void DrawOTag(u_long *p)
{
    unsigned int n = 0;
    uint64_t t;

    Host_PresentChanged(); /* a PutDispEnv before this drawing: its picture is ready */
    t = Host_ProfileStart();
    for (;;) {
        u_long tag = *p;
        int len = (int)(tag >> 24);

        if (len != 0) {
            Gpu_SetSmooth(GpuHd_On() ? GpuHd_IsMapPrim(p) : 0); /* background art the game marked (gpu_hd.h) */
            Gpu_Gp0((const uint32_t *)(p + 1), len);
        }
        if ((tag & 0xFFFFFF) == 0xFFFFFF) {
            break;
        }
        p = PS1_LINK_PTR(tag);
        if (++n == 0x100000) {
            printf("[gpu] DrawOTag: more than 0x100000 packets, list loops? Stopped.\n");
            break;
        }
    }
    Gpu_SetSmooth(0);
    Host_ProfileEnd(HOST_PROF_DRAW, t);
}

void DrawPrim(void *p)
{
    u_long tag = *(u_long *)p;
    int len = (int)(tag >> 24);
    if (len != 0) {
        Gpu_Gp0((const uint32_t *)((u_long *)p + 1), len);
    }
}

void AddPrim(void *ot, void *p)
{
    u_long *o = ot;
    u_long *t = p;
    *t = (*t & 0xFF000000) | (*o & 0xFFFFFF);
    *o = (*o & 0xFF000000) | ((u_long)(uintptr_t)t & 0xFFFFFF);
}

void AddPrims(void *ot, void *p0, void *p1)
{
    u_long *o = ot;
    u_long *t1 = p1;
    *t1 = (*t1 & 0xFF000000) | (*o & 0xFFFFFF);
    *o = (*o & 0xFF000000) | ((u_long)(uintptr_t)p0 & 0xFFFFFF);
}

void CatPrim(void *p0, void *p1)
{
    u_long *t = p0;
    *t = (*t & 0xFF000000) | ((u_long)(uintptr_t)p1 & 0xFFFFFF);
}

void TermPrim(void *p)
{
    u_long *t = p;
    *t = (*t & 0xFF000000) | 0xFFFFFF;
}

/* ---- environments ---- */

DRAWENV *PutDrawEnv(DRAWENV *env)
{
    u_long cmd[6];
    int x0 = env->clip.x, y0 = env->clip.y;
    int x1 = x0 + env->clip.w - 1, y1 = y0 + env->clip.h - 1;

    x0 = x0 < 0 ? 0 : x0 > 1023 ? 1023 : x0;
    x1 = x1 < 0 ? 0 : x1 > 1023 ? 1023 : x1;
    y0 = y0 < 0 ? 0 : y0 > 511 ? 511 : y0;
    y1 = y1 < 0 ? 0 : y1 > 511 ? 511 : y1;
    cmd[0] = 0xE3000000 | (y0 << 10) | x0;
    cmd[1] = 0xE4000000 | (y1 << 10) | x1;
    cmd[2] = 0xE5000000 | ((env->ofs[1] & 0x7FF) << 11) | (env->ofs[0] & 0x7FF);
    cmd[3] = draw_mode(env->dfe, env->dtd, env->tpage);
    cmd[4] = tex_window(&env->tw);
    cmd[5] = 0xE6000000;
    Gpu_Gp0((const uint32_t *)cmd, 6);
    GpuHd_Register(x0, y0, x1 - x0 + 1, y1 - y0 + 1);
    if (env->isbg) {
        Gpu_Fill(x0, y0, x1 - x0 + 1, y1 - y0 + 1, env->r0 | (env->g0 << 8) | (env->b0 << 16));
    }
    return env;
}

DISPENV *PutDispEnv(DISPENV *env)
{
    Gpu_SetDisplay(env->disp.x, env->disp.y, env->disp.w, env->disp.h, env->isrgb24);
    Host_DisplayChanged();
    return env;
}

DRAWENV *SetDefDrawEnv(DRAWENV *env, int x, int y, int w, int h)
{
    env->clip.x = (short)x;
    env->clip.y = (short)y;
    env->clip.w = (short)w;
    env->clip.h = (short)h;
    env->ofs[0] = (short)x;
    env->ofs[1] = (short)y;
    env->tw.x = env->tw.y = env->tw.w = env->tw.h = 0;
    env->tpage = 0x0A; /* GetTPage(0, 0, 640, 0) */
    env->dtd = 1;
    env->dfe = h < 257; /* NTSC (GetVideoMode() == 0): 256 lines; PAL would be 288 */
    env->isbg = 0;
    env->r0 = env->g0 = env->b0 = 0;
    return env;
}

DISPENV *SetDefDispEnv(DISPENV *env, int x, int y, int w, int h)
{
    env->disp.x = (short)x;
    env->disp.y = (short)y;
    env->disp.w = (short)w;
    env->disp.h = (short)h;
    env->screen.x = env->screen.y = env->screen.w = env->screen.h = 0;
    env->isinter = 0;
    env->isrgb24 = 0;
    env->pad0 = env->pad1 = 0;
    return env;
}

/* ---- packet helpers ---- */

u_short GetTPage(int tp, int abr, int x, int y)
{
    return (u_short)(((tp & 3) << 7) | ((abr & 3) << 5) | ((y & 0x100) >> 4) | ((x & 0x3FF) >> 6) |
                     ((y & 0x200) << 2));
}

u_short GetClut(int x, int y)
{
    return (u_short)((y << 6) | ((x >> 4) & 0x3F));
}

void SetPolyF3(POLY_F3 *p) { set_len_code(p, 4, 0x20); }
void SetPolyFT3(POLY_FT3 *p) { set_len_code(p, 7, 0x24); }
void SetPolyG3(POLY_G3 *p) { set_len_code(p, 6, 0x30); }
void SetPolyGT3(POLY_GT3 *p) { set_len_code(p, 9, 0x34); }
void SetPolyF4(POLY_F4 *p) { set_len_code(p, 5, 0x28); }
void SetPolyFT4(POLY_FT4 *p) { set_len_code(p, 9, 0x2C); }
void SetPolyG4(POLY_G4 *p) { set_len_code(p, 8, 0x38); }
void SetPolyGT4(POLY_GT4 *p) { set_len_code(p, 12, 0x3C); }
void SetSprt8(SPRT_8 *p) { set_len_code(p, 3, 0x74); }
void SetSprt16(SPRT_16 *p) { set_len_code(p, 3, 0x7C); }
void SetSprt(SPRT *p) { set_len_code(p, 4, 0x64); }
void SetTile1(TILE_1 *p) { set_len_code(p, 2, 0x68); }
void SetTile8(TILE_8 *p) { set_len_code(p, 2, 0x70); }
void SetTile16(TILE_16 *p) { set_len_code(p, 2, 0x78); }
void SetTile(TILE *p) { set_len_code(p, 3, 0x60); }
void SetLineF2(LINE_F2 *p) { set_len_code(p, 3, 0x40); }
void SetLineG2(LINE_G2 *p) { set_len_code(p, 4, 0x50); }

void SetLineF3(LINE_F3 *p)
{
    set_len_code(p, 5, 0x48);
    p->pad = 0x55555555;
}

void SetLineG3(LINE_G3 *p)
{
    set_len_code(p, 7, 0x58);
    p->pad = 0x55555555;
}

void SetLineF4(LINE_F4 *p)
{
    set_len_code(p, 6, 0x4C);
    p->pad = 0x55555555;
}

void SetLineG4(LINE_G4 *p)
{
    set_len_code(p, 9, 0x5C);
    p->pad = 0x55555555;
}

void SetSemiTrans(void *p, int abe)
{
    u_char *code = (u_char *)p + 7;
    *code = abe ? (*code | 2) : (*code & ~2);
}

void SetShadeTex(void *p, int tge)
{
    u_char *code = (u_char *)p + 7;
    *code = tge ? (*code | 1) : (*code & ~1);
}

void SetDrawMode(DR_MODE *p, int dfe, int dtd, int tpage, RECT *tw)
{
    ((u_char *)p)[3] = 2;
    p->code[0] = draw_mode(dfe, dtd, tpage);
    p->code[1] = tex_window(tw);
}

void SetDrawOffset(DR_OFFSET *p, u_short *ofs)
{
    ((u_char *)p)[3] = 2;
    p->code[0] = 0xE5000000 | (((u_long)ofs[1] & 0x7FF) << 11) | ((u_long)ofs[0] & 0x7FF);
    p->code[1] = 0;
}

/* Retail: len 0 (nothing drawn) when the image does not fit the packet's 13 data words. */
void SetDrawLoad(DR_LOAD *p, RECT *rect)
{
    int n = (rect->w * rect->h + 1) / 2;
    int len = n < 13 ? n + 4 : 0;
    u_long w0, w1;
    memcpy(&w0, &rect->x, 4);
    memcpy(&w1, &rect->w, 4);
    ((u_char *)p)[3] = (u_char)len;
    p->code[0] = 0xA0000000;
    p->code[1] = w0;
    p->code[2] = w1;
    ((u_long *)p)[len] = 0x01000000;
}

void SetDrawMove(DR_MOVE *p, RECT *rect, int x, int y)
{
    ((u_char *)p)[3] = (u_char)(rect->w != 0 && rect->h != 0 ? 5 : 0);
    p->code[0] = 0x01000000;
    p->code[1] = 0x80000000;
    p->code[2] = ((u_long)(u_short)rect->y << 16) | (u_short)rect->x;
    p->code[3] = ((u_long)(u_short)y << 16) | (u_short)x;
    p->code[4] = ((u_long)(u_short)rect->h << 16) | (u_short)rect->w;
}

/* ---- TIM files ---- */

int OpenTIM(u_long *addr)
{
    tim_ptr = addr;
    return 0;
}

/* Retail get_tim_addr: the words of one TIM at p, or -1 when the id word is not 0x10. */
static int tim_words(u_long *p, TIM_IMAGE *t)
{
    u_long clut_words = 0;
    if (p[0] != 0x10) {
        return -1;
    }
    t->mode = p[1];
    p += 2;
    if (t->mode & 8) {
        clut_words = p[0] >> 2;
        t->crect = (RECT *)(p + 1);
        t->caddr = p + 3;
        p += clut_words;
    } else {
        t->crect = NULL;
        t->caddr = NULL;
    }
    t->prect = (RECT *)(p + 1);
    t->paddr = p + 3;
    return (int)(clut_words + (p[0] >> 2) + 2);
}

TIM_IMAGE *ReadTIM(TIM_IMAGE *timimg)
{
    int n = tim_words(tim_ptr, timimg);
    if (n == -1) {
        return NULL;
    }
    tim_ptr += n;
    return timimg;
}
