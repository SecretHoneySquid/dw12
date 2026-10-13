/* Psy-Q libgte (Run-time Library 4.1, as linked into DW1) on the C GTE (gte.c). Each function
 * follows DW1's retail code (asm/us/main/psyq/libgte.s in the decomp): the same GTE register moves
 * and commands, and the same 32-bit integer arithmetic where the library computes on the CPU, so
 * results and the GTE state left behind match the PS1. Functions identical to the DW2 PC port's
 * psyq/libgte.c (CC0) were checked against DW1's code before taking them.
 *
 * Tables (sine, cosine/sine pairs, arctangent, square root) are DW1's own, converted from
 * asm/us/main/data/psyq/libgte.data.s into the build folder at build time (native_build.py). */
#include <stdio.h>
#include <string.h>

#include <libgte.h>

#include "gte.h"

extern const short Psyq_rsin_tbl[];
extern const short Psyq_rcossin_tbl[];
extern const short Psyq_ratan_tbl[];
extern const short Psyq_SQRT[];

static uint32_t rd32(const void *p)
{
    uint32_t w;
    memcpy(&w, p, 4);
    return w;
}

static void wr32(void *p, uint32_t w) { memcpy(p, &w, 4); }

/* ---- trigonometry ---- */

static int sin_1(int a)
{
    if (a < 0x801) {
        if (a < 0x401) return Psyq_rsin_tbl[a];
        return Psyq_rsin_tbl[0x800 - a];
    }
    if (a < 0xC01) return -Psyq_rsin_tbl[a - 0x800];
    return -Psyq_rsin_tbl[0x1000 - a];
}

int rsin(int a)
{
    if (a < 0) return -sin_1(-a & 0xFFF);
    return sin_1(a & 0xFFF);
}

int rcos(int a)
{
    if (a < 0) a = -a;
    a &= 0xFFF;
    if (a < 0x801) {
        if (a < 0x401) return Psyq_rsin_tbl[0x400 - a];
        return -Psyq_rsin_tbl[a - 0x400];
    }
    if (a < 0xC01) return -Psyq_rsin_tbl[0xC00 - a];
    return Psyq_rsin_tbl[a - 0xC00];
}

long ratan2(long y, long x)
{
    int neg_x = 0, neg_y = 0;
    long r;
    if (x < 0) { neg_x = 1; x = -x; }
    if (y < 0) { neg_y = 1; y = -y; }
    if (x == 0 && y == 0) return 0;
    if (y < x) {
        if (y & 0x7FE00000) r = Psyq_ratan_tbl[y / (x >> 10)];
        else r = Psyq_ratan_tbl[(y << 10) / x];
    } else {
        if (x & 0x7FE00000) r = Psyq_ratan_tbl[x / (y >> 10)];
        else r = Psyq_ratan_tbl[(x << 10) / y];
        r = 0x400 - r;
    }
    if (neg_x) r = 0x800 - r;
    if (neg_y) r = -r;
    return r;
}

/* lzc-based square root with the SQRT table (retail SquareRoot0). */
long SquareRoot0(long a)
{
    int n, k, s, idx;
    long t;
    Gte_Mtc2(GTE_LZCS, (uint32_t)a);
    n = (int)Gte_Mfc2(GTE_LZCR);
    if (n == 32) return 0;
    k = n & ~1;
    s = (31 - k) >> 1;
    if (k - 24 >= 0) t = (long)((uint32_t)a << (k - 24));
    else t = a >> (24 - k);
    idx = (int)t - 0x40;
    return (long)((uint32_t)((int)Psyq_SQRT[idx] << s) >> 12);
}

void InitGeom(void)
{
    /* Retail first patches the BIOS exception handler for the GTE and turns COP2 on: nothing to do. */
    Gte_Reset();
    Gte_Ctc2(GTE_ZSF3, 0x155);
    Gte_Ctc2(GTE_ZSF4, 0x100);
    Gte_Ctc2(GTE_H, 0x3E8);
    Gte_Ctc2(GTE_DQA, (uint32_t)-0x1062);
    Gte_Ctc2(GTE_DQB, 0x1400000);
    Gte_Ctc2(GTE_OFX, 0);
    Gte_Ctc2(GTE_OFY, 0);
}

void SetGeomOffset(long ofx, long ofy)
{
    Gte_Ctc2(GTE_OFX, (uint32_t)ofx << 16);
    Gte_Ctc2(GTE_OFY, (uint32_t)ofy << 16);
}

void SetGeomScreen(long h)
{
    Gte_Ctc2(GTE_H, (uint32_t)h);
}

long ReadGeomScreen(void)
{
    return (long)Gte_Cfc2(GTE_H);
}

/* ---- matrices in GTE registers ---- */

static void set_rt(const MATRIX *m)
{
    int i;
    for (i = 0; i < 5; i++) Gte_Ctc2(GTE_RT0 + i, rd32((const char *)m + i * 4));
}

void SetRotMatrix(MATRIX *m) { set_rt(m); }

void SetLightMatrix(MATRIX *m)
{
    int i;
    for (i = 0; i < 5; i++) Gte_Ctc2(GTE_LLM0 + i, rd32((const char *)m + i * 4));
}

void SetColorMatrix(MATRIX *m)
{
    int i;
    for (i = 0; i < 5; i++) Gte_Ctc2(GTE_LCM0 + i, rd32((const char *)m + i * 4));
}

void SetTransMatrix(MATRIX *m)
{
    Gte_Ctc2(GTE_TRX, (uint32_t)m->t[0]);
    Gte_Ctc2(GTE_TRY, (uint32_t)m->t[1]);
    Gte_Ctc2(GTE_TRZ, (uint32_t)m->t[2]);
}

void SetBackColor(long rbk, long gbk, long bbk)
{
    Gte_Ctc2(GTE_RBK, (uint32_t)rbk << 4);
    Gte_Ctc2(GTE_GBK, (uint32_t)gbk << 4);
    Gte_Ctc2(GTE_BBK, (uint32_t)bbk << 4);
}

void SetFarColor(long rfc, long gfc, long bfc)
{
    Gte_Ctc2(GTE_RFC, (uint32_t)rfc << 4);
    Gte_Ctc2(GTE_GFC, (uint32_t)gfc << 4);
    Gte_Ctc2(GTE_BFC, (uint32_t)bfc << 4);
}

/* libgte matrix stack: 20 entries of RT (5 words) + TR (3 words). */
static uint32_t matrix_stack_[20][8];
static int matrix_sp_; /* bytes, like retail (0x20 per entry) */

void PushMatrix(void)
{
    uint32_t *e;
    int i;
    if (matrix_sp_ >= 0x280) {
        printf("Error: Can't push matrix,stack(max 20) is full!\n");
        return;
    }
    e = matrix_stack_[matrix_sp_ / 0x20];
    for (i = 0; i < 8; i++) e[i] = Gte_Cfc2(i);
    matrix_sp_ += 0x20;
}

void PopMatrix(void)
{
    uint32_t *e;
    int i;
    if (matrix_sp_ <= 0) {
        printf("Error: Can't pop matrix,stack is empty!\n");
        return;
    }
    matrix_sp_ -= 0x20;
    e = matrix_stack_[matrix_sp_ / 0x20];
    for (i = 0; i < 8; i++) Gte_Ctc2(i, e[i]);
}

/* ---- matrix and vector products ---- */

/* Column j of a MATRIX as the retail loads it into V0 (VXY0 = m[0][j] | m[1][j] << 16, VZ0 = m[2][j]). */
static void load_column(const MATRIX *m, int j)
{
    Gte_Mtc2(GTE_VXY0, (uint16_t)m->m[0][j] | (uint32_t)(uint16_t)m->m[1][j] << 16);
    Gte_Mtc2(GTE_VZ0, (uint32_t)(int32_t)m->m[2][j]);
}

/* r = RT * m1 (rotation parts), stored the retail way: the last word (r[2][2] and the pad) is
 * IR3 as a whole word. */
static void mul_rt(const MATRIX *m1, MATRIX *r)
{
    uint32_t c0[3], c1[3], c2[3];
    int i;
    load_column(m1, 0);
    Gte_Command(GTE_CMD_MVMVA(1, 0, 0, 3, 0));
    for (i = 0; i < 3; i++) c0[i] = Gte_Mfc2(GTE_IR1 + i);
    load_column(m1, 1);
    Gte_Command(GTE_CMD_MVMVA(1, 0, 0, 3, 0));
    for (i = 0; i < 3; i++) c1[i] = Gte_Mfc2(GTE_IR1 + i);
    load_column(m1, 2);
    Gte_Command(GTE_CMD_MVMVA(1, 0, 0, 3, 0));
    for (i = 0; i < 3; i++) c2[i] = Gte_Mfc2(GTE_IR1 + i);
    wr32((char *)r + 0x0, (c0[0] & 0xFFFF) | c1[0] << 16);
    wr32((char *)r + 0xC, (c0[2] & 0xFFFF) | c1[2] << 16);
    wr32((char *)r + 0x4, (c2[0] & 0xFFFF) | c0[1] << 16);
    wr32((char *)r + 0x8, (c1[1] & 0xFFFF) | c2[1] << 16);
    wr32((char *)r + 0x10, c2[2]);
}

MATRIX *MulMatrix0(MATRIX *m0, MATRIX *m1, MATRIX *m2)
{
    set_rt(m0);
    mul_rt(m1, m2);
    return m2;
}

MATRIX *MulMatrix(MATRIX *m0, MATRIX *m1)
{
    set_rt(m0);
    mul_rt(m1, m0);
    return m0;
}

MATRIX *MulMatrix2(MATRIX *m0, MATRIX *m1)
{
    MATRIX t = *m1;
    set_rt(m0);
    mul_rt(&t, m1);
    return m1;
}

MATRIX *CompMatrix(MATRIX *m0, MATRIX *m1, MATRIX *m2)
{
    int32_t t0 = m0->t[0], t1 = m0->t[1], t2 = m0->t[2];
    int32_t s0 = m1->t[0], s1 = m1->t[1], s2 = m1->t[2];
    set_rt(m0);
    mul_rt(m1, m2);
    /* the translation of m1 enters the GTE as 16-bit halves (lhu / lw of the low words) */
    Gte_Mtc2(GTE_VXY0, ((uint32_t)s0 & 0xFFFF) | (uint32_t)s1 << 16);
    Gte_Mtc2(GTE_VZ0, (uint32_t)s2);
    Gte_Command(GTE_CMD_MVMVA(1, 0, 0, 3, 0));
    m2->t[0] = (int32_t)Gte_Mfc2(GTE_MAC1) + t0;
    m2->t[1] = (int32_t)Gte_Mfc2(GTE_MAC2) + t1;
    m2->t[2] = (int32_t)Gte_Mfc2(GTE_MAC3) + t2;
    return m2;
}

VECTOR *ApplyMatrix(MATRIX *m, SVECTOR *v0, VECTOR *v1)
{
    set_rt(m);
    Gte_Lwc2(GTE_VXY0, &v0->vx);
    Gte_Lwc2(GTE_VZ0, &v0->vz);
    Gte_Command(GTE_CMD_MVMVA(1, 0, 0, 3, 0));
    v1->vx = (long)Gte_Mfc2(GTE_MAC1);
    v1->vy = (long)Gte_Mfc2(GTE_MAC2);
    v1->vz = (long)Gte_Mfc2(GTE_MAC3);
    return v1;
}

SVECTOR *ApplyMatrixSV(MATRIX *m, SVECTOR *v0, SVECTOR *v1)
{
    set_rt(m);
    Gte_Lwc2(GTE_VXY0, &v0->vx);
    Gte_Lwc2(GTE_VZ0, &v0->vz);
    Gte_Command(GTE_CMD_MVMVA(1, 0, 0, 3, 0));
    v1->vx = (short)Gte_Mfc2(GTE_IR1);
    v1->vy = (short)Gte_Mfc2(GTE_IR2);
    v1->vz = (short)Gte_Mfc2(GTE_IR3);
    return v1;
}

/* One component of a long vector split for the LV products: high part (bits 15 up) and low 15
 * bits, both carrying the sign. */
static void split15(int32_t v, int32_t *hi, int32_t *lo)
{
    if (v < 0) {
        uint32_t n = 0u - (uint32_t)v;
        *hi = -(int32_t)((int32_t)n >> 15);
        *lo = -(int32_t)(n & 0x7FFF);
    } else {
        *hi = v >> 15;
        *lo = v & 0x7FFF;
    }
}

/* Retail: negate, shift by 3, negate back for negative values (the same bits in 32 bits). */
static int32_t times8(int32_t v) { return (int32_t)((uint32_t)v << 3); }

VECTOR *ApplyMatrixLV(MATRIX *m, VECTOR *v0, VECTOR *v1)
{
    int32_t hx, hy, hz, lx, ly, lz, mx, my, mz;
    set_rt(m);
    split15(v0->vx, &hx, &lx);
    split15(v0->vy, &hy, &ly);
    split15(v0->vz, &hz, &lz);
    Gte_Mtc2(GTE_IR1, (uint32_t)hx);
    Gte_Mtc2(GTE_IR2, (uint32_t)hy);
    Gte_Mtc2(GTE_IR3, (uint32_t)hz);
    Gte_Command(GTE_CMD_MVMVA(0, 0, 3, 3, 0));
    mx = (int32_t)Gte_Mfc2(GTE_MAC1);
    my = (int32_t)Gte_Mfc2(GTE_MAC2);
    mz = (int32_t)Gte_Mfc2(GTE_MAC3);
    Gte_Mtc2(GTE_IR1, (uint32_t)lx);
    Gte_Mtc2(GTE_IR2, (uint32_t)ly);
    Gte_Mtc2(GTE_IR3, (uint32_t)lz);
    Gte_Command(GTE_CMD_MVMVA(1, 0, 3, 3, 0));
    v1->vx = (long)(Gte_Mfc2(GTE_MAC1) + (uint32_t)times8(mx));
    v1->vy = (long)(Gte_Mfc2(GTE_MAC2) + (uint32_t)times8(my));
    v1->vz = (long)(Gte_Mfc2(GTE_MAC3) + (uint32_t)times8(mz));
    return v1;
}

/* The same split product with the transposed matrix, the vector in V0 (retail ApplyTransposeMatrixLV). */
VECTOR *ApplyTransposeMatrixLV(MATRIX *m, VECTOR *v0, VECTOR *v1)
{
    int32_t hx, hy, hz, lx, ly, lz, mx, my, mz;
    Gte_Ctc2(GTE_RT0 + 0, (uint16_t)m->m[0][0] | (uint32_t)(uint16_t)m->m[1][0] << 16);
    Gte_Ctc2(GTE_RT0 + 1, (uint16_t)m->m[2][0] | (uint32_t)(uint16_t)m->m[0][1] << 16);
    Gte_Ctc2(GTE_RT0 + 2, (uint16_t)m->m[1][1] | (uint32_t)(uint16_t)m->m[2][1] << 16);
    Gte_Ctc2(GTE_RT0 + 3, (uint16_t)m->m[0][2] | (uint32_t)(uint16_t)m->m[1][2] << 16);
    Gte_Ctc2(GTE_RT0 + 4, rd32(&m->m[2][2]));
    split15(v0->vx, &hx, &lx);
    split15(v0->vy, &hy, &ly);
    split15(v0->vz, &hz, &lz);
    Gte_Mtc2(GTE_VXY0, ((uint32_t)hx & 0xFFFF) | (uint32_t)hy << 16);
    Gte_Mtc2(GTE_VZ0, (uint32_t)hz);
    Gte_Command(GTE_CMD_MVMVA(0, 0, 0, 3, 0));
    mx = (int32_t)Gte_Mfc2(GTE_MAC1);
    my = (int32_t)Gte_Mfc2(GTE_MAC2);
    mz = (int32_t)Gte_Mfc2(GTE_MAC3);
    Gte_Mtc2(GTE_VXY0, ((uint32_t)lx & 0xFFFF) | (uint32_t)ly << 16);
    Gte_Mtc2(GTE_VZ0, (uint32_t)lz);
    Gte_Command(GTE_CMD_MVMVA(1, 0, 0, 3, 0));
    v1->vx = (long)(Gte_Mfc2(GTE_MAC1) + (uint32_t)times8(mx));
    v1->vy = (long)(Gte_Mfc2(GTE_MAC2) + (uint32_t)times8(my));
    v1->vz = (long)(Gte_Mfc2(GTE_MAC3) + (uint32_t)times8(mz));
    return v1;
}

MATRIX *TransposeMatrix(MATRIX *m0, MATRIX *m1)
{
    MATRIX t = *m0;
    int i, j;
    for (i = 0; i < 3; i++)
        for (j = 0; j < 3; j++) m1->m[i][j] = t.m[j][i];
    return m1;
}

MATRIX *TransMatrix(MATRIX *m, VECTOR *v)
{
    m->t[0] = v->vx;
    m->t[1] = v->vy;
    m->t[2] = v->vz;
    return m;
}

/* (m * s) >> 12 in 32 bits (retail multu, low word). */
static int32_t scale12(int16_t m, int32_t s) { return (int32_t)((uint32_t)(int32_t)m * (uint32_t)s) >> 12; }

MATRIX *ScaleMatrix(MATRIX *m, VECTOR *v)
{
    int32_t s[3] = { v->vx, v->vy, v->vz };
    int32_t r22;
    int k;
    for (k = 0; k < 8; k++) {
        int r = k / 3, c = k % 3;
        m->m[r][c] = (short)scale12(m->m[r][c], s[c]);
    }
    /* m[2][2] is stored as a whole word: the pad halfword after it gets the high bits. */
    r22 = scale12(m->m[2][2], s[2]);
    wr32(&m->m[2][2], (uint32_t)r22);
    return m;
}

/* ---- rotation matrices from angles (CPU arithmetic, retail order and rounding) ---- */

/* sin and cos of one angle from rcossin_tbl; the sine negated for a negative angle. */
static void cossin(int a, int32_t *s, int32_t *c)
{
    int i = (a < 0 ? -a : a) & 0xFFF;
    *s = a < 0 ? -Psyq_rcossin_tbl[i * 2] : Psyq_rcossin_tbl[i * 2];
    *c = Psyq_rcossin_tbl[i * 2 + 1];
}

static int32_t mul12(int32_t a, int32_t b) { return (int32_t)((uint32_t)a * (uint32_t)b) >> 12; }
static int32_t negmul12(int32_t a, int32_t b) { return (int32_t)(0u - (uint32_t)a * (uint32_t)b) >> 12; }

MATRIX *RotMatrix(SVECTOR *r, MATRIX *m)
{
    int32_t sx, cx, sy, cy, sz, cz, t;
    cossin(r->vx, &sx, &cx);
    cossin(r->vy, &sy, &cy);
    cossin(r->vz, &sz, &cz);
    m->m[0][2] = (short)sy;
    m->m[1][2] = (short)negmul12(cy, sx);
    m->m[2][2] = (short)mul12(cy, cx);
    m->m[0][0] = (short)mul12(cz, cy);
    m->m[0][1] = (short)negmul12(sz, cy);
    t = mul12(cz, -sy);
    m->m[1][0] = (short)(mul12(sz, cx) - mul12(t, sx));
    m->m[2][0] = (short)(mul12(sz, sx) + mul12(t, cx));
    t = mul12(sz, -sy);
    m->m[1][1] = (short)(mul12(cz, cx) + mul12(t, sx));
    m->m[2][1] = (short)(mul12(cz, sx) - mul12(t, cx));
    return m;
}

MATRIX *RotMatrixYXZ(SVECTOR *r, MATRIX *m)
{
    int32_t sx, cx, sy, cy, sz, cz, t;
    cossin(r->vx, &sx, &cx);
    cossin(r->vy, &sy, &cy);
    cossin(r->vz, &sz, &cz);
    m->m[1][2] = (short)-sx;
    m->m[0][2] = (short)mul12(sy, cx);
    m->m[2][2] = (short)mul12(cy, cx);
    m->m[1][0] = (short)mul12(sz, cx);
    m->m[1][1] = (short)mul12(cz, cx);
    t = mul12(sy, sx);
    m->m[0][0] = (short)(mul12(cy, cz) + mul12(t, sz));
    m->m[0][1] = (short)(-mul12(cy, sz) + mul12(t, cz));
    t = mul12(cy, sx);
    m->m[2][1] = (short)(mul12(sy, sz) + mul12(t, cz));
    m->m[2][0] = (short)(-mul12(sy, cz) + mul12(t, sz));
    return m;
}

MATRIX *RotMatrixZYX(SVECTOR *r, MATRIX *m)
{
    int32_t sx, cx, sy, cy, sz, cz, t;
    cossin(r->vx, &sx, &cx);
    cossin(r->vy, &sy, &cy);
    cossin(r->vz, &sz, &cz);
    m->m[2][0] = (short)-sy;
    m->m[2][1] = (short)mul12(sx, cy);
    m->m[2][2] = (short)mul12(cx, cy);
    m->m[0][0] = (short)mul12(cy, cz);
    m->m[1][0] = (short)mul12(sz, cy);
    t = mul12(sx, sy);
    m->m[0][1] = (short)(mul12(t, cz) - mul12(sz, cx));
    m->m[1][1] = (short)(mul12(t, sz) + mul12(cx, cz));
    t = mul12(sy, cx);
    m->m[0][2] = (short)(mul12(t, cz) + mul12(sx, sz));
    m->m[1][2] = (short)(mul12(t, sz) - mul12(sx, cz));
    return m;
}

/* ---- perspective transforms ---- */

/* The game passes NULL for outputs it does not want; retail stores to address 0 then. */
static long null_store;
#define OUT(p) ((p) != NULL ? (p) : &null_store)

long RotTransPers(SVECTOR *v0, long *sxy, long *p, long *flag)
{
    Gte_Lwc2(GTE_VXY0, &v0->vx);
    Gte_Lwc2(GTE_VZ0, &v0->vz);
    Gte_Command(GTE_CMD_RTPS);
    Gte_Swc2(GTE_SXY2, OUT(sxy));
    Gte_Swc2(GTE_IR0, OUT(p));
    *OUT(flag) = (long)Gte_Cfc2(GTE_FLAG);
    return (long)Gte_Mfc2(GTE_SZ3) >> 2;
}

static void load_v3(SVECTOR *v0, SVECTOR *v1, SVECTOR *v2)
{
    Gte_Lwc2(GTE_VXY0, &v0->vx);
    Gte_Lwc2(GTE_VZ0, &v0->vz);
    Gte_Lwc2(GTE_VXY1, &v1->vx);
    Gte_Lwc2(GTE_VZ1, &v1->vz);
    Gte_Lwc2(GTE_VXY2, &v2->vx);
    Gte_Lwc2(GTE_VZ2, &v2->vz);
}

long RotTransPers3(SVECTOR *v0, SVECTOR *v1, SVECTOR *v2, long *sxy0, long *sxy1, long *sxy2, long *p, long *flag)
{
    load_v3(v0, v1, v2);
    Gte_Command(GTE_CMD_RTPT);
    Gte_Swc2(GTE_SXY0, OUT(sxy0));
    Gte_Swc2(GTE_SXY1, OUT(sxy1));
    Gte_Swc2(GTE_SXY2, OUT(sxy2));
    Gte_Swc2(GTE_IR0, OUT(p));
    *OUT(flag) = (long)Gte_Cfc2(GTE_FLAG);
    return (long)Gte_Mfc2(GTE_SZ3) >> 2;
}

long RotTransPers4(SVECTOR *v0, SVECTOR *v1, SVECTOR *v2, SVECTOR *v3, long *sxy0, long *sxy1, long *sxy2,
                   long *sxy3, long *p, long *flag)
{
    uint32_t f;
    load_v3(v0, v1, v2);
    Gte_Command(GTE_CMD_RTPT);
    Gte_Swc2(GTE_SXY0, OUT(sxy0));
    Gte_Swc2(GTE_SXY1, OUT(sxy1));
    Gte_Swc2(GTE_SXY2, OUT(sxy2));
    f = Gte_Cfc2(GTE_FLAG);
    Gte_Lwc2(GTE_VXY0, &v3->vx);
    Gte_Lwc2(GTE_VZ0, &v3->vz);
    Gte_Command(GTE_CMD_RTPS);
    Gte_Swc2(GTE_SXY2, OUT(sxy3));
    Gte_Swc2(GTE_IR0, OUT(p));
    *OUT(flag) = (long)(Gte_Cfc2(GTE_FLAG) | f);
    return (long)Gte_Mfc2(GTE_SZ3) >> 2;
}

/* Returns the NCLIP value; the outputs are written only for a front-facing triangle (> 0). */
long RotNclip3(SVECTOR *v0, SVECTOR *v1, SVECTOR *v2, long *sxy0, long *sxy1, long *sxy2, long *p, long *otz,
               long *flag)
{
    long n;
    load_v3(v0, v1, v2);
    Gte_Command(GTE_CMD_RTPT);
    *OUT(flag) = (long)Gte_Cfc2(GTE_FLAG);
    Gte_Command(GTE_CMD_NCLIP);
    n = (long)Gte_Mfc2(GTE_MAC0);
    if (n > 0) {
        Gte_Swc2(GTE_SXY0, OUT(sxy0));
        Gte_Swc2(GTE_SXY1, OUT(sxy1));
        Gte_Swc2(GTE_SXY2, OUT(sxy2));
        Gte_Swc2(GTE_IR0, OUT(p));
        *OUT(otz) = (long)Gte_Mfc2(GTE_SZ3) >> 2;
    }
    return n;
}

/* As RotNclip3 for a quad; for a front-facing one the retail returns the OR of both flag words
 * (it reuses v0 for FLAG), else the NCLIP value. */
long RotNclip4(SVECTOR *v0, SVECTOR *v1, SVECTOR *v2, SVECTOR *v3, long *sxy0, long *sxy1, long *sxy2, long *sxy3,
               long *p, long *otz, long *flag)
{
    long n;
    uint32_t f;
    load_v3(v0, v1, v2);
    Gte_Command(GTE_CMD_RTPT);
    f = Gte_Cfc2(GTE_FLAG);
    *OUT(flag) = (long)f;
    Gte_Command(GTE_CMD_NCLIP);
    n = (long)Gte_Mfc2(GTE_MAC0);
    if (n <= 0) {
        return n;
    }
    Gte_Swc2(GTE_SXY0, OUT(sxy0));
    Gte_Swc2(GTE_SXY1, OUT(sxy1));
    Gte_Swc2(GTE_SXY2, OUT(sxy2));
    Gte_Lwc2(GTE_VXY0, &v3->vx);
    Gte_Lwc2(GTE_VZ0, &v3->vz);
    Gte_Command(GTE_CMD_RTPS);
    Gte_Swc2(GTE_SXY2, OUT(sxy3));
    Gte_Swc2(GTE_IR0, OUT(p));
    *OUT(otz) = (long)Gte_Mfc2(GTE_SZ3) >> 2;
    f |= Gte_Cfc2(GTE_FLAG);
    *OUT(flag) = (long)f;
    return (long)f;
}

/* ---- lighting ---- */

void NormalColorCol(SVECTOR *v0, CVECTOR *v1, CVECTOR *v2)
{
    Gte_Lwc2(GTE_VXY0, &v0->vx);
    Gte_Lwc2(GTE_VZ0, &v0->vz);
    Gte_Lwc2(GTE_RGBC, v1);
    Gte_Command(GTE_CMD_NCCS);
    Gte_Swc2(GTE_RGB2, v2);
}

void NormalColorCol3(SVECTOR *v0, SVECTOR *v1, SVECTOR *v2, CVECTOR *v3, CVECTOR *v4, CVECTOR *v5, CVECTOR *v6)
{
    load_v3(v0, v1, v2);
    Gte_Lwc2(GTE_RGBC, v3);
    Gte_Command(GTE_CMD_NCCT);
    Gte_Swc2(GTE_RGB0, v4);
    Gte_Swc2(GTE_RGB1, v5);
    Gte_Swc2(GTE_RGB2, v6);
}
