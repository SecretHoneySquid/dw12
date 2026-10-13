/* Memory card image files: one raw 128 KB PS1 card image per slot, card1.mcd and card2.mcd (the
 * raw .mcd format of PCSX-Redux and DuckStation, so an emulator card copied in works as is), in
 * %APPDATA%\DW1-Native\saves\ (or --save-dir). Writes go to a temporary file that then replaces
 * the card, so a crash never leaves half a card. Based on the DW2 PC port's host/card.c (CC0). */
#include <stdio.h>
#include <string.h>
#include <windows.h>

#include <SDL3/SDL.h>

#include "host.h"

static char dir[1024];

static const char *card_dir(void)
{
    if (dir[0] == '\0') {
        if (Host_SaveDir() != NULL) {
            snprintf(dir, sizeof(dir), "%s\\", Host_SaveDir());
        } else {
            char *pref = SDL_GetPrefPath("", "DW1-Native");
            if (pref != NULL) {
                snprintf(dir, sizeof(dir), "%ssaves\\", pref);
                SDL_free(pref);
            } else {
                snprintf(dir, sizeof(dir), "saves\\");
            }
        }
        CreateDirectoryA(dir, NULL);
    }
    return dir;
}

int Host_CardLoad(int port, unsigned char *buf, int size)
{
    char path[1100];
    FILE *f;
    long n;
    snprintf(path, sizeof(path), "%scard%d.mcd", card_dir(), port + 1);
    f = fopen(path, "rb");
    if (f == NULL) {
        printf("[card] slot %d: no card file %s\n", port + 1, path);
        return 0;
    }
    fseek(f, 0, SEEK_END);
    n = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (n != size || fread(buf, 1, (size_t)size, f) != (size_t)size) {
        printf("[card] slot %d: %s is %ld bytes, a raw card image has %d\n", port + 1, path, n, size);
        fclose(f);
        return -1;
    }
    fclose(f);
    printf("[card] slot %d: %s loaded\n", port + 1, path);
    return 1;
}

int Host_CardStore(int port, const unsigned char *buf, int size)
{
    char path[1100], tmp[1110];
    FILE *f;
    int ok;
    snprintf(path, sizeof(path), "%scard%d.mcd", card_dir(), port + 1);
    snprintf(tmp, sizeof(tmp), "%s.tmp", path);
    f = fopen(tmp, "wb");
    if (f == NULL) {
        printf("[card] slot %d: cannot write %s\n", port + 1, tmp);
        return 0;
    }
    ok = fwrite(buf, 1, (size_t)size, f) == (size_t)size;
    ok = fflush(f) == 0 && ok;
    ok = fclose(f) == 0 && ok;
    if (ok && !MoveFileExA(tmp, path, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        printf("[card] slot %d: cannot replace %s\n", port + 1, path);
        ok = 0;
    }
    if (!ok) {
        DeleteFileA(tmp);
    } else {
        printf("[card] slot %d: %s written\n", port + 1, path);
    }
    return ok;
}
