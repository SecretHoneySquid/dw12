/* Native build: the decomp's Psy-Q libetc.h (found later on the include path), with the
 * scratchpad (the 1 KB data cache at 0x1F800000 on the PS1) moved to a native array. */
#ifndef DW1_NATIVE_LIBETC_H
#define DW1_NATIVE_LIBETC_H

#include_next <libetc.h>
#include "dw1_native.h"

#undef getScratchAddr
#define getScratchAddr(offset) ((u_long *)(Ps1_Scratchpad + (offset) * 4))

#endif /* DW1_NATIVE_LIBETC_H */
