/* Native build: the host <memory.h> plus the BSD byte functions of the Psy-Q C library
 * (implemented in sdk/libc.c; msvcrt has none of them). */
#ifndef DW1_NATIVE_MEMORY_H
#define DW1_NATIVE_MEMORY_H

#include_next <memory.h>

void *bcopy(const void *src, void *dst, int n);
void *bzero(void *p, int n);
int bcmp(const void *a, const void *b, int n);

#endif /* DW1_NATIVE_MEMORY_H */
