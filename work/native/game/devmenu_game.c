/* Native-only game side of the test menu (host/devmenu.c, F1): reads and changes the partner, the inventory, money
 * and the clock with the game's own data and functions. Called on the game thread while the game is paused between
 * two frames; only plain values and the game's ASCII names cross to the host. */
#include <stdio.h>
#include <string.h>

#include <libgs.h>

#include <dw/anim.h>
#include <dw/btl.h>
#include <dw/clock.h>
#include <dw/entity.h>
#include <dw/evl.h>
#include <dw/item.h>
#include <dw/model.h>
#include <dw/params.h>
#include <dw/script.h>

#ifndef NUM_ORIGINAL_DIGIMON
#define NUM_ORIGINAL_DIGIMON NUM_DIGIMON /* vanilla: no added types */
#endif

extern int8_t TAMER_STATE, PARTNER_STATE;
extern int16_t EVOLUTION_TARGET;
extern uint8_t EVOLUTION_ITEM_TARGET[44];
extern int32_t HAS_IMMORTAL_HOUR;
extern int8_t IMMORTAL_HOUR;
extern int16_t DAY;
void partnerSetState(int32_t state);
void tamerSetState(int32_t state);
int32_t isTriggerSet(uint16_t trigger);
void setTrigger(uint16_t trigger);
void unsetTrigger(uint16_t trigger);
int16_t getFreshEvolutionTarget(int32_t currentDigimon);
int16_t getInTrainingEvolutionTarget(int32_t currentDigimon);
int16_t getRookieEvolutionTarget(int32_t currentDigimon);
int16_t getChampionEvolutionTarget(int32_t currentDigimon);

#define BASE PARTNER_ENTITY.digimonEntity.stats.base
#define CURRENT PARTNER_ENTITY.digimonEntity.stats.current

/* A game is loaded: the Tamer stands on a map. */
int Dev_InGame(void)
{
    int type = (int)PARTNER_ENTITY.digimonEntity.entity.type;
    return TAMER_ENTITY.entity.posData != NULL && type > 0 && type < NUM_DIGIMON;
}

/* The Tamer walks freely in the field with the partner in its normal state: what evolving and the clock need. */
int Dev_InField(void)
{
    return Dev_InGame() && GAME_STATE == 0 && TAMER_STATE == 0 && IS_SCRIPT_PAUSED == 1 && PARTNER_STATE == 1;
}

int Dev_PartnerType(void)
{
    return (int)PARTNER_ENTITY.digimonEntity.entity.type;
}

const char *Dev_DigimonName(int type)
{
    return type >= 0 && type < NUM_DIGIMON ? DIGIMON_NAME(type) : "?";
}

int Dev_DigimonLevel(int type)
{
    return type >= 0 && type < NUM_DIGIMON ? DIGIMON_DATA[type].level : 0;
}

/* ---- partner values (the PCSX-Redux evolution test window's list, and a few more) ---- */

enum { F_HP, F_MP, F_OFF, F_DEF, F_SPEED, F_BRAINS, F_WEIGHT, F_CARE, F_DISCIPLINE, F_HAPPINESS, F_BATTLES,
       F_EVO_TIMER, F_LIFETIME, F_AGE, F_TIREDNESS, F_VIRUS, F_LIVES, F_COUNT };

static const struct {
    const char *name;
    int step, lo, hi;
    const char *note;
} FIELDS[F_COUNT] = {
    { "HP", 100, 1, 9999, "max; requirements use HP/10" },
    { "MP", 100, 1, 9999, "max; requirements use MP/10" },
    { "Offense", 10, 1, 999, "" },
    { "Defense", 10, 1, 999, "" },
    { "Speed", 10, 1, 999, "" },
    { "Brains", 10, 1, 999, "" },
    { "Weight", 5, 1, 99, "" },
    { "Care mistakes", 1, 0, 99, "" },
    { "Discipline", 10, 0, 100, "" },
    { "Happiness", 10, -100, 100, "" },
    { "Battles", 5, 0, 999, "" },
    { "Evolution timer", 1, 0, 999, "hours since the last evolution" },
    { "Lifetime left", 12, 0, 999, "hours; 0: dies of old age" },
    { "Age", 1, 0, 99, "days" },
    { "Tiredness", 10, 0, 100, "" },
    { "Virus bar", 1, 0, 16, "16: turns into Sukamon" },
    { "Lives", 1, 0, 3, "a lost story battle or 12 h sick: -1; at 0 the game picks the egg" },
};

int Dev_FieldCount(void)
{
    return F_COUNT;
}

const char *Dev_FieldName(int f)
{
    return f >= 0 && f < F_COUNT ? FIELDS[f].name : "";
}

const char *Dev_FieldNote(int f)
{
    return f >= 0 && f < F_COUNT ? FIELDS[f].note : "";
}

int Dev_FieldStep(int f)
{
    return f >= 0 && f < F_COUNT ? FIELDS[f].step : 1;
}

static int16_t *field(int f)
{
    switch (f) {
    case F_HP: return &BASE.hp;
    case F_MP: return &BASE.mp;
    case F_OFF: return &BASE.off;
    case F_DEF: return &BASE.def;
    case F_SPEED: return &BASE.speed;
    case F_BRAINS: return &BASE.brain;
    case F_WEIGHT: return &PARTNER_PARA.weight;
    case F_CARE: return &PARTNER_PARA.careMistakes;
    case F_DISCIPLINE: return &PARTNER_PARA.discipline;
    case F_HAPPINESS: return &PARTNER_PARA.happiness;
    case F_BATTLES: return &PARTNER_PARA.battles;
    case F_EVO_TIMER: return &PARTNER_PARA.evoTimer;
    case F_LIFETIME: return &PARTNER_PARA.remainingLifetime;
    case F_AGE: return &PARTNER_PARA.age;
    case F_TIREDNESS: return &PARTNER_PARA.tiredness;
    case F_VIRUS: return &PARTNER_PARA.virusBar;
    default: return NULL;
    }
}

int Dev_FieldGet(int f)
{
    if (f == F_LIVES) {   /* an int8_t in PARTNER_ENTITY, not PARTNER_PARA */
        return PARTNER_ENTITY.lives;
    }
    int16_t *p = field(f);
    return p != NULL ? *p : 0;
}

void Dev_FieldSet(int f, int v)
{
    int16_t *p = field(f);
    if ((p == NULL && f != F_LIVES) || !Dev_InGame()) {
        return;
    }
    v = v < FIELDS[f].lo ? FIELDS[f].lo : v > FIELDS[f].hi ? FIELDS[f].hi : v;
    if (f == F_LIVES) {
        PARTNER_ENTITY.lives = (int8_t)v;
        return;
    }
    *p = (int16_t)v;
    /* the current HP and MP stay within the maximum */
    if (f == F_HP && CURRENT.currentHP > BASE.hp) {
        CURRENT.currentHP = BASE.hp;
    }
    if (f == F_MP && CURRENT.currentMP > BASE.mp) {
        CURRENT.currentMP = BASE.mp;
    }
}

/* HP and MP to the maximum, injury and sickness cured (as the Medicine and Bandage items do: item.c). */
int Dev_Heal(void)
{
    if (!Dev_InGame()) {
        return 0;
    }
    CURRENT.currentHP = BASE.hp;
    CURRENT.currentMP = BASE.mp;
    PARTNER_PARA.condition &= ~(CONDITION_INJURED | CONDITION_SICK);
    PARTNER_PARA.injuryTimer = 0;
    PARTNER_PARA.sicknessTimer = 0;
    return 1;
}

/* ---- items ---- */

/* The item's name, or NULL for an empty item slot. */
const char *Dev_ItemName(int item)
{
    if (item < 0 || item >= 128 || ITEM_NAME(item)[0] == 0) {
        return NULL;
    }
    return ITEM_NAME(item);
}

/* The Digimon an evolution item turns the partner into (handleEvoItems), or -1. */
int Dev_ItemEvolution(int item)
{
    if (item < 0 || item >= 128 || ITEM_FUNCTIONS[item] != (ItemFunction)handleEvoItems) {
        return -1;
    }
    switch (item) {
    case 0x7D: return 0x40;
    case 0x7E: return 0x3F;
    case 0x7F: return 0x41;
    default: return item >= 0x47 && item - 0x47 < 44 ? EVOLUTION_ITEM_TARGET[item - 0x47] : -1;
    }
}

/* An item for an original Digimon works only one level below it (handleEvoItems); the mod's new ones always. */
int Dev_ItemEvolutionUsable(int item)
{
    int t = Dev_ItemEvolution(item);
    if (t < 0 || !Dev_InGame()) {
        return 0;
    }
    return t >= NUM_ORIGINAL_DIGIMON || DIGIMON_DATA[t].level - 1 == DIGIMON_DATA[Dev_PartnerType()].level;
}

/* Gives `count` of an item with the game's giveItem; returns 0 when the inventory has no room. */
int Dev_GiveItem(int item, int count)
{
    if (!Dev_InGame() || Dev_ItemName(item) == NULL) {
        return 0;
    }
    return giveItem((uint8_t)item, (uint8_t)count);
}

void Dev_Inventory(int *used, int *size)
{
    int i;
    *used = 0;
    *size = INVENTORY.size <= 30 ? INVENTORY.size : 30;
    for (i = 0; i < *size; i++) {
        *used += INVENTORY.types.array[i] != 0xFF;
    }
}

/* ---- evolution ---- */

/* The evolution timer the partner's level needs before the game checks the requirements (partner_impl.c), or -1. */
/* An Ultimate with an evolution of its own (the mod's Infermon since the 2026-11-12 restage): the game checks it once
 * per in-game day (g10_line_patch_sources.py: tickConditions, the day last checked in PARTNER_PARA.unused5 as
 * age + 1), not by the timer. 0 in a build without the mod's partner rows. */
int Dev_DailyEvolver(int type)
{
#ifdef PARTNER_ROW
    int i;
    if (type <= 0 || type >= NUM_DIGIMON || Dev_DigimonLevel(type) != 5) {
        return 0;
    }
    for (i = 0; i < 6; i++) {
        if ((uint8_t)EVOLUTION_PATHS[PARTNER_ROW(type) - 1].to[i] != 0xFF) {
            return 1;
        }
    }
#else
    (void)type;
#endif
    return 0;
}

int Dev_EvoThreshold(void)
{
    static const int hours[6] = { -1, 6, 24, 72, 144, -1 };
    int level = Dev_InGame() ? Dev_DigimonLevel(Dev_PartnerType()) : 0;
    if (level == 5 && Dev_DailyEvolver(Dev_PartnerType())) {
        return 0;   /* checked once a day, whatever the timer */
    }
    return level >= 1 && level <= 5 ? hours[level] : -1;
}

int Dev_EvoTimer(void)
{
    return PARTNER_PARA.evoTimer;
}

/* What the game's evolution check gives right now (the same functions, the timer kept), or -1. */
int Dev_EvoPreview(void)
{
    int type = Dev_PartnerType(), level, r = -1;
    int16_t timer = PARTNER_PARA.evoTimer;
    if (!Dev_InGame()) {
        return -1;
    }
    level = Dev_DigimonLevel(type);
    switch (level) {
    case 1: r = getFreshEvolutionTarget(type); break; /* -1 for a type it does not know (native_build.py); it
                                                          clears the timer: put back below */
    case 2: r = getInTrainingEvolutionTarget(type); break;
    case 3: r = getRookieEvolutionTarget(type); break;
    case 4: r = getChampionEvolutionTarget(type); break;
    case 5: r = Dev_DailyEvolver(type) ? getChampionEvolutionTarget(type) : -1; break;   /* the daily check's */
    default: break;
    }
    PARTNER_PARA.evoTimer = timer;
    return r >= 0 && r < NUM_DIGIMON ? r : -1;
}

/* The hour after an evolution protects the partner from evolving and dying (partner_impl.c); the menu's "now"
 * actions end it, as the game itself does once the hour has passed. */
static void end_immortal_hour(void)
{
    HAS_IMMORTAL_HOUR = 0;
    IMMORTAL_HOUR = -1;
}

/* Raises the evolution timer to the level's threshold: the game evolves the partner as soon as it runs its check
 * (every frame in the field) and the requirements are met. Returns the threshold, or -1. */
int Dev_EvolveCheck(void)
{
    int t = Dev_EvoThreshold();
    if (t < 0) {
        return -1;
    }
    if (Dev_DailyEvolver(Dev_PartnerType())) {
        PARTNER_PARA.unused5 = 0;   /* today's check not done yet: the game runs it at once */
    }
    if (PARTNER_PARA.evoTimer < t) {
        PARTNER_PARA.evoTimer = (int16_t)t;
    }
    end_immortal_hour();
    return t;
}

/* A type the partner can be: a raisable original (1..65, with a model) or one of the mod's added types, but not a
   retired one (G3's DW12_RETIRED_TYPE, species.json "retired_to": Crabmon, a stub since 2026-11-19; a saved one loads
   as its stand-in, so the menu does not offer it either). */
static int partner_type(int t)
{
    if (t <= 0 || t >= NUM_DIGIMON || (t >= NUM_PARTNER_DIGIMON && t < NUM_ORIGINAL_DIGIMON)) {
        return 0;
    }
#ifdef DW12_RETIRED_TYPE
    if (DW12_RETIRED_TYPE(t)) {
        return 0;
    }
#endif
    return DIGIMON_DATA[t].boneCount > 0 && DIGIMON_DATA[t].level >= 1 && DIGIMON_DATA[t].level <= 5;
}

/* The next partner type after `type` going `dir` (+1 or -1), wrapping. */
int Dev_PartnerTypeStep(int type, int dir)
{
    int i, t = type;
    for (i = 0; i < NUM_DIGIMON; i++) {
        t = (t + dir + NUM_DIGIMON) % NUM_DIGIMON;
        if (partner_type(t)) {
            return t;
        }
    }
    return type;
}

/* The Megas a partner can be (the user, 2026-10-31: "add to the f1 board ability to evolve into the megas"): DW1 has
   no Mega level, so they go by name; a name the build lacks (vanilla) is skipped, and a name used twice (the final
   boss's 1.5x Diaboromon) counts once, its first type. Machinedramon is left out: an enemy type, no partner data. */
static const char *const MEGA_NAMES[] = {"WarGreymon", "SaberLeomon", "Diaboromon", "MetalGarurumon", "Seraphimon",
                                         "Magnadramon", "Phoenixmon", "H-Kabuterimon", "HerculesKabuterimon",
                                         "MetalEtemon"};

static int mega_type(int k)
{
    int t;
    for (t = 1; t < NUM_DIGIMON; t++) {
        if (partner_type(t) && strcmp(DIGIMON_NAME(t), MEGA_NAMES[k]) == 0) {
            return t;
        }
    }
    return -1;
}

/* The next Mega after `type` going `dir` (+1 or -1) in MEGA_NAMES' order, wrapping; -1 when there is none. A type
   that is not a Mega starts the walk from the list's end. */
int Dev_MegaStep(int type, int dir)
{
    int n = (int)(sizeof(MEGA_NAMES) / sizeof(MEGA_NAMES[0])), k, i, cur = -1;
    for (k = 0; k < n; k++) {
        if (type >= 0 && mega_type(k) == type) {
            cur = k;
            break;
        }
    }
    for (i = 1; i <= n; i++) {
        k = cur < 0 ? (dir > 0 ? i - 1 : n - i) : ((cur + dir * i) % n + n) % n;
        if (mega_type(k) >= 0) {
            return mega_type(k);
        }
    }
    return -1;
}

/* Evolves the partner into `type` the way an evolution item does (item.c: EVOLUTION_TARGET, Tamer state 6 so he
   stands still through the scene, partner state 13). */
int Dev_EvolveInto(int type)
{
    if (!Dev_InField() || !partner_type(type)) {
        return 0;
    }
    EVOLUTION_TARGET = (int16_t)type;
    tamerSetState(6);
    partnerSetState(13);
    return 1;
}

/* The Evolution page's "Evolution scene: off": the same evolution without the scene, at once. What the scene does
   besides its pictures (evl.c getEvoSequenceState, EVL_tickEvoSequence, partner.c partnerTickEvolving): the new
   Digimon's TIM and MMD staged in the evolution buffer (loadMMDAsync, waited for as the scene does at frame 0x11c),
   EVL_applyEvolution (stats, weight, lifetime, techs, the model through initializeEvolvedPartner, the raised flag,
   the evolution timer), its voice and battle sounds (the scene's loadVLALL + readVBALLSection: loadPartnerSounds),
   the map's TFS read again into GENERAL_BUFFER, which the sounds passed through, EVOLUTION_TARGET back to -1 and the
   partner back to its normal state. The game clock, the Tamer and the camera are not stopped, so nothing to give
   back. Returns 0 when not walking freely in the field or the type is not one a partner can be. */
extern EvoSequenceData EVO_SEQUENCE_DATA;
extern unsigned char Native_EvoModelBuffer[];   /* game/model_room.c: the evolution's staging area */
extern uint8_t CURRENT_SCREEN;
void EVL_applyEvolution(Entity *entity, Stats *stats, PartnerPara *para, int16_t digimonId);
int32_t loadPartnerSounds(int32_t type);
void readMapTFS(int32_t mapId);
void tickFileReadQueue(int32_t unused);
int Dev_AnimActive(void);

int Dev_EvolveInstant(int type)
{
    uint8_t loading = 0;
    int target, k;
    if (!Dev_InField() || !partner_type(type) || Dev_AnimActive()) {
        return 0;
    }
#ifdef PARTNER_ROW
    target = EVOLUTION_STATS_GAINS[PARTNER_ROW(type)].targetDigimon;   /* the scene's digimonId */
#else
    target = EVOLUTION_STATS_GAINS[type].targetDigimon;
#endif
    if (target <= 0 || target >= NUM_DIGIMON) {
        return 0;
    }
    EVOLUTION_TARGET = (int16_t)type;
    loadMMDAsync(target, 3, (int32_t)(uintptr_t)Native_EvoModelBuffer, &EVO_SEQUENCE_DATA.modelData, &loading);
    for (k = 0; loading != 0 && k < 1000000; k++) {
        tickFileReadQueue(0);
    }
    if (loading != 0) {
        printf("[dev] instant evolution: the model of type %d did not load\n", target);
        EVOLUTION_TARGET = -1;
        return 0;
    }
    EVL_applyEvolution(ENTITY_TABLE[1], &PARTNER_ENTITY.digimonEntity.stats, &PARTNER_PARA, (int16_t)type);
    loadPartnerSounds(target);
    readMapTFS(CURRENT_SCREEN);
    EVOLUTION_TARGET = -1;
    partnerSetState(1);
    startAnimation(&PARTNER_ENTITY.digimonEntity.entity, 0);
    printf("[dev] instant evolution into %s (type %d)\n", DIGIMON_NAME(Dev_PartnerType()), Dev_PartnerType());
    return 1;
}

/* Lifetime to 0: the game's own death of old age follows once the Tamer is back in control (tickDeathCondition). */
int Dev_Die(void)
{
    if (!Dev_InGame()) {
        return 0;
    }
    PARTNER_PARA.remainingLifetime = 0;
    end_immortal_hour();
    return 1;
}

int Dev_Lives(void)
{
    return Dev_InGame() ? PARTNER_ENTITY.lives : 0;
}

/* All three lives lost: lives 0 and lifetime 0, as the game does when the last one goes (script_interp.c after a lost
   story battle). It dies once the Tamer is back in control, and with no lives left the game picks the egg itself (a
   Numemon may leave the secret egg: Kuramon since the 2026-11-12 restage). */
int Dev_LoseAllLives(void)
{
    if (!Dev_InGame()) {
        return 0;
    }
    PARTNER_ENTITY.lives = 0;
    PARTNER_PARA.remainingLifetime = 0;
    end_immortal_hour();
    return 1;
}

/* ---- techniques ---- */

void learnMove(int32_t move);
int32_t hasMove(int32_t move);

#define LAST_TAUGHT_MOVE 0x39 /* ids 0-57: the technique chart's cells (game_menu.c); 58+ are finishers */

/* A technique the learned field can hold: one of the game's own taught ids, or a mod technique (id 122+, the
   field's last word) that some Digimon's list holds (none in a vanilla build, where those bits stay alone). */
static int taught(int id)
{
    int t, i;
    if (id >= 0 && id <= LAST_TAUGHT_MOVE) {
        return 1;
    }
    if (id < 122 || id > 127) {
        return 0;
    }
    for (t = 0; t < NUM_DIGIMON; t++) {
        for (i = 0; i < 16; i++) {
            if (DIGIMON_DATA[t].moves[i] == id) {
                return 1;
            }
        }
    }
    return 0;
}

/* Learn every technique (learnMove: two pairs of ids share their bits, as in the game): the Tamer menu's technique
   chart then lets the partner equip any one its own list holds. Returns how many ids were learned. */
int Dev_LearnAllMoves(void)
{
    int id, n = 0;
    if (!Dev_InGame()) {
        return 0;
    }
    for (id = 0; id < 128; id++) {
        if (taught(id)) {
            learnMove(id);
            n++;
        }
    }
    return n;
}

/* The partner's own list: how many techniques it holds that can be learned (finishers excluded), and how many of
   them are learned now. */
void Dev_MovesUsable(int *learned, int *total)
{
    int i, type = Dev_PartnerType();
    *learned = *total = 0;
    if (!Dev_InGame() || type < 0 || type >= NUM_DIGIMON) {
        return;
    }
    for (i = 0; i < 16; i++) {
        int id = DIGIMON_DATA[type].moves[i];
        if (id != 0xff && taught(id)) {
            (*total)++;
            *learned += hasMove(id) ? 1 : 0;
        }
    }
}

/* ---- money and clock ---- */

int Dev_Money(void)
{
    return MONEY;
}

void Dev_SetMoney(int v)
{
    if (Dev_InGame()) {
        MONEY = v < 0 ? 0 : v > 999999 ? 999999 : v;
    }
}

void Dev_Clock(int *day, int *hour, int *minute)
{
    *day = DAY;
    *hour = HOUR;
    *minute = MINUTE;
}

/* Moves the clock to `hour` with the game's advanceToTime (an earlier hour is the next day). */
int Dev_SetHour(int hour)
{
    if (!Dev_InField()) {
        return 0;
    }
    advanceToTime((hour % 24 + 24) % 24, MINUTE);
    return 1;
}

/* A story trigger (the World page's "Game beaten" switch is trigger 50). */
int Dev_Trigger(int trigger)
{
    return Dev_InGame() && isTriggerSet((uint16_t)trigger) == 1;
}

int Dev_SetTrigger(int trigger, int on)
{
    if (!Dev_InGame()) {
        return 0;
    }
    if (on) {
        setTrigger((uint16_t)trigger);
    } else {
        unsetTrigger((uint16_t)trigger);
    }
    return 1;
}

/* ---- File City's recruits (the World page's "Recruit all Digimon") ----
 * Every Digimon that can join File City, with the triggers its retail script sets at its "<X> joins the city!" point
 * (the US scripts, work/tools/dw1_script_disasm.py): trigger 200 + its type always, plus what that point sets with
 * it. Where a Digimon can join in several places, one of them (the script named): Mojyamon's 107 is the Freezeland
 * one of script 129 (each place hides its own Mojyamon), Nanimon's 333 the place of script 109 (each of five places
 * has its trigger; pstat 0x15 counts the Nanimon found, 1 after the first, which is the one that joins). Devimon,
 * Airdramon and MetalGreymon join at the game's end (script 184 also sets trigger 50 there, the World page's own
 * "Game beaten" switch: not set here). Prosperity is the game's own sum (recalculatePPandArena: Rookie 1,
 * Champion 2, Ultimate 3, Numemon / Sukamon / Nanimon 1), which the scripts also add up as each one joins. */
void recalculatePPandArena(void);

static const struct {
    const char *name;
    uint16_t triggers[3];
} RECRUITS[] = {
    { "Agumon", { 203 } }, { "Betamon", { 204 } }, { "Greymon", { 205, 87 } }, { "Devimon", { 206 } },
    { "Airdramon", { 207 } }, { "Tyrannomon", { 208 } }, { "Meramon", { 209 } }, { "Seadramon", { 210 } },
    { "Numemon", { 211 } }, { "MetalGreymon", { 212 } }, { "Mamemon", { 213 } }, { "Monzaemon", { 214 } },
    { "Gabumon", { 217 } }, { "Elecmon", { 218 } }, { "Kabuterimon", { 219 } }, { "Angemon", { 220 } },
    { "Birdramon", { 221 } }, { "Garurumon", { 222 } }, { "Frigimon", { 223 } }, { "Whamon", { 224 } },
    { "Vegiemon", { 225 } }, { "SkullGreymon", { 226, 129, 266 } }, { "MetalMamemon", { 227 } },
    { "Vademon", { 228 } }, { "Patamon", { 231 } }, { "Kunemon", { 232 } }, { "Unimon", { 233 } },
    { "Ogremon", { 234 } }, { "Shellmon", { 235 } }, { "Centarumon", { 236 } }, { "Bakemon", { 237 } },
    { "Drimogemon", { 238 } }, { "Sukamon", { 239 } }, { "Andromon", { 240 } }, { "Giromon", { 241 } },
    { "Etemon", { 242 } }, { "Biyomon", { 245 } }, { "Palmon", { 246 } }, { "Monochromon", { 247 } },
    { "Leomon", { 248 } }, { "Coelamon", { 249 } }, { "Kokatorimon", { 250 } }, { "Kuwagamon", { 251 } },
    { "Mojyamon", { 252, 107 } }, { "Nanimon", { 253, 48, 333 } }, { "Megadramon", { 254 } },
    { "Piximon", { 255 } }, { "Digitamamon", { 256 } }, { "Penguinmon", { 257 } }, { "Ninjamon", { 258 } },
};
#define RECRUIT_COUNT ((int)(sizeof(RECRUITS) / sizeof(RECRUITS[0])))

int Dev_RecruitTotal(void)
{
    return RECRUIT_COUNT;
}

/* How many have joined (their trigger 200 + type set). */
int Dev_RecruitCount(void)
{
    int i, n = 0;
    if (!Dev_InGame()) {
        return 0;
    }
    for (i = 0; i < RECRUIT_COUNT; i++) {
        n += isTriggerSet(RECRUITS[i].triggers[0]) == 1;
    }
    return n;
}

/* The city's prosperity points (pstat 0x01, what Jijimon reads out). */
int Dev_Prosperity(void)
{
    return Dev_InGame() ? readPStat(1) : 0;
}

/* A fixed prosperity for testing the tower's stages (55 / 60 / 70): pstat 0x0F = 0x80 | the value. The game recounts
   prosperity from who has joined whenever it loads, saves or Recruit all runs (recalculatePPandArena); the native
   build's fix there (native_build.py) gives the fixed value instead while bit 0x80 is set. 0x0F is one of the saved
   pstats (0x00-0x22 go into the save) that no script or game code uses, so the value stays through saving, loading
   and restarting. */
#define DEV_PP_FIXED 0x0f

int Dev_ProsperityFixed(void)
{
    return Dev_InGame() && (readPStat(DEV_PP_FIXED) & 0x80) != 0;
}

int Dev_SetProsperity(int value)
{
    if (!Dev_InGame()) {
        return 0;
    }
    value = value < 0 ? 0 : value > 100 ? 100 : value;
    writePStat(DEV_PP_FIXED, 0x80 | value);
    writePStat(1, value);
    return 1;
}

/* Back to the game's own count, recounted at once; returns it, or -1 without a game. */
int Dev_ClearProsperity(void)
{
    if (!Dev_InGame()) {
        return -1;
    }
    writePStat(DEV_PP_FIXED, 0);
    recalculatePPandArena();
    return readPStat(1);
}

/* Every Digimon joins File City as its script records it; returns the prosperity, or -1 without a game. Who had
   joined already keeps what it had; the city's screens show it from the next screen change. */
int Dev_RecruitAll(void)
{
    int i, k;
    if (!Dev_InGame()) {
        return -1;
    }
    for (i = 0; i < RECRUIT_COUNT; i++) {
        if (isTriggerSet(RECRUITS[i].triggers[0]) == 1) {
            continue;
        }
        if (RECRUITS[i].triggers[0] == 253 && readPStat(0x15) == 0) {
            writePStat(0x15, 1); /* Nanimon: the first one found joins */
        }
        for (k = 0; k < 3 && RECRUITS[i].triggers[k] != 0; k++) {
            setTrigger(RECRUITS[i].triggers[k]);
        }
    }
    recalculatePPandArena();
    return readPStat(1);
}
