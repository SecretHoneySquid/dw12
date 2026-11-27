/* Window, picture and input of the native DW1 build (SDL3). The GPU's display area is copied into
 * a streaming texture and drawn 4:3 into the window (letterboxed; sharp, whole-number or smooth
 * scaling by the settings). Keyboard keys (host/settings.c, both players) and gamepads become PS1
 * digital pad buttons in PadRead's bit order. */
#include <stdio.h>
#include <stdlib.h>

#include <SDL3/SDL.h>

#include "gpu.h"
#include "gpu_hd.h"
#include "host.h"

static SDL_Window *window;
static SDL_Renderer *renderer;
static SDL_Texture *texture;
static int tex_w, tex_h;
static uint32_t *pixels; /* the picture: up to 640 x 480 times the HD scale */
static size_t pixels_cap;
static SDL_Gamepad *pads[2];
static const HostSettings *settings;

static int hidden;
static int auto_scale;      /* hd_scale auto: the drawing resolution follows the window's height */
static int shown_hd;        /* the texture holds an HD picture of this serial (gpu_hd.h) */
static unsigned shown_serial;

/* hd_scale auto: the smallest scale whose 240 rows reach the picture's height in the window, at most 4. */
static void apply_auto_scale(void)
{
    int ww, wh, k;
    if (!auto_scale || !SDL_GetRenderOutputSize(renderer, &ww, &wh)) {
        return;
    }
    if (ww * 3 < wh * 4) {
        wh = ww * 3 / 4; /* a tall window: the 4:3 picture's height */
    }
    k = (wh + 239) / 240;
    k = k < 1 ? 1 : k > 4 ? 4 : k;
    if (k != GpuHd_Scale()) {
        GpuHd_SetScale(k);
        printf("[host] drawing at %dx (auto, the picture is %d rows)\n", k, wh);
    }
}

void Host_VideoInit(int hide)
{
    hidden = hide;
    if (hidden) {
        static HostSettings defaults; /* test runs: scripted input only, nothing read or written */
        settings = &defaults;
    } else {
        settings = Host_LoadSettings(1);
    }
    if (!SDL_Init(SDL_INIT_VIDEO | (hidden ? 0 : SDL_INIT_GAMEPAD))) {
        fprintf(stderr, "SDL_Init failed: %s\n", SDL_GetError());
        exit(1);
    }
    if (!SDL_CreateWindowAndRenderer("Digimon World (native)", 320 * (settings->window_scale ? settings->window_scale : 3),
                                     240 * (settings->window_scale ? settings->window_scale : 3),
                                     hidden ? SDL_WINDOW_HIDDEN : SDL_WINDOW_RESIZABLE, &window, &renderer)) {
        fprintf(stderr, "window failed: %s\n", SDL_GetError());
        exit(1);
    }
    if (!hidden && settings->fullscreen) SDL_SetWindowFullscreen(window, true);
    SDL_SetRenderVSync(renderer, 0);
    printf("[host] renderer %s\n", SDL_GetRendererName(renderer));
    if (!hidden) { /* test runs: --hd */
        auto_scale = settings->hd_scale == 0;
        if (auto_scale) {
            apply_auto_scale();
        } else {
            GpuHd_SetScale(settings->hd_scale);
        }
        printf("[host] drawing at %dx (hd_scale %s; F2 switches)\n", GpuHd_Scale(), auto_scale ? "auto" : "set");
        GpuHd_SetSmoothMaps(settings->backgrounds != HOST_BG_SHARP);
        GpuHd_SetArt(settings->backgrounds == HOST_BG_UPSCALED);
    }
}

static void toggle_fullscreen(void)
{
    SDL_SetWindowFullscreen(window, !(SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN));
}

static int display_changed; /* PutDispEnv since the last present */

void Host_DisplayChanged(void)
{
    display_changed = 1;
}

/* The game switched the display to its new frame (GsSwapDispBuff, just after the VBlank it waited for): show it
   now, as the PS1 does from that VBlank on, instead of at the next one. The frame was drawn while the game waited
   (VSync), so this is only the conversion and upload. */
void Host_PresentChanged(void)
{
    uint64_t t;
    if (!display_changed) return;
    t = Host_ProfileStart();
    Host_Present();
    Host_ProfileEnd(HOST_PROF_PRESENT, t);
}

static void draw_picture(int ww, int wh);
void DevMenu_Draw(SDL_Renderer *renderer, int ww, int wh); /* host/devmenu.c */

void Host_Present(void)
{
    int ww, wh;
    display_changed = 0;
    if (hidden) {
        return;
    }
    SDL_GetRenderOutputSize(renderer, &ww, &wh);
    draw_picture(ww, wh);
    DevMenu_Draw(renderer, ww, wh);
    SDL_RenderPresent(renderer);
}

/* Test runs (hidden window): the same drawing into a w x h target, read back. */
int Host_RenderWindow(uint32_t *px, int w, int h)
{
    SDL_Texture *target = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_XRGB8888, SDL_TEXTUREACCESS_TARGET, w, h);
    SDL_Surface *shot, *rgb;
    int ok = 0, y;
    if (target == NULL) {
        return 0;
    }
    SDL_SetRenderTarget(renderer, target);
    draw_picture(w, h);
    DevMenu_Draw(renderer, w, h);
    shot = SDL_RenderReadPixels(renderer, NULL);
    SDL_SetRenderTarget(renderer, NULL);
    rgb = shot != NULL ? SDL_ConvertSurface(shot, SDL_PIXELFORMAT_XRGB8888) : NULL;
    if (rgb != NULL && rgb->w == w && rgb->h == h) {
        for (y = 0; y < h; y++) {
            memcpy(px + (size_t)y * w, (const uint8_t *)rgb->pixels + (size_t)y * rgb->pitch, (size_t)w * 4);
        }
        ok = 1;
    }
    SDL_DestroySurface(rgb);
    SDL_DestroySurface(shot);
    SDL_DestroyTexture(target);
    return ok;
}

/* The game's picture, 4:3 in a ww x wh output (letterboxed), on black. */
static void draw_picture(int ww, int wh)
{
    int w, h;
    SDL_FRect dst;
    SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255);
    SDL_RenderClear(renderer);
    Gpu_DisplaySize(&w, &h);
    if ((size_t)w * h > pixels_cap) {
        free(pixels);
        pixels_cap = (size_t)w * h;
        pixels = malloc(pixels_cap * sizeof(uint32_t));
        if (pixels == NULL) {
            pixels_cap = 0;
        }
    }
    /* the game draws 20 frames a second: an HD picture is converted and uploaded only when it changed */
    if (texture != NULL && shown_hd && Gpu_DisplayOn() && GpuHd_On() && GpuHd_Serial() == shown_serial && w == tex_w &&
        h == tex_h) {
        /* the texture already shows it */
    } else if (pixels != NULL && Gpu_ReadDisplay(pixels, &w, &h)) {
        shown_hd = GpuHd_On() && w > 640;
        shown_serial = GpuHd_Serial();
        if (texture == NULL || w != tex_w || h != tex_h) {
            if (texture != NULL) SDL_DestroyTexture(texture);
            texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_XRGB8888, SDL_TEXTUREACCESS_STREAMING, w, h);
            /* an HD picture is scaled smoothly (no rows dropped or doubled); the PS1's own by the setting */
            SDL_SetTextureScaleMode(texture, (settings->picture == HOST_PICTURE_SMOOTH || w > 640)
                                                 ? SDL_SCALEMODE_LINEAR : SDL_SCALEMODE_NEAREST);
            tex_w = w;
            tex_h = h;
        }
        SDL_UpdateTexture(texture, NULL, pixels, w * 4);
        Host_ProfilePicture();
    } else {
        w = 0;
    }
    if (w > 0 && texture != NULL) {
        if (ww * 3 > wh * 4) {
            dst.h = (float)wh;
            dst.w = wh * 4.0f / 3.0f;
        } else {
            dst.w = (float)ww;
            dst.h = ww * 3.0f / 4.0f;
        }
        if (settings->picture == HOST_PICTURE_INTEGER && dst.h >= 240) {
            /* whole-number multiples of the 4:3 frame (320x240 units), so every pixel is the same size */
            int k = (int)(dst.h / 240);
            dst.h = 240.0f * k;
            dst.w = 320.0f * k;
        }
        dst.x = (ww - dst.w) / 2;
        dst.y = (wh - dst.h) / 2;
        SDL_RenderTexture(renderer, texture, NULL, &dst);
    }
}

void Host_PumpEvents(void)
{
    SDL_Event ev;
    while (SDL_PollEvent(&ev)) {
        switch (ev.type) {
        case SDL_EVENT_QUIT:
            SDL_Quit();
            exit(0);
        case SDL_EVENT_KEY_DOWN:
            if (ev.key.key == SDLK_F11 || (ev.key.key == SDLK_RETURN && (ev.key.mod & SDL_KMOD_ALT) && !ev.key.repeat)) {
                toggle_fullscreen();
                break;
            }
            if ((ev.key.key == SDLK_F1 && !ev.key.repeat) || DevMenu_IsOpen()) { /* the test menu (host/devmenu.c) */
                if (!(ev.key.key == SDLK_F1 && ev.key.repeat)) {
                    DevMenu_Key(ev.key.key, ev.key.mod);
                }
                break;
            }
            if (!ev.key.repeat && DevMenu_Key(ev.key.key, ev.key.mod)) { /* an Anims run's keys (host/devmenu.c) */
                break;
            }
            if (ev.key.key == SDLK_F3 && !ev.key.repeat) { /* background art: upscaled, smooth, blocky (gpu_hd.h) */
                if (!GpuHd_SmoothMaps()) {
                    GpuHd_SetSmoothMaps(1);
                    GpuHd_SetArt(1);
                } else if (GpuHd_ArtOn() && GpuHd_ArtPack()) {
                    GpuHd_SetArt(0);
                } else {
                    GpuHd_SetSmoothMaps(0);
                }
                printf("[host] backgrounds %s\n", !GpuHd_SmoothMaps()                   ? "sharp"
                                                  : GpuHd_ArtOn() && GpuHd_ArtPack() ? "upscaled" : "smooth");
            }
            if (ev.key.key == SDLK_F2 && !ev.key.repeat) { /* drawing resolution 1x .. 4x (gpu_hd.h) */
                auto_scale = 0;
                GpuHd_SetScale(GpuHd_Scale() >= 4 ? 1 : GpuHd_Scale() + 1);
                printf("[host] drawing at %dx\n", GpuHd_Scale());
            }
            break;
        case SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED:
            apply_auto_scale();
            break;
        case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
        case SDL_EVENT_GAMEPAD_BUTTON_UP:
            DevMenu_PadButton(ev.gbutton.button, ev.type == SDL_EVENT_GAMEPAD_BUTTON_DOWN);
            break;
        case SDL_EVENT_GAMEPAD_ADDED:
            if (pads[0] == NULL) pads[0] = SDL_OpenGamepad(ev.gdevice.which);
            else if (pads[1] == NULL) pads[1] = SDL_OpenGamepad(ev.gdevice.which);
            break;
        case SDL_EVENT_GAMEPAD_REMOVED: {
            int i;
            for (i = 0; i < 2; i++) {
                if (pads[i] != NULL && SDL_GetGamepadID(pads[i]) == ev.gdevice.which) {
                    SDL_CloseGamepad(pads[i]);
                    pads[i] = NULL;
                }
            }
            break;
        }
        default:
            break;
        }
    }
}

/* PadRead bits (libetc.h). */
enum {
    PAD_L2 = 1 << 0, PAD_R2 = 1 << 1, PAD_L1 = 1 << 2, PAD_R1 = 1 << 3,
    PAD_TRIANGLE = 1 << 4, PAD_CIRCLE = 1 << 5, PAD_CROSS = 1 << 6, PAD_SQUARE = 1 << 7,
    PAD_SELECT = 1 << 8, PAD_START = 1 << 11,
    PAD_UP = 1 << 12, PAD_RIGHT = 1 << 13, PAD_DOWN = 1 << 14, PAD_LEFT = 1 << 15
};

/* settings button order (host.h) -> pad bit */
static const uint16_t BUTTON_BITS[HOST_BUTTONS] = {
    PAD_UP, PAD_DOWN, PAD_LEFT, PAD_RIGHT, PAD_CROSS, PAD_CIRCLE, PAD_SQUARE, PAD_TRIANGLE,
    PAD_L1, PAD_R1, PAD_L2, PAD_R2, PAD_START, PAD_SELECT,
};

static const struct {
    SDL_GamepadButton button;
    uint16_t bit;
} pad_map[] = {
    { SDL_GAMEPAD_BUTTON_DPAD_UP, PAD_UP }, { SDL_GAMEPAD_BUTTON_DPAD_DOWN, PAD_DOWN },
    { SDL_GAMEPAD_BUTTON_DPAD_LEFT, PAD_LEFT }, { SDL_GAMEPAD_BUTTON_DPAD_RIGHT, PAD_RIGHT },
    { SDL_GAMEPAD_BUTTON_SOUTH, PAD_CROSS }, { SDL_GAMEPAD_BUTTON_EAST, PAD_CIRCLE },
    { SDL_GAMEPAD_BUTTON_WEST, PAD_SQUARE }, { SDL_GAMEPAD_BUTTON_NORTH, PAD_TRIANGLE },
    { SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, PAD_L1 }, { SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER, PAD_R1 },
    { SDL_GAMEPAD_BUTTON_START, PAD_START }, { SDL_GAMEPAD_BUTTON_BACK, PAD_SELECT },
};

uint16_t Host_PadButtons(int port)
{
    uint16_t bits = 0;
    size_t i;
    if (hidden) {
        return Host_ScriptedButtons(port);
    }
    {
        const bool *keys = SDL_GetKeyboardState(NULL);
        int b, k;
        for (b = 0; b < HOST_BUTTONS; b++) {
            for (k = 0; k < settings->key_count[port][b]; k++) {
                if (keys[settings->keys[port][b][k]]) bits |= BUTTON_BITS[b];
            }
        }
        /* Alt+Enter switches fullscreen: not Start too */
        if ((SDL_GetModState() & SDL_KMOD_ALT) && keys[SDL_SCANCODE_RETURN]) bits &= (uint16_t)~PAD_START;
        bits |= Host_ScriptedButtons(port);
    }
    if (pads[port] != NULL) {
        SDL_Gamepad *g = pads[port];
        int lx = SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_LEFTX);
        int ly = SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_LEFTY);
        for (i = 0; i < sizeof(pad_map) / sizeof(pad_map[0]); i++) {
            if (SDL_GetGamepadButton(g, pad_map[i].button)) bits |= pad_map[i].bit;
        }
        if (SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_LEFT_TRIGGER) > 16000) bits |= PAD_L2;
        if (SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) > 16000) bits |= PAD_R2;
        if (lx < -16000) bits |= PAD_LEFT;
        if (lx > 16000) bits |= PAD_RIGHT;
        if (ly < -16000) bits |= PAD_UP;
        if (ly > 16000) bits |= PAD_DOWN;
    }
    if (DevMenu_IsOpen() || DevMenu_BlockPad(bits)) {
        return 0; /* the test menu has the keys (or an Anims run plays); after it, nothing until they are let go */
    }
    if (bits != 0 && getenv("DW1_LOG_PAD") != NULL) {
        static int logged;
        if (logged++ < 20) {
            printf("[input] VBlank %u port %d: 0x%04X (keys + pad%s)\n", (unsigned)Host_VBlankCount(), port, bits,
                   pads[port] != NULL ? ", gamepad connected" : "");
        }
    }
    return bits;
}
