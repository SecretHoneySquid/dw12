/* Native-only game-side test hooks, compiled with the game's headers (native_build.py), driven by
 * host/testhooks.c for unattended runs: the screen and the entity positions (--log-pos), an
 * autopilot that walks the Tamer to an entity slot and presses Cross at it (--seek), and a warp
 * that sends the Tamer to any screen through the game's own walk-off-an-exit path (--warp); the
 * partner's state before and after an evolution or a G11 vision, diffed (--evolve, --vision). */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <libgs.h>

#include <dw/btl.h>
#include <dw/combat.h>
#include <dw/entity.h>
#include <dw/evl.h>
#include <dw/file.h>
#include <dw/item.h>
#include <dw/model.h>
#include <dw/params.h>
#include <dw/partner.h>
#include <dw/script.h>
#include <dw/sound.h>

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

/* --log-pos, the Tamer (slot 0) and the partner (slot 1) as drawn (agent AH, 2026-11-25: SaberLeomon's height at the
 * lake): each bone's world matrix from its GsCOORDINATE2 chain (what GsGetLws multiplies), every mesh vertex through
 * it; the lowest vertex (world y, up is -y, the floor 0), where it and the floor point under the entity's location
 * land on the screen (GsWSMATRIX with VIEWPORT_DISTANCE and the field's GsSetOrign DRAWING_OFFSET_X / _Y: PS1
 * pixels of the 320 x 240 picture), the location's camera depth, and each bone whose mesh comes within 80 of the floor
 * (its lowest vertex). Read only: nothing of the game's state is written. */
extern int32_t VIEWPORT_DISTANCE, DRAWING_OFFSET_X, DRAWING_OFFSET_Y;

static void world_of(GsCOORDINATE2 *c, double out[3][4], int depth)
{
    double m[3][4], p[3][4];
    int i, j, k;
    for (i = 0; i < 3; i++) {
        for (j = 0; j < 3; j++) m[i][j] = c->coord.m[i][j] / 4096.0;
        m[i][3] = c->coord.t[i];
    }
    if (c->super == NULL || depth > 64) {
        memcpy(out, m, sizeof m);
        return;
    }
    world_of(c->super, p, depth + 1);
    for (i = 0; i < 3; i++) {
        for (j = 0; j < 4; j++) {
            double s = j == 3 ? p[i][3] : 0;
            for (k = 0; k < 3; k++) s += p[i][k] * m[k][j];
            out[i][j] = s;
        }
    }
}

static void screen_of(const double w[3], double *sx, double *sy, double *cz)
{
    double c[3], h = VIEWPORT_DISTANCE, ofx = DRAWING_OFFSET_X, ofy = DRAWING_OFFSET_Y;
    int i;
    for (i = 0; i < 3; i++)
        c[i] = GsWSMATRIX.t[i] +
               (GsWSMATRIX.m[i][0] * w[0] + GsWSMATRIX.m[i][1] * w[1] + GsWSMATRIX.m[i][2] * w[2]) / 4096.0;
    *cz = c[2];
    *sx = c[2] > 0 ? ofx + c[0] * h / c[2] : 0;
    *sy = c[2] > 0 ? ofy + c[1] * h / c[2] : 0;
}

static void log_drawn(const char *who, Entity *e)
{
    int bones, b, v;
    double low_y = -1e9, low_w[3] = { 0, 0, 0 }, fsx, fsy, fcz, sx, sy, cz, floor_w[3];
    int low_bone = -1;
    char near[600];
    size_t n = 0;
    if (e == NULL || e->posData == NULL) return;
    bones = DIGIMON_DATA[e->type].boneCount;
    if (bones <= 0 || bones > 40) return;
    near[0] = 0;
    for (b = 0; b < bones; b++) {
        PositionData *pd = &e->posData[b];
        u_long *obj = pd->obj.tmd;
        double w[3][4], bl = -1e9;
        if (obj == NULL || obj[0] == 0 || obj[1] == 0 || obj[1] > 4096) continue;
        world_of(&pd->posMatrix, w, 0);
        for (v = 0; v < (int)obj[1]; v++) {
            short *s = (short *)(uintptr_t)obj[0] + v * 4;
            double p[3];
            int i;
            for (i = 0; i < 3; i++) p[i] = w[i][0] * s[0] + w[i][1] * s[1] + w[i][2] * s[2] + w[i][3];
            if (p[1] > bl) bl = p[1];
            if (p[1] > low_y) {
                low_y = p[1];
                memcpy(low_w, p, sizeof p);
                low_bone = b;
            }
        }
        if (bl > -80 && n < sizeof near - 24) n += snprintf(near + n, sizeof near - n, " %d:%.0f", b, -bl);
    }
    floor_w[0] = e->posData->location.vx;
    floor_w[1] = 0;
    floor_w[2] = e->posData->location.vz;
    screen_of(floor_w, &fsx, &fsy, &fcz);
    screen_of(low_w, &sx, &sy, &cz);
    printf("[pos]   %s: type %ld at %ld %ld %ld, rotation %d, anim %u frame %d; camera depth %.0f; floor under it on "
           "screen %.1f %.1f; lowest vertex (bone %d) %.1f over the floor at %.0f %.0f, on screen %.1f %.1f (depth "
           "%.0f); bones near the floor (height of their lowest vertex):%s\n",
           who, (long)e->type, (long)e->posData->location.vx, (long)e->posData->location.vy,
           (long)e->posData->location.vz, e->posData->rotation.vy, e->anim.animId, (int)e->anim.animFrame, fcz, fsx,
           fsy, low_bone, -low_y, low_w[0], low_w[2], sx, sy, cz, near);
}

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
           "rotation %d; partner type %ld HP %d/%d MP %d/%d, state %d, discipline %d, happiness %d, lifetime %d, "
           "anim %u frame %d; music 0x%02X\n",
           vblank, DAY, HOUR, MINUTE, CURRENT_SCREEN, GAME_STATE, TAMER_STATE, (long)p->location.vx,
           (long)p->location.vy, (long)p->location.vz, p->rotation.vy,
           (long)PARTNER_ENTITY.digimonEntity.entity.type, PARTNER_ENTITY.digimonEntity.stats.current.currentHP,
           PARTNER_ENTITY.digimonEntity.stats.base.hp, PARTNER_ENTITY.digimonEntity.stats.current.currentMP,
           PARTNER_ENTITY.digimonEntity.stats.base.mp, PARTNER_STATE, PARTNER_PARA.discipline,
           PARTNER_PARA.happiness, PARTNER_PARA.remainingLifetime, PARTNER_ENTITY.digimonEntity.entity.anim.animId,
           (int)PARTNER_ENTITY.digimonEntity.entity.anim.animFrame, ACTIVE_BGM_FONT);
    printf("[pos]   view: H %ld, offset %ld %ld, GsWSMATRIX t %ld %ld %ld\n", (long)VIEWPORT_DISTANCE,
           (long)DRAWING_OFFSET_X, (long)DRAWING_OFFSET_Y, (long)GsWSMATRIX.t[0], (long)GsWSMATRIX.t[1],
           (long)GsWSMATRIX.t[2]);
    log_drawn("Tamer", &TAMER_ENTITY.entity);
    log_drawn("partner", &PARTNER_ENTITY.digimonEntity.entity);
    for (i = 2; i < ENTITY_MAX; i++) {
        Entity *e = ENTITY_TABLE[i];
        NPCEntity *n = (NPCEntity *)e;
        if (e == NULL || !e->isOnMap || e->posData == NULL) continue;
        printf("[pos]   slot %d: type %ld at %ld %ld %ld, script %u, autotalk %u, HP %d/%d, anim %u, rotation %d\n",
               i, (long)e->type, (long)e->posData->location.vx, (long)e->posData->location.vy,
               (long)e->posData->location.vz, n->scriptId, n->autotalk, n->digimonEntity.stats.current.currentHP,
               n->digimonEntity.stats.base.hp, e->anim.animId, e->posData->rotation.vy);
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

/* Each hit's damage from BTL_calculateDamage before and after the mod's balance factors (G11:
 * g11_balance_patch_sources.py), with the stats the formula reads (DW1_DMG_LOG). */
void Native_LogDamage(const void *attacker, const void *defender, int move, int before, int after)
{
    static int on = -1;
    const DigimonEntity *a = attacker, *d = defender;
    if (on < 0) on = getenv("DW1_DMG_LOG") != NULL;
    if (!on) return;
    printf("[dmg] VBlank %u: %s type %ld (off %d) -> %s type %ld (def %d), move 0x%X: %d -> %d\n", Host_VBlankCount(),
           (const Entity *)a == ENTITY_TABLE[1] ? "partner" : "enemy", (long)a->entity.type, a->stats.base.off,
           (const Entity *)d == ENTITY_TABLE[1] ? "partner" : "enemy", (long)d->entity.type, d->stats.base.def, move,
           before, after);
}

/* Each poison tick in a battle (BTL_tickStatusEffects: max HP x 1-3 %; DW1_DMG_LOG). */
void Native_LogPoison(const void *entity, int dmg)
{
    static int on = -1;
    const DigimonEntity *e = entity;
    if (on < 0) on = getenv("DW1_DMG_LOG") != NULL;
    if (!on) return;
    printf("[poison] VBlank %u: %s type %ld (max HP %d): %d\n", Host_VBlankCount(),
           (const Entity *)e == ENTITY_TABLE[1] ? "partner" : "enemy", (long)e->entity.type, e->stats.base.hp, dmg);
}

/* A slide the new screen's load started, run to its end under the screen-change sweep (native_build.py
 * MOVE_SLIDE_HELPER; DW1_SLIDE_LOG): movement type, script id, ticks run, done. */
void Native_LogLoadSlide(int type, int entity, int steps, int done)
{
    static int on = -1;
    if (on < 0) on = getenv("DW1_SLIDE_LOG") != NULL;
    if (!on) return;
    printf("[slide] VBlank %u: screen %u, movement type %d, script id %d: %d ticks at once, %s\n", Host_VBlankCount(),
           CURRENT_SCREEN, type, entity, steps, done ? "at its end" : "not ended (left to tick on)");
}

/* Equips the partner's moves (--moves): animation slots (0x2E + position in its tech list), -1 for none; the 4th
 * (the finisher) only when given. */
void Game_SetMoves(const int *slots)
{
    int i;
    for (i = 0; i < 4; i++) {
        if (i < 3 || slots[i] >= 0) {
            PARTNER_ENTITY.digimonEntity.stats.base.moves[i] = (uint8_t)(slots[i] < 0 ? 0xFF : slots[i]);
        }
    }
    printf("[test] moves %u %u %u %u\n", PARTNER_ENTITY.digimonEntity.stats.base.moves[0],
           PARTNER_ENTITY.digimonEntity.stats.base.moves[1], PARTNER_ENTITY.digimonEntity.stats.base.moves[2],
           PARTNER_ENTITY.digimonEntity.stats.base.moves[3]);
}

/* Tech timing trace (DW1_HIT_LOG), with the VBlank: kind 1 = an animation start at slot 0x2E or later (a, b, c =
 * entity type, slot, bone count); kind 2 = a battle effect's attack object, the hit (caster, victim, effect id). */
void Native_TraceHit(int kind, int a, int b, int c)
{
    static int on = -1;
    if (on < 0) on = getenv("DW1_HIT_LOG") != NULL;
    if (!on) return;
    if (kind == 1 && b >= 0x2E) printf("[hit] %u anim type %d slot 0x%X\n", Host_VBlankCount(), a, b);
    if (kind == 2) printf("[hit] %u attack caster %d victim %d effect %d\n", Host_VBlankCount(), a, b, c);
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

/* Not for a section that starts a battle (START_BATTLE fights the NPC last talked to, TALKED_TO_ENTITY, which no
 * talk set here: the Tamer would be taken as the enemy); walk up and talk instead (--seek). */
int Game_RunSection(int section)
{
    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1) return 0;
    printf("[test] run section 0x%X of script %u\n", section, CURRENT_SCRIPT_ID);
    callScriptSection(CURRENT_SCRIPT_ID, section, 0);
    return 1;
}

/* Places record RECORD of the current map's Digimon (its own type and home spot), as a map head's LOAD_DIGIMON +
 * SET_DIGIMON would (--npc), once the Tamer walks freely: one more species on the screen, e.g. a 5th NPC model
 * (model slot 4). Returns 1 when done (or when the record is empty). The record layout as overworld.c's. */
typedef struct {
    VECTOR waypoints[8];
    int16_t aiSections[8];
    int16_t activeSection;
    int16_t padding;
} TestMapDigimonPath;
typedef struct {
    int16_t typeId;
    int16_t padding0;
    TestMapDigimonPath path;
    VECTOR targetLocation;
    int16_t pos[3], rot[3];
    int16_t trackingRange, targetAngle, ccDiff, cwDiff;
    int8_t followMode, waypointWaitTimer, animation, hasWaypointTarget, lookAtTamerState, stopAnim;
    uint8_t pad[2];
} TestMapDigimonEntity;
extern TestMapDigimonEntity MAP_DIGIMON_TABLE[8];
void scriptLoadModel(int32_t modelId);
int32_t scriptSetDigimon(uint8_t type, uint8_t slot, uint8_t autotalk);

int Game_PlaceNpc(int record)
{
    int type;

    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1) return 0;
    type = MAP_DIGIMON_TABLE[record & 7].typeId;
    if (type <= 0) {
        printf("[test] npc: record %d is empty (type %d)\n", record & 7, type);
        return 1;
    }
    scriptLoadModel(type);
    printf("[test] npc: record %d, type %d placed: %d\n", record & 7, type, (int)scriptSetDigimon(type, record & 7, 0));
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

/* ---- The partner's state, before and after an evolution (--evolve) or a G11 vision (--vision) ----
 * One "[vstate] TAG key value" line per value (everything an evolution changes or the vision saves and puts back:
 * type, place, entity flags, stats, moves, learned techs, name, lives, PARTNER_PARA, the evolution globals, the
 * partner model slot and its MMD, texture and CLUT in VRAM, the raised triggers, sound banks 3 / 4 (VLALL / VBALL:
 * the VAB header and the samples in sound RAM)); later snapshots are diffed against "before" line by line. */
extern int16_t EVOLUTION_TARGET;
extern int8_t STOP_DISTANCE_TIMER, PARTNER_SUB_STATE;
extern uint8_t HAS_USED_EVOITEM;
extern int32_t HAS_IMMORTAL_HOUR;
extern int8_t IMMORTAL_HOUR;
extern int32_t SOME_SCRIPT_SYNC_BIT;
extern ModelComponent PARTNER_MODEL;
extern char *PTR_DIGIMON_FILE_NAMES[];
extern uint8_t Spu_Ram[0x80000];                 /* sdk/spu.c */
extern uint16_t Gpu_Vram[512][1024];             /* sdk/gpu.c: the 1x VRAM */
void startGameTime(void);

#define SNAP_SIZE 8192
static char snap_before[SNAP_SIZE], snap_now[SNAP_SIZE];   /* the start, and a later one (--evolve, --vision, Anims) */
static int watch_kind;       /* 0 none, 1 vision, 2 evolution */
static int watch_phase;
static int watch_last[6];

static uint32_t fnv(const void *p, size_t n)
{
    const uint8_t *b = p;
    uint32_t h = 2166136261u;
    while (n--) {
        h ^= *b++;
        h *= 16777619u;
    }
    return h;
}

static size_t snap_put(char *buf, size_t at, const char *key, const char *fmt, ...)
{
    va_list ap;
    int n;
    if (at >= SNAP_SIZE) return at;
    n = snprintf(buf + at, SNAP_SIZE - at, "%s ", key);
    if (n > 0) at += (size_t)n;
    va_start(ap, fmt);
    n = vsnprintf(buf + at, at < SNAP_SIZE ? SNAP_SIZE - at : 0, fmt, ap);
    va_end(ap);
    if (n > 0) at += (size_t)n;
    if (at < SNAP_SIZE - 1) buf[at++] = '\n';
    if (at < SNAP_SIZE) buf[at] = 0;
    return at;
}

static void hex(char *out, const void *p, size_t n)
{
    const uint8_t *b = p;
    size_t i;
    for (i = 0; i < n; i++) sprintf(out + 2 * i, "%02X", b[i]);
    out[2 * n] = 0;
}

/* The bits of triggers first..first+count-1 as hex, 8 to a byte. */
static void trigger_bits(char *out, int first, int count)
{
    uint8_t bytes[128] = { 0 };
    int i;
    for (i = 0; i < count; i++) {
        if (isTriggerSet((uint16_t)(first + i))) bytes[i / 8] |= (uint8_t)(1 << (i % 8));
    }
    hex(out, bytes, (size_t)(count + 7) / 8);
}

/* Sound bank `vab`: the VAB header in RAM (size from its program count) and its samples in sound RAM. */
static size_t snap_vab(char *buf, size_t at, int vab)
{
    const uint8_t *h = VHB_HEADER_ADDR[vab];
    uint32_t fsize, body = 0;
    unsigned ps, vs, i;
    size_t hsize;
    char key[8];
    snprintf(key, sizeof(key), "vab%d", vab);
    memcpy(&fsize, h + 12, 4);
    ps = h[18] | h[19] << 8;
    vs = h[22] | h[23] << 8;
    hsize = 32 + 2048 + 512 * (size_t)ps + 512;
    if (hsize > 0x1000 || vs > 255) return snap_put(buf, at, key, "unreadable header %02X%02X%02X%02X", h[0], h[1], h[2], h[3]);
    for (i = 1; i <= vs; i++) {
        const uint8_t *s = h + 32 + 2048 + 512 * ps + 2 * i;
        body += (uint32_t)(s[0] | s[1] << 8) * 8;
    }
    if (VHB_SOUNDBUFFER_START[vab] + body > sizeof(Spu_Ram)) body = 0;
    return snap_put(buf, at, key, "size %u programs %u samples %u header %08X sound RAM %u B %08X", (unsigned)fsize, ps,
                    vs, fnv(h, hsize), (unsigned)body, fnv(Spu_Ram + VHB_SOUNDBUFFER_START[vab], body));
}

static void snapshot(char *buf)
{
    PartnerEntity *p = &PARTNER_ENTITY;
    Entity *e = &p->digimonEntity.entity;
    BaseStats *b = &p->digimonEntity.stats.base;
    CurrentStats *c = &p->digimonEntity.stats.current;
    PartnerPara *q = &PARTNER_PARA;
    ModelComponent *m = &PARTNER_MODEL;
    char tmp[600], path[32];
    uint32_t mmd_size = 0, tex, clut;
    size_t at = 0;
    int x, y;

    buf[0] = 0;
    at = snap_put(buf, at, "type", "%ld", (long)e->type);
    if (e->posData != NULL) {
        at = snap_put(buf, at, "location", "%ld %ld %ld", (long)e->posData->location.vx, (long)e->posData->location.vy,
                      (long)e->posData->location.vz);
        at = snap_put(buf, at, "rotation", "%d %d %d", e->posData->rotation.vx, e->posData->rotation.vy,
                      e->posData->rotation.vz);
        at = snap_put(buf, at, "scale", "%ld %ld %ld", (long)e->posData->scale.vx, (long)e->posData->scale.vy,
                      (long)e->posData->scale.vz);
    }
    at = snap_put(buf, at, "entity", "onMap %d onScreen %d flatSprite %d flatTimer %d", e->isOnMap, e->isOnScreen,
                  e->flatSprite, e->flatTimer);
    at = snap_put(buf, at, "stats", "HP %d MP %d off %d def %d speed %d brains %d", b->hp, b->mp, b->off, b->def,
                  b->speed, b->brain);
    at = snap_put(buf, at, "moves", "%u %u %u %u prio %u %u %u %u", b->moves[0], b->moves[1], b->moves[2], b->moves[3],
                  b->movesPrio[0], b->movesPrio[1], b->movesPrio[2], b->movesPrio[3]);
    at = snap_put(buf, at, "current", "HP %d MP %d unk1 %d efe %d hit %d vab %d charge %u f7 %u", c->currentHP,
                  c->currentMP, c->unk1, c->efeSubEffect, c->isHit, c->vabId, c->chargeMode, c->field7_0x57);
    at = snap_put(buf, at, "learned", "%08lX %08lX unk1 %08lX unk2 %08lX", (unsigned long)p->learnedMoves[0],
                  (unsigned long)p->learnedMoves[1], (unsigned long)p->unk1, (unsigned long)p->unk2);
    hex(tmp, p->name, sizeof(p->name));
    at = snap_put(buf, at, "name", "%s", tmp);
    at = snap_put(buf, at, "lives", "%d", p->lives);
    at = snap_put(buf, at, "para", "condition %lX happiness %d discipline %d weight %d care %d battles %d evoTimer %d "
                  "lifetime %d age %d energy %d food %d tiredness %d virus %d sleep %d:%02d-%d:%02d",
                  (unsigned long)q->condition, q->happiness, q->discipline, q->weight, q->careMistakes, q->battles,
                  q->evoTimer, q->remainingLifetime, q->age, q->energyLevel, q->foodLevel, q->tiredness, q->virusBar,
                  q->sleepyHour, q->sleepyMinute, q->wakeupHour, q->wakeupMinute);
    hex(tmp, q, sizeof(*q));
    at = snap_put(buf, at, "para.bytes", "%s", tmp);
    at = snap_put(buf, at, "globals", "evoItem %u immortal %ld hour %d stopTimer %d", HAS_USED_EVOITEM,
                  (long)HAS_IMMORTAL_HOUR, IMMORTAL_HOUR, STOP_DISTANCE_TIMER);
    at = snap_put(buf, at, "evoTarget", "%d", EVOLUTION_TARGET);
    at = snap_put(buf, at, "partner_state", "%d/%d", PARTNER_STATE, PARTNER_SUB_STATE);
#ifdef DW12_VISION_ROUTINE
    at = snap_put(buf, at, "vision", "%d", DW12_VISION);
#endif
    if (e->type > 0 && e->type < NUM_DIGIMON && PTR_DIGIMON_FILE_NAMES[e->type] != NULL) {
        snprintf(path, sizeof(path), "CHDAT\\MMD0\\%s.MMD", PTR_DIGIMON_FILE_NAMES[e->type]);
        path[9] = (char)('0' + e->type / 30);
        mmd_size = lookupFileSize(path);
    }
    at = snap_put(buf, at, "model", "page %u clut %u offset %u,%u id %d type %d uses %lu MMD %u B %08X", m->pixelPage,
                  m->clutPage, m->pixelOffsetX, m->pixelOffsetY, m->modelId, m->digiType, (unsigned long)m->useCount,
                  (unsigned)mmd_size, m->mmdPtr != NULL && mmd_size < 0x80000 ? fnv(m->mmdPtr, mmd_size) : 0);
    tex = 2166136261u;
    for (y = 384; y < 512; y++) tex = (tex ^ fnv(&Gpu_Vram[y][320], 64 * 2)) * 16777619u;
    clut = 2166136261u;
    for (y = 488; y < 512; y++) clut = (clut ^ fnv(&Gpu_Vram[y][16], 16 * 2)) * 16777619u;
    at = snap_put(buf, at, "vram", "texture %08X clut %08X", tex, clut);
    trigger_bits(tmp, 0x200, 0x40);
    at = snap_put(buf, at, "raised.retail", "%s", tmp);
    trigger_bits(tmp, 0x2d1, 44);
    at = snap_put(buf, at, "raised.mod", "%s", tmp);
    trigger_bits(tmp, 0, 800);
    at = snap_put(buf, at, "triggers", "%08X", fnv(tmp, strlen(tmp)));
    at = snap_vab(buf, at, 3);
    at = snap_vab(buf, at, 4);
    (void)x;
}

static void snap_print(const char *tag, const char *buf)
{
    const char *s = buf, *nl;
    while (*s && (nl = strchr(s, '\n')) != NULL) {
        printf("[vstate] %s %.*s\n", tag, (int)(nl - s), s);
        s = nl + 1;
    }
}

/* Prints each line of `now` that differs from the "before" snapshot; keys in `skip` (space separated) are left out
   of the count. Returns the count. */
static int snap_diff(const char *tag, const char *now, const char *skip)
{
    const char *a = snap_before, *b = now;
    int n = 0;
    while (*a && *b) {
        const char *na = strchr(a, '\n'), *nb = strchr(b, '\n');
        size_t la, lb, kl;
        if (na == NULL || nb == NULL) break;
        la = (size_t)(na - a);
        lb = (size_t)(nb - b);
        kl = strcspn(a, " ");
        if (la != lb || memcmp(a, b, la) != 0) {
            char key[40];
            int skipped;
            snprintf(key, sizeof(key), " %.*s ", (int)(kl < 32 ? kl : 32), a);
            skipped = skip != NULL && strstr(skip, key) != NULL;
            printf("[vdiff] %s %.*s: before %.*s | now %.*s%s\n", tag, (int)kl, a, (int)(la - kl - 1), a + kl + 1,
                   (int)(lb - kl - 1), b + kl + 1, skipped ? " (expected)" : "");
            if (!skipped) n++;
        }
        a = na + 1;
        b = nb + 1;
    }
    printf("[vdiff] %s: %d difference(s) from before\n", tag, n);
    return n;
}

/* The test menu's Anims page (game/anim_viewer_game.c): the partner's state at the start of a run, compared at its
   end ("[vdiff] TAG" lines for what differs; keys in `skip`, space separated, counted as expected). */
void Game_SnapBegin(void)
{
    snapshot(snap_before);
}

int Game_SnapCompare(const char *tag, const char *skip)
{
    char *now = snap_now;
    snapshot(now);
    return snap_diff(tag, now, skip);
}

static void watch_begin(int kind)
{
    snapshot(snap_before);
    snap_print("before", snap_before);
    watch_kind = kind;
    watch_phase = 0;
    memset(watch_last, 0xFF, sizeof(watch_last));
}

/* Battle test aid, once per VBlank in a battle (game state 1). DW1_HEAL_AT=T[,AMOUNT]: when the partner's HP, less
 * the damage still draining into it (hpDamageBuffer), falls below T, add AMOUNT (default 5000, a Large Recovery:
 * HEALING_VALUES[2]) up to its max HP, as the item does, and log it ([heal], counted per battle). DW1_BTL_LOG (or
 * DW1_HEAL_AT): each fighter's poison / confusion / stun / flattening as it starts and ends ([status]), the HP every
 * 600 VBlanks ([hp]) and the battle's end ([battle]: the HP left, the heals). DW1_CURE=DELAY: once the partner has
 * been poisoned for DELAY VBlanks (poison lasts until cured), cure it as the status item does (BTL_healStatusEffect,
 * which clears every status the partner has then) and log it ([cure], counted as items). DW1_BATTLE_SEED=N: srand(N)
 * as the battle starts (another sample of the same fight; idle frames before it do not move rand()).
 * DW1_MP_AT=T[,AMOUNT]: when the partner's MP falls below T, add AMOUNT (default 5000), counted as items ([mp]). */
void BTL_healStatusEffect(int32_t arg0);

static void Game_BattleWatch(unsigned vblank)
{
    static int heal_at = -2, amount = 5000, logs, heals, in_battle, statuses[4], cure_after = -1, cures, last_hp[4],
               mp_at = -1, mp_amount = 5000, mp_items, last_mp;
    static unsigned last_flags[4], start, poisoned_at;
    static const char *names[4] = { "poison", "confusion", "stun", "flat" };
    int i, k;
    if (heal_at == -2) {
        const char *e = getenv("DW1_HEAL_AT");
        heal_at = -1;
        if (e != NULL && sscanf(e, "%d,%d", &heal_at, &amount) < 1) heal_at = -1;
        logs = e != NULL || getenv("DW1_BTL_LOG") != NULL;
        if ((e = getenv("DW1_CURE")) != NULL) cure_after = atoi(e);
        if ((e = getenv("DW1_MP_AT")) != NULL && sscanf(e, "%d,%d", &mp_at, &mp_amount) < 1) mp_at = -1;
    }
    if (!logs) return;
    if (GAME_STATE != 1 || COMBAT_DATA_PTR == NULL) {
        if (in_battle) {
            printf("[battle] VBlank %u: over after %u VBlanks; Large Recoveries %d, cures %d; statuses on the partner: "
                   "poison %d, confusion %d, stun %d, flat %d; last HP partner %d, enemy %d; MP items %d, MP left %d\n",
                   vblank, vblank - start, heals, cures, statuses[0], statuses[1], statuses[2], statuses[3], last_hp[0],
                   last_hp[1], mp_items, last_mp);
            in_battle = 0;
        }
        return;
    }
    if (!in_battle) {
        const char *seed = getenv("DW1_BATTLE_SEED");   /* another sample of the same battle: the rand() seed */
        if (seed != NULL) {
            srand((unsigned)strtoul(seed, NULL, 0));
            printf("[battle] VBlank %u: rand() seed %s\n", vblank, seed);
        }
        in_battle = 1, heals = 0, cures = 0, mp_items = 0, start = vblank;
        memset(statuses, 0, sizeof(statuses));
        memset(last_flags, 0, sizeof(last_flags));
    }
    for (i = 0; i <= ENEMY_COUNT && i < 4; i++) {
        DigimonEntity *e = (DigimonEntity *)ENTITY_TABLE[COMBAT_DATA_PTR->player.entityIds[i]];
        FighterData *f = &COMBAT_DATA_PTR->fighter[i];
        unsigned now = f->flags & 0xF;
        if (e == NULL) continue;
        for (k = 0; k < 4; k++) {
            if ((now ^ last_flags[i]) & (1u << k)) {
                printf("[status] VBlank %u: fighter %d (type %ld) %s %s, HP %d\n", vblank, i, (long)e->entity.type,
                       names[k], now & (1u << k) ? "starts" : "ends", e->stats.current.currentHP);
                if (i == 0 && (now & (1u << k))) statuses[k]++;
                if (i == 0 && k == 0 && (now & 1u)) poisoned_at = vblank;
            }
        }
        last_flags[i] = now;
        last_hp[i] = e->stats.current.currentHP - f->hpDamageBuffer;
        if (i == 0) last_mp = e->stats.current.currentMP;
        if (i == 0 && mp_at >= 0 && e->stats.current.currentMP < mp_at && e->stats.current.currentHP > 0) {
            int was = e->stats.current.currentMP, mp = was + mp_amount;
            e->stats.current.currentMP = (int16_t)(mp > e->stats.base.mp ? e->stats.base.mp : mp);
            mp_items++;
            printf("[mp] VBlank %u: MP item %d: MP %d -> %d\n", vblank, mp_items, was, e->stats.current.currentMP);
        }
        if (i == 0 && cure_after >= 0 && (now & 1u) && vblank - poisoned_at >= (unsigned)cure_after &&
            !(f->flags & FIGHTER_FLAG_DEAD) && e->stats.current.currentHP > 0) {
            cures++;
            printf("[cure] VBlank %u: status item %d (flags 0x%X), HP %d\n", vblank, cures, now,
                   e->stats.current.currentHP);
            BTL_healStatusEffect(1);
            last_flags[i] = f->flags & 0xF;
        }
        if ((vblank - start) % 600 == 0) {
            printf("[hp] VBlank %u: fighter %d (type %ld) HP %d/%d (draining %d), MP %d\n", vblank, i,
                   (long)e->entity.type, e->stats.current.currentHP, e->stats.base.hp, f->hpDamageBuffer,
                   e->stats.current.currentMP);
        }
        if (i == 0 && heal_at >= 0 && !(f->flags & FIGHTER_FLAG_DEAD) && e->stats.current.currentHP > 0 &&
            e->stats.current.currentHP - f->hpDamageBuffer < heal_at) {
            int was = e->stats.current.currentHP, hp = was + amount;
            e->stats.current.currentHP = (int16_t)(hp > e->stats.base.hp ? e->stats.base.hp : hp);
            heals++;
            printf("[heal] VBlank %u: Large Recovery %d: HP %d (draining %d) -> %d\n", vblank, heals, was,
                   f->hpDamageBuffer, e->stats.current.currentHP);
        }
    }
}

/* Arena test aid (a tournament: game state 5, its fights 4: the Mega Cup; G16, 2026-11-18), once per VBlank. DW1_STD_LOG:
 * each fighter's animation as it changes, with both fighters' HP / MP ([std]); each rise of a fighter's HP or MP, less
 * what still drains ([std+]); both every 300 VBlanks ([stdhp]). DW1_STD_FINISHER=V[,EVERY]: at VBlank V (then every
 * EVERY VBlanks) fill every opponent's finisher gauge (finisherProgress = finisherGoal): its AI fires the finisher
 * when next free, as with a gauge filled in play. DW1_STD_FINISHER_PARTNER=V: at VBlank V fill the partner's gauge
 * (the player then orders the finisher: --press with Square). */
static void Game_ArenaWatch(unsigned vblank)
{
    static int init, logs, fill_every, last_anim[4], last_hp[4], last_mp[4], seen;
    static unsigned fill_at = 0xFFFFFFFFu, fill_partner = 0xFFFFFFFFu;
    int i, n;
    if (!init) {
        const char *e = getenv("DW1_STD_FINISHER");
        unsigned at;
        int every = 0;
        init = 1;
        logs = getenv("DW1_STD_LOG") != NULL;
        if (e != NULL && sscanf(e, "%u,%d", &at, &every) >= 1) fill_at = at, fill_every = every;
        if ((e = getenv("DW1_STD_FINISHER_PARTNER")) != NULL) fill_partner = (unsigned)strtoul(e, NULL, 0);
    }
    if (!logs && fill_at == 0xFFFFFFFFu && fill_partner == 0xFFFFFFFFu) return;
    if ((GAME_STATE != 4 && GAME_STATE != 5) || COMBAT_DATA_PTR == NULL || ENEMY_COUNT < 1 || ENEMY_COUNT > 3) {
        seen = 0;
        return;
    }
    n = ENEMY_COUNT;
    for (i = 0; i <= n; i++) {
        uint8_t id = COMBAT_DATA_PTR->player.entityIds[i];
        if (id >= ENTITY_MAX || ENTITY_TABLE[id] == NULL || ENTITY_TABLE[id]->type <= 0) return;
    }
    if (!seen) {   /* a fight on screen: start the change tracking afresh */
        seen = 1;
        for (i = 0; i < 4; i++) last_anim[i] = -1, last_hp[i] = -1, last_mp[i] = -1;
    }
    if (vblank >= fill_partner) {
        FighterData *f = &COMBAT_DATA_PTR->fighter[0];
        f->finisherProgress = f->finisherGoal;
        printf("[stdfill] VBlank %u: fighter 0 (type %ld, the partner) finisher gauge filled (goal %d)\n", vblank,
               (long)ENTITY_TABLE[COMBAT_DATA_PTR->player.entityIds[0]]->type, f->finisherGoal);
        fill_partner = 0xFFFFFFFFu;
    }
    if (vblank >= fill_at) {
        for (i = 1; i <= n; i++) {
            FighterData *f = &COMBAT_DATA_PTR->fighter[i];
            f->finisherProgress = f->finisherGoal;
            printf("[stdfill] VBlank %u: fighter %d (type %ld) finisher gauge filled (goal %d)\n", vblank, i,
                   (long)ENTITY_TABLE[COMBAT_DATA_PTR->player.entityIds[i]]->type, f->finisherGoal);
        }
        fill_at = fill_every > 0 ? vblank + (unsigned)fill_every : 0xFFFFFFFFu;
    }
    if (!logs) return;
    for (i = 0; i <= n; i++) {
        DigimonEntity *e = (DigimonEntity *)ENTITY_TABLE[COMBAT_DATA_PTR->player.entityIds[i]];
        FighterData *f = &COMBAT_DATA_PTR->fighter[i];
        int hp = e->stats.current.currentHP - f->hpDamageBuffer, mp = e->stats.current.currentMP - f->mpDamageBuffer;
        DigimonEntity *o = (DigimonEntity *)ENTITY_TABLE[COMBAT_DATA_PTR->player.entityIds[i == 0 ? 1 : 0]];
        FighterData *of = &COMBAT_DATA_PTR->fighter[i == 0 ? 1 : 0];
        if (e->entity.anim.animId != last_anim[i]) {
            printf("[std] VBlank %u: fighter %d (type %ld) anim 0x%02X (%d frames); HP %d/%d MP %d/%d gauge %d/%d | "
                   "fighter %d HP %d/%d MP %d/%d\n", vblank, i, (long)e->entity.type, e->entity.anim.animId,
                   e->entity.anim.frameCount, hp, e->stats.base.hp, mp, e->stats.base.mp, f->finisherProgress,
                   f->finisherGoal, i == 0 ? 1 : 0, o->stats.current.currentHP - of->hpDamageBuffer, o->stats.base.hp,
                   o->stats.current.currentMP - of->mpDamageBuffer, o->stats.base.mp);
            last_anim[i] = e->entity.anim.animId;
        }
        if ((last_hp[i] >= 0 && hp > last_hp[i]) || (last_mp[i] >= 0 && mp > last_mp[i])) {
            printf("[std+] VBlank %u: fighter %d (type %ld) HP %d -> %d/%d, MP %d -> %d/%d (anim 0x%02X frame %d)\n",
                   vblank, i, (long)e->entity.type, last_hp[i], hp, e->stats.base.hp, last_mp[i], mp, e->stats.base.mp,
                   e->entity.anim.animId, e->entity.anim.animFrame);
        }
        last_hp[i] = hp, last_mp[i] = mp;
        if (vblank % 300 == 0) {
            printf("[stdhp] VBlank %u: fighter %d (type %ld) HP %d/%d (draining %d) MP %d/%d gauge %d/%d\n", vblank, i,
                   (long)e->entity.type, e->stats.current.currentHP, e->stats.base.hp, f->hpDamageBuffer,
                   e->stats.current.currentMP, e->stats.base.mp, f->finisherProgress, f->finisherGoal);
        }
    }
}

/* DW1_ITEM_AT=V,ITEM (2026-11-18): at VBlank V, once the game is in the field or a field battle (game state 0 or 1),
 * run the retail item function ITEM_FUNCTIONS[ITEM] on the partner, as the Tamer's thrown or fed item does (main.c,
 * partner.c): 0-3 the HP recoveries, 7 the Double Floppy (their healing sparkles: particle.c). */
static void Game_ItemAt(unsigned vblank)
{
    static int init, item = -1;
    static unsigned at;
    if (!init) {
        const char *e = getenv("DW1_ITEM_AT");
        init = 1;
        if (e == NULL || sscanf(e, "%u,%d", &at, &item) != 2 || item < 0 || item >= 128) item = -1;
    }
    if (item < 0 || vblank < at || (GAME_STATE != 0 && GAME_STATE != 1) || ITEM_FUNCTIONS[item] == NULL ||
        PARTNER_ENTITY.digimonEntity.entity.posData == NULL) return;
    printf("[item] VBlank %u: ITEM_FUNCTIONS[%d] on the partner (game state %d), HP %d / %d\n", vblank, item, GAME_STATE,
           PARTNER_ENTITY.digimonEntity.stats.current.currentHP, PARTNER_ENTITY.digimonEntity.stats.base.hp);
    ITEM_FUNCTIONS[item](item);
    printf("[item] VBlank %u: after: HP %d\n", vblank, PARTNER_ENTITY.digimonEntity.stats.current.currentHP);
    item = -1;
}

/* Once per VBlank (host/testhooks.c): logs the scene's steps and takes the later snapshots. */
void Game_WatchTick(unsigned vblank)
{
    char *now = snap_now;
    int cur[6], k, changed = 0, vision = 0;
    Game_BattleWatch(vblank);
    Game_ArenaWatch(vblank);
    Game_ItemAt(vblank);
    if (watch_kind == 0) return;
#ifdef DW12_VISION_ROUTINE
    vision = DW12_VISION;
#endif
    cur[0] = PARTNER_STATE;
    cur[1] = PARTNER_SUB_STATE;
    cur[2] = EVO_SEQUENCE_DATA.state;
    cur[3] = (int)PARTNER_ENTITY.digimonEntity.entity.type;
    cur[4] = vision;
    cur[5] = PARTNER_ENTITY.digimonEntity.entity.anim.animId;
    for (k = 0; k < 6; k++) changed |= cur[k] != watch_last[k];
    if (changed) {
        printf("[watch] VBlank %u: partner state %d/%d, scene state %d timer %ld, type %d, vision %d, anim %d\n", vblank,
               cur[0], cur[1], cur[2], (long)EVO_SEQUENCE_DATA.timer, cur[3], cur[4], cur[5]);
        memcpy(watch_last, cur, sizeof(cur));
    }
    if (watch_kind == 1) {
        if (watch_phase == 0 && vision == 2) {
            snapshot(now);
            snap_print("restored", now);
            /* the scene still runs: the partner state, the flag and EVOLUTION_TARGET (given back at the end) */
            snap_diff("restored", now, " partner_state vision evoTarget ");
            watch_phase = 1;
        }
        if (vision == 0 && PARTNER_STATE == 1) {
            snapshot(now);
            snap_print("end", now);
            snap_diff("end", now, NULL);
            printf("[vision] VBlank %u: over\n", vblank);
            watch_kind = 0;
        }
    } else if (watch_kind == 2) {
        if (watch_phase == 0 && PARTNER_STATE == 13) watch_phase = 1;
        if (watch_phase == 1 && PARTNER_STATE == 1) {
            snapshot(now);
            snap_print("after", now);
            snap_diff("after", now, NULL);
            printf("[evolve] VBlank %u: over\n", vblank);
            watch_kind = 0;
        }
    }
}

/* Evolves the partner into TYPE (--evolve) the way an evolution item does (item.c: EVOLUTION_TARGET, Tamer state 6,
   partner state 13). */
int Game_Evolve(int type)
{
    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1 || PARTNER_STATE != 1) return 0;
    printf("[test] evolve the partner (type %ld) into type %d\n", (long)PARTNER_ENTITY.digimonEntity.entity.type,
           type);
    watch_begin(2);
    EVOLUTION_TARGET = (int16_t)type;
    tamerSetState(6);
    partnerSetState(13);
    return 1;
}

/* A G11 vision (--vision): as a script's SET_PSTAT 0xF7 / 0xF8 (the stand-in's tile, 0xFF: where the partner is),
   SET_PSTAT 0xFE TYPE, CALL_DIGIMON_ROUTINE 11, with the game time stopped (scriptPauseGame) and the Tamer held
   (state 6, as --evolve); the sync bit set afterwards so the end lets the Tamer walk again, as an item evolution. */
int Game_Vision(int type, int tile_x, int tile_z)
{
    if (GAME_STATE != 0 || TAMER_STATE != 0 || IS_SCRIPT_PAUSED != 1 || PARTNER_STATE != 1) return 0;
#ifdef DW12_VISION_ROUTINE
    printf("[vision] VBlank %u: partner type %ld; vision of %d -> %d, tile %d %d\n", Host_VBlankCount(),
           (long)PARTNER_ENTITY.digimonEntity.entity.type, (int)dw12VisionFrom(type), type, tile_x, tile_z);
    stopGameTime();
    watch_begin(1);
    writePStat(0xf7, (uint8_t)tile_x);
    writePStat(0xf8, (uint8_t)tile_z);
    writePStat(0xfe, (uint8_t)type);
    tamerSetState(6);
    callDigimonRoutine(DW12_VISION_ROUTINE);
    if (DW12_VISION == 0) {
        printf("[vision] not started (no stand-in for type %d)\n", type);
        watch_kind = 0;
        tamerSetState(0);
        startGameTime();
        return 1;
    }
    SOME_SCRIPT_SYNC_BIT = 1;
#else
    printf("[vision] this build has no vision routine (G11, g11_vision_patch_sources.py)\n");
    (void)type;
    (void)tile_x;
    (void)tile_z;
#endif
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

/* Sets a story trigger with the game's own setTrigger (--trigger; 45: has the Old Rod), or clears it with unsetTrigger
 * when given as -ID. */
void setTrigger(uint16_t trigger);
void unsetTrigger(uint16_t trigger);

void Game_SetTrigger(int trigger)
{
    if (trigger < 0) {
        unsetTrigger((uint16_t)-trigger);
        printf("[test] trigger %d cleared\n", -trigger);
        return;
    }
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
