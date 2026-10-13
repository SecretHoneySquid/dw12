/* The scratchpad, and the overlay windows of the PS1 layout (native_layout.py). Ps1_Ram itself is
 * the linker section .ps1main, where every main variable sits at its PS1 address; each overlay's
 * variables sit at their PS1 offsets in their own window (.ps1<overlay>).
 *
 * The PS1 reloads an overlay's file over its area at each loadDynamicLibrary, which restores the
 * overlay's variables to their initial values. Here the windows are snapshotted before the game
 * starts and copied back when the game loads that overlay. */
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "dw1_native.h"

unsigned char Ps1_Scratchpad[PS1_SCRATCHPAD_SIZE] __attribute__((aligned(16)));

extern const struct {
    const char *name;
    unsigned char *start, *end;
} Ps1_Windows[];

static unsigned char *snapshots[32];

void Ps1_Init(void)
{
    int i;
    for (i = 0; Ps1_Windows[i].name != NULL && i < 32; i++) {
        size_t n = (size_t)(Ps1_Windows[i].end - Ps1_Windows[i].start);
        snapshots[i] = malloc(n);
        memcpy(snapshots[i], Ps1_Windows[i].start, n);
    }
}

/* file: "BTL_REL.BIN" and the like; the window is named after the part before "_REL". */
void Ps1_OverlayLoad(const char *file)
{
    char name[16];
    int i, n = 0;
    while (file[n] != '\0' && file[n] != '_' && n < 15) {
        name[n] = (char)tolower((unsigned char)file[n]);
        n++;
    }
    name[n] = '\0';
    for (i = 0; Ps1_Windows[i].name != NULL && i < 32; i++) {
        if (strcmp(Ps1_Windows[i].name, name) == 0) {
            memcpy(Ps1_Windows[i].start, snapshots[i], (size_t)(Ps1_Windows[i].end - Ps1_Windows[i].start));
            return;
        }
    }
}
