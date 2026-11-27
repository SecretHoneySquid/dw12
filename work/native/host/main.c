/* Native DW1 entry point: options, crash log and divide emulation, the VBlank clock, then the
 * game's main() (renamed dw1_main at link time). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>

#define SDL_MAIN_HANDLED
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>

#include "dw1_native.h"
#include "gpu_hd.h"
#include "host.h"

int dw1_main(void);

static const char *disc_path;
static const char *save_dir; /* NULL: %APPDATA%\DW1-Native\saves (host/card.c) */
static int fast, movies = 1, hidden;

const char *Host_DiscPath(void) { return disc_path; }
const char *Host_SaveDir(void) { return save_dir; }
int Host_Fast(void) { return fast; }
int Host_MoviesOn(void) { return movies; }
int Host_Hidden(void) { return hidden; }
static const char *wav_path;
const char *Host_WavPath(void) { return wav_path; }
static const char *hd_pack; /* --hd-pack: upscaled backgrounds (sdk/gpu_hd.h); default the hd folder by the exe */

/* ---- crash log and MIPS division ---- */

/* Length of an x86 F7 /6 or /7 (div / idiv r/m32) instruction at p, or 0 if it is not one. */
static int div_len(const unsigned char *p, int *is_signed)
{
    int len = 0, modrm, mod, rm;
    if (p[0] != 0xF7) {
        return 0;
    }
    modrm = p[1];
    if (((modrm >> 3) & 7) != 6 && ((modrm >> 3) & 7) != 7) {
        return 0;
    }
    *is_signed = ((modrm >> 3) & 7) == 7;
    mod = modrm >> 6;
    rm = modrm & 7;
    len = 2;
    if (mod != 3 && rm == 4) {
        int base = p[2] & 7;
        len++;
        if (mod == 0 && base == 5) {
            len += 4;
        }
    }
    if (mod == 0 && rm == 5) len += 4;
    else if (mod == 1) len += 1;
    else if (mod == 2) len += 4;
    return len;
}

/* The R3000 does not trap on a division by zero or INT_MIN / -1: the quotient is -1 (or 1 for a
 * negative dividend; all ones for divu) and the remainder the dividend. Decompiled code relies on
 * that now and then, x86 raises an exception: give the MIPS result and go on. */
static LONG CALLBACK div_handler(EXCEPTION_POINTERS *ep)
{
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    CONTEXT *c = ep->ContextRecord;
    int is_signed = 0, len;
    static int logged;
    if (code != EXCEPTION_INT_DIVIDE_BY_ZERO && code != EXCEPTION_INT_OVERFLOW) {
        return EXCEPTION_CONTINUE_SEARCH;
    }
    len = div_len((const unsigned char *)c->Eip, &is_signed);
    if (len == 0) {
        return EXCEPTION_CONTINUE_SEARCH;
    }
    if (logged < 20) {
        logged++;
        fprintf(stderr, "[host] %s at 0x%08lX: MIPS result used\n",
                code == EXCEPTION_INT_OVERFLOW ? "INT_MIN / -1" : "division by zero", (unsigned long)c->Eip);
    }
    if (code == EXCEPTION_INT_OVERFLOW) {
        c->Edx = 0; /* EAX stays INT_MIN */
    } else {
        DWORD dividend = c->Eax;
        c->Eax = is_signed ? ((LONG)dividend >= 0 ? 0xFFFFFFFFu : 1u) : 0xFFFFFFFFu;
        c->Edx = dividend;
    }
    c->Eip += len;
    return EXCEPTION_CONTINUE_EXECUTION;
}

/* ---- PS1 low-memory mirror ----
 * On the PS1, addresses 0..0x7FFFFF mirror main RAM, so a NULL pointer plus a field offset reads
 * (or writes) RAM near address 0 (the BIOS area) instead of faulting; decompiled code does that now
 * and then (an empty entity slot's ->type). Here such an access faults: the handler finds the
 * instruction's base register, moves it onto the mirrored RAM (low_target), single-steps the
 * instruction and moves the register back (unless the instruction loaded it). */

static int modrm_offset(const unsigned char *p)
{
    int i = 0;
    while (p[i] == 0x66 || p[i] == 0x67 || p[i] == 0xF2 || p[i] == 0xF3 || p[i] == 0xF0 || p[i] == 0x2E ||
           p[i] == 0x3E || p[i] == 0x26 || p[i] == 0x36 || p[i] == 0x64 || p[i] == 0x65) {
        i++;
    }
    if (p[i] == 0x0F) {
        return (p[i + 1] == 0x38 || p[i + 1] == 0x3A) ? i + 3 : i + 2;
    }
    {
        unsigned char op = p[i];
        int has = (op < 0x40 && (op & 7) < 4) || op == 0x62 || op == 0x63 || op == 0x69 || op == 0x6B ||
                  (op >= 0x80 && op <= 0x8F) || op == 0xC0 || op == 0xC1 || op == 0xC6 || op == 0xC7 ||
                  (op >= 0xD0 && op <= 0xD3) || (op >= 0xD8 && op <= 0xDF) || op == 0xF6 || op == 0xF7 ||
                  op == 0xFE || op == 0xFF;
        return has ? i + 1 : -1;
    }
}

static DWORD *reg_slot(CONTEXT *c, int r)
{
    switch (r) {
    case 0: return &c->Eax;
    case 1: return &c->Ecx;
    case 2: return &c->Edx;
    case 3: return &c->Ebx;
    case 4: return &c->Esp;
    case 5: return &c->Ebp;
    case 6: return &c->Esi;
    default: return &c->Edi;
    }
}

/* The RAM a low address mirrors: Ps1_Ram + (address mod 2 MB), except the first page (the BIOS
 * area on the PS1), which has a page of its own because Ps1_Ram's first page is the exe's header. */
static unsigned char low_page[0x1000];

static unsigned char *low_target(uintptr_t addr)
{
    addr &= 0x1FFFFF;
    return addr < sizeof(low_page) ? low_page + addr : Ps1_Ram + addr;
}

/* An absolute low address (a NULL->field the compiler folded to a constant): emulate the plain mov
 * forms against the RAM it mirrors. Returns 1 when done (EIP advanced). */
static int mirror_absolute(CONTEXT *c, const unsigned char *p, unsigned addr)
{
    int k = 0, o16 = 0;
    unsigned char *mem = low_target(addr);
    unsigned char op;
    int reg;
    if (p[k] == 0x66) {
        o16 = 1;
        k++;
    }
    op = p[k];
    if (op == 0x0F) {
        unsigned char op2 = p[k + 1];
        uint32_t v;
        if ((p[k + 2] & 0xC7) != 0x05) return 0;
        reg = (p[k + 2] >> 3) & 7;
        if (op2 == 0xB6) v = mem[0];
        else if (op2 == 0xB7) v = (uint32_t)(mem[0] | mem[1] << 8);
        else if (op2 == 0xBE) v = (uint32_t)(int32_t)(int8_t)mem[0];
        else if (op2 == 0xBF) v = (uint32_t)(int32_t)(int16_t)(mem[0] | mem[1] << 8);
        else return 0;
        *reg_slot(c, reg) = v;
        c->Eip += (DWORD)(k + 3 + 4);
        return 1;
    }
    if ((p[k + 1] & 0xC7) != 0x05) return 0;
    reg = (p[k + 1] >> 3) & 7;
    switch (op) {
    case 0xC6:
        mem[0] = p[k + 6];
        c->Eip += (DWORD)(k + 7);
        return 1;
    case 0xC7:
        memcpy(mem, p + k + 6, o16 ? 2 : 4);
        c->Eip += (DWORD)(k + 6 + (o16 ? 2 : 4));
        return 1;
    case 0x88: {
        DWORD v = *reg_slot(c, reg & 3);
        mem[0] = (unsigned char)(reg < 4 ? v : v >> 8);
        c->Eip += (DWORD)(k + 6);
        return 1;
    }
    case 0x89: {
        DWORD v = *reg_slot(c, reg);
        memcpy(mem, &v, o16 ? 2 : 4);
        c->Eip += (DWORD)(k + 6);
        return 1;
    }
    case 0x8B: {
        DWORD v = 0;
        DWORD *r = reg_slot(c, reg);
        memcpy(&v, mem, o16 ? 2 : 4);
        *r = o16 ? (*r & 0xFFFF0000u) | (v & 0xFFFF) : v;
        c->Eip += (DWORD)(k + 6);
        return 1;
    }
    default:
        return 0;
    }
}

static DWORD *mirror_reg;     /* register moved into Ps1_Ram for the single step, or NULL */
static DWORD mirror_moved;    /* its value while moved */
static DWORD mirror_delta;

static int mirror_access(EXCEPTION_POINTERS *ep)
{
    CONTEXT *c = ep->ContextRecord;
    const unsigned char *p = (const unsigned char *)c->Eip;
    ULONG_PTR addr = ep->ExceptionRecord->ExceptionInformation[1];
    int k = modrm_offset(p), mod, rm, base;
    DWORD *slot;
    if (addr >= 0x800000 || k < 0) {
        return 0;
    }
    mod = p[k] >> 6;
    rm = p[k] & 7;
    if (mod == 3) return 0;
    if (rm == 4) {
        base = p[k + 1] & 7;
        if (mod == 0 && base == 5) return 0; /* no base register */
    } else {
        if (mod == 0 && rm == 5) {            /* absolute address */
            static DWORD seen_abs[32];
            static int nabs;
            int i;
            if (!mirror_absolute(c, p, (unsigned)addr)) return 0;
            for (i = 0; i < nabs && seen_abs[i] != (DWORD)(uintptr_t)p; i++) {
            }
            if (i == nabs && nabs < 32) {
                seen_abs[nabs++] = (DWORD)(uintptr_t)p;
                fprintf(stderr, "[host] PS1 low-memory access at 0x%08lX (absolute 0x%06lX), emulated on Ps1_Ram\n",
                        (unsigned long)(uintptr_t)p, (unsigned long)addr);
            }
            return 2;
        }
        base = rm;
    }
    slot = reg_slot(c, base);
    /* The fault address (below 8 MB) decides, not the base: compiled code often folds an offset into
     * the base (Gpu_LoadImage's src - x * 2 for a NULL image is 0xFFFFF900). Moving the base by
     * low_target(addr) - addr makes the effective address low_target(addr) whatever the base held. */
    {
        static DWORD seen[64];
        static int nseen;
        int i;
        for (i = 0; i < nseen && seen[i] != c->Eip; i++) {
        }
        if (i == nseen && nseen < 64) {
            seen[nseen++] = c->Eip;
            fprintf(stderr, "[host] PS1 low-memory access at 0x%08lX (address 0x%06lX), mirrored to Ps1_Ram\n",
                    (unsigned long)c->Eip, (unsigned long)addr);
        }
    }
    mirror_delta = (DWORD)((uintptr_t)low_target(addr) - addr);
    *slot += mirror_delta;
    mirror_reg = slot == &c->Esp ? NULL : slot;
    mirror_moved = *slot;
    c->EFlags |= 0x100; /* trap after this one instruction */
    return 1;
}

static LONG CALLBACK mirror_handler(EXCEPTION_POINTERS *ep)
{
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    CONTEXT *c = ep->ContextRecord;
    if (code == EXCEPTION_ACCESS_VIOLATION) {
        /* 1: base moved, single step pending; 2: emulated, nothing pending */
        return mirror_access(ep) ? EXCEPTION_CONTINUE_EXECUTION : EXCEPTION_CONTINUE_SEARCH;
    }
    if (code == EXCEPTION_SINGLE_STEP && mirror_delta != 0) {
        DWORD *slot = NULL;
        int r;
        /* the moved register sits in the same CONTEXT slot: find it by the value it was given */
        for (r = 0; r < 8; r++) {
            if (*reg_slot(c, r) == mirror_moved) slot = reg_slot(c, r);
        }
        if (slot != NULL) *slot -= mirror_delta;
        mirror_delta = 0;
        mirror_reg = NULL;
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

static int readable(const void *p, size_t n)
{
    MEMORY_BASIC_INFORMATION mbi;
    if (VirtualQuery(p, &mbi, sizeof(mbi)) == 0) return 0;
    if (mbi.State != MEM_COMMIT || (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return 0;
    return (const char *)p + n <= (const char *)mbi.BaseAddress + mbi.RegionSize;
}

static LONG WINAPI crash_filter(EXCEPTION_POINTERS *ep)
{
    CONTEXT *c = ep->ContextRecord;
    FILE *f = fopen("dw1_crash.txt", "w");
    FILE *outs[2] = { stderr, f };
    const uint32_t *fp;
    int i, k;
    for (k = 0; k < 2; k++) {
        FILE *o = outs[k];
        if (o == NULL) continue;
        fprintf(o, "crash: exception 0x%08lX at 0x%08lX", (unsigned long)ep->ExceptionRecord->ExceptionCode,
                (unsigned long)c->Eip);
        if (ep->ExceptionRecord->ExceptionCode == EXCEPTION_ACCESS_VIOLATION) {
            fprintf(o, " (%s 0x%08lX)", ep->ExceptionRecord->ExceptionInformation[0] ? "write" : "read",
                    (unsigned long)ep->ExceptionRecord->ExceptionInformation[1]);
        }
        fprintf(o, "\n  eax %08lX ebx %08lX ecx %08lX edx %08lX esi %08lX edi %08lX ebp %08lX esp %08lX\n",
                (unsigned long)c->Eax, (unsigned long)c->Ebx, (unsigned long)c->Ecx, (unsigned long)c->Edx,
                (unsigned long)c->Esi, (unsigned long)c->Edi, (unsigned long)c->Ebp, (unsigned long)c->Esp);
        fprintf(o, "  backtrace (resolve with addr2line -f -e dw1.exe):\n    0x%08lX\n", (unsigned long)c->Eip);
        fp = (const uint32_t *)c->Ebp;
        for (i = 0; i < 40 && readable(fp, 8); i++) {
            fprintf(o, "    0x%08lX\n", (unsigned long)fp[1]);
            if ((const uint32_t *)fp[0] <= fp) break;
            fp = (const uint32_t *)fp[0];
        }
        fflush(o);
    }
    if (f != NULL) fclose(f);
    if (!hidden) {
        /* a windowed game has no console: say what happened and where the details are */
        char full[MAX_PATH], text[MAX_PATH + 160];
        if (GetFullPathNameA("dw1_crash.txt", sizeof(full), full, NULL) == 0) snprintf(full, sizeof(full), "dw1_crash.txt");
        snprintf(text, sizeof(text), "The game crashed (exception 0x%08lX).\n\nThe details are in %s.",
                 (unsigned long)ep->ExceptionRecord->ExceptionCode, full);
        MessageBoxA(NULL, text, "Digimon World (native)", MB_ICONERROR | MB_OK);
    }
    return EXCEPTION_EXECUTE_HANDLER;
}

/* A windowed start (no console, output not redirected): the log goes to
 * %APPDATA%\DW1-Native\dw1.log, so a problem can be looked into afterwards. */
static void log_to_file_if_no_console(void)
{
    HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
    const char *appdata = getenv("APPDATA");
    char path[MAX_PATH];
    if (out != NULL && out != INVALID_HANDLE_VALUE) return;
    if (appdata == NULL) return;
    snprintf(path, sizeof(path), "%s\\DW1-Native", appdata);
    CreateDirectoryA(path, NULL);
    snprintf(path, sizeof(path), "%s\\DW1-Native\\dw1.log", appdata);
    if (freopen(path, "w", stdout) != NULL) {
        setvbuf(stdout, NULL, _IONBF, 0);
        freopen(path, "a", stderr);
    }
}

/* ---- hang watchdog (--watchdog SECONDS, test runs) ----
 * On the PS1 the VBlank and the CD / DMA interrupts change variables while the game spins in a loop;
 * here they run only inside VSync, so a loop waiting on one never ends. When no VBlank has passed
 * for the given time, the watchdog thread stops the game thread, writes its registers and frame
 * chain to dw1_crash.txt (like a crash) and ends the process. */
static HANDLE main_thread;
static unsigned watchdog_secs;
static volatile uint32_t watchdog_vblanks;

static DWORD WINAPI watchdog(LPVOID arg)
{
    uint32_t last = 0;
    unsigned still = 0;
    (void)arg;
    for (;;) {
        Sleep(1000);
        if (watchdog_vblanks != last) {
            last = watchdog_vblanks;
            still = 0;
            continue;
        }
        if (++still < watchdog_secs) continue;
        SuspendThread(main_thread);
        {
            CONTEXT c;
            FILE *f = fopen("dw1_crash.txt", "w");
            FILE *outs[2] = { stderr, f };
            int i, k;
            memset(&c, 0, sizeof(c));
            c.ContextFlags = CONTEXT_FULL;
            GetThreadContext(main_thread, &c);
            for (k = 0; k < 2; k++) {
                const uint32_t *fp = (const uint32_t *)c.Ebp;
                FILE *o = outs[k];
                if (o == NULL) continue;
                fprintf(o, "hang: no VBlank for %u s after VBlank %u, at 0x%08lX\n", watchdog_secs, last,
                        (unsigned long)c.Eip);
                fprintf(o, "  eax %08lX ebx %08lX ecx %08lX edx %08lX esi %08lX edi %08lX ebp %08lX esp %08lX\n",
                        (unsigned long)c.Eax, (unsigned long)c.Ebx, (unsigned long)c.Ecx, (unsigned long)c.Edx,
                        (unsigned long)c.Esi, (unsigned long)c.Edi, (unsigned long)c.Ebp, (unsigned long)c.Esp);
                fprintf(o, "  backtrace (resolve with addr2line -f -e dw1.exe):\n    0x%08lX\n", (unsigned long)c.Eip);
                for (i = 0; i < 40 && readable(fp, 8); i++) {
                    fprintf(o, "    0x%08lX\n", (unsigned long)fp[1]);
                    if ((const uint32_t *)fp[0] <= fp) break;
                    fp = (const uint32_t *)fp[0];
                }
                fflush(o);
            }
            if (f != NULL) fclose(f);
        }
        TerminateProcess(GetCurrentProcess(), 3);
    }
    return 0;
}

/* ---- VBlank clock: NTSC 60000/1001 Hz; deadline k = t0 + k * period, so no drift ---- */

#define VBLANK_PERIOD_NUM 50050000ULL /* ns * 3 */
#define VBLANK_PERIOD_DEN 3ULL
#define MAX_CATCH_UP 8

static Uint64 clock_t0, clock_next;
static uint32_t vblanks;

static Uint64 deadline(Uint64 k) { return clock_t0 + k * VBLANK_PERIOD_NUM / VBLANK_PERIOD_DEN; }

uint32_t Host_VBlankCount(void) { return vblanks; }

/* ---- DW1_PROFILE ---- */

static int profiling = -1;
static Uint64 prof_sum[HOST_PROF_COUNT], prof_t0, prof_frame_at, prof_frame_max;
static Uint64 prof_pic_at, prof_pic_max;
static unsigned prof_frames, prof_late, prof_pics, prof_pics_slow;
static ULONGLONG prof_cpu0;

static ULONGLONG process_cpu(void) /* user + kernel time of all threads, 100 ns units */
{
    FILETIME c, e, k, u;
    GetProcessTimes(GetCurrentProcess(), &c, &e, &k, &u);
    return ((ULONGLONG)k.dwHighDateTime << 32 | k.dwLowDateTime) + ((ULONGLONG)u.dwHighDateTime << 32 | u.dwLowDateTime);
}

uint64_t Host_ProfileStart(void)
{
    if (profiling < 0) profiling = getenv("DW1_PROFILE") != NULL;
    return profiling ? SDL_GetPerformanceCounter() : 0;
}

void Host_ProfileEnd(int what, uint64_t start)
{
    if (start != 0) prof_sum[what] += SDL_GetPerformanceCounter() - start;
}

void Host_ProfileFrame(int late)
{
    Uint64 now;
    if (profiling <= 0) return;
    now = SDL_GetPerformanceCounter();
    if (prof_frame_at != 0 && now - prof_frame_at > prof_frame_max) prof_frame_max = now - prof_frame_at;
    prof_frame_at = now;
    prof_frames++;
    prof_late += late != 0;
}

void Host_ProfilePicture(void)
{
    Uint64 now;
    if (profiling <= 0) return;
    now = SDL_GetPerformanceCounter();
    if (prof_pic_at != 0) {
        Uint64 gap = now - prof_pic_at;
        if (gap > prof_pic_max) prof_pic_max = gap;
        if (gap * 1000 > 58 * SDL_GetPerformanceFrequency()) prof_pics_slow++; /* more than 3.5 VBlanks */
    }
    prof_pic_at = now;
    prof_pics++;
}

static void profile_report(void)
{
    Uint64 now = SDL_GetPerformanceCounter();
    ULONGLONG cpu = process_cpu();
    if (prof_t0 != 0) {
        double wall = (double)(now - prof_t0), pct[HOST_PROF_COUNT], game = 100;
        int i;
        for (i = 0; i < HOST_PROF_COUNT; i++) {
            pct[i] = 100.0 * prof_sum[i] / wall;
            game -= pct[i];
        }
        game += pct[HOST_PROF_HD]; /* inside drawing and presenting */
        wall /= (double)SDL_GetPerformanceFrequency();
        printf("[profile] %.2f s: game %.1f%%, drawing %.1f%%, sound %.1f%%, presenting %.1f%%, waiting %.1f%% "
               "(HD threads %.1f%%); %.1f frames/s, %u late, longest %.0f ms; process CPU %.1f%% of one core\n", wall,
               game, pct[HOST_PROF_DRAW], pct[HOST_PROF_SOUND], pct[HOST_PROF_PRESENT], pct[HOST_PROF_WAIT],
               pct[HOST_PROF_HD], prof_frames / wall, prof_late,
               1000.0 * prof_frame_max / (double)SDL_GetPerformanceFrequency(), (cpu - prof_cpu0) / 1e5 / wall);
        if (prof_pics != 0) {
            printf("[profile] %.1f pictures/s shown, %u after more than 58 ms, longest gap %.0f ms\n", prof_pics / wall,
                   prof_pics_slow, 1000.0 * prof_pic_max / (double)SDL_GetPerformanceFrequency());
        }
    }
    memset(prof_sum, 0, sizeof prof_sum);
    prof_frames = prof_late = 0;
    prof_frame_max = 0;
    prof_pics = prof_pics_slow = 0;
    prof_pic_max = 0;
    prof_t0 = now;
    prof_cpu0 = cpu;
}

void Host_WaitVBlank(void)
{
    Uint64 now = SDL_GetTicksNS();
    uint64_t t = Host_ProfileStart();
    int n;
    if (t != 0 && vblanks % 600 == 0) profile_report();
    if (fast) {
        vblanks++;
        watchdog_vblanks = vblanks;
        Psyq_VBlank();
        Host_TestTick();
        DevMenu_Tick();   /* an Anims run's step (host/devmenu.c) */
    } else {
        while (now < deadline(clock_next)) {
            SDL_DelayPrecise(deadline(clock_next) - now);
            now = SDL_GetTicksNS();
        }
        Host_ProfileEnd(HOST_PROF_WAIT, t);
        for (n = 0; n < MAX_CATCH_UP && now >= deadline(clock_next); n++) {
            vblanks++;
            watchdog_vblanks = vblanks;
            Psyq_VBlank();
            Host_TestTick();
            DevMenu_Tick();
            clock_next++;
        }
        if (now >= deadline(clock_next)) {
            /* far behind (a debugger, a long load): restart the clock instead of bursting */
            clock_t0 = now;
            clock_next = 1;
        }
    }
    t = Host_ProfileStart();
    Host_PumpEvents();
    Host_Present();
    Host_ProfileEnd(HOST_PROF_PRESENT, t);
    if (DevMenu_IsOpen() && !hidden) {
        /* the test menu: the game waits here, between two frames, until it closes; then the clock restarts so
           the paused time is not caught up */
        while (DevMenu_IsOpen()) {
            Host_PumpEvents();
            Host_Present();
            SDL_Delay(15);
        }
        clock_t0 = SDL_GetTicksNS();
        clock_next = 1;
    }
}

__attribute__((force_align_arg_pointer)) int main(int argc, char **argv)
{
    int i;
    log_to_file_if_no_console();
    setvbuf(stdout, NULL, _IONBF, 0);
    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--disc") == 0 && i + 1 < argc) {
            disc_path = argv[++i];
        } else if (strcmp(argv[i], "--save-dir") == 0 && i + 1 < argc) {
            save_dir = argv[++i];
        } else if (strcmp(argv[i], "--fast") == 0) {
            fast = 1;
        } else if (strcmp(argv[i], "--movies") == 0) {
            movies = 1;
        } else if (strcmp(argv[i], "--no-movies") == 0) {
            movies = 0;
        } else if (strcmp(argv[i], "--hidden") == 0) {
            hidden = 1;
        } else if (strcmp(argv[i], "--wav") == 0 && i + 1 < argc) {
            wav_path = argv[++i];
        } else if (strcmp(argv[i], "--settings") == 0 && i + 1 < argc) {
            Host_SettingsPath(argv[++i]);
        } else if (strcmp(argv[i], "--watchdog") == 0 && i + 1 < argc) {
            watchdog_secs = (unsigned)strtoul(argv[++i], NULL, 0);
        } else if (strcmp(argv[i], "--hd-pack") == 0 && i + 1 < argc) {
            hd_pack = argv[++i];
        } else if (Host_TestOption(argc, argv, &i)) {
            continue;
        } else {
            fprintf(stderr, "usage: dw1 --disc <game.cue|game.bin> [--save-dir DIR] [--settings FILE] [--hd-pack DIR] "
                            "[--no-movies] [--fast] [--hidden] [--wav FILE] [test options: host/testhooks.c]\n");
            return 2;
        }
    }
    if (disc_path == NULL) {
        fprintf(stderr, "dw1: give the game's disc image with --disc <file.cue|file.bin>\n");
        return 2;
    }
    if (hd_pack == NULL) { /* upscaled backgrounds: the hd folder next to the game */
        static char def[1024];
        const char *base = SDL_GetBasePath();
        snprintf(def, sizeof(def), "%shd", base != NULL ? base : "");
        hd_pack = def;
    }
    GpuHd_SetArtPack(hd_pack);
    AddVectoredExceptionHandler(1, div_handler);
    AddVectoredExceptionHandler(1, mirror_handler);
    SetUnhandledExceptionFilter(crash_filter);
    if (watchdog_secs) {
        DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &main_thread, 0, FALSE,
                        DUPLICATE_SAME_ACCESS);
        CreateThread(NULL, 0, watchdog, NULL, 0, NULL);
    }
    SDL_SetMainReady();
    Ps1_Init();
    Host_VideoInit(hidden);
    clock_t0 = SDL_GetTicksNS();
    clock_next = 1;
    printf("[host] DW1 native: disc %s\n", disc_path);
    dw1_main();
    SDL_Quit();
    return 0;
}
