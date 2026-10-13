/* The PS1 C library pieces msvcrt lacks or does differently: the BSD byte functions, and the BIOS
 * rand() (A(2Fh): x = x * 0x41C64E6D + 0x3039, bits 16..30), which the battle effects use. The
 * BIOS seed value before any srand is not verified (0x24040001 assumed). */
#include <string.h>

#include <memory.h>

static unsigned long rand_seed = 0x24040001;

int rand(void)
{
    rand_seed = rand_seed * 0x41C64E6D + 0x3039;
    return (int)((rand_seed >> 16) & 0x7FFF);
}

void srand(unsigned int seed)
{
    rand_seed = seed;
}

void *bcopy(const void *src, void *dst, int n)
{
    memmove(dst, src, (size_t)n);
    return dst;
}

void *bzero(void *p, int n)
{
    memset(p, 0, (size_t)n);
    return p;
}

int bcmp(const void *a, const void *b, int n)
{
    return memcmp(a, b, (size_t)n);
}
