/* Psy-Q libcd on the game's disc image (.cue or .bin, raw 2352-byte sectors, MODE2/2352). Reads
 * are instant: CdRead copies the sectors at once and CdReadSync reports done, which is where the
 * native build's instant loading comes from. CdSearchFile walks the image's ISO 9660 directories.
 * Movies stream at the drive's own rate (CdRead2, St*, at the end). */
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <libcd.h>

#include "host.h"
#include "spu.h"
#include "xadec.h"

#define RAW_SECTOR 2352

static FILE *disc;
static int cur_lba;
static u_char cd_mode;
static CdlCB read_cb;
u_long StCdIntrFlag;

static int bcd(int v) { return ((v / 10) << 4) | (v % 10); }
static int unbcd(int v) { return (v >> 4) * 10 + (v & 15); }

/* .cue: the first FILE "<name>" line names the .bin next to it. */
static void open_disc(void)
{
    const char *path = Host_DiscPath();
    char bin[1024];
    const char *ext = strrchr(path, '.');
    if (disc != NULL) {
        return;
    }
    snprintf(bin, sizeof(bin), "%s", path);
    if (ext != NULL && (strcmp(ext, ".cue") == 0 || strcmp(ext, ".CUE") == 0)) {
        FILE *cue = fopen(path, "r");
        char line[1024];
        if (cue == NULL) {
            fprintf(stderr, "[libcd] cannot open %s\n", path);
            exit(1);
        }
        while (fgets(line, sizeof(line), cue)) {
            char *q1 = strchr(line, '"'), *q2 = q1 ? strchr(q1 + 1, '"') : NULL;
            if (strncmp(line, "FILE", 4) == 0 && q1 && q2) {
                const char *slash = strrchr(path, '/');
                const char *bslash = strrchr(path, '\\');
                int dir_len;
                if (bslash > slash) slash = bslash;
                dir_len = slash ? (int)(slash - path + 1) : 0;
                *q2 = 0;
                snprintf(bin, sizeof(bin), "%.*s%s", dir_len, path, q1 + 1);
                break;
            }
        }
        fclose(cue);
    }
    disc = fopen(bin, "rb");
    if (disc == NULL) {
        fprintf(stderr, "[libcd] cannot open the disc image %s\n", bin);
        exit(1);
    }
    printf("[libcd] disc image %s\n", bin);
}

/* 2048 data bytes of Mode 2 Form 1 sector lba (header 12 + 4, subheader 8). */
static void read_user(int lba, void *dst, int size, int offset)
{
    if (fseek(disc, (long)lba * RAW_SECTOR + offset, SEEK_SET) != 0 || fread(dst, 1, size, disc) != (size_t)size) {
        memset(dst, 0, size);
    }
}

CdlLOC *CdIntToPos(int i, CdlLOC *p)
{
    i += 150;
    p->minute = (u_char)bcd(i / 4500);
    p->second = (u_char)bcd((i / 75) % 60);
    p->sector = (u_char)bcd(i % 75);
    return p;
}

int CdPosToInt(CdlLOC *p)
{
    return (unbcd(p->minute) * 60 + unbcd(p->second)) * 75 + unbcd(p->sector) - 150;
}

/* The SPU side of retail libcd's CD_initvol, which CdReset(1) (so CdInit) ends with: the CD's audio
 * into the SPU at full volume and SPU control 0xC001 (CD audio enable), plus the main volume when
 * the SPU's current main volume is off. The game never sets the CD volume itself: the movies'
 * XA sound depends on this (startMovie calls CdInit). */
static void cd_initvol(void)
{
    if (Spu_Read16(0x1B8) == 0 && Spu_Read16(0x1BA) == 0) {
        Spu_Write16(0x180, 0x3FFF);
        Spu_Write16(0x182, 0x3FFF);
    }
    Spu_Write16(0x1B0, 0x3FFF);
    Spu_Write16(0x1B2, 0x3FFF);
    Spu_Write16(0x1AA, 0xC001);
}

int CdInit(void)
{
    open_disc();
    cd_initvol();
    return 1;
}

int CdReset(int mode)
{
    if (mode == 1) {
        cd_initvol();
    }
    return 1;
}

/* Commands: Setloc and Setmode matter; the rest (Nop, Pause, Seek ...) succeed with nothing to do. */
int CdControl(u_char com, u_char *param, u_char *result)
{
    open_disc();
    switch (com) {
    case CdlSetloc:
        cur_lba = CdPosToInt((CdlLOC *)param);
        break;
    case CdlSetmode:
        cd_mode = param[0];
        break;
    case CdlReadN:
    case CdlReadS:
    case CdlSeekL:
    case CdlSeekP:
        if (param != NULL) {
            cur_lba = CdPosToInt((CdlLOC *)param);
        }
        break;
    case CdlGetlocL:
    case CdlGetlocP:
        if (result != NULL) {
            memset(result, 0, 8);
        }
        break;
    default:
        break;
    }
    if (result != NULL && com != CdlGetlocL && com != CdlGetlocP) {
        result[0] = CdlStatStandby;
    }
    return 1;
}

int CdControlB(u_char com, u_char *param, u_char *result)
{
    return CdControl(com, param, result);
}

int CdControlF(u_char com, u_char *param)
{
    return CdControl(com, param, NULL);
}

int CdSync(int mode, u_char *result)
{
    (void)mode;
    if (result != NULL) {
        result[0] = CdlStatStandby;
    }
    return CdlComplete;
}

int CdReady(int mode, u_char *result)
{
    (void)mode;
    (void)result;
    return CdlNoIntr;
}

/* CdlModeSize1 (0x20): 2340 bytes from the sector header on; else the 2048 data bytes. */
int CdRead(int sectors, u_long *buf, int mode)
{
    u_char *dst = (u_char *)buf;
    int i;
    open_disc();
    for (i = 0; i < sectors; i++) {
        if (mode & CdlModeSize1) {
            read_user(cur_lba, dst, 2340, 12);
            dst += 2340;
        } else {
            read_user(cur_lba, dst, 2048, 24);
            dst += 2048;
        }
        cur_lba++;
    }
    if (read_cb != NULL) {
        read_cb(CdlComplete, NULL);
    }
    return 1;
}

int CdReadSync(int mode, u_char *result)
{
    (void)mode;
    if (result != NULL) {
        result[0] = CdlStatStandby;
    }
    return 0;
}

CdlCB CdReadCallback(CdlCB func)
{
    CdlCB old = read_cb;
    read_cb = func;
    return old;
}

/* ---- ISO 9660 ---- */

static uint32_t le32(const u_char *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }

/* Find `name` (one path component, without the ;1) in the directory at lba / size. */
static int find_entry(uint32_t lba, uint32_t size, const char *name, uint32_t *out_lba, uint32_t *out_size)
{
    u_char sec[2048];
    uint32_t done;
    for (done = 0; done < size; done += 2048, lba++) {
        int off = 0;
        read_user((int)lba, sec, 2048, 24);
        while (off < 2048 && sec[off] != 0) {
            int len = sec[off], nlen = sec[off + 32], i;
            const char *ename = (const char *)&sec[off + 33];
            int k = 0;
            for (i = 0; i < nlen && ename[i] != ';'; i++) {
                if (toupper((unsigned char)ename[i]) != toupper((unsigned char)name[k]) || name[k] == 0) {
                    break;
                }
                k++;
            }
            if ((i == nlen || ename[i] == ';') && name[k] == 0 && nlen > 0 && ename[0] > 1) {
                *out_lba = le32(&sec[off + 2]);
                *out_size = le32(&sec[off + 10]);
                return 1;
            }
            off += len;
        }
    }
    return 0;
}

CdlFILE *CdSearchFile(CdlFILE *fp, char *name)
{
    u_char pvd[2048];
    uint32_t lba, size;
    char part[64];
    const char *p = name;
    open_disc();
    read_user(16, pvd, 2048, 24);
    lba = le32(&pvd[156 + 2]);
    size = le32(&pvd[156 + 10]);
    while (*p == '\\' || *p == '/') p++;
    while (*p) {
        int n = 0;
        while (*p && *p != '\\' && *p != '/' && *p != ';' && n < (int)sizeof(part) - 1) part[n++] = *p++;
        part[n] = 0;
        while (*p == ';' || (*p >= '0' && *p <= '9' && p > name && p[-1] == ';')) p++;
        while (*p == '\\' || *p == '/') p++;
        if (!find_entry(lba, size, part, &lba, &size)) {
            return NULL;
        }
    }
    CdIntToPos((int)lba, &fp->pos);
    fp->size = size;
    {
        const char *base = strrchr(name, '\\');
        snprintf(fp->name, sizeof(fp->name), "%s", base ? base + 1 : name);
    }
    return fp;
}

/* ---- STR movie streaming, after the DW2 PC port's psyq/libcd.c (CC0) ----
 * CdRead2 after Setloc starts a stream timed on the VBlank clock: the drive passes 150 sectors a
 * second at double speed (75 at single), from the start. StGetNext hands out the next whole video
 * frame once the drive would have read its last chunk: each video sector's 2016 data bytes go to
 * the ring at their chunk's place (StSetRing memory; the frame starts at the ring's start and the
 * game frees it before asking again), and the first chunk's 32-byte STR header is *header. While
 * the frame is not in yet, one VBlank passes (the PS1 keeps taking interrupts while the game
 * polls) and the answer is 1; DW1 asks again. Audio sectors (XA, submode audio + real time) go to
 * the XA decoder from the VBlank (Psyq_CdVBlank), 16 sectors ahead of the drive, like the CD
 * controller's buffer, so the SPU's CD input never runs dry. */

#define STR_CHUNK 2016   /* video bytes per sector after the 32-byte STR header */
#define XA_AHEAD 16

static u_long *st_ring;
static int st_ring_bytes;
static int st_on, st_lba0, st_pos, st_rate, xa_next, st_frames;
static uint32_t st_t0;
static u_long st_header[8];

/* The subheader and data of a Mode 2 sector: file, channel, submode, coding (twice), then data. */
static void read_body(int lba, u_char *body)
{
    read_user(lba, body, 2336, 16);
}

/* Sectors the drive has passed since the stream start. */
static int st_due(void)
{
    return (int)((uint64_t)(Host_VBlankCount() - st_t0) * (unsigned)st_rate * 1001 / 60000);
}

int CdRead2(long mode)
{
    open_disc();
    st_on = st_ring != NULL;
    st_lba0 = cur_lba;
    st_pos = 0;
    st_frames = 0;
    st_rate = (mode & CdlModeSpeed) ? 150 : 75;
    st_t0 = Host_VBlankCount();
    xa_next = cur_lba;
    XaDec_Reset();
    printf("[movie] stream from lba %d (mode 0x%lX)\n", cur_lba, (unsigned long)mode);
    return 1;
}

/* The CD's VBlank step: audio sectors up to the drive position + XA_AHEAD into the XA decoder. */
void Psyq_CdVBlank(void)
{
    static u_char body[2336];
    int end;
    if (!st_on) {
        return;
    }
    end = st_lba0 + st_due() + XA_AHEAD;
    while (xa_next < end) {
        read_body(xa_next++, body);
        if ((body[2] & 0x44) == 0x44) {
            XaDec_Sector(body);
        }
    }
}

/* Reads on to the end of the next frame: 0 when one is complete, 1 when the drive is not there yet. */
static int stream_frame(void)
{
    static u_char body[2336];
    int due = st_due();
    while (st_pos < due) {
        const u_char *d = body + 8;
        int cn, cc;
        read_body(st_lba0 + st_pos++, body);
        if (body[2] & 0x04) {
            continue; /* audio */
        }
        if (d[0] != 0x60 || d[1] != 0x01 || d[2] != 0x01 || d[3] != 0x80) {
            continue; /* not an STR video sector */
        }
        cn = d[4] | d[5] << 8;
        cc = d[6] | d[7] << 8;
        if ((cn + 1) * STR_CHUNK > st_ring_bytes) {
            continue;
        }
        memcpy((u_char *)st_ring + cn * STR_CHUNK, d + 32, STR_CHUNK);
        if (cn == 0) {
            memcpy(st_header, d, sizeof(st_header));
        }
        if (cn == cc - 1) {
            if (st_frames++ % 150 == 0) {
                printf("[movie] frame %lu, %lux%lu, %d chunks, at sector %d\n", (unsigned long)st_header[2],
                       (unsigned long)(st_header[4] & 0xFFFF), (unsigned long)(st_header[4] >> 16), cc, st_pos);
            }
            return 0;
        }
    }
    return 1;
}

void StSetRing(u_long *ring_addr, u_long ring_size)
{
    st_ring = ring_addr;
    st_ring_bytes = (int)ring_size * 2048;
}

void StSetStream(u_long mode, u_long start_frame, u_long end_frame, void (*func1)(), void (*func2)())
{
    (void)mode;
    (void)start_frame;
    (void)end_frame;
    (void)func1;
    (void)func2;
}

u_long StGetNext(u_long **addr, u_long **header)
{
    if (!st_on) {
        Host_WaitVBlank();
        return 1;
    }
    if (stream_frame() != 0) {
        Host_WaitVBlank();
        return 1;
    }
    *addr = st_ring;
    *header = st_header;
    return 0;
}

u_long StFreeRing(u_long *base)
{
    (void)base;
    return 0;
}

void StUnSetRing(void)
{
    if (st_on) {
        printf("[movie] stream stopped after %d frames, %u VBlanks\n", st_frames, Host_VBlankCount() - st_t0);
        XaDec_Stop();
    }
    st_on = 0;
    st_ring = NULL;
}

/* Where to restart after a stall: 0, from the file start (DW1 then seeks to its CdlFILE). */
int StGetBackloc(CdlLOC *loc)
{
    (void)loc;
    return 0;
}

void StCdInterrupt(void)
{
}
