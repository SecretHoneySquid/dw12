/* Native-only game-side test hooks, compiled with the game's headers (native_build.py), driven by
 * host/testhooks.c for unattended runs: the screen and the entity positions (--log-pos), an
 * autopilot that walks the Tamer to an entity slot and presses Cross at it (--seek), and a warp
 * that sends the Tamer to any screen through the game's own walk-off-an-exit path (--warp). */
#include <stdio.h>
#include <stdlib.h>

#include <libgs.h>

#include <dw/btl.h>
#include <dw/combat.h>
#include <dw/entity.h>
#include <dw/script.h>

extern int16_t ENEMY_COUNT;
unsigned Host_VBlankCount(void);

extern int8_t TAMER_STATE;
extern uint8_t TARGET_MAP, CURRENT_EXIT, PREVIOUS_EXIT, CURRENT_SCREEN;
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
        printf("[pos] VBlank %u: screen %u, no Tamer\n", vblank, CURRENT_SCREEN);
        return;
    }
    printf("[pos] VBlank %u: screen %u, game state %d, Tamer state %d, at %ld %ld %ld, rotation %d; partner "
           "HP %d/%d MP %d/%d\n",
           vblank, CURRENT_SCREEN, GAME_STATE, TAMER_STATE, (long)p->location.vx, (long)p->location.vy,
           (long)p->location.vz, p->rotation.vy, PARTNER_ENTITY.digimonEntity.stats.current.currentHP,
           PARTNER_ENTITY.digimonEntity.stats.base.hp, PARTNER_ENTITY.digimonEntity.stats.current.currentMP,
           PARTNER_ENTITY.digimonEntity.stats.base.mp);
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
    return pad_toward(dx, dz);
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
extern uint8_t MAP_COLLISION_DATA[];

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
    return pad_toward(dx, dz);
}

/* Gives items with the game's own giveItem (--give); returns 1 when the item fit. */
int32_t giveItem(uint8_t item, uint8_t amount);

int Game_GiveItem(int item, int count)
{
    int ok = giveItem((uint8_t)item, (uint8_t)count);
    printf("[test] give item 0x%02X x%d: %s\n", item, count, ok ? "ok" : "no room");
    return ok;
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
