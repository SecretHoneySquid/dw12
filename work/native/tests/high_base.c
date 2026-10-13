/* Checks that Windows loads a 32-bit large-address-aware exe at an image base above 2 GB (so the
 * native game's pointers have the PS1's high bit set). Build and run: see work/NATIVE_PORT_PLAN.md. */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>

static unsigned char big[0x200000];

int main(void)
{
    void *heap = malloc(16);
    printf("main %p, global %p, heap %p, stack %p\n", (void *)main, (void *)big, heap, (void *)&heap);
    printf("global as int32: %ld (negative like a PS1 pointer: %s)\n", (long)(int32_t)(uintptr_t)big,
           (int32_t)(uintptr_t)big < 0 ? "yes" : "no");
    return 0;
}
