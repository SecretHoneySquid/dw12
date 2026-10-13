/* Native build: the host <malloc.h> plus the Psy-Q heap functions (Psy-Q malloc.h declares them;
 * DW1 uses the third heap, InitHeap3 / malloc3 / free3, implemented in sdk/libapi.c). */
#ifndef DW1_NATIVE_MALLOC_H
#define DW1_NATIVE_MALLOC_H

#include_next <malloc.h>
#include <stddef.h>

void InitHeap3(unsigned long *head, unsigned long size);
void free3(void *p);
void *malloc3(size_t size);
void *calloc3(size_t n, size_t size);
void *realloc3(void *p, size_t size);

#endif /* DW1_NATIVE_MALLOC_H */
