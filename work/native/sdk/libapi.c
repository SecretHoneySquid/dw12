/* Psy-Q libapi / BIOS pieces DW1 uses: the third heap (InitHeap3 / malloc3 / free3) and the BIOS
 * kernel calls that have nothing to do on a PC. The heap is first-fit with coalescing in the area
 * the game gives InitHeap3 (inside Ps1_Ram); block placement differs from the retail allocator,
 * which the game does not depend on (it only keeps the pointers). */
#include <stdio.h>
#include <string.h>

#include <malloc.h>

#include "dw1_native.h"

typedef struct Block {
    uint32_t size; /* bytes after the header */
    uint32_t used;
    struct Block *next;
    uint32_t pad;
} Block;

static Block *heap;
static uint8_t *heap_end;

void InitHeap3(unsigned long *head, unsigned long size)
{
    heap = (Block *)(((uintptr_t)head + 15) & ~(uintptr_t)15);
    heap_end = (uint8_t *)head + size;
    heap->size = (uint32_t)(heap_end - (uint8_t *)heap - sizeof(Block));
    heap->used = 0;
    heap->next = NULL;
    printf("[libapi] heap 0x%X bytes at Ps1_Ram + 0x%X\n", (unsigned)heap->size,
           (unsigned)((uint8_t *)heap - Ps1_Ram));
}

void *malloc3(size_t size)
{
    Block *b;
    size = (size + 15) & ~(size_t)15;
    for (b = heap; b != NULL; b = b->next) {
        if (!b->used && b->size >= size) {
            if (b->size >= size + sizeof(Block) + 16) {
                Block *rest = (Block *)((uint8_t *)(b + 1) + size);
                rest->size = (uint32_t)(b->size - size - sizeof(Block));
                rest->used = 0;
                rest->next = b->next;
                b->next = rest;
                b->size = (uint32_t)size;
            }
            b->used = 1;
            return b + 1;
        }
    }
    printf("[libapi] malloc3(%u): out of heap\n", (unsigned)size);
    return NULL;
}

void free3(void *p)
{
    Block *b, *prev = NULL;
    if (p == NULL) {
        return;
    }
    for (b = heap; b != NULL; prev = b, b = b->next) {
        if (b + 1 == (Block *)p) {
            break;
        }
    }
    if (b == NULL) {
        printf("[libapi] free3(%p): not a heap block\n", p);
        return;
    }
    b->used = 0;
    if (b->next != NULL && !b->next->used) {
        b->size += (uint32_t)sizeof(Block) + b->next->size;
        b->next = b->next->next;
    }
    if (prev != NULL && !prev->used) {
        prev->size += (uint32_t)sizeof(Block) + b->size;
        prev->next = b->next;
    }
}

void *calloc3(size_t n, size_t size)
{
    void *p = malloc3(n * size);
    if (p != NULL) {
        memset(p, 0, n * size);
    }
    return p;
}

void *realloc3(void *p, size_t size)
{
    Block *b;
    void *q;
    if (p == NULL) {
        return malloc3(size);
    }
    b = (Block *)p - 1;
    if (b->size >= size) {
        return p;
    }
    q = malloc3(size);
    if (q != NULL) {
        memcpy(q, p, b->size);
        free3(p);
    }
    return q;
}

/* ---- kernel calls with nothing to do on a PC ---- */

int EnterCriticalSection(void) { return 1; }
void ExitCriticalSection(void) {}
void FlushCache(void) {}
