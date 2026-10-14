/* Native-only game-side helpers: values the PS1 code reads from a register that the C source never sets (a call
 * that leaves out an argument, a local set on only some paths). Each was worked out from the PS1's machine code
 * (work/dw1/asm/us/...) and is passed explicitly in the staged sources (native_build.py EXACT_FIXES); on the PC the
 * C would read a stray stack word instead. Found by work/tools/native_call_audit.py. */
#include <stddef.h>
#include <stdint.h>

#include <libgs.h>

#include <dw/entity.h>
#include <dw/params.h>
#include <dw/world_object.h>

void partnerTick(int32_t instanceId);

_Static_assert(sizeof(PositionData) == 0x88 && offsetof(PositionData, scale) == 0x60,
               "PositionData laid out as the PS1 code indexes it (startAnimation, setupModelMatrix)");

/* handlePraiseScold, a scold right after an item was refused: happinessDelta is never set and the PS1 adds its
 * register s1, which there is still tickObjects' loop index (partnerTick, partnerTickOverworld and
 * partnerTickPraiseScold leave s1 alone): the partner's slot in WORLD_OBJECTS. */
int32_t Native_PartnerObjectSlot(void)
{
    int32_t i;

    for (i = 0; i < NUM_WORLD_OBJECTS && WORLD_OBJECTS[i].tick != partnerTick; i++) {
    }
    return i;
}

/* scriptSetEntityWalking and scriptStartAnimation call setActiveAnim(0xc) without the animation; the PS1 passes
 * register a1 as scriptNPCStartAnimation(scriptId, anim) leaves it. That function never writes a1: when no NPC has
 * the script, a1 is still anim; else startAnimation ran, which leaves a1 at 0 when the NPC has no such animation
 * (its early return copies the empty table entry), otherwise at its last setupModelMatrix's ScaleMatrix argument:
 * the address of the last bone's scale. */
int32_t Native_NPCStartAnimationA1(uint8_t scriptId, int32_t anim)
{
    NPCEntity *npc = NPC_ENTITIES;
    int32_t i;

    for (i = 0; i < 8; i++, npc++) {
        Entity *e = (Entity *)npc;
        int32_t bones;
        if (ENTITY_TABLE[i + 2] == NULL || npc->scriptId != scriptId) {
            continue;
        }
        if (((uint32_t *)e->animPtr)[anim & 0xFF] == 0) {
            return 0;
        }
        bones = (uint8_t)DIGIMON_DATA[e->type].boneCount;
        return (int32_t)(uintptr_t)&e->posData[bones > 1 ? bones - 1 : 0].scale;
    }
    return anim;
}
