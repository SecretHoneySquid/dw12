/* The sound library entry points the game calls, on DW1's own retail libsnd + libspu translated to C
 * (gen/snd_gen.c, mips2c.py). Each wrapper puts the C arguments where the MIPS calling convention
 * has them (R[4..7], then the stack at R[29] + 0x10..), runs the translated function and returns
 * R[2]. Snd_VBlank runs the library's sequencer tick at its root-counter rate and renders the SPU
 * output for the host's audio stream. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "dw1_native.h"
#include "host.h"
#include "psx_cpu.h"
#include "spu.h"
#include "xadec.h"

extern const PsxFn snd_functions[];
extern const PsxData snd_data[];
void Snd_TickVBlank(void);

#define F(name) void snd_##name(void);
F(SsInit) F(SsStart) F(SsEnd) F(SsQuit) F(SsSetTableSize) F(SsSetTickMode) F(SsSetMVol)
F(SsVabOpenHeadSticky) F(SsVabTransBody) F(SsVabTransCompleted) F(SsVabClose) F(SsUtGetVBaddrInSB)
F(SsSeqOpen) F(SsSeqPlay) F(SsSeqStop) F(SsSeqClose) F(SsSeqSetVol) F(SsUtKeyOnV) F(SsUtKeyOffV)
F(SsUtAllKeyOff) F(SsUtAutoVol) F(SpuGetKeyStatus) F(SpuSetReverbModeParam) F(SpuClearReverbWorkArea)
F(SpuSetReverbDepth) F(SpuSetReverbVoice) F(SpuSetReverb) F(_SsVmFlush)
#undef F

/* The library's stack: the PS1 stack area below 0x801FFF00, unused by the native game. */
#define SND_STACK_TOP 0x801FFF00u

static int ready;

static int snd_log(void)
{
    static int on = -1;
    if (on < 0) on = getenv("DW1_SND_LOG") != NULL;
    return on;
}

static void init(void)
{
    if (ready) return;
    ready = 1;
    Psx_RegisterFunctions(snd_functions);
    Psx_LoadData(snd_data);
    Psx_InitStack(SND_STACK_TOP);
    Spu_Reset();
}

#define I(x) ((uint32_t)(int32_t)(x))

/* A pointer into Ps1_Ram (where the PS1 layout keeps the game's buffers) becomes its PS1 address,
 * so the library sees exactly what it saw on the PS1 (DMA masks it to a physical address). */
static uint32_t P(const void *p)
{
    const unsigned char *b = p;
    if (b >= Ps1_Ram && b < Ps1_Ram + PS1_RAM_SIZE) return 0x80000000u | (uint32_t)(b - Ps1_Ram);
    return PSX_ADDR(p);
}

void SsInit(void) { init(); snd_SsInit(); }
void SsStart(void) { init(); snd_SsStart(); }
/* The library only queues key ons and offs (_svm_okon / _svm_okof); the tick's _SsVmFlush writes them to the SPU.
 * finalizeMusic stops the music (SsSeqStop) and ends the tick (SsEnd) at once, so its key offs never got there:
 * the notes the music held went on through the movie that follows (the credits: two looping notes, E4). On the
 * PS1 only a 240 Hz tick falling in between would have sent them; here the ticks run at the VBlank. Send what is
 * still queued, as that tick would. */
void SsEnd(void) { init(); snd__SsVmFlush(); snd_SsEnd(); }
void SsQuit(void) { init(); snd_SsQuit(); }

void SsSetTableSize(char *table, short s_max, short t_max)
{
    init();
    R[4] = P(table);
    R[5] = I(s_max);
    R[6] = I(t_max);
    snd_SsSetTableSize();
}

void SsSetTickMode(long mode)
{
    init();
    R[4] = I(mode);
    snd_SsSetTickMode();
}

void SsSetMVol(short voll, short volr)
{
    init();
    R[4] = I(voll);
    R[5] = I(volr);
    snd_SsSetMVol();
}

short SsVabOpenHeadSticky(unsigned char *addr, short vabid, unsigned long sbaddr)
{
    init();
    R[4] = P(addr);
    R[5] = I(vabid);
    R[6] = (uint32_t)sbaddr;
    snd_SsVabOpenHeadSticky();
    if (snd_log()) printf("[snd] SsVabOpenHeadSticky(%p, %d, 0x%lX) = %d\n", (void *)addr, vabid, sbaddr, (short)R[2]);
    return (short)R[2];
}

short SsVabTransBody(unsigned char *addr, short vabid)
{
    init();
    R[4] = P(addr);
    R[5] = I(vabid);
    snd_SsVabTransBody();
    if (snd_log()) printf("[snd] SsVabTransBody(%p, %d) = %d\n", (void *)addr, vabid, (short)R[2]);
    return (short)R[2];
}

short SsVabTransCompleted(short immediate)
{
    init();
    R[4] = I(immediate);
    snd_SsVabTransCompleted();
    return (short)R[2];
}

void SsVabClose(short vabid)
{
    init();
    R[4] = I(vabid);
    snd_SsVabClose();
}

unsigned long SsUtGetVBaddrInSB(short vabid)
{
    init();
    R[4] = I(vabid);
    snd_SsUtGetVBaddrInSB();
    return R[2];
}

short SsSeqOpen(unsigned long *addr, short vabid)
{
    init();
    R[4] = P(addr);
    R[5] = I(vabid);
    snd_SsSeqOpen();
    if (snd_log()) printf("[snd] SsSeqOpen(%p, %d) = %d\n", (void *)addr, vabid, (short)R[2]);
    return (short)R[2];
}

void SsSeqPlay(short seq, char mode, short count)
{
    init();
    R[4] = I(seq);
    R[5] = I(mode);
    R[6] = I(count);
    if (snd_log()) printf("[snd] SsSeqPlay(%d, %d, %d)\n", seq, mode, count);
    snd_SsSeqPlay();
}

void SsSeqStop(short seq)
{
    init();
    R[4] = I(seq);
    snd_SsSeqStop();
}

void SsSeqClose(short seq)
{
    init();
    R[4] = I(seq);
    snd_SsSeqClose();
}

void SsSeqSetVol(short seq, short voll, short volr)
{
    init();
    R[4] = I(seq);
    R[5] = I(voll);
    R[6] = I(volr);
    snd_SsSeqSetVol();
}

short SsUtKeyOnV(short voice, short vabid, short prog, short tone, short note, short fine, short voll, short volr)
{
    init();
    R[29] -= 0x20;
    R[4] = I(voice);
    R[5] = I(vabid);
    R[6] = I(prog);
    R[7] = I(tone);
    MW32(R[29] + 0x10, I(note));
    MW32(R[29] + 0x14, I(fine));
    MW32(R[29] + 0x18, I(voll));
    MW32(R[29] + 0x1C, I(volr));
    snd_SsUtKeyOnV();
    R[29] += 0x20;
    if (snd_log()) printf("[snd] SsUtKeyOnV(voice %d, vab %d, prog %d, tone %d, note 0x%02X) = %d\n",
                          voice, vabid, prog, tone, note, (short)R[2]);
    return (short)R[2];
}

short SsUtKeyOffV(short voice)
{
    init();
    R[4] = I(voice);
    snd_SsUtKeyOffV();
    return (short)R[2];
}

void SsUtAllKeyOff(short mode)
{
    init();
    R[4] = I(mode);
    snd_SsUtAllKeyOff();
}

short SsUtAutoVol(short vc, short start, short end, short time)
{
    init();
    R[4] = I(vc);
    R[5] = I(start);
    R[6] = I(end);
    R[7] = I(time);
    snd_SsUtAutoVol();
    return (short)R[2];
}

long SpuGetKeyStatus(unsigned long voice_bit)
{
    init();
    R[4] = (uint32_t)voice_bit;
    snd_SpuGetKeyStatus();
    return (long)R[2];
}

long SpuSetReverbModeParam(void *attr)
{
    init();
    R[4] = P(attr);
    snd_SpuSetReverbModeParam();
    return (long)R[2];
}

long SpuClearReverbWorkArea(long mode)
{
    init();
    R[4] = I(mode);
    snd_SpuClearReverbWorkArea();
    return (long)R[2];
}

long SpuSetReverbDepth(void *attr)
{
    init();
    R[4] = P(attr);
    snd_SpuSetReverbDepth();
    return (long)R[2];
}

unsigned long SpuSetReverbVoice(long on_off, unsigned long voice_bit)
{
    init();
    R[4] = I(on_off);
    R[5] = (uint32_t)voice_bit;
    snd_SpuSetReverbVoice();
    return R[2];
}

long SpuSetReverb(long on_off)
{
    init();
    R[4] = I(on_off);
    snd_SpuSetReverb();
    return (long)R[2];
}

/* ---- VBlank: sequencer ticks, then 1/59.94 s of SPU output (735.735 frames, kept as a fraction; within
 * 0.5% more or fewer by Host_AudioRateFactor, which keeps the sound card's queue steady) ---- */

void Snd_VBlank(void)
{
    static int16_t buf[2 * 800];
    static double acc;
    uint64_t t;
    int n;
    if (!ready) return;
    t = Host_ProfileStart();
    if (snd_log()) {
        static unsigned k;
        if (k++ % 300 == 0) {
            printf("[snd] SPU control 0x%04X, main volume %04X/%04X, CD volume %04X/%04X, XA frames queued %d\n",
                   Spu_Read16(0x1AA), Spu_Read16(0x180), Spu_Read16(0x182), Spu_Read16(0x1B0), Spu_Read16(0x1B2),
                   XaDec_Queued());
        }
    }
    Snd_TickVBlank();
    acc += 44100.0 / (60000.0 / 1001.0) * Host_AudioRateFactor();
    n = (int)acc;
    acc -= n;
    Spu_Render(buf, n);
    Host_AudioQueue(buf, n);
    Host_ProfileEnd(HOST_PROF_SOUND, t);
}
