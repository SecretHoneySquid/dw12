/* Native build: the host <sys/types.h> plus the BSD names the Psy-Q headers expect (MinGW's
 * sys/types.h has none of them). Psy-Q long is 32 bits, as long is on 32-bit Windows. */
#ifndef DW1_NATIVE_SYS_TYPES_H
#define DW1_NATIVE_SYS_TYPES_H

#include_next <sys/types.h>

typedef unsigned char u_char;
typedef unsigned short u_short;
typedef unsigned int u_int;
typedef unsigned long u_long;

#endif /* DW1_NATIVE_SYS_TYPES_H */
