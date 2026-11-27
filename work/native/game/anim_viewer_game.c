/* Native-only game side of the test menu's Anims page (host/devmenu.c, F1): shows any Digimon in the partner's place
 * at once, without the evolution scene, and plays its animation slots one after another for review (the user,
 * 2026-11-16: "a dashboard to automatically play them up in game ... skip the evolution scene to save time").
 *
 * The swap is the part of the game's own model change that loads a model, nothing else: what initializePartner and
 * G11's vision stand-in do (partner_impl.c, partner.c dw12VisionPlace): the partner object removed, the MMD read into
 * the partner buffer with its texture (thunkLoadMMD), the object set up again for it (initializeDigimonObject), the
 * voice and battle sounds of the type (loadPartnerSounds; they pass through GENERAL_BUFFER, where the field keeps the
 * map's TFS, so that is read again as the end of the evolution does: readMapTFS). The partner's stats, techs, name,
 * PARTNER_PARA and the raised flags are not touched (an evolution's EVL_applyEvolution changes those; the Evolution
 * page's instant evolution, game/devmenu_game.c, calls that one).
 *
 * While a run plays: the partner in state 12 (partnerTickOverworld then only ticks its animation: no AI, no care),
 * the Tamer in state 6 (stands still; NPCs start no talk or battle unless he is in state 0), the game clock stopped
 * (no hours pass, no hunger or tiredness), the game's buttons blocked (host/video.c). Each slot starts on the
 * partner's spot facing the chosen way, after its home idle (0x00, or the battle stance 0x21 for battle slots and
 * techs); a slot's root motion moves it (the camera pans after it with the game's own createCameraMovement) or not
 * (anim.animFlag bit 2, "in place"); between slots it goes back to its spot. One-shots play once; loops 2 or 3
 * cycles, then end the game's way (loopCount 255 -> 1: the current cycle and the slot's outro), praise / scold loops
 * after one cycle as partner.c plays them. At the end, or on Stop, the partner the player had comes back on its spot
 * as it was, the states, the clock and the camera follow are given back, and the partner's state is compared with a
 * snapshot from the start ([vdiff] lines, game/test_hooks_game.c).
 *
 * Called on the game thread between two frames: Dev_AnimTick every VBlank (host/main.c via DevMenu_Tick), the rest
 * from the menu's keys. Only plain values and ASCII text cross to the host. */
#include <stdio.h>
#include <string.h>

#include <libgs.h>
#include <libgte.h>

#include <dw/anim.h>
#include <dw/btl.h>
#include <dw/clock.h>
#include <dw/entity.h>
#include <dw/evl.h>
#include <dw/file.h>
#include <dw/map.h>
#include <dw/model.h>
#include <dw/params.h>
#include <dw/script.h>

#ifndef NUM_ORIGINAL_DIGIMON
#define NUM_ORIGINAL_DIGIMON NUM_DIGIMON /* vanilla: no added types */
#endif

extern int8_t TAMER_STATE, PARTNER_STATE;
extern uint8_t CURRENT_SCREEN;
extern int32_t CAMERA_FOLLOW_PLAYER;
extern int8_t CAMERA_HAS_TARGET;
extern char *PTR_DIGIMON_FILE_NAMES[];
extern char *MOVE_NAMES[];
extern uint8_t MAP_COLLISION_DATA[];
void entityLookAtLocation(Entity *entity, VECTOR *pos);
void partnerSetState(int32_t state);
void tamerSetState(int32_t state);
void partnerTick(int32_t instanceId);
int32_t loadPartnerSounds(int32_t type);
void readMapTFS(int32_t mapId);
void createCameraMovement(VECTOR *target, int32_t instanceId);
void setCameraFollowPlayer(void);
void unsetCameraFollowPlayer(void);
void stopGameTime(void);
void startGameTime(void);
int16_t getMapRotation(void);
unsigned Host_VBlankCount(void);
void Game_SnapBegin(void);                            /* game/test_hooks_game.c */
int Game_SnapCompare(const char *tag, const char *skip);

#define AV_MAX 512            /* playlist entries */
#define PARTNER_BONES 40      /* PARTNER_POSITION_DATA / _MOMENTUM_DATA / PARTNER_WIREFRAME_SUB (native_build.py) */
#define TECH_FIRST 0x2E
#define LEAD_VBLANKS 40       /* the home idle before a slot */
#define LEAD_NEW_VBLANKS 70   /* ... when the model was just swapped: time to see who it is */
#define HOLD_VBLANKS 36       /* the end of a slot held before the next */
#define SKIP_VBLANKS 90       /* a skipped entry's note shown */
#define STILL_VBLANKS 45      /* a frame that stays this long: a held pose (a loop that only holds) */
#define MAX_VBLANKS (60 * 30) /* any slot is cut after 30 s */
#define CAMERA_SLACK 420      /* the camera pans after the partner once it is this far from the view's centre */
#define CAMERA_STEPS 12

enum { PH_LEAD = 1, PH_PLAY, PH_HOLD };
enum { AV_NEXT, AV_PREV, AV_NEXT_TYPE, AV_PREV_TYPE, AV_PAUSE, AV_REPLAY, AV_STOP };

static struct {
    int active;
    int n, i;
    short type[AV_MAX];
    unsigned char slot[AV_MAX];
    int orig_type, shown;
    VECTOR spot;               /* where the slots play: a free floor area in front of the Tamer (choose_spot) */
    SVECTOR spot_rot;
    VECTOR home;               /* where the partner stood, and its turn, given back at the end */
    SVECTOR home_rot, tamer_rot;
    int8_t flat, flat_timer, on_map, on_screen;
    int time_running, camera_follow, screen;
    int16_t energy;            /* PARTNER_PARA.energyLevel: tickConditionBoundaries caps it at the shown type's energyCap */
    int phase, timer, paused, was_running;
    int frame_last, frame_still, cycles, want, released, loop_len, lead;
    VECTOR cam;                /* the view's centre as far as the viewer moved it */
    int cam_moved, pan_wait;
    int root, facing;          /* options: root motion moves it (1) or not; facing (FACING_*) */
    char note[120];            /* why an entry was skipped, or how a run ended */
    unsigned started;
} av = { .root = 1, .facing = 1 };

static PartnerEntity *const P = &PARTNER_ENTITY;
#define E (&P->digimonEntity.entity)

/* ---- what can be shown ---- */

static int model_size(int type)
{
    char path[32];
    FileLookup lookup;
    if (type <= 0 || type >= NUM_DIGIMON || PTR_DIGIMON_FILE_NAMES[type] == NULL || PTR_DIGIMON_FILE_NAMES[type][0] == 0) {
        return -1;
    }
    snprintf(path, sizeof(path), "CHDAT\\MMD0\\%s.MMD", PTR_DIGIMON_FILE_NAMES[type]);
    path[9] = (char)('0' + type / 30);
    memset(&lookup, 0, sizeof(lookup));
    if (lookupFileTable(&lookup, path) == 0) {
        return -1;
    }
    return (int)lookup.size;
}

/* NULL when `type` can stand in the partner's place, else why not. */
const char *Dev_AnimWhyNot(int type)
{
    static char why[64];
    int size;
    if (type <= 0 || type >= NUM_DIGIMON) {
        return "not a Digimon of this build";
    }
    if (DIGIMON_DATA[type].boneCount <= 0 || DIGIMON_SKELETONS[type] == NULL) {
        return "no skeleton";
    }
    if (DIGIMON_DATA[type].boneCount > PARTNER_BONES) {
        snprintf(why, sizeof(why), "%d bones, the partner holds %d", (int)DIGIMON_DATA[type].boneCount, PARTNER_BONES);
        return why;
    }
    size = model_size(type);
    if (size <= 0) {
        return "no model file on this disc";
    }
    if (size > NATIVE_MODEL_ROOM) {
        snprintf(why, sizeof(why), "model of %d KB, the partner buffer holds %d", size / 1024, NATIVE_MODEL_ROOM / 1024);
        return why;
    }
    return NULL;
}

int Dev_AnimCanShow(int type)
{
    return Dev_AnimWhyNot(type) == NULL;
}

#ifdef DW12_RETIRED_TYPE
#define RETIRED(t) DW12_RETIRED_TYPE(t)   /* G3: species.json "retired_to" (Crabmon): not offered by the menu */
#else
#define RETIRED(t) 0
#endif

/* The next type after `type` going `dir` that can be shown (added_only: the mod's own, NUM_ORIGINAL_DIGIMON on); a
   retired type is left out, as on the Evolution page. */
int Dev_AnimTypeStep(int type, int dir, int added_only)
{
    int i, t = type;
    for (i = 0; i < NUM_DIGIMON; i++) {
        t = (t + dir + NUM_DIGIMON) % NUM_DIGIMON;
        if ((!added_only || t >= NUM_ORIGINAL_DIGIMON) && !RETIRED(t) && Dev_AnimCanShow(t)) {
            return t;
        }
    }
    return type;
}

/* ---- slots ---- */

static const char *const SLOT_NAMES[TECH_FIRST] = {
    "idle", "weak idle", "walk", "slow walk", "run", "happy", "(unused)", "sad", "eat", "sleep",
    "poop", "praise / pet", "scold", "refuse food", "sick / injured", "hungry", "needs toilet", "sleepy",
    "tired", "unhappy", "script 0x14", "script 0x15", "brains training", "script 0x17", "script 0x18",
    "scold (deserved)", "script 0x1A", "HP training", "hatch / script", "script 0x1D", "script 0x1E",
    "script 0x1F", "script 0x20", "battle idle", "weak battle idle", "battle walk", "battle run", "block",
    "(unused)", "(unused)", "hit front", "hit back", "victory", "faint", "get up", "(unused)",
};

/* A tech slot's technique (0x2E + its place in the type's list), or -1. */
static int tech_of(int type, int slot)
{
    int k = slot - TECH_FIRST, m;
    if (type <= 0 || type >= NUM_DIGIMON || k < 0 || k >= 16) {
        return -1;
    }
    m = DIGIMON_DATA[type].moves[k];
    return m == 0xFF ? -1 : m;
}

/* A slot's name: "unhappy", "hit front", a technique by its name ("Poison Powder"; the last may be the finisher). */
const char *Dev_AnimSlotLabel(int type, int slot)
{
    static char buf[48];
    const char *s;
    int m, j, k = 0;
    if (slot >= 0 && slot < TECH_FIRST) {
        return SLOT_NAMES[slot];
    }
    m = tech_of(type, slot);
    s = m >= 0 && m < 128 && MOVE_NAMES[m] != NULL ? MOVE_NAMES[m] : "";
    for (j = 0; s[j] && k < (int)sizeof(buf) - 1; j++) {   /* printable ASCII only (the 8x8 font) */
        buf[k++] = s[j] >= 0x20 && s[j] < 0x7F ? s[j] : ' ';
    }
    buf[k] = 0;
    return k ? buf : "tech";
}

/* The slots the game can play for `type`: 0x00-0x2D and each technique it has. */
static int slot_valid(int type, int slot)
{
    return (slot >= 0 && slot < TECH_FIRST) || tech_of(type, slot) >= 0;
}

int Dev_AnimSlotStep(int type, int slot, int dir)
{
    int i, s = slot;
    for (i = 0; i < TECH_FIRST + 16; i++) {
        s = (s + dir + TECH_FIRST + 16) % (TECH_FIRST + 16);
        if (slot_valid(type, s)) {
            return s;
        }
    }
    return slot;
}

/* Every slot of `type` (out: up to max); the techs as the type's list has them. */
int Dev_AnimSlots(int type, unsigned char *out, int max, int techs_only)
{
    int s, n = 0;
    for (s = techs_only ? TECH_FIRST : 0; s < TECH_FIRST + 16 && n < max; s++) {
        if (slot_valid(type, s)) {
            out[n++] = (unsigned char)s;
        }
    }
    return n;
}

/* The loaded model's slot table holds `slot` (table length: the first animation's offset; 0: an empty slot). */
static int slot_loaded(int slot)
{
    uint32_t *table = (uint32_t *)E->animPtr;
    uint32_t first = 0xFFFFFFFFu;
    int k;
    if (table == NULL) {
        return 0;
    }
    for (k = 0; k < 64; k++) {
        if (table[k] != 0 && table[k] < first) {
            first = table[k];
        }
        if ((uint32_t)(k + 1) * 4 >= first) {
            break;
        }
    }
    return first != 0xFFFFFFFFu && (uint32_t)slot < first / 4 && table[slot] != 0;
}

/* ---- the swap ---- */

/* The partner slot shows `type` where it stands (its own MMD, texture and sounds; nothing else changes). */
static void show_model(int type)
{
    PositionData *p = E->posData;
    VECTOR pos = p->location;
    SVECTOR rot = p->rotation;
    int8_t on_map = E->isOnMap, on_screen = E->isOnScreen, flat = E->flatSprite, flat_timer = E->flatTimer;
    removeEntity(E->type, 1);
    ENTITY_TABLE[1] = NULL;
    thunkLoadMMD(type, 3);
    ENTITY_TABLE[1] = (Entity *)&PARTNER_ENTITY;
    initializeDigimonObject(type, 1, partnerTick);
    setEntityPosition(1, pos.vx, pos.vy, pos.vz);
    setEntityRotation(1, rot.vx, rot.vy, rot.vz);
    setupEntityMatrix(1);
    E->isOnMap = on_map;
    E->isOnScreen = on_screen;
    E->flatSprite = flat;
    E->flatTimer = flat_timer;
    startAnimation(E, 0);
    loadPartnerSounds(type);
    readMapTFS(CURRENT_SCREEN);   /* the sounds went through GENERAL_BUFFER, the field's copy of the map's TFS */
    av.shown = type;
    printf("[anim] VBlank %u: the partner's place shows %s (type %d)\n", Host_VBlankCount(), DIGIMON_NAME(type), type);
}

enum { FACING_AS_IS, FACING_THREE_QUARTER, FACING_FRONT, FACING_SIDE, FACING_BACK, FACINGS };
static const char *const FACING_NAMES[FACINGS] = { "as it stood", "toward the camera, 3/4", "toward the camera",
                                                   "side on", "its back to the camera" };

const char *Dev_AnimFacingName(int f)
{
    return f >= 0 && f < FACINGS ? FACING_NAMES[f] : "";
}

static int facing_rotation(void)
{
    /* a walk "down" the screen faces the map's rotation (test_hooks_game.c pad_toward): toward the camera */
    int down = getMapRotation();
    switch (av.facing) {
    case FACING_THREE_QUARTER: return (down - 0x180) & 0xFFF;
    case FACING_FRONT: return down & 0xFFF;
    case FACING_SIDE: return (down - 0x400) & 0xFFF;
    case FACING_BACK: return (down + 0x800) & 0xFFF;
    default: return av.home_rot.vy;
    }
}

/* A floor tile the game lets an entity walk on (map_collision.c: bit 0x80 blocks; tile size 100, (50, 50) the centre). */
static int tile_free(long x, long z)
{
    int tx = (int)(x / 100) + 50, tz = 50 - (int)(z / 100);
    if (x < 0) tx--;
    if (z > 0) tz--;
    return tx >= 0 && tx < 100 && tz >= 0 && tz < 100 && (MAP_COLLISION_DATA[tx + tz * 100] & 0x80) == 0;
}

static int area_free(long x, long z)
{
    int dx, dz;
    for (dx = -150; dx <= 150; dx += 75) {
        for (dz = -150; dz <= 150; dz += 75) {
            if (!tile_free(x + dx, z + dz)) {
                return 0;
            }
        }
    }
    return tile_free(x, z);
}

/* The spot the slots play on: free floor in front of the Tamer, toward the camera (else beside him), so he does
   not stand between it and the camera; else where the partner stands. */
static void choose_spot(void)
{
    static const int TURN[5] = { 0, -0x200, 0x200, -0x400, 0x400 };   /* down, down-right, down-left, right, left */
    static const int DIST[2] = { 420, 320 };
    VECTOR *t = &TAMER_ENTITY.entity.posData->location;
    int down = getMapRotation(), d, k;
    av.spot = av.home;
    av.spot_rot = av.home_rot;
    for (d = 0; d < 2; d++) {
        for (k = 0; k < 5; k++) {
            int a = (down + TURN[k]) & 0xFFF;   /* facing a walks along (-sin a, -cos a): test_hooks_game.c */
            long x = t->vx - ((long)rsin(a) * DIST[d] >> 12), z = t->vz - ((long)rcos(a) * DIST[d] >> 12);
            if (area_free(x, z)) {
                av.spot.vx = x;
                av.spot.vz = z;
                av.spot.vy = av.home.vy;
                return;
            }
        }
    }
}

/* Back on its spot, turned the chosen way. */
static void place(void)
{
    setEntityPosition(1, av.spot.vx, av.spot.vy, av.spot.vz);
    setEntityRotation(1, av.spot_rot.vx, (int16_t)facing_rotation(), av.spot_rot.vz);
    setupEntityMatrix(1);
}

static long isqrt_l(long v)
{
    long r = 0;
    while ((r + 1) * (r + 1) <= v) r++;
    return r;
}

static long dist2(const VECTOR *a, const VECTOR *b)
{
    long dx = a->vx - b->vx, dz = a->vz - b->vz;
    return dx * dx + dz * dz;
}

/* The game's own camera pan (map.c: it streams the background tiles as it goes), one at a time. */
static void camera_to(const VECTOR *target, int steps)
{
    VECTOR t = *target;
    if (av.pan_wait > 0 || CAMERA_HAS_TARGET) {
        return;
    }
    createCameraMovement(&t, steps);
    printf("[anim] VBlank %u: camera pans to %ld %ld\n", Host_VBlankCount(), (long)t.vx, (long)t.vz);
    av.cam = t;
    av.cam_moved = 1;
    av.pan_wait = steps * 3 + 12;   /* VBlanks: the field runs at 20 frames a second */
}

/* ---- the run ---- */

static int home_idle(int slot)
{
    return slot >= 0x21 ? 0x21 : 0x00;
}

static void hold(int vblanks_note)
{
    av.phase = PH_HOLD;
    av.timer = vblanks_note > 0 ? HOLD_VBLANKS - vblanks_note : 0;
}

static void begin_entry(void)
{
    int type = av.type[av.i], slot = av.slot[av.i];
    const char *why = Dev_AnimWhyNot(type);
    av.note[0] = 0;
    av.cycles = av.released = av.loop_len = 0;
    av.want = 0;
    if (why != NULL) {
        snprintf(av.note, sizeof(av.note), "skipped: can't be shown here (%s)", why);
        printf("[anim] entry %d/%d: type %d %s\n", av.i + 1, av.n, type, av.note);
        hold(SKIP_VBLANKS);
        return;
    }
    av.lead = LEAD_VBLANKS;
    if (type != av.shown) {
        show_model(type);
        av.lead = LEAD_NEW_VBLANKS;
    }
    place();
    startAnimation(E, (uint8_t)(slot_loaded(home_idle(slot)) ? home_idle(slot) : 0));
    av.phase = PH_LEAD;
    av.timer = 0;
    if (dist2(&av.spot, &av.cam) > 150L * 150L) {
        camera_to(&av.spot, CAMERA_STEPS);
    }
}

static void start_slot(void)
{
    int slot = av.slot[av.i];
    if (!slot_loaded(slot)) {
        snprintf(av.note, sizeof(av.note), "skipped: the slot is empty in this model");
        printf("[anim] entry %d/%d: %s 0x%02X %s %s\n", av.i + 1, av.n, DIGIMON_NAME(av.shown), slot,
               Dev_AnimSlotLabel(av.shown, slot), av.note);
        hold(SKIP_VBLANKS);
        return;
    }
    place();
    startAnimation(E, (uint8_t)slot);
    if (!av.root) {
        E->anim.animFlag |= 2;   /* applyRootMomentum: no root motion */
    }
    av.frame_last = E->anim.animFrame;
    av.frame_still = 0;
    av.cycles = av.released = av.loop_len = 0;
    av.want = (slot == 0x0B || slot == 0x0C || slot == 0x19) ? 1 : 3; /* praise / scold: one cycle, as partner.c */
    av.phase = PH_PLAY;
    av.timer = 0;
    printf("[anim] VBlank %u: entry %d/%d: %s 0x%02X %s, %d frames\n", Host_VBlankCount(), av.i + 1, av.n,
           DIGIMON_NAME(av.shown), slot, Dev_AnimSlotLabel(av.shown, slot), E->anim.frameCount);
}

/* A forever loop ends after the current cycle and its outro (the game's way: loopCount 255 -> 1). */
static void release_loop(void)
{
    if (E->anim.loopCount == 0xFF) {
        E->anim.loopCount = 1;
    }
    av.released = 1;
}

static void watch_slot(void)
{
    EntityAnim *a = &E->anim;
    int frame = a->animFrame;
    if (a->animId != av.slot[av.i] || !(a->animFlag & 1)) {   /* over (or something else started one) */
        printf("[anim] VBlank %u: entry %d/%d over at frame %d after %d VBlanks, %d cycle(s); at %ld %ld %ld, %ld "
               "from its spot\n", Host_VBlankCount(), av.i + 1, av.n, frame, av.timer, av.cycles + (av.loop_len > 0),
               (long)E->posData->location.vx, (long)E->posData->location.vy, (long)E->posData->location.vz,
               isqrt_l(dist2(&E->posData->location, &av.spot)));
        hold(0);
        return;
    }
    if (frame < av.frame_last) {   /* a loop went round */
        av.cycles++;
        if (av.cycles == 1) {
            av.loop_len = av.frame_last - frame + 1;
            if (av.want > 1) {
                av.want = av.loop_len >= 40 ? 2 : 3;   /* 2 cycles of a long loop, 3 of a short one */
            }
        }
    }
    av.frame_still = frame == av.frame_last ? av.frame_still + 1 : 0;
    av.frame_last = frame;
    if (av.want > 0 && av.cycles + 1 >= av.want && !av.released) {
        release_loop();
    }
    if (av.released && a->loopCount == 0xFF) {
        a->loopCount = 1;   /* as the game does every frame: the loop op loads 255 again when it is reached */
    }
    if (av.frame_still >= STILL_VBLANKS) {   /* a loop that only holds a pose */
        if (!av.released) {
            release_loop();
            av.frame_still = 0;
        } else {
            hold(0);
            return;
        }
    }
    if (av.timer >= MAX_VBLANKS) {
        printf("[anim] entry %d/%d cut after 30 s\n", av.i + 1, av.n);
        hold(0);
        return;
    }
    if (av.root && dist2(&E->posData->location, &av.cam) > (long)CAMERA_SLACK * CAMERA_SLACK) {
        camera_to(&E->posData->location, CAMERA_STEPS);   /* root motion carried it toward the edge */
    }
}

static int in_field(void)
{
    return TAMER_ENTITY.entity.posData != NULL && GAME_STATE == 0 && CURRENT_SCREEN == av.screen &&
           ENTITY_TABLE[1] == (Entity *)&PARTNER_ENTITY;
}

static void finish(const char *why)
{
    int diffs;
    if (!av.active) {
        return;
    }
    if (av.paused) {
        av.paused = 0;
    }
    if (in_field()) {
        if (av.shown != av.orig_type) {
            show_model(av.orig_type);
        }
        setEntityPosition(1, av.home.vx, av.home.vy, av.home.vz);
        setEntityRotation(1, av.home_rot.vx, av.home_rot.vy, av.home_rot.vz);
        TAMER_ENTITY.entity.posData->rotation = av.tamer_rot;
        setupEntityMatrix(0);
        setupEntityMatrix(1);
        E->flatSprite = av.flat;
        E->flatTimer = av.flat_timer;
        E->isOnMap = av.on_map;
        startAnimation(E, 0);
        PARTNER_PARA.energyLevel = av.energy;   /* lowered to a shown type's cap (the only per-frame change) */
        partnerSetState(1);
        tamerSetState(0);
        if (av.time_running) {
            startGameTime();
        }
        if (av.cam_moved) {
            av.pan_wait = 0;
            camera_to(&TAMER_ENTITY.entity.posData->location, CAMERA_STEPS);   /* ends with the follow back on */
        } else if (av.camera_follow) {
            setCameraFollowPlayer();
        }
    }
    av.active = 0;
    snprintf(av.note, sizeof(av.note), "%s", why);
    printf("[anim] VBlank %u: run over (%s): %s is the partner again, at %ld %ld %ld\n", Host_VBlankCount(), why,
           DIGIMON_NAME(E->type), (long)E->posData->location.vx, (long)E->posData->location.vy,
           (long)E->posData->location.vz);
    /* everything but the camera's place and the animation's texture frames (eyes) should be as at the start */
    diffs = Game_SnapCompare("anim", " vram ");
    printf("[anim] partner state compared with the start: %d difference(s)\n", diffs);
}

static void go_to(int i)
{
    if (i >= av.n) {
        finish("the end of the list");
        return;
    }
    av.i = i < 0 ? 0 : i;
    av.paused = 0;
    begin_entry();
}

/* Starts a run of n (type, slot) entries from `first`; 0 when the partner is not walking freely in the field. */
int Dev_AnimStart(const short *types, const unsigned char *slots, int n, int first)
{
    int k;
    if (av.active || n <= 0 || TAMER_ENTITY.entity.posData == NULL || GAME_STATE != 0 || TAMER_STATE != 0 ||
        IS_SCRIPT_PAUSED != 1 || PARTNER_STATE != 1 || ENTITY_TABLE[1] != (Entity *)&PARTNER_ENTITY) {
        return 0;
    }
    if (n > AV_MAX) {
        n = AV_MAX;
    }
    for (k = 0; k < n; k++) {
        av.type[k] = types[k];
        av.slot[k] = slots[k];
    }
    Game_SnapBegin();
    av.n = n;
    av.orig_type = av.shown = (int)E->type;
    av.home = E->posData->location;
    av.home_rot = E->posData->rotation;
    av.tamer_rot = TAMER_ENTITY.entity.posData->rotation;
    choose_spot();
    av.flat = E->flatSprite;
    av.flat_timer = E->flatTimer;
    av.on_map = E->isOnMap;
    av.time_running = IS_GAMETIME_RUNNING;
    av.energy = PARTNER_PARA.energyLevel;
    av.camera_follow = CAMERA_FOLLOW_PLAYER;
    av.screen = CURRENT_SCREEN;
    av.cam = TAMER_ENTITY.entity.posData->location;   /* the camera follows him: about the view's centre */
    av.cam_moved = 0;
    av.pan_wait = 0;
    av.active = 1;
    av.paused = 0;
    av.started = Host_VBlankCount();
    stopGameTime();
    tamerSetState(6);
    partnerSetState(12);
    entityLookAtLocation(&TAMER_ENTITY.entity, &av.spot);   /* he watches (as in the evolution scene) */
    setupEntityMatrix(0);
    unsetCameraFollowPlayer();
    E->flatSprite = -1;   /* drawn as a model (not flattened), and drawn at all */
    E->isOnMap = 1;
    printf("[anim] VBlank %u: run of %d entries from %d; partner %s (type %d) at %ld %ld %ld, screen %u; the slots "
           "play at %ld %ld %ld\n", Host_VBlankCount(), n, first + 1, DIGIMON_NAME(av.orig_type), av.orig_type,
           (long)av.home.vx, (long)av.home.vy, (long)av.home.vz, CURRENT_SCREEN, (long)av.spot.vx, (long)av.spot.vy,
           (long)av.spot.vz);
    for (k = NUM_ORIGINAL_DIGIMON; k < NUM_DIGIMON; k++) {   /* the added types this build cannot show, once a run */
        if (Dev_AnimWhyNot(k) != NULL) {
            printf("[anim] type %d %s can't be shown: %s\n", k, DIGIMON_NAME(k), Dev_AnimWhyNot(k));
        }
    }
    go_to(first);
    return 1;
}

/* Every VBlank. */
void Dev_AnimTick(void)
{
    if (!av.active) {
        return;
    }
    if (!in_field()) {
        finish("left the field");
        return;
    }
    if (IS_SCRIPT_PAUSED != 1 || PARTNER_STATE != 12 || TAMER_STATE != 6) {
        finish("interrupted by the game");   /* a script or the game took the partner or the Tamer */
        return;
    }
    if (av.pan_wait > 0) {
        av.pan_wait--;
    }
    if (av.paused) {
        return;
    }
    av.timer++;
    switch (av.phase) {
    case PH_LEAD:
        if (dist2(&av.spot, &av.cam) > 150L * 150L) {
            camera_to(&av.spot, CAMERA_STEPS);   /* back on the spot after a slot that moved it (when no pan runs) */
        }
        if (av.timer >= av.lead) {
            start_slot();
        }
        break;
    case PH_PLAY:
        watch_slot();
        break;
    case PH_HOLD:
        if (av.timer >= HOLD_VBLANKS) {
            go_to(av.i + 1);
        }
        break;
    default:
        break;
    }
}

void Dev_AnimControl(int cmd)
{
    int k;
    if (!av.active) {
        return;
    }
    switch (cmd) {
    case AV_NEXT: go_to(av.i + 1); break;
    case AV_PREV: go_to(av.i - 1); break;
    case AV_NEXT_TYPE:
        for (k = av.i; k < av.n && av.type[k] == av.type[av.i]; k++) {
        }
        go_to(k);
        break;
    case AV_PREV_TYPE:
        k = av.i;
        while (k > 0 && av.type[k - 1] == av.type[av.i]) k--;   /* this Digimon's first entry ... */
        if (k == av.i && k > 0) {                                 /* ... or, from there, the one before's */
            k--;
            while (k > 0 && av.type[k - 1] == av.type[k]) k--;
        }
        go_to(k);
        break;
    case AV_REPLAY: go_to(av.i); break;
    case AV_PAUSE:
        av.paused = !av.paused;
        if (av.paused) {
            av.was_running = E->anim.animFlag & 1;
            E->anim.animFlag &= (uint8_t)~1;   /* tickAnimation stands still */
        } else if (av.was_running) {
            E->anim.animFlag |= 1;
        }
        break;
    case AV_STOP: finish("stopped"); break;
    default: break;
    }
}

void Dev_AnimSetOptions(int root, int facing)
{
    av.root = root;
    av.facing = facing >= 0 && facing < FACINGS ? facing : FACING_THREE_QUARTER;
}

int Dev_AnimActive(void) { return av.active; }
int Dev_AnimIndex(void) { return av.i; }
int Dev_AnimCount(void) { return av.n; }
int Dev_AnimPaused(void) { return av.paused; }
int Dev_AnimPhase(void) { return av.phase; }
int Dev_AnimType(void) { return av.n > 0 ? av.type[av.i] : -1; }
int Dev_AnimSlot(void) { return av.n > 0 ? av.slot[av.i] : -1; }
int Dev_AnimOrigType(void) { return av.orig_type; }
const char *Dev_AnimNote(void) { return av.note; }

void Dev_AnimCycles(int *cycle, int *want)
{
    *cycle = av.cycles + 1;
    *want = av.want;
}
