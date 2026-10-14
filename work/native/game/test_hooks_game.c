/* Native-only game-side test hooks, compiled with the game's headers (native_build.py), driven by
 * host/testhooks.c for unattended runs: the screen and the entity positions (--log-pos), an
 * autopilot that walks the Tamer to an entity slot and presses Cross at it (--seek), and a warp
 * that sends the Tamer to any screen through the game's own walk-off-an-exit path (--warp). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <libgs.h>

#include <dw/btl.h>
#include <dw/combat.h>
#include <dw/entity.h>
#include <dw/params.h>
#include <dw/script.h>

extern int16_t ENEMY_COUNT;
unsigned Host_VBlankCount(void);

extern int8_t TAMER_STATE, PARTNER_STATE;
extern uint8_t TARGET_MAP, CURRENT_EXIT, PREVIOUS_EXIT, CURRENT_SCREEN;
extern int16_t HOUR, MINUTE, DAY;
extern uint8_t MAP_COLLISION_DATA[];
void advanceToTime(int32_t hour, int16_t minute);
void tamerSetState(int16_t state);
void unsetCameraFollowPlayer(void);
void stopGameTime(void);
int16_t getMapRotation(void);

/* Pad bits as host/testhooks.c names them. */
#define PAD_CROSS (1 << 6)
#define PAD_UP (1 << 12)
#define PAD_RIGHT (1 << 13)
#define PAD_DOWN (1 << 14)
#define PAD_LEFT (1 << 15)

void Game_LogPosition(unsigned vblank)
{
    PositionData *p = TAMER_ENTITY.entity.posData;
    int i;
    if (p == NULL) {
        extern uint32_t CONNECTED_CARDS;
        printf("[pos] VBlank %u: screen %u, no Tamer; cards connected 0x%X\n", vblank, CURRENT_SCREEN,
               (unsigned)CONNECTED_CARDS);
        return;
    }
    printf("[pos] VBlank %u: day %d %02d:%02d, screen %u, game state %d, Tamer state %d, at %ld %ld %ld, "
           "rotation %d; partner type %ld HP %d/%d MP %d/%d, state %d, discipline %d, happiness %d, lifetime %d\n",
           vblank, DAY, HOUR, MINUTE, CURRENT_SCREEN, GAME_STATE, TAMER_STATE, (long)p->location.vx,
           (long)p->location.vy, (long)p->location.vz, p->rotation.vy,
           (long)PARTNER_ENTITY.digimonEntity.entity.type, PARTNER_ENTITY.digimonEntity.stats.current.currentHP,
           PARTNER_ENTITY.digimonEntity.stats.base.hp, PARTNER_ENTITY.digimonEntity.stats.current.currentMP,
           PARTNER_ENTITY.digimonEntity.stats.base.mp, PARTNER_STATE, PARTNER_PARA.discipline,
           PARTNER_PARA.happiness, PARTNER_PARA.remainingLifetime);
    for (i = 2; i < ENTITY_MAX; i++) {
        Entity *e = ENTITY_TABLE[i];
        NPCEntity *n = (NPCEntity *)e;
        if (e == NULL || !e->isOnMap || e->posData == NULL) continue;
        printf("[pos]   slot %d: type %ld at %ld %ld %ld, script %u, autotalk %u, HP %d/%d, anim %u\n", i,
               (long)e->type, (long)e->posData->location.vx, (long)e->posData->location.vy,
               (long)e->posData->location.vz, n->scriptId, n->autotalk, n->digimonEntity.stats.current.currentHP,
               n->digimonEntity.stats.base.hp, e->anim.animId);
    }
}

/* The d-pad direction (tamerTickWalkingState) that walks closest to the world vector (dx, dz).
 * Facing angle a walks along (-sin a, -cos a); down faces the map rotation rounded to 0x200, and
 * each 0x200 step turns through down+left, left, up+left, up, up+right, right, down+right. */
static uint16_t pad_toward(long dx, long dz)
{
    static const uint16_t dirs[8] = {
        PAD_DOWN, PAD_DOWN | PAD_LEFT, PAD_LEFT, PAD_UP | PAD_LEFT,
        PAD_UP, PAD_UP | PAD_RIGHT, PAD_RIGHT, PAD_DOWN | PAD_RIGHT,
    };
    int rotation = getMapRotation(), quadrant = rotation / 0x200, want, rel;
    if (rotation % 0x200 >= 0x100) quadrant++;
    want = ratan2(-dx, -dz) & 0xFFF; /* libgte: ratan2(y, x) with y = -dx, x = -dz */
    rel = (want - quadrant * 0x200) & 0xFFF;
    return dirs[((rel + 0x100) / 0x200) & 7];
}

/* Walking around obstacles: when the Tamer has not moved for 15 VBlanks while steering, walk
 * along one axis only (x, then z, alternating) toward the target for 60 VBlanks. */
static uint16_t steer(long dx, long dz, unsigned vblank)
{
    static long last_x, last_z;
    static unsigned still, detour_until;
    static int axis;
    PositionData *t = TAMER_ENTITY.entity.posData;
    if (t->location.vx == last_x && t->location.vz == last_z) {
        if (++still >= 15 && vblank >= detour_until) {
            axis ^= 1;
            detour_until = vblank + 60;
            still = 0;
        }
    } else {
        still = 0;
    }
    last_x = t->location.vx;
    last_z = t->location.vz;
    if (vblank < detour_until) {
        if (axis == 0 && dx != 0) return pad_toward(dx, 0);
        if (axis == 1 && dz != 0) return pad_toward(0, dz);
    }
    return pad_toward(dx, dz);
}

/* Steers toward ENTITY_TABLE[slot]; once within reach, keeps facing it and taps Cross. */
uint16_t Game_SeekButtons(int slot, unsigned vblank)
{
    Entity *e = slot >= 0 && slot < ENTITY_MAX ? ENTITY_TABLE[slot] : NULL;
    PositionData *t = TAMER_ENTITY.entity.posData;
    long dx, dz;
    if (e == NULL || !e->isOnMap || e->posData == NULL || t == NULL) return 0;
    dx = e->posData->location.vx - t->location.vx;
    dz = e->posData->location.vz - t->location.vz;
    if (dx * dx + dz * dz < 330L * 330L) {
        if (vblank % 16 < 2) return PAD_CROSS;
        return vblank % 16 < 8 ? pad_toward(dx, dz) : 0;
    }
    return steer(dx, dz, vblank);
}

/* After loadBattleData has loaded the tech effects (DW1_BTL_LOG): the load result, each fighter's
 * Digimon and moves with their effect slots. */
void Native_LogBattleLoad(int state, short *moves, short *effects)
{
    static int on = -1;
    int i, j;
    (void)effects; /* copied into each fighter's effectSlot[] by then */
    if (on < 0) on = getenv("DW1_BTL_LOG") != NULL;
    if (!on) return;
    printf("[btl] tech effects loaded: state %d, moves", state);
    for (i = 0; moves[i] >= 0 && i < 18; i++) printf(" 0x%X", moves[i]);
    printf("\n");
    for (i = 0; i <= ENEMY_COUNT; i++) {
        DigimonEntity *e = (DigimonEntity *)ENTITY_TABLE[COMBAT_DATA_PTR->player.entityIds[i]];
        printf("[btl]   fighter %d: entity %d, type %ld, HP %d/%d, moves", i, COMBAT_DATA_PTR->player.entityIds[i],
               (long)e->entity.type, e->stats.current.currentHP, e->stats.base.hp);
        for (j = 0; j < 4; j++) {
            if (e->stats.base.moves[j] == 0xFF) printf(" --");
            else printf(" %u->slot %d", e->stats.base.moves[j], COMBAT_DATA_PTR->fighter[i].effectSlot[j]);
        }
        printf("\n");
    }
}

/* Battle effect interpreter trace (DW1_EFE_LOG): each script start (value -1) and each opcode, with
 * the VBlank; the low byte is the opcode, the high byte the sub-opcode of opcode 14. */
void Native_TraceEFE(const void *ip, int value)
{
    static int on = -1;
    static unsigned lines;
    if (on < 0) on = getenv("DW1_EFE_LOG") != NULL;
    if (!on || lines >= 400000) return;
    lines++;
    if (value == -1) printf("[efe] %u script %p\n", Host_VBlankCount(), ip);
    else printf("[efe] %u   %p op %d sub %d\n", Host_VBlankCount(), ip, value & 0xFF, (value >> 8) & 0xFF);
}

/* Steers onto the nearest map tile whose trigger (getTileTrigger: the 100 x 100 collision grid,
 * tile (tx, tz) centred on x = (tx - 50) * 100 + 50, z = (50 - tz) * 100 - 50) lies in lo..hi, then
 * taps Cross on it (--seek-tile). */

uint16_t Game_SeekTileButtons(int lo, int hi, unsigned vblank)
{
    static int logged_tile = -1;
    PositionData *t = TAMER_ENTITY.entity.posData;
    long best = -1, bx = 0, bz = 0, dx, dz;
    int tx, tz, bt = -1;
    if (t == NULL) return 0;
    for (tz = 0; tz < 100; tz++) {
        for (tx = 0; tx < 100; tx++) {
            int v = (int8_t)MAP_COLLISION_DATA[tx + tz * 100];
            long cx = (tx - 50) * 100L + 50, cz = (50 - tz) * 100L - 50, d;
            if (v < lo || v > hi) continue;
            d = (cx - t->location.vx) * (cx - t->location.vx) + (cz - t->location.vz) * (cz - t->location.vz);
            if (best < 0 || d < best) {
                best = d;
                bx = cx;
                bz = cz;
                bt = v;
            }
        }
    }
    if (best < 0) return 0;
    if (logged_tile != (int)(bx * 1000 + bz)) {
        logged_tile = (int)(bx * 1000 + bz);
        printf("[test] seek tile: trigger %d at %ld %ld\n", bt, bx, bz);
    }
    dx = bx - t->location.vx;
    dz = bz - t->location.vz;
    if (labs(dx) < 40 && labs(dz) < 40) return vblank % 16 < 2 ? PAD_CROSS : 0;
    return steer(dx, dz, vblank);
}

/* Sets the clock with the game's own advanceToTime (--time; an earlier time than now starts the
 * next day, as sleeping does), once the Tamer walks freely. Returns 1 when done. */
int Game_SetTime(int hour, int minute)
{
    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1) return 0;
    advanceToTime(hour, (int16_t)minute);
    printf("[test] clock set to day %d %02d:%02d\n", DAY, HOUR, MINUTE);
    return 1;
}

/* The current map's trigger tiles (--dump-tiles): for each trigger value (1..127 as getTileTrigger
 * reads it: 51..79 step-on scripts, 80..109 Cross scripts, 110..119 exits, 120 toilet), the number
 * of tiles and the world position of their centre. */
void Game_DumpTiles(void)
{
    long sx[128] = { 0 }, sz[128] = { 0 }, n[128] = { 0 };
    int tx, tz, v;
    for (tz = 0; tz < 100; tz++) {
        for (tx = 0; tx < 100; tx++) {
            v = (int8_t)MAP_COLLISION_DATA[tx + tz * 100];
            if (v <= 0) continue;
            sx[v] += (tx - 50) * 100L + 50;
            sz[v] += (50 - tz) * 100L - 50;
            n[v]++;
        }
    }
    printf("[tiles] screen %u:", CURRENT_SCREEN);
    for (v = 1; v < 128; v++) {
        if (n[v]) printf(" %d x%ld at %ld %ld;", v, n[v], sx[v] / n[v], sz[v] / n[v]);
    }
    printf("\n");
}

/* Runs a section of the current map's script, as a WARP_TO with a section does after the screen
 * change (--section), once the Tamer walks freely. Returns 1 when started. */
extern uint16_t CURRENT_SCRIPT_ID;
void callScriptSection(int32_t script, int32_t section, int32_t param);

int Game_RunSection(int section)
{
    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1) return 0;
    printf("[test] run section 0x%X of script %u\n", section, CURRENT_SCRIPT_ID);
    callScriptSection(CURRENT_SCRIPT_ID, section, 0);
    return 1;
}

/* Starts what the Triangle menu's partner entries start (--partner; 4 scold, 15 praise, 3 sleep), once the Tamer
 * walks freely, as the menu does (game_menu.c: partnerSetState, then the game time runs on). */
void partnerSetState(int32_t state);

int Game_PartnerState(int state)
{
    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1 || PARTNER_STATE != 1) return 0;
    printf("[test] partner state %d; discipline %d, happiness %d\n", state, PARTNER_PARA.discipline,
           PARTNER_PARA.happiness);
    partnerSetState(state);
    return 1;
}

/* Evolves the partner into TYPE (--evolve) the way an evolution item does (item.c: EVOLUTION_TARGET, state 13). */
extern int16_t EVOLUTION_TARGET;

int Game_Evolve(int type)
{
    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1 || PARTNER_STATE != 1) return 0;
    printf("[test] evolve the partner (type %ld) into type %d\n", (long)PARTNER_ENTITY.digimonEntity.entity.type,
           type);
    EVOLUTION_TARGET = (int16_t)type;
    partnerSetState(13);
    return 1;
}

/* Sets the partner's remaining lifetime in hours (--lifetime; 0: dies of old age). */
void Game_SetLifetime(int hours)
{
    PARTNER_PARA.remainingLifetime = (int16_t)hours;
    printf("[test] partner lifetime %d hours\n", hours);
}

/* Sets a script variable with the game's own writePStat (--pstat). */


void Game_SetPStat(int id, int value)
{
    writePStat(id, (uint8_t)value);
    printf("[test] pstat 0x%02X = %d\n", id, value);
}

/* Sets a story trigger with the game's own setTrigger (--trigger; 45: has the Old Rod). */
void setTrigger(uint16_t trigger);

void Game_SetTrigger(int trigger)
{
    setTrigger((uint16_t)trigger);
    printf("[test] trigger %d set\n", trigger);
}

/* Gives items with the game's own giveItem (--give); returns 1 when the item fit. */
int32_t giveItem(uint8_t item, uint8_t amount);

int Game_GiveItem(int item, int count)
{
    int ok = giveItem((uint8_t)item, (uint8_t)count);
    printf("[test] give item 0x%02X x%d: %s\n", item, count, ok ? "ok" : "no room");
    return ok;
}

/* Map script trace (DW1_SCRIPT_LOG): each op with its offset in the active script and the next
 * bytes (operands; script.h documents them), and each IF condition's result. */
static int script_log(void)
{
    static int on = -1;
    if (on < 0) on = getenv("DW1_SCRIPT_LOG") != NULL;
    return on;
}

void Native_TraceScript(const unsigned char *script, const unsigned char *ip)
{
    static const unsigned char *dumped[64];
    static unsigned char head[64][32];
    static int n_dumped;
    int i;
    if (!script_log()) return;
    /* each script seen: 64 KB from its start into script_<address>_<n>.bin (offline disassembly);
     * the map script buffer is reused, so a base whose first bytes changed is dumped again */
    for (i = 0; i < n_dumped && !(dumped[i] == script && memcmp(head[i], script, 32) == 0); i++) {
    }
    if (i == n_dumped && n_dumped < 64) {
        char name[64];
        FILE *f;
        dumped[n_dumped] = script;
        memcpy(head[n_dumped], script, 32);
        snprintf(name, sizeof(name), "script_%08lX_%02d.bin", (unsigned long)(uintptr_t)script, n_dumped);
        n_dumped++;
        f = fopen(name, "wb");
        if (f != NULL) {
            size_t n = 0x10000;
            if ((uintptr_t)script + n > (uintptr_t)Ps1_Ram + PS1_RAM_SIZE) n = (uintptr_t)Ps1_Ram + PS1_RAM_SIZE - (uintptr_t)script;
            fwrite(script, 1, n, f);
            fclose(f);
        }
    }
    printf("[script] %u +0x%04X op 0x%02X:", Host_VBlankCount(), (unsigned)(ip - script), ip[0]);
    for (i = 1; i < 12; i++) printf(" %02X", ip[i]);
    printf("\n");
}

void Native_TraceScriptCond(int cond_op, int cond)
{
    if (script_log()) printf("[script]     condition 0x%02X -> %d\n", cond_op & 0xFF, cond);
}

/* Warps once the Tamer walks freely on the field, as stepping on an exit tile does
 * (checkMapInteraction). Returns 1 when the warp started. */
int Game_Warp(int screen, int exit)
{
    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1 || TAMER_ENTITY.entity.posData == NULL) return 0;
    TARGET_MAP = (uint8_t)screen;
    CURRENT_EXIT = (uint8_t)exit;
    PREVIOUS_EXIT = 0;
    tamerSetState(5);
    unsetCameraFollowPlayer();
    stopGameTime();
    printf("[test] warp from screen %u to screen %d, exit %d\n", CURRENT_SCREEN, screen, exit);
    return 1;
}
