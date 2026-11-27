/* HD surfaces of the emulated GPU (gpu_hd.h). Adapted from the DW2 PC port's backend/psxgpu_hd.c (CC0, reviewed
 * 2026-10-13), software renderer only.
 *
 * A surface is one draw / display buffer rect of VRAM kept at S x S pixels per VRAM pixel in the PS1 format
 * (15-bit BGR + mask bit). Primitives are drawn into it at that resolution with the PS1 rules applied per pixel of
 * the surface; textures and palettes come from the 1x VRAM. Positions inside a surface: pixel (X, Y) samples the
 * VRAM point (x + X / S, y + Y / S), so a 1x pixel is the S x S block whose first pixel samples the same point as
 * the PS1 does. Vertex positions are fixed point with SUB fraction bits.
 *
 * Primitives are queued (with the drawing state they saw) and drawn at the next flush: before any transfer,
 * surface change or display read. A flush splits the surface rows between worker threads (row Y goes to part
 * Y % parts), every part walks the whole queue in order, so each pixel sees the primitives in packet order and the
 * result does not depend on the thread count. The game thread waits while they draw. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <SDL3/SDL.h>

#include "dw1_native.h"
#include "gpu.h"
#include "gpu_hd.h"
#include "host.h"

/* Thread entries realign the stack on 32-bit x86 (as main in host/main.c). */
#if defined(__i386__)
#define HD_ENTRY __attribute__((force_align_arg_pointer))
#else
#define HD_ENTRY
#endif

#define MAX_SURF 4
#define SUB 4

typedef struct {
    int x, y, w, h; /* VRAM rect */
    int m;          /* margin on each side, VRAM pixels (the DW2 port's 16:9; always 0 here) */
    uint16_t *px;   /* (w + 2m)*S x h*S, NULL until used */
    /* the map tiles drawn this frame, per surface pixel: the smooth texel colour and the 1x texel it stands for
       (0: no tile); map overlays that show the same art take the tile's smooth colour (draw_tri) */
    uint16_t *bgc, *bgn;
} Surf;

enum { CMD_TRI, CMD_RECT, CMD_LINE };

/* One queued primitive. */
typedef struct {
    int type;
    Surf *s;
    GpuState st;
    GpuVtx v[3];
    GpuTex tex;
    int textured, gouraud, semi, abr, precise;
    int x0, y0, w, h, u0, v0, r, g, b; /* rectangles */
    const uint16_t *page;              /* background art: the smooth page (256*S square) to sample, or NULL */
    int cutout;                        /* a map overlay showing the background under it (overlay_cutout) */
} Cmd;

#define OX(s) ((s)->x - (s)->m) /* VRAM x of surface column 0 */
#define PITCH(s) (((s)->w + 2 * (s)->m) * scale)

static Surf surf[MAX_SURF];
static int nsurf;
static int scale = 1;
static unsigned serial; /* changes on every surface write or display change */

/* PS1 dither offsets by (y & 3, x & 3), as in gpu.c. */
static const int dither_tbl[4][4] = {
    { -4, 0, -3, 1 },
    { 2, -2, 3, -1 },
    { -3, 1, -4, 0 },
    { 3, -1, 2, -2 },
};

/* ---- surfaces ---- */

static void free_surf(Surf *s)
{
    free(s->px);
    free(s->bgc);
    free(s->bgn);
    s->px = s->bgc = s->bgn = NULL;
}

static void drop(int i)
{
    free_surf(&surf[i]);
    memmove(&surf[i], &surf[i + 1], (size_t)(nsurf - i - 1) * sizeof(Surf));
    nsurf--;
    /* the vacated last slot still holds a copy of the surface moved down, its buffers included: clear it, or the
       next surface registered there shares them, and dropping that one frees the live surface's buffers */
    memset(&surf[nsurf], 0, sizeof(Surf));
}

static void release_all(void)
{
    int i;

    for (i = 0; i < nsurf; i++) {
        free_surf(&surf[i]);
    }
}

/* Surface pixels from the 1x VRAM (nearest) for the VRAM rect x, y, w, h inside s. */
static void copy_from_vram(Surf *s, int x, int y, int w, int h)
{
    int pitch = PITCH(s);
    int i, j, k;

    for (j = y; j < y + h; j++) {
        const uint16_t *src = Gpu_Vram[j & (GPU_VRAM_H - 1)];
        uint16_t *row = s->px + (size_t)(j - s->y) * scale * pitch;
        for (i = x; i < x + w; i++) {
            uint16_t c = src[i & (GPU_VRAM_W - 1)];
            uint16_t *d = row + (size_t)(i - OX(s)) * scale;
            for (k = 0; k < scale; k++) {
                d[k] = c;
            }
        }
        for (k = 1; k < scale; k++) {
            memcpy(row + (size_t)k * pitch + (size_t)(x - OX(s)) * scale, row + (size_t)(x - OX(s)) * scale,
                   (size_t)w * scale * sizeof(uint16_t));
        }
    }
}

static int ensure(Surf *s)
{
    if (s->px == NULL) {
        s->m = 0;
        s->px = calloc((size_t)PITCH(s) * s->h * scale, sizeof(uint16_t));
        s->bgc = calloc((size_t)PITCH(s) * s->h * scale, sizeof(uint16_t));
        s->bgn = calloc((size_t)PITCH(s) * s->h * scale, sizeof(uint16_t));
        if (s->px == NULL || s->bgc == NULL || s->bgn == NULL) {
            free_surf(s);
            printf("[gpu] HD surface %dx%d at %dx: out of memory\n", s->w, s->h, scale);
            return 0;
        }
        copy_from_vram(s, s->x, s->y, s->w, s->h);
    }
    return 1;
}

/* ---- queue and worker threads ---- */

static Cmd *queue;
static int queued, queue_cap;
static int threads_wanted; /* 0 = automatic */
static int parts = 1;      /* worker threads + the calling thread */

typedef struct {
    SDL_Thread *thread;
    SDL_Semaphore *go;
    int part;
} Worker;

static Worker workers[15];
static int nworkers;
static SDL_Semaphore *done;

static void draw_tri(const Cmd *c, int part, int parts);
static void draw_rect(const Cmd *c, int part, int parts);
static void draw_line(const Cmd *c, int part, int parts);
static void release_pages(void);

/* GpuHd_Parallel's function for the workers, NULL while they draw the queue */
static void (*job)(int part, int parts, void *arg);
static void *job_arg;

static void run_part(int part)
{
    int i;

    if (job != NULL) {
        job(part, parts, job_arg);
        return;
    }
    for (i = 0; i < queued; i++) {
        const Cmd *c = &queue[i];
        switch (c->type) {
        case CMD_TRI:
            draw_tri(c, part, parts);
            break;
        case CMD_RECT:
            draw_rect(c, part, parts);
            break;
        default:
            draw_line(c, part, parts);
            break;
        }
    }
}

static HD_ENTRY int worker_main(void *arg)
{
    Worker *w = arg;

    for (;;) {
        SDL_WaitSemaphore(w->go);
        if (w->part < 0) {
            return 0;
        }
        run_part(w->part);
        SDL_SignalSemaphore(done);
    }
}

static void start_workers(void)
{
    int n = threads_wanted;
    int i;

    if (n <= 0) {
        n = SDL_GetNumLogicalCPUCores();
        n = n > 8 ? 8 : n;
    }
    n = n < 1 ? 1 : n > 16 ? 16 : n;
    done = SDL_CreateSemaphore(0);
    for (i = 0; i < n - 1 && done != NULL; i++) {
        Worker *w = &workers[nworkers];
        w->part = nworkers + 1;
        w->go = SDL_CreateSemaphore(0);
        if (w->go == NULL) {
            break;
        }
        w->thread = SDL_CreateThread(worker_main, "hd", w);
        if (w->thread == NULL) {
            SDL_DestroySemaphore(w->go);
            break;
        }
        nworkers++;
    }
    parts = nworkers + 1;
    printf("[gpu] HD: %d drawing thread%s\n", parts, parts == 1 ? "" : "s");
}

/* Every part of the current work (the queue, or job) on the workers and the calling thread. */
static void run_parts(void)
{
    uint64_t t = Host_ProfileStart();
    int i;

    if (done == NULL) {
        start_workers();
    }
    for (i = 0; i < nworkers; i++) {
        SDL_SignalSemaphore(workers[i].go);
    }
    run_part(0);
    for (i = 0; i < nworkers; i++) {
        SDL_WaitSemaphore(done);
    }
    Host_ProfileEnd(HOST_PROF_HD, t);
}

static int shown_x, shown_y, shown_w, shown_h; /* the display area (GpuHd_Display), 0 x 0 until set */
static int contains(const Surf *s, int x, int y, int w, int h);

/* 1: s holds the displayed area, so writing it changes the picture (serial) */
static int shows(const Surf *s)
{
    return shown_w == 0 || s == NULL || contains(s, shown_x, shown_y, shown_w, shown_h);
}

/* Draws the queue into the surfaces. The serial changes only when it drew into the displayed surface: drawing the
   next frame into the other buffer does not make the shown picture new. */
static void flush(void)
{
    int i, shown = shown_w == 0;

    if (queued == 0) {
        return;
    }
    for (i = 0; i < queued && !shown; i++) {
        shown = shows(queue[i].s);
    }
    run_parts();
    queued = 0;
    if (shown) {
        serial++;
    }
}

/* fn(part, parts, arg) for every part on the drawing threads and the calling thread (after a flush). */
static void parallel(void (*fn)(int part, int parts, void *arg), void *arg)
{
    flush();
    job = fn;
    job_arg = arg;
    run_parts();
    job = NULL;
    job_arg = NULL;
}

static Cmd *push(int type, Surf *s, const GpuState *st)
{
    Cmd *c;

    if (queued == queue_cap) {
        int cap = queue_cap ? queue_cap * 2 : 4096;
        Cmd *q = realloc(queue, (size_t)cap * sizeof(Cmd));
        if (q == NULL) {
            flush();
        } else {
            queue = q;
            queue_cap = cap;
        }
    }
    c = &queue[queued++];
    c->type = type;
    c->s = s;
    c->st = *st;
    c->page = NULL;
    c->cutout = 0;
    return c;
}

void GpuHd_SetThreads(int n)
{
    threads_wanted = n;
}

void GpuHd_Sync(void)
{
    flush();
}

void GpuHd_SetScale(int s)
{
    s = s < 1 ? 1 : s > 8 ? 8 : s;
    if (s != scale) {
        flush();
        release_all();
        release_pages();
        scale = s;
        serial++;
    }
}

int GpuHd_Scale(void)
{
    return scale;
}

int GpuHd_On(void)
{
    return scale > 1;
}

static int contains(const Surf *s, int x, int y, int w, int h)
{
    return x >= s->x && y >= s->y && x + w <= s->x + s->w && y + h <= s->y + s->h;
}

void GpuHd_Register(int x, int y, int w, int h)
{
    int i;

    if (w <= 0 || h <= 0) {
        return;
    }
    flush();
    serial++; /* a flip: the display may show another buffer now */
    for (i = 0; i < nsurf; i++) {
        if (contains(&surf[i], x, y, w, h)) {
            return;
        }
    }
    for (i = nsurf - 1; i >= 0; i--) {
        Surf *s = &surf[i];
        if (x < s->x + s->w && s->x < x + w && y < s->y + s->h && s->y < y + h) {
            drop(i);
        }
    }
    if (nsurf == MAX_SURF) {
        drop(0);
    }
    memset(&surf[nsurf], 0, sizeof(Surf)); /* no buffers yet (px, bgc, bgn: ensure allocates them) */
    surf[nsurf].x = x;
    surf[nsurf].y = y;
    surf[nsurf].w = w;
    surf[nsurf].h = h;
    nsurf++;
}

void GpuHd_Display(int x, int y, int w, int h)
{
    GpuHd_Register(x, y, w, h);
    shown_x = x;
    shown_y = y;
    shown_w = w;
    shown_h = h;
}

/* The surface holding the current draw area (allocated), or NULL. */
static Surf *target(const GpuState *st)
{
    static int missed;
    int i;

    for (i = 0; i < nsurf; i++) {
        Surf *s = &surf[i];
        if (contains(s, st->clip_x0, st->clip_y0, st->clip_x1 - st->clip_x0 + 1, st->clip_y1 - st->clip_y0 + 1)) {
            return ensure(s) ? s : NULL;
        }
    }
    if (!missed) {
        missed = 1;
        printf("[gpu] HD: draw area %d,%d..%d,%d is in no surface, drawn at 1x only (logged once)\n", st->clip_x0,
               st->clip_y0, st->clip_x1, st->clip_y1);
    }
    return NULL;
}

/* Clip rect of the current draw area in surface pixels, inclusive. */
static void hd_clip(const GpuState *st, const Surf *s, int *x0, int *y0, int *x1, int *y1)
{
    *x0 = (st->clip_x0 - OX(s)) * scale;
    *y0 = (st->clip_y0 - s->y) * scale;
    *x1 = (st->clip_x1 + 1 - OX(s)) * scale - 1;
    *y1 = (st->clip_y1 + 1 - s->y) * scale - 1;
}

/* ---- background art: smooth pages ----
 *
 * The game marks its background primitives (map tiles, map overlays: Native_MapPrim). Such a primitive is drawn
 * from a smooth copy of its texture page: the 256 x 256 texels through the palette, resampled to 256*S squared with
 * Catmull-Rom (transparent texels stay hard: a pixel is transparent when its nearest texel is, and its colour comes
 * from the opaque texels around it only). A copy is rebuilt when its page, palette or neighbourhood changes in VRAM
 * (a tile scrolling in, an evening palette). The map tiles live in 4 x 3 slots of 128 x 128 texels at VRAM
 * 768..1023 x 0..383 that hold neighbouring tiles (slot = tile x mod 4, y mod 3), so there the resampling reads
 * across slot borders with wrap-around and tiles join without seams.
 *
 * Making a copy is the costly part (at 3x with an HD pack, all of a screen's pages took 50-100 ms), and the time of
 * day and the evolution fade write the map palette every frame. So a write to a copy's palette only rebuilds it when
 * its colours changed (the day-to-dusk steps write the same palette 5 frames in a row), and a rebuilt copy is made
 * in blocks of BLK x BLK texels as the primitives drawn from it need them (page_span: the texels a primitive can
 * sample, from its texture coordinates over the part of it inside the draw area), not as a whole: the 8 tile pages
 * overlap (page x 768 + 64 k holds slot columns k and k + 1), and only part of a page is on screen. A block is made
 * with the same arithmetic as a whole copy, so the pixels are the same. */

#define MAX_PAGES 16
#define MAX_MARKS 1024
#define TILE_X 768 /* the tile slots in VRAM (x in 16-bit words) */
#define TILE_W 256
#define TILE_H 384
#define BORDER 2                     /* texels of context around a page */
#define SRC_W (256 + 2 * BORDER)
#define BLK 16                       /* texels: copies are made in blocks of BLK x BLK */
#define NBLK (256 / BLK)
_Static_assert(NBLK <= 16, "Page.made holds a block row in 16 bits");

typedef struct {
    int u0, v0, w, h; /* texels in the page */
    int piece;        /* the HD pack's picture of it (art_pieces), or -1 */
} PageArt;

typedef struct {
    int used;
    int tx, ty, mode, cx, cy; /* texture page in VRAM, 0 4-bit / 1 8-bit, palette */
    int dirty;
    int pal_check;            /* its palette was written: rebuilt at the next use if the colours are not pal's */
    uint16_t pal[256];        /* the palette it was built with (16 or 256 colours) */
    unsigned last;            /* frame of the last use (eviction) */
    uint16_t *px;             /* 256*S x 256*S PS1 colours, 0 transparent */
    uint16_t made[NBLK];      /* the blocks made since the last rebuild: bit bx of made[by] (page_blocks) */
    unsigned build;           /* counts the rebuilds (the ArtFill setups kept for one: fill_for) */
    int sep;                  /* the smooth path of this build (page_source): 1 separable, 0 4 x 4, -1 not chosen */
    uint16_t *src;            /* SRC_W squared: the page's texels and context, PS1 colours (page_source) */
    int qart;                 /* tile pages: the quarters with an upscaled picture (art_quarters) */
    int amap[4];              /* and of each, the pack's map and tile key */
    uint64_t akey[4];
    PageArt *art;             /* map image pages: the overlay pieces drawn from it (piece_note), nart of them */
    int nart;
    unsigned art_serial;      /* overlay_serial when they were noted */
} Page;

static Page pages[MAX_PAGES];
static unsigned overlay_serial = 1; /* writes to the map images (VRAM x 384.., y 0..255): overlay_cutout, pieces */
static Page *last_page;             /* the one smooth_page returned last */
static int smooth_maps = 1;
static int hd_debug = -1;
static unsigned frame_no;
static const void *marks[MAX_MARKS];
static unsigned char mark_kind[MAX_MARKS];
static int nmarks;

void Native_MapPrim(void *prim, int kind)
{
    if (nmarks < MAX_MARKS) {
        mark_kind[nmarks] = (unsigned char)kind;
        marks[nmarks++] = prim;
    }
}

int GpuHd_IsMapPrim(const void *packet)
{
    int i;

    for (i = 0; i < nmarks; i++) {
        if (marks[i] == packet) {
            return mark_kind[i];
        }
    }
    return 0;
}

static int nbgq; /* map tiles queued this frame (overlay_cutout) */

static Uint64 piece_load_ns; /* DW1_HD_DEBUG: piece pictures loaded this frame, and the time it took */
static int piece_loads;

void GpuHd_ClearMapPrims(void)
{
    if (piece_loads > 0 && hd_debug > 0) {
        printf("[gpu] HD pack: %d piece pictures in %.0f ms\n", piece_loads, (double)piece_load_ns / 1e6);
    }
    piece_loads = 0;
    piece_load_ns = 0;
    nmarks = 0;
    nbgq = 0;
    frame_no++;
}

static void art_release(void);
static void fills_drop(void);

static void release_pages(void)
{
    int i;

    for (i = 0; i < MAX_PAGES; i++) {
        free(pages[i].px);
        free(pages[i].art);
        free(pages[i].src);
        pages[i].px = NULL;
        pages[i].art = NULL;
        pages[i].src = NULL;
        pages[i].nart = 0;
        pages[i].used = 0;
    }
    fills_drop();
    art_release();
}

void GpuHd_SetSmoothMaps(int on)
{
    smooth_maps = on != 0;
}

int GpuHd_SmoothMaps(void)
{
    return smooth_maps;
}

static int in_tiles(const Page *e)
{
    return e->mode == 1 && e->tx >= TILE_X && e->ty < TILE_H;
}

/* PS1 colour of texel (x, y) of page e, in texels from its corner; outside the page the tile slots wrap around,
 * other pages clamp. */
static uint16_t page_texel(const Page *e, int x, int y)
{
    int vy, w;

    if (in_tiles(e)) {
        int ax = (e->tx - TILE_X) * 2 + x, ay = e->ty + y;
        ax = ((ax % (TILE_W * 2)) + TILE_W * 2) % (TILE_W * 2);
        ay = ((ay % TILE_H) + TILE_H) % TILE_H;
        w = Gpu_Vram[ay][TILE_X + ax / 2];
        return Gpu_Vram[e->cy][(e->cx + ((w >> ((ax & 1) * 8)) & 0xFF)) & (GPU_VRAM_W - 1)];
    }
    x = x < 0 ? 0 : x > 255 ? 255 : x;
    y = y < 0 ? 0 : y > 255 ? 255 : y;
    vy = (e->ty + y) & (GPU_VRAM_H - 1);
    if (e->mode == 0) {
        w = Gpu_Vram[vy][(e->tx + (x >> 2)) & (GPU_VRAM_W - 1)];
        return Gpu_Vram[e->cy][(e->cx + ((w >> ((x & 3) * 4)) & 0xF)) & (GPU_VRAM_W - 1)];
    }
    w = Gpu_Vram[vy][(e->tx + (x >> 1)) & (GPU_VRAM_W - 1)];
    return Gpu_Vram[e->cy][(e->cx + ((w >> ((x & 1) * 8)) & 0xFF)) & (GPU_VRAM_W - 1)];
}

/* Catmull-Rom taps per output phase k < S: output pixel i*S + k (centre i + (k + 0.5) / S in texels) reads texels
 * i + off[k] .. i + off[k] + 3. */
static float cr_w[8][4];
static int cr_off[8];
static int cr_scale;

static void cr_setup(void)
{
    int k;

    if (cr_scale == scale) {
        return;
    }
    for (k = 0; k < scale; k++) {
        float t = (k + 0.5f) / scale - 0.5f, f;
        int i0 = t < 0 ? -1 : 0;
        f = t - i0;
        cr_off[k] = i0 - 1;
        cr_w[k][0] = ((-0.5f * f + 1.0f) * f - 0.5f) * f;
        cr_w[k][1] = (1.5f * f - 2.5f) * f * f + 1.0f;
        cr_w[k][2] = ((-1.5f * f + 2.0f) * f + 0.5f) * f;
        cr_w[k][3] = (0.5f * f - 0.5f) * f * f;
    }
    cr_scale = scale;
}

typedef struct {
    Page *e;
    const uint16_t *src;         /* the page and its context, PS1 colours (SRC_W squared) */
    float *tmp;                  /* separable path: SRC_W rows x 256*S x 3 */
    int x0, y0, x1, y1;          /* the page pixels to make, [x0, x1) x [y0, y1) */
    int r0, r1;                  /* separable path: the source rows they read, [r0, r1) */
} Build;

static uint16_t pack(float r, float g, float b, uint16_t nearest)
{
    int ir = (int)(r + 0.5f), ig = (int)(g + 0.5f), ib = (int)(b + 0.5f);
    uint16_t c;

    ir = ir < 0 ? 0 : ir > 31 ? 31 : ir;
    ig = ig < 0 ? 0 : ig > 31 ? 31 : ig;
    ib = ib < 0 ? 0 : ib > 31 ? 31 : ib;
    c = (uint16_t)(ir | ig << 5 | ib << 10 | (nearest & 0x8000));
    return c == 0 ? nearest : c; /* 0 would be transparent */
}

/* opaque page, pass 1: every source row resampled across */
static void job_rows(int part, int parts, void *arg)
{
    Build *b = arg;
    int n = 256 * scale, y, x, j;

    for (y = b->r0 + part; y < b->r1; y += parts) {
        const uint16_t *row = &b->src[y * SRC_W];
        float *o = &b->tmp[(size_t)y * n * 3];
        for (x = b->x0; x < b->x1; x++) {
            int k = x % scale, i = BORDER + x / scale + cr_off[k];
            float r = 0, g = 0, bl = 0;
            for (j = 0; j < 4; j++) {
                uint16_t c = row[i + j];
                r += cr_w[k][j] * (c & 31);
                g += cr_w[k][j] * ((c >> 5) & 31);
                bl += cr_w[k][j] * ((c >> 10) & 31);
            }
            o[x * 3] = r;
            o[x * 3 + 1] = g;
            o[x * 3 + 2] = bl;
        }
    }
}

/* opaque page, pass 2: down the columns into the page copy */
static void job_cols(int part, int parts, void *arg)
{
    Build *b = arg;
    int n = 256 * scale, y, x, j;

    for (y = b->y0 + part; y < b->y1; y += parts) {
        int k = y % scale, i = BORDER + y / scale + cr_off[k];
        uint16_t *o = &b->e->px[(size_t)y * n];
        const uint16_t *near = &b->src[(BORDER + y / scale) * SRC_W + BORDER];
        for (x = b->x0; x < b->x1; x++) {
            float r = 0, g = 0, bl = 0;
            for (j = 0; j < 4; j++) {
                const float *t = &b->tmp[((size_t)(i + j) * n + x) * 3];
                r += cr_w[k][j] * t[0];
                g += cr_w[k][j] * t[1];
                bl += cr_w[k][j] * t[2];
            }
            o[x] = pack(r, g, bl, near[x / scale]);
        }
    }
}

/* Texels that are not art: transparent (0), or black with the semi-transparent bit, which the map overlays use
 * for their empty parts (drawn additive, it changes nothing). Their colour is never blended into a neighbour's. */
#define EMPTY(c) (((c) & 0x7FFF) == 0)

/* page with empty texels: 4 x 4 taps over the art texels only */
static void job_alpha(int part, int parts, void *arg)
{
    Build *b = arg;
    int n = 256 * scale, y, x, jx, jy;

    for (y = b->y0 + part; y < b->y1; y += parts) {
        int ky = y % scale, iy = BORDER + y / scale + cr_off[ky];
        uint16_t *o = &b->e->px[(size_t)y * n];
        for (x = b->x0; x < b->x1; x++) {
            int kx = x % scale, ix = BORDER + x / scale + cr_off[kx];
            uint16_t near = b->src[(BORDER + y / scale) * SRC_W + BORDER + x / scale];
            float r = 0, g = 0, bl = 0, sw = 0;
            if (EMPTY(near)) {
                o[x] = near; /* transparent, or black with the semi-transparent bit: kept as it is */
                continue;
            }
            for (jy = 0; jy < 4; jy++) {
                const uint16_t *row = &b->src[(iy + jy) * SRC_W + ix];
                for (jx = 0; jx < 4; jx++) {
                    uint16_t c = row[jx];
                    float w;
                    if (EMPTY(c)) {
                        continue;
                    }
                    w = cr_w[ky][jy] * cr_w[kx][jx];
                    r += w * (c & 31);
                    g += w * ((c >> 5) & 31);
                    bl += w * ((c >> 10) & 31);
                    sw += w;
                }
            }
            o[x] = sw < 0.25f ? near : pack(r / sw, g / sw, bl / sw, near);
        }
    }
}

static Build smooth_b;
static float *smooth_tmp;
static size_t smooth_tmp_cap;

/* Page e's texels and their context (e->src) and its smooth path (e->sep): separable when none of them is empty
 * (and there is room for it), else 4 x 4. Once per rebuild; 0 when out of memory. */
static int page_source(Page *e)
{
    int x, y, opaque = 1;
    size_t need = (size_t)SRC_W * 256 * scale * 3;

    if (e->sep >= 0) {
        return 1;
    }
    if (e->src == NULL && (e->src = malloc((size_t)SRC_W * SRC_W * sizeof(uint16_t))) == NULL) {
        return 0;
    }
    cr_setup();
    for (y = 0; y < SRC_W; y++) {
        for (x = 0; x < SRC_W; x++) {
            uint16_t c = page_texel(e, x - BORDER, y - BORDER);
            e->src[y * SRC_W + x] = c;
            opaque &= !EMPTY(c);
        }
    }
    if (opaque && need > smooth_tmp_cap) {
        free(smooth_tmp);
        smooth_tmp = malloc(need * sizeof(float));
        smooth_tmp_cap = smooth_tmp != NULL ? need : 0;
    }
    e->sep = opaque && smooth_tmp != NULL;
    return 1;
}

/* The smooth copy of the texels [u0, u0 + w) x [v0, v0 + h) of page e (page_source first). Every pixel is made as by
 * a whole-page build. */
static void smooth_rect(Page *e, int u0, int v0, int w, int h)
{
    Build *b = &smooth_b;

    b->e = e;
    b->src = e->src;
    b->tmp = smooth_tmp;
    b->x0 = u0 * scale;
    b->x1 = (u0 + w) * scale;
    b->y0 = v0 * scale;
    b->y1 = (v0 + h) * scale;
    if (e->sep) {
        /* job_cols' output row y reads source rows BORDER + y / S - 2 .. BORDER + y / S + 2 */
        b->r0 = v0 + BORDER - 2 < 0 ? 0 : v0 + BORDER - 2;
        b->r1 = v0 + h + BORDER + 2 > SRC_W ? SRC_W : v0 + h + BORDER + 2;
        parallel(job_rows, b);
        parallel(job_cols, b);
    } else {
        parallel(job_alpha, b);
    }
}

/* ---- background art: upscaled tiles (an HD pack) ----
 *
 * A pack (work/tools/hd_tiles.py) is a folder: index.txt ("dw1 hd backgrounds 1", "scale P", then a "<hash> <map>"
 * line per tile), <map>/<hash>.png (the tile P times larger, upscaled through the map's palette 0) and
 * <map>/palettes.bin (the map's palettes as in its .TFS, 256 colours each). A tile slot's picture is found by the
 * FNV-1a hash of its 128 x 128 texels in VRAM (the .TFS bytes); of the maps with that tile, the one with a palette
 * nearest the current one is used. The pictures are made from palette 0; under any other palette (evening, night,
 * the steps between them) a pixel takes, from each of the 2 x 2 texels around it, that texel's current colour plus
 * the pixel's own difference from the texel's palette-0 colour (scaled as the texel's brightness changed), weighted
 * by distance and by how alike the pixel is to that texel in palette 0. Under palette 0 the picture is drawn as it
 * is. Tiles the pack does not have keep the smooth copy. */

#define ART_CACHE 32
#define ART_MAX_MAPS 512
#define ART_SIGMA2 400.0f /* how alike two colours count as alike: within about 20 of 255 */

typedef struct {
    uint64_t key;
    int map;
} ArtKey;

typedef struct {
    char name[16];
    int npal;
    uint16_t pal[8][256];
} ArtMap;

typedef struct {
    uint64_t key;
    int map, s, used; /* used: loaded or failed */
    unsigned last;
    uint8_t *rgb; /* 128*s squared, 8-bit RGB; NULL when the picture would not load */
} Art;

static char art_dir[1024];
static int art_read;   /* index.txt read (or found missing) */
static int art_on = 1;
static int art_scale;  /* the pack's */
static ArtKey *art_keys;
static int nart_keys, art_keys_cap;
static ArtMap *art_maps;
static int nart_maps;
static Art art_cache[ART_CACHE];
static unsigned art_tick;
static unsigned slots_serial = 1, slots_hashed; /* writes to the tile slots; the one slot_key is of */
static uint64_t slot_key[12];
static int slot_map[12];

/* overlay pieces ("upscaled overlay pieces" below) */
#define MAX_PAGE_PIECES 128
#define PIECE_CACHE 256
#define OVERLAY_X 384

typedef struct {
    uint64_t key;
    int map;
    char name[40];
    uint16_t *pal; /* read at first use */
    int npal;
} ArtPiece;

typedef struct {
    int piece, s, used;
    unsigned last;
    uint8_t *rgb; /* w*s x h*s 8-bit RGB, NULL when it would not load */
} PieceArt;

static ArtPiece *art_pieces;
static int nart_pieces, art_pieces_cap;
static PieceArt piece_cache[PIECE_CACHE];
static unsigned piece_tick;
static int current_map = -1; /* the map most tile slots come from (art_prepare) */

static int cmp_art_piece(const void *a, const void *b)
{
    const ArtPiece *x = a, *y = b;

    return x->key < y->key ? -1 : x->key > y->key ? 1 : 0;
}

static void piece_add(uint64_t key, int map, const char *name)
{
    if (nart_pieces == art_pieces_cap) {
        int cap = art_pieces_cap ? art_pieces_cap * 2 : 1024;
        ArtPiece *p = realloc(art_pieces, (size_t)cap * sizeof(ArtPiece));
        if (p == NULL) {
            return;
        }
        art_pieces = p;
        art_pieces_cap = cap;
    }
    memset(&art_pieces[nart_pieces], 0, sizeof(ArtPiece));
    art_pieces[nart_pieces].key = key;
    art_pieces[nart_pieces].map = map;
    snprintf(art_pieces[nart_pieces].name, sizeof(art_pieces[nart_pieces].name), "%s", name);
    nart_pieces++;
}


static void pieces_release(int forget);

static void art_release(void)
{
    int i;

    for (i = 0; i < ART_CACHE; i++) {
        free(art_cache[i].rgb);
        memset(&art_cache[i], 0, sizeof(Art));
    }
    pieces_release(0);
}

static void pages_dirty(void)
{
    int i;

    for (i = 0; i < MAX_PAGES; i++) {
        pages[i].dirty = 1;
    }
}

void GpuHd_SetArtPack(const char *dir)
{
    flush();
    art_release();
    pieces_release(1);
    free(art_keys);
    free(art_maps);
    art_keys = NULL;
    art_maps = NULL;
    nart_keys = art_keys_cap = nart_maps = 0;
    snprintf(art_dir, sizeof(art_dir), "%s", dir != NULL ? dir : "");
    art_read = 0;
    pages_dirty();
}

void GpuHd_SetArt(int on)
{
    if ((on != 0) != art_on) {
        flush();
        art_on = on != 0;
        pages_dirty();
    }
}

int GpuHd_ArtOn(void)
{
    return art_on;
}

static uint64_t hex64(const char *s, const char **end)
{
    uint64_t v = 0;
    int n = 0;

    for (;; s++, n++) {
        int d = *s >= '0' && *s <= '9' ? *s - '0' : *s >= 'a' && *s <= 'f' ? *s - 'a' + 10
              : *s >= 'A' && *s <= 'F' ? *s - 'A' + 10 : -1;
        if (d < 0) {
            break;
        }
        v = v << 4 | (uint64_t)d;
    }
    *end = n == 16 ? s : NULL;
    return v;
}

static int cmp_art_key(const void *a, const void *b)
{
    const ArtKey *x = a, *y = b;

    return x->key < y->key ? -1 : x->key > y->key ? 1 : x->map - y->map;
}

/* The map's entry (its palettes read now), or -1. */
static int art_map(const char *name)
{
    char path[1200];
    FILE *f;
    ArtMap *m;
    int i;

    for (i = 0; i < nart_maps; i++) {
        if (strcmp(art_maps[i].name, name) == 0) {
            return i;
        }
    }
    if (nart_maps == ART_MAX_MAPS || strlen(name) >= sizeof(m->name)) {
        return -1;
    }
    m = &art_maps[nart_maps];
    snprintf(m->name, sizeof(m->name), "%s", name);
    snprintf(path, sizeof(path), "%s/%s/palettes.bin", art_dir, name);
    f = fopen(path, "rb");
    if (f == NULL) {
        return -1;
    }
    m->npal = (int)fread(m->pal, 512, 8, f);
    fclose(f);
    return m->npal > 0 ? nart_maps++ : -1;
}

static void art_index(void)
{
    char path[1200], line[256], name[64];
    FILE *f;

    if (art_read) {
        return;
    }
    art_read = 1;
    if (art_dir[0] == 0) {
        return;
    }
    snprintf(path, sizeof(path), "%s/index.txt", art_dir);
    f = fopen(path, "r");
    if (f == NULL) {
        printf("[gpu] no HD pack in %s\n", art_dir);
        return;
    }
    if (fgets(line, sizeof(line), f) == NULL || strncmp(line, "dw1 hd backgrounds 1", 20) != 0 ||
        fgets(line, sizeof(line), f) == NULL || sscanf(line, "scale %d", &art_scale) != 1 || art_scale < 1 ||
        art_scale > 8 || (art_maps = calloc(ART_MAX_MAPS, sizeof(ArtMap))) == NULL) {
        printf("[gpu] %s: not an HD pack index\n", path);
        fclose(f);
        return;
    }
    while (fgets(line, sizeof(line), f)) {
        const char *rest;
        uint64_t key;
        int m;
        if (line[0] == 'P' && line[1] == ' ') { /* an overlay piece: P <hash> <map> <name> */
            char pname[64];
            key = hex64(line + 2, &rest);
            if (rest != NULL && sscanf(rest, " %63s %63s", name, pname) == 2 && (m = art_map(name)) >= 0) {
                piece_add(key, m, pname);
            }
            continue;
        }
        key = hex64(line, &rest);
        if (rest == NULL || sscanf(rest, " %63s", name) != 1 || (m = art_map(name)) < 0) {
            continue;
        }
        if (nart_keys == art_keys_cap) {
            int cap = art_keys_cap ? art_keys_cap * 2 : 1024;
            ArtKey *k = realloc(art_keys, (size_t)cap * sizeof(ArtKey));
            if (k == NULL) {
                break;
            }
            art_keys = k;
            art_keys_cap = cap;
        }
        art_keys[nart_keys].key = key;
        art_keys[nart_keys++].map = m;
    }
    fclose(f);
    qsort(art_keys, (size_t)nart_keys, sizeof(ArtKey), cmp_art_key);
    qsort(art_pieces, (size_t)nart_pieces, sizeof(ArtPiece), cmp_art_piece);
    printf("[gpu] HD pack %s: %d tiles and %d overlay pieces of %d maps at %dx\n", art_dir, nart_keys, nart_pieces,
           nart_maps, art_scale);
}

int GpuHd_ArtPack(void)
{
    art_index();
    return nart_keys > 0;
}

/* FNV-1a 64 of tile slot (sx, sy)'s texels, in their byte order (hd_tiles.py fnv64). */
static uint64_t slot_hash(int sx, int sy)
{
    uint64_t h = 0xCBF29CE484222325ULL;
    int x, y;

    for (y = 0; y < 128; y++) {
        const uint16_t *row = &Gpu_Vram[sy * 128 + y][TILE_X + sx * 64];
        for (x = 0; x < 64; x++) {
            h = (h ^ (row[x] & 0xFF)) * 0x100000001B3ULL;
            h = (h ^ (row[x] >> 8)) * 0x100000001B3ULL;
        }
    }
    return h;
}

/* The hash of a slot of zeros (an empty grid cell, ClearImage). */
static uint64_t zero_tile_hash(void)
{
    static uint64_t h;
    int k;

    if (h == 0) {
        h = 0xCBF29CE484222325ULL;
        for (k = 0; k < 128 * 128; k++) {
            h *= 0x100000001B3ULL;
        }
    }
    return h;
}

static int pal_distance(const uint16_t *a, const uint16_t *b)
{
    int i, d = 0;

    for (i = 0; i < 256; i++) {
        int x = a[i], y = b[i];
        d += abs((x & 31) - (y & 31)) + abs(((x >> 5) & 31) - ((y >> 5) & 31)) + abs(((x >> 10) & 31) - ((y >> 10) & 31));
    }
    return d;
}

/* The map whose picture of tile `key` to use under palette clut, or -1. */
/* The first entry of tile `key` in the sorted index (nart_keys when none). */
static int art_first(uint64_t key)
{
    int lo = 0, hi = nart_keys;

    while (lo < hi) {
        int mid = (lo + hi) / 2;
        if (art_keys[mid].key < key) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return lo;
}

/* The map whose picture of tile `key` to use under palette clut, or -1. A tile can be in several maps (variants of
 * a screen); each map's picture was upscaled with its own neighbours, so the map that has the most of the other tile
 * slots wins (`votes`, per map index; NULL: none), then the one with a palette nearest the current one. */
static int art_find_voted(uint64_t key, const uint16_t *clut, const unsigned char *votes)
{
    int lo, best = -1, bestv = -1, bestd = 0x7FFFFFFF;

    for (lo = art_first(key); lo < nart_keys && art_keys[lo].key == key; lo++) {
        const ArtMap *m = &art_maps[art_keys[lo].map];
        int p, v = votes != NULL ? votes[art_keys[lo].map] : 0;
        for (p = 0; p < m->npal; p++) {
            int d = pal_distance(m->pal[p], clut);
            if (v > bestv || (v == bestv && d < bestd)) {
                bestv = v;
                bestd = d;
                best = art_keys[lo].map;
            }
        }
    }
    return best;
}

static int art_find(uint64_t key, const uint16_t *clut)
{
    return art_find_voted(key, clut, NULL);
}

static Art *art_cached(int map, uint64_t key)
{
    int i;

    for (i = 0; i < ART_CACHE; i++) {
        Art *a = &art_cache[i];
        if (a->used && a->key == key && a->map == map && a->s == scale) {
            return a;
        }
    }
    return NULL;
}

/* A tile's picture at the drawing scale as 8-bit RGB, or NULL. Any thread. */
static uint8_t *art_load(int map, uint64_t key, int s)
{
    char path[1200];
    SDL_Surface *img, *t;
    uint8_t *out;
    int n = 128 * s, x, y;

    snprintf(path, sizeof(path), "%s/%s/%08x%08x.png", art_dir, art_maps[map].name, (unsigned)(key >> 32),
             (unsigned)key);
    img = SDL_LoadPNG(path);
    if (img == NULL) {
        return NULL;
    }
    t = img->w == 128 * art_scale && img->h == 128 * art_scale ? SDL_ConvertSurface(img, SDL_PIXELFORMAT_XRGB8888)
                                                                : NULL;
    SDL_DestroySurface(img);
    if (t != NULL && s != art_scale) {
        img = SDL_ScaleSurface(t, n, n, SDL_SCALEMODE_LINEAR);
        SDL_DestroySurface(t);
        t = img;
    }
    if (t == NULL) {
        return NULL;
    }
    out = malloc((size_t)n * n * 3);
    for (y = 0; out != NULL && y < n; y++) {
        const uint32_t *row = (const uint32_t *)((const uint8_t *)t->pixels + (size_t)y * t->pitch);
        uint8_t *o = out + (size_t)y * n * 3;
        for (x = 0; x < n; x++) {
            o[x * 3] = (uint8_t)(row[x] >> 16);
            o[x * 3 + 1] = (uint8_t)(row[x] >> 8);
            o[x * 3 + 2] = (uint8_t)row[x];
        }
    }
    SDL_DestroySurface(t);
    return out;
}

typedef struct {
    int n, map[12];
    uint64_t key[12];
    uint8_t *rgb[12];
} ArtFetch;

static void job_fetch(int part, int parts, void *arg)
{
    ArtFetch *f = arg;
    int i;

    for (i = part; i < f->n; i += parts) {
        f->rgb[i] = art_load(f->map[i], f->key[i], scale);
    }
}

/* Every tile slot's picture for palette clut found and in the cache (the missing ones loaded side by side). */
static void art_prepare(const uint16_t *clut)
{
    static ArtFetch f;
    static unsigned char votes[ART_MAX_MAPS];
    Uint64 t0;
    int i, j;

    if (slots_hashed != slots_serial) {
        for (i = 0; i < 12; i++) {
            slot_key[i] = slot_hash(i % 4, i / 4);
        }
        slots_hashed = slots_serial;
        if (hd_debug > 0) { /* DW1_HD_DEBUG: the slots the pack has no picture for (all-zero slots are empty) */
            static uint64_t logged[64];
            static int nlogged;
            for (i = 0; i < 12; i++) {
                int k;
                if (art_find(slot_key[i], clut) >= 0 || slot_key[i] == zero_tile_hash()) {
                    continue;
                }
                for (k = 0; k < nlogged && logged[k] != slot_key[i]; k++) {
                }
                if (k == nlogged) {
                    logged[nlogged++ % 64] = slot_key[i];
                    printf("[gpu] HD pack: no picture for tile %08x%08x (slot %d)\n", (unsigned)(slot_key[i] >> 32),
                           (unsigned)slot_key[i], i);
                }
            }
        }
    }
    /* votes: how many of the 12 slots each map has a picture of (the map on screen has nearly all) */
    memset(votes, 0, sizeof(votes));
    for (i = 0; i < 12; i++) {
        unsigned char seen[ART_MAX_MAPS / 8] = { 0 };
        int k;
        for (k = art_first(slot_key[i]); k < nart_keys && art_keys[k].key == slot_key[i]; k++) {
            int m = art_keys[k].map;
            if (!(seen[m / 8] & 1 << (m % 8))) {
                seen[m / 8] |= (unsigned char)(1 << (m % 8));
                votes[m]++;
            }
        }
    }
    current_map = -1;
    for (i = 0, j = 0; i < nart_maps; i++) {
        if (votes[i] > j) {
            j = votes[i];
            current_map = i;
        }
    }
    f.n = 0;
    art_tick++;
    for (i = 0; i < 12; i++) {
        Art *a;
        slot_map[i] = art_find_voted(slot_key[i], clut, votes);
        if (slot_map[i] < 0) {
            continue;
        }
        a = art_cached(slot_map[i], slot_key[i]);
        if (a != NULL) {
            a->last = art_tick; /* in use: not evicted below */
            continue;
        }
        for (j = 0; j < f.n && !(f.key[j] == slot_key[i] && f.map[j] == slot_map[i]); j++) {
        }
        if (j == f.n) {
            f.map[f.n] = slot_map[i];
            f.key[f.n++] = slot_key[i];
        }
    }
    if (f.n == 0) {
        return;
    }
    t0 = SDL_GetTicksNS();
    parallel(job_fetch, &f);
    if (hd_debug > 0) {
        printf("[gpu] HD pack: %d pictures in %.0f ms\n", f.n, (double)(SDL_GetTicksNS() - t0) / 1e6);
    }
    for (j = 0; j < f.n; j++) {
        Art *a = &art_cache[0];
        for (i = 1; i < ART_CACHE && a->used; i++) {
            if (!art_cache[i].used || art_cache[i].last < a->last) {
                a = &art_cache[i];
            }
        }
        free(a->rgb);
        a->used = 1;
        a->key = f.key[j];
        a->map = f.map[j];
        a->s = scale;
        a->rgb = f.rgb[j];
        a->last = art_tick;
        if (a->rgb == NULL) {
            printf("[gpu] HD pack: %s/%08x%08x.png would not load\n", art_maps[a->map].name,
                   (unsigned)(a->key >> 32), (unsigned)a->key);
        }
    }
}

typedef struct {
    Page *e;
    const uint8_t *rgb;          /* w*S x h*S */
    int ox, oy, w, h;            /* the rect of the page it goes to, texels */
    int X0, X1, Y0, Y1;          /* the part of it to make, pixels from its corner: [X0, X1) x [Y0, Y1) */
    int same;                    /* the current palette is the picture's own */
    uint16_t cur[256];
    float c8[256][3], d8[256][3]; /* current and picture colours of each texel value, 0..255 */
    float k[256][3];             /* how much brighter each became */
    unsigned char ix[258 * 258]; /* the rect's texels and one texel around ((w + 2) x (h + 2)) */
} ArtFill;

static const unsigned char bayer4[4][4] = { { 0, 8, 2, 10 }, { 12, 4, 14, 6 }, { 3, 11, 1, 9 }, { 15, 7, 13, 5 } };

static void job_art(int part, int parts, void *arg)
{
    const ArtFill *a = arg;
    int nw = a->w * scale, pn = 256 * scale, iw = a->w + 2, X, Y;

    for (Y = a->Y0 + part; Y < a->Y1; Y += parts) {
        const uint8_t *src = a->rgb + (size_t)Y * nw * 3;
        uint16_t *o = a->e->px + (size_t)(a->oy * scale + Y) * pn + a->ox * scale;
        const unsigned char *nrow = &a->ix[(Y / scale + 1) * iw + 1];
        float fy = (Y + 0.5f) / scale - 0.5f;
        int y0 = (int)floorf(fy);
        float wy = fy - y0;
        for (X = a->X0; X < a->X1; X++) {
            uint16_t near = a->cur[nrow[X / scale]], c;
            float r = src[X * 3], g = src[X * 3 + 1], b = src[X * 3 + 2], dith;
            int ir, ig, ib;
            if (EMPTY(near)) {
                o[X] = near;
                continue;
            }
            if (!a->same) {
                float fx = (X + 0.5f) / scale - 0.5f, wx, sr = 0, sg = 0, sb = 0, sw = 0;
                int x0 = (int)floorf(fx), j;
                wx = fx - x0;
                for (j = 0; j < 4; j++) {
                    int i = a->ix[(y0 + (j >> 1) + 1) * iw + x0 + (j & 1) + 1];
                    const float *d = a->d8[i], *cc = a->c8[i], *k = a->k[i];
                    float dr = r - d[0], dg = g - d[1], db = b - d[2], w;
                    if (EMPTY(a->cur[i])) {
                        continue;
                    }
                    w = ((j & 1) ? wx : 1 - wx) * ((j >> 1) ? wy : 1 - wy);
                    w /= 1.0f + (dr * dr + dg * dg + db * db) * (1.0f / ART_SIGMA2);
                    sr += w * (cc[0] + k[0] * dr);
                    sg += w * (cc[1] + k[1] * dg);
                    sb += w * (cc[2] + k[2] * db);
                    sw += w;
                }
                if (sw > 1e-6f) {
                    r = sr / sw;
                    g = sg / sw;
                    b = sb / sw;
                }
            }
            /* to 5 bits a channel, ordered dither at the drawing resolution against banding */
            dith = (bayer4[Y & 3][X & 3] + 0.5f) / 16.0f;
            ir = (int)(r * (31.0f / 255.0f) + dith);
            ig = (int)(g * (31.0f / 255.0f) + dith);
            ib = (int)(b * (31.0f / 255.0f) + dith);
            ir = ir < 0 ? 0 : ir > 31 ? 31 : ir;
            ig = ig < 0 ? 0 : ig > 31 ? 31 : ig;
            ib = ib < 0 ? 0 : ib > 31 ? 31 : ib;
            c = (uint16_t)(ir | ig << 5 | ib << 10 | (near & 0x8000));
            o[X] = c == 0 ? near : c; /* 0 would be transparent */
        }
    }
}

static float c8(int c5)
{
    return (float)(c5 << 3 | c5 >> 2);
}

/* The page's current palette (npal colours) against the picture's own (base). */
static void art_palette(ArtFill *f, const Page *e, const uint16_t *base, int npal)
{
    int i, ch;

    memset(f->cur, 0, sizeof(f->cur));
    for (i = 0; i < npal; i++) {
        int c = Gpu_Vram[e->cy & (GPU_VRAM_H - 1)][(e->cx + i) & (GPU_VRAM_W - 1)], d = base[i];
        f->cur[i] = (uint16_t)c;
        for (ch = 0; ch < 3; ch++) {
            f->c8[i][ch] = c8((c >> (5 * ch)) & 31);
            f->d8[i][ch] = c8((d >> (5 * ch)) & 31);
            f->k[i][ch] = (f->c8[i][ch] + 16.0f) / (f->d8[i][ch] + 16.0f);
            f->k[i][ch] = f->k[i][ch] > 2.0f ? 2.0f : f->k[i][ch];
        }
    }
    f->same = memcmp(f->cur, base, (size_t)npal * sizeof(uint16_t)) == 0;
}

/* Page quarters (bit q: x 128 * (q & 1), y 128 * (q >> 1) texels) that have upscaled art, with their slots. */
static int art_quarters(const Page *e, int slot[4])
{
    uint16_t clut[256];
    int q, bits = 0;

    art_index();
    if (nart_keys == 0) {
        return 0;
    }
    for (q = 0; q < 256; q++) {
        clut[q] = Gpu_Vram[e->cy & (GPU_VRAM_H - 1)][(e->cx + q) & (GPU_VRAM_W - 1)];
    }
    art_prepare(clut);
    for (q = 0; q < 4; q++) {
        int ax = ((e->tx - TILE_X) * 2 + (q & 1) * 128) % (TILE_W * 2), ay = (e->ty + (q >> 1) * 128) % TILE_H;
        Art *a;
        slot[q] = (ay / 128) * 4 + ax / 128;
        a = slot_map[slot[q]] >= 0 ? art_cached(slot_map[slot[q]], slot_key[slot[q]]) : NULL;
        if (a != NULL && a->rgb != NULL) {
            bits |= 1 << q;
        }
    }
    return bits;
}

/* ArtFill setups (palette tables, texel indices) kept for the page's current build, so the blocks of one quarter or
 * piece made one after the other share them: key 0..3 a tile page quarter, 4 + i the page's overlay piece note i. */
#define FILL_CACHE 8

static struct {
    Page *e;
    unsigned build, tick;
    int key;
    ArtFill f;
} fills[FILL_CACHE];
static unsigned fill_tick;

static void fills_drop(void)
{
    int i;

    for (i = 0; i < FILL_CACHE; i++) {
        fills[i].e = NULL;
    }
}

/* The kept setup for (e, key), or NULL with *slot the entry to set up (the one used longest ago). */
static ArtFill *fill_for(Page *e, int key, ArtFill **slot)
{
    int i, old = 0;

    for (i = 0; i < FILL_CACHE; i++) {
        if (fills[i].e == e && fills[i].build == e->build && fills[i].key == key) {
            fills[i].tick = ++fill_tick;
            return &fills[i].f;
        }
        if (fills[old].e != NULL && (fills[i].e == NULL || fills[i].tick < fills[old].tick)) {
            old = i; /* a free entry, else the one used longest ago */
        }
    }
    fills[old].e = e;
    fills[old].build = e->build;
    fills[old].key = key;
    fills[old].tick = ++fill_tick;
    *slot = &fills[old].f;
    return NULL;
}

/* The texels [x, x + w) x [y, y + h) of quarter q of tile page e (one with a picture: e->qart) from the upscaled
 * picture, as the whole quarter would be; 0 when the picture could not be had again (the caller paints the smooth
 * copy there instead of leaving the page's old pixels). */
static int art_rect(Page *e, int q, int x, int y, int w, int h)
{
    ArtFill *f, *set = NULL;
    Art *a = art_cached(e->amap[q], e->akey[q]);
    int i, j;

    if (a == NULL || a->rgb == NULL) { /* dropped from the cache since the rebuild: loaded again */
        int slot[4];
        art_quarters(e, slot);
        a = art_cached(e->amap[q], e->akey[q]);
        if (a == NULL || a->rgb == NULL) {
            return 0;
        }
    }
    f = fill_for(e, q, &set);
    if (f == NULL) {
        int ax0, ay0;
        f = set;
        f->e = e;
        f->ox = (q & 1) * 128;
        f->oy = (q >> 1) * 128;
        f->w = f->h = 128;
        art_palette(f, e, art_maps[e->amap[q]].pal[0], 256);
        ax0 = (e->tx - TILE_X) * 2 + f->ox;
        ay0 = e->ty + f->oy;
        for (j = 0; j < 130; j++) {
            int ay = ((ay0 + j - 1) % TILE_H + TILE_H) % TILE_H;
            for (i = 0; i < 130; i++) {
                int ax = ((ax0 + i - 1) % (TILE_W * 2) + TILE_W * 2) % (TILE_W * 2);
                f->ix[j * 130 + i] = (unsigned char)(Gpu_Vram[ay][TILE_X + ax / 2] >> ((ax & 1) * 8));
            }
        }
    }
    f->rgb = a->rgb;
    f->X0 = x * scale;
    f->X1 = (x + w) * scale;
    f->Y0 = y * scale;
    f->Y1 = (y + h) * scale;
    parallel(job_art, f);
    return 1;
}

/* ---- background art: upscaled overlay pieces ----
 *
 * The map overlays (walls in front of the characters, flames, water, fences) are pieces of the map images in VRAM
 * (x 384..767, y 0..255), packed side by side. Each piece is in the pack on its own (work/tools/hd_pieces.py:
 * "P <hash> <map> <name>" lines, <map>/<name>.png and <name>.pal: its palette, 16 or 256 colours), found by the
 * FNV-1a hash of its width, height and texels. A piece is noted the first time an overlay draws it (piece_note):
 * its picture is pasted into the page copy over the smooth one, recoloured for the current palette as the tiles
 * are, and again whenever the page is rebuilt. New map images drop the notes. */

static void page_blocks(Page *e, int bx0, int bx1, int by0, int by1);

static int in_overlay(const Page *e)
{
    return e->mode < 2 && e->tx >= OVERLAY_X && e->tx < TILE_X && e->ty == 0;
}

/* Texel (u, v) of page e, as its palette index. */
static int page_index(const Page *e, int u, int v)
{
    const uint16_t *row = Gpu_Vram[(e->ty + v) & (GPU_VRAM_H - 1)];
    if (e->mode == 1) {
        return (row[(e->tx + (u >> 1)) & (GPU_VRAM_W - 1)] >> ((u & 1) * 8)) & 0xFF;
    }
    return (row[(e->tx + (u >> 2)) & (GPU_VRAM_W - 1)] >> ((u & 3) * 4)) & 0xF;
}

/* hd_pieces.py fnv64: width and height (2 bytes each, little-endian), then the texels, a byte each. */
static uint64_t piece_hash(const Page *e, int u0, int v0, int w, int h)
{
    uint64_t x = 0xCBF29CE484222325ULL;
    const unsigned char dims[4] = { (unsigned char)w, (unsigned char)(w >> 8), (unsigned char)h,
                                    (unsigned char)(h >> 8) };
    int i, u, v;

    for (i = 0; i < 4; i++) {
        x = (x ^ dims[i]) * 0x100000001B3ULL;
    }
    for (v = v0; v < v0 + h; v++) {
        for (u = u0; u < u0 + w; u++) {
            x = (x ^ (uint64_t)page_index(e, u, v)) * 0x100000001B3ULL;
        }
    }
    return x;
}

static int piece_palette(ArtPiece *p)
{
    char path[1200];
    FILE *f;

    if (p->pal != NULL) {
        return p->npal;
    }
    snprintf(path, sizeof(path), "%s/%s/%s.pal", art_dir, art_maps[p->map].name, p->name);
    p->pal = calloc(256, sizeof(uint16_t));
    f = fopen(path, "rb");
    if (p->pal == NULL || f == NULL) {
        if (f != NULL) {
            fclose(f);
        }
        p->npal = 0;
        return 0;
    }
    p->npal = (int)fread(p->pal, sizeof(uint16_t), 256, f);
    fclose(f);
    return p->npal;
}

/* The pack's piece for the texels at (u0, v0, w, h) of page e, or -1: of the entries with that hash and the page's
 * palette size, the one from the map on screen, else the first. */
static int piece_find(const Page *e, int u0, int v0, int w, int h)
{
    uint64_t key = piece_hash(e, u0, v0, w, h);
    int lo = 0, hi = nart_pieces, best = -1, npal = e->mode == 1 ? 256 : 16;

    while (lo < hi) {
        int mid = (lo + hi) / 2;
        if (art_pieces[mid].key < key) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    for (; lo < nart_pieces && art_pieces[lo].key == key; lo++) {
        if (piece_palette(&art_pieces[lo]) != npal) {
            continue;
        }
        if (best < 0 || art_pieces[lo].map == current_map) {
            best = lo;
        }
    }
    return best;
}

/* A picture of w x h texels from the pack at the drawing scale as 8-bit RGB, or NULL. Any thread. */
static uint8_t *load_picture(const char *path, int w, int h, int s)
{
    SDL_Surface *img, *t;
    uint8_t *out;
    int nw = w * s, nh = h * s, x, y;

    img = SDL_LoadPNG(path);
    if (img == NULL) {
        return NULL;
    }
    t = img->w == w * art_scale && img->h == h * art_scale ? SDL_ConvertSurface(img, SDL_PIXELFORMAT_XRGB8888) : NULL;
    SDL_DestroySurface(img);
    if (t != NULL && s != art_scale) {
        img = SDL_ScaleSurface(t, nw, nh, SDL_SCALEMODE_LINEAR);
        SDL_DestroySurface(t);
        t = img;
    }
    if (t == NULL) {
        return NULL;
    }
    out = malloc((size_t)nw * nh * 3);
    for (y = 0; out != NULL && y < nh; y++) {
        const uint32_t *row = (const uint32_t *)((const uint8_t *)t->pixels + (size_t)y * t->pitch);
        uint8_t *o = out + (size_t)y * nw * 3;
        for (x = 0; x < nw; x++) {
            o[x * 3] = (uint8_t)(row[x] >> 16);
            o[x * 3 + 1] = (uint8_t)(row[x] >> 8);
            o[x * 3 + 2] = (uint8_t)row[x];
        }
    }
    SDL_DestroySurface(t);
    return out;
}

static const uint8_t *piece_picture(int piece, int w, int h)
{
    char path[1200];
    PieceArt *a = &piece_cache[0];
    int i;

    for (i = 0; i < PIECE_CACHE; i++) {
        if (piece_cache[i].used && piece_cache[i].piece == piece && piece_cache[i].s == scale) {
            piece_cache[i].last = ++piece_tick;
            return piece_cache[i].rgb;
        }
        if (!piece_cache[i].used || piece_cache[i].last < a->last) {
            a = &piece_cache[i];
        }
    }
    snprintf(path, sizeof(path), "%s/%s/%s.png", art_dir, art_maps[art_pieces[piece].map].name, art_pieces[piece].name);
    free(a->rgb);
    a->used = 1;
    a->piece = piece;
    a->s = scale;
    a->last = ++piece_tick;
    {
        Uint64 t0 = SDL_GetTicksNS();
        a->rgb = load_picture(path, w, h, scale);
        piece_load_ns += SDL_GetTicksNS() - t0;
        piece_loads++;
    }
    if (a->rgb == NULL) {
        printf("[gpu] HD pack: %s would not load\n", path);
    }
    return a->rgb;
}

/* Overlay piece note i's picture into page e's copy at its rect, recoloured for the page's palette; only the part
 * inside the texels [cu, cu + cw) x [cv, cv + ch). */
static void piece_paste(Page *e, int i, int cu, int cv, int cw, int ch)
{
    const PageArt *pa = &e->art[i];
    ArtPiece *p = &art_pieces[pa->piece];
    const uint8_t *rgb;
    ArtFill *f, *set = NULL;
    int x0 = cu > pa->u0 ? cu : pa->u0, y0 = cv > pa->v0 ? cv : pa->v0;
    int x1 = cu + cw < pa->u0 + pa->w ? cu + cw : pa->u0 + pa->w;
    int y1 = cv + ch < pa->v0 + pa->h ? cv + ch : pa->v0 + pa->h;
    int x, y;

    if (x0 >= x1 || y0 >= y1) {
        return;
    }
    rgb = piece_picture(pa->piece, pa->w, pa->h);
    if (rgb == NULL) {
        return;
    }
    f = fill_for(e, 4 + i, &set);
    if (f == NULL) {
        f = set;
        f->e = e;
        f->ox = pa->u0;
        f->oy = pa->v0;
        f->w = pa->w;
        f->h = pa->h;
        art_palette(f, e, p->pal, p->npal);
        for (y = 0; y < pa->h + 2; y++) { /* a piece's neighbours in the image are other pieces: its own edge repeats */
            int v = pa->v0 + (y == 0 ? 0 : y > pa->h ? pa->h - 1 : y - 1);
            for (x = 0; x < pa->w + 2; x++) {
                int u = pa->u0 + (x == 0 ? 0 : x > pa->w ? pa->w - 1 : x - 1);
                f->ix[y * (pa->w + 2) + x] = (unsigned char)page_index(e, u, v);
            }
        }
    }
    f->rgb = rgb;
    f->X0 = (x0 - pa->u0) * scale;
    f->X1 = (x1 - pa->u0) * scale;
    f->Y0 = (y0 - pa->v0) * scale;
    f->Y1 = (y1 - pa->v0) * scale;
    parallel(job_art, f);
}

/* An overlay drawn from page e with texture rect [umin, umax) x [vmin, vmax): noted, and its picture put in at
 * once the first time (the page copy is not rebuilt for it). */
static void piece_note(Page *e, const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2)
{
    int umin = v0->u < v1->u ? v0->u : v1->u, umax = v0->u > v1->u ? v0->u : v1->u;
    int vmin = v0->v < v1->v ? v0->v : v1->v, vmax = v0->v > v1->v ? v0->v : v1->v, i;
    PageArt *pa;

    umin = v2->u < umin ? v2->u : umin;
    umax = v2->u > umax ? v2->u : umax;
    vmin = v2->v < vmin ? v2->v : vmin;
    vmax = v2->v > vmax ? v2->v : vmax;
    if (!art_on || nart_pieces == 0 || !in_overlay(e) || umax <= umin || vmax <= vmin || umax > 256 || vmax > 256) {
        return;
    }
    if (e->art == NULL && (e->art = calloc(MAX_PAGE_PIECES, sizeof(PageArt))) == NULL) {
        return;
    }
    if (e->art_serial != overlay_serial) {
        /* new map images: the notes are dropped. The blocks not made yet would have had them pasted (they were
           in the copy when it was rebuilt): made first */
        if (e->nart > 0) {
            page_blocks(e, 0, NBLK - 1, 0, NBLK - 1);
        }
        e->nart = 0;
        e->art_serial = overlay_serial;
        e->build++; /* the piece setups (fill_for) were for the notes */
    }
    for (i = 0; i < e->nart; i++) {
        pa = &e->art[i];
        if (pa->u0 == umin && pa->v0 == vmin && pa->w == umax - umin && pa->h == vmax - vmin) {
            return;
        }
    }
    if (e->nart == MAX_PAGE_PIECES) {
        return;
    }
    pa = &e->art[e->nart++];
    pa->u0 = umin;
    pa->v0 = vmin;
    pa->w = umax - umin;
    pa->h = vmax - vmin;
    pa->piece = piece_find(e, pa->u0, pa->v0, pa->w, pa->h);
    if (hd_debug > 0) {
        printf("[gpu] map overlay piece %dx%d at %d,%d of page %d,%d: %s\n", pa->w, pa->h, pa->u0, pa->v0, e->tx, e->ty,
               pa->piece >= 0 ? art_pieces[pa->piece].name : "not in the pack");
    }
    if (pa->piece >= 0) {
        piece_paste(e, e->nart - 1, 0, 0, 256, 256);
    }
}

/* The loaded pictures freed; forget: the pack's list of pieces too (another pack). */
static void pieces_release(int forget)
{
    int i;

    for (i = 0; i < PIECE_CACHE; i++) {
        free(piece_cache[i].rgb);
        memset(&piece_cache[i], 0, sizeof(PieceArt));
    }
    if (forget) {
        for (i = 0; i < nart_pieces; i++) {
            free(art_pieces[i].pal);
        }
        free(art_pieces);
        art_pieces = NULL;
        nart_pieces = art_pieces_cap = 0;
    }
}

/* Page e's palette in VRAM now (16 or 256 colours, read as page_texel does) into pal; returns the count. */
static int page_palette(const Page *e, uint16_t *pal)
{
    int n = e->mode ? 256 : 16, i;

    for (i = 0; i < n; i++) {
        pal[i] = Gpu_Vram[e->cy & (GPU_VRAM_H - 1)][(e->cx + i) & (GPU_VRAM_W - 1)];
    }
    return n;
}

/* A rebuild: nothing of the copy is made yet (page_blocks makes what the primitives need); the tiles' upscaled
 * pictures chosen now, the overlay pieces' notes dropped after new map images, the palette kept (pal_check). */
static void page_reset(Page *e)
{
    int slot[4], q;

    e->qart = art_on && in_tiles(e) ? art_quarters(e, slot) : 0;
    for (q = 0; q < 4; q++) {
        if (e->qart & 1 << q) {
            e->amap[q] = slot_map[slot[q]];
            e->akey[q] = slot_key[slot[q]];
        }
    }
    if (e->art != NULL && in_overlay(e) && e->art_serial != overlay_serial) {
        e->nart = 0; /* new map images: noted again as they are drawn (also with the art off: the palette check) */
        e->art_serial = overlay_serial;
    }
    e->sep = -1;
    memset(e->made, 0, sizeof(e->made));
    e->build++;
    page_palette(e, e->pal);
    e->pal_check = 0;
    e->dirty = 0;
}

/* The blocks [bx, bx + bw) x [by, by + bh) of page e made: for a tile page per quarter, the upscaled picture or the
 * smooth copy (a quarter with a picture is wholly painted by it); else the smooth copy, then the noted overlay pieces
 * over it in the order they were noted. */
static void make_rect(Page *e, int bx, int by, int bw, int bh)
{
    int u0 = bx * BLK, v0 = by * BLK, u1 = (bx + bw) * BLK, v1 = (by + bh) * BLK, q, i;

    if (in_tiles(e)) {
        for (q = 0; q < 4; q++) {
            int qu = (q & 1) * 128, qv = (q >> 1) * 128;
            int a0 = u0 > qu ? u0 : qu, a1 = u1 < qu + 128 ? u1 : qu + 128;
            int c0 = v0 > qv ? v0 : qv, c1 = v1 < qv + 128 ? v1 : qv + 128;
            if (a0 >= a1 || c0 >= c1) {
                continue;
            }
            if ((e->qart & 1 << q) && art_rect(e, q, a0 - qu, c0 - qv, a1 - a0, c1 - c0)) {
                /* painted from the upscaled picture */
            } else if (page_source(e)) {   /* no picture (or it could not be had again): the smooth copy */
                smooth_rect(e, a0, c0, a1 - a0, c1 - c0);
            }
        }
    } else {
        if (page_source(e)) {
            smooth_rect(e, u0, v0, u1 - u0, v1 - v0);
        }
        if (art_on && e->art != NULL && in_overlay(e)) { /* the notes of this build (page_reset, piece_note) */
            for (i = 0; i < e->nart; i++) {
                if (e->art[i].piece >= 0) {
                    piece_paste(e, i, u0, v0, u1 - u0, v1 - v0);
                }
            }
        }
    }
    for (i = by; i < by + bh; i++) {
        e->made[i] |= (uint16_t)(((1u << bw) - 1) << bx);
    }
}

/* The blocks [bx0, bx1] x [by0, by1] of page e made where they are not: as one rect when none is, else in runs. */
static void page_blocks(Page *e, int bx0, int bx1, int by0, int by1)
{
    uint16_t mask = (uint16_t)(((2u << bx1) - 1) & ~((1u << bx0) - 1));
    int by, bx, none = 1, all = 1;

    for (by = by0; by <= by1; by++) {
        none &= (e->made[by] & mask) == 0;
        all &= (e->made[by] & mask) == mask;
    }
    if (all) {
        return;
    }
    if (none) {
        make_rect(e, bx0, by0, bx1 - bx0 + 1, by1 - by0 + 1);
        return;
    }
    for (by = by0; by <= by1; by++) {
        for (bx = bx0; bx <= bx1;) {
            int b2 = bx;
            if (e->made[by] >> bx & 1) {
                bx++;
                continue;
            }
            while (b2 < bx1 && !(e->made[by] >> (b2 + 1) & 1)) {
                b2++;
            }
            make_rect(e, bx, by, b2 - bx + 1, 1);
            bx = b2 + 1;
        }
    }
}

static int tri_map(const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, double m[6]);

/* The blocks (at most 2 ranges, wrapping) of the texels [lo, hi], lo down to -1, hi up to 256. */
static int block_ranges(int lo, int hi, int r[2][2])
{
    if (hi - lo >= 255) {
        r[0][0] = 0;
        r[0][1] = NBLK - 1;
        return 1;
    }
    lo &= 255;
    hi &= 255;
    if (lo <= hi) {
        r[0][0] = lo / BLK;
        r[0][1] = hi / BLK;
        return 1;
    }
    r[0][0] = lo / BLK;
    r[0][1] = NBLK - 1;
    r[1][0] = 0;
    r[1][1] = hi / BLK;
    return 2;
}

/* The texels a primitive drawn from a smooth page can sample: span[0..1] its u range, span[2..3] its v range, the
 * low end down to -1 and the high end up to 256 (wrapping as draw_tri does); 0, span untouched: none (nothing of it
 * is inside the draw area). draw_tri reads the page at hu = (u24 * S) >> 24, u24 the fixed-point u at the pixel:
 * where the row starts, the exact u floored to 2^-16 plus 2^-17, then stepped by the exact step floored to 2^-24.
 * So hu / S is at most 2^-17 above the exact u, and not below the floor of the exact u at the row's first pixel where
 * u does not fall along the row (else at most 2^-12 below it). The exact u at a drawn pixel is within the corners'
 * range (the primitive is convex, u affine on the screen) and, the pixel being inside the draw area, within u's range
 * over the corners of the part of the primitive's box inside it; the same for v. */
static int page_span(const GpuState *st, const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, int span[4])
{
    const GpuVtx *v[3] = { v0, v1, v2 };
    double m[6], bx[2], by[2];
    int c[4], k, i, j;

    bx[0] = bx[1] = v0->x;
    by[0] = by[1] = v0->y;
    for (i = 1; i < 3; i++) {
        bx[0] = v[i]->x < bx[0] ? v[i]->x : bx[0];
        bx[1] = v[i]->x > bx[1] ? v[i]->x : bx[1];
        by[0] = v[i]->y < by[0] ? v[i]->y : by[0];
        by[1] = v[i]->y > by[1] ? v[i]->y : by[1];
    }
    bx[0] = bx[0] > st->clip_x0 ? bx[0] : st->clip_x0;
    bx[1] = bx[1] < st->clip_x1 + 1 ? bx[1] : st->clip_x1 + 1;
    by[0] = by[0] > st->clip_y0 ? by[0] : st->clip_y0;
    by[1] = by[1] < st->clip_y1 + 1 ? by[1] : st->clip_y1 + 1;
    if (bx[0] > bx[1] || by[0] > by[1]) {
        return 0;
    }
    for (k = 0; k < 2; k++) { /* the corners' range */
        c[2 * k] = c[2 * k + 1] = k ? v0->v : v0->u;
        for (i = 1; i < 3; i++) {
            int t = k ? v[i]->v : v[i]->u;
            c[2 * k] = t < c[2 * k] ? t : c[2 * k];
            c[2 * k + 1] = t > c[2 * k + 1] ? t : c[2 * k + 1];
        }
        span[2 * k] = c[2 * k] - 1;
        span[2 * k + 1] = c[2 * k + 1];
    }
    if (!tri_map(v0, v1, v2, m)) {
        return 1; /* no mapping: the corners' range, one texel lower */
    }
    for (k = 0; k < 2; k++) {
        const double *a = &m[3 * k];
        double lo = 1e30, hi = -1e30;
        int ilo, ihi;
        for (i = 0; i < 2; i++) {
            for (j = 0; j < 2; j++) {
                double t = a[0] + a[1] * bx[i] + a[2] * by[j];
                lo = t < lo ? t : lo;
                hi = t > hi ? t : hi;
            }
        }
        lo = lo - 1e-6 > c[2 * k] ? lo - 1e-6 : c[2 * k];
        hi = hi + 1e-6 < c[2 * k + 1] ? hi + 1e-6 : c[2 * k + 1];
        ilo = (int)floor(lo) - (a[1] < 0 ? 1 : 0);
        ihi = (int)floor(hi + 1.0 / 65536);
        ilo = ilo > c[2 * k] - 1 ? ilo : c[2 * k] - 1;
        ihi = ihi < c[2 * k + 1] ? ihi : c[2 * k + 1];
        if (ilo <= ihi) { /* else rounding: the corners' range */
            span[2 * k] = ilo;
            span[2 * k + 1] = ihi;
        }
    }
    return 1;
}

/* The smooth copy of texture t's page, or NULL; need: the texels a primitive drawn from it can sample (page_span),
 * made now where they are not (NULL: all of them; need[0] > need[1]: none). May draw the queue first. */
static const uint16_t *smooth_page(const GpuTex *t, const int *need)
{
    Page *e = NULL;
    int i, j, nu, nv, ru[2][2], rv[2][2];

    for (i = 0; i < MAX_PAGES; i++) {
        Page *p = &pages[i];
        if (p->used && p->tx == t->tx && p->ty == t->ty && p->mode == t->mode && p->cx == t->cx && p->cy == t->cy) {
            e = p;
            break;
        }
    }
    if (e == NULL) {
        /* a free entry, or the one used longest ago; queued primitives may still read it: draw them first */
        flush();
        e = &pages[0];
        for (i = 0; i < MAX_PAGES; i++) {
            if (!pages[i].used) {
                e = &pages[i];
                break;
            }
            if (pages[i].last < e->last) {
                e = &pages[i];
            }
        }
        if (e->px == NULL) {
            e->px = malloc((size_t)256 * scale * 256 * scale * sizeof(uint16_t));
            if (e->px == NULL) {
                return NULL;
            }
        }
        e->used = 1;
        e->tx = t->tx;
        e->ty = t->ty;
        e->mode = t->mode;
        e->cx = t->cx;
        e->cy = t->cy;
        e->dirty = 1;
        e->nart = 0;
    }
    if (!e->dirty && e->pal_check) {
        /* a write to its palette since it was built: rebuilt only if the colours differ (or overlay pieces noted
           before new map images, which a rebuild drops) */
        uint16_t now[256];
        int n = page_palette(e, now);
        e->pal_check = 0;
        if (memcmp(now, e->pal, (size_t)n * sizeof(uint16_t)) != 0 ||
            (e->nart > 0 && e->art_serial != overlay_serial)) {
            e->dirty = 1;
        }
    }
    if (e->dirty) {
        page_reset(e);
    }
    e->last = frame_no;
    last_page = e;
    if (need == NULL || need[0] <= need[1]) {
        nu = block_ranges(need != NULL ? need[0] : 0, need != NULL ? need[1] : 255, ru);
        nv = block_ranges(need != NULL ? need[2] : 0, need != NULL ? need[3] : 255, rv);
        for (i = 0; i < nv; i++) {
            for (j = 0; j < nu; j++) {
                page_blocks(e, ru[j][0], ru[j][1], rv[i][0], rv[i][1]);
            }
        }
    }
    return e->px;
}

static int overlap(int x0, int y0, int w0, int h0, int x1, int y1, int w1, int h1)
{
    return x0 < x1 + w1 && x1 < x0 + w0 && y0 < y1 + h1 && y1 < y0 + h0;
}

/* A VRAM write of the rect x, y, w, h: the copies that read it are rebuilt at their next use. */

static void pages_touched(int x, int y, int w, int h)
{
    int i;

    if (overlap(x, y, w, h, TILE_X, 0, TILE_W, TILE_H)) {
        slots_serial++; /* the tile slots' hashes are taken again */
    }
    if (overlap(x, y, w, h, 384, 0, TILE_X - 384, 256)) {
        overlay_serial++; /* new map images: their cut-out decisions are made again */
    }
    for (i = 0; i < MAX_PAGES; i++) {
        Page *e = &pages[i];
        if (!e->used || e->dirty) {
            continue;
        }
        if (overlap(x, y, w, h, e->tx, e->ty, e->mode ? 128 : 64, 256) ||
            (in_tiles(e) && overlap(x, y, w, h, TILE_X, 0, TILE_W, TILE_H))) {
            e->dirty = 1;
        } else if (overlap(x, y, w, h, e->cx, e->cy, e->mode ? 256 : 16, 1)) {
            e->pal_check = 1; /* its palette: smooth_page compares the colours */
        }
    }
}

/* ---- pixels ---- */

static void hput(const GpuState *st, uint16_t *d, int r, int g, int b, int semi, int abr, int mask)
{
    if (st->check_mask && (*d & 0x8000)) {
        return;
    }
    if (semi) {
        int br = *d & 31;
        int bg = (*d >> 5) & 31;
        int bb = (*d >> 10) & 31;

        switch (abr) {
        case 0:
            r = (br + r) >> 1;
            g = (bg + g) >> 1;
            b = (bb + b) >> 1;
            break;
        case 1:
            r = br + r;
            g = bg + g;
            b = bb + b;
            break;
        case 2:
            r = br - r;
            g = bg - g;
            b = bb - b;
            break;
        default:
            r = br + (r >> 2);
            g = bg + (g >> 2);
            b = bb + (b >> 2);
            break;
        }
        r = r < 0 ? 0 : r > 31 ? 31 : r;
        g = g < 0 ? 0 : g > 31 ? 31 : g;
        b = b < 0 ? 0 : b > 31 ? 31 : b;
    }
    *d = (uint16_t)(r | (g << 5) | (b << 10) | ((mask || st->set_mask) ? 0x8000 : 0));
}

static uint16_t texel(const GpuState *st, const GpuTex *t, int u, int v)
{
    int y;

    u = ((u & ~st->tw_mask_x) | (st->tw_off_x & st->tw_mask_x)) & 0xFF;
    v = ((v & ~st->tw_mask_y) | (st->tw_off_y & st->tw_mask_y)) & 0xFF;
    y = (t->ty + v) & (GPU_VRAM_H - 1);
    switch (t->mode) {
    case 0: {
        uint16_t w = Gpu_Vram[y][(t->tx + (u >> 2)) & (GPU_VRAM_W - 1)];
        return Gpu_Vram[t->cy][(t->cx + ((w >> ((u & 3) * 4)) & 0xF)) & (GPU_VRAM_W - 1)];
    }
    case 1: {
        uint16_t w = Gpu_Vram[y][(t->tx + (u >> 1)) & (GPU_VRAM_W - 1)];
        return Gpu_Vram[t->cy][(t->cx + ((w >> ((u & 1) * 8)) & 0xFF)) & (GPU_VRAM_W - 1)];
    }
    default:
        return Gpu_Vram[y][(t->tx + u) & (GPU_VRAM_W - 1)];
    }
}

static int to5(int c8, int d)
{
    c8 += d;
    c8 = c8 < 0 ? 0 : c8 > 255 ? 255 : c8;
    return c8 >> 3;
}

/* One pixel of a textured primitive whose texel colour is c (see shade() in gpu.c); d = dither offset or 0. */
static void hshade_texel(const GpuState *st, uint16_t *p, uint16_t c, int raw, int r, int g, int b, int semi, int abr,
                         int d)
{
    int tr, tg, tb;

    if (c == 0) {
        return;
    }
    tr = c & 31;
    tg = (c >> 5) & 31;
    tb = (c >> 10) & 31;
    if (!raw) {
        tr = to5((tr * r) >> 4, d);
        tg = to5((tg * g) >> 4, d);
        tb = to5((tb * b) >> 4, d);
    }
    hput(st, p, tr, tg, tb, semi && (c & 0x8000), abr, c & 0x8000);
}

/* One pixel of a primitive (see shade() in gpu.c); d = dither offset or 0. */
static void hshade(const GpuState *st, uint16_t *p, const GpuTex *t, int u, int v, int r, int g, int b, int semi,
                   int abr, int d)
{
    if (t != NULL) {
        hshade_texel(st, p, texel(st, t, u, v), t->raw, r, g, b, semi, abr, d);
    } else {
        hput(st, p, to5(r, d), to5(g, d), to5(b, d), semi, abr, 0);
    }
}

/* ---- triangles ---- */

static int64_t fdiv(int64_t a, int64_t b)
{
    int64_t q = a / b;

    if ((a % b) != 0 && ((a < 0) != (b < 0))) {
        q--;
    }
    return q;
}

static int64_t cdiv(int64_t a, int64_t b)
{
    return -fdiv(-a, b);
}

typedef struct {
    int64_t ax, ay, dx, dy; /* edge from (ax, ay) by (dx, dy), fixed point */
    int thr;                /* 0 on a top / left edge (included on ties), else 1 */
} Edge;

static void make_edge(Edge *e, int64_t ax, int64_t ay, int64_t bx, int64_t by)
{
    e->ax = ax;
    e->ay = ay;
    e->dx = bx - ax;
    e->dy = by - ay;
    e->thr = (e->dy < 0 || (e->dy == 0 && e->dx > 0)) ? 0 : 1;
}

/* Edge function at pixel column 0 of row Y, and its step per column. */
static int64_t edge_row(const Edge *e, int Y)
{
    return e->dx * (((int64_t)Y << SUB) - e->ay) + e->dy * e->ax;
}

static int64_t edge_step(const Edge *e)
{
    return -(e->dy << SUB);
}

/* A precise triangle the 1x rule would drop (1024 columns or 512 rows) is still drawn when all three corners are
 * precise and of a sane size (the DW2 port's battle walls); unused here: no precise vertices. */
static int precise_fits(const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2)
{
    float minx, maxx, miny, maxy;

    if (v0->pz <= 0 || v1->pz <= 0 || v2->pz <= 0) {
        return 0;
    }
    minx = fminf(v0->px, fminf(v1->px, v2->px));
    maxx = fmaxf(v0->px, fmaxf(v1->px, v2->px));
    miny = fminf(v0->py, fminf(v1->py, v2->py));
    maxy = fmaxf(v0->py, fmaxf(v1->py, v2->py));
    return maxx - minx < 16384.0f && maxy - miny < 16384.0f;
}

/* ---- map overlays over the background ----
 *
 * The map overlays (the cut-outs the game draws in front of the characters) mostly show the background picture
 * under them from a copy of their own: other palettes (16 colours for the 4-bit ones), and a texel off where one is
 * drawn a texel short (buildMapOverlayPrim). Such an overlay takes the colours of the tile under each of its
 * pixels (draw_tri), so it does not show as a patch on smooth or upscaled art. Which ones: when queued, its texels
 * are compared with those of the map tiles queued under it this frame, in 8 x 8 blocks of means (noise and a
 * one-texel shift do not count); when nearly all blocks agree it is a cut-out. Overlays that show something else
 * (animations: flames, water) keep their own art. */

#define MAX_BGQ 32
#define CUT_BLOCK 8
#define CUT_MATCH 2.0f  /* block means within this many 5-bit steps in every channel */
#define CUT_SHARE 0.6f /* of the blocks with art (silhouette edges blended into black differ) */

typedef struct {
    int x0, y0, x1, y1; /* VRAM pixels covered, inclusive */
    GpuState st;
    GpuTex t;
    double m[6]; /* u = m0 + m1 x + m2 y, v = m3 + m4 x + m5 y */
} BgQuad;

static BgQuad bgq[MAX_BGQ]; /* the map tiles queued this frame (nbgq of them) */

/* The affine texture mapping of a triangle (0: none). */
static int tri_map(const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, double m[6])
{
    double x1 = v1->x - v0->x, y1 = v1->y - v0->y, x2 = v2->x - v0->x, y2 = v2->y - v0->y;
    double u1 = v1->u - v0->u, u2 = v2->u - v0->u, w1 = v1->v - v0->v, w2 = v2->v - v0->v;
    double d = x1 * y2 - x2 * y1;

    if (d == 0) {
        return 0;
    }
    m[1] = (u1 * y2 - u2 * y1) / d;
    m[2] = (x1 * u2 - x2 * u1) / d;
    m[0] = v0->u - m[1] * v0->x - m[2] * v0->y;
    m[4] = (w1 * y2 - w2 * y1) / d;
    m[5] = (x1 * w2 - x2 * w1) / d;
    m[3] = v0->v - m[4] * v0->x - m[5] * v0->y;
    return 1;
}

/* The pixels a quad's triangle covers (the whole quad's for either half), clipped; 0 when none. */
static int tri_box(const GpuState *st, const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, int b[4])
{
    b[0] = v0->x < v1->x ? v0->x : v1->x;
    b[0] = v2->x < b[0] ? v2->x : b[0];
    b[1] = v0->y < v1->y ? v0->y : v1->y;
    b[1] = v2->y < b[1] ? v2->y : b[1];
    b[2] = (v0->x > v1->x ? v0->x : v1->x);
    b[2] = (v2->x > b[2] ? v2->x : b[2]) - 1;
    b[3] = (v0->y > v1->y ? v0->y : v1->y);
    b[3] = (v2->y > b[3] ? v2->y : b[3]) - 1;
    b[0] = b[0] < st->clip_x0 ? st->clip_x0 : b[0];
    b[1] = b[1] < st->clip_y0 ? st->clip_y0 : b[1];
    b[2] = b[2] > st->clip_x1 ? st->clip_x1 : b[2];
    b[3] = b[3] > st->clip_y1 ? st->clip_y1 : b[3];
    return b[0] <= b[2] && b[1] <= b[3];
}

static void note_tile(const GpuState *st, const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, const GpuTex *t)
{
    BgQuad *q = &bgq[nbgq];
    int b[4];

    if (nbgq == MAX_BGQ || !tri_box(st, v0, v1, v2, b) || !tri_map(v0, v1, v2, q->m)) {
        return;
    }
    if (nbgq > 0 && q[-1].x0 == b[0] && q[-1].y0 == b[1] && q[-1].x1 == b[2] && q[-1].y1 == b[3] &&
        q[-1].t.tx == t->tx && q[-1].t.ty == t->ty) {
        return; /* the quad's other half */
    }
    q->x0 = b[0];
    q->y0 = b[1];
    q->x1 = b[2];
    q->y1 = b[3];
    q->st = *st;
    q->t = *t;
    nbgq++;
}

/* The map's day colours (setupMap's palette 0, CLUT row 481) as setupMap loaded them (one 256-colour row: LoadClut):
 * an evolution's palette fade (fadeoutCLUT1) uploads rows 480-486 together with rows 481-483 left uninitialised (it
 * only fades 480 and 484-486; retail never draws with 481-483), so VRAM's row 481 holds garbage until the next map
 * load. day_ok: a snapshot was taken (else row 481 itself). GpuHd_Refresh keeps it. */
static uint16_t day_clut[256];
static int day_ok;

/* day: the map's time-of-day palette (CLUT row 480) read as its day colours (row 481, setupMap's palette 0) */
static uint16_t map_texel(const GpuState *st, const GpuTex *t, const double m[6], int x, int y, int day)
{
    GpuTex d = *t;
    int u = (int)floor(m[0] + m[1] * x + m[2] * y + 1.0 / 512);
    int v = (int)floor(m[3] + m[4] * x + m[5] * y + 1.0 / 512);

    if (day && d.cy == 480 && day_ok && d.mode < 2) {   /* the index from the texture, the colour from the snapshot */
        int vy = (d.ty + (((v & ~st->tw_mask_y) | (st->tw_off_y & st->tw_mask_y)) & 0xFF)) & (GPU_VRAM_H - 1);
        int uu = ((u & ~st->tw_mask_x) | (st->tw_off_x & st->tw_mask_x)) & 0xFF;
        uint16_t w = Gpu_Vram[vy][(d.tx + (d.mode == 0 ? uu >> 2 : uu >> 1)) & (GPU_VRAM_W - 1)];
        int ix = d.mode == 0 ? (w >> ((uu & 3) * 4)) & 0xF : (w >> ((uu & 1) * 8)) & 0xFF;
        return day_clut[(d.cx + ix) & 0xFF];
    }
    d.cy = day && d.cy == 480 ? 481 : d.cy;
    return texel(st, &d, u, v);
}

/* Decisions per overlay picture (its texture rect and palette), kept across frames: a picture is judged again only
 * when more of it is on screen than when it was last judged, so one that scrolls in and out of view does
 * not change its mind with each frame's visible part (the Underground Pond's tunnel wall matched its background
 * on 54-56% of its blocks and crossed the threshold at some camera positions: the wall came and went). Dropped
 * when the map images in VRAM change. */
#define CUT_MEMO 128

typedef struct {
    int tx, ty, cx, cy, mode, u0, v0, u1, v1;
    unsigned serial, seen;
    int blocks, cut; /* the view it was judged on (blocks), and the answer */
} CutMemo;

static CutMemo cut_memo[CUT_MEMO];

static CutMemo *cut_memo_find(const GpuTex *t, const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, int *fresh)
{
    int u0 = v0->u < v1->u ? v0->u : v1->u, u1 = v0->u > v1->u ? v0->u : v1->u;
    int w0 = v0->v < v1->v ? v0->v : v1->v, w1 = v0->v > v1->v ? v0->v : v1->v;
    CutMemo *e, *old = &cut_memo[0];
    int i;

    u0 = v2->u < u0 ? v2->u : u0;
    u1 = v2->u > u1 ? v2->u : u1;
    w0 = v2->v < w0 ? v2->v : w0;
    w1 = v2->v > w1 ? v2->v : w1;
    for (i = 0; i < CUT_MEMO; i++) {
        e = &cut_memo[i];
        if (e->serial == overlay_serial && e->tx == t->tx && e->ty == t->ty && e->cx == t->cx && e->cy == t->cy &&
            e->mode == t->mode && e->u0 == u0 && e->v0 == w0 && e->u1 == u1 && e->v1 == w1) {
            *fresh = 0;
            return e;
        }
        if (e->serial != overlay_serial || e->seen < old->seen) {
            old = e;
        }
    }
    memset(old, 0, sizeof(*old));
    old->tx = t->tx;
    old->ty = t->ty;
    old->cx = t->cx;
    old->cy = t->cy;
    old->mode = t->mode;
    old->u0 = u0;
    old->v0 = w0;
    old->u1 = u1;
    old->v1 = w1;
    old->serial = overlay_serial;
    old->blocks = -1;
    *fresh = 1;
    return old;
}

static int overlay_cutout(const GpuState *st, const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, const GpuTex *t)
{
    static int last[9]; /* the quad's other half: box, page, palette, frame; and the answer */
    double m[6];
    int b[4], bx, by, blocks = 0, alike = 0, hint = 0, cut, fresh;
    int day = t->cy == 480; /* judged in day colours: night art is too dark to tell apart (File City's dock, water) */
    CutMemo *memo;
    int inner = 0, hist[5] = { 0 }; /* blocks wholly inside the overlay's art; their worst channel's mean
                                       difference in 5-bit steps: <=2, <=4, <=6, <=10, more */

    if (nbgq == 0 || !tri_box(st, v0, v1, v2, b) || !tri_map(v0, v1, v2, m)) {
        return 0;
    }
    if (last[0] == b[0] && last[1] == b[1] && last[2] == b[2] && last[3] == b[3] && last[4] == t->tx &&
        last[5] == t->ty && last[6] == t->cx && last[7] == (int)frame_no) {
        return last[8];
    }
    for (by = b[1]; by <= b[3]; by += CUT_BLOCK) {
        for (bx = b[0]; bx <= b[2]; bx += CUT_BLOCK) {
            float so[3] = { 0, 0, 0 }, sb[3] = { 0, 0, 0 };
            int n = 0, x, y, k;
            for (y = by; y < by + CUT_BLOCK && y <= b[3]; y += 2) {
                for (x = bx; x < bx + CUT_BLOCK && x <= b[2]; x += 2) {
                    const BgQuad *q = &bgq[hint];
                    uint16_t o, g;
                    if (!(x >= q->x0 && x <= q->x1 && y >= q->y0 && y <= q->y1)) {
                        for (q = NULL, k = 0; k < nbgq && q == NULL; k++) {
                            if (x >= bgq[k].x0 && x <= bgq[k].x1 && y >= bgq[k].y0 && y <= bgq[k].y1) {
                                q = &bgq[k];
                                hint = k;
                            }
                        }
                        if (q == NULL) {
                            continue;
                        }
                    }
                    o = map_texel(st, t, m, x, y, day);
                    if (EMPTY(o)) {
                        continue;
                    }
                    g = map_texel(&q->st, &q->t, q->m, x, y, day);
                    for (k = 0; k < 3; k++) {
                        so[k] += (o >> (5 * k)) & 31;
                        sb[k] += (g >> (5 * k)) & 31;
                    }
                    n++;
                }
            }
            if (n < 4) {
                continue; /* mostly empty, or no tile under it: no say */
            }
            blocks++;
            alike += fabsf(so[0] - sb[0]) <= CUT_MATCH * n && fabsf(so[1] - sb[1]) <= CUT_MATCH * n &&
                     fabsf(so[2] - sb[2]) <= CUT_MATCH * n;
            if (n == (CUT_BLOCK / 2) * (CUT_BLOCK / 2)) { /* every sample art over a tile: inside the silhouette */
                float d = 0;
                for (k = 0; k < 3; k++) {
                    float e = fabsf(so[k] - sb[k]) / n;
                    d = e > d ? e : d;
                }
                inner++;
                hist[d <= 2 ? 0 : d <= 4 ? 1 : d <= 6 ? 2 : d <= 10 ? 3 : 4]++;
            }
        }
    }
    /* a cut-out: most blocks alike, and inside its silhouette (where only the same picture fits) at most 1 block in
       50 off by more than 4 steps; measured, every cut-out on 8 screens had none, the tunnel wall 175 of 576 */
    cut = blocks > 0 && alike >= CUT_SHARE * blocks && (hist[2] + hist[3] + hist[4]) * 50 <= inner;
    memo = cut_memo_find(t, v0, v1, v2, &fresh);
    if (fresh || blocks > memo->blocks) { /* judged again on a bigger view only */
        memo->blocks = blocks;
        memo->cut = cut;
    }
    memo->seen = frame_no;
    if (hd_debug > 1 || (hd_debug && frame_no % 60 == 0)) { /* DW1_HD_DEBUG=2: every frame */
        printf("[gpu] map overlay at %d,%d, %dx%d: %d of %d blocks like the tiles; inner %d: %d %d %d %d %d; "
               "%s%s\n", b[0], b[1], b[2] - b[0] + 1, b[3] - b[1] + 1, alike, blocks, inner, hist[0], hist[1], hist[2],
               hist[3], hist[4], memo->cut ? "a cut-out" : "own art", cut != memo->cut ? " (as judged earlier)" : "");
    }
    cut = memo->cut;
    last[0] = b[0];
    last[1] = b[1];
    last[2] = b[2];
    last[3] = b[3];
    last[4] = t->tx;
    last[5] = t->ty;
    last[6] = t->cx;
    last[7] = (int)frame_no;
    last[8] = cut;
    return cut;
}

void GpuHd_Triangle(const GpuState *st, const GpuVtx *v0, const GpuVtx *v1, const GpuVtx *v2, int gouraud,
                    const GpuTex *t, int semi, int abr, int precise)
{
    int minx1, maxx1, miny1, maxy1;
    const uint16_t *page = NULL;
    Surf *s;
    Cmd *c;

    /* the 1x rejections (gpu.c triangle) */
    minx1 = v0->x < v1->x ? v0->x : v1->x;
    minx1 = v2->x < minx1 ? v2->x : minx1;
    maxx1 = v0->x > v1->x ? v0->x : v1->x;
    maxx1 = v2->x > maxx1 ? v2->x : maxx1;
    miny1 = v0->y < v1->y ? v0->y : v1->y;
    miny1 = v2->y < miny1 ? v2->y : miny1;
    maxy1 = v0->y > v1->y ? v0->y : v1->y;
    maxy1 = v2->y > maxy1 ? v2->y : maxy1;
    if ((maxx1 - minx1 >= 1024 || maxy1 - miny1 >= 512) && !(precise && precise_fits(v0, v1, v2))) {
        return;
    }
    if (!precise &&
        (int64_t)(v1->x - v0->x) * (v2->y - v0->y) - (int64_t)(v1->y - v0->y) * (v2->x - v0->x) == 0) {
        return;
    }
    s = target(st);
    if (s == NULL) {
        return;
    }
    if (st->smooth && smooth_maps && t != NULL && t->mode < 2 && st->tw_mask_x == 0 && st->tw_mask_y == 0) {
        if (hd_debug < 0) {
            hd_debug = getenv("DW1_HD_DEBUG") != NULL ? (atoi(getenv("DW1_HD_DEBUG")) > 1 ? 2 : 1) : 0;
        }
        {
            int span[4] = { 1, 0, 1, 0 }; /* none */
            if (precise) {
                page = smooth_page(t, NULL); /* before push: it may draw the queue */
            } else {
                page_span(st, v0, v1, v2, span); /* 0: nothing of it inside the draw area, span stays none */
                page = smooth_page(t, span);
            }
        }
        if (page != NULL && st->smooth == 2) {
            piece_note(last_page, v0, v1, v2);
        }
    }
    c = push(CMD_TRI, s, st);
    c->page = page;
    if (page != NULL && st->smooth == 1) {
        note_tile(st, v0, v1, v2, t);
    } else if (page != NULL && st->smooth == 2 && !(semi && abr == 2)) {
        /* a subtractive overlay (Coelamon's river shadows; the mod's shadows in File City's lake) only darkens the
           picture under it, so it is never a cut-out, though its colours can be the tiles' (night water) */
        c->cutout = overlay_cutout(st, v0, v1, v2, t);
    }
    c->v[0] = *v0;
    c->v[1] = *v1;
    c->v[2] = *v2;
    c->textured = t != NULL;
    if (t != NULL) {
        c->tex = *t;
    }
    c->gouraud = gouraud;
    c->semi = semi;
    c->abr = abr;
    c->precise = precise;
}

static void draw_tri(const Cmd *c, int part, int parts)
{
    const GpuState *st = &c->st;
    const GpuVtx *v0 = &c->v[0], *v1 = &c->v[1], *v2 = &c->v[2];
    const GpuTex *t = c->textured ? &c->tex : NULL;
    int gouraud = c->gouraud, semi = c->semi, abr = c->abr;
    Surf *s = c->s;
    const GpuVtx *v[3];
    int64_t px[3], py[3], area, a1;
    int64_t step[3], nr[3], dn[5], att[5][3];
    Edge e[3];
    int pitch, cx0, cy0, cx1, cy1;
    int miny, maxy, Y, i, k, natt;
    int dith = st->dither && (gouraud || (t != NULL && !t->raw)) && c->page == NULL; /* smooth art: no 1x grid */
    int block = 0;
    int pn = 256 * scale; /* a smooth page's side */
    int umin = 0, umax = 0;
    int persp = 0;
    double pw[3] = { 0 }, puw[3] = { 0 }, pvw[3] = { 0 };

    /* fixed-point positions; the orientation from them */
    v[0] = v0;
    v[1] = v1;
    v[2] = v2;
    for (i = 0; i < 3; i++) {
        if (c->precise) {
            px[i] = (int64_t)floor(((double)v[i]->px - OX(s)) * scale * (1 << SUB) + 0.5);
            py[i] = (int64_t)floor(((double)v[i]->py - s->y) * scale * (1 << SUB) + 0.5);
        } else {
            px[i] = (int64_t)(v[i]->x - OX(s)) * scale << SUB;
            py[i] = (int64_t)(v[i]->y - s->y) * scale << SUB;
        }
    }
    a1 = (px[1] - px[0]) * (py[2] - py[0]) - (py[1] - py[0]) * (px[2] - px[0]);
    if (a1 == 0) {
        return;
    }
    if (a1 < 0) {
        int64_t tx = px[1], ty = py[1];
        v[1] = v2;
        v[2] = v1;
        px[1] = px[2];
        py[1] = py[2];
        px[2] = tx;
        py[2] = ty;
    }
    make_edge(&e[0], px[1], py[1], px[2], py[2]);
    make_edge(&e[1], px[2], py[2], px[0], py[0]);
    make_edge(&e[2], px[0], py[0], px[1], py[1]);
    area = e[2].dx * (py[2] - py[0]) - e[2].dy * (px[2] - px[0]);
    if (area <= 0) {
        return;
    }
    for (i = 0; i < 3; i++) {
        step[i] = edge_step(&e[i]);
    }

    /* attributes: 0 r, 1 g, 2 b, 3 u, 4 v */
    natt = 0;
    for (i = 0; i < 3; i++) {
        att[0][i] = v[i]->r;
        att[1][i] = v[i]->g;
        att[2][i] = v[i]->b;
        att[3][i] = v[i]->u;
        att[4][i] = v[i]->v;
    }
    for (k = 0; k < 5; k++) {
        dn[k] = att[k][0] * step[0] + att[k][1] * step[1] + att[k][2] * step[2];
    }
    if (t != NULL) {
        /* No cross terms (du / dy = dv / dx = 0): a 2D sprite-like mapping. Its texels are read at the 1x pixel's
         * position so pixel art stays exact at any scale. */
        int64_t dudy = att[3][0] * e[0].dx + att[3][1] * e[1].dx + att[3][2] * e[2].dx;
        block = c->page == NULL && !c->precise && dudy == 0 && dn[4] == 0;
        /* perspective-correct mapping from precise depths (1 / z interpolates linearly on screen) */
        persp = c->precise && v[0]->pz > 0 && v[1]->pz > 0 && v[2]->pz > 0;
        for (i = 0; i < 3 && persp; i++) {
            pw[i] = 1.0 / v[i]->pz;
            puw[i] = v[i]->u * pw[i];
            pvw[i] = v[i]->v * pw[i];
        }
        umin = v[0]->u < v[1]->u ? v[0]->u : v[1]->u;
        umin = v[2]->u < umin ? v[2]->u : umin;
        umax = v[0]->u > v[1]->u ? v[0]->u : v[1]->u;
        umax = v[2]->u > umax ? v[2]->u : umax;
    }
    natt = gouraud ? 3 : 0;

    pitch = PITCH(s);
    hd_clip(st, s, &cx0, &cy0, &cx1, &cy1);
    if (cx0 < 0) cx0 = 0;
    if (cy0 < 0) cy0 = 0;
    if (cx1 > pitch - 1) cx1 = pitch - 1;
    if (cy1 > s->h * scale - 1) cy1 = s->h * scale - 1;
    miny = (int)cdiv(py[0] < py[1] ? (py[0] < py[2] ? py[0] : py[2]) : (py[1] < py[2] ? py[1] : py[2]), 1 << SUB);
    maxy = (int)fdiv(py[0] > py[1] ? (py[0] > py[2] ? py[0] : py[2]) : (py[1] > py[2] ? py[1] : py[2]), 1 << SUB);
    if (miny < cy0) miny = cy0;
    if (maxy > cy1) maxy = cy1;

    if (miny > maxy) {
        return;
    }
    for (Y = miny + ((part - miny % parts) % parts + parts) % parts; Y <= maxy; Y += parts) {
        int64_t xl = cx0, xr = cx1;
        int64_t c24[3], d24[3];
        int64_t vrow = 0;
        uint16_t *row = s->px + (size_t)Y * pitch;
        int X, bx, sub, dy;
        int r = v[0]->r, g = v[0]->g, b = v[0]->b, u = 0, vv = 0;
        int64_t u24 = 0, v24 = 0, du24 = 0, dv24 = 0;
        double qw = 0, qu = 0, qv = 0, dqw = 0, dqu = 0, dqv = 0;

        for (i = 0; i < 3; i++) {
            nr[i] = edge_row(&e[i], Y);
            if (step[i] > 0) {
                int64_t lo = cdiv(e[i].thr - nr[i], step[i]);
                if (lo > xl) xl = lo;
            } else if (step[i] < 0) {
                int64_t hi = fdiv(nr[i] - e[i].thr, -step[i]);
                if (hi < xr) xr = hi;
            } else if (nr[i] < e[i].thr) {
                xl = 1;
                xr = 0;
            }
        }
        if (xl > xr) {
            continue;
        }
        /* attribute numerators at xl: sum att * edge; value = numerator / area */
        for (k = 0; k < natt; k++) {
            int64_t n = att[k][0] * (nr[0] + step[0] * xl) + att[k][1] * (nr[1] + step[1] * xl) +
                        att[k][2] * (nr[2] + step[2] * xl);
            c24[k] = (fdiv(n << 16, area) << 8) + 0x80;
            d24[k] = fdiv(dn[k] << 24, area);
        }
        if (persp) {
            double e0 = (double)(nr[0] + step[0] * xl), e1 = (double)(nr[1] + step[1] * xl);
            double e2 = (double)(nr[2] + step[2] * xl), a = (double)area;
            qw = (pw[0] * e0 + pw[1] * e1 + pw[2] * e2) / a;
            qu = (puw[0] * e0 + puw[1] * e1 + puw[2] * e2) / a;
            qv = (pvw[0] * e0 + pvw[1] * e1 + pvw[2] * e2) / a;
            dqw = (pw[0] * step[0] + pw[1] * step[1] + pw[2] * step[2]) / a;
            dqu = (puw[0] * step[0] + puw[1] * step[1] + puw[2] * step[2]) / a;
            dqv = (pvw[0] * step[0] + pvw[1] * step[1] + pvw[2] * step[2]) / a;
        } else if (t != NULL && !block) {
            int64_t nu = att[3][0] * (nr[0] + step[0] * xl) + att[3][1] * (nr[1] + step[1] * xl) +
                         att[3][2] * (nr[2] + step[2] * xl);
            int64_t nv = att[4][0] * (nr[0] + step[0] * xl) + att[4][1] * (nr[1] + step[1] * xl) +
                         att[4][2] * (nr[2] + step[2] * xl);
            /* dw12 2026-11-27: the start carries a bias of 1/4096 texel (was 0x80). At 3x the texel position of an
               HD pixel corner is an exact third; the 16-bit division above and the truncated step below land
               a hair under it, and the smooth page's index (u24 * scale >> 24) then fell one HD pixel short
               on spans that start mid-quad (a sprite's second triangle): its edges stepped row by row (own-art
               overlays, e.g. the Drill Tunnel sign in Ogremon's scene). The bias covers both, so exact
               positions read as exact; it moves nothing by a visible amount. */
            u24 = (fdiv(nu << 16, area) << 8) + 0x1000;
            v24 = (fdiv(nv << 16, area) << 8) + 0x1000;
            du24 = fdiv(dn[3] << 24, area);
            dv24 = fdiv(dn[4] << 24, area);
        } else if (t != NULL) {
            /* v from the row of the 1x pixel (constant along the row) */
            int yb = Y - Y % scale;
            int64_t n = 0;
            for (i = 0; i < 3; i++) {
                n += att[4][i] * edge_row(&e[i], yb);
            }
            vrow = fdiv(n, area);
            vv = (int)vrow;
        }
        dy = (Y / scale) & 3;
        bx = (int)xl / scale;
        sub = (int)xl % scale;
        u = -1;
        for (X = (int)xl; X <= (int)xr; X++) {
            int d = dith ? dither_tbl[dy][bx & 3] : 0;

            if (natt) {
                r = (int)(c24[0] >> 24);
                g = (int)(c24[1] >> 24);
                b = (int)(c24[2] >> 24);
                r = r < 0 ? 0 : r > 255 ? 255 : r;
                g = g < 0 ? 0 : g > 255 ? 255 : g;
                b = b < 0 ? 0 : b > 255 ? 255 : b;
            }
            if (t != NULL) {
                if (block) {
                    if (sub == 0 || u < 0) {
                        int64_t xb = (int64_t)bx * scale;
                        int64_t n = att[3][0] * (nr[0] + step[0] * xb) + att[3][1] * (nr[1] + step[1] * xb) +
                                    att[3][2] * (nr[2] + step[2] * xb);
                        u = (int)fdiv(n, area);
                        u = u < umin ? umin : u > umax ? umax : u;
                    }
                } else if (persp) {
                    double iw = 1.0 / qw;
                    u = (int)floor(qu * iw + 1.0 / 512);
                    vv = (int)floor(qv * iw + 1.0 / 512);
                } else {
                    u = (int)(u24 >> 24);
                    vv = (int)(v24 >> 24);
                }
            }
            if (c->page != NULL) {
                /* the smooth page at the HD pixel's own texture position (wrapping as the 8-bit u, v do; the
                   side is 256 * S, a power of two only for some S) */
                int hu = (int)((u24 * scale) >> 24), hv = (int)((v24 * scale) >> 24);
                if ((unsigned)hu >= (unsigned)pn) {
                    hu = ((hu % pn) + pn) % pn;
                }
                if ((unsigned)hv >= (unsigned)pn) {
                    hv = ((hv % pn) + pn) % pn;
                }
                {
                    /* the 1x texel this pixel stands for, and the smooth colour */
                    uint16_t near = texel(st, t, (int)(u24 >> 24), (int)(v24 >> 24));
                    uint16_t col = c->page[(size_t)hv * pn + hu];
                    size_t at = (size_t)Y * pitch + X;
                    if (st->smooth == 1) {
                        /* a map tile: remembered for the overlays drawn over it */
                        s->bgc[at] = col;
                        s->bgn[at] = near;
                    } else if (c->cutout && !EMPTY(near) && s->bgn[at] != 0) {
                        /* a map overlay showing the same art as the tile under it (the depth cut-outs): the tile's
                           own smooth colour, so the overlay's edge does not show. Overlays with art of their own keep
                           all of it: taking the tile's colour where a texel happens to match mixed two pictures
                           pixel by pixel (speckles on the Underground Pond's tunnel wall) */
                        col = (uint16_t)((s->bgc[at] & 0x7FFF) | (near & 0x8000));
                        if (col == 0) {
                            col = near; /* black without the mask bit would be transparent */
                        }
                    } else if (st->smooth == 2 && !EMPTY(near) && hd_debug) {
                        col = 0x7C1F; /* DW1_HD_DEBUG: an overlay pixel that is not the tile's art (magenta) */
                    }
                    hshade_texel(st, row + X, col, t->raw, r, g, b, semi, abr, d);
                }
            } else {
                hshade(st, row + X, t, u, vv, r, g, b, semi, abr, d);
            }
            for (k = 0; k < natt; k++) {
                c24[k] += d24[k];
            }
            u24 += du24;
            v24 += dv24;
            qw += dqw;
            qu += dqu;
            qv += dqv;
            if (++sub == scale) {
                sub = 0;
                bx++;
            }
        }
    }
}

/* ---- rectangles ---- */

void GpuHd_Rect(const GpuState *st, int x0, int y0, int w, int h, const GpuTex *t, int u0, int v0, int r, int g,
                int b, int semi, int abr)
{
    Surf *s = target(st);
    Cmd *c;

    if (s == NULL || w <= 0 || h <= 0) {
        return;
    }
    c = push(CMD_RECT, s, st);
    c->x0 = x0;
    c->y0 = y0;
    c->w = w;
    c->h = h;
    c->textured = t != NULL;
    if (t != NULL) {
        c->tex = *t;
    }
    c->u0 = u0;
    c->v0 = v0;
    c->r = r;
    c->g = g;
    c->b = b;
    c->semi = semi;
    c->abr = abr;
}

static void draw_rect(const Cmd *c, int part, int parts)
{
    const GpuState *st = &c->st;
    const GpuTex *t = c->textured ? &c->tex : NULL;
    Surf *s = c->s;
    int x0 = c->x0, y0 = c->y0, w = c->w, h = c->h, u0 = c->u0, v0 = c->v0;
    int r = c->r, g = c->g, b = c->b, semi = c->semi, abr = c->abr;
    int pitch, cx0, cy0, cx1, cy1;
    int X, Y, xs, xe, ys, ye;

    pitch = PITCH(s);
    hd_clip(st, s, &cx0, &cy0, &cx1, &cy1);
    if (cx0 < 0) cx0 = 0;
    if (cy0 < 0) cy0 = 0;
    if (cx1 > pitch - 1) cx1 = pitch - 1;
    if (cy1 > s->h * scale - 1) cy1 = s->h * scale - 1;
    xs = (x0 - OX(s)) * scale;
    xe = (x0 + w - OX(s)) * scale - 1;
    ys = (y0 - s->y) * scale;
    ye = (y0 + h - s->y) * scale - 1;
    if (xs < cx0) xs = cx0;
    if (xe > cx1) xe = cx1;
    if (ys < cy0) ys = cy0;
    if (ye > cy1) ye = cy1;
    if (ys > ye) {
        return;
    }
    for (Y = ys + ((part - ys % parts) % parts + parts) % parts; Y <= ye; Y += parts) {
        uint16_t *row = s->px + (size_t)Y * pitch;
        int yy = Y / scale + s->y - y0;
        int tv = st->flip_y ? v0 - yy : v0 + yy;

        for (X = xs; X <= xe; X++) {
            int xx = X / scale + OX(s) - x0;
            hshade(st, row + X, t, st->flip_x ? u0 - xx : u0 + xx, tv, r, g, b, semi, abr, 0);
        }
    }
}

/* ---- lines ---- */

/* A line S pixels thick: along the longer axis every surface column (or row) from the first 1x end pixel's block
 * to the last one's, the other axis interpolated between the block centres. Colour interpolated the same way,
 * dithered by the 1x pixel. */
void GpuHd_Line(const GpuState *st, const GpuVtx *a, const GpuVtx *b, int gouraud, int semi, int abr)
{
    int dx = b->x - a->x, dy = b->y - a->y;
    Surf *s;
    Cmd *c;

    if (dx <= -1024 || dx >= 1024 || dy <= -512 || dy >= 512) {
        return;
    }
    s = target(st);
    if (s == NULL) {
        return;
    }
    c = push(CMD_LINE, s, st);
    c->v[0] = *a;
    c->v[1] = *b;
    c->gouraud = gouraud;
    c->semi = semi;
    c->abr = abr;
}

static void draw_line(const Cmd *c, int part, int parts)
{
    const GpuState *st = &c->st;
    const GpuVtx *a = &c->v[0], *b = &c->v[1];
    int gouraud = c->gouraud, semi = c->semi, abr = c->abr;
    Surf *s = c->s;
    int dx = b->x - a->x, dy = b->y - a->y;
    int adx = dx < 0 ? -dx : dx, ady = dy < 0 ? -dy : dy;
    int xmajor = adx >= ady;
    int dith = st->dither && gouraud;
    int pitch, cx0, cy0, cx1, cy1;
    int64_t ac, bc, aw, bw, len;
    int m, m0, m1, j;

    pitch = PITCH(s);
    hd_clip(st, s, &cx0, &cy0, &cx1, &cy1);
    if (cx0 < 0) cx0 = 0;
    if (cy0 < 0) cy0 = 0;
    if (cx1 > pitch - 1) cx1 = pitch - 1;
    if (cy1 > s->h * scale - 1) cy1 = s->h * scale - 1;
    /* major axis centres ac -> bc, minor axis centres aw -> bw (surface pixels) */
    if (xmajor) {
        ac = (int64_t)(a->x - OX(s)) * scale + scale / 2;
        bc = (int64_t)(b->x - OX(s)) * scale + scale / 2;
        aw = (int64_t)(a->y - s->y) * scale + scale / 2;
        bw = (int64_t)(b->y - s->y) * scale + scale / 2;
    } else {
        ac = (int64_t)(a->y - s->y) * scale + scale / 2;
        bc = (int64_t)(b->y - s->y) * scale + scale / 2;
        aw = (int64_t)(a->x - OX(s)) * scale + scale / 2;
        bw = (int64_t)(b->x - OX(s)) * scale + scale / 2;
    }
    len = bc - ac;
    m0 = (int)((ac < bc ? ac : bc) - scale / 2);
    m1 = (int)((ac < bc ? bc : ac) - scale / 2 + scale - 1);
    for (m = m0; m <= m1; m++) {
        int64_t tn = len == 0 ? 0 : (m - ac);
        int64_t w;
        int r = a->r, g = a->g, bl = a->b;

        if (len != 0) {
            int64_t l = len < 0 ? -len : len;
            if (len < 0) tn = -tn;
            tn = tn < 0 ? 0 : tn > l ? l : tn;
            w = aw + fdiv((bw - aw) * tn * 2 + l, 2 * l);
            if (gouraud) {
                r = a->r + (int)((int64_t)(b->r - a->r) * tn / l);
                g = a->g + (int)((int64_t)(b->g - a->g) * tn / l);
                bl = a->b + (int)((int64_t)(b->b - a->b) * tn / l);
            }
        } else {
            w = aw;
        }
        for (j = 0; j < scale; j++) {
            int X, Y, d;
            int64_t q = w - scale / 2 + j;

            if (xmajor) {
                X = m;
                Y = (int)q;
            } else {
                X = (int)q;
                Y = m;
            }
            if (X < cx0 || X > cx1 || Y < cy0 || Y > cy1 || Y % parts != part) {
                continue;
            }
            d = dith ? dither_tbl[(Y / scale) & 3][(X / scale) & 3] : 0;
            hput(st, s->px + (size_t)Y * pitch + X, to5(r, d), to5(g, d), to5(bl, d), semi, abr, 0);
        }
    }
}

/* ---- transfers ---- */

/* Intersection of a VRAM rect with surface s (no wrap: the game's transfers stay inside VRAM). */
static int clip_rect(const Surf *s, int *x, int *y, int *w, int *h)
{
    int x0 = *x > s->x ? *x : s->x;
    int y0 = *y > s->y ? *y : s->y;
    int x1 = *x + *w < s->x + s->w ? *x + *w : s->x + s->w;
    int y1 = *y + *h < s->y + s->h ? *y + *h : s->y + s->h;

    if (x1 <= x0 || y1 <= y0) {
        return 0;
    }
    *x = x0;
    *y = y0;
    *w = x1 - x0;
    *h = y1 - y0;
    return 1;
}

void GpuHd_Fill(int x, int y, int w, int h, uint16_t c)
{
    int i;

    flush();
    pages_touched(x, y, w, h);
    for (i = 0; i < nsurf; i++) {
        Surf *s = &surf[i];
        int fx = x, fy = y, fw = w, fh = h, j, k, k0, k1;
        int pitch = PITCH(s);

        if (s->px == NULL || !clip_rect(s, &fx, &fy, &fw, &fh)) {
            continue;
        }
        k0 = (fx - OX(s)) * scale;
        k1 = (fx + fw - OX(s)) * scale;
        for (j = (fy - s->y) * scale; j < (fy + fh - s->y) * scale; j++) {
            uint16_t *row = s->px + (size_t)j * pitch;
            for (k = k0; k < k1; k++) {
                row[k] = c;
            }
            memset(s->bgn + (size_t)j * pitch + k0, 0, (size_t)(k1 - k0) * sizeof(uint16_t)); /* no tile there */
        }
        serial += shows(s);
    }
}

void GpuHd_Refresh(int x, int y, int w, int h)
{
    int i;

    flush();
    pages_touched(x, y, w, h);
    if (y == 481 && h == 1 && x == 0 && w >= 256) {   /* setupMap's palette 0 (LoadClut): the day colours (map_texel) */
        memcpy(day_clut, Gpu_Vram[481], sizeof(day_clut));
        day_ok = 1;
    }
    for (i = 0; i < nsurf; i++) {
        Surf *s = &surf[i];
        int fx = x, fy = y, fw = w, fh = h;

        if (s->px == NULL || !clip_rect(s, &fx, &fy, &fw, &fh)) {
            continue;
        }
        copy_from_vram(s, fx, fy, fw, fh);
        {
            int j, k0 = (fx - OX(s)) * scale, n = fw * scale;
            for (j = (fy - s->y) * scale; j < (fy + fh - s->y) * scale; j++) {
                memset(s->bgn + (size_t)j * PITCH(s) + k0, 0, (size_t)n * sizeof(uint16_t)); /* no tile there */
            }
        }
        serial += shows(s);
    }
}

/* ---- display ---- */

/* The displayed rect of a surface to 32-bit pixels, rows split between the drawing threads. */
typedef struct {
    const uint16_t *px; /* the rect's first pixel */
    int pitch, w, h;    /* surface pixels */
    uint32_t *out;
} ShowJob;

static void job_show(int part, int parts, void *arg)
{
    const ShowJob *j = arg;
    int X, Y;

    for (Y = part; Y < j->h; Y += parts) {
        const uint16_t *row = j->px + (size_t)Y * j->pitch;
        uint32_t *o = j->out + (size_t)Y * j->w;
        for (X = 0; X < j->w; X++) {
            uint16_t c = row[X];
            uint32_t r = c & 31, g = (c >> 5) & 31, b = (c >> 10) & 31;
            o[X] = (((r << 3) | (r >> 2)) << 16) | (((g << 3) | (g >> 2)) << 8) | ((b << 3) | (b >> 2));
        }
    }
}

int GpuHd_ReadDisplay(int x, int y, int w, int h, uint32_t *out, int *ow, int *oh)
{
    int i;

    if (!GpuHd_On()) {
        return 0;
    }
    flush();
    for (i = 0; i < nsurf; i++) {
        Surf *s = &surf[i];
        ShowJob j;

        if (!contains(s, x, y, w, h) || !ensure(s)) {
            continue;
        }
        *ow = w * scale;
        *oh = h * scale;
        if (out == NULL) {
            return 1;
        }
        j.pitch = PITCH(s);
        j.px = s->px + (size_t)(y - s->y) * scale * j.pitch + (size_t)(x - OX(s)) * scale;
        j.w = w * scale;
        j.h = h * scale;
        j.out = out;
        parallel(job_show, &j);
        return 1;
    }
    return 0;
}

uint16_t *GpuHd_Pixels(int x, int y, int w, int h, int *pitch)
{
    int i;

    if (!GpuHd_On()) {
        return NULL;
    }
    flush();
    for (i = 0; i < nsurf; i++) {
        Surf *s = &surf[i];
        if (!contains(s, x, y, w, h) || !ensure(s)) {
            continue;
        }
        *pitch = PITCH(s);
        serial += shows(s); /* the caller writes */
        return s->px + (size_t)(y - s->y) * scale * PITCH(s) + (size_t)(x - OX(s)) * scale;
    }
    return NULL;
}

unsigned GpuHd_Serial(void)
{
    return serial;
}
