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
int Dev_MegaStep(int type, int dir);
int Dev_EvolveInto(int type);
int Dev_Die(void);
int Dev_LoseAllLives(void);
int Dev_Lives(void);
int Dev_LearnAllMoves(void);
void Dev_MovesUsable(int *learned, int *total);
int Dev_Money(void);
void Dev_SetMoney(int v);
void Dev_Clock(int *day, int *hour, int *minute);
int Dev_SetHour(int hour);
int Dev_Trigger(int trigger);
int Dev_SetTrigger(int trigger, int on);
int Dev_RecruitAll(void);
int Dev_RecruitCount(void);
int Dev_RecruitTotal(void);
int Dev_Prosperity(void);
int Dev_SetProsperity(int value);
int Dev_ProsperityFixed(void);
int Dev_ClearProsperity(void);

enum { PAGE_ITEMS, PAGE_PARTNER, PAGE_EVOLUTION, PAGE_WORLD, PAGE_WARP, PAGES };
static const char *const PAGE_NAMES[PAGES] = { "Items", "Partner", "Evolution", "World", "Warp" };

/* gen/warps_gen.c (native_build.py gen_warps): places first, then every screen; screen and arrival exit per row */
extern const int DW12_WARP_COUNT, DW12_WARP_PLACES;
extern const short DW12_WARP_SCREEN[];
extern const signed char DW12_WARP_EXIT[];
extern const char *const DW12_WARP_LABEL[];
int Game_Warp(int screen, int exit);
static const char *const LEVELS[6] = { "-", "Fresh", "In-Training", "Rookie", "Champion", "Ultimate" };

#define COLS 58  /* panel size in characters (464 x 330 pixels: text at 2x in a 960 x 720 window) */
#define ROWS 33
#define LIST_ROWS 22

static int open, page, sel[PAGES], top[PAGES];
static int all_items;      /* items page: every item, not only the evolution items */
static int evo_choice = -1; /* evolution page: the type to evolve into */
static int mega_choice = -1; /* evolution page: the Mega to evolve into */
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
        if (mega_choice < 0 && Dev_InGame()) {
            mega_choice = Dev_MegaStep(-1, 1);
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
    case PAGE_PARTNER: return Dev_FieldCount() + 2; /* + full heal, learn every technique */
    case PAGE_EVOLUTION: return 5; /* check, evolve into, evolve into a Mega, old age, lose all lives */
    case PAGE_WARP: return DW12_WARP_COUNT;
    default: return 11; /* world: bits, clock, game beaten, Triceramon joined, tower floors, recruit all, tower
                           opened, market greeting, prosperity, tower story stage, Gabumon joined (the library) */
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
/* The Battle Tower's floors cleared: triggers 790-799 (floor N cleared = 790 + N - 1; work/maps/TOWER.dws). The
 * count picks File City South's look (its map variants) the next time the screen loads. */
#define TOWER_FIRST_TRIGGER 790
#define TOWER_FLOORS 10

static int tower_floors(void)
{
    int k, n = 0;
    for (k = 0; k < TOWER_FLOORS; k++) {
        n += Dev_Trigger(TOWER_FIRST_TRIGGER + k);
    }
    return n;
}

/* Diaboromon on Jijimon's roof in the plaza (plaza.dws, from 9 floors): trigger 788 = he has vanished (the Tamer
 * pressed X by the house's right side), 767 = his reveal (the camera on him) has been shown. */
#define ROOF_GONE 788
#define ROOF_REVEAL_SHOWN 767

/* The crater's visions seen (FCS01.dws: tier 1-5 by floors cleared, 1-2 / 3-4 / 5-6 / 7-9 / 10: egg -> Kuramon,
 * Kuramon -> Tsumemon, Tsumemon -> Keramon, Keramon -> Infermon, Infermon -> Diaboromon since the 2026-11-12 restage;
 * none at 0; each plays by itself the first time, then asks "again?"; seen: triggers 780, 781, 782, 769, 783) and
 * Jijimon's tower lines heard (jijimon_house*.dws: 630 from 1 floor, 631 from 3, 632 from 7; each once). */
static const int VISION_SEEN[5] = { 780, 781, 782, 769, 783 };
#define JIJI_LINE_FIRST 630

static int vision_tier(int n)
{
    return n >= 10 ? 5 : n >= 7 ? 4 : n >= 5 ? 3 : n >= 3 ? 2 : 1;
}

/* Floors 1..n cleared, the others not (n: 0..10); returns 0 without a loaded game. A change of the count also
 * clears 788 and 767, so from 9 floors he is back on the roof and his reveal plays again on the next entry to the
 * plaza from the market or the Green Gym (the user, 2026-10-20: a save that had seen it never showed it again);
 * and the visions and Jijimon's lines of the new count's stage and every later one, so they play as on a first
 * playthrough (the user, 2026-11-10: a save that had seen them asked "Look into the green light again?" the first
 * time after the floors were set back). Fewer than 10 floors also means the final area is not done: Diaboromon not
 * beaten (789: while set, the city's corruption, Jijimon's absence and the rift's way in are all over), WaruMonzaemon
 * not beaten and his entrance not seen (765, 766: CHAMBER.dws), Jijimon's welcome home not heard (633) (the user,
 * 2026-11-10: "I was at level 6 and nothing in the city had happened", on a save that had beaten Diaboromon). */
static int set_tower_floors(int n)
{
    int k;
    static const int jiji_from[3] = { 1, 3, 7 };
    static const int final_area[4] = { 789, 765, 766, 633 };
    if (n < TOWER_FLOORS) {
        for (k = 0; k < 4; k++) {
            if (!Dev_SetTrigger(final_area[k], 0)) {
                return 0;
            }
        }
    }
    if (n != tower_floors()) {
        if (!Dev_SetTrigger(ROOF_GONE, 0) || !Dev_SetTrigger(ROOF_REVEAL_SHOWN, 0)) {
            return 0;
        }
        for (k = vision_tier(n); k <= 5; k++) {
            if (!Dev_SetTrigger(VISION_SEEN[k - 1], 0)) {
                return 0;
            }
        }
        for (k = 0; k < 3; k++) {   /* the line of the stage n is in, and the later ones */
            if ((k == 2 || n < jiji_from[k + 1]) && !Dev_SetTrigger(JIJI_LINE_FIRST + k, 0)) {
                return 0;
            }
        }
    }
    for (k = 0; k < TOWER_FLOORS; k++) {
        if (!Dev_SetTrigger(TOWER_FIRST_TRIGGER + k, k < n)) {
            return 0;
        }
    }
    return 1;
}

/* The Battle Tower's story in stages (work/maps/market.dws, FCS01.dws, jijimon_house*.dws; the user, 2026-10-25),
 * one row that sets everything a stage implies: the prosperity fixed at the stage's value (Dev_SetProsperity: kept
 * through saving and loading), the floors cleared (790-799: a save with a floor won gets everything open and no
 * scenes) for every stage before "open", and the story triggers: 719 Jijimon's hint heard, 720 WaruMonzaemon's
 * market scene seen, 717 the tower opened (his scene at the tower seen). "open": 717 / 719 / 720 set, the floors as
 * they are, the prosperity from the recruits again. */
static const struct {
    const char *name;
    int pp, hint, market, opened;
} STORY[] = {
    { "before 55 (path closed, nobody there)", 50, 0, 0, 0 },
    { "55: WaruMonzaemon, Drimogemon, Jijimon's hint", 55, 0, 0, 0 },
    { "60: path open, tower being built", 60, 1, 1, 0 },
    { "70: the tower opens", 70, 1, 1, 0 },
    { "open (tower floors as they are)", -1, 1, 1, 1 },
};
#define STORY_STAGES ((int)(sizeof(STORY) / sizeof(STORY[0])))

/* The stage a game is at, as the scripts would see it. */
static int story_stage(void)
{
    int pp;
    if (Dev_Trigger(717) || tower_floors() > 0) {
        return STORY_STAGES - 1;
    }
    pp = Dev_Prosperity();
    return pp < 55 ? 0 : pp < 60 ? 1 : pp < 70 ? 2 : 3;
}

static int set_story_stage(int k)
{
    if (k < STORY_STAGES - 1 && !set_tower_floors(0)) {
        return 0;
    }
    if (!Dev_SetTrigger(719, STORY[k].hint) || !Dev_SetTrigger(720, STORY[k].market) ||
        !Dev_SetTrigger(717, STORY[k].opened)) {
        return 0;
    }
    if (STORY[k].pp >= 0) {
        return Dev_SetProsperity(STORY[k].pp);
    }
    return Dev_ClearProsperity() >= 0;
}

static const char *tower_look(int n)
{
    /* look 1 (the cracks) is the screen's own look from the start */
    return n >= 10 ? "look 4 + Enter?" : n >= 9 ? "look 4: purple rift" : n >= 7 ? "look 3: crater" :
           n >= 4 ? "look 2: buckled" : "look 1: cracks";
}

/* What File City shows at n wins (g11_city / g11_shadows / g11_mist_patch_sources.py, plaza.dws, market.dws), until
 * Diaboromon is beaten (789). */
static const char *city_look(int n)
{
    return n >= 9 ? "+ purple tower, roof scene" : n >= 8 ? "+ Myotismon, Jijimon away" :
           n >= 7 ? "+ mist, music, Cherrymon, Keramon" : n >= 6 ? "+ Soulmon" : n >= 5 ? "+ shadows (night look)" :
           n >= 4 ? "night, Tsumemon" :
           n >= 1 ? "Kuramon" : "as it was";
}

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
        if (s == Dev_FieldCount() + 1) {
            int n, learned, total;
            if (dir == 0 && (n = Dev_LearnAllMoves()) > 0) {
                Dev_MovesUsable(&learned, &total);
                say(0, "Learned all %d techniques. %s can use %d of them: equip up to 3 on the Digimon menu's tech chart.",
                    n, Dev_DigimonName(Dev_PartnerType()), total);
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
            } else if (Dev_DigimonLevel(Dev_PartnerType()) == 5 && target >= 0) {   /* the once-a-day check, due now */
                say(0, "Today's check reset: evolves into %s once you close the menu (in the field).",
                    Dev_DigimonName(target));
            } else if (Dev_DigimonLevel(Dev_PartnerType()) == 5) {
                say(1, "Today's check reset, but no evolution: the requirements are not met yet.");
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
        } else if (s == 2) {   /* the Megas only (Left/Right), Enter evolves */
            if (dir != 0) {
                mega_choice = Dev_MegaStep(mega_choice, dir);
            } else if (mega_choice >= 0 && Dev_EvolveInto(mega_choice)) {
                say(0, "Evolving into %s: close the menu (F1) to watch.", Dev_DigimonName(mega_choice));
            } else if (mega_choice < 0) {
                say(1, "This build has no Megas a partner can be.");
            } else {
                say(1, "Only while walking around in the field (not in a menu, battle, talk or evolution).");
            }
        } else if (s == 3 && dir == 0) {
            if (confirm_die != 3) {
                confirm_die = 3;
                say(1, "Press Enter again: the partner dies of old age and is reborn as a baby.");
            } else {
                Dev_Die();
                confirm_die = 0;
                say(0, "Lifetime 0: it dies of old age once you close the menu (in the field).");
            }
        } else if (s == 4 && dir == 0) {
            if (confirm_die != 4) {
                confirm_die = 4;
                say(1, "Press Enter again: all three lives are lost and the partner dies.");
            } else if (Dev_LoseAllLives()) {
                confirm_die = 0;
                say(0, "Lives 0: it dies once you close the menu (in the field). With no lives left the game picks "
                       "the egg; a Numemon may leave the secret egg.");
            } else {
                confirm_die = 0;
                say(1, "No game loaded yet: load your save first.");
            }
        }
    } else if (page == PAGE_WARP) {
        if (dir == 0) {
            if (Game_Warp(DW12_WARP_SCREEN[s], DW12_WARP_EXIT[s])) {
                say(0, "Going to %s: close the menu (F1).", DW12_WARP_LABEL[s]);
            } else {
                say(1, "Only while walking around in the field (not in a menu, battle, talk or evolution).");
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
        } else if (s == 2 && dir != 0) {
            /* trigger 50 (TRIGGER_BEATEN_GAME_ONCE): the post-game, e.g. Jijimon in File City south */
            if (Dev_SetTrigger(50, !Dev_Trigger(50))) {
                say(0, "Game beaten: %s (change screens to see it)", Dev_Trigger(50) ? "yes" : "no");
            } else {
                say(1, "Load a game first.");
            }
        } else if (s == 3 && dir != 0) {
            /* trigger 771 (the mod's): Triceramon runs his shop in File City south; his recruitment is not decided yet */
            if (Dev_SetTrigger(771, !Dev_Trigger(771))) {
                say(0, "Triceramon joined: %s (change screens to see it)", Dev_Trigger(771) ? "yes" : "no");
            } else {
                say(1, "Load a game first.");
            }
        } else if (s == 4 && dir != 0) {
            int n = tower_floors() + dir * (big ? 10 : 1);
            n = n < 0 ? 0 : n > TOWER_FLOORS ? TOWER_FLOORS : n;
            if (set_tower_floors(n)) {
                say(0, "Tower floors cleared: %d; File City South: %s; File City: %s; roof watcher %s (change screens "
                    "to see it)", n, tower_look(n), city_look(n), Dev_Trigger(ROOF_GONE) ? "gone" :
                    Dev_Trigger(ROOF_REVEAL_SHOWN) ? "revealed" : "not revealed yet");
            } else {
                say(1, "Load a game first.");
            }
        } else if (s == 5 && dir >= 0) {
            /* every Digimon joins File City, as their scripts record it (game/devmenu_game.c Dev_RecruitAll) */
            int pp = Dev_RecruitAll();
            if (pp >= 0) {
                say(0, "All %d Digimon joined the city; prosperity %d (change screens to see it)", Dev_RecruitCount(), pp);
            } else {
                say(1, "Load a game first.");
            }
        } else if (s == 6 && dir != 0) {
            /* trigger 717 (the mod's): WaruMonzaemon has greeted the Tamer at his finished tower and gone in
               (FCS01.dws, at 70 prosperity); it opens the Battle Tower's door (section 53). Off: the scene plays again
               on the next File City South entry with 70 prosperity, and the door is shut until then (unless a floor
               is won: 790; the Tower floors row clears that) */
            if (Dev_SetTrigger(717, !Dev_Trigger(717))) {
                say(0, "Tower opened: %s (%s)", Dev_Trigger(717) ? "yes" : "no",
                    Dev_Trigger(717) ? "the tower's door is open" :
                    Dev_Prosperity() >= 70 ? "his greeting plays on the next File City South entry" :
                    "his greeting plays at 70 prosperity");
            } else {
                say(1, "Load a game first.");
            }
        } else if (s == 7 && dir != 0) {
            /* trigger 720 (the mod's): WaruMonzaemon's greeting in the market (market.dws, at 55 prosperity) has
               been seen. Off: it plays again on the next market entry from the plaza, the roads or the hedge path */
            if (Dev_SetTrigger(720, !Dev_Trigger(720))) {
                say(0, "Market greeting seen: %s (%s)", Dev_Trigger(720) ? "yes" : "no",
                    Dev_Trigger(720) ? "done" : Dev_Prosperity() >= 55 ? "it plays on the next market entry" :
                    "it plays at 55 prosperity");
            } else {
                say(1, "Load a game first.");
            }
        } else if (s == 10 && dir != 0) {
            /* trigger 217 (retail: Gabumon has joined the city): the mod's library only exists with him (the meadow's
               library looks, the "also": 217 rows; FCS01.dws, LIBRARY.dws, room 209). On: his first lines replay
               (634 the library's welcome, 635 the building site's line cleared) */
            if (Dev_SetTrigger(217, !Dev_Trigger(217))) {
                if (Dev_Trigger(217)) {
                    Dev_SetTrigger(634, 0);
                    Dev_SetTrigger(635, 0);
                }
                say(0, "Gabumon joined: %s (%s; change screens to see it)", Dev_Trigger(217) ? "yes" : "no",
                    !Dev_Trigger(217) ? "no library in the meadow" : Dev_Prosperity() >= 70 || Dev_Trigger(717) ||
                    Dev_Trigger(790) ? "the library finished, he is inside" : Dev_Prosperity() >= 60 ?
                    "the library being built, he is outside" : "he is in the Treasure Hunt room until 60");
            } else {
                say(1, "Load a game first.");
            }
        } else if (s == 9 && dir != 0) {
            /* the tower's story stage: one step sets prosperity, floors and story triggers together */
            int k = (story_stage() + dir + STORY_STAGES) % STORY_STAGES;
            if (set_story_stage(k)) {
                say(0, "Tower story: %s; prosperity %d (change screens to see it)", STORY[k].name, Dev_Prosperity());
            } else {
                say(1, "Load a game first.");
            }
        } else if (s == 8) {
            /* pstat 0x01, what the stages read (55: the market greeting; 60: the path open, the tower being built;
               70: the tower finished). Left / Right fix it (game/devmenu_game.c: kept through saving, loading and
               restarting, where the game would recount it from who has joined); Enter: the game's own count again */
            if (dir != 0) {
                int pp = Dev_Prosperity() + dir * (big ? 1 : 5);
                if (Dev_SetProsperity(pp < 0 ? 0 : pp > 100 ? 100 : pp)) {
                    say(0, "Prosperity %d, fixed (change screens to see it; Enter: from recruits again)",
                        Dev_Prosperity());
                } else {
                    say(1, "Load a game first.");
                }
            } else {
                int pp = Dev_ClearProsperity();
                if (pp >= 0) {
                    say(0, "Prosperity %d, from recruits (change screens to see it)", pp);
                } else {
                    say(1, "Load a game first.");
                }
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
    case SDLK_1: case SDLK_2: case SDLK_3: case SDLK_4: case SDLK_5: page = (int)(key - SDLK_1); confirm_die = 0; break;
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
    for (i = 0; i <= Dev_FieldCount() + 1; i++) {
        int row = r0 + 3 + i;
        draw_row(row, i == sel[page]);
        if (i == Dev_FieldCount()) {
            text(2, row, "Full heal (HP, MP, injury, sickness)");
            continue;
        }
        if (i == Dev_FieldCount() + 1) {
            int learned, total;
            Dev_MovesUsable(&learned, &total);
            textf(2, row, "Learn every technique (%s knows %d of its %d)", Dev_DigimonName(type), learned, total);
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
    if (t >= 0 && level == 5) {   /* the mod's Infermon: the game's once-a-day check (g10_line_patch_sources.py) */
        textf(2, r0 + 1, "Checked once a day, at any age. Now it would give: %s",
              p >= 0 ? Dev_DigimonName(p) : "nothing yet");
    } else if (t >= 0) {
        textf(2, r0 + 1, "Checked from %d h. Now it would give: %s", t,
              p >= 0 ? Dev_DigimonName(p) : "nothing yet");
    } else {
        text(2, r0 + 1, "This level does not evolve with time.");
    }
    draw_row(r0 + 3, sel[page] == 0);
    if (t >= 0 && level == 5) {   /* the once-a-day check: Enter makes today's due again */
        text(2, r0 + 3, "Evolve now if the requirements are met (today's check)");
    } else {
        textf(2, r0 + 3, "Evolve now if the requirements are met (timer %d)", t >= 0 ? t : 0);
    }
    draw_row(r0 + 4, sel[page] == 1);
    textf(2, r0 + 4, "Evolve into: < %s (%s) >",
          evo_choice >= 0 ? Dev_DigimonName(evo_choice) : "-",
          evo_choice >= 0 ? LEVELS[Dev_DigimonLevel(evo_choice) <= 5 ? Dev_DigimonLevel(evo_choice) : 0] : "-");
    draw_row(r0 + 5, sel[page] == 2);
    textf(2, r0 + 5, "Evolve into a Mega: < %s >", mega_choice >= 0 ? Dev_DigimonName(mega_choice) : "none in this build");
    draw_row(r0 + 6, sel[page] == 3);
    if (confirm_die == 3) {
        color(255, 120, 120);
    }
    text(2, r0 + 6, confirm_die == 3 ? "Die of old age now: press Enter again to confirm"
                                     : "Die of old age now (reborn as a baby)");
    color(170, 200, 255);
    draw_row(r0 + 7, sel[page] == 4);
    if (confirm_die == 4) {
        color(255, 120, 120);
    }
    textf(2, r0 + 7, confirm_die == 4 ? "Lose all 3 lives now: press Enter again to confirm"
                                      : "Lose all 3 lives now (lives %d; dies, the game picks the egg)", Dev_Lives());
    color(150, 150, 150);
    wrapped(2, r0 + 9, COLS - 4, 5, "Enter does the selected line; Left/Right picks the Digimon. Evolving "
            "happens in the field: close the menu while walking around. Items for an original Digimon work only "
            "one level below it; the mod's new Digimon accept any partner.");
}

static void draw_warp(int r0)
{
    int i;
    color(170, 200, 255);
    text(2, r0, "Enter: go there (when you close the menu)");
    color(150, 150, 150);
    text(2, r0 + 1, "Places first, then every screen by number");
    for (i = 0; i < LIST_ROWS && top[page] + i < DW12_WARP_COUNT; i++) {
        int k = top[page] + i, row = r0 + 3 + i;
        draw_row(row, k == sel[page]);
        if (k < DW12_WARP_PLACES) {
            color(255, 220, 120);
        }
        textf(2, row, "%.54s", DW12_WARP_LABEL[k]);
    }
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
    draw_row(r0 + 4, sel[page] == 2);
    textf(2, r0 + 4, "Game beaten  %s   (trigger 50: the post-game)", Dev_Trigger(50) ? "yes" : "no");
    draw_row(r0 + 5, sel[page] == 3);
    textf(2, r0 + 5, "Triceramon joined  %s   (trigger 771: his shop)", Dev_Trigger(771) ? "yes" : "no");
    draw_row(r0 + 6, sel[page] == 4);
    textf(2, r0 + 6, "Tower floors %2d  (%s; roof watcher %s)", tower_floors(), tower_look(tower_floors()),
          Dev_Trigger(ROOF_GONE) ? "gone" : Dev_Trigger(ROOF_REVEAL_SHOWN) ? "revealed" : "not revealed");
          /* 790-799, 788, 767 */
    draw_row(r0 + 7, sel[page] == 5);
    textf(2, r0 + 7, "Recruit all Digimon   (%d of %d joined, prosperity %d)", Dev_RecruitCount(), Dev_RecruitTotal(),
          Dev_Prosperity());
    draw_row(r0 + 8, sel[page] == 6);
    textf(2, r0 + 8, "Tower opened  %s   (trigger 717: replay his greeting)", Dev_Trigger(717) ? "yes" : "no");
    draw_row(r0 + 9, sel[page] == 7);
    textf(2, r0 + 9, "Market greeting seen  %s   (trigger 720: replay it)", Dev_Trigger(720) ? "yes" : "no");
    draw_row(r0 + 10, sel[page] == 8);
    textf(2, r0 + 10, "Prosperity %3d  (%s)", Dev_Prosperity(),
          Dev_ProsperityFixed() ? "fixed; Enter: from recruits" : "from recruits; Left/Right: fix");
    draw_row(r0 + 11, sel[page] == 9);
    textf(2, r0 + 11, "Tower story  %s", STORY[story_stage()].name);
    draw_row(r0 + 12, sel[page] == 10);
    textf(2, r0 + 12, "Gabumon joined  %s   (trigger 217: the library)", Dev_Trigger(217) ? "yes" : "no");
}

void DevMenu_Draw(SDL_Renderer *renderer, int ww, int wh)
{
    SDL_FRect panel;
    float s;
    int i, tx;
    char tab[24];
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
    for (i = 0, tx = 2; i < PAGES; i++, tx += (int)strlen(tab) + 1) {   /* tabs end to end */
        snprintf(tab, sizeof(tab), " %d %s ", i + 1, PAGE_NAMES[i]);
        if (i == page) {
            SDL_FRect f = { ox + tx * 8.0f - 2, oy + 30, (float)strlen(tab) * 8 + 4, 10 };
            SDL_SetRenderDrawColor(rd, 90, 140, 230, 255);
            SDL_RenderFillRect(rd, &f);
            color(255, 255, 255);
        } else {
            color(170, 170, 170);
        }
        text(tx, 3, tab);
    }
    switch (page) {
    case PAGE_ITEMS: draw_items(5); break;
    case PAGE_PARTNER: draw_partner(5); break;
    case PAGE_EVOLUTION: draw_evolution(5); break;
    case PAGE_WARP: draw_warp(5); break;
    default: draw_world(5); break;
    }
    if (status_bad) color(255, 140, 140); else color(140, 230, 140);
    wrapped(2, ROWS - 3, COLS - 4, 2, status);
    SDL_SetRenderScale(rd, 1, 1);
}
