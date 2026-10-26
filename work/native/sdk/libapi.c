/* Psy-Q libapi / BIOS pieces DW1 uses: the third heap (InitHeap3 / malloc3 / free3) and the BIOS
 * kernel calls that have nothing to do on a PC. The heap is first-fit with coalescing in the area
 * the game gives InitHeap3 (inside Ps1_Ram, about 172 KB); block placement differs from the retail allocator,
 * which the game does not depend on (it only keeps the pointers).
 *
 * Overflow room: when that area has no block big enough, malloc3 takes one from a native room of NATIVE_HEAP_ROOM
 * bytes instead of failing (the game would call handleNullModel, which does nothing, and read the model file to
 * NULL). The mod's big Digimon can then load as NPCs and enemies (Diaboromon's MMD is 150 KB, Infermon's 266 KB;
 * five NPC models share the heap). The PS1 area is always tried first, so the vanilla game's blocks stay where they
 * were. The room is reserved at start-up just above the exe's 16 MB window (NATIVE_HEAP_AT; the image fills 15.5 MB
 * of the window, so a static array would not fit), so its pointers keep the PS1's sign. Outside the window is fine
 * for heap blocks: every malloc3 in the game (model.c, std_setup.c) holds a Digimon or item model (MMD / TMD and
 * animation data), an entity's bone data, the arena model or the texture staging buffer; they are read by the CPU,
 * GsMapModelingData / GsSortObject4 and LoadImage (which takes any pointer above 8 MB as it is), never linked into
 * a GPU packet chain (24-bit links, PS1_LINK_PTR) or handed to the sound library (whose DMA masks addresses). */
#include <stdio.h>
#include <string.h>

#include <malloc.h>

#include "dw1_native.h"

/* KERNEL32's VirtualAlloc, declared here: <windows.h> would clash with the PS1 kernel's EnterCriticalSection below. */
#define MEM_COMMIT 0x1000u
#define MEM_RESERVE 0x2000u
#define MEM_TOP_DOWN 0x100000u
#define PAGE_READWRITE 0x04u
__declspec(dllimport) void *__stdcall VirtualAlloc(void *address, unsigned long size, unsigned long type,
                                                   unsigned long protect);

#define NATIVE_HEAP_ROOM 0x400000u   /* 4 MB */
#define NATIVE_HEAP_AT 0x81000000u   /* right after the 16 MB window that holds the exe */
#define OVERFLOW_LOG_SIZE 0x8000u    /* blocks this big that land in the room are logged (models) */

typedef struct Block {
    uint32_t size; /* bytes after the header */
    uint32_t used;
    struct Block *next;
    uint32_t pad;
} Block;

typedef struct Region {
    Block *first;
    uint8_t *start, *end;
} Region;

static Region ps1_heap;      /* the area InitHeap3 gets, inside Ps1_Ram */
static Region native_room;   /* the overflow room */
static int overflow_logged;

static void region_init(Region *r, void *head, size_t size)
{
    r->first = (Block *)(((uintptr_t)head + 15) & ~(uintptr_t)15);
    r->start = (uint8_t *)r->first;
    r->end = (uint8_t *)head + size;
    r->first->size = (uint32_t)(r->end - (uint8_t *)r->first - sizeof(Block));
    r->first->used = 0;
    r->first->next = NULL;
}

static void *region_alloc(Region *r, size_t size)
{
    Block *b;
    for (b = r->first; b != NULL; b = b->next) {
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
    return NULL;
}

/* 1 when p was a block of r (now free), 0 when it is not r's. */
static int region_free(Region *r, void *p)
{
    Block *b, *prev = NULL;
    if (r->first == NULL || (uint8_t *)p < r->start || (uint8_t *)p >= r->end) {
        return 0;
    }
    for (b = r->first; b != NULL; prev = b, b = b->next) {
        if (b + 1 == (Block *)p) {
            break;
        }
    }
    if (b == NULL) {
        return 0;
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
    return 1;
}

static uint32_t region_in_use(const Region *r)
{
    const Block *b;
    uint32_t n = 0;
    for (b = r->first; b != NULL; b = b->next) {
        if (b->used) {
            n += b->size;
        }
    }
    return n;
}

void InitHeap3(unsigned long *head, unsigned long size)
{
    static void *room;
    region_init(&ps1_heap, head, size);
    printf("[libapi] heap 0x%X bytes at Ps1_Ram + 0x%X\n", (unsigned)ps1_heap.first->size,
           (unsigned)((uint8_t *)ps1_heap.first - Ps1_Ram));
    if (room == NULL) {
        room = VirtualAlloc((void *)(uintptr_t)NATIVE_HEAP_AT, NATIVE_HEAP_ROOM, MEM_RESERVE | MEM_COMMIT,
                            PAGE_READWRITE);
        if (room == NULL) {   /* taken: anywhere, from the top (a large-address-aware exe: above 2 GB) */
            room = VirtualAlloc(NULL, NATIVE_HEAP_ROOM, MEM_RESERVE | MEM_COMMIT | MEM_TOP_DOWN, PAGE_READWRITE);
        }
        if (room == NULL) {
            printf("[libapi] no overflow room (VirtualAlloc failed): the heap is the PS1's only\n");
            return;
        }
        printf("[libapi] heap overflow room 0x%X bytes at %p\n", NATIVE_HEAP_ROOM, room);
    }
    region_init(&native_room, room, NATIVE_HEAP_ROOM);   /* a new heap: the room starts empty too */
    overflow_logged = 0;
}

void *malloc3(size_t size)
{
    void *p;
    size = (size + 15) & ~(size_t)15;
    p = region_alloc(&ps1_heap, size);
    if (p != NULL) {
        return p;
    }
    if (native_room.first != NULL) {
        p = region_alloc(&native_room, size);
        if (p != NULL) {
            if (!overflow_logged || size >= OVERFLOW_LOG_SIZE) {
                printf("[libapi] malloc3(%u): PS1 heap full (0x%X in use), from the overflow room at %p "
                       "(0x%X in use there)\n", (unsigned)size, (unsigned)region_in_use(&ps1_heap), p,
                       (unsigned)region_in_use(&native_room));
                overflow_logged = 1;
            }
            return p;
        }
    }
    printf("[libapi] malloc3(%u): out of heap\n", (unsigned)size);
    return NULL;
}

void free3(void *p)
{
    if (p == NULL) {
        return;
    }
    if (!region_free(&ps1_heap, p) && !region_free(&native_room, p)) {
        printf("[libapi] free3(%p): not a heap block\n", p);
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
