/* Native build: the Psy-Q GTE macros DW1 uses (inline_n.h in the decomp's include/mwcc is MWCC
 * inline assembly). Each macro does the same register moves and command as the MWCC version, on
 * the C model of the GTE in sdk/gte.c. */
#ifndef DW1_INLINE_N_H
#define DW1_INLINE_N_H

#include <stdint.h>

void Gte_Lwc2(int reg, const void *addr);
void Gte_Swc2(int reg, void *addr);
void Gte_Mtc2(int reg, uint32_t value);
uint32_t Gte_Mfc2(int reg);
void Gte_Ctc2(int reg, uint32_t value);
uint32_t Gte_Cfc2(int reg);
void Gte_Command(uint32_t op);
void Gte_SetRotMatrixWords(const void *m);
void Gte_SetTransMatrixWords(const void *m);

#define gte_ldv0(r0) (Gte_Lwc2(0, (const char *)(r0)), Gte_Lwc2(1, (const char *)(r0) + 4))
#define gte_ldv3(r0, r1, r2)                                                                    \
    (Gte_Lwc2(0, (const char *)(r0)), Gte_Lwc2(1, (const char *)(r0) + 4),                     \
     Gte_Lwc2(2, (const char *)(r1)), Gte_Lwc2(3, (const char *)(r1) + 4),                     \
     Gte_Lwc2(4, (const char *)(r2)), Gte_Lwc2(5, (const char *)(r2) + 4))
#define gte_ldlzc(r0) Gte_Mtc2(30, (uint32_t)(r0))

#define gte_rtps() Gte_Command(0x4a180001)
#define gte_rtpt() Gte_Command(0x4a280030)

#define gte_stsxy(r0) Gte_Swc2(14, (void *)(r0))
#define gte_stsxy3(r0, r1, r2) (Gte_Swc2(12, (void *)(r0)), Gte_Swc2(13, (void *)(r1)), Gte_Swc2(14, (void *)(r2)))
#define gte_stszotz(r0) (*(int32_t *)(r0) = (int32_t)Gte_Mfc2(19) >> 2)
#define gte_stlzc(r0) Gte_Swc2(31, (void *)(r0))

#define gte_SetRotMatrix(r0) Gte_SetRotMatrixWords((const void *)(r0))
#define gte_SetTransMatrix(r0) Gte_SetTransMatrixWords((const void *)(r0))

#endif /* DW1_INLINE_N_H */
