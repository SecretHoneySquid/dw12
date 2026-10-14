/* The test menu (F1, or L3+R3 on a gamepad): gives items, edits the partner's values, starts evolutions, kills the
 * partner, sets money and the clock, like the PCSX-Redux test windows did for the PS1 build. The game is paused
 * while it is open (main.c waits in Host_WaitVBlank); the changes go through game/devmenu_game.c, which uses the
 * game's own data and functions. Drawn over the game picture with SDL's built-in 8x8 text. */
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include <SDL3/SDL.h>

#include "host.h"

/* game/devmenu_game.c */
int Dev_InGame(void);
int Dev_InField(void);
int Dev_PartnerType(void);
const char *Dev_DigimonName(int type);
int Dev_DigimonLevel(int type);
int Dev_FieldCount(void);
const char *Dev_FieldName(int f);
const char *Dev_FieldNote(int f);
int Dev_FieldStep(int f);
int Dev_FieldGet(int f);
void Dev_FieldSet(int f, int v);
int Dev_Heal(void);
const char *Dev_ItemName(int item);
int Dev_ItemEvolution(int item);
int Dev_ItemEvolutionUsable(int item);
int Dev_GiveItem(int item, int count);
void Dev_Inventory(int *used, int *size);
int Dev_EvoThreshold(void);
int Dev_EvoTimer(void);
int Dev_EvoPreview(void);
int Dev_EvolveCheck(void);
int Dev_PartnerTypeStep(int type, int dir);
int Dev_EvolveInto(int type);
int Dev_Die(void);
int Dev_Money(void);
void Dev_SetMoney(int v);
void Dev_Clock(int *day, int *hour, int *minute);
int Dev_SetHour(int hour);

enum { PAGE_ITEMS, PAGE_PARTNER, PAGE_EVOLUTION, PAGE_WORLD, PAGES };
static const char *const PAGE_NAMES[PAGES] = { "Items", "Partner", "Evolution", "World" };
static const char *const LEVELS[6] = { "-", "Fresh", "In-Training", "Rookie", "Champion", "Ultimate" };

#define COLS 58  /* panel size in characters (464 x 330 pixels: text at 2x in a 960 x 720 window) */
#define ROWS 33
#define LIST_ROWS 22

static int open, page, sel[PAGES], top[PAGES];
static int all_items;      /* items page: every item, not only the evolution items */
static int evo_choice = -1; /* evolution page: the type to evolve into */
static int confirm_die;
static int block_pad;      /* after closing: the game sees no buttons until they are all released */
static int pad_l3, pad_r3;
static char status[200];
static int status_bad;

static void say(int bad, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(status, sizeof(status), fmt, ap);
    va_end(ap);
    status_bad = bad;
}

int DevMenu_IsOpen(void)
{
    return open;
}

void DevMenu_Toggle(void)
{
    open = !open;
    confirm_die = 0;
    if (open) {
        if (evo_choice < 0 && Dev_InGame()) {
            evo_choice = Dev_PartnerTypeStep(Dev_PartnerType(), 1);
        }
        say(0, Dev_InGame() ? "The game is paused while this menu is open."
                            : "No game loaded yet: load your save first (items and values need it).");
    } else {
        block_pad = 1;
    }
    printf("[host] test menu %s\n", open ? "open" : "closed");
}

/* The game's buttons are ignored after the menu closes until none is held (no stray Cross or Start). */
int DevMenu_BlockPad(unsigned bits)
{
    if (block_pad && bits == 0) {
        block_pad = 0;
    }
    return block_pad;
}

/* ---- the list on each page ---- */

static int items(int *out)
{
    int i, n = 0;
    for (i = 0; i < 128; i++) {
        if (Dev_ItemName(i) != NULL && (all_items || Dev_ItemEvolution(i) >= 0)) {
            out[n++] = i;
        }
    }
    return n;
}

static int rows(int p)
{
    int list[128];
    switch (p) {
    case PAGE_ITEMS: return items(list);
    case PAGE_PARTNER: return Dev_FieldCount() + 1; /* + full heal */
    case PAGE_EVOLUTION: return 3;
    default: return 2;
    }
}

static void move(int d)
{
    int n = rows(page);
    if (n == 0) {
        return;
    }
    sel[page] = (sel[page] + d) % n;
    if (sel[page] < 0) {
        sel[page] += n;
    }
    if (sel[page] < top[page]) {
        top[page] = sel[page];
    }
    if (sel[page] >= top[page] + LIST_ROWS) {
        top[page] = sel[page] - LIST_ROWS + 1;
    }
    confirm_die = 0;
}

/* Left / right (dir) or Enter (dir 0) on the selected row; big: Shift held. */
static void act(int dir, int big)
{
    int s = sel[page];
    if (!Dev_InGame()) {
        say(1, "No game loaded yet: load your save first.");
        return;
    }
    if (page == PAGE_ITEMS) {
        int list[128], n = items(list), item, t, count = big ? 10 : 1;
        if (n == 0 || dir != 0) {
            return;
        }
        item = list[s];
        t = Dev_ItemEvolution(item);
        if (!Dev_GiveItem(item, count)) {
            say(1, "No room for %s: the inventory is full (or holds 99 already).", Dev_ItemName(item));
        } else if (t >= 0) {
            say(0, "Gave %d %s. Use it from the item menu (V / Triangle): it turns the partner into %s%s.", count,
                Dev_ItemName(item), Dev_DigimonName(t),
                Dev_ItemEvolutionUsable(item) ? "" : " (only from one level below; this partner is not)");
        } else {
            say(0, "Gave %d %s.", count, Dev_ItemName(item));
        }
    } else if (page == PAGE_PARTNER) {
        if (s == Dev_FieldCount()) {
            if (dir == 0 && Dev_Heal()) {
                say(0, "HP and MP full, injury and sickness cured.");
            }
            return;
        }
        if (dir != 0) {
            Dev_FieldSet(s, Dev_FieldGet(s) + dir * Dev_FieldStep(s) * (big ? 10 : 1));
            say(0, "%s: %d", Dev_FieldName(s), Dev_FieldGet(s));
        }
    } else if (page == PAGE_EVOLUTION) {
        if (s == 0 && dir == 0) {
            int t = Dev_EvolveCheck(), target = Dev_EvoPreview();
            if (t < 0) {
                say(1, "A %s does not evolve with time.", LEVELS[Dev_DigimonLevel(Dev_PartnerType())]);
            } else if (target >= 0) {
                say(0, "Evolution timer at %d: evolves into %s once you close the menu (in the field).", t,
                    Dev_DigimonName(target));
            } else {
                say(1, "Evolution timer at %d, but no evolution: the requirements are not met yet.", t);
            }
        } else if (s == 1) {
            if (dir != 0) {
                int k, t = evo_choice < 0 ? Dev_PartnerType() : evo_choice;
                for (k = 0; k < (big ? 10 : 1); k++) { /* Shift: ten steps */
                    t = Dev_PartnerTypeStep(t, dir);
                }
                evo_choice = t;
            } else if (Dev_EvolveInto(evo_choice)) {
                say(0, "Evolving into %s: close the menu (F1) to watch.", Dev_DigimonName(evo_choice));
            } else {
                say(1, "Only while walking around in the field (not in a menu, battle, talk or evolution).");
            }
        } else if (s == 2 && dir == 0) {
            if (!confirm_die) {
                confirm_die = 1;
                say(1, "Press Enter again: the partner dies of old age and is reborn as a baby.");
            } else {
                Dev_Die();
                confirm_die = 0;
                say(0, "Lifetime 0: it dies of old age once you close the menu (in the field).");
            }
        }
    } else if (page == PAGE_WORLD) {
        if (s == 0 && dir != 0) {
            Dev_SetMoney(Dev_Money() + dir * (big ? 10000 : 1000));
            say(0, "Bits: %d", Dev_Money());
        } else if (s == 1 && dir != 0) {
            int d, h, m;
            Dev_Clock(&d, &h, &m);
            if (Dev_SetHour(h + dir)) {
                Dev_Clock(&d, &h, &m);
                say(0, "Clock: day %d, %02d:%02d", d + 1, h, m);
            } else {
                say(1, "The clock can be set only while walking around in the field.");
            }
        }
    }
}

/* Keyboard while open; returns 1 when the key was the menu's. */
int DevMenu_Key(unsigned key, unsigned mod)
{
    int big = (mod & SDL_KMOD_SHIFT) != 0;
    if (key == SDLK_F1) {
        DevMenu_Toggle();
        return 1;
    }
    if (!open) {
        return 0;
    }
    switch (key) {
    case SDLK_ESCAPE: DevMenu_Toggle(); break;
    case SDLK_TAB: page = (page + (big ? PAGES - 1 : 1)) % PAGES; confirm_die = 0; break;
    case SDLK_1: case SDLK_2: case SDLK_3: case SDLK_4: page = (int)(key - SDLK_1); confirm_die = 0; break;
    case SDLK_UP: move(-1); break;
    case SDLK_DOWN: move(1); break;
    case SDLK_PAGEUP: move(-LIST_ROWS); break;
    case SDLK_PAGEDOWN: move(LIST_ROWS); break;
    case SDLK_LEFT: act(-1, big); break;
    case SDLK_RIGHT: act(1, big); break;
    case SDLK_RETURN: case SDLK_KP_ENTER: case SDLK_SPACE: act(0, big); break;
    case SDLK_A:
        if (page == PAGE_ITEMS) {
            all_items = !all_items;
            sel[page] = top[page] = 0;
        }
        break;
    default: break;
    }
    return 1;
}

/* Test runs (--menu): SDL key names separated by commas, "Shift-" for Shift; each key and the menu's message after
 * it are logged. Returns the number of keys used. */
int DevMenu_TestKeys(const char *keys)
{
    char buf[512], *tok, *save = NULL;
    int n = 0;
    snprintf(buf, sizeof(buf), "%s", keys);
    for (tok = strtok_r(buf, ",", &save); tok != NULL; tok = strtok_r(NULL, ",", &save)) {
        unsigned mod = 0;
        SDL_Keycode key;
        if (strncmp(tok, "Shift-", 6) == 0) {
            mod = SDL_KMOD_SHIFT;
            tok += 6;
        }
        key = SDL_GetKeyFromName(tok);
        if (key == SDLK_UNKNOWN) {
            printf("[test] menu: unknown key \"%s\"\n", tok);
            continue;
        }
        DevMenu_Key(key, mod);
        printf("[test] menu key %s%s: page %s, line %d%s%s\n", mod ? "Shift-" : "", tok, PAGE_NAMES[page], sel[page],
               status[0] ? "; " : "", status);
        n++;
    }
    return n;
}

/* Gamepad buttons (down): L3+R3 toggles; while open the D-pad moves, A / Cross acts, X / Square acts big,
 * B / Circle or Start closes, the shoulders change page. Returns 1 when the button was the menu's. */
int DevMenu_PadButton(int button, int down)
{
    if (button == SDL_GAMEPAD_BUTTON_LEFT_STICK) pad_l3 = down;
    if (button == SDL_GAMEPAD_BUTTON_RIGHT_STICK) pad_r3 = down;
    if (down && pad_l3 && pad_r3 && (button == SDL_GAMEPAD_BUTTON_LEFT_STICK || button == SDL_GAMEPAD_BUTTON_RIGHT_STICK)) {
        DevMenu_Toggle();
        return 1;
    }
    if (!open || !down) {
        return open;
    }
    switch (button) {
    case SDL_GAMEPAD_BUTTON_DPAD_UP: move(-1); break;
    case SDL_GAMEPAD_BUTTON_DPAD_DOWN: move(1); break;
    case SDL_GAMEPAD_BUTTON_DPAD_LEFT: act(-1, 0); break;
    case SDL_GAMEPAD_BUTTON_DPAD_RIGHT: act(1, 0); break;
    case SDL_GAMEPAD_BUTTON_SOUTH: act(0, 0); break;
    case SDL_GAMEPAD_BUTTON_WEST: act(0, 1); break;
    case SDL_GAMEPAD_BUTTON_NORTH: if (page == PAGE_ITEMS) { all_items = !all_items; sel[page] = top[page] = 0; } break;
    case SDL_GAMEPAD_BUTTON_EAST: case SDL_GAMEPAD_BUTTON_START: DevMenu_Toggle(); break;
    case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER: page = (page + PAGES - 1) % PAGES; confirm_die = 0; break;
    case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER: page = (page + 1) % PAGES; confirm_die = 0; break;
    default: break;
    }
    return 1;
}

/* ---- drawing ---- */

static SDL_Renderer *rd;
static float ox, oy; /* panel corner, in scaled pixels */

static void color(int r, int g, int b)
{
    SDL_SetRenderDrawColor(rd, (Uint8)r, (Uint8)g, (Uint8)b, 255);
}

static void text(int col, int row, const char *s)
{
    SDL_RenderDebugText(rd, ox + col * 8.0f, oy + row * 10.0f + 2, s);
}

static void textf(int col, int row, const char *fmt, ...)
{
    char buf[256];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    text(col, row, buf);
}

static void bar(int row, int r, int g, int b, int a)
{
    SDL_FRect f = { ox + 4, oy + row * 10.0f, COLS * 8.0f - 8, 10 };
    SDL_SetRenderDrawColor(rd, (Uint8)r, (Uint8)g, (Uint8)b, (Uint8)a);
    SDL_RenderFillRect(rd, &f);
}

/* Wraps s into lines of at most `width` characters at spaces; returns the number drawn (at most max). */
static int wrapped(int col, int row, int width, int max, const char *s)
{
    char line[COLS + 1];
    int n = 0;
    while (*s && n < max) {
        int len = (int)strlen(s), cut = len <= width ? len : width;
        if (len > width) {
            while (cut > 0 && s[cut] != ' ') cut--;
            if (cut == 0) cut = width;
        }
        memcpy(line, s, (size_t)cut);
        line[cut] = 0;
        text(col, row + n++, line);
        s += cut;
        while (*s == ' ') s++;
    }
    return n;
}

static void draw_row(int row, int selected)
{
    if (selected) {
        bar(row, 40, 80, 160, 255);
    }
    color(selected ? 255 : 220, selected ? 255 : 220, selected ? 255 : 220);
}

static void draw_items(int r0)
{
    int list[128], n = items(list), i, used, size;
    Dev_Inventory(&used, &size);
    color(170, 200, 255);
    textf(2, r0, "Inventory: %d of %d slots used", used, size);
    textf(2, r0 + 1, "Enter: give 1   Shift+Enter: 10   A: %s", all_items ? "evolution items only" : "every item");
    for (i = 0; i < LIST_ROWS && top[page] + i < n; i++) {
        int item = list[top[page] + i], t = Dev_ItemEvolution(item), row = r0 + 3 + i;
        draw_row(row, top[page] + i == sel[page]);
        textf(2, row, "%02X %-15s", item, Dev_ItemName(item));
        if (t >= 0) {
            color(255, 220, 120);
            textf(21, row, "-> %s (%s)", Dev_DigimonName(t), LEVELS[Dev_DigimonLevel(t) <= 5 ? Dev_DigimonLevel(t) : 0]);
        }
    }
    if (n == 0) {
        color(255, 140, 140);
        text(2, r0 + 3, Dev_InGame() ? "no items" : "load your save first");
    }
}

static void draw_partner(int r0)
{
    int i, type = Dev_PartnerType(), level = Dev_DigimonLevel(type);
    color(170, 200, 255);
    textf(2, r0, "%s (%s, type %d)", Dev_DigimonName(type), LEVELS[level <= 5 ? level : 0], type);
    color(150, 150, 150);
    text(2, r0 + 1, "Left/Right: change   Shift: x10");
    for (i = 0; i <= Dev_FieldCount(); i++) {
        int row = r0 + 3 + i;
        draw_row(row, i == sel[page]);
        if (i == Dev_FieldCount()) {
            text(2, row, "Full heal (HP, MP, injury, sickness)");
            continue;
        }
        textf(2, row, "%-15s %5d", Dev_FieldName(i), Dev_FieldGet(i));
        color(150, 150, 150);
        text(25, row, Dev_FieldNote(i));
    }
}

static void draw_evolution(int r0)
{
    int type = Dev_PartnerType(), level = Dev_DigimonLevel(type), t = Dev_EvoThreshold(), p = Dev_EvoPreview();
    color(170, 200, 255);
    textf(2, r0, "%s (%s), evolution timer %d h", Dev_DigimonName(type), LEVELS[level <= 5 ? level : 0],
          Dev_EvoTimer());
    if (t >= 0) {
        textf(2, r0 + 1, "Checked from %d h. Now it would give: %s", t,
              p >= 0 ? Dev_DigimonName(p) : "nothing yet");
    } else {
        text(2, r0 + 1, "This level does not evolve with time.");
    }
    draw_row(r0 + 3, sel[page] == 0);
    textf(2, r0 + 3, "Evolve now if the requirements are met (timer %d)", t >= 0 ? t : 0);
    draw_row(r0 + 4, sel[page] == 1);
    textf(2, r0 + 4, "Evolve into: < %s (%s) >",
          evo_choice >= 0 ? Dev_DigimonName(evo_choice) : "-",
          evo_choice >= 0 ? LEVELS[Dev_DigimonLevel(evo_choice) <= 5 ? Dev_DigimonLevel(evo_choice) : 0] : "-");
    draw_row(r0 + 5, sel[page] == 2);
    if (confirm_die) {
        color(255, 120, 120);
    }
    text(2, r0 + 5, confirm_die ? "Die of old age now: press Enter again to confirm"
                                : "Die of old age now (reborn as a baby)");
    color(150, 150, 150);
    wrapped(2, r0 + 7, COLS - 4, 5, "Enter does the selected line; Left/Right picks the Digimon. Evolving "
            "happens in the field: close the menu while walking around. Items for an original Digimon work only "
            "one level below it; the mod's new Digimon accept any partner.");
}

static void draw_world(int r0)
{
    int d, h, m;
    Dev_Clock(&d, &h, &m);
    color(150, 150, 150);
    text(2, r0, "Left/Right: change   Shift: x10");
    draw_row(r0 + 2, sel[page] == 0);
    textf(2, r0 + 2, "Bits    %7d   (1,000 a step)", Dev_Money());
    draw_row(r0 + 3, sel[page] == 1);
    textf(2, r0 + 3, "Clock   day %d, %02d:%02d   (an hour a step, field only)", d + 1, h, m);
}

void DevMenu_Draw(SDL_Renderer *renderer, int ww, int wh)
{
    SDL_FRect panel;
    float s;
    int i;
    if (!open) {
        return;
    }
    rd = renderer;
    /* the biggest whole-number text scale that fits the panel */
    s = (float)(ww / (COLS * 8) < wh / (ROWS * 10) ? ww / (COLS * 8) : wh / (ROWS * 10));
    s = s < 1 ? 1 : s > 4 ? 4 : s;
    SDL_SetRenderScale(rd, s, s);
    SDL_SetRenderDrawBlendMode(rd, SDL_BLENDMODE_BLEND);
    ox = (ww / s - COLS * 8) / 2;
    oy = (wh / s - ROWS * 10) / 2;
    panel.x = ox;
    panel.y = oy;
    panel.w = COLS * 8.0f;
    panel.h = ROWS * 10.0f;
    SDL_SetRenderDrawColor(rd, 10, 12, 24, 225);
    SDL_RenderFillRect(rd, &panel);
    SDL_SetRenderDrawColor(rd, 90, 140, 230, 255);
    SDL_RenderRect(rd, &panel);
    color(255, 230, 120);
    text(2, 1, "DW12 TEST MENU  (game paused)");
    color(150, 150, 150);
    text(COLS - 17, 1, "F1 / Esc: close");
    for (i = 0; i < PAGES; i++) {
        char tab[24];
        snprintf(tab, sizeof(tab), " %d %s ", i + 1, PAGE_NAMES[i]);
        if (i == page) {
            SDL_FRect f = { ox + (2 + i * 14) * 8.0f - 2, oy + 30, (float)strlen(tab) * 8 + 4, 10 };
            SDL_SetRenderDrawColor(rd, 90, 140, 230, 255);
            SDL_RenderFillRect(rd, &f);
            color(255, 255, 255);
        } else {
            color(170, 170, 170);
        }
        text(2 + i * 14, 3, tab);
    }
    switch (page) {
    case PAGE_ITEMS: draw_items(5); break;
    case PAGE_PARTNER: draw_partner(5); break;
    case PAGE_EVOLUTION: draw_evolution(5); break;
    default: draw_world(5); break;
    }
    if (status_bad) color(255, 140, 140); else color(140, 230, 140);
    wrapped(2, ROWS - 3, COLS - 4, 2, status);
    SDL_SetRenderScale(rd, 1, 1);
}
