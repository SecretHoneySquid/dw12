/* Psy-Q libmcrd on raw PS1 memory card images (host/card.c). Based on the DW2 PC port's
 * psyq/libmcrd.c (CC0); MemCardGetDirentry and MemCardDeleteFile are added for DW1.
 * - Card layout (psx-spx "Memory Card Data Format"): 16 blocks of 8 KB, 64 frames of 128 bytes.
 *   Block 0: frame 0 "MC", frames 1..15 the directory (one entry per data block 1..15: 0x51 first
 *   block of a file, 0x52 middle, 0x53 last, 0xA0..0xA3 free or deleted; size at 4, next block at
 *   8 (block - 1, 0xFFFF = end), name at 0x0A, XOR check byte at 0x7F).
 * - Sync calls return their McErr result. Async calls (Exist, Accept, ReadFile, WriteFile) return
 *   1 when registered; MemCardSync(1, ...) returns 0 while one runs, 1 once with the command and
 *   result when done, -1 when nothing is registered. Work finishes on VBlanks like the PS1 card
 *   driver (one 128-byte frame per VBlank); a finished write saves the card file at once.
 * - Cards stay inserted: a missing card file is created formatted on first use. Signatures are
 *   ABI-compatible with libmcrd.h and DW1's own declarations (which return long). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "host.h"

enum { McFuncExist = 1, McFuncAccept, McFuncReadFile, McFuncWriteFile, McFuncReadData, McFuncWriteData };
enum {
    McErrNone, McErrCardNotExist, McErrCardInvalid, McErrNewCard, McErrNotFormat, McErrFileNotExist,
    McErrAlreadyExist, McErrBlockFull
};

#define CARD_SIZE 0x20000
#define BLOCK_SIZE 0x2000
#define FRAME_SIZE 0x80
#define NAME_LEN 21

int Host_CardLoad(int port, unsigned char *buf, int size);
int Host_CardStore(int port, const unsigned char *buf, int size);

struct DIRENTRY {
    char name[20];
    long attr;
    long size;
    struct DIRENTRY *next;
    long head;
    char system[4];
};

typedef struct {
    unsigned char img[CARD_SIZE];
    int state; /* 0 not loaded yet, 1 usable, -1 invalid file */
} Card;

static Card cards[2];
static int started;

static struct {
    int busy, done, cmd, result, vblanks;
    int port, write, ofs, bytes, entry;
    unsigned char *buf;
} op;

static unsigned char *frame(Card *c, int n) { return c->img + n * FRAME_SIZE; }

static void set_check(unsigned char *f)
{
    unsigned char x = 0;
    int i;
    for (i = 0; i < FRAME_SIZE - 1; i++) x ^= f[i];
    f[FRAME_SIZE - 1] = x;
}

static void format_card(Card *c)
{
    int i;
    memset(c->img, 0, CARD_SIZE);
    frame(c, 0)[0] = 'M';
    frame(c, 0)[1] = 'C';
    set_check(frame(c, 0));
    for (i = 1; i < 16; i++) {
        unsigned char *f = frame(c, i);
        f[0] = 0xA0;
        f[8] = f[9] = 0xFF;
        set_check(f);
    }
    for (i = 16; i < 36; i++) {
        unsigned char *f = frame(c, i);
        memset(f, 0xFF, 4);
        f[8] = f[9] = 0xFF;
        set_check(f);
    }
    memset(frame(c, 36), 0xFF, (63 - 36) * FRAME_SIZE);
    memcpy(frame(c, 63), frame(c, 0), FRAME_SIZE);
}

static int port_of(long chan) { return (int)((chan >> 4) & 1); }

static Card *card(int port)
{
    Card *c = &cards[port];
    if (c->state == 0) {
        int r = Host_CardLoad(port, c->img, CARD_SIZE);
        if (r > 0) {
            c->state = 1;
        } else if (r == 0) {
            format_card(c);
            c->state = 1;
            printf("[card] slot %d: new formatted card\n", port + 1);
            Host_CardStore(port, c->img, CARD_SIZE);
        } else {
            c->state = -1;
        }
    }
    return c->state > 0 ? c : NULL;
}

static int formatted(Card *c) { return c->img[0] == 'M' && c->img[1] == 'C'; }

static unsigned int rd32(const unsigned char *p) { return p[0] | p[1] << 8 | p[2] << 16 | (unsigned int)p[3] << 24; }

static int find_file(Card *c, const char *name)
{
    int i;
    for (i = 1; i < 16; i++) {
        unsigned char *f = frame(c, i);
        if (f[0] == 0x51 && strncmp((const char *)f + 0x0A, name, NAME_LEN) == 0) return i;
    }
    return 0;
}

static int card_status(long chan, Card **out)
{
    Card *c = card(port_of(chan));
    *out = c;
    if (c == NULL) return McErrCardInvalid;
    if (!formatted(c)) return McErrNotFormat;
    return McErrNone;
}

static int card_log(void)
{
    static int on = -1;
    if (on < 0) on = getenv("DW1_CARD_LOG") != NULL;
    return on;
}

static int start(int cmd, int result, int vblanks)
{
    if (card_log()) {
        printf("[card] VBlank %u: command %d (result %d)%s\n", Host_VBlankCount(), cmd, result,
               op.busy || op.done ? ": refused, one is pending" : "");
    }
    if (op.busy || op.done) return 0;
    op.busy = 1;
    op.cmd = cmd;
    op.result = result;
    op.vblanks = vblanks < 1 ? 1 : vblanks;
    op.buf = NULL;
    return 1;
}

static void transfer(Card *c, int entry, unsigned char *buf, int ofs, int bytes, int write)
{
    int e = entry, pos = 0;
    while (e >= 1 && e < 16 && bytes > 0) {
        unsigned char *data = c->img + e * BLOCK_SIZE;
        int next = frame(c, e)[8] | frame(c, e)[9] << 8;
        if (ofs < pos + BLOCK_SIZE) {
            int from = ofs - pos;
            int n = BLOCK_SIZE - from;
            if (n > bytes) n = bytes;
            if (write) memcpy(data + from, buf, (size_t)n);
            else memcpy(buf, data + from, (size_t)n);
            buf += n;
            ofs += n;
            bytes -= n;
        }
        pos += BLOCK_SIZE;
        e = next == 0xFFFF ? 0 : next + 1;
    }
}

static void finish(void)
{
    op.busy = 0;
    op.done = 1;
    if (op.buf != NULL && op.result == McErrNone) {
        Card *c = &cards[op.port];
        transfer(c, op.entry, op.buf, op.ofs, op.bytes, op.write);
        if (op.write && !Host_CardStore(op.port, c->img, CARD_SIZE)) op.result = McErrCardInvalid;
    }
}

void Psyq_CardVBlank(void)
{
    if (started && op.busy && --op.vblanks <= 0) finish();
}

long MemCardInit(long val)
{
    (void)val;
    memset(&op, 0, sizeof(op));
    return 0;
}

long MemCardStart(void)
{
    started = 1;
    return 0;
}

void MemCardStop(void) { started = 0; }
void MemCardEnd(void) {}

long MemCardExist(long chan)
{
    Card *c = card(port_of(chan));
    if (card_log()) printf("[card] VBlank %u: exist slot %d\n", Host_VBlankCount(), port_of(chan) + 1);
    return start(McFuncExist, c != NULL ? McErrNone : McErrCardInvalid, 1);
}

long MemCardAccept(long chan)
{
    Card *c;
    return start(McFuncAccept, card_status(chan, &c), 16);
}

static int file_op(int cmd, long chan, char *file, long *adrs, long ofs, long bytes, int write)
{
    Card *c;
    int st = card_status(chan, &c);
    int e = 0;
    if (st == McErrNone) {
        e = find_file(c, file);
        if (e == 0) st = McErrFileNotExist;
        else if (ofs < 0 || bytes < 0 || (unsigned int)(ofs + bytes) > rd32(frame(c, e) + 4)) {
            printf("[card] %s %s: offset 0x%lX + 0x%lX past the file\n", write ? "write" : "read", file, ofs, bytes);
            st = McErrFileNotExist;
        }
    }
    if (!start(cmd, st, (int)((bytes + FRAME_SIZE - 1) / FRAME_SIZE))) return 0;
    if (st == McErrNone) {
        op.port = port_of(chan);
        op.write = write;
        op.ofs = (int)ofs;
        op.bytes = (int)bytes;
        op.entry = e;
        op.buf = (unsigned char *)adrs;
        printf("[card] slot %d: %s %s, 0x%lX bytes at 0x%lX\n", op.port + 1, write ? "write" : "read", file, bytes, ofs);
    }
    return 1;
}

long MemCardReadFile(long chan, char *file, long *adrs, long ofs, long bytes)
{
    return file_op(McFuncReadFile, chan, file, adrs, ofs, bytes, 0);
}

long MemCardWriteFile(long chan, char *file, long *adrs, long ofs, long bytes)
{
    return file_op(McFuncWriteFile, chan, file, adrs, ofs, bytes, 1);
}

long MemCardSync(long mode, unsigned long *cmds, unsigned long *rslt)
{
    if (!op.busy && !op.done) return -1;
    if (op.busy) {
        if (mode != 0) return 0;
        finish(); /* mode 0 waits: finish now */
    }
    op.done = 0;
    if (cmds != NULL) *cmds = (unsigned long)op.cmd;
    if (rslt != NULL) *rslt = (unsigned long)op.result;
    if (card_log()) printf("[card] VBlank %u: sync -> command %d, result %d\n", Host_VBlankCount(), op.cmd, op.result);
    return 1;
}

long MemCardCreateFile(long chan, char *file, long blocks)
{
    Card *c;
    int st = card_status(chan, &c);
    int i, n = 0, prev = 0;
    if (st != McErrNone) return st;
    if (find_file(c, file)) return McErrAlreadyExist;
    for (i = 1; i < 16; i++) n += (frame(c, i)[0] & 0xF0) == 0xA0;
    if (blocks < 1 || n < blocks) return McErrBlockFull;
    n = 0;
    for (i = 1; i < 16 && n < blocks; i++) {
        unsigned char *f = frame(c, i);
        if ((f[0] & 0xF0) != 0xA0) continue;
        memset(f, 0, FRAME_SIZE);
        if (n == 0) {
            unsigned int size = (unsigned int)blocks * BLOCK_SIZE;
            f[0] = 0x51;
            f[4] = (unsigned char)size;
            f[5] = (unsigned char)(size >> 8);
            f[6] = (unsigned char)(size >> 16);
            strncpy((char *)f + 0x0A, file, NAME_LEN - 1);
        } else {
            unsigned char *p = frame(c, prev);
            f[0] = n == blocks - 1 ? 0x53 : 0x52;
            p[8] = (unsigned char)(i - 1);
            p[9] = 0;
            set_check(p);
        }
        f[8] = f[9] = 0xFF;
        set_check(f);
        prev = i;
        n++;
    }
    printf("[card] slot %d: created %s (%ld blocks)\n", port_of(chan) + 1, file, blocks);
    return Host_CardStore(port_of(chan), c->img, CARD_SIZE) ? McErrNone : McErrCardInvalid;
}

long MemCardDeleteFile(long chan, char *file)
{
    Card *c;
    int st = card_status(chan, &c);
    int e;
    if (st != McErrNone) return st;
    e = find_file(c, file);
    if (e == 0) return McErrFileNotExist;
    while (e >= 1 && e < 16) {
        unsigned char *f = frame(c, e);
        int next = f[8] | f[9] << 8;
        f[0] = (unsigned char)(f[0] == 0x51 ? 0xA1 : f[0] == 0x52 ? 0xA2 : 0xA3);
        set_check(f);
        e = next == 0xFFFF ? 0 : next + 1;
    }
    printf("[card] slot %d: deleted %s\n", port_of(chan) + 1, file);
    return Host_CardStore(port_of(chan), c->img, CARD_SIZE) ? McErrNone : McErrCardInvalid;
}

long MemCardFormat(long chan)
{
    Card *c = card(port_of(chan));
    if (c == NULL) return McErrCardInvalid;
    format_card(c);
    printf("[card] slot %d: formatted\n", port_of(chan) + 1);
    return Host_CardStore(port_of(chan), c->img, CARD_SIZE) ? McErrNone : McErrCardInvalid;
}

/* BIOS name pattern: '?' matches one character, '*' the rest. */
static int name_match(const char *pat, const char *name)
{
    int i;
    for (i = 0; i < NAME_LEN - 1; i++) {
        if (pat[i] == '*') return 1;
        if (pat[i] == '\0' || name[i] == '\0') return pat[i] == name[i];
        if (pat[i] != '?' && pat[i] != name[i]) return 0;
    }
    return 1;
}

long MemCardGetDirentry(long chan, char *name, struct DIRENTRY *dir, long *files, long ofs, long max)
{
    Card *c;
    int st = card_status(chan, &c);
    long n = 0, k = 0;
    int i;
    if (files != NULL) *files = 0;
    if (st != McErrNone) return st;
    for (i = 1; i < 16; i++) {
        unsigned char *f = frame(c, i);
        if (f[0] != 0x51 || !name_match(name, (const char *)f + 0x0A)) continue;
        if (k++ < ofs) continue;
        if (n >= max) break;
        memset(&dir[n], 0, sizeof(dir[n]));
        memcpy(dir[n].name, f + 0x0A, sizeof(dir[n].name) - 1);
        dir[n].attr = 0x51;
        dir[n].size = (long)rd32(f + 4);
        dir[n].head = i;
        n++;
    }
    if (files != NULL) *files = n;
    return McErrNone;
}
