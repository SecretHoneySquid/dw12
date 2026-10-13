/* Window, picture and input of the native DW1 build (SDL3). The GPU's display area is copied into
 * a streaming texture and drawn 4:3 into the window (letterboxed). Keyboard and gamepads become
 * PS1 digital pad buttons in PadRead's bit order. */
#include <stdio.h>
#include <stdlib.h>

#include <SDL3/SDL.h>

#include "gpu.h"
#include "host.h"

static SDL_Window *window;
static SDL_Renderer *renderer;
static SDL_Texture *texture;
static int tex_w, tex_h;
static uint32_t pixels[640 * 480];
static SDL_Gamepad *pads[2];

static int hidden;

void Host_VideoInit(int hide)
{
    hidden = hide;
    if (!SDL_Init(SDL_INIT_VIDEO | (hidden ? 0 : SDL_INIT_GAMEPAD))) {
        fprintf(stderr, "SDL_Init failed: %s\n", SDL_GetError());
        exit(1);
    }
    if (!SDL_CreateWindowAndRenderer("Digimon World (native)", 960, 720,
                                     hidden ? SDL_WINDOW_HIDDEN : SDL_WINDOW_RESIZABLE, &window, &renderer)) {
        fprintf(stderr, "window failed: %s\n", SDL_GetError());
        exit(1);
    }
    SDL_SetRenderVSync(renderer, 0);
    printf("[host] renderer %s\n", SDL_GetRendererName(renderer));
}

void Host_DisplayChanged(void)
{
}

void Host_Present(void)
{
    int w, h, ww, wh;
    SDL_FRect dst;
    if (hidden) {
        return;
    }
    SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255);
    SDL_RenderClear(renderer);
    if (Gpu_ReadDisplay(pixels, &w, &h)) {
        if (texture == NULL || w != tex_w || h != tex_h) {
            if (texture != NULL) SDL_DestroyTexture(texture);
            texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_XRGB8888, SDL_TEXTUREACCESS_STREAMING, w, h);
            SDL_SetTextureScaleMode(texture, SDL_SCALEMODE_NEAREST);
            tex_w = w;
            tex_h = h;
        }
        SDL_UpdateTexture(texture, NULL, pixels, w * 4);
        SDL_GetRenderOutputSize(renderer, &ww, &wh);
        if (ww * 3 > wh * 4) {
            dst.h = (float)wh;
            dst.w = wh * 4.0f / 3.0f;
        } else {
            dst.w = (float)ww;
            dst.h = ww * 3.0f / 4.0f;
        }
        dst.x = (ww - dst.w) / 2;
        dst.y = (wh - dst.h) / 2;
        SDL_RenderTexture(renderer, texture, NULL, &dst);
    }
    SDL_RenderPresent(renderer);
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
            if (ev.key.key == SDLK_F11) {
                SDL_SetWindowFullscreen(window, !(SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN));
            }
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

static const struct {
    SDL_Scancode key;
    uint16_t bit;
} key_map[] = {
    { SDL_SCANCODE_UP, PAD_UP }, { SDL_SCANCODE_DOWN, PAD_DOWN },
    { SDL_SCANCODE_LEFT, PAD_LEFT }, { SDL_SCANCODE_RIGHT, PAD_RIGHT },
    { SDL_SCANCODE_X, PAD_CROSS }, { SDL_SCANCODE_C, PAD_CIRCLE },
    { SDL_SCANCODE_Z, PAD_SQUARE }, { SDL_SCANCODE_V, PAD_TRIANGLE },
    { SDL_SCANCODE_Q, PAD_L1 }, { SDL_SCANCODE_E, PAD_R1 },
    { SDL_SCANCODE_1, PAD_L2 }, { SDL_SCANCODE_3, PAD_R2 },
    { SDL_SCANCODE_RETURN, PAD_START }, { SDL_SCANCODE_BACKSPACE, PAD_SELECT },
    { SDL_SCANCODE_RSHIFT, PAD_SELECT },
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
    if (port == 0) {
        const bool *keys = SDL_GetKeyboardState(NULL);
        for (i = 0; i < sizeof(key_map) / sizeof(key_map[0]); i++) {
            if (keys[key_map[i].key]) bits |= key_map[i].bit;
        }
        bits |= Host_ScriptedButtons(0);
    } else {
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
    if (bits != 0 && getenv("DW1_LOG_PAD") != NULL) {
        static int logged;
        if (logged++ < 20) {
            printf("[input] VBlank %u port %d: 0x%04X (keys + pad%s)\n", (unsigned)Host_VBlankCount(), port, bits,
                   pads[port] != NULL ? ", gamepad connected" : "");
        }
    }
    return bits;
}
