# Phase 3: tens of new Digimon

**Status (2026-10-11):** G1 passed, G2 is effectively done (Veedramon, type 180), and G3 has 17 new DW2 species as types 181–197. SaberLeomon's scold and both mood emotes work in-game. Gizamon's happy/unhappy idle emotes and normal scold work; its scold slot `0x0C` uses the same Gabumon slot `0x07` clip. The user also confirmed Crabmon's happy/unhappy emotes and normal scold, plus Gazimon's unhappy idle. The updated `g3_test` image is built; playtest continues with other scold variants.
- a standard moveset;
- tech effects borrowed from each template, with bone ids remapped;
- test disc `g3_test`, where evolution items 0x47–0x58 give types 180–197.

**Next:**
- **Later (user wants it):** the in-game evolution chart screen showing the new Digimon (its boxes cover types 1–62 only). Do it when the chart/menu code is being touched anyway.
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
