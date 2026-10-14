/* Test hooks of the native DW1 build: PNG screenshots of the display area at chosen VBlanks, a
 * VBlank limit, and scripted pad input, so runs can be checked without watching the window.
 *   --shot N[,N...]       save shot_<N>.png at VBlank N (to --shot-dir, default .)
 *   --shot-every N        save one every N VBlanks
 *   --dump-vram N         save the 1x VRAM at VBlank N (vram_<N>.bin: 1024 x 512 16-bit words, to --shot-dir)
 *   --menu N:KEYS         at VBlank N, press KEYS in the test menu (SDL key names, commas, Shift- prefix; F1
 *                         opens it) and save the window as menu_<N>.png (960 x 720, the menu over the picture)
 *   --quit-at N           exit at VBlank N
 *   --press N:BUTTONS:LEN hold BUTTONS (start, cross, circle, square, triangle, up, down, left, right,
 *                         l1, r1, l2, r2, select; joined with +) from VBlank N for LEN VBlanks
 *   --press2 N:BUTTONS:LEN  the same on controller 2 (Battle Mode's second player)
 *   --seek N:SLOT:LEN     from VBlank N for LEN VBlanks, walk the Tamer to entity SLOT and tap Cross
 *   --warp N:SCREEN:EXIT  from VBlank N, as soon as the Tamer walks freely, go to SCREEN by EXIT
 *   --give N:ITEM:COUNT   at VBlank N, put COUNT of item ITEM (0x47: Grey Claws) in the inventory
 *   --time N:HH:MM        from VBlank N, once the Tamer walks freely, set the clock (earlier = next day)
 *   --dump-tiles N        at VBlank N, list the map's trigger tiles (value, count, centre)
 *   --trigger N:ID        at VBlank N, set story trigger ID (45: has the Old Rod)
 *   --pstat N:ID:VALUE    at VBlank N, set script variable ID (0x71 = 1: curling paid for)
 *   --lifetime N:HOURS    at VBlank N, set the partner's remaining lifetime (0: dies of old age)
 *   --partner N:STATE     from VBlank N, once the Tamer walks freely, start what the Triangle menu would
 *                         (partnerSetState: 4 scold, 15 praise)
 *   --evolve N:TYPE       from VBlank N, once the Tamer walks freely, evolve the partner into TYPE
 *   --section N:SECTION   from VBlank N, once the Tamer walks freely, run SECTION of the map's script
 *   --seek-tile N:LO:HI:LEN  from VBlank N for LEN VBlanks, walk onto the nearest tile whose trigger
 *                         is LO..HI (80..109: press Cross there, 110..119: exits) and tap Cross
 *   --log-pos N           log the screen and the entity positions every N VBlanks
 *   --monkey SEED:N       from VBlank N, random play: held directions, Cross taps, now and then the
 *                         menu (Triangle) and Circle, rarely Start (crash hunting)
 *   --warp-every N        every N VBlanks, warp to a random screen that has a map file
 *   --hd N                draw at N times the PS1 resolution (gpu_hd.h; shots at that size too)
 *   --threads N           HD drawing threads (default: the CPU's cores, at most 8) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gpu.h"
#include "gpu_hd.h"
#include "host.h"

#define MAX_SHOTS 256
#define MAX_PRESSES 1024

static unsigned shots[MAX_SHOTS], n_shots, shot_every, quit_at, log_pos;
static unsigned vram_dumps[16], n_vram_dumps;
static struct {
    unsigned at;
    char keys[200];
} menus[16];
static unsigned n_menus;
static unsigned seek_at, seek_len, tile_at, tile_len;
static int seek_slot = -1, tile_lo, tile_hi = -1;
static struct {
    unsigned at;
    int screen, exit, done;
} warps[MAX_SHOTS];
static unsigned n_warps;
static struct {
    unsigned at;
    int item, count;
} gives[MAX_SHOTS];
static unsigned n_gives;
static unsigned monkey_at, monkey_on, warp_every;
static uint32_t rng = 1;

static uint32_t next_rand(void)
{
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}

/* Random play: a direction held for 0.5 to 2 s (or none), Cross tapped often, Triangle and Circle
 * now and then, Start rarely. */
static uint16_t monkey_buttons(unsigned v)
{
    static const uint16_t dirs[9] = { 0, 1 << 12, 1 << 13, 1 << 14, 1 << 15, (1 << 12) | (1 << 13),
                                      (1 << 13) | (1 << 14), (1 << 14) | (1 << 15), (1 << 15) | (1 << 12) };
    static unsigned until;
    static uint16_t held, tap;
    static unsigned tap_until;
    uint16_t bits;
    if (v >= until) {
        held = dirs[next_rand() % 9];
        until = v + 30 + next_rand() % 90;
    }
    if (v >= tap_until) {
        uint32_t r = next_rand() % 100;
        tap = r < 45 ? 1 << 6 : r < 55 ? 1 << 5 : r < 60 ? 1 << 4 : r < 61 ? 1 << 11 : 0;
        tap_until = v + 8 + next_rand() % 40;
    }
    bits = held;
    if (tap_until - v > 4) bits |= tap; /* release for the last frames so the next tap is an edge */
    return bits;
}

/* Screens with a map file (map_list.py: 50, 61, 239..246 and 250..252 have none), without 238 (TOPN01,
 * an event screen: its script names a speaker that is only there during the event, and the retail
 * getSpeakerName then reads text as a pointer, as the PS1 would; NATIVE_PORT_PLAN.md). */
static int random_screen(void)
{
    for (;;) {
        int s = (int)(next_rand() % 255);
        if (s != 50 && s != 61 && s != 238 && !(s >= 239 && s <= 246) && !(s >= 250 && s <= 252)) return s;
    }
}
/* work/native/game/test_hooks_game.c */
void Game_LogPosition(unsigned vblank);
uint16_t Game_SeekButtons(int slot, unsigned vblank);
int Game_Warp(int screen, int exit);
int Game_GiveItem(int item, int count);
int Game_SetTime(int hour, int minute);
void Game_DumpTiles(void);
static unsigned dump_tiles_at[8], n_dump_tiles;
void Game_SetTrigger(int trigger);
static struct {
    unsigned at;
    int trigger;
} triggers[16];
static unsigned n_triggers;
void Game_SetPStat(int id, int value);
void Game_SetLifetime(int hours);
int Game_PartnerState(int state);
int Game_Evolve(int type);
static struct {
    unsigned at;
    int state, done, evolve; /* evolve: state is a type to evolve into (--evolve) */
} partner_states[16];
static unsigned n_partner_states;
static unsigned lifetime_at;
static int lifetime_hours = -1;
int Game_RunSection(int section);
static unsigned section_at;
static int section_id = -1;
static struct {
    unsigned at;
    int id, value;
} pstats[16];
static unsigned n_pstats;
static struct {
    unsigned at;
    int hour, minute, done;
} times[8];
static unsigned n_times;
uint16_t Game_SeekTileButtons(int lo, int hi, unsigned vblank);
static const char *shot_dir = ".";
static struct {
    unsigned at, len;
    uint16_t bits;
    int port;
} presses[MAX_PRESSES];
static unsigned n_presses;

static uint16_t parse_buttons(const char *s)
{
    static const struct {
        const char *name;
        uint16_t bit;
    } names[] = {
        { "l2", 1 << 0 }, { "r2", 1 << 1 }, { "l1", 1 << 2 }, { "r1", 1 << 3 },
        { "triangle", 1 << 4 }, { "circle", 1 << 5 }, { "cross", 1 << 6 }, { "square", 1 << 7 },
        { "select", 1 << 8 }, { "start", 1 << 11 },
        { "up", 1 << 12 }, { "right", 1 << 13 }, { "down", 1 << 14 }, { "left", 1 << 15 },
    };
    uint16_t bits = 0;
    char buf[128], *tok, *save = NULL;
    snprintf(buf, sizeof(buf), "%s", s);
    for (tok = strtok_r(buf, "+", &save); tok; tok = strtok_r(NULL, "+", &save)) {
        size_t i;
        for (i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
            if (strcmp(tok, names[i].name) == 0) bits |= names[i].bit;
        }
    }
    return bits;
}

/* Returns 1 when argv[*i] was a test option (and consumes its value). */
int Host_TestOption(int argc, char **argv, int *i)
{
    const char *a = argv[*i];
    if (*i + 1 >= argc) return 0;
    if (strcmp(a, "--shot") == 0) {
        char buf[4096], *tok, *save = NULL;
        snprintf(buf, sizeof(buf), "%s", argv[++*i]);
        for (tok = strtok_r(buf, ",", &save); tok && n_shots < MAX_SHOTS; tok = strtok_r(NULL, ",", &save)) {
            shots[n_shots++] = (unsigned)strtoul(tok, NULL, 0);
        }
        return 1;
    }
    if (strcmp(a, "--shot-every") == 0) { shot_every = (unsigned)strtoul(argv[++*i], NULL, 0); return 1; }
    if (strcmp(a, "--menu") == 0) {
        char *colon;
        const char *arg = argv[++*i];
        if (n_menus < 16 && (colon = strchr(arg, ':')) != NULL) {
            menus[n_menus].at = (unsigned)strtoul(arg, NULL, 0);
            snprintf(menus[n_menus].keys, sizeof(menus[n_menus].keys), "%s", colon + 1);
            n_menus++;
        }
        return 1;
    }
    if (strcmp(a, "--dump-vram") == 0) {
        if (n_vram_dumps < 16) vram_dumps[n_vram_dumps++] = (unsigned)strtoul(argv[++*i], NULL, 0);
        else ++*i;
        return 1;
    }
    if (strcmp(a, "--shot-dir") == 0) { shot_dir = argv[++*i]; return 1; }
    if (strcmp(a, "--hd") == 0) { GpuHd_SetScale(atoi(argv[++*i])); return 1; }
    if (strcmp(a, "--threads") == 0) { GpuHd_SetThreads(atoi(argv[++*i])); return 1; }
    if (strcmp(a, "--backgrounds") == 0) { /* upscaled, smooth or sharp */
        GpuHd_SetSmoothMaps(strcmp(argv[++*i], "sharp") != 0);
        GpuHd_SetArt(strcmp(argv[*i], "upscaled") == 0);
        return 1;
    }
    if (strcmp(a, "--quit-at") == 0) { quit_at = (unsigned)strtoul(argv[++*i], NULL, 0); return 1; }
    if (strcmp(a, "--log-pos") == 0) { log_pos = (unsigned)strtoul(argv[++*i], NULL, 0); return 1; }
    if (strcmp(a, "--warp") == 0) {
        unsigned at = 0;
        int screen = 0, exit = 0;
        if (sscanf(argv[++*i], "%u:%d:%d", &at, &screen, &exit) == 3 && n_warps < MAX_SHOTS) {
            warps[n_warps].at = at;
            warps[n_warps].screen = screen;
            warps[n_warps].exit = exit;
            n_warps++;
        }
        return 1;
    }
    if (strcmp(a, "--section") == 0) {
        if (sscanf(argv[++*i], "%u:%i", &section_at, &section_id) != 2) section_id = -1;
        return 1;
    }
    if (strcmp(a, "--partner") == 0 || strcmp(a, "--evolve") == 0) {
        unsigned at = 0;
        int state = 0;
        if (sscanf(argv[++*i], "%u:%d", &at, &state) == 2 && n_partner_states < 16) {
            partner_states[n_partner_states].at = at;
            partner_states[n_partner_states].state = state;
            partner_states[n_partner_states].evolve = strcmp(a, "--evolve") == 0;
            n_partner_states++;
        }
        return 1;
    }
    if (strcmp(a, "--lifetime") == 0) {
        if (sscanf(argv[++*i], "%u:%d", &lifetime_at, &lifetime_hours) != 2) lifetime_hours = -1;
        return 1;
    }
    if (strcmp(a, "--pstat") == 0) {
        unsigned at = 0;
        int id = 0, value = 0;
        if (sscanf(argv[++*i], "%u:%i:%i", &at, &id, &value) == 3 && n_pstats < 16) {
            pstats[n_pstats].at = at;
            pstats[n_pstats].id = id;
            pstats[n_pstats].value = value;
            n_pstats++;
        }
        return 1;
    }
    if (strcmp(a, "--trigger") == 0) {
        unsigned at = 0;
        int trigger = 0;
        if (sscanf(argv[++*i], "%u:%d", &at, &trigger) == 2 && n_triggers < 16) {
            triggers[n_triggers].at = at;
            triggers[n_triggers].trigger = trigger;
            n_triggers++;
        }
        return 1;
    }
    if (strcmp(a, "--dump-tiles") == 0) {
        if (n_dump_tiles < 8) dump_tiles_at[n_dump_tiles++] = (unsigned)strtoul(argv[++*i], NULL, 0);
        else ++*i;
        return 1;
    }
    if (strcmp(a, "--time") == 0) {
        unsigned at = 0;
        int hour = 0, minute = 0;
        if (sscanf(argv[++*i], "%u:%d:%d", &at, &hour, &minute) == 3 && n_times < 8) {
            times[n_times].at = at;
            times[n_times].hour = hour;
            times[n_times].minute = minute;
            n_times++;
        }
        return 1;
    }
    if (strcmp(a, "--give") == 0) {
        unsigned at = 0;
        int item = 0, count = 0;
        if (sscanf(argv[++*i], "%u:%i:%d", &at, &item, &count) == 3 && n_gives < MAX_SHOTS) {
            gives[n_gives].at = at;
            gives[n_gives].item = item;
            gives[n_gives].count = count;
            n_gives++;
        }
        return 1;
    }
    if (strcmp(a, "--monkey") == 0) {
        unsigned seed = 1;
        if (sscanf(argv[++*i], "%u:%u", &seed, &monkey_at) == 2) {
            rng = seed * 2654435761u + 1;
            monkey_on = 1;
        }
        return 1;
    }
    if (strcmp(a, "--warp-every") == 0) { warp_every = (unsigned)strtoul(argv[++*i], NULL, 0); return 1; }
    if (strcmp(a, "--seek-tile") == 0) {
        if (sscanf(argv[++*i], "%u:%d:%d:%u", &tile_at, &tile_lo, &tile_hi, &tile_len) != 4) tile_hi = -1;
        return 1;
    }
    if (strcmp(a, "--seek") == 0) {
        unsigned at = 0, slot = 0, len = 0;
        if (sscanf(argv[++*i], "%u:%u:%u", &at, &slot, &len) == 3) {
            seek_at = at;
            seek_slot = (int)slot;
            seek_len = len;
        }
        return 1;
    }
    if (strcmp(a, "--press") == 0 || strcmp(a, "--press2") == 0) {
        char buf[256], *c1, *c2;
        snprintf(buf, sizeof(buf), "%s", argv[++*i]);
        c1 = strchr(buf, ':');
        c2 = c1 ? strchr(c1 + 1, ':') : NULL;
        if (n_presses == MAX_PRESSES) {
            fprintf(stderr, "[test] more than %d --press options: %s ignored\n", MAX_PRESSES, argv[*i]);
        } else if (c1 && c2) {
            *c1 = *c2 = 0;
            presses[n_presses].at = (unsigned)strtoul(buf, NULL, 0);
            presses[n_presses].bits = parse_buttons(c1 + 1);
            presses[n_presses].len = (unsigned)strtoul(c2 + 1, NULL, 0);
            presses[n_presses].port = a[7] == '2';
            n_presses++;
        }
        return 1;
    }
    return 0;
}

/* Scripted buttons of controller `port` (0 or 1); the autopilots drive controller 1. */
uint16_t Host_ScriptedButtons(int port)
{
    unsigned v = Host_VBlankCount(), k;
    uint16_t bits = 0;
    for (k = 0; k < n_presses; k++) {
        if (presses[k].port == port && v >= presses[k].at && v < presses[k].at + presses[k].len) bits |= presses[k].bits;
    }
    if (port != 0) return bits;
    if (seek_slot >= 0 && v >= seek_at && v < seek_at + seek_len) bits |= Game_SeekButtons(seek_slot, v);
    if (tile_hi >= 0 && v >= tile_at && v < tile_at + tile_len) bits |= Game_SeekTileButtons(tile_lo, tile_hi, v);
    if (monkey_on && v >= monkey_at) bits |= monkey_buttons(v);
    return bits;
}

/* ---- PNG writer (stored deflate blocks, no compression) ---- */

static uint32_t crc_table[256];

static uint32_t crc(uint32_t c, const unsigned char *p, size_t n)
{
    size_t i;
    if (crc_table[1] == 0) {
        uint32_t k, j, v;
        for (k = 0; k < 256; k++) {
            v = k;
            for (j = 0; j < 8; j++) v = v & 1 ? 0xEDB88320u ^ (v >> 1) : v >> 1;
            crc_table[k] = v;
        }
    }
    c = ~c;
    for (i = 0; i < n; i++) c = crc_table[(c ^ p[i]) & 0xFF] ^ (c >> 8);
    return ~c;
}

static void put32(unsigned char *p, uint32_t v)
{
    p[0] = (unsigned char)(v >> 24);
    p[1] = (unsigned char)(v >> 16);
    p[2] = (unsigned char)(v >> 8);
    p[3] = (unsigned char)v;
}

static void chunk(FILE *f, const char *type, const unsigned char *data, uint32_t len)
{
    unsigned char hdr[8];
    uint32_t c;
    put32(hdr, len);
    memcpy(hdr + 4, type, 4);
    fwrite(hdr, 1, 8, f);
    if (len) fwrite(data, 1, len, f);
    c = crc(0, hdr + 4, 4);
    c = crc(c, data, len);
    put32(hdr, c);
    fwrite(hdr, 1, 4, f);
}

static int save_png(const char *path, const uint32_t *px, int w, int h)
{
    FILE *f = fopen(path, "wb");
    size_t raw_len = (size_t)(w * 3 + 1) * h, zlen, pos = 0, off;
    unsigned char *raw, *z, ihdr[13];
    uint32_t a = 1, b = 0;
    int x, y;
    if (f == NULL) return 0;
    raw = malloc(raw_len);
    for (y = 0; y < h; y++) {
        unsigned char *row = raw + (size_t)y * (w * 3 + 1);
        row[0] = 0;
        for (x = 0; x < w; x++) {
            uint32_t c = px[y * w + x];
            row[1 + x * 3] = (unsigned char)(c >> 16);
            row[2 + x * 3] = (unsigned char)(c >> 8);
            row[3 + x * 3] = (unsigned char)c;
        }
    }
    zlen = 2 + raw_len + (raw_len / 65535 + 1) * 5 + 4;
    z = malloc(zlen);
    z[pos++] = 0x78;
    z[pos++] = 0x01;
    for (off = 0; off < raw_len || off == 0;) {
        size_t n = raw_len - off > 65535 ? 65535 : raw_len - off;
        z[pos++] = off + n >= raw_len ? 1 : 0;
        z[pos++] = (unsigned char)n;
        z[pos++] = (unsigned char)(n >> 8);
        z[pos++] = (unsigned char)~n;
        z[pos++] = (unsigned char)(~n >> 8);
        memcpy(z + pos, raw + off, n);
        pos += n;
        off += n;
        if (n == 0) break;
    }
    for (off = 0; off < raw_len; off++) {
        a = (a + raw[off]) % 65521;
        b = (b + a) % 65521;
    }
    put32(z + pos, (b << 16) | a);
    pos += 4;
    fwrite("\x89PNG\r\n\x1a\n", 1, 8, f);
    put32(ihdr, (uint32_t)w);
    put32(ihdr + 4, (uint32_t)h);
    ihdr[8] = 8;
    ihdr[9] = 2;
    ihdr[10] = ihdr[11] = ihdr[12] = 0;
    chunk(f, "IHDR", ihdr, 13);
    chunk(f, "IDAT", z, (uint32_t)pos);
    chunk(f, "IEND", NULL, 0);
    fclose(f);
    free(raw);
    free(z);
    return 1;
}

static void shot(unsigned v)
{
    static uint32_t *px;
    static size_t cap;
    char path[1024];
    int w, h;
    Gpu_DisplaySize(&w, &h);
    if ((size_t)w * h > cap) {
        free(px);
        cap = (size_t)w * h;
        px = malloc(cap * sizeof(uint32_t));
        if (px == NULL) {
            cap = 0;
            return;
        }
    }
    if (!Gpu_ReadDisplay(px, &w, &h)) {
        printf("[test] VBlank %u: display off, no shot\n", v);
        return;
    }
    snprintf(path, sizeof(path), "%s/shot_%05u.png", shot_dir, v);
    if (save_png(path, px, w, h)) printf("[test] VBlank %u: %s (%dx%d)\n", v, path, w, h);
}

/* The 1x VRAM as raw 16-bit words (vram_<N>.bin, 1024 x 512 little-endian; --dump-vram). */
static void dump_vram(unsigned v)
{
    char path[1024];
    FILE *f;
    snprintf(path, sizeof(path), "%s/vram_%05u.bin", shot_dir, v);
    f = fopen(path, "wb");
    if (f == NULL) return;
    fwrite(Gpu_Vram, sizeof(uint16_t), (size_t)GPU_VRAM_W * GPU_VRAM_H, f);
    fclose(f);
    printf("[test] VBlank %u: %s\n", v, path);
}

/* Called once per VBlank by the clock. */
void Host_TestTick(void)
{
    unsigned v = Host_VBlankCount(), k;
    for (k = 0; k < n_shots; k++) {
        if (shots[k] == v) shot(v);
    }
    for (k = 0; k < n_menus; k++) {
        if (menus[k].at == v) {
            static uint32_t win[960 * 720];
            char path[1024];
            DevMenu_TestKeys(menus[k].keys);
            snprintf(path, sizeof(path), "%s/menu_%05u.png", shot_dir, v);
            if (Host_RenderWindow(win, 960, 720) && save_png(path, win, 960, 720)) {
                printf("[test] VBlank %u: %s\n", v, path);
            }
        }
    }
    for (k = 0; k < n_vram_dumps; k++) {
        if (vram_dumps[k] == v) dump_vram(v);
    }
    if (shot_every && v % shot_every == 0) shot(v);
    if (log_pos && v % log_pos == 0) Game_LogPosition(v);
    for (k = 0; k < n_warps; k++) {
        if (!warps[k].done && v >= warps[k].at && Game_Warp(warps[k].screen, warps[k].exit)) warps[k].done = 1;
    }
    for (k = 0; k < n_gives; k++) {
        if (gives[k].at == v) Game_GiveItem(gives[k].item, gives[k].count);
    }
    for (k = 0; k < n_dump_tiles; k++) {
        if (dump_tiles_at[k] == v) Game_DumpTiles();
    }
    for (k = 0; k < n_triggers; k++) {
        if (triggers[k].at == v) Game_SetTrigger(triggers[k].trigger);
    }
    for (k = 0; k < n_pstats; k++) {
        if (pstats[k].at == v) Game_SetPStat(pstats[k].id, pstats[k].value);
    }
    if (lifetime_hours >= 0 && lifetime_at == v) Game_SetLifetime(lifetime_hours);
    for (k = 0; k < n_partner_states; k++) {
        if (!partner_states[k].done && v >= partner_states[k].at &&
            (partner_states[k].evolve ? Game_Evolve(partner_states[k].state)
                                      : Game_PartnerState(partner_states[k].state))) {
            partner_states[k].done = 1;
        }
    }
    if (section_id >= 0 && v >= section_at && Game_RunSection(section_id)) section_id = -1;
    for (k = 0; k < n_times; k++) {
        if (!times[k].done && v >= times[k].at && Game_SetTime(times[k].hour, times[k].minute)) times[k].done = 1;
    }
    if (warp_every && v >= warp_every && monkey_on && v >= monkey_at) {
        static unsigned last_warp;
        static int pending = -1;
        if (pending < 0 && v - last_warp >= warp_every) pending = random_screen();
        if (pending >= 0 && Game_Warp(pending, 0)) {
            pending = -1;
            last_warp = v;
        }
    }
    if (quit_at && v >= quit_at) {
        printf("[test] VBlank %u: quitting\n", v);
        exit(0);
    }
}
