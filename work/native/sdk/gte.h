/* C model of the PS1 GTE (COP2). Registers keep their hardware view: a write stores what the
 * register holds (16-bit registers sign or zero extended), a read returns what mfc2 / cfc2
 * would. Commands take the COP2 instruction word (sf, lm and the MVMVA fields from its bits).
 * Hardware rules from psx-spx "Geometry Transformation Engine": 44-bit MAC accumulation with
 * overflow flags, IR / colour / SZ / SXY saturation, the UNR divide, FLAG bit 31 as the error
 * summary. Started from the DW2 PC port's psyq/gte.c (CC0); the full command set is added here. */
#ifndef DW1_GTE_H
#define DW1_GTE_H

#include <stdint.h>

/* Data registers. */
enum {
    GTE_VXY0 = 0, GTE_VZ0, GTE_VXY1, GTE_VZ1, GTE_VXY2, GTE_VZ2, GTE_RGBC, GTE_OTZ,
    GTE_IR0, GTE_IR1, GTE_IR2, GTE_IR3, GTE_SXY0, GTE_SXY1, GTE_SXY2, GTE_SXYP,
    GTE_SZ0, GTE_SZ1, GTE_SZ2, GTE_SZ3, GTE_RGB0, GTE_RGB1, GTE_RGB2, GTE_RES1,
    GTE_MAC0, GTE_MAC1, GTE_MAC2, GTE_MAC3, GTE_IRGB, GTE_ORGB, GTE_LZCS, GTE_LZCR
};

/* Control registers. */
enum {
    GTE_RT0 = 0, GTE_TRX = 5, GTE_TRY, GTE_TRZ, GTE_LLM0, GTE_RBK = 13, GTE_GBK, GTE_BBK,
    GTE_LCM0, GTE_RFC = 21, GTE_GFC, GTE_BFC, GTE_OFX, GTE_OFY, GTE_H, GTE_DQA, GTE_DQB,
    GTE_ZSF3, GTE_ZSF4, GTE_FLAG
};

/* Command words as the Psy-Q macros and libgte emit them. */
#define GTE_CMD_RTPS 0x4A180001u
#define GTE_CMD_RTPT 0x4A280030u
#define GTE_CMD_NCLIP 0x4B400006u
#define GTE_CMD_AVSZ3 0x4B58002Du
#define GTE_CMD_AVSZ4 0x4B68002Eu
#define GTE_CMD_NCS 0x4AC8041Eu
#define GTE_CMD_NCT 0x4AD80420u
#define GTE_CMD_NCCS 0x4B08041Bu
#define GTE_CMD_NCCT 0x4B18043Fu
#define GTE_CMD_NCDS 0x4AE80413u
#define GTE_CMD_NCDT 0x4AF80416u
#define GTE_CMD_CC 0x4B28041Cu
#define GTE_CMD_CDP 0x4A280414u
#define GTE_CMD_DPCS 0x4A780010u
#define GTE_CMD_DPCT 0x4AF8002Au
#define GTE_CMD_INTPL 0x4A980011u
#define GTE_CMD_SQR(sf) (0x4AA00428u | ((unsigned)(sf) << 19))
#define GTE_CMD_OP(sf) (0x4B70000Cu | ((unsigned)(sf) << 19))
#define GTE_CMD_MVMVA(sf, mx, v, cv, lm) \
    (0x4A400012u | ((unsigned)(sf) << 19) | ((unsigned)(mx) << 17) | ((unsigned)(v) << 15) | \
     ((unsigned)(cv) << 13) | ((unsigned)(lm) << 10))
#define GTE_CMD_GPF(sf) (0x4B90003Du | ((unsigned)(sf) << 19))
#define GTE_CMD_GPL(sf) (0x4BA0003Eu | ((unsigned)(sf) << 19))

void Gte_Reset(void);
void Gte_Mtc2(int reg, uint32_t value);
uint32_t Gte_Mfc2(int reg);
void Gte_Ctc2(int reg, uint32_t value);
uint32_t Gte_Cfc2(int reg);
/* lwc2 / swc2: a 32-bit word between memory (any alignment) and a data register. */
void Gte_Lwc2(int reg, const void *addr);
void Gte_Swc2(int reg, void *addr);
void Gte_Command(uint32_t op);
/* gte_SetRotMatrix / gte_SetTransMatrix: the five rotation words of a MATRIX, its three translation words. */
void Gte_SetRotMatrixWords(const void *m);
void Gte_SetTransMatrixWords(const void *m);

#endif /* DW1_GTE_H */
