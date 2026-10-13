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
}

/* Draws the queue into the surfaces. */
static void flush(void)
{
    if (queued == 0) {
        return;
    }
    run_parts();
    queued = 0;
    serial++;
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
    surf[nsurf].x = x;
    surf[nsurf].y = y;
    surf[nsurf].w = w;
    surf[nsurf].h = h;
    surf[nsurf].m = 0;
    surf[nsurf].px = NULL;
    nsurf++;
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
 * across slot borders with wrap-around and tiles join without seams. */

#define MAX_PAGES 16
#define MAX_MARKS 1024
#define TILE_X 768 /* the tile slots in VRAM (x in 16-bit words) */
#define TILE_W 256
#define TILE_H 384
#define BORDER 2                     /* texels of context around a page */
#define SRC_W (256 + 2 * BORDER)

typedef struct {
    int used;
    int tx, ty, mode, cx, cy; /* texture page in VRAM, 0 4-bit / 1 8-bit, palette */
    int dirty;
    unsigned last;            /* frame of the last use (eviction) */
    uint16_t *px;             /* 256*S x 256*S PS1 colours, 0 transparent */
} Page;

static Page pages[MAX_PAGES];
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

void GpuHd_ClearMapPrims(void)
{
    nmarks = 0;
    frame_no++;
}

static void release_pages(void)
{
    int i;

    for (i = 0; i < MAX_PAGES; i++) {
        free(pages[i].px);
        pages[i].px = NULL;
        pages[i].used = 0;
    }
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
    uint16_t src[SRC_W * SRC_W]; /* the page and its context, PS1 colours */
    float *tmp;                  /* separable path: SRC_W rows x 256*S x 3 */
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

    for (y = part; y < SRC_W; y += parts) {
        const uint16_t *row = &b->src[y * SRC_W];
        float *o = &b->tmp[(size_t)y * n * 3];
        for (x = 0; x < n; x++) {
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

    for (y = part; y < n; y += parts) {
        int k = y % scale, i = BORDER + y / scale + cr_off[k];
        uint16_t *o = &b->e->px[(size_t)y * n];
        const uint16_t *near = &b->src[(BORDER + y / scale) * SRC_W + BORDER];
        for (x = 0; x < n; x++) {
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

    for (y = part; y < n; y += parts) {
        int ky = y % scale, iy = BORDER + y / scale + cr_off[ky];
        uint16_t *o = &b->e->px[(size_t)y * n];
        for (x = 0; x < n; x++) {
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

static void build_page(Page *e)
{
    static Build b;
    static float *tmp;
    static size_t tmp_cap;
    int x, y, opaque = 1;
    size_t need = (size_t)SRC_W * 256 * scale * 3;

    cr_setup();
    b.e = e;
    for (y = 0; y < SRC_W; y++) {
        for (x = 0; x < SRC_W; x++) {
            uint16_t c = page_texel(e, x - BORDER, y - BORDER);
            b.src[y * SRC_W + x] = c;
            opaque &= !EMPTY(c);
        }
    }
    if (opaque) {
        if (need > tmp_cap) {
            free(tmp);
            tmp = malloc(need * sizeof(float));
            tmp_cap = tmp != NULL ? need : 0;
        }
        if (tmp != NULL) {
            b.tmp = tmp;
            parallel(job_rows, &b);
            parallel(job_cols, &b);
            e->dirty = 0;
            return;
        }
    }
    parallel(job_alpha, &b);
    e->dirty = 0;
}

/* The smooth copy of texture t's page (built or rebuilt now), or NULL. May draw the queue first. */
static const uint16_t *smooth_page(const GpuTex *t)
{
    Page *e = NULL;
    int i;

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
    }
    if (e->dirty) {
        build_page(e);
    }
    e->last = frame_no;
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

    for (i = 0; i < MAX_PAGES; i++) {
        Page *e = &pages[i];
        if (!e->used || e->dirty) {
            continue;
        }
        if (overlap(x, y, w, h, e->tx, e->ty, e->mode ? 128 : 64, 256) ||
            overlap(x, y, w, h, e->cx, e->cy, e->mode ? 256 : 16, 1) ||
            (in_tiles(e) && overlap(x, y, w, h, TILE_X, 0, TILE_W, TILE_H))) {
            e->dirty = 1;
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
            hd_debug = getenv("DW1_HD_DEBUG") != NULL;
        }
        page = smooth_page(t); /* before push: it may draw the queue */
    }
    c = push(CMD_TRI, s, st);
    c->page = page;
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
            u24 = (fdiv(nu << 16, area) << 8) + 0x80;
            v24 = (fdiv(nv << 16, area) << 8) + 0x80;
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
                    } else if (near != 0 && s->bgn[at] == near) {
                        /* a map overlay showing the same art as the tile under it (the depth cut-outs): the tile's
                           own smooth colour, so the overlay's edge does not show */
                        col = (uint16_t)((s->bgc[at] & 0x7FFF) | (near & 0x8000));
                        if (col == 0) {
                            col = near; /* black without the mask bit would be transparent */
                        }
                    } else if (st->smooth == 2 && near != 0 && hd_debug) {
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
        serial++;
    }
}

void GpuHd_Refresh(int x, int y, int w, int h)
{
    int i;

    flush();
    pages_touched(x, y, w, h);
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
        serial++;
    }
}

/* ---- display ---- */

int GpuHd_ReadDisplay(int x, int y, int w, int h, uint32_t *out, int *ow, int *oh)
{
    int i, X, Y;

    if (!GpuHd_On()) {
        return 0;
    }
    flush();
    for (i = 0; i < nsurf; i++) {
        Surf *s = &surf[i];
        int pitch, x0;

        if (!contains(s, x, y, w, h) || !ensure(s)) {
            continue;
        }
        pitch = PITCH(s);
        x0 = (x - OX(s)) * scale;
        *ow = w * scale;
        *oh = h * scale;
        if (out == NULL) {
            return 1;
        }
        for (Y = 0; Y < h * scale; Y++) {
            const uint16_t *row = s->px + (size_t)((y - s->y) * scale + Y) * pitch + x0;
            uint32_t *o = out + (size_t)Y * w * scale;
            for (X = 0; X < w * scale; X++) {
                uint16_t c = row[X];
                uint32_t r = c & 31, g = (c >> 5) & 31, b = (c >> 10) & 31;
                o[X] = (((r << 3) | (r >> 2)) << 16) | (((g << 3) | (g >> 2)) << 8) | ((b << 3) | (b >> 2));
            }
        }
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
        serial++; /* the caller writes */
        return s->px + (size_t)(y - s->y) * scale * PITCH(s) + (size_t)(x - OX(s)) * scale;
    }
    return NULL;
}

unsigned GpuHd_Serial(void)
{
    return serial;
}
