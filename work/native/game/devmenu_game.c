/* Native-only game side of the test menu (host/devmenu.c, F1): reads and changes the partner, the inventory, money
 * and the clock with the game's own data and functions. Called on the game thread while the game is paused between
 * two frames; only plain values and the game's ASCII names cross to the host. */
#include <stdio.h>
#include <string.h>

#include <libgs.h>

#include <dw/btl.h>
#include <dw/clock.h>
#include <dw/entity.h>
#include <dw/item.h>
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
       F_EVO_TIMER, F_LIFETIME, F_AGE, F_TIREDNESS, F_VIRUS, F_COUNT };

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
    int16_t *p = field(f);
    return p != NULL ? *p : 0;
}

void Dev_FieldSet(int f, int v)
{
    int16_t *p = field(f);
    if (p == NULL || !Dev_InGame()) {
        return;
    }
    v = v < FIELDS[f].lo ? FIELDS[f].lo : v > FIELDS[f].hi ? FIELDS[f].hi : v;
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
int Dev_EvoThreshold(void)
{
    static const int hours[6] = { -1, 6, 24, 72, 144, -1 };
    int level = Dev_InGame() ? Dev_DigimonLevel(Dev_PartnerType()) : 0;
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
    case 1:
        if (type == 0x01 || type == 0x0F || type == 0x1D || type == 0x2B) {
            r = getFreshEvolutionTarget(type); /* it clears the timer: put back below */
        }
        break;
    case 2: r = getInTrainingEvolutionTarget(type); break;
    case 3: r = getRookieEvolutionTarget(type); break;
    case 4: r = getChampionEvolutionTarget(type); break;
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
    if (PARTNER_PARA.evoTimer < t) {
        PARTNER_PARA.evoTimer = (int16_t)t;
    }
    end_immortal_hour();
    return t;
}

/* A type the partner can be: a raisable original (1..65, with a model) or one of the mod's added types. */
static int partner_type(int t)
{
    if (t <= 0 || t >= NUM_DIGIMON || (t >= NUM_PARTNER_DIGIMON && t < NUM_ORIGINAL_DIGIMON)) {
        return 0;
    }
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

/* Evolves the partner into `type` the way an evolution item does (item.c: EVOLUTION_TARGET, state 13). */
int Dev_EvolveInto(int type)
{
    if (!Dev_InField() || !partner_type(type)) {
        return 0;
    }
    EVOLUTION_TARGET = (int16_t)type;
    partnerSetState(13);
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
