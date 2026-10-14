/* Player settings of the native DW1 build: %APPDATA%\DW1-Native\settings.ini (or --settings PATH),
 * written with the defaults and comments on the first windowed run. "name = value" lines; # starts a
 * comment. Keys take SDL key names (SDL_GetScancodeFromName), several separated by commas. */
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <SDL3/SDL.h>

#include "host.h"

static HostSettings settings;
static const char *settings_path;

static const char *const BUTTONS[HOST_BUTTONS] = {
    "up", "down", "left", "right", "cross", "circle", "square", "triangle",
    "l1", "r1", "l2", "r2", "start", "select",
};

/* Defaults: player 1 as before (arrows, X C Z V); player 2 on I J K L with the number pad, or
 * N M B H for the face buttons on keyboards without one. */
static const char *const DEFAULT_KEYS[2][HOST_BUTTONS] = {
    { "Up", "Down", "Left", "Right", "X", "C", "Z", "V", "Q", "E", "1", "3", "Return", "Backspace, Right Shift" },
    { "I", "K", "J", "L", "Keypad 2, N", "Keypad 6, M", "Keypad 4, B", "Keypad 8, H", "Keypad 7, Y", "Keypad 9, U",
      "Keypad 1, 7", "Keypad 3, 9", "Keypad Enter, Space", "Keypad +, Tab" },
};

static void set_keys(int player, int button, const char *list)
{
    char buf[256], *tok, *save = NULL;
    int n = 0;
    snprintf(buf, sizeof(buf), "%s", list);
    for (tok = strtok_r(buf, ",", &save); tok != NULL && n < HOST_KEYS_PER_BUTTON; tok = strtok_r(NULL, ",", &save)) {
        SDL_Scancode sc;
        while (isspace((unsigned char)*tok)) tok++;
        while (*tok && isspace((unsigned char)tok[strlen(tok) - 1])) tok[strlen(tok) - 1] = 0;
        if (*tok == 0) continue;
        sc = SDL_GetScancodeFromName(tok);
        if (sc == SDL_SCANCODE_UNKNOWN) {
            fprintf(stderr, "[settings] p%d_%s: unknown key \"%s\" (SDL key names, e.g. X, Return, Keypad 2)\n",
                    player + 1, BUTTONS[button], tok);
            continue;
        }
        settings.keys[player][button][n++] = (int)sc;
    }
    settings.key_count[player][button] = n;
}

static void write_defaults(const char *path)
{
    FILE *f = fopen(path, "w");
    int p, b;
    if (f == NULL) return;
    fprintf(f, "# Digimon World (native) settings. Edit while the game is closed; delete this file for the defaults.\n\n"
               "# start in fullscreen (1) or in a window (0); F11 or Alt+Enter switches while playing\n"
               "fullscreen = 0\n"
               "# window size: the PS1's 320x240 picture times this\n"
               "window_scale = 3\n"
               "# picture: sharp (nearest pixels, fills the window), integer (sharp, whole-number scale only),\n"
               "# or smooth (filtered)\n"
               "picture = sharp\n"
               "# drawing resolution: the PS1's 320x240 times this, 1 (original) to 8, or auto (follows the window,\n"
               "# up to 4); F2 switches 1-4 while playing. Sharpens the 3D characters, effects and text; the pre-drawn\n"
               "# backgrounds follow the next setting.\n"
               "hd_scale = auto\n"
               "# backgrounds at a drawing resolution above 1x: upscaled (the upscaled pictures in the hd folder\n"
               "# next to the game where it has them, smooth elsewhere), smooth (filtered) or sharp (blocky, as on\n"
               "# the PS1); F3 switches while playing\n"
               "backgrounds = upscaled\n\n"
               "# keys: SDL key names (see https://wiki.libsdl.org/SDL3/SDL_Scancode), several separated by commas.\n"
               "# Gamepads work without settings: the first one is player 1, the second player 2.\n");
    for (p = 0; p < 2; p++) {
        fprintf(f, "\n# player %d%s\n", p + 1, p ? " (Battle Mode's second player)" : "");
        for (b = 0; b < HOST_BUTTONS; b++) fprintf(f, "p%d_%s = %s\n", p + 1, BUTTONS[b], DEFAULT_KEYS[p][b]);
    }
    fclose(f);
    printf("[settings] wrote the defaults to %s\n", path);
}

void Host_SettingsPath(const char *path)
{
    settings_path = path;
}

const HostSettings *Host_LoadSettings(int create)
{
    char path[1024], line[512];
    FILE *f;
    int p, b;
    memset(&settings, 0, sizeof(settings));
    settings.window_scale = 3;
    settings.hd_scale = 0; /* auto */
    for (p = 0; p < 2; p++) {
        for (b = 0; b < HOST_BUTTONS; b++) set_keys(p, b, DEFAULT_KEYS[p][b]);
    }
    if (settings_path != NULL) {
        snprintf(path, sizeof(path), "%s", settings_path);
    } else {
        const char *appdata = getenv("APPDATA");
        if (appdata == NULL) return &settings;
        snprintf(path, sizeof(path), "%s\\DW1-Native", appdata);
        SDL_CreateDirectory(path);
        snprintf(path, sizeof(path), "%s\\DW1-Native\\settings.ini", appdata);
    }
    f = fopen(path, "r");
    if (f == NULL) {
        if (create) write_defaults(path);
        return &settings;
    }
    while (fgets(line, sizeof(line), f)) {
        char *eq, *name = line, *value, *hash = strchr(line, '#');
        if (hash != NULL) *hash = 0;
        eq = strchr(line, '=');
        if (eq == NULL) continue;
        *eq = 0;
        value = eq + 1;
        while (isspace((unsigned char)*name)) name++;
        while (*name && isspace((unsigned char)name[strlen(name) - 1])) name[strlen(name) - 1] = 0;
        while (isspace((unsigned char)*value)) value++;
        while (*value && isspace((unsigned char)value[strlen(value) - 1])) value[strlen(value) - 1] = 0;
        if (strcmp(name, "fullscreen") == 0) {
            settings.fullscreen = atoi(value) != 0;
        } else if (strcmp(name, "window_scale") == 0) {
            settings.window_scale = atoi(value) < 1 ? 1 : atoi(value) > 8 ? 8 : atoi(value);
        } else if (strcmp(name, "backgrounds") == 0) {
            settings.backgrounds = strcmp(value, "sharp") == 0    ? HOST_BG_SHARP
                                   : strcmp(value, "smooth") == 0 ? HOST_BG_SMOOTH : HOST_BG_UPSCALED;
        } else if (strcmp(name, "hd_scale") == 0) {
            settings.hd_scale = strcmp(value, "auto") == 0 ? 0 : atoi(value) < 1 ? 1 : atoi(value) > 8 ? 8 : atoi(value);
        } else if (strcmp(name, "picture") == 0) {
            settings.picture = strcmp(value, "smooth") == 0 ? HOST_PICTURE_SMOOTH
                               : strcmp(value, "integer") == 0 ? HOST_PICTURE_INTEGER : HOST_PICTURE_SHARP;
        } else if (name[0] == 'p' && (name[1] == '1' || name[1] == '2') && name[2] == '_') {
            for (b = 0; b < HOST_BUTTONS; b++) {
                if (strcmp(name + 3, BUTTONS[b]) == 0) set_keys(name[1] - '1', b, value);
            }
        } else {
            fprintf(stderr, "[settings] %s: unknown setting \"%s\"\n", path, name);
        }
    }
    fclose(f);
    printf("[settings] %s\n", path);
    return &settings;
}
