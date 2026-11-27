/* Host layer of the native DW1 build (SDL3). The SDK layer (work/native/sdk) calls these; SDL types
 * stay inside host/. Single-threaded: the game runs on the main thread and the window, input and
 * the VBlank clock are serviced at every VSync wait. */
#ifndef DW1_HOST_H
#define DW1_HOST_H

#include <stdint.h>

/* host/main.c: options from the command line. */
const char *Host_DiscPath(void);   /* --disc: .cue or .bin of the game (modded or retail) */
const char *Host_SaveDir(void);    /* folder for the memory card files */
int Host_Fast(void);               /* --fast: no frame pacing (tests) */

int Host_Hidden(void);             /* --hidden: no window, no input, no audio (test runs) */
/* --watchdog SECONDS (test runs): no VBlank for that long ends the run with a backtrace (main.c). */
const char *Host_WavPath(void);    /* --wav PATH: record the sound output (test runs) */

/* host/settings.c: the player's settings (%APPDATA%\DW1-Native\settings.ini, or --settings PATH). */
#define HOST_BUTTONS 14         /* up down left right cross circle square triangle l1 r1 l2 r2 start select */
#define HOST_KEYS_PER_BUTTON 4
enum { HOST_PICTURE_SHARP, HOST_PICTURE_INTEGER, HOST_PICTURE_SMOOTH };
enum { HOST_BG_UPSCALED, HOST_BG_SMOOTH, HOST_BG_SHARP };
typedef struct {
    int fullscreen;
    int window_scale;            /* window = 320x240 times this */
    int picture;                 /* HOST_PICTURE_* */
    int hd_scale;                /* drawing resolution: the PS1's times this (sdk/gpu_hd.h; 1 = off, 0 = auto) */
    int backgrounds;             /* HOST_BG_*: background art upscaled, smoothed, or blocky as on the PS1 (gpu_hd.h) */
    int keys[2][HOST_BUTTONS][HOST_KEYS_PER_BUTTON]; /* SDL scancodes per player and button */
    int key_count[2][HOST_BUTTONS];
} HostSettings;
void Host_SettingsPath(const char *path);
const HostSettings *Host_LoadSettings(int create); /* create: write the defaults when the file is missing */

/* host/audio.c: one VBlank of SPU output (n stereo s16 frames at 44.1 kHz), and the factor (within
 * 0.995..1.005) on the frames per VBlank that keeps the device's queue steady. */
void Host_AudioQueue(const int16_t *frames, int n);
double Host_AudioRateFactor(void);

/* host/devmenu.c: the test menu (F1; gamepad L3+R3). The game is paused while it is open (Host_WaitVBlank). */
int DevMenu_IsOpen(void);
void DevMenu_Toggle(void);
int DevMenu_Key(unsigned key, unsigned mod);    /* SDL keycode and modifiers; 1: the menu's key */
int DevMenu_PadButton(int button, int down);    /* SDL gamepad button; 1: the menu's button */
int DevMenu_BlockPad(unsigned bits);            /* 1: hide the game's buttons (just closed, still held) */
int DevMenu_TestKeys(const char *keys);         /* test runs: SDL key names separated by commas */
void DevMenu_Tick(void);                        /* every VBlank: the Anims page's run (game/anim_viewer_game.c) */

/* host/video.c */
void Host_VideoInit(int hidden);   /* hidden: no visible window, no keyboard or gamepads (test runs) */
void Host_DisplayChanged(void);    /* PutDispEnv: the display area moved or changed size */
void Host_PresentChanged(void);    /* after a display change (GsSwapDispBuff, DrawOTag): show the new picture now */
void Host_Present(void);           /* show the GPU's display area */
void Host_PumpEvents(void);        /* window and input events; exits on close */
/* The picture as the window shows it (the test menu included) into px (0x00RRGGBB, w x h, the window's size),
 * for test screenshots; 0 when nothing could be drawn. */
int Host_RenderWindow(uint32_t *px, int w, int h);

/* host/input.c (in video.c): PS1 pad buttons held on `port` (0 or 1), active high, PadRead bit order. */
uint16_t Host_PadButtons(int port);

/* host/main.c: the 59.94 Hz VBlank clock. Host_WaitVBlank sleeps to the next VBlank, runs it
 * (Psyq_VBlank), pumps events and presents. */
void Host_WaitVBlank(void);
uint32_t Host_VBlankCount(void);

/* host/main.c: with DW1_PROFILE set, every 600 VBlanks prints where the time went (drawing, sound,
 * presenting, waiting; the rest is game code), the HD drawing threads' share (inside drawing and presenting),
 * the game's frames per second with how many came late, and the process's CPU use. */
enum { HOST_PROF_DRAW, HOST_PROF_SOUND, HOST_PROF_PRESENT, HOST_PROF_WAIT, HOST_PROF_HD, HOST_PROF_COUNT };
uint64_t Host_ProfileStart(void);               /* 0 when not profiling */
void Host_ProfileEnd(int what, uint64_t start);
void Host_ProfileFrame(int late);               /* sdk/libetc.c: a VSync(n > 1), late when n VBlanks had passed */
void Host_ProfilePicture(void);                 /* host/video.c: a new picture shown */

/* sdk: one VBlank "interrupt" (VSync counter, sound ticks, pad). */
void Psyq_VBlank(void);

/* host/testhooks.c: screenshots, VBlank limit and scripted input for unattended runs. */
int Host_TestOption(int argc, char **argv, int *i);
void Host_TestTick(void);
uint16_t Host_ScriptedButtons(int port); /* controller 0 or 1 */

#endif /* DW1_HOST_H */
