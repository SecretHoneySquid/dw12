/* Psy-Q libetc on host time. Psyq_VBlank() is the VBlank "interrupt": it advances the VSync(-1)
 * counter, runs the sound ticks and the VSyncCallback handler. The host's 59.94 Hz clock
 * (host/main.c) runs it; VSync waits on that clock. VSync follows DW1's retail code: VSync(n > 1)
 * waits until n - 1 VBlanks after the last VSync and then for the next VBlank; VSync(0) waits for
 * the next VBlank. Based on the DW2 PC port's psyq/libetc.c (CC0). */
#include <libetc.h>

#include "gpu_hd.h"
#include "host.h"

int PadIdentifier;

static void (*vsync_cb)(void);
static volatile long vcount;
static long pre_vcount;
static uint32_t pre_ticks;

void Snd_VBlank(void); /* libsnd: sequencer ticks */
void Psyq_CardVBlank(void); /* libmcrd: card driver steps */
void Psyq_CdVBlank(void); /* libcd: a movie's XA sound */

void Psyq_VBlank(void)
{
    vcount++;
    Psyq_CdVBlank();
    Snd_VBlank();
    Psyq_CardVBlank();
    if (vsync_cb != 0) {
        vsync_cb();
    }
}

/* Horizontal lines since the last VSync (NTSC 263 per VBlank), as retail's hcount. */
static int hcount(void)
{
    return (int)((Host_VBlankCount() - pre_ticks) * 263) & 0xFFFF;
}

int VSync(int mode)
{
    int h = hcount();
    long target;
    if (mode < 0) {
        return (int)vcount;
    }
    if (mode == 1) {
        return h;
    }
    if (mode > 1) {
        Host_ProfileFrame(vcount >= pre_vcount + mode);
    }
    {
        /* draw the frame now, while the game waits, so it is ready when the display flips to it */
        uint64_t t = Host_ProfileStart();
        GpuHd_Sync();
        Host_ProfileEnd(HOST_PROF_DRAW, t);
    }
    target = mode > 1 ? pre_vcount + mode - 1 : pre_vcount;
    while (vcount < target) {
        Host_WaitVBlank();
    }
    target = vcount + 1;
    while (vcount < target) {
        Host_WaitVBlank();
    }
    pre_vcount = vcount;
    pre_ticks = Host_VBlankCount();
    return h;
}

int VSyncCallback(void (*f)(void))
{
    vsync_cb = f;
    return 0;
}

int VSyncCallbacks(int ch, void (*f)(void))
{
    (void)ch;
    vsync_cb = f;
    return 0;
}

int ResetCallback(void)
{
    vsync_cb = 0;
    return 0;
}

int StopCallback(void)
{
    return 0;
}

int RestartCallback(void)
{
    return 0;
}

long GetVideoMode(void)
{
    return 0; /* NTSC */
}

long SetVideoMode(long mode)
{
    (void)mode;
    return 0;
}

void PadInit(int mode)
{
    PadIdentifier = mode;
}

/* Active-high buttons: pad 1 in the low half, pad 2 in the high half (libetc.h bit order).
 * On the PS1 the pad state is refreshed by the VBlank interrupt, so a loop polling PadRead sees new
 * buttons as time passes (the pause screen, handlePause, spins on PadRead without VSync). Here
 * time passes only inside VSync: a PadRead polled many times within one VBlank lets one VBlank
 * pass (the clock, the window and input, the sound), so such loops run at 60 Hz. A game frame
 * reads the pad once or twice. */
#define PAD_POLLS_PER_VBLANK 64

u_long PadRead(int id)
{
    static uint32_t last_vblank;
    static int polls;
    (void)id;
    if (Host_VBlankCount() != last_vblank) {
        last_vblank = Host_VBlankCount();
        polls = 0;
    } else if (++polls >= PAD_POLLS_PER_VBLANK) {
        Host_WaitVBlank();
        last_vblank = Host_VBlankCount();
        polls = 0;
    }
    return (u_long)Host_PadButtons(0) | ((u_long)Host_PadButtons(1) << 16);
}

void PadStop(void)
{
}
