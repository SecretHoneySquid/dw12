/* Native build: the decomp's Psy-Q libgpu.h (found later on the include path), with the one macro
 * that hard-codes a PS1 address redone for the native memory window (dw1_native.h). */
#ifndef DW1_NATIVE_LIBGPU_H
#define DW1_NATIVE_LIBGPU_H

#include_next <libgpu.h>
#include "dw1_native.h"

/* The 24-bit link plus KSEG0 on the PS1; the 16 MB window of the native globals here. */
#undef nextPrim
#define nextPrim(p) PS1_LINK_PTR(((P_TAG *)(p))->addr)

#endif /* DW1_NATIVE_LIBGPU_H */
