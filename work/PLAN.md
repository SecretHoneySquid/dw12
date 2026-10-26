# Phase 4: new screens (G9)

**Status (2026-10-15):** groundwork done and proven on a test disc; nothing new in the play disc yet (G9 runs only with
`g3_build.py ... --maps <registry>`). Format and tools: NOTES §27.

1. Map reader/writer (`dw1_map.py`): done. All 242 retail maps round-trip byte for byte.
2. Viewer and collision painting (`map_view.py`, `map_paint.py`): done. Collision lines up with the pictures, and
   painting round-trips.
3. Build step (`g9_maps.py`, `g9_patch_sources.py`, `g3_build.py --maps`): done. Screens go into the 11 free
   rows (239–246, 250–252), each with its own event script.
4. Script assembler and lifter (`dw1_script_asm.py`, `dw1_script_lift.py`): done. All 222 retail scripts lift to
   text and assemble back byte for byte; a retail section can be copied into a new script (`#lift`).
6. File City south (`work/maps/file_city_south.json`): a new area below the market, built from the market's own art
   (`map_kitbash.py`), reached from all 24 market versions (NOTES §27.4). Works on the test disc `g9_test`; waiting
   for the user's playtest before it goes on the play disc. 2026-10-16: a meadow from the main town's lawn instead of
   the circuit floor, the right side closed, Jijimon lives there after the final boss (NOTES §27.5).
5. End-to-end proof (`work/maps/test_screen.json`): done on the test disc `g9_test`. A recoloured copy of screen 28
   in slot 239, with its own name, is reached through a new exit at the bottom of the cave; its sign, NPC talk and
   way back work (NOTES §27.3).

Open for later: where new backgrounds come from (kitbash retail tiles, render scenes with the map's camera, paint);
HD art for new screens in the native pack; more than 11 screens (screen ids are one byte).

# To do

## New File City features (asked 2026-10-16; order: shop job, library, battle tower)

1. **Shop job at Triceramon's** (Triceramon = mod type 191, TRIC): a copy of Monochromon's price-setting job (his
   shop's script 49 hands off to scripts 199-202), in File City south. Pays Bits as Monochromon's does, plus Brains
   +30 and MP +300. Once per day. **Built and verified on the test disc `g9_test` (2026-10-16, NOTES §27.6)**: the
   workshop shed from the first forest in the meadow's top-right corner, the shop inside; waiting for the user's
   playtest.
   - **Open:** how Triceramon is recruited to the city. The user will decide later. Until then the shop waits for
     its own flag, which only the test menu sets.
2. **Library:** shelves by level (Fresh to Ultimate), then paged name menus. The user's Tamers University model as the
   building was tried and dropped (2026-10-16, the user's call: "remove library"); whether the feature itself stays
   is open.
   - Every Digimon the player has raised (the chart's raised flags) shows its requirements in soft wording ("very
     high Offense", "light", "few care mistakes"), generated from the real evolution data.
   - The others give a vague hint ("Grows from a Champion with great Speed").
3. **Battle tower:** a floor-select screen with floors 1-10, each one level harder. A floor unlocks when the one
   below is beaten. Rewards are rare items "and other cool things".
   - Built on story battles: opponents placed on the map with tuned stats and techniques.
   - Beating the S-rank cup (trigger 19, `TRIGGER_S_RANK_CUP_WON`) and all ten floors unlocks the final-final boss.
   - **Open:** who the boss is; what the other rewards are. (Story battles do take up to three opponents with
     their own stats: NOTES §30.6.)
   - **2026-10-18, the user's design:** the new area (File City South) becomes the "Scorched Frontier": a crater
     that grows with tower wins (1 win: cracks, green grass; 4: bigger, green shining through, yellower grass; 8:
     open rift, darker grass; 10: talk to it -> "Enter?" Yes/No -> the final area). Talking to it shows the
     virus line evolving: 1-3 wins egg -> Tsumemon, 4-6 Tsumemon -> Keramon, 7-9 Keramon -> Infermon, at 10
     Infermon -> Diaboromon before entering. Drafts: work/out/scorched_draft/stages. Houses: later.
     Design (NOTES §30.6): wins in triggers 790-799; crater looks = one map file per look picked at load (small
     map.c patch); visions = the real evolution scene on a swapped-in partner, restored after. Final area: DW2
     server rooms (NOTES §30.3).
   - **The user's decisions (2026-10-18, after the first drafts):** a floor-select screen (not one floor per
     visit); one weak retail Digimon on every floor for now; no S-rank-cup requirement for now; final boss
     Diaboromon in the DW2 rooms for now (may change); visions replay the real evolution scene; egg -> Tsumemon
     with a hidden egg stand-in species (type 205) so the shell shatters. Art feedback: stage 1 real cracks from
     the Great Canyon (not drawn lines); 4 wins: no hole yet, half the size, cracked ground spiking upwards with
     faint green; 8 wins: a crater the size of the old 4-win one whose floor shows Mt. Infinity's green circuit
     maze (the user's sketch), no lightning or cubes; 10 wins: the same style bigger, ground even more charred.
     **Built (2026-10-18, NOTES §30.8-30.13): test disc g11_test** (play_g11_test.bat): tower with floor select,
     five crater looks with the art, visions (real evolution scene, egg stand-in 205), final area (Server Room,
     Data Arena, Diaboromon, trigger 789). Open: the tower building and door (manhole placeholder), real
     opponents and rewards per floor, houses, HD tiles for the new screens.
   - **The user's playtest (2026-10-18) and the changes (NOTES §30.14):** the cracks are there from the start
     (look 1 is the screen's own look; the egg vision covers 0-3 wins); the press-X area runs along all the cracks
     (and 4 cells around the craters); walking up to the crater plays the stage's vision by itself the first time
     (a step-on ring outside the press-X area); a vision is a quick white flash straight into the 3D scene (no
     partner-as-egg in the field, no "!" bubble, no waits); File City South is zoomed out to 0.85 (the user: the
     camera "a little higher up ... just a little bit"); look 4's floor is screen 83's bleached stone (the user's
     pick). Then (NOTES §30.15): zoomed out further to 0.75 ("a bit higher"; the new edge strips quilted from the
     screen's own trees), the last stage's rift deep purple, the cracks around looks 3 / 4 about half as long, look
     4's stone floor quilted (no more mirror waves); look 2's slab buckle patched (its outline follows the cracks,
     the slabs stay on the ground, faint green in the seams); look 4's lip higher; the craters blocked about two
     cells past their edge (no walking over the hole; the talk bands moved out with it); Jijimon's post-game spot
     moved out of the crater's way; a real entrance: a dirt path cut through the market's bottom hedge in all 24
     versions (NOTES §30.16, with HD tiles; the hedge's overlay pieces cut too, so it shows in game), File City
     South's top narrowed to a matching path; 2026-10-19: the market path widened over the removed water-tap block,
     the workshop shed taken out of File City South for now (Triceramon's shop unreachable until it is back).
     **Battle Tower outside (2026-10-19, NOTES §30.18):** the user picked draft H (a near-black spire with
     scaffolding, antenna spikes and slit windows) in the top-right corner, its lights green, purple with the purple
     rift; 25 % wider, turned 30 degrees clockwise; its door is the tower's entrance now (the manhole placeholder gone). Rebuilt g11_test; waiting for the user's next playtest.
     **Battle Tower inside (2026-10-20, NOTES §30.20):** File City's steel arena as a field screen, host
     WaruMonzaemon; floors 1-2 two Champions, 3-4 three, 5-6 one Ultimate, 7-8 two, 9 three, 10 Machinedramon +
     Piximon + Megadramon (work/maps/tower_floors.json). Crater looks now change at 4 / 7 / 10 wins, the same wins
     as the visions (look 3 was at 8: NOTES §30.21). Open: floor 10's difficulty (Machinedramon has the retail
     9999 stats), the tower's own music, HD tiles for File City South and the tower room, the workshop shed back.
     **The tower room in the rift's look (2026-10-20, NOTES §30.22-30.23):** the user picked arena draft A (dark steel,
     rift lamps, eyes in the crowd) and WaruMonzaemon W1 (shadow bear), both green and purple from 10 wins; built into g11_test.
     **File City's corruption (2026-10-20, NOTES §30.25-30.26):** built: babies -> Tsumemon (egg vision seen),
     In-Training -> Keramon (Keramon vision seen), night by day + Overdell's music (Infermon vision seen, proposed),
     Devimon for Angemon after floor 9 (§30.24). Next: Coelamon shadows in the lake, Cherrymon, the 10-win watcher,
     Soulmon "...", glitched lines, Jijimon's worry, the celebration after Diaboromon.
     **Built since (NOTES §30.28-30.30):** Coelamon's shadows (782), night + music from 781, the market Soulmon (6 wins +
     night look), Cherrymon behind the farm (782), Diaboromon's once-only roof scene in his squat (783), the mist
     (781). Still to do: glitched lines (10 wins), Jijimon's worry, the celebration after Diaboromon.
     **Built since (NOTES §30.31-30.61):** the city's changes by tower wins, the Rift Chamber (WaruMonzaemon) and the
     bigger Data Arena (1.5x Diaboromon), the staged tower opening (55 / 60 / 70 prosperity: WaruMonzaemon at the
     fountain, Drimogemon in the hedge, the half-built tower), the residents' lines, drops to the Item Bank.
   - **Future (the user, 2026-10-26): more inside the Battle Tower** — "a store and maybe something more cool". Ideas to
     discuss later: a shop in the tower room (e.g. WaruMonzaemon's prize counter selling rare items / stat chips for
     Bits or for tower tokens won per floor); something more: a hall of fame of beaten floors, a rematch / endless
     mode after floor 10, a gamble wheel, rival Tamers' Digimon as guest fighters. Not started.
     Also open: what WaruMonzaemon and Diaboromon drop (100 %, item not chosen), the two final fights' difficulty,
     brighter daytime circuit pulses, HD tiles for File City South and the new rooms.

## MetalGreymon in File City upgrades MetalGreymon to WarGreymon (asked 2026-10-16)

The user's wording: once MetalGreymon has been recruited to the town, the NPC (not the partner) gets a use:
- With a Greymon as partner he asks: "Have you ever raised your partner into a MetalGreymon?" then "Please come back
  once you have done that".
- Once MetalGreymon shows in the evolution chart, talking to him gives: "Would you like me to upgrade him?" with
  Yes / No. Yes evolves MetalGreymon into WarGreymon.

What the game already has (verified in the decomp, 2026-10-16):
- `STORE_DIGIMON_TYPE pstat` writes the partner's type into a pstat, which an `IF pstat[..] == N` can test. Greymon
  is type 5, MetalGreymon type 12, WarGreymon type 198.
- The chart's "raised" flags are triggers, so `IF trigger(..)` can test whether MetalGreymon is in the chart. Per
  the G4/G5 notes, an original type's flag is trigger 512 + type, so 524 for MetalGreymon.
- `SELECT` gives the Yes / No menu (as the Green Gym's "Begin/Explain/Quit").
- Evolution from a script: `SET_PSTAT 0xFE 198` then `CALL_DIGIMON_ROUTINE 10` (partner.c `callDigimonRoutine`:
  `EVOLUTION_TARGET = pstat 254`, partner state 13). This is the same path as item evolutions; to be checked in
  game.

Needs: MetalGreymon's own talk section in his File City script, and the lifter (step 4 above) to edit a retail script
without losing anything.

The user's answers (2026-10-16):
- It works for Greymon (5), MetalGreymon (12) and SkullGreymon (26) as partner.
- Any other partner: "Come back once you have a digimon with Greymon in its name".
- Free and repeatable. The user's reasoning: MetalGreymon only joins the city after the whole game, at the final boss.
- Still open: what he says to a WarGreymon partner. Default: "He is already as strong as he can get!"

## Diaboromon line from the user's models (asked 2026-10-16)

**Status (2026-10-16; NOTES §29):** built and verified in hidden runs on the test disc `g10_test`
(`work/tools/play_g10_test.bat`, egg chance 100 %): the secret egg hatches Tsumemon, Tsumemon -> Keramon ->
Infermon -> Diaboromon with every requirement checked both ways, chart, test-menu Lives. A crash in the evolution
scene for big models was found and fixed. 2026-10-18 (NOTES §29.13): Infermon is its whole model (native-only budget),
walks with planted feet, stands still, eyes seated, gestures no longer frozen; every glTF species' loops close.
Waiting for the user's playtest. Open: techs and specialties (the
templates' lists as placeholders), stat gains (proposed), Infermon's chart icon (hand-drawn?), Diaboromon's eye
texture (UV repacking), lifetimes. The play disc does not have the line yet (species.json is shared: its next build
will).

The user's folder `new_evo_line/` (repo root; `*.glb` is git-ignored): `tsumemon.glb`, `keramon.glb`, `infermon.glb`,
`diablomon.glb`. Read from their headers only so far (verified):
- Sketchfab models by LorisC93, CC-BY-4.0: credit them if the mod is ever shared.
- Each is skinned (one skin) with 12-13 animations of its own. Triangles: Tsumemon 3088, Keramon 5872, Infermon 3720,
  Diaboromon 7356 (Dorimon ended at 492; DW1's big Digimon still to measure). One PNG texture each.

The user's design (2026-10-16):
- **Tsumemon is the Fresh** and skips In-Training: Tsumemon -> **Keramon** (Rookie). Then Infermon, Diaboromon.
- **Only from a secret egg**: when the previous partner was a **Numemon that died by losing its third (last) life**,
  the egg is Tsumemon's with a **20 % chance**. The egg looks different: "a purple stripe or something".

What the game does there (verified in the decomp, 2026-10-16):
- Lives: 3, refilled at every evolution (evolution.c, partner_impl.c). One is lost per lost story battle (script
  battles, script_interp.c) and per 12 hours of sickness (partner_impl.c); at 0 the lifetime is set to 0 and the
  partner dies.
- Death with lives left (old age) opens the egg box (the player picks one of the five eggs). With no lives left
  there is no box: `DOOA_getSequenceState` (dooa.c) picks `rand() % 5` (the mod's five eggs). At that point the
  dying partner is still `ENTITY_TABLE[1]`, so its type can be read. Numemon is type 11.
- A Fresh evolves at 6 hours (`evoTimer >= 6`, partner_impl.c) into `getFreshEvolutionTarget`'s fixed type.
  Returning Keramon there makes the skip. Keramon then evolves as a Rookie (72 hours on), reaching Rookie 24 hours
  sooner than the usual route.

Work:
- **The egg**: a sixth egg in `TAMA.TMD` (`dw1_tama.py`, eggs share vertices; check the 38,892 B buffer still holds
  it) and a free CLUT row (egg 5 uses rows 497 / 498). It is never in the egg box (the box stays at five), only
  hatched by the random pick. The fifth egg (Dodomon's) already has violet stripes, so this one reads differently:
  a dark, near-black shell with a bright purple stripe (Tsumemon's own colours; approved by the user).
- **The roll**: in `DOOA_getSequenceState`, if the dying partner is type 11 and a roll of 0..99 is under 20, egg 6,
  else `rand() % 5` as now. `REINCARNATE_BABY_TYPE` gets a sixth entry (Tsumemon), plus a check that the DOOA hatch
  scene draws egg 6's model and shards.
- **Tsumemon**: Fresh on the baby skeleton like Dodomon (`dw1_species_rigid.py --glb`: rest pose, skin ignored),
  hatch stats in `initializeReincarnatedPartner`, `getFreshEvolutionTarget` -> Keramon.
- **Keramon, Infermon, Diaboromon**: levels Rookie, Champion (Ultimate in the anime; Kurisarimon, the anime's
  Champion, is not in the folder), Ultimate (the mod's top level, as WarGreymon). Converting them is new work:
  `dw1_species_rigid.py` only makes one rigid mesh on the 3-bone baby skeleton. These need a skinned model turned
  into DW1's rigid parts on bones (each vertex to its strongest joint), with either the models' own animations
  converted or a DW1 template's skeleton and animations. Triangles cut down to DW1 sizes; palettes as for Dorimon.
- Copy the models to `work/vendor/<name>_glb/` (the Dorimon convention) and read them only with our own Python.
- Species rows, requirements, paths and techs in the G4 design (`g4_proposal.json`); the chart draws a Fresh ->
  Rookie line (page 2 has no Fresh / In-Training boxes yet).
- To test: a hook or test-menu switch for lives (none exists yet; G8's random egg was only code-checked).

The user's answers (2026-10-16): a closed line. Keramon only from Tsumemon, Infermon only from Keramon, Diaboromon
(the user's spelling; the model file says "diablomon") only from Infermon. Requirements:

| Evolution | Stats | Care mistakes | Weight | Bonus |
|---|---|---|---|---|
| Keramon -> Infermon | Defense 300, MP 2000 | at most 2 | 60 kg | discipline 95 |
| Infermon -> Diaboromon | HP 4000, Offense 400, Defense 400, Brains 400 | at most 10 | 30 kg | unhappy (happiness -1 or lower) |

**Every condition is required** (settled 2026-10-16). A Keramon that misses any of them becomes Numemon at 96 hours
(`getRookieEvolutionTarget`'s fallback), which can lead back to the Tsumemon egg.

How that maps onto DW1's rules (verified in `calculateRequirementScore`, evolution.c):
- DW1 checks four parts and evolves on any three: care mistakes (at least or at most N; flag 0x10 = at most), weight
  (always within 5 kg: Infermon 55-65, Diaboromon 25-35), stats (every listed one; HP and MP count in tenths: MP 2000
  is stored as 200, HP 4000 as 400) and one bonus (any of: came from a given Digimon, discipline, happiness,
  battles, techs; all "at least").
- **Code changes** (the requirement flags byte uses only 0x01, battles at most, and 0x10, care at most; read in
  evolution.c only):
  - New flag 0x20 "all four": the score must be 4, not 3.
  - New flag 0x02 "happiness at most": the happiness value is a maximum. Diaboromon's is -1, where the status
    screen's happiness face turns red (game_menu.c: `happiness >= 0` draws the happy face). Below 0 is also where
    the game's tantrums start (`tickUnhappinessMechanics`; they cost stats, less so with high discipline).
  - The mod's own readers of the table must learn both flags: `g4_evo_sim.py` (aim check), the chart, and the
    library's hints if it is built.
- The "came from" bonus stays empty: every Infermon comes from Keramon, so it would always count.
- The test build's evolution items (`--evo-item-test`: items 0x47-0x58 -> types 180-197) do not cover the new
  types, so they stay out of reach that way.
- **The egg** (approved): near-black shell, bright purple stripe.

Still open: techs; stat gains and lifetimes.

# Phase 3: tens of new Digimon

**Status (2026-10-11):** G1 passed, G2 is effectively done (Veedramon, type 180), and G3 has 17 new DW2 species as types 181–197. SaberLeomon's scold and both mood emotes work in-game. Gizamon's happy/unhappy idle emotes and normal scold work; its scold slot `0x0C` uses the same Gabumon slot `0x07` clip. The user also confirmed Crabmon's happy/unhappy emotes and normal scold, plus Gazimon's unhappy idle. The updated `g3_test` image is built; playtest continues with other scold variants.
- a standard moveset;
- tech effects borrowed from each template, with bone ids remapped;
- test disc `g3_test`, where evolution items 0x47–0x58 give types 180–197.

**Next:**
- **G8 (2026-10-14, NOTES §22–23): a fifth Digi-Egg** (purple) hatches **Dodomon** (type 199, the user's Re:Digitize
  model) -> **Dorimon** (type 200, the user's GLB; DemiMeramon retired for now) -> Candlemon / Veemon / Gazimon by highest stat alone; Koromon
  back to Agumon / Gabumon, Gizamon and Crabmon moved to Tsunomon. Verified in hidden native runs; still to do: the
  user's playtest (care, emotes, sleep for both babies). User confirmed: egg, evolutions and items work.
- **Tree redesign and one-screen chart (2026-10-14, NOTES §24–25):** original Rookies back to their own lists, new
  Champions from new Rookies, WarGreymon and Mushroomon fixed, four retail dead paths fixed by list order
  (`tools/evo_aim.py` checks every path); the chart shows all 82 Digimon on one screen with focus lines.
- **Evolution chart page 2 (G5, NOTES §16): confirmed in game.**
- load the updated disc with the existing memory-card save; a new save is not required for animation-only builds. Make a new PCSX-Redux save state for repeated tests on this build;
- then test refused food (`0x0D`) and flagged scold (`0x19`), and continue the checklist below;
- **G4 built into `g3_test` and confirmed in game for the Koromon → Veemon → Flamedramon line** (evolutions, battle reactions, tech effect position; NOTES §15). Gomamon → Dolphmon, Floramon → Kiwimon and DemiDevimon → Devimon lines also confirmed. Ultimates Triceramon and SaberLeomon confirmed. Remaining G4 checks: Kiwimon/Candlemon/Apemon emotes (flagged by the motion check). Design: `work/species/G4_DESIGN.md`, generated from `work/species/g4_proposal.json` by `work/tools/g4_design_doc.py` (DW1 data from `work/tools/dw1_evo_data.py`). It covers the evolution chart, requirements by level, tech lists, stat gains and the original DW1 reference tables. After approval: wire it into `g3_patch_sources.py` (paths, requirement rows, tech lists with shared tech animations, levels 5 for Triceramon/SaberLeomon), then playtest evolutions. G3 animation polish is parked; the user expects it to flare up as content grows.

## Shared animation coverage checklist

The slots below are selected by DW1 code. Most assignments are shared by G3 species; the table notes species-specific donor exceptions. “Static” means the generated clip keeps the template's sound/control ops but drops body-bone keyframes, so a sound can play while the Digimon holds a pose.

| Movement / state | DW1 slot(s) | Current coverage / next action |
|---|---:|---|
| Idle and locomotion | `0x00`–`0x04` | Assigned (DW2 idle for `0x00`/`0x01`; template retarget for walk, slow walk, run). Spot-check large, small, and non-quadruped skeletons. |
| Happy idle gesture | `0x05` | DW1 selects it at happiness ≥ 31. Gizamon uses Gabumon/type 17; finite complex clips expand to their full one-shot timeline. Retest. |
| Other emotion slot | `0x06` | Unclassified: absent in the Garurumon template and no direct C setter found; audit before assigning. |
| Unhappy idle gesture | `0x07` | DW1 selects it at happiness < −30. Gizamon uses Gabumon/type 17; other templates retain their own retargeted clips, with finite loops expanded to completion. Retest. |
| Eat / eat poop | `0x08` | Template retarget assigned; playtest. |
| Sleep sequence | `0x09`, `0x0B`, `0x11` | `0x09` currently uses DW2 faint; `0x0B` uses DW2 cheer and is also used for praise/favorite food; `0x11` uses the default static behavior. Compare the actual sleep sequence and map each role. |
| Toilet / poop | `0x0A`, `0x10` | `0x0A` is static when the toilet action plays; `0x10` is a static condition idle. Map and test both. |
| Praise / favorite-food reaction | `0x0B` | DW2 cheer assigned; verify in both praise and feeding contexts. |
| Scold / refused food | `0x0C`, `0x0D`, `0x19` | Head/body-aware mapping assigned. Betamon-template `0x0C` now uses Betamon's own one-shot scold; verify Gizamon/Crabmon. SaberLeomon `0x0C` is confirmed; separately test `0x0D` and `0x19`. |
| Condition idle gestures | `0x0E`–`0x13` | DW1 uses these for injury/sickness, hunger, poop, sleepiness, tiredness, and unhappiness. Most are currently idle or static placeholders; map and verify each state. |
| Battle movement and reactions | `0x21`–`0x2C` | Mapped using DW2 clips and template retargeting; verify battle idle, stun, approach, guard/attack, hits, victory, faint, and recovery across body plans. |
| Tech casts | `0x2E` onward | Four tech slots are generated per species from template tech positions; verify each species' equipped techs/effects. |
| Remaining or script-driven slots | Other populated slots | Audit before calling the animation inventory complete; generic partner animation calls can be script-driven. |

Goal: add many DW2 species to DW1 as **new** Digimon, keeping all the originals.

## What the data and code say (verified; NOTES §11)

- **Supply:**
  - DW2 has **88 species that DW1 lacks**.
  - 4 match a DW1 skeleton's *structure* (bone count and hierarchy).
  - **Only Veedramon also matches the proportions** (Greymon: 16/18 bones within 5 %, 3 % mean
    mismatch). It can reuse DW1 Greymon's animations.
  - The other three are too far off even against their best-fitting family member:
    - Triceramon vs Monochromon: 28 % mismatch.
    - Apemon vs Andromon: 20 %.
    - Zudomon vs Greymon: 39 %.
  - So those three, and the other ~84, need **DW2 → DW1 animation conversion** (baked
    matrices → Euler deltas, and mapping animation meanings), plus a new skeleton for most of them.
- **ID limits:**
  - Map scripts and VS mode store the Digimon ID in 8 bits, so IDs ≤ 255. That gives
    **76 new IDs (180–255)**, plus the free slots 62 and 114.
  - Evolution lists are **signed** 8-bit, so evolution sources and targets must be < 128 unless
    that code changes.
- **Partners (raisable) vs others:**
  - Partner data (care, evolution requirements and stat gains, voice) lives in 66-row tables
    indexed by type.
  - "Raised" flags are only kept for types < 63.
  - So new partners need those tables extended and the evolution code changed. Enemy/NPC-only
    Digimon don't.
- **Growth:**
  - `model.c` rejects types ≥ 180. `ALLTIM.TIM` has exactly 180 slots and must grow (relocate it
    to the end of the disc). `FILE_OFFSET_TABLE` has no spare rows.
  - Growing these tables **shifts the exe's data layout**. Nobody has yet shown that this decomp
    boots when shifted.
  - About 150 B of exe data per species comes out of the heap; measure this.
- **Not yet studied:**
  - How maps and scripts place NPCs and enemies (needed for any new Digimon to appear in the world).
  - What each DW1 animation slot means (54 slots).
  - What DW2's animation slots mean (0–109).

## Proposed order (each step is a go/no-go gate)

1. **G1: can the exe grow, and can a type ≥ 180 be a raisable partner?** (NOTES §12)

   Decisions (2026-10-10): **raisable partners**, and the exe may stop being byte-identical.

   On a branch of `work/dw1`:
   1. `NUM_DIGIMON` 180 → 181, plus the `0xB4` checks in `model.c`.
   2. Append type 180 (a Greymon clone, "TestGreymon") to `DIGIMON_DATA`, `DIGIMON_SKELETONS`,
      `PTR_DIGIMON_FILE_NAMES` and `ORIGINAL_DIGIMON_TYPES`.
   3. Add one `FILE_OFFSET_TABLE` row. Relocate `ALLTIM.TIM` to the end of the disc with slot 180
      appended.
   4. Partner tables stay compact: add `PARTNER_ROW(type)` (`type < 66 ? type : type − 114`) at
      every index site, and append one row to each partner table.
   5. Make the evolution types unsigned 8-bit.
   6. Give Agumon the clone as an evolution target, so evolving into type 180 can be tested.
   7. Build, boot with a test starter = 180, and check field, battle, evolution, and save/load.
   8. **Measure the heap before and after:** the build-size difference, and a PCSX-Redux Lua
      walk of the heap's free blocks in a busy map.

   If it fails, the fallback is the 2 free slots plus replacing redundant NPC duplicates.
2. **G2: Veedramon as a real new type**, with the existing converter and Greymon's animation set.
   It's the only true drop-in.
3. **G3: animation converter + skeleton generator.**
   - Control oracle: DW2 Greymon's animations converted to DW1 format compared with DW1
     Greymon's own animations.
   - Map DW1 and DW2 animation IDs.
   - This is the longest step, and it unlocks the other ~84 species.
4. **G4: content per species:**
   - stats and techs (from DW1's 122 moves, since new techs mean new battle effects);
   - names;
   - placement in maps and encounters (needs map/script format work);
   - for partners: care data and evolution-graph entries.

---

# Phase 2 plan: smallest DW2 → DW1 proof of concept

Status: **approved, with one revision (2026-10-10).**

- **Done:** A1, A2, A3 and A4 (disc builds; emulator boot pending), B1–B3, C1–C4, and C5 (disc
  images built and verified). See NOTES §9–§10.
- **Remaining:** every emulator check (A3/A4 boots and the C5 checklist), which waits on PCSX-Redux.

> **Revision: the target is now DW2 Veedramon in DW1 Greymon's slot (type 5), not Agumon.**
>
> - DW2's Agumon turned out to be DW1's Agumon reused (same shapes ×5.11, same texture art), so
>   swapping it would look unchanged in game.
> - Veedramon is a DW2-only species, and its 20-bone structure is identical to DW1's Greymon
>   skeleton family, so the bone map is 1:1 in depth-first order. No hand-written map is needed
>   (C2 is just a check).
> - Veedramon's mesh (≈ 23.5 KB) exceeds Greymon's in-place budget (21.1 KB). The plan
>   therefore uses fallback 3 from the start:
>   1. Add the new MMD at the end of the disc (the original `GREY.MMD` stays in place).
>   2. Patch the `GREY.MMD` entry (sector and size) in `src/main/file_table_us.c`.
>   3. Rebuild the exe with the decomp (same size; only that entry changes, which `cmp` will
>      confirm).
>   4. Put the rebuilt exe on the disc.
> - The whole MMD (≈ 96 KB) still fits the 100,352-byte partner buffer.
> - 19 Veedramon primitives cross v = 128, so C3a needs UV-island repacking.
> - Emulator: PCSX-Redux, whose memory editor can switch the partner to Greymon for testing.
>
> The sections below still describe the original Agumon version. Read "Agumon / `AGUM`" as
> "Greymon / `GREY`" (type 5, `SKELETON_GREYMON`, 26 bones, 20 meshes).
Background and evidence: [NOTES.md](NOTES.md). §8 there lists the DW1 data checks this plan relies on.

## The proposal in one paragraph

**Put a DW2 Digimon's look on DW1's Agumon.** We keep everything DW1 already knows about
Agumon: its 22-bone skeleton (which lives in the exe), its 35 animations, and its stats, techs,
name and evolutions. We replace only two things:

- the **mesh** inside `CHDAT\MMD0\AGUM.MMD`, rebuilt from the DW2 model and re-attached to
  DW1's bones;
- **texture slot 3** of `CHDAT\ALLTIM.TIM`.

Both changes fit inside the existing files' disc space, so in the base case **the DW1 exe is not
touched at all**. This avoids the two big blockers from Phase 1:

- DW1's skeletons live in the exe;
- DW2's baked-matrix animations would need converting to DW1's Euler-delta format.

The source should be the same species, DW2's Agumon, if it's on the disc, so DW1's animations
fit its proportions as well as possible.

**Out of scope for the proof of concept:** DW2 animations or skeletons, a new species slot,
stats/techs/evolution/text, eye blinking, and the "flattened" status sprite.

## Stages

Each stage ends with something you can check yourself.

### Stage A: modding pipeline, DW1 only (can start now)

| # | Step | Exit check |
|---|---|---|
| A1 | Verify the DW1 dump sector by sector: each Mode 2 Form 1 sector carries a checksum (EDC). `make compare` only covered the code. | 0 bad sectors |
| A2 | TIM and MMD/TMD readers and writers. | **Byte-identical round trip** of all 178 MMDs and all 180 ALLTIM slots |
| A3 | Rebuild an **unmodified** disc into `work/out/` with mkpsxiso from `us.xml`, then check every file's sector and size against `FILE_OFFSET_TABLE` in `file_table_us.c`. | All 819 entries match; the image boots in the emulator |
| A4 | Smoke mod: recolour only Agumon's palettes (ALLTIM slot 3 CLUT), then rebuild. | Recoloured Agumon in game; the VRAM viewer shows the new CLUT at (16, 488) |

After Stage A we can change a DW1 Digimon and see it in game, with no DW2 risk mixed in.

### Stage B: read DW2 (needs your DW2 disc)

| # | Step | Exit check |
|---|---|---|
| B1 | Extract files by ID using the tables in `SLUS_011.93` (`0x33F94`, `0x37900`), and verify each against `games/dw2/configs/USA/pack_manifest.txt`. | Every file's SHA-256 matches |
| B2 | List the Digimon (from the per-Digimon index files `0xCB9–0xCBB`), parse one model plus one animation, and export a posed **OBJ + BMP** for Blender. This settles the DW2 open questions: 4bpp palette inside the image, 8bpp CLUT addressing, the 6-byte vertex header, and the semi-transparent section. | DW2 Agumon looks right in Blender, with the right colours |
| B3 | Choose the source Digimon and check it against the budget below. | Fits, or we pick the fallback |

### Stage C: convert and inject

| # | Step | Exit check |
|---|---|---|
| C1 | Pin down PsyQ `RotMatrix`'s axis order by reading its disassembly (`work/dw1/asm/us/main/psyq/libgte`), then export DW1 Agumon's bind pose as OBJ. | DW1 Agumon looks correctly assembled in Blender |
| C2 | Write a bone map by hand (`work/maps/agum.json`: each DW2 bone → one of DW1 Agumon's 16 mesh bones) plus one scale factor (match DW1 `height` = 250). | Overlay of both OBJs lines up |
| C3 | Converter: move the DW2 vertices and normals into DW1 bone space, then build the TMD. GT4/GT3 become modes `0x3C`/`0x34`; the semi-transparent ones become `0x36`/`0x3E`; everything is textured. | Re-parses with the A2 readers |
| C3a | Texture: repack DW2's 128×256 into DW1's 256×128 (put the two 128×128 halves side by side and shift the UVs). Fall back to repacking UV islands if any polygon crosses v = 128. Map palettes to CLUT rows 0–14 (row 15 is used by the flattened sprite). | Constraint check passes |
| C3b | Animations: keep DW1's keyframes, loops and the 52 sound ops, and **strip the 106 texture copies**, which would scramble the new texture. Fix up the animation table offsets. | Re-parses with 0 errors |
| C4 | Offline validation: every constraint in the next table, plus a posed OBJ preview. | All green |
| C5 | Inject into a copy of the disc tree, rebuild, and run the emulator checklist. | Checklist below passes |

## Hard constraints (all verified in code or data)

| What | Limit | Source |
|---|---|---|
| `AGUM.MMD` size, exe untouched | ≤ **72,012 B** (pad to exactly this) | file table size; the evolution path `memcpy`s `lookupFileSize` bytes |
| `AGUM.MMD`, one exe field patched | ≤ 73,728 B (36 sectors) | `FILE_OFFSET_TABLE`; the next file starts right after |
| Partner MMD in RAM | ≤ 100,352 B | `PARTNER_MODEL_BUFFER[0x18800]` |
| TMD budget in place | ≈ **21.3 KB** (72,012 − 8 − 50,696 B of animations after stripping texture ops). Agumon's current TMD is 20,460 B. | NOTES §8 |
| TMD objects | exactly **16**, in Agumon's `objIndex` order | `SKELETON_GABUMON` |
| Primitives | ≤ ~713 (the largest DW1 model on the disc); all textured, any untextured only at the end of an object | NOTES §8, `updateTMDTextureData` |
| Texture | TIM 4bpp, 64×128 halfwords, CLUT 16 × ≤16 rows at (0, 488), ≤ 18,432 B | ALLTIM data |
| CBA / TSB | `0x7A00 + 64 × row`, colour mode 4bpp | AGUM data |

If DW2 Agumon is heavier than the TMD budget, the order of fallbacks is:

1. Merge or drop small parts.
2. Patch the one size field (allows ≤ 23 KB).
3. Move `AGUM.MMD` to the end of the disc and patch its `FILE_OFFSET_TABLE` entry through the
   decomp. The table entry keeps its size, so the exe layout doesn't shift.

## Emulator verification

**Needs your OK to install:**

- An emulator. I suggest **DuckStation** for playing and **PCSX-Redux** for debugging; Redux
  has a VRAM viewer, a memory editor and breakpoints.
- **Your own PS1 BIOS dump**, which DuckStation requires.

**Baseline:** boot the rebuilt unmodified image → new game → make a save state the moment the
partner appears. If the opening doesn't give Agumon, we use a save that has one.

**Checklist for the converted Agumon:**

1. Field: idle, walk, run, turn, eat, sleep, poop and praise/scold animations.
2. The VRAM viewer shows our texture at (320, 384) and CLUT at (16, 488). Other Digimon look normal.
3. Battle: idle, move, attack, every tech in Agumon's list, getting hit, win and lose.
4. Status menu / partner screen render.
5. Evolution into Agumon and out of it, which uses the separate `loadMMDAsync` path.
6. 15 minutes of play, then save → reload with no crash or corruption.

## Scripts (all in `work/tools/`, small, one-line header each)

| Script | Stage | Does |
|---|---|---|
| `bin_edc_check.py` | A1 | Checks the EDC of every Form 1 sector in a raw `.bin` |
| `tim.py` | A2, C3a | Reads and writes TIMs and ALLTIM slots; exports BMP previews (no Pillow needed) |
| `dw1_mmd.py` | A2, C1, C3b | Reads and writes MMD (TMD + animation table); walks opcodes; strips texture copies; exports OBJ |
| `dw1_disc.py` + `wsl_build_disc.sh` | A3, C5 | Copies the disc tree to `work/out/`, swaps files, runs mkpsxiso, checks sectors against `file_table_us.c` |
| `dw1_recolor.py` | A4 | The palette smoke test |
| `dw2_extract.py` | B1 | Extracts DW2 files by ID and verifies them against the manifest |
| `dw2_model.py` | B2 | Lists DW2 Digimon; parses model and animation; exports a posed OBJ + BMP |
| `dw1_skin_from_dw2.py` | C3 | The converter: bone map → new `AGUM.MMD` + ALLTIM slot 3 |

`work/tools/dw1_probe.py` (stats) already exists. Nothing new needs installing for the scripts,
which use only the Python standard library. Output that contains game data goes to `work/out/`,
`work/extracted/` and `work/maps/*.obj|bmp`, and all of it is gitignored.

## Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| DW1 animations pivot on DW1 joint positions, so DW2 parts may stretch or float | high | cosmetic | Same species; tune the bone map; accept for the proof of concept |
| `RotMatrix` axis order guessed wrong | medium | broken bind pose | Read it from the libgte disassembly (C1) and check visually before converting |
| DW2 model over the TMD budget | medium | blocks the in-place swap | The three fallbacks above, in order |
| UVs cross v = 128, or DW2 texture is 8bpp | medium | extra work, colour loss | UV-island repacking; quantize to 16 colours per row |
| DW2 open format details (B2) differ from the Phase 1 reading | medium | rework in B2/C3 | That's why B2 runs before any conversion |
| Leftover texture-op or flattened-sprite assumptions | low | small visual glitches | Strip `0x3` ops; flattened-sprite garbage is a known PoC limitation |
| mkpsxiso rebuild changes the layout or breaks XA/STR | low | won't boot or no audio | A3 baseline boot plus the sector check before any mod |
| Every Agumon changes (NPCs and enemies too) | certain | none | Expected; it's the same file |
| Copyright | — | — | Nothing from either disc is committed or shared; outputs are gitignored |

## Decisions I need from you

1. **Approve the plan.** If you approve, I'll start Stage A now; it needs nothing more from you
   until the emulator boot in A3.
2. **Emulator:** may I install DuckStation and/or PCSX-Redux? And do you have a PS1 BIOS dump?
3. **Target:** is Agumon (type 3) OK? It's the cheapest to see in game. The alternative is
   Gabumon (type 17). I believe it's the other possible starter, but that's not verified. It's
   verified to use the same `SKELETON_GABUMON`, as do 5 other species (WARU, TUTI, MODO, SHAM,
   EMAM), so one converter covers all of them.
