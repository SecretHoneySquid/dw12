/* Psy-Q libgs (Run-time Library 4.1, as linked into DW1) in C. Each function follows DW1's retail
 * code (asm/us/main/psyq/libgs.s, and the GsTMD* primitive handlers in libgte.s): the same matrix
 * order, the same packets, the same ordering-table links (24-bit, dw1_native.h's 16 MB window),
 * the subdividing handlers (GsTMDdiv*, RCpoly*A) included. */
#include <stdio.h>
#include <string.h>

#include <libgte.h>
#include <libgpu.h>
#include <libgs.h>

#include "dw1_native.h"
#include "gpu_hd.h"
#include "gte.h"
#include "host.h"

/* ---- globals (names as libgs.h declares them) ---- */

RECT CLIP2;
short PSDBASEX[2], PSDBASEY[2];
short PSDIDX;
u_long PSDCNT;
_GsPOSITION POSITION;
DRAWENV GsDRAWENV;
DISPENV GsDISPENV;
MATRIX GsLSMATRIX;
MATRIX GsWSMATRIX;
MATRIX GsWSMATRIX_ORG;
long HWD0, VWD0;
MATRIX GsLIGHTWSMATRIX;
MATRIX GsIDMATRIX;
MATRIX GsIDMATRIX2;
PACKET *GsOUT_PACKET_P;
long GsADIVZ;
short GsADIVW, GsADIVH;
int GsLIGHT_MODE;
u_long GsMATE_C, GsLMODE, GsLIGNR, GsLIOFF, GsZOVER, GsBACKC, GsNDIV;
u_long GsTRATE, GsTON, GsDISPON;
_GsFCALL GsFCALL4;

static short PSDOFSX[2], PSDOFSY[2];
static short PSDGPU;
static short GsORGOFSX, GsORGOFSY;
static long GsCLIP3near, GsCLIP3far;
static MATRIX _LC;
/* the background clear fill (GP0 02) of each buffer, linked by GsSortClear */
static struct {
    u_long tag;
    u_char r0, g0, b0, code;
    short x0, y0, w, h;
} Clear[2];
static GsCOORDINATE2 *DSTACK[100];

/* ---- small helpers ---- */

static u_long link24(const void *p) { return (u_long)(uintptr_t)p & 0xFFFFFF; }

/* Retail _make_packet: link pk (len words after the tag) at ot->org[pri - offset]; returns the next packet. */
static PACKET *make_packet(PACKET *pk, GsOT *ot, u_short pri, int len)
{
    long idx = (long)pri - (long)ot->offset;
    u_long *slot, *tag = (u_long *)pk;
    if (idx < 0) {
        printf("[libgs] packet priority %u below the OT offset %lu\n", pri, ot->offset);
    }
    slot = (u_long *)&ot->org[idx];
    *tag = (*slot & 0xFFFFFF) | ((u_long)len << 24);
    *slot = link24(pk);
    return pk + len * 4 + 4;
}

/* ---- frame buffers ---- */

static void gpu_init(int x, int y, int intmode, int dith, int vrammode)
{
    ResetGraph(((intmode >> 4) & 3) == 3 ? 3 : 0);
    GsDRAWENV.ofs[0] = GsDRAWENV.ofs[1] = 0;
    GsDRAWENV.tw.x = GsDRAWENV.tw.y = GsDRAWENV.tw.w = GsDRAWENV.tw.h = 0;
    GsDRAWENV.tpage = 0;
    GsDRAWENV.dtd = (u_char)dith;
    GsDRAWENV.dfe = 0;
    GsDRAWENV.isbg = 0;
    PutDrawEnv(&GsDRAWENV);
    GsDISPENV.disp.x = 0;
    GsDISPENV.disp.y = 0;
    GsDISPENV.disp.w = (short)x;
    GsDISPENV.disp.h = (short)y;
    GsDISPENV.screen.x = GsDISPENV.screen.y = GsDISPENV.screen.w = GsDISPENV.screen.h = 0;
    /* NTSC: GetVideoMode() == 0, so no PAL screen offset */
    GsDISPENV.isinter = (u_char)(intmode & 1);
    PSDGPU = (short)(intmode & 4);
    GsDISPENV.isrgb24 = (u_char)vrammode;
    PutDispEnv(&GsDISPENV);
}

static void valiable_init(int x, int y)
{
    long aspect;
    HWD0 = (u_short)x;
    VWD0 = (u_short)y;
    aspect = (VWD0 << 14) / HWD0;
    memset(&GsIDMATRIX, 0, sizeof(GsIDMATRIX));
    GsIDMATRIX.m[0][0] = GsIDMATRIX.m[1][1] = GsIDMATRIX.m[2][2] = 0x1000;
    GsIDMATRIX2 = GsIDMATRIX;
    GsIDMATRIX2.m[1][1] = (short)(aspect / 3);
    GsLIGHTWSMATRIX = GsIDMATRIX;
    GsLIGHTWSMATRIX.m[0][0] = GsLIGHTWSMATRIX.m[1][1] = GsLIGHTWSMATRIX.m[2][2] = 0;
    _LC = GsLIGHTWSMATRIX;
    PSDBASEX[0] = PSDBASEX[1] = 0;
    PSDBASEY[0] = PSDBASEY[1] = 0;
    POSITION.offx = POSITION.offy = 0;
    CLIP2.x = CLIP2.y = 0;
    Clear[0].tag = 3u << 24;
    Clear[0].code = 2;
    Clear[1].tag = 3u << 24;
    Clear[1].code = 2;
    PSDCNT = 1;
    CLIP2.w = (short)HWD0;
    CLIP2.h = (short)VWD0;
}

static void gte_init(void)
{
    InitGeom();
    SetFarColor(0, 0, 0);
    SetGeomOffset(0, 0);
    GsORGOFSX = GsORGOFSY = 0;
}

void GsSetDrawBuffClip(void)
{
    GsDRAWENV.clip.w = CLIP2.w;
    GsDRAWENV.clip.h = CLIP2.h;
    GsDRAWENV.clip.x = (short)(CLIP2.x + PSDOFSX[PSDIDX]);
    GsDRAWENV.clip.y = (short)(CLIP2.y + PSDOFSY[PSDIDX]);
    PutDrawEnv(&GsDRAWENV);
}

void GsSetDrawBuffOffset(void)
{
    if (PSDGPU) {
        GsORGOFSX = GsORGOFSY = 0;
        GsDRAWENV.ofs[0] = (short)(POSITION.offx + PSDOFSX[PSDIDX]);
        GsDRAWENV.ofs[1] = (short)(POSITION.offy + PSDOFSY[PSDIDX]);
        PutDrawEnv(&GsDRAWENV);
    } else {
        /* retail: the GTE-offset mode takes the other buffer's offset */
        int x = POSITION.offx + PSDOFSX[PSDIDX ? 0 : 1];
        int y = POSITION.offy + PSDOFSY[PSDIDX ? 0 : 1];
        SetGeomOffset(x, y);
        GsORGOFSX = (short)x;
        GsORGOFSY = (short)y;
    }
}

void GsInitGraph(unsigned short x, unsigned short y, unsigned short intmode, unsigned short dith,
                 unsigned short vrammode)
{
    gpu_init(x, y, intmode, dith, vrammode);
    gte_init();
    PSDIDX = 0;
    valiable_init(x, y);
    GsSetDrawBuffClip();
    GsSetDrawBuffOffset();
}

void GsDefDispBuff(unsigned short x0, unsigned short y0, unsigned short x1, unsigned short y1)
{
    PSDOFSX[0] = (short)x0;
    PSDOFSX[1] = (short)x1;
    PSDOFSY[0] = (short)y0;
    PSDOFSY[1] = (short)y1;
    if (PSDGPU) {
        PSDBASEX[0] = PSDBASEX[1] = 0;
        PSDBASEY[0] = PSDBASEY[1] = 0;
    } else {
        PSDBASEX[0] = (short)x0;
        PSDBASEX[1] = (short)x1;
        PSDBASEY[0] = (short)y0;
        PSDBASEY[1] = (short)y1;
    }
    GsSetDrawBuffClip();
    GsSetDrawBuffOffset();
}

int GsGetActiveBuff(void)
{
    return PSDIDX;
}

void GsSwapDispBuff(void)
{
    GsDISPENV.disp.x = PSDOFSX[PSDIDX];
    GsDISPENV.disp.y = PSDOFSY[PSDIDX];
    PutDispEnv(&GsDISPENV);
    SetDispMask(1);
    PSDCNT++;
    if (PSDCNT == 0) {
        PSDCNT = 1;
    }
    PSDIDX = (short)(PSDIDX == 0);
    GsSetDrawBuffClip();
    GsSetDrawBuffOffset();
    Host_PresentChanged();
}

void GsSetOrign(long x, long y)
{
    POSITION.offx = (short)x;
    POSITION.offy = (short)y;
}

void GsInit3D(void)
{
    POSITION.offx = (short)(HWD0 / 2);
    POSITION.offy = (short)(VWD0 / 2);
    GsSetDrawBuffOffset();
    GsCLIP3near = 10;
    GsLIGHT_MODE = 0;
    GsCLIP3far = 0x3FFF;
}

void GsSetNearClip(long nearz)
{
    GsCLIP3near = nearz;
}

void GsSetProjection(long h)
{
    SetGeomScreen(h);
}

/* ---- ordering tables ---- */

void GsClearOt(unsigned short offset, unsigned short point, GsOT *otp)
{
    otp->offset = offset;
    otp->point = point;
    otp->tag = (GsOT_TAG *)((u_long *)otp->org + (1 << otp->length) - 1);
    ClearOTagR((u_long *)otp->org, 1 << otp->length);
}

static void report_work_base_use(void);

void GsDrawOt(GsOT *ot)
{
    report_work_base_use();
    DrawOTag((u_long *)ot->tag);
    Native_WipeApply(); /* the mod's screen-change wipe: the old screen over part of this frame (wipe.c) */
    Native_BannerApply(); /* its area-name banner's text (banner.c) */
    GpuHd_ClearMapPrims(); /* the background marks were for this frame's packets (gpu_hd.c) */
}

/* Link the whole of ot_src (from its tag down to org[0]'s chain) into ot_dest at ot_src->point. */
GsOT *GsSortOt(GsOT *ot_src, GsOT *ot_dest)
{
    u_long *last = (u_long *)ot_src->org;
    u_long *slot;
    if ((*last & 0xFFFFFF) != 0xFFFFFF) {
        u_long *p = last;
        u_long *prev = last;
        for (;;) {
            u_long *next = PS1_LINK_PTR(*p);
            prev = p;
            p = next;
            if ((*p & 0xFFFFFF) == 0xFFFFFF) {
                last = p;
                break;
            }
        }
        (void)prev;
    }
    slot = (u_long *)&ot_dest->org[ot_src->point - ot_dest->offset];
    *last = (*last & 0xFF000000) | (*slot & 0xFFFFFF);
    *slot = (*slot & 0xFF000000) | link24(ot_src->tag);
    return ot_dest;
}

/* The game's two packet areas (GS_WORK_BASES, 0x14000 B each at their PS1 address among main's variables) are
 * swapped for larger native ones, so partner models with more triangles than the PS1 had room for (the mod's new
 * species, up to the full PlayStation models they come from) never write packets past them. Native globals: inside
 * the 16 MB window the 24-bit links need. A frame that passes the PS1's 0x14000 is reported once (GsDrawOt). */
#define NATIVE_WORK_BASE_SIZE 0x60000
extern PACKET GS_WORK_BASES[2][0x14000];
static PACKET native_work_bases[2][NATIVE_WORK_BASE_SIZE] __attribute__((aligned(16)));
static PACKET *work_base_start;

void GsSetWorkBase(PACKET *outpacketp)
{
    if (outpacketp == GS_WORK_BASES[0] || outpacketp == GS_WORK_BASES[1])
        outpacketp = native_work_bases[outpacketp == GS_WORK_BASES[1]];
    if (outpacketp == native_work_bases[0] || outpacketp == native_work_bases[1])
        work_base_start = outpacketp;
    GsOUT_PACKET_P = outpacketp;
}

static void report_work_base_use(void)
{
    static long most;
    long used;
    if (!work_base_start || GsOUT_PACKET_P < work_base_start ||
        GsOUT_PACKET_P > work_base_start + NATIVE_WORK_BASE_SIZE + 0x1000)
        return;
    used = (long)(GsOUT_PACKET_P - work_base_start);
    if (used > most) {
        if (used > 0x14000 && most <= 0x14000)
            printf("[libgs] a frame used %ld B of packets, more than the PS1's 0x14000\n", used);
        if (used > NATIVE_WORK_BASE_SIZE)
            printf("[libgs] packets overflowed the native work base: %ld B\n", used);
        most = used;
    }
}

PACKET *GsGetWorkBase(void)
{
    return GsOUT_PACKET_P;
}

void GsSortClear(unsigned char r, unsigned char g, unsigned char b, GsOT *ot)
{
    int i = PSDIDX;
    Clear[i].r0 = r;
    Clear[i].g0 = g;
    Clear[i].b0 = b;
    Clear[i].x0 = PSDOFSX[i];
    Clear[i].h = (short)VWD0;
    Clear[i].y0 = PSDOFSY[i];
    Clear[i].w = (short)(GsDISPENV.isrgb24 ? HWD0 * 3 / 2 : HWD0);
    AddPrim((u_long *)ot->tag, &Clear[i]);
}

/* ---- 2D primitives ---- */

static u_long draw_mode_word(u_long attr)
{
    return 0xE1000200 | ((attr >> 17) & 0x180) | ((attr >> 23) & 0x60);
}

void GsSortBoxFill(GsBOXF *bp, GsOT *ot, unsigned short pri)
{
    u_long *pk = (u_long *)GsOUT_PACKET_P;
    u_long attr = bp->attribute;
    if ((long)attr < 0) {
        return;
    }
    pk[1] = draw_mode_word(attr);
    ((u_char *)pk)[8] = bp->r;
    ((u_char *)pk)[9] = bp->g;
    ((u_char *)pk)[10] = bp->b;
    ((u_char *)pk)[11] = (u_char)(((attr >> 29) & 2) | 0x60);
    ((u_short *)pk)[6] = (u_short)(bp->x + GsORGOFSX);
    ((u_short *)pk)[7] = (u_short)(bp->y + GsORGOFSY);
    ((u_short *)pk)[8] = bp->w;
    ((u_short *)pk)[9] = bp->h;
    GsOUT_PACKET_P = make_packet(GsOUT_PACKET_P, ot, pri, 4);
}

/* A GPU primitive in Psy-Q layout (POLY_F3 .. POLY_GT4) copied to the packet area with the
 * origin offset added to its vertices. */
void GsSortPoly(void *pp, GsOT *ot, unsigned short pri)
{
    u_long *src = pp;
    u_long *dst = (u_long *)GsOUT_PACKET_P;
    int code = ((u_char *)pp)[7];
    int tex = (code & 4) != 0, gour = (code & 0x10) != 0, quad = (code & 8) != 0;
    int nv = quad ? 4 : 3;
    int i, k = 1, len;
    dst[k] = src[k];
    k++;
    for (i = 0; i < nv; i++) {
        if (i > 0 && gour) {
            dst[k] = src[k];
            k++;
        }
        ((u_short *)&dst[k])[0] = (u_short)(((u_short *)&src[k])[0] + GsORGOFSX);
        ((u_short *)&dst[k])[1] = (u_short)(((u_short *)&src[k])[1] + GsORGOFSY);
        k++;
        if (tex) {
            dst[k] = src[k];
            k++;
        }
    }
    len = k - 1;
    GsOUT_PACKET_P = make_packet(GsOUT_PACKET_P, ot, pri, len);
}

static u_long sprite_code(u_long attr, int code, const GsSPRITE *sp)
{
    return ((attr >> 5) & 0x2000000) | ((attr << 18) & 0x1000000) | ((u_long)code << 24) |
           ((u_long)sp->b << 16) | ((u_long)sp->g << 8) | sp->r;
}

static u_long sprite_clut_uv(const GsSPRITE *sp, int u, int v)
{
    return (u_long)(u & 0xFF) | ((u_long)(v & 0xFF) << 8) | ((u_long)sp->cy << 22) |
           (((u_long)sp->cx << 12) & 0x3F0000);
}

void GsSortSprite(GsSPRITE *sp, GsOT *ot, unsigned short pri)
{
    u_long attr = sp->attribute;
    u_long *pk = (u_long *)GsOUT_PACKET_P;
    u_long scale;
    int fast, len;
    if ((long)attr < 0 || sp->w == 0 || sp->h == 0) {
        return;
    }
    memcpy(&scale, &sp->scalex, 4);
    fast = (attr >> 27) & 1;
    if (scale == 0x10001000 && sp->rotate == 0 && (attr & 0xC00000) == 0) {
        fast = 1;
    }
    if (fast) {
        int x = sp->x + GsORGOFSX - sp->mx;
        int y = sp->y + GsORGOFSY - sp->my;
        pk[1] = draw_mode_word(attr) | (sp->tpage & 0x1F);
        pk[2] = sprite_code(attr, 0x64, sp);
        pk[3] = ((u_long)x & 0xFFFF) | ((u_long)y << 16);
        pk[4] = sprite_clut_uv(sp, sp->u, sp->v);
        pk[5] = (u_long)sp->w | ((u_long)sp->h << 16);
        len = 5;
    } else {
        MATRIX m;
        VECTOR v;
        SVECTOR p0, p1, p2, p3;
        long sxy0, sxy1, sxy2, sxy3, depth, flag;
        int u0, u1, v0, v1;
        if (sp->rotate == 0) {
            m = GsIDMATRIX;
        } else {
            SVECTOR r = { 0, 0, (short)(sp->rotate / 360), 0 };
            RotMatrix(&r, &m);
        }
        if (scale != 0x10001000) {
            v.vx = sp->scalex;
            v.vy = sp->scaley;
            v.vz = 0;
            ScaleMatrix(&m, &v);
        }
        v.vx = sp->x;
        v.vy = sp->y;
        v.vz = ReadGeomScreen();
        TransMatrix(&m, &v);
        SetRotMatrix(&m);
        SetTransMatrix(&m);
        p0.vx = (short)-sp->mx;
        p0.vy = (short)-sp->my;
        p0.vz = 0;
        p1.vx = (short)(sp->w - sp->mx);
        p1.vy = (short)-sp->my;
        p1.vz = 0;
        p2.vx = (short)-sp->mx;
        p2.vy = (short)(sp->h - sp->my);
        p2.vz = 0;
        p3.vx = (short)(sp->w - sp->mx);
        p3.vy = (short)(sp->h - sp->my);
        p3.vz = 0;
        RotTransPers4(&p0, &p1, &p2, &p3, &sxy0, &sxy1, &sxy2, &sxy3, &depth, &flag);
        if (attr & 0x800000) {
            u0 = sp->u + sp->w - 1;
            u1 = sp->u;
        } else {
            u0 = sp->u;
            u1 = sp->u + sp->w - 1;
        }
        if (attr & 0x400000) {
            v0 = sp->v + sp->h - 1;
            v1 = sp->v;
        } else {
            v0 = sp->v;
            v1 = sp->v + sp->h - 1;
        }
        pk[1] = sprite_code(attr, 0x2C, sp);
        pk[2] = (u_long)sxy0;
        pk[3] = sprite_clut_uv(sp, u0, v0);
        pk[4] = (u_long)sxy1;
        pk[5] = (u_long)(u1 & 0xFF) | ((u_long)(v0 & 0xFF) << 8) | ((u_long)(sp->tpage & 0x1F) << 16) |
                ((attr >> 1) & 0x1800000) | ((attr >> 7) & 0x600000);
        pk[6] = (u_long)sxy2;
        pk[7] = (u_long)(u0 & 0xFF) | ((u_long)(v1 & 0xFF) << 8);
        pk[8] = (u_long)sxy3;
        pk[9] = (u_long)(u1 & 0xFF) | ((u_long)(v1 & 0xFF) << 8);
        len = 9;
    }
    GsOUT_PACKET_P = make_packet(GsOUT_PACKET_P, ot, pri, len);
}

void GsSortFastSprite(GsSPRITE *sp, GsOT *ot, unsigned short pri)
{
    u_long attr = sp->attribute;
    u_long *pk = (u_long *)GsOUT_PACKET_P;
    u_long *slot;
    if ((long)attr < 0 || sp->w == 0 || sp->h == 0) {
        return;
    }
    pk[1] = draw_mode_word(attr) | (sp->tpage & 0x1F);
    pk[3] = ((u_long)(u_short)(sp->x + GsORGOFSX)) | ((u_long)(u_short)(sp->y + GsORGOFSY) << 16);
    pk[2] = sprite_code(attr, 0x64, sp);
    pk[4] = sprite_clut_uv(sp, sp->u, sp->v);
    pk[5] = (u_long)sp->w | ((u_long)sp->h << 16);
    slot = (u_long *)ot->org + pri - ot->offset;
    pk[0] = *slot + 0x05000000;
    *slot = link24(pk);
    GsOUT_PACKET_P = (PACKET *)(pk + 6);
}

void GsGetTimInfo(unsigned long *im, GsIMAGE *tim)
{
    u_char *p = (u_char *)im;
    u_long flag = im[0];
    tim->pmode = flag;
    if ((flag >> 3) & 1) {
        u_long bnum;
        u_char *img;
        p += 4;
        memcpy(&bnum, p, 4);
        img = p + (bnum & ~3u);
        p += 4;
        memcpy(&tim->cx, p, 2);
        memcpy(&tim->cy, p + 2, 2);
        p += 4;
        memcpy(&tim->cw, p, 2);
        memcpy(&tim->ch, p + 2, 2);
        p += 4;
        tim->clut = (u_long *)p;
        img += 4;
        memcpy(&tim->px, img, 2);
        memcpy(&tim->py, img + 2, 2);
        img += 4;
        memcpy(&tim->pw, img, 2);
        memcpy(&tim->ph, img + 2, 2);
        img += 4;
        tim->pixel = (u_long *)img;
    } else {
        p += 8;
        memcpy(&tim->px, p, 2);
        memcpy(&tim->py, p + 2, 2);
        p += 4;
        memcpy(&tim->pw, p, 2);
        memcpy(&tim->ph, p + 2, 2);
        p += 4;
        tim->pixel = (u_long *)p;
    }
}

/* ---- coordinate systems ---- */

void GsInitCoordinate2(GsCOORDINATE2 *super, GsCOORDINATE2 *base)
{
    base->coord = GsIDMATRIX;
    base->super = super;
    base->flg = 0;
    if ((uintptr_t)super >= 2) {
        super->sub = base;
    }
}

void GsSetLsMatrix(MATRIX *mp)
{
    SetRotMatrix(mp);
    SetTransMatrix(mp);
}

void GsSetLightMatrix(MATRIX *mp)
{
    MATRIX m = GsLIGHTWSMATRIX;
    PushMatrix();
    MulMatrix(&m, mp);
    PopMatrix();
    SetLightMatrix(&m);
}

/* m3 = m1 * m2, translation m1 * t2 + t1 */
void GsMulCoord0(MATRIX *m1, MATRIX *m2, MATRIX *m3)
{
    ApplyMatrixLV(m1, (VECTOR *)m2->t, (VECTOR *)m3->t);
    MulMatrix0(m1, m2, m3);
    m3->t[0] += m1->t[0];
    m3->t[1] += m1->t[1];
    m3->t[2] += m1->t[2];
}

/* m2 = m1 * m2 */
void GsMulCoord2(MATRIX *m1, MATRIX *m2)
{
    VECTOR t;
    ApplyMatrixLV(m1, (VECTOR *)m2->t, &t);
    MulMatrix2(m1, m2);
    m2->t[0] = t.vx + m1->t[0];
    m2->t[1] = t.vy + m1->t[1];
    m2->t[2] = t.vz + m1->t[2];
}

/* m1 = m1 * m2 */
void GsMulCoord3(MATRIX *m1, MATRIX *m2)
{
    VECTOR t;
    ApplyMatrixLV(m1, (VECTOR *)m2->t, &t);
    MulMatrix(m1, m2);
    m1->t[0] = t.vx + m1->t[0];
    m1->t[1] = t.vy + m1->t[1];
    m1->t[2] = t.vz + m1->t[2];
}

/* The local-to-world matrix of `coord` (retail GsGetLw / GsGetLs / GsGetLws share this walk):
 * up the super chain to the root or to a node already computed this frame (flg == PSDCNT), then
 * down again multiplying each child's coord, caching workm and stamping flg. A node whose flg is
 * an old frame count kept its coord, so the walk restarts below the highest changed node. */
static void get_lw(GsCOORDINATE2 *coord, MATRIX *m)
{
    int i = 0, dirty = 100;
    GsCOORDINATE2 *c = coord;
    for (;;) {
        DSTACK[i] = c;
        if (c->super == NULL) {
            if (c->flg == PSDCNT || c->flg == 0) {
                c->workm = c->coord;
                *m = c->workm;
                c->flg = PSDCNT;
            } else if (dirty == 100) {
                *m = DSTACK[0]->workm;
                i = 0;
            } else {
                i = dirty + 1;
                *m = DSTACK[i]->workm;
            }
            break;
        }
        if (c->flg == PSDCNT) {
            *m = c->workm;
            break;
        }
        if (c->flg == 0) {
            dirty = i;
        }
        c = c->super;
        i++;
    }
    while (i > 0) {
        GsCOORDINATE2 *d = DSTACK[i - 1];
        GsMulCoord3(m, &d->coord);
        d->workm = *m;
        d->flg = PSDCNT;
        i--;
    }
}

void GsGetLw(GsCOORDINATE2 *m, MATRIX *out)
{
    get_lw(m, out);
}

void GsGetLs(GsCOORDINATE2 *m, MATRIX *out)
{
    get_lw(m, out);
    GsMulCoord2(&GsWSMATRIX, out);
}

void GsGetLws(GsCOORDINATE2 *m, MATRIX *outw, MATRIX *outs)
{
    get_lw(m, outw);
    *outs = *outw;
    GsMulCoord2(&GsWSMATRIX, outs);
}

/* ---- views ---- */

static void gte_rotate_z_matrix(MATRIX *m, long rz)
{
    long a = rz / 360;
    int c = rcos(a), s = rsin(a);
    MATRIX r;
    if (rz == 0) {
        return;
    }
    memset(&r, 0, sizeof(r));
    r.m[0][0] = (short)c;
    r.m[0][1] = (short)-s;
    r.m[1][0] = (short)s;
    r.m[1][1] = (short)c;
    r.m[2][2] = 0x1000;
    MulMatrix(m, &r);
}

/* Retail Gssub_make_matrix: identity with a rotation about 'x', 'y' or 'z' from sin s and cos c. */
static void sub_make_matrix(MATRIX *m, short s, short c, int axis)
{
    *m = GsIDMATRIX;
    switch (axis) {
    case 'X': case 'x':
        m->m[1][1] = c;
        m->m[2][2] = c;
        m->m[1][2] = (short)-s;
        m->m[2][1] = s;
        break;
    case 'Y': case 'y':
        m->m[0][0] = c;
        m->m[2][2] = c;
        m->m[0][2] = s;
        m->m[2][0] = (short)-s;
        break;
    case 'Z': case 'z':
        m->m[0][0] = c;
        m->m[1][1] = c;
        m->m[0][1] = (short)-s;
        m->m[1][0] = s;
        break;
    }
}

/* The six view coordinates, scaled down so the largest fits 15 bits (retail scale_view_param). */
static void scale_view_param(const GsRVIEW2 *pv, long *out)
{
    const long *in = &pv->vpx;
    long mx = 0;
    int i, bits = 0;
    for (i = 0; i < 6; i++) {
        long a = in[i] < 0 ? -in[i] : in[i];
        if (mx < a) mx = a;
    }
    while (mx > 0) {
        mx >>= 1;
        bits++;
    }
    for (i = 0; i < 6; i++) {
        out[i] = bits >= 16 ? in[i] >> (bits - 15) : in[i];
    }
}

static void apply_super(GsCOORDINATE2 *super)
{
    MATRIX lw, t;
    VECTOR v;
    GsGetLw(super, &lw);
    TransposeMatrix(&lw, &t);
    ApplyMatrixLV(&t, (VECTOR *)lw.t, &v);
    t.t[0] = -v.vx;
    t.t[1] = -v.vy;
    t.t[2] = -v.vz;
    GsMulCoord2(&GsWSMATRIX, &t);
    GsWSMATRIX = t;
}

int GsSetRefView2(GsRVIEW2 *pv)
{
    long v[6];
    long len, horiz;
    MATRIX m;
    VECTOR neg;
    GsWSMATRIX = GsIDMATRIX2;
    gte_rotate_z_matrix(&GsWSMATRIX, -pv->rz);
    scale_view_param(pv, v);
    len = SquareRoot0((v[3] - v[0]) * (v[3] - v[0]) + (v[4] - v[1]) * (v[4] - v[1]) +
                      (v[5] - v[2]) * (v[5] - v[2]));
    if (len == 0) {
        return 1;
    }
    {
        long s = -(((v[1] - v[4]) << 12) / len);
        horiz = SquareRoot0((v[3] - v[0]) * (v[3] - v[0]) + (v[5] - v[2]) * (v[5] - v[2]));
        sub_make_matrix(&m, (short)s, (short)((horiz << 12) / len), 'x');
        MulMatrix(&GsWSMATRIX, &m);
    }
    if (horiz != 0) {
        long s = ((v[3] - v[0]) << 12) / horiz;
        long c = ((v[5] - v[2]) << 12) / horiz;
        sub_make_matrix(&m, (short)-s, (short)c, 'y');
        MulMatrix(&GsWSMATRIX, &m);
    }
    neg.vx = -pv->vpx;
    neg.vy = -pv->vpy;
    neg.vz = -pv->vpz;
    ApplyMatrixLV(&GsWSMATRIX, &neg, (VECTOR *)GsWSMATRIX.t);
    if (pv->super != NULL) {
        apply_super(pv->super);
    }
    GsWSMATRIX_ORG = GsWSMATRIX;
    return 0;
}

int GsSetView2(GsVIEW2 *pv)
{
    GsWSMATRIX = pv->view;
    if (pv->super != NULL) {
        apply_super(pv->super);
    }
    GsWSMATRIX_ORG = GsWSMATRIX;
    return 0;
}

/* ---- lights ---- */

static void gte_set_lc(MATRIX *m)
{
    _LC = *m;
    SetColorMatrix(m);
}

int GsSetFlatLight(int id, GsF_LIGHT *lt)
{
    MATRIX lm = GsLIGHTWSMATRIX, lc = _LC;
    long len = SquareRoot0(lt->vx * lt->vx + lt->vy * lt->vy + lt->vz * lt->vz);
    long r = ((long)lt->r << 12) / 255, g = ((long)lt->g << 12) / 255, b = ((long)lt->b << 12) / 255;
    if (len == 0) {
        return -1;
    }
    if (id >= 0 && id <= 2) {
        lm.m[id][0] = (short)((-lt->vx << 12) / len);
        lm.m[id][1] = (short)((-lt->vy << 12) / len);
        lm.m[id][2] = (short)((-lt->vz << 12) / len);
        lc.m[0][id] = (short)r;
        lc.m[1][id] = (short)g;
        lc.m[2][id] = (short)b;
    }
    GsLIGHTWSMATRIX = lm;
    gte_set_lc(&lc);
    return 0;
}

void GsSetLightMode(int mode)
{
    if (mode >= 0 && mode <= 3) {
        GsLIGHT_MODE = mode;
    } else {
        printf("GsSetLightMode: unknown mode %d\n", mode);
    }
}

void GsSetAmbient(long r, long g, long b)
{
    SetBackColor(r >> 4, g >> 4, b >> 4);
}

/* ---- TMD models ---- */

void GsMapModelingData(unsigned long *p)
{
    u_long base, n, i;
    if (p[0] & 1) {
        return;
    }
    p[0] |= 1;
    n = p[1];
    base = (u_long)(uintptr_t)(p + 2);
    for (i = 0; i < n; i++) {
        u_long *o = p + 2 + i * 7;
        o[0] += base;
        o[4] += base;
        o[2] += base;
    }
}

/* Primitive size in bytes from the mode byte (ABE bit cleared) and the flag byte, or 0. */
static int tmd_prim_size(int mode, int flag)
{
    int grd = flag & 4;
    switch (mode - 0x20) {
    case 0x00: return grd ? 0x18 : 0x10;
    case 0x01: return 0x10;
    case 0x04: return 0x18;
    case 0x05: return 0x1C;
    case 0x08: return grd ? 0x20 : 0x14;
    case 0x09: return 0x10;
    case 0x0C: return 0x20;
    case 0x0D: return 0x20;
    case 0x10: return grd ? 0x1C : 0x14;
    case 0x11: return 0x18;
    case 0x14: return 0x1C;
    case 0x15: return 0x24;
    case 0x18: return grd ? 0x24 : 0x18;
    case 0x19: return 0x1C;
    case 0x1C: return 0x24;
    case 0x1D: return 0x2C;
    default: return 0;
    }
}

/* Retail GsLinkObject4: objp->tmd = object n's table entry; then each run of primitives with the
 * same mode and flag gets its length in the first primitive's olen / ilen halfword. */
void GsLinkObject4(unsigned long tmd_base, GsDOBJ2 *objp, int n)
{
    u_long *obj = (u_long *)(uintptr_t)tmd_base + n * 7;
    u_char *p, *run;
    u_long count, i;
    int prev_mode = 0, prev_flag = 0, len = 0;
    objp->tmd = obj;
    p = (u_char *)(uintptr_t)obj[4];
    count = obj[5];
    run = p;
    for (i = 0; i < count; i++) {
        int mode = p[3], flag = p[2];
        int size;
        if (prev_mode != 0 && (mode != prev_mode || flag != prev_flag)) {
            *(u_short *)run = (u_short)len;
            len = 0;
            run = p;
        }
        prev_mode = mode;
        prev_flag = flag;
        size = tmd_prim_size(mode & 0xFD, flag);
        if (size == 0) {
            printf("GsLinkObject4: unknown primitive mode 0x%02X\n", mode);
        }
        p += size;
        len++;
    }
    *(u_short *)run = (u_short)len;
}

typedef PACKET *(*TmdFnL)(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot,
                          u_long *scratch);
typedef PACKET *(*TmdFnN)(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch);

/* --trace-gs (test hooks): per GsSortObject4 call, triangles drawn / back-facing / dropped for a GTE flag */
int GS_TRACE;
static unsigned gs_tr_ok, gs_tr_back, gs_tr_err, gs_tr_flags;
static int gs_tr_box[4] = { 32767, 32767, -32768, -32768 };

void GsSortObject4(GsDOBJ2 *objp, GsOT *ot, int shift, u_long *scratch)
{
    u_long attr = objp->attribute;
    u_long *obj;
    u_char *p;
    SVECTOR *vp, *np;
    long left;
    int div, lm;
    if ((long)attr < 0) {
        return;
    }
    GsMATE_C = attr & 7;
    GsLMODE = (attr >> 3) & 3;
    GsLIGNR = (attr >> 5) & 1;
    GsLIOFF = (attr >> 6) & 1;
    GsNDIV = (attr >> 9) & 7;
    GsTON = (attr >> 30) & 1;
    div = 0;
    if (GsNDIV != 0) {   /* the GsTMDdiv* handlers: each polygon cut into 2^NDIV x 2^NDIV pieces */
        div = 1;
        scratch[0] = GsNDIV;
        scratch[1] = (u_long)HWD0;
        scratch[2] = (u_long)VWD0;
    }
    if (GsLIOFF == 1) {
        lm = 2;
    } else if ((GsLIGNR == 0 && (GsLIGHT_MODE & 1)) || (GsLIGNR == 1 && (GsLMODE & 1))) {
        lm = 1;
    } else {
        lm = 0;
    }
    obj = (u_long *)objp->tmd;
    p = (u_char *)(uintptr_t)obj[4];
    left = (long)obj[5];
    vp = (SVECTOR *)(uintptr_t)obj[0];
    np = (SVECTOR *)(uintptr_t)obj[2];
    while (left > 0) {
        int mode = p[3] & 0xFD;
        int grd = ((u_short *)p)[1] & 4;
        int n = ((u_short *)p)[0];
        TmdFnL fl = NULL;
        TmdFnN fn = NULL;
        switch (mode - 0x20) {
        case 0x00: fl = (TmdFnL)(grd ? GsFCALL4.f3g[lm] : GsFCALL4.f3[div][lm]); break;
        case 0x01: fn = (TmdFnN)GsFCALL4.nf3[div]; break;
        case 0x04: fl = (TmdFnL)GsFCALL4.tf3[div][lm]; break;
        case 0x05: fn = (TmdFnN)GsFCALL4.ntf3[div]; break;
        case 0x08: fl = (TmdFnL)(grd ? GsFCALL4.f4g[lm] : GsFCALL4.f4[div][lm]); break;
        case 0x09: fn = (TmdFnN)GsFCALL4.nf4[div]; break;
        case 0x0C: fl = (TmdFnL)GsFCALL4.tf4[div][lm]; break;
        case 0x0D: fn = (TmdFnN)GsFCALL4.ntf4[div]; break;
        case 0x10: fl = (TmdFnL)(grd ? GsFCALL4.g3g[lm] : GsFCALL4.g3[div][lm]); break;
        case 0x11: fn = (TmdFnN)GsFCALL4.ng3[div]; break;
        case 0x14: fl = (TmdFnL)GsFCALL4.tg3[div][lm]; break;
        case 0x15: fn = (TmdFnN)GsFCALL4.ntg3[div]; break;
        case 0x18: fl = (TmdFnL)(grd ? GsFCALL4.g4g[lm] : GsFCALL4.g4[div][lm]); break;
        case 0x19: fn = (TmdFnN)GsFCALL4.ng4[div]; break;
        case 0x1C: fl = (TmdFnL)GsFCALL4.tg4[div][lm]; break;
        case 0x1D: fn = (TmdFnN)GsFCALL4.ntg4[div]; break;
        default:
            printf("GsSortObject4: unknown primitive 0x%02X at %p\n", p[3], (void *)p);
            return;
        }
        if (fl != NULL) {
            GsOUT_PACKET_P = fl(p, vp, np, GsOUT_PACKET_P, n, shift, ot, scratch);
        } else if (fn != NULL) {
            GsOUT_PACKET_P = fn(p, vp, GsOUT_PACKET_P, n, shift, ot, scratch);
        } else {
            static int warned;
            if (!warned) {
                warned = 1;
                printf("GsSortObject4: no handler for primitive 0x%02X (div %d, light %d)\n", p[3], div, lm);
            }
        }
        left -= n;
        p += n * tmd_prim_size(mode, ((u_short *)p)[1] & 0xFF);
    }
    if (GS_TRACE) {
        printf("[gs] object %p: %lu prims, %lu verts: drawn %u, back %u, GTE flag %u (flags 0x%08X), screen x %d..%d y %d..%d\n",
               (void *)objp->tmd, (unsigned long)obj[5], (unsigned long)obj[1], gs_tr_ok, gs_tr_back, gs_tr_err, gs_tr_flags,
               gs_tr_box[0], gs_tr_box[2], gs_tr_box[1], gs_tr_box[3]);
    }
    gs_tr_ok = gs_tr_back = gs_tr_err = gs_tr_flags = 0;
    gs_tr_box[0] = gs_tr_box[1] = 32767;
    gs_tr_box[2] = gs_tr_box[3] = -32768;
}

/* ---- TMD primitive handlers (retail GsTMDfast*) ---- */

#define V(i) (&vp[(i)])
#define N(i) (&np[(i)])

static uint32_t w32(const void *p, int off)
{
    uint32_t w;
    memcpy(&w, (const u_char *)p + off, 4);
    return w;
}

static uint16_t h16(const void *p, int off)
{
    uint16_t h;
    memcpy(&h, (const u_char *)p + off, 2);
    return h;
}

static void load3(const SVECTOR *a, const SVECTOR *b, const SVECTOR *c)
{
    Gte_Lwc2(GTE_VXY0, a);
    Gte_Lwc2(GTE_VZ0, &a->vz);
    Gte_Lwc2(GTE_VXY1, b);
    Gte_Lwc2(GTE_VZ1, &b->vz);
    Gte_Lwc2(GTE_VXY2, c);
    Gte_Lwc2(GTE_VZ2, &c->vz);
}

static void load0(const SVECTOR *a)
{
    Gte_Lwc2(GTE_VXY0, a);
    Gte_Lwc2(GTE_VZ0, &a->vz);
}

static int flag_error(void)
{
    uint32_t f = Gte_Cfc2(GTE_FLAG);
    if ((int32_t)f < 0) {
        gs_tr_err++;
        gs_tr_flags |= f;
        return 1;
    }
    return 0;
}

/* RTPT done: back faces (NCLIP <= 0) and GTE errors are dropped. */
static int front3(void)
{
    if (flag_error()) return 0;
    Gte_Command(GTE_CMD_NCLIP);
    if ((int32_t)Gte_Mfc2(GTE_MAC0) > 0) {
        gs_tr_ok++;
        if (GS_TRACE) {   /* the drawn triangles' screen extent */
            int k;
            for (k = 0; k < 3; k++) {
                uint32_t xy = Gte_Mfc2(GTE_SXY0 + k);
                int sx = (int16_t)(xy & 0xFFFF), sy = (int16_t)(xy >> 16);
                if (sx < gs_tr_box[0]) gs_tr_box[0] = sx;
                if (sy < gs_tr_box[1]) gs_tr_box[1] = sy;
                if (sx > gs_tr_box[2]) gs_tr_box[2] = sx;
                if (sy > gs_tr_box[3]) gs_tr_box[3] = sy;
            }
        }
        return 1;
    }
    gs_tr_back++;
    return 0;
}

/* Link a packet of len words after the tag at OTZ (retail: (OTZ - offset) >> shift, 16 bits). */
static void link_pk(u_long *pk, int len, GsOT *ot, int shift)
{
    u_long otz = Gte_Mfc2(GTE_OTZ);
    u_long idx = ((otz - ot->offset) >> shift) & 0xFFFF;
    u_long *slot = (u_long *)ot->org + idx;
    u_long old = *slot;
    pk[0] = ((u_long)len << 24) | (old & 0xFFFFFF);
    *slot = (old & 0xFF000000) | link24(pk);
}

static uint32_t ton_code(int mode) { return (uint32_t)(mode | (GsTON << 1)); }

/* F3 lit: one normal, the primitive's colour lit by NCCS. POLY_F3. */
PACKET *GsTMDfastF3L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x10) {
        uint32_t nv0 = w32(o, 8), v12 = w32(o, 0xC);
        load3(V(nv0 >> 16), V(v12 & 0xFFFF), V(v12 >> 16));
        Gte_Command(GTE_CMD_RTPT);
        Gte_Mtc2(GTE_RGBC, w32(o, 4) | (GsTON << 25));
        if (!front3()) continue;
        Gte_Command(GTE_CMD_AVSZ3);
        load0(N(nv0 & 0xFFFF));
        Gte_Command(GTE_CMD_NCCS);
        link_pk(p, 4, ot, shift);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[3]);
        Gte_Swc2(GTE_SXY2, &p[4]);
        Gte_Swc2(GTE_RGB2, &p[1]);
        p += 5;
    }
    return (PACKET *)p;
}

/* F4 lit (TMD_P_F4: n0 v0, v1 v2, v3). POLY_F4. lit 0: NCCS of n0; light off: the colour as is. */
static PACKET *f4(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, int lit)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    for (; n > 0; n--, o += 0x14) {
        uint32_t nv0 = w32(o, 8), v12 = w32(o, 0xC);
        load3(V(nv0 >> 16), V(v12 & 0xFFFF), V(v12 >> 16));
        Gte_Command(GTE_CMD_RTPT);
        if (lit) {
            Gte_Mtc2(GTE_RGBC, w32(o, 4) | (GsTON << 25));
        } else {
            Gte_Mtc2(GTE_RGB2, w32(o, 4) | (GsTON << 25));
        }
        if (!front3()) continue;
        if (!lit) Gte_Swc2(GTE_RGB2, &p[1]);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[3]);
        Gte_Swc2(GTE_SXY2, &p[4]);
        load0(V(h16(o, 0x10)));
        Gte_Command(GTE_CMD_RTPS);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_AVSZ4);
        if (lit) {
            load0(N(nv0 & 0xFFFF));
            Gte_Command(GTE_CMD_NCCS);
            Gte_Swc2(GTE_RGB2, &p[1]);
        }
        link_pk(p, 5, ot, shift);
        Gte_Swc2(GTE_SXY2, &p[5]);
        p += 6;
    }
    return (PACKET *)p;
}

PACKET *GsTMDfastF4L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    (void)scratch;
    return f4(op, vp, np, pk, n, shift, ot, 1);
}

PACKET *GsTMDfastF4NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    (void)scratch;
    return f4(op, vp, np, pk, n, shift, ot, 0);
}

/* NF4 (TMD_P_NF4: colour, v0 v1, v2 v3), no normals. POLY_F4. */
PACKET *GsTMDfastNF4(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x10) {
        uint32_t v01 = w32(o, 8);
        load3(V(v01 & 0xFFFF), V(v01 >> 16), V(h16(o, 0xC)));
        Gte_Command(GTE_CMD_RTPT);
        Gte_Mtc2(GTE_RGB2, w32(o, 4) | (GsTON << 25));
        if (!front3()) continue;
        Gte_Swc2(GTE_RGB2, &p[1]);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[3]);
        Gte_Swc2(GTE_SXY2, &p[4]);
        load0(V(h16(o, 0xE)));
        Gte_Command(GTE_CMD_RTPS);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_AVSZ4);
        Gte_Swc2(GTE_SXY2, &p[5]);
        link_pk(p, 5, ot, shift);
        p += 6;
    }
    return (PACKET *)p;
}

/* G3 lit (TMD_P_G3: colour, n0 v0, n1 v1, n2 v2): NCCT of the three normals. POLY_G3.
 * Retail ORs GsTON into the red byte here (unshifted), kept as is. */
PACKET *GsTMDfastG3L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x14) {
        uint32_t a = w32(o, 8), b = w32(o, 0xC), c = w32(o, 0x10);
        load3(V(a >> 16), V(b >> 16), V(c >> 16));
        Gte_Command(GTE_CMD_RTPT);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_NCLIP);
        Gte_Mtc2(GTE_RGBC, w32(o, 4) | GsTON);
        if ((int32_t)Gte_Mfc2(GTE_MAC0) <= 0) continue;
        Gte_Command(GTE_CMD_AVSZ3);
        load3(N(a & 0xFFFF), N(b & 0xFFFF), N(c & 0xFFFF));
        Gte_Command(GTE_CMD_NCCT);
        link_pk(p, 6, ot, shift);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[4]);
        Gte_Swc2(GTE_SXY2, &p[6]);
        Gte_Swc2(GTE_RGB0, &p[1]);
        Gte_Swc2(GTE_RGB1, &p[3]);
        Gte_Swc2(GTE_RGB2, &p[5]);
        p += 7;
    }
    return (PACKET *)p;
}

/* G4 lit (TMD_P_G4: colour, n0 v0 .. n3 v3): NCCS for n3, NCCT for n0..n2. POLY_G4. */
PACKET *GsTMDfastG4L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x18) {
        uint32_t a = w32(o, 8), b = w32(o, 0xC), c = w32(o, 0x10), d = w32(o, 0x14);
        load3(V(a >> 16), V(b >> 16), V(c >> 16));
        Gte_Command(GTE_CMD_RTPT);
        if (!front3()) continue;
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[4]);
        Gte_Swc2(GTE_SXY2, &p[6]);
        load0(V(d >> 16));
        Gte_Command(GTE_CMD_RTPS);
        Gte_Mtc2(GTE_RGBC, w32(o, 4) | GsTON);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_AVSZ4);
        link_pk(p, 8, ot, shift);
        Gte_Swc2(GTE_SXY2, &p[8]);
        load3(N(d & 0xFFFF), N(b & 0xFFFF), N(c & 0xFFFF));
        Gte_Command(GTE_CMD_NCCS);
        Gte_Swc2(GTE_RGB2, &p[7]);
        load0(N(a & 0xFFFF));
        Gte_Command(GTE_CMD_NCCT);
        Gte_Swc2(GTE_RGB0, &p[1]);
        Gte_Swc2(GTE_RGB1, &p[3]);
        Gte_Swc2(GTE_RGB2, &p[5]);
        p += 9;
    }
    return (PACKET *)p;
}

/* Textured flat triangle with a normal (TMD_P_TF3: uv0, uv1, uv2, n0 v0, v1 v2). POLY_FT3.
 * lit: NCCS on 0x808080; light off: 0x808080 as is. */
static PACKET *tf3(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, int lit)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    for (; n > 0; n--, o += 0x18) {
        uint32_t nv0 = w32(o, 0x10), v12 = w32(o, 0x14);
        uint32_t rgbc = 0x808080 | (ton_code((int8_t)o[3]) << 24);
        load3(V(nv0 >> 16), V(v12 & 0xFFFF), V(v12 >> 16));
        Gte_Command(GTE_CMD_RTPT);
        if (lit) Gte_Mtc2(GTE_RGBC, rgbc);
        p[3] = w32(o, 4);
        p[5] = w32(o, 8);
        p[7] = w32(o, 0xC);
        if (!lit) p[1] = rgbc;
        if (!front3()) continue;
        Gte_Command(GTE_CMD_AVSZ3);
        if (lit) {
            load0(N(nv0 & 0xFFFF));
            Gte_Command(GTE_CMD_NCCS);
        }
        link_pk(p, 7, ot, shift);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[4]);
        Gte_Swc2(GTE_SXY2, &p[6]);
        if (lit) Gte_Swc2(GTE_RGB2, &p[1]);
        p += 8;
    }
    return (PACKET *)p;
}

PACKET *GsTMDfastTF3L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    (void)scratch;
    return tf3(op, vp, np, pk, n, shift, ot, 1);
}

PACKET *GsTMDfastTF3NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    (void)scratch;
    return tf3(op, vp, np, pk, n, shift, ot, 0);
}

/* Textured flat triangle, colour in the primitive (TMD_P_TNF3: uv0..2, colour, v0 v1, v2). The
 * code byte keeps ABE and loses TGE (modulated). POLY_FT3. */
PACKET *GsTMDfastTNF3(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x1C) {
        uint32_t v01 = w32(o, 0x14);
        uint32_t color = ((ton_code((int8_t)o[3]) >> 1) << 25) | (w32(o, 0x10) & 0xFFFFFF);
        load3(V(v01 & 0xFFFF), V(v01 >> 16), V(h16(o, 0x18)));
        Gte_Command(GTE_CMD_RTPT);
        Gte_Mtc2(GTE_RGB2, color);
        p[3] = w32(o, 4);
        p[5] = w32(o, 8);
        p[7] = w32(o, 0xC);
        if (!front3()) continue;
        Gte_Command(GTE_CMD_AVSZ3);
        link_pk(p, 7, ot, shift);
        Gte_Swc2(GTE_RGB2, &p[1]);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[4]);
        Gte_Swc2(GTE_SXY2, &p[6]);
        p += 8;
    }
    return (PACKET *)p;
}

/* Textured flat quad with a normal (TMD_P_TF4: uv0..3, n0 v0, v1 v2, v3). POLY_FT4. */
static PACKET *tf4(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, int lit)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    for (; n > 0; n--, o += 0x20) {
        uint32_t nv0 = w32(o, 0x14), v12 = w32(o, 0x18);
        uint32_t rgbc = 0x808080 | (ton_code((int8_t)o[3]) << 24);
        load3(V(nv0 >> 16), V(v12 & 0xFFFF), V(v12 >> 16));
        Gte_Command(GTE_CMD_RTPT);
        if (lit) Gte_Mtc2(GTE_RGBC, rgbc);
        else p[1] = rgbc;
        if (!front3()) continue;
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[4]);
        Gte_Swc2(GTE_SXY2, &p[6]);
        load0(V(h16(o, 0x1C)));
        Gte_Command(GTE_CMD_RTPS);
        p[3] = w32(o, 4);
        p[5] = w32(o, 8);
        p[7] = w32(o, 0xC);
        p[9] = w32(o, 0x10);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_AVSZ4);
        if (lit) {
            load0(N(nv0 & 0xFFFF));
            Gte_Command(GTE_CMD_NCCS);
        }
        link_pk(p, 9, ot, shift);
        Gte_Swc2(GTE_SXY2, &p[8]);
        if (lit) Gte_Swc2(GTE_RGB2, &p[1]);
        p += 10;
    }
    return (PACKET *)p;
}

PACKET *GsTMDfastTF4L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    (void)scratch;
    return tf4(op, vp, np, pk, n, shift, ot, 1);
}

PACKET *GsTMDfastTF4NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    (void)scratch;
    return tf4(op, vp, np, pk, n, shift, ot, 0);
}

/* Textured flat quad, colour in the primitive (TMD_P_TNF4: uv0..3, colour, v0 v1, v2 v3). POLY_FT4. */
PACKET *GsTMDfastTNF4(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x20) {
        uint32_t v01 = w32(o, 0x18);
        load3(V(v01 & 0xFFFF), V(v01 >> 16), V(h16(o, 0x1C)));
        Gte_Command(GTE_CMD_RTPT);
        p[1] = ((ton_code((int8_t)o[3]) >> 1) << 25) | (w32(o, 0x14) & 0xFFFFFF);
        if (!front3()) continue;
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[4]);
        Gte_Swc2(GTE_SXY2, &p[6]);
        load0(V(h16(o, 0x1E)));
        Gte_Command(GTE_CMD_RTPS);
        p[3] = w32(o, 4);
        p[5] = w32(o, 8);
        p[7] = w32(o, 0xC);
        p[9] = w32(o, 0x10);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_AVSZ4);
        Gte_Swc2(GTE_SXY2, &p[8]);
        link_pk(p, 9, ot, shift);
        p += 10;
    }
    return (PACKET *)p;
}

/* Textured Gouraud triangle with normals (TMD_P_TG3: uv0..2, n0 v0, n1 v1, n2 v2). lit: NCCT on
 * 0x808080, POLY_GT3; light off: a raw flat POLY_FT3 (code 0x25 | ABE, colour 0x808080). */
PACKET *GsTMDfastTG3L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x1C) {
        uint32_t a = w32(o, 0x10), b = w32(o, 0x14), c = w32(o, 0x18);
        load3(V(a >> 16), V(b >> 16), V(c >> 16));
        Gte_Command(GTE_CMD_RTPT);
        Gte_Mtc2(GTE_RGBC, (ton_code((int8_t)o[3]) << 24) | 0x808080);
        if (!front3()) continue;
        Gte_Command(GTE_CMD_AVSZ3);
        load3(N(a & 0xFFFF), N(b & 0xFFFF), N(c & 0xFFFF));
        Gte_Command(GTE_CMD_NCCT);
        link_pk(p, 9, ot, shift);
        p[3] = w32(o, 4);
        p[6] = w32(o, 8);
        p[9] = w32(o, 0xC);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[5]);
        Gte_Swc2(GTE_SXY2, &p[8]);
        Gte_Swc2(GTE_RGB0, &p[1]);
        Gte_Swc2(GTE_RGB1, &p[4]);
        Gte_Swc2(GTE_RGB2, &p[7]);
        p += 10;
    }
    return (PACKET *)p;
}

PACKET *GsTMDfastTG3NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot,
                       u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)np;
    (void)scratch;
    for (; n > 0; n--, o += 0x1C) {
        load3(V(h16(o, 0x12)), V(h16(o, 0x16)), V(h16(o, 0x1A)));
        Gte_Command(GTE_CMD_RTPT);
        p[1] = 0x25808080 | ((uint32_t)(((int8_t)o[3] & 2) | (GsTON << 1)) << 24);
        if (!front3()) continue;
        Gte_Command(GTE_CMD_AVSZ3);
        link_pk(p, 7, ot, shift);
        p[3] = w32(o, 4);
        p[5] = w32(o, 8);
        p[7] = w32(o, 0xC);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[4]);
        Gte_Swc2(GTE_SXY2, &p[6]);
        p += 8;
    }
    return (PACKET *)p;
}

/* Textured Gouraud triangle, colours in the primitive (TMD_P_TNG3: uv0..2, c0..2, v0 v1, v2). POLY_GT3. */
PACKET *GsTMDfastTNG3(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x24) {
        uint32_t v01 = w32(o, 0x1C);
        load3(V(v01 & 0xFFFF), V(v01 >> 16), V(h16(o, 0x20)));
        Gte_Command(GTE_CMD_RTPT);
        p[1] = ((ton_code((int8_t)o[3]) >> 1) << 25) | (w32(o, 0x10) & 0xFFFFFF);
        p[4] = w32(o, 0x14);
        p[7] = w32(o, 0x18);
        p[3] = w32(o, 4);
        p[6] = w32(o, 8);
        p[9] = w32(o, 0xC);
        if (!front3()) continue;
        Gte_Command(GTE_CMD_AVSZ3);
        link_pk(p, 9, ot, shift);
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[5]);
        Gte_Swc2(GTE_SXY2, &p[8]);
        p += 10;
    }
    return (PACKET *)p;
}

/* Textured Gouraud quad with normals (TMD_P_TG4: uv0..3, n0 v0 .. n3 v3). lit: NCCS for n3 and
 * NCCT for n0..n2 on 0x808080, POLY_GT4; light off: raw flat POLY_FT4 (code 0x2D | ABE). */
PACKET *GsTMDfastTG4L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x24) {
        uint32_t a = w32(o, 0x14), b = w32(o, 0x18), c = w32(o, 0x1C), d = w32(o, 0x20);
        load3(V(a >> 16), V(b >> 16), V(c >> 16));
        Gte_Command(GTE_CMD_RTPT);
        Gte_Mtc2(GTE_RGBC, (ton_code((int8_t)o[3]) << 24) | 0x808080);
        if (!front3()) continue;
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[5]);
        Gte_Swc2(GTE_SXY2, &p[8]);
        load0(V(d >> 16));
        Gte_Command(GTE_CMD_RTPS);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_AVSZ4);
        load3(N(d & 0xFFFF), N(b & 0xFFFF), N(c & 0xFFFF));
        Gte_Command(GTE_CMD_NCCS);
        p[3] = w32(o, 4);
        p[6] = w32(o, 8);
        p[9] = w32(o, 0xC);
        p[12] = w32(o, 0x10);
        Gte_Swc2(GTE_RGB2, &p[10]);
        load0(N(a & 0xFFFF));
        Gte_Command(GTE_CMD_NCCT);
        link_pk(p, 12, ot, shift);
        Gte_Swc2(GTE_SXY2, &p[11]);
        Gte_Swc2(GTE_RGB0, &p[1]);
        Gte_Swc2(GTE_RGB1, &p[4]);
        Gte_Swc2(GTE_RGB2, &p[7]);
        p += 13;
    }
    return (PACKET *)p;
}

PACKET *GsTMDfastTG4NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot,
                       u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)np;
    (void)scratch;
    for (; n > 0; n--, o += 0x24) {
        load3(V(h16(o, 0x16)), V(h16(o, 0x1A)), V(h16(o, 0x1E)));
        Gte_Command(GTE_CMD_RTPT);
        if (!front3()) continue;
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[4]);
        Gte_Swc2(GTE_SXY2, &p[6]);
        load0(V(h16(o, 0x22)));
        Gte_Command(GTE_CMD_RTPS);
        p[1] = 0x2D808080 | ((uint32_t)(((int8_t)o[3] & 2) | (GsTON << 1)) << 24);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_AVSZ4);
        p[3] = w32(o, 4);
        p[5] = w32(o, 8);
        p[7] = w32(o, 0xC);
        p[9] = w32(o, 0x10);
        Gte_Swc2(GTE_SXY2, &p[8]);
        link_pk(p, 9, ot, shift);
        p += 10;
    }
    return (PACKET *)p;
}

/* Textured Gouraud quad, colours in the primitive (TMD_P_TNG4: uv0..3, c0..3, v0 v1, v2 v3). POLY_GT4. */
PACKET *GsTMDfastTNG4(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    (void)scratch;
    for (; n > 0; n--, o += 0x2C) {
        uint32_t v01 = w32(o, 0x24);
        load3(V(v01 & 0xFFFF), V(v01 >> 16), V(h16(o, 0x28)));
        Gte_Command(GTE_CMD_RTPT);
        if (!front3()) continue;
        Gte_Swc2(GTE_SXY0, &p[2]);
        Gte_Swc2(GTE_SXY1, &p[5]);
        Gte_Swc2(GTE_SXY2, &p[8]);
        load0(V(h16(o, 0x2A)));
        Gte_Command(GTE_CMD_RTPS);
        if (flag_error()) continue;
        Gte_Command(GTE_CMD_AVSZ4);
        p[3] = w32(o, 4);
        p[6] = w32(o, 8);
        p[9] = w32(o, 0xC);
        p[12] = w32(o, 0x10);
        Gte_Swc2(GTE_SXY2, &p[11]);
        p[1] = ((ton_code((int8_t)o[3]) >> 1) << 25) | (w32(o, 0x14) & 0xFFFFFF);
        p[4] = w32(o, 0x18);
        p[7] = w32(o, 0x1C);
        p[10] = w32(o, 0x20);
        link_pk(p, 12, ot, shift);
        p += 13;
    }
    return (PACKET *)p;
}

/* ---- subdividing handlers (retail GsTMDdiv* and RCpoly*A / Add_Prim_*, libgte.s) ----
 * An object with a GsDIV attribute (GsSortObject4: scratch[0] = GsNDIV, [1] = HWD0, [2] = VWD0) draws each
 * polygon cut into 2^NDIV x 2^NDIV pieces. Unlike the fast handlers, the GTE flag is not looked at: a polygon is
 * kept when it faces the camera (or is double-sided), and every piece is dropped only when all its corners are
 * nearer than H / 2 or all lie off one side of the screen. So a big floor polygon reaching past the camera keeps
 * its far pieces (the fast handlers drop the whole polygon: the arena floor's missing front). The pieces share
 * the polygon's ordering-table entry. */

typedef struct {
    short vx, vy, vz, pad; /* +0x00: object-space position (the TMD vertex, copied) */
    u_char uv[4];          /* +0x08: the primitive's uv word (u, v used) */
    u_char rgbc[4];        /* +0x0C: Gouraud colour, code byte last */
    uint32_t sxy;          /* +0x10 */
    uint32_t sz;           /* +0x14 */
} DivV;                    /* 0x18 bytes, as the retail work area */

typedef struct {
    u_long ndiv, hwd, vwd; /* scratch[0..2] */
    uint16_t clut, tpage;  /* +0x0C, +0x0E */
    uint32_t color;        /* +0x10: flat colour, code byte (+0x13) */
    u_long *slot;          /* +0x14: the polygon's ordering-table entry */
} DivTpl;

static DivTpl div_tpl;

static void div_copy(DivV *d, const SVECTOR *v)
{
    memcpy(d, v, 8);
}

static uint16_t div_uv(const DivV *d)
{
    return (uint16_t)(d->uv[0] | (d->uv[1] << 8));
}

static uint32_t div_rgbc(const DivV *d)
{
    uint32_t w;
    memcpy(&w, d->rgbc, 4);
    return w;
}

/* the retail OT entry: org + ((otz - offset) >> shift) (16 bits, as link_pk) */
static u_long *div_slot(GsOT *ot, u_long otz, int shift)
{
    return (u_long *)ot->org + (((otz & 0xFFFF) - ot->offset) >> shift & 0xFFFF);
}

static void div_link(u_long *p, int len)
{
    u_long old = *div_tpl.slot;
    p[0] = ((u_long)len << 24) | (old & 0xFFFFFF);
    *div_tpl.slot = (old & 0xFF000000) | link24(p);
}

static u_long *add_ft3(u_long *p, const DivV *a, const DivV *b, const DivV *c)
{
    p[1] = div_tpl.color;
    p[2] = a->sxy;
    p[3] = div_uv(a) | ((u_long)div_tpl.clut << 16);
    p[4] = b->sxy;
    p[5] = div_uv(b) | ((u_long)div_tpl.tpage << 16);
    p[6] = c->sxy;
    p[7] = div_uv(c);
    div_link(p, 7);
    return p + 8;
}

static u_long *add_ft4(u_long *p, const DivV *a, const DivV *b, const DivV *c, const DivV *d)
{
    p[1] = div_tpl.color;
    p[2] = a->sxy;
    p[3] = div_uv(a) | ((u_long)div_tpl.clut << 16);
    p[4] = b->sxy;
    p[5] = div_uv(b) | ((u_long)div_tpl.tpage << 16);
    p[6] = c->sxy;
    p[7] = div_uv(c);
    p[8] = d->sxy;
    p[9] = div_uv(d);
    div_link(p, 9);
    return p + 10;
}

static u_long *add_gt3(u_long *p, DivV *a, const DivV *b, const DivV *c)
{
    a->rgbc[3] = (u_char)(div_tpl.color >> 24);   /* the code byte goes into the first corner's colour */
    p[1] = div_rgbc(a);
    p[2] = a->sxy;
    p[3] = div_uv(a) | ((u_long)div_tpl.clut << 16);
    p[4] = div_rgbc(b);
    p[5] = b->sxy;
    p[6] = div_uv(b) | ((u_long)div_tpl.tpage << 16);
    p[7] = div_rgbc(c);
    p[8] = c->sxy;
    p[9] = div_uv(c);
    div_link(p, 9);
    return p + 10;
}

static u_long *add_gt4(u_long *p, DivV *a, const DivV *b, const DivV *c, const DivV *d)
{
    a->rgbc[3] = (u_char)(div_tpl.color >> 24);
    p[1] = div_rgbc(a);
    p[2] = a->sxy;
    p[3] = div_uv(a) | ((u_long)div_tpl.clut << 16);
    p[4] = div_rgbc(b);
    p[5] = b->sxy;
    p[6] = div_uv(b) | ((u_long)div_tpl.tpage << 16);
    p[7] = div_rgbc(c);
    p[8] = c->sxy;
    p[9] = div_uv(c);
    p[10] = div_rgbc(d);
    p[11] = d->sxy;
    p[12] = div_uv(d);
    div_link(p, 12);
    return p + 13;
}

/* 1 when the piece is dropped: every corner nearer than H / 2, or every corner off one side of the screen */
static int div_reject(DivV *const *v, int n)
{
    uint32_t half = (uint32_t)((int32_t)Gte_Cfc2(GTE_H) >> 1);
    int32_t ofx = (int32_t)Gte_Cfc2(GTE_OFX) >> 16, ofy = (int32_t)Gte_Cfc2(GTE_OFY) >> 16;
    int32_t hw = (int32_t)(div_tpl.hwd >> 1), hh = (int32_t)(div_tpl.vwd >> 1);
    int i, near = 1, r = 1, l = 1, b = 1, t = 1;
    for (i = 0; i < n; i++) {
        int32_t sx = (int16_t)(v[i]->sxy & 0xFFFF), sy = (int16_t)(v[i]->sxy >> 16);
        near &= v[i]->sz < half;
        r &= sx > ofx + hw;
        l &= sx < ofx - hw;
        b &= sy > ofy + hh;
        t &= sy < ofy - hh;
    }
    return near || r || l || b || t;
}

/* m = (a + b) / 2 (position, uv, colour), as the retail add / shift */
static void div_mid2(DivV *m, const DivV *a, const DivV *b)
{
    int k;
    m->vx = (short)(((int32_t)a->vx + b->vx) >> 1);
    m->vy = (short)(((int32_t)a->vy + b->vy) >> 1);
    m->vz = (short)(((int32_t)a->vz + b->vz) >> 1);
    for (k = 0; k < 2; k++) {
        m->uv[k] = (u_char)((a->uv[k] + b->uv[k]) >> 1);
    }
    for (k = 0; k < 3; k++) {
        m->rgbc[k] = (u_char)((a->rgbc[k] + b->rgbc[k]) >> 1);
    }
}

static void div_mid4(DivV *m, const DivV *a, const DivV *b, const DivV *c, const DivV *d)
{
    int k;
    m->vx = (short)(((int32_t)a->vx + b->vx + c->vx + d->vx) >> 2);
    m->vy = (short)(((int32_t)a->vy + b->vy + c->vy + d->vy) >> 2);
    m->vz = (short)(((int32_t)a->vz + b->vz + c->vz + d->vz) >> 2);
    for (k = 0; k < 2; k++) {
        m->uv[k] = (u_char)((a->uv[k] + b->uv[k] + c->uv[k] + d->uv[k]) >> 2);
    }
    for (k = 0; k < 3; k++) {
        m->rgbc[k] = (u_char)((a->rgbc[k] + b->rgbc[k] + c->rgbc[k] + d->rgbc[k]) >> 2);
    }
}

/* RTPT of three work vertices: screen positions and depths into them (n of the three kept) */
static void div_rtpt(DivV *a, DivV *b, DivV *c, int n)
{
    load3((SVECTOR *)a, (SVECTOR *)b, (SVECTOR *)c);
    Gte_Command(GTE_CMD_RTPT);
    a->sxy = Gte_Mfc2(GTE_SXY0);
    a->sz = Gte_Mfc2(GTE_SZ1);
    if (n > 1) {
        b->sxy = Gte_Mfc2(GTE_SXY1);
        b->sz = Gte_Mfc2(GTE_SZ2);
    }
    if (n > 2) {
        c->sxy = Gte_Mfc2(GTE_SXY2);
        c->sz = Gte_Mfc2(GTE_SZ3);
    }
}

/* RCpolyFT3A / RCpolyGT3A: corners v[0..2] */
static u_long *rc_poly3(u_long *p, DivV *const *v, u_long depth, int gouraud)
{
    DivV m[3]; /* M01, M12, M20 */
    if (div_reject(v, 3)) {
        return p;
    }
    memset(m, 0, sizeof(m));
    div_mid2(&m[0], v[0], v[1]);
    div_mid2(&m[1], v[1], v[2]);
    div_mid2(&m[2], v[2], v[0]);
    div_rtpt(&m[0], &m[1], &m[2], 3);
    if (div_tpl.ndiv == depth + 1) {
        if (gouraud) {
            p = add_gt3(p, v[1], &m[1], &m[0]);
            p = add_gt3(p, &m[0], &m[1], &m[2]);
            p = add_gt3(p, v[0], &m[0], &m[2]);
            p = add_gt3(p, v[2], &m[2], &m[1]);
        } else {
            p = add_ft3(p, v[1], &m[1], &m[0]);
            p = add_ft3(p, &m[0], &m[1], &m[2]);
            p = add_ft3(p, v[0], &m[0], &m[2]);
            p = add_ft3(p, v[2], &m[2], &m[1]);
        }
    } else {
        DivV *s0[3] = { v[0], &m[0], &m[2] }, *s1[3] = { v[1], &m[1], &m[0] };
        DivV *s2[3] = { v[2], &m[2], &m[1] }, *s3[3] = { &m[0], &m[1], &m[2] };
        p = rc_poly3(p, s0, depth + 1, gouraud);
        p = rc_poly3(p, s1, depth + 1, gouraud);
        p = rc_poly3(p, s2, depth + 1, gouraud);
        p = rc_poly3(p, s3, depth + 1, gouraud);
    }
    return p;
}

/* RCpolyFT4A / RCpolyGT4A: corners v[0..3] (0 1 / 2 3) */
static u_long *rc_poly4(u_long *p, DivV *const *v, u_long depth, int gouraud)
{
    DivV m[5]; /* M01, M02, M13, M23, centre */
    if (div_reject(v, 4)) {
        return p;
    }
    memset(m, 0, sizeof(m));
    div_mid2(&m[0], v[0], v[1]);
    div_mid2(&m[1], v[0], v[2]);
    div_mid2(&m[2], v[3], v[1]);
    div_mid2(&m[3], v[3], v[2]);
    div_mid4(&m[4], v[0], v[1], v[2], v[3]);
    div_rtpt(&m[0], &m[1], &m[4], 3);
    div_rtpt(&m[2], &m[3], &m[4], 2);
    if (div_tpl.ndiv == depth + 1) {
        if (gouraud) {
            p = add_gt4(p, v[0], &m[0], &m[1], &m[4]);
            p = add_gt4(p, v[1], &m[2], &m[0], &m[4]);
            p = add_gt4(p, v[2], &m[1], &m[3], &m[4]);
            p = add_gt4(p, v[3], &m[3], &m[2], &m[4]);
        } else {
            p = add_ft4(p, v[0], &m[0], &m[1], &m[4]);
            p = add_ft4(p, v[1], &m[2], &m[0], &m[4]);
            p = add_ft4(p, v[2], &m[1], &m[3], &m[4]);
            p = add_ft4(p, v[3], &m[3], &m[2], &m[4]);
        }
    } else {
        DivV *s0[4] = { v[0], &m[0], &m[1], &m[4] }, *s1[4] = { v[1], &m[2], &m[0], &m[4] };
        DivV *s2[4] = { v[2], &m[1], &m[3], &m[4] }, *s3[4] = { v[3], &m[3], &m[2], &m[4] };
        p = rc_poly4(p, s0, depth + 1, gouraud);
        p = rc_poly4(p, s1, depth + 1, gouraud);
        p = rc_poly4(p, s2, depth + 1, gouraud);
        p = rc_poly4(p, s3, depth + 1, gouraud);
    }
    return p;
}

/* RotAverageNclip3 (or RotAverage3 for a double-sided triangle): 0 for a back face, else the corners' screen
   positions and depths are in w and *otz is set */
static int div_front3(DivV *w, int two_sided, u_long *otz)
{
    load3((SVECTOR *)&w[0], (SVECTOR *)&w[1], (SVECTOR *)&w[2]);
    Gte_Command(GTE_CMD_RTPT);
    if (!two_sided) {
        Gte_Command(GTE_CMD_NCLIP);
        if ((int32_t)Gte_Mfc2(GTE_MAC0) <= 0) {
            gs_tr_back++;
            return 0;
        }
    }
    w[0].sxy = Gte_Mfc2(GTE_SXY0);
    w[1].sxy = Gte_Mfc2(GTE_SXY1);
    w[2].sxy = Gte_Mfc2(GTE_SXY2);
    Gte_Command(GTE_CMD_AVSZ3);
    *otz = Gte_Mfc2(GTE_OTZ);
    w[0].sz = Gte_Mfc2(GTE_SZ1);
    w[1].sz = Gte_Mfc2(GTE_SZ2);
    w[2].sz = Gte_Mfc2(GTE_SZ3);
    gs_tr_ok++;
    return 1;
}

/* RotAverageNclip4 */
static int div_front4(DivV *w, u_long *otz)
{
    load3((SVECTOR *)&w[0], (SVECTOR *)&w[1], (SVECTOR *)&w[2]);
    Gte_Command(GTE_CMD_RTPT);
    Gte_Command(GTE_CMD_NCLIP);
    if ((int32_t)Gte_Mfc2(GTE_MAC0) <= 0) {
        gs_tr_back++;
        return 0;
    }
    w[0].sxy = Gte_Mfc2(GTE_SXY0);
    w[1].sxy = Gte_Mfc2(GTE_SXY1);
    w[2].sxy = Gte_Mfc2(GTE_SXY2);
    load0((SVECTOR *)&w[3]);
    Gte_Command(GTE_CMD_RTPS);
    w[3].sxy = Gte_Mfc2(GTE_SXY2);
    Gte_Command(GTE_CMD_AVSZ4);
    *otz = Gte_Mfc2(GTE_OTZ);
    w[0].sz = Gte_Mfc2(GTE_SZ0);
    w[1].sz = Gte_Mfc2(GTE_SZ1);
    w[2].sz = Gte_Mfc2(GTE_SZ2);
    w[3].sz = Gte_Mfc2(GTE_SZ3);
    gs_tr_ok++;
    return 1;
}

static void div_begin(u_long *scratch)
{
    div_tpl.ndiv = scratch[0];
    div_tpl.hwd = scratch[1];
    div_tpl.vwd = scratch[2];
}

static void div_code(u_char mode, int keep_bit0)
{
    u_char code = (u_char)((keep_bit0 ? mode : (mode & 0xFE)) | (GsTON << 1));
    div_tpl.color = (div_tpl.color & 0xFFFFFF) | ((uint32_t)code << 24);
}

/* TMD_P_TF3 (uv0..2, n0 v0, v1 v2), light off; a double-sided (flag 2) triangle is not face-tested */
PACKET *GsTMDdivTF3NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    DivV w[3];
    DivV *v[3] = { &w[0], &w[1], &w[2] };
    u_long otz;
    (void)np;
    div_begin(scratch);
    memset(w, 0, sizeof(w));
    for (; n > 0; n--, o += 0x18) {
        div_copy(&w[0], V(h16(o, 0x12)));
        div_copy(&w[1], V(h16(o, 0x14)));
        div_copy(&w[2], V(h16(o, 0x16)));
        if (!div_front3(w, o[2] & 2, &otz)) continue;
        div_tpl.color = 0x24808080;
        div_tpl.slot = div_slot(ot, otz, shift);
        div_code(o[3], 1);
        div_tpl.clut = h16(o, 6);
        div_tpl.tpage = h16(o, 0xA);
        memcpy(w[0].uv, o + 4, 4);
        memcpy(w[1].uv, o + 8, 4);
        memcpy(w[2].uv, o + 0xC, 4);
        p = rc_poly3(p, v, 0, 0);
    }
    return (PACKET *)p;
}

/* TMD_P_TNF3 (uv0..2, colour, v0 v1, v2); a double-sided triangle is not face-tested */
PACKET *GsTMDdivTNF3(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    DivV w[3];
    DivV *v[3] = { &w[0], &w[1], &w[2] };
    u_long otz;
    div_begin(scratch);
    memset(w, 0, sizeof(w));
    for (; n > 0; n--, o += 0x1C) {
        div_copy(&w[0], V(h16(o, 0x14)));
        div_copy(&w[1], V(h16(o, 0x16)));
        div_copy(&w[2], V(h16(o, 0x18)));
        if (!div_front3(w, o[2] & 2, &otz)) continue;
        div_tpl.slot = div_slot(ot, otz, shift);
        div_tpl.color = w32(o, 0x10);
        div_code(o[3], 0);
        div_tpl.clut = h16(o, 6);
        div_tpl.tpage = h16(o, 0xA);
        memcpy(w[0].uv, o + 4, 4);
        memcpy(w[1].uv, o + 8, 4);
        memcpy(w[2].uv, o + 0xC, 4);
        p = rc_poly3(p, v, 0, 0);
    }
    return (PACKET *)p;
}

/* TMD_P_TG3 (uv0..2, n0 v0, n1 v1, n2 v2), light off: Gouraud with every corner 0x808080 */
PACKET *GsTMDdivTG3NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    DivV w[3];
    DivV *v[3] = { &w[0], &w[1], &w[2] };
    u_long otz;
    int k;
    (void)np;
    div_begin(scratch);
    memset(w, 0, sizeof(w));
    for (; n > 0; n--, o += 0x1C) {
        div_copy(&w[0], V(h16(o, 0x12)));
        div_copy(&w[1], V(h16(o, 0x16)));
        div_copy(&w[2], V(h16(o, 0x1A)));
        if (!div_front3(w, 0, &otz)) continue;
        div_tpl.slot = div_slot(ot, otz, shift);
        div_code(o[3], 1);
        div_tpl.clut = h16(o, 6);
        div_tpl.tpage = h16(o, 0xA);
        for (k = 0; k < 3; k++) {
            uint32_t c = 0x34808080;
            memcpy(w[k].rgbc, &c, 4);
        }
        memcpy(w[0].uv, o + 4, 4);
        memcpy(w[1].uv, o + 8, 4);
        memcpy(w[2].uv, o + 0xC, 4);
        p = rc_poly3(p, v, 0, 1);
    }
    return (PACKET *)p;
}

/* TMD_P_TNG3 (uv0..2, c0..2, v0 v1, v2) */
PACKET *GsTMDdivTNG3(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    DivV w[3];
    DivV *v[3] = { &w[0], &w[1], &w[2] };
    u_long otz;
    div_begin(scratch);
    memset(w, 0, sizeof(w));
    for (; n > 0; n--, o += 0x24) {
        div_copy(&w[0], V(h16(o, 0x1C)));
        div_copy(&w[1], V(h16(o, 0x1E)));
        div_copy(&w[2], V(h16(o, 0x20)));
        if (!div_front3(w, 0, &otz)) continue;
        div_tpl.slot = div_slot(ot, otz, shift);
        div_code(o[3], 0);
        div_tpl.clut = h16(o, 6);
        div_tpl.tpage = h16(o, 0xA);
        memcpy(w[0].rgbc, o + 0x10, 4);
        memcpy(w[1].rgbc, o + 0x14, 4);
        memcpy(w[2].rgbc, o + 0x18, 4);
        memcpy(w[0].uv, o + 4, 4);
        memcpy(w[1].uv, o + 8, 4);
        memcpy(w[2].uv, o + 0xC, 4);
        p = rc_poly3(p, v, 0, 1);
    }
    return (PACKET *)p;
}

/* TMD_P_TF4 (uv0..3, n0 v0, v1 v2, v3); lit: NCCS of n0 on 0x2C808080 */
static PACKET *div_tf4(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch,
                       int lit)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    DivV w[4];
    DivV *v[4] = { &w[0], &w[1], &w[2], &w[3] };
    u_long otz;
    div_begin(scratch);
    memset(w, 0, sizeof(w));
    for (; n > 0; n--, o += 0x20) {
        div_copy(&w[0], V(h16(o, 0x16)));
        div_copy(&w[1], V(h16(o, 0x18)));
        div_copy(&w[2], V(h16(o, 0x1A)));
        div_copy(&w[3], V(h16(o, 0x1C)));
        if (!div_front4(w, &otz)) continue;
        if (lit) {
            CVECTOR in, out;
            uint32_t c = 0x2C808080;
            memcpy(&in, &c, 4);
            NormalColorCol(N(h16(o, 0x14)), &in, &out);
            memcpy(&div_tpl.color, &out, 4);
        } else {
            div_tpl.color = 0x2C808080;
        }
        div_tpl.slot = div_slot(ot, otz, shift);
        div_code(o[3], 1);
        div_tpl.clut = h16(o, 6);
        div_tpl.tpage = h16(o, 0xA);
        memcpy(w[0].uv, o + 4, 4);
        memcpy(w[1].uv, o + 8, 4);
        memcpy(w[2].uv, o + 0xC, 4);
        memcpy(w[3].uv, o + 0x10, 4);
        p = rc_poly4(p, v, 0, 0);
    }
    return (PACKET *)p;
}

PACKET *GsTMDdivTF4L(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    return div_tf4(op, vp, np, pk, n, shift, ot, scratch, 1);
}

PACKET *GsTMDdivTF4NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    return div_tf4(op, vp, np, pk, n, shift, ot, scratch, 0);
}

/* TMD_P_TNF4 (uv0..3, colour, v0 v1, v2 v3) */
PACKET *GsTMDdivTNF4(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    DivV w[4];
    DivV *v[4] = { &w[0], &w[1], &w[2], &w[3] };
    u_long otz;
    div_begin(scratch);
    memset(w, 0, sizeof(w));
    for (; n > 0; n--, o += 0x20) {
        div_copy(&w[0], V(h16(o, 0x18)));
        div_copy(&w[1], V(h16(o, 0x1A)));
        div_copy(&w[2], V(h16(o, 0x1C)));
        div_copy(&w[3], V(h16(o, 0x1E)));
        if (!div_front4(w, &otz)) continue;
        div_tpl.slot = div_slot(ot, otz, shift);
        div_tpl.color = w32(o, 0x14);
        div_code(o[3], 0);
        div_tpl.clut = h16(o, 6);
        div_tpl.tpage = h16(o, 0xA);
        memcpy(w[0].uv, o + 4, 4);
        memcpy(w[1].uv, o + 8, 4);
        memcpy(w[2].uv, o + 0xC, 4);
        memcpy(w[3].uv, o + 0x10, 4);
        p = rc_poly4(p, v, 0, 0);
    }
    return (PACKET *)p;
}

/* TMD_P_TG4 (uv0..3, n0 v0 .. n3 v3), light off: Gouraud with every corner 0x808080 */
PACKET *GsTMDdivTG4NL(void *op, SVECTOR *vp, SVECTOR *np, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    DivV w[4];
    DivV *v[4] = { &w[0], &w[1], &w[2], &w[3] };
    u_long otz;
    int k;
    (void)np;
    div_begin(scratch);
    memset(w, 0, sizeof(w));
    for (; n > 0; n--, o += 0x24) {
        div_copy(&w[0], V(h16(o, 0x16)));
        div_copy(&w[1], V(h16(o, 0x1A)));
        div_copy(&w[2], V(h16(o, 0x1E)));
        div_copy(&w[3], V(h16(o, 0x22)));
        if (!div_front4(w, &otz)) continue;
        div_tpl.slot = div_slot(ot, otz, shift);
        div_code(o[3], 1);
        div_tpl.clut = h16(o, 6);
        div_tpl.tpage = h16(o, 0xA);
        for (k = 0; k < 4; k++) {
            uint32_t c = 0x3C808080;
            memcpy(w[k].rgbc, &c, 4);
        }
        memcpy(w[0].uv, o + 4, 4);
        memcpy(w[1].uv, o + 8, 4);
        memcpy(w[2].uv, o + 0xC, 4);
        memcpy(w[3].uv, o + 0x10, 4);
        p = rc_poly4(p, v, 0, 1);
    }
    return (PACKET *)p;
}

/* TMD_P_TNG4 (uv0..3, c0..3, v0 v1, v2 v3) */
PACKET *GsTMDdivTNG4(void *op, SVECTOR *vp, PACKET *pk, int n, int shift, GsOT *ot, u_long *scratch)
{
    u_char *o = op;
    u_long *p = (u_long *)pk;
    DivV w[4];
    DivV *v[4] = { &w[0], &w[1], &w[2], &w[3] };
    u_long otz;
    div_begin(scratch);
    memset(w, 0, sizeof(w));
    for (; n > 0; n--, o += 0x2C) {
        div_copy(&w[0], V(h16(o, 0x24)));
        div_copy(&w[1], V(h16(o, 0x26)));
        div_copy(&w[2], V(h16(o, 0x28)));
        div_copy(&w[3], V(h16(o, 0x2A)));
        if (!div_front4(w, &otz)) continue;
        div_tpl.slot = div_slot(ot, otz, shift);
        div_code(o[3], 0);
        div_tpl.clut = h16(o, 6);
        div_tpl.tpage = h16(o, 0xA);
        memcpy(w[0].rgbc, o + 0x14, 4);
        memcpy(w[1].rgbc, o + 0x18, 4);
        memcpy(w[2].rgbc, o + 0x1C, 4);
        memcpy(w[3].rgbc, o + 0x20, 4);
        memcpy(w[0].uv, o + 4, 4);
        memcpy(w[1].uv, o + 8, 4);
        memcpy(w[2].uv, o + 0xC, 4);
        memcpy(w[3].uv, o + 0x10, 4);
        p = rc_poly4(p, v, 0, 1);
    }
    return (PACKET *)p;
}
