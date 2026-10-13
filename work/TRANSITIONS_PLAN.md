# G7 plan: screen-change transitions (wipe instead of fade)

**Goal:** walking from one screen to the next should feel continuous. When the Tamer steps onto an exit, auto-control
keeps him running while a vertical line sweeps across the screen in the direction of travel. The load happens while
the screen is covered. The line then sweeps on to reveal the new screen, the Tamer and partner run in a few steps, and
control returns.

This is a plan to execute after WarGreymon is signed off. Statements marked *(verified)* come from the decomp
(`work/dw1/src`). Statements marked *(to check)* are inferences that step 0 or the first build must confirm.

## How a screen change works today

1. **Trigger.** Walking onto a tile trigger 110–119 sets `TARGET_MAP` / `CURRENT_EXIT` from `MAP_WARPS`, stops game
   time, unfollows the camera and puts the Tamer in state 5 (`tamer.c` ~656). *(verified)*
2. **`tamerTickChangeMap`** (`tamer.c` ~1330). *(verified)*
   - **Sub-state 0:** `fadeToBlack(20)` and the Tamer's walk animation (2).
   - **Sub-state 1:** shows the map name at fade frame 10. At frame 20 it calls `changeMap()`, then `fadeFromBlack(20)`.
   - **Sub-state 2:** when the fade-in ends, gives control back (Tamer state 0, partner state 1,
     `checkMapInteraction`, `startGameTime`).

   This is the auto-control we build on. The walk animation's root motion should carry the Tamer forward during the
   fade *(to check in step 0)*.
3. **Fade.** One full-screen subtractive `POLY_FT4` at ordering-table slot 1, brightness stepped per frame
   (`fade.c`, `renderFade`). The wipe can be drawn the same way. *(verified)*
4. **Loading.** `changeMap()` unloads the old map and runs the new map's head script. Its op 0xFB calls `loadMap()`,
   and the script stack then does `readMapTFS()` + `setupMap()`. *(verified)*
   - **Reads, in order:**
     - the `.MAP` file (camera, lights, background images uploaded to VRAM, objects, warps, NPC data, collision);
     - NPC models (`loadNPCModel` → `thunkLoadMMD`);
     - map sounds;
     - the `.TFS` tile file.
   - **Blocking:** every read waits on `CdReadSync` (`file.c` `readFile`), so the game loop, and with it all
     drawing, stops until the reads finish. *(verified)*
   - **Shared buffer:** `.MAP` and `.TFS` are both read into `GENERAL_BUFFER`. The `.MAP` contents are copied out or
     uploaded, but `setupMap` keeps pointers into the `.TFS` data (`MAP_CLUTS`), so the current screen's background
     depends on that buffer while it is shown. *(verified)*
5. **Spawn.** `loadMapEntities` places the Tamer at the warp's spawn point and facing, and the partner 200 units
   behind him (`tamer.c` `setupTamerOnWarp`, `setupPartnerOnWarp`). *(verified)*

**Time per change:** about 2 s of fades (2 × 20 ticks at 20 fps) plus the load. The load time is not measured yet
(step 0).

## Phase 1: the wipe (the actual G7 patch)

**Scope:** walking exits only (Tamer state 5). Doors and story transitions (`scriptTickChangeMap`, used by scripts)
keep their fade for now, because scripts may wait on `FADE_OUT_CURRENT` / `FADE_IN_CURRENT`. They can opt in later.

**Sequence (tick counts are tunable constants):**

| Phase | Ticks | What happens |
|---|---|---|
| Wipe out | ~8 | A bright vertical line enters from the side the Tamer is heading toward and sweeps across. Behind it, a black area with a soft gradient edge covers the old screen. The Tamer keeps running (run animation instead of walk), with the camera unfollowed as today. |
| Hold | 1 | Fully covered frame is displayed (double buffering keeps it on screen while the game loop is blocked). |
| Load | blocking | `changeMap()` exactly as today; the covered frame stays on screen. |
| Wipe in | ~8 | The line sweeps on in the same direction, uncovering the new screen. The Tamer spawns a short distance behind the warp spawn point and auto-runs to it; the partner follows. |
| Hand-over | 0 | Same as today's sub-state 2: control back, game time on, `checkMapInteraction`. |

**Direction:** project the Tamer's position at the trigger to screen space. If he is right of centre, the line runs
right → left (it looks like the camera panning toward where he is going), else left → right. Optionally use his
heading for exits in the middle of the screen. There is one rule for both halves, so the motion reads as one
continuous pan.

**Drawing** (one object, like the fade's 4005):
- **Cover:** a `POLY_F4` in black over the covered part.
- **Soft edge:** a `POLY_G4`, semi-transparent subtractive (the fade's blend mode), shading from full to zero across
  about 24 px.
- **Line:** a narrow `POLY_G4`, semi-transparent additive, bright in the middle and fading to the sides. Optionally a
  few thin streaks for a motion feel.
- **Ordering table:** slot 1, as the fade, so it draws over the map, entities and UI.

**Auto-run in:**
- At the spawn, offset the Tamer back along the spawn facing by about 1–2 strides. During the wipe-in, step him toward
  the real spawn point with the run animation, then idle.
- Collision is not an issue: the path is the warp's own entry lane *(to check: a few maps place the spawn next to a
  wall)*.
- **Fallback:** if a map gives trouble, spawn at the normal point and only play the run animation in place.

**Map name popup:** today it shows on every change. Proposal: drop it for walking exits, or show it only when the area
name changes (compare `MAP_ENTRIES[...].loadingName` of the old and new screen). Your call.

**Things to keep exactly as they are:**
- the `stopGameTime` / `startGameTime` pairing;
- `FADE_PROTECTION` semantics (read who uses it before replacing the fade object);
- `STORED_TAMER_POS` updates;
- the `PREVIOUS_SCREEN` / `PREVIOUS_EXIT` bookkeeping inside `changeMap`.

**Code shape (`g7_patch_sources.py`, same pattern as G5/G6):**
- New `dw12Wipe*` functions (start, tick, render) in `fade.c` or a new block.
- `tamerTickChangeMap` sub-states rewritten to use them. The original stays reachable behind a constant, so we can A/B
  in the same build.
- Constants: `WIPE_OUT_TICKS`, `WIPE_IN_TICKS`, `WIPE_EDGE_PX`, `RUN_IN_STEPS`.

## Step 0: measure first

A small Lua helper logs, per screen change, the ticks spent in each sub-state of Tamer state 5 and how long the
blocking load lasts (VSyncs while the game loop is stalled). It will run on 5–6 typical screens (town, forest, Drill
Tunnel, a screen with many NPCs).

This tells us how long the covered hold is on Redux's normal CD speed, and whether anything else needs attention
(e.g. a sound bank reload on every change).

## Phase 2 (optional, later): no frozen frame

**Goal:** keep the line or streaks animating during the load.

**Options, best first:**
1. **Async `.MAP` / `.TFS` reads.** `readFile` already uses the non-blocking `CdRead` and only spins on
   `CdReadSync`. The game also has an async read queue (`addFileReadRequest` / `tickFileReadQueue`, used by battle
   effects and the death-map preload).
   - **Plan:** once the screen is fully covered, stop drawing the old map (its background points into
     `GENERAL_BUFFER`), start the reads asynchronously, keep ticking the wipe, and continue the original setup when
     they complete.
   - **Hard part:** the load runs inside the map head script (op 0xFB `loadMap`, then the script stack's `.TFS` read)
     with `longjmp`s. The two big reads must become "start, then resume the script when done" without changing what
     the scripts see. NPC model and sound loads would stay blocking (smaller).
2. **Cheaper alternative:** keep the reads blocking and accept a held frame. With an emulator CD speed-up
   (DuckStation has one) the hold is close to zero.

**Recommendation:** decide after playing Phase 1. If the hold is short on your setup, Phase 2 isn't worth the risk.

**Native build (2026-10-13):** loads take no time there, so the wipe has no black cover: one sweep from the old
screen's last frame to the live new screen, for every map change (walking exits, doors, step-on exits, story warps),
from whichever of the four sides the Tamer heads toward, with a thin soft line; a new area's name drops down in a
small box at the top (`work/NATIVE_PORT_PLAN.md`, progress log, "Screen-change wipe on instant loads" and
"Area-name banner").

## Test checklist (Phase 1)

- Walk exits in all four screen directions, plus diagonal and mid-screen exits.
- Cross several exits quickly in a row (no stuck input, no double trigger, game time resumes).
- Partner following through the change; partner states such as sick, sleepy or carrying an item.
- **Exits during special states:** butterfly following, a pending scripted event on the next screen (head script
  runs as before), raining / time-of-day changes.
- Doors and story transitions still fade as before.
- Battle start right after a screen change.
- Save / load and death warps (`changeToDeathMap`) untouched.
